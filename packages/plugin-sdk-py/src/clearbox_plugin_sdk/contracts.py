"""Five-contract base test suite for Clearbox plugins (ARCH-2)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from jsonschema import Draft202012Validator

from clearbox_canonical_types import (
    Document,
    Message,
    ResourceRef,
    ToolCall,
    ToolResult,
    assert_canonical_roundtrip,
)
from clearbox_plugin_sdk.decorator import NodeContext, NodeDefinition
from clearbox_plugin_sdk.manifest import (
    ManifestValidationError,
    NodeManifestEntry,
    import_symbol,
    load_plugin_manifest,
    verify_node_matches_manifest,
)

# Standard round-trip samples covering Chinese, Unicode emoji, empty lists,
# nested metadata, and tool call correlation IDs (M1-03).
CANONICAL_ROUNDTRIP_SAMPLES: dict[str, list[Any]] = {
    "Text": ["", "你好，小明🧭 ", "line1\nline2\n"],
    "JSON": [{}, {"nested": {"中文": [1, True, None, "🚀"]}}, []],
    "Message": [
        Message(role="user", content="我叫小明。\n🧭 ", metadata={"nested": {"lang": "zh"}}),
        Message(
            role="assistant",
            content="正在计算。",
            tool_calls=[
                ToolCall(
                    id="call-1", name="multiply", arguments={"a": 7, "b": 6}, metadata={"turn": 1}
                )
            ],
        ),
        Message(role="tool", content="42", tool_call_id="call-1", name="multiply"),
    ],
    "MessageList": [
        [],
        [
            Message(role="system", content="只根据对话回答。"),
            Message(role="user", content="小明\n年假为 10 天。\n小明🧭 "),
        ],
    ],
    "Document": [
        Document(
            id="D2",
            content="年假为 10 天。",
            source="handbook.md",
            section="假期",
            score=0.8,
            score_metric="cosine",
            score_direction="higher_is_better",
            metadata={"tags": ["hr", "中文"]},
        )
    ],
    "DocumentList": [[], [Document(id="D1", content="病假为 5 天。", metadata={})]],
    "ToolCall": [ToolCall(id="call-1", name="multiply", arguments={"a": 7, "b": 6})],
    "ToolResult": [ToolResult(tool_call_id="call-1", name="multiply", content={"value": 42})],
    "ResourceRef": [ResourceRef(name="models/lesson-chat", kind="chat", profile="lesson-chat-v1")],
}


@dataclass(frozen=True)
class ContractViolation:
    node: str
    contract: str
    message: str


@dataclass(frozen=True)
class NodeContractResult:
    node: str
    passed: bool
    checks: dict[str, bool] = field(default_factory=dict)
    violations: tuple[ContractViolation, ...] = ()


@dataclass(frozen=True)
class ContractReport:
    plugin_id: str
    version: str
    nodes: tuple[NodeContractResult, ...]

    @property
    def passed(self) -> bool:
        return bool(self.nodes) and all(n.passed for n in self.nodes)

    def to_dict(self) -> dict[str, Any]:
        return {
            "plugin_id": self.plugin_id,
            "version": self.version,
            "passed": self.passed,
            "nodes": [
                {
                    "node": n.node,
                    "passed": n.passed,
                    "checks": n.checks,
                    "violations": [
                        {"node": v.node, "contract": v.contract, "message": v.message}
                        for v in n.violations
                    ],
                }
                for n in self.nodes
            ],
        }


def _check_node_contracts(
    entry: NodeManifestEntry,
    plugin_dir: Path,
    sample_inputs: dict[str, dict[str, Any]],
    sample_configs: dict[str, dict[str, Any]],
) -> NodeContractResult:
    violations: list[ContractViolation] = []
    checks: dict[str, bool] = {
        "node_definition": False,
        "executor": False,
        "converters": False,
        "trace_mapping": False,
        "codegen": False,
    }

    # 1. Node Definition contract (DOD-03 + signature match + schema validity)
    fn = import_symbol(entry.executor_ref)
    defn: NodeDefinition | None = getattr(fn, "__clearbox_node__", None)
    if defn is None:
        violations.append(
            ContractViolation(
                entry.node, "node_definition", "Executor missing @clearbox.node decorator."
            )
        )
    else:
        sig_errors = verify_node_matches_manifest(entry, defn)
        Draft202012Validator.check_schema(entry.config_schema)
        if sig_errors:
            for err in sig_errors:
                violations.append(ContractViolation(entry.node, "node_definition", err))
        else:
            checks["node_definition"] = True

    # 2. Converters contract (round-trip with Chinese, Unicode, empty lists, nested metadata, tool IDs)
    converters = import_symbol(entry.converters_ref)
    required_types = {s["type"] for s in list(entry.inputs.values()) + list(entry.outputs.values())}
    conv_ok = True
    for ctype in sorted(required_types):
        if ctype not in converters:
            conv_ok = False
            violations.append(
                ContractViolation(entry.node, "converters", f"Missing converter for {ctype!r}.")
            )
            continue
        samples = CANONICAL_ROUNDTRIP_SAMPLES.get(ctype, [])
        for sample in samples:
            try:
                assert_canonical_roundtrip(converters[ctype], sample)
            except Exception as exc:
                conv_ok = False
                violations.append(
                    ContractViolation(entry.node, "converters", f"{ctype} round-trip failed: {exc}")
                )
    checks["converters"] = conv_ok

    # 3. Executor contract (real execution with controlled context & behavioral check for model.chat)
    outputs: dict[str, Any] = {}
    inputs = sample_inputs.get(entry.node, {})
    config = sample_configs.get(entry.node, {})
    try:
        exec_gw_calls: list[dict[str, Any]] = []

        def _make_ctx(fixed_reply: str) -> NodeContext:
            def _stub_gw(payload: dict[str, Any]) -> dict[str, Any]:
                exec_gw_calls.append(payload)
                return {
                    "id": "resp-contract",
                    "model": payload["request"]["model"],
                    "message": {"role": "assistant", "content": fixed_reply},
                    "finish_reasons": ["stop"],
                    "usage": {"input_tokens": 10, "output_tokens": 2},
                }

            return NodeContext(
                node_id="contract-test",
                execution_id="exec-contract-1",
                run_id="run-contract-1",
                gateway_chat=_stub_gw,
            )

        call_kwargs: dict[str, Any] = {}
        for pname, pval in inputs.items():
            ctype = entry.inputs[pname]["type"]
            call_kwargs[pname] = converters[ctype].to_native(pval)
        call_kwargs.update(config)
        import inspect

        has_ctx = "ctx" in inspect.signature(fn).parameters
        if has_ctx:
            call_kwargs["ctx"] = _make_ctx("CONTRACT_REPLY_1")
        raw_out = fn(**call_kwargs)
        if not isinstance(raw_out, dict) or not set(entry.outputs.keys()).issubset(raw_out.keys()):
            violations.append(
                ContractViolation(
                    entry.node,
                    "executor",
                    f"Executor outputs missing declared ports: expected {sorted(entry.outputs)}",
                )
            )
        else:
            for pname in entry.outputs:
                ctype = entry.outputs[pname]["type"]
                outputs[pname] = converters[ctype].from_native(raw_out[pname])
            if entry.capability == "model.chat":
                if len(exec_gw_calls) != 1:
                    violations.append(
                        ContractViolation(
                            entry.node,
                            "executor",
                            f"model.chat executor must invoke gateway_chat once, got {len(exec_gw_calls)}.",
                        )
                    )
                else:
                    sent_msgs = (exec_gw_calls[0].get("request") or {}).get("messages", [])
                    exp_msgs = inputs.get("messages", [])
                    if [(m.get("role"), m.get("content")) for m in sent_msgs] != [
                        (m.get("role"), m.get("content")) for m in exp_msgs
                    ]:
                        violations.append(
                            ContractViolation(
                                entry.node,
                                "executor",
                                "model.chat executor altered or dropped input messages sent to gateway.",
                            )
                        )
                    elif has_ctx:
                        # Fixed input, changed stub reply -> output MUST map gateway response!
                        call_kwargs_2 = dict(call_kwargs)
                        call_kwargs_2["ctx"] = _make_ctx("CONTRACT_REPLY_2")
                        raw_out_2 = fn(**call_kwargs_2)
                        out2_reply = converters[entry.outputs["reply"]["type"]].from_native(
                            raw_out_2["reply"]
                        )
                        if out2_reply.get("content") != "CONTRACT_REPLY_2":
                            violations.append(
                                ContractViolation(
                                    entry.node,
                                    "executor",
                                    "model.chat executor ignored gateway response content.",
                                )
                            )
                        else:
                            checks["executor"] = True
                    else:
                        checks["executor"] = True
            else:
                checks["executor"] = True
    except Exception as exc:
        violations.append(ContractViolation(entry.node, "executor", f"Executor raised: {exc}"))

    # 4. Trace mapping contract
    try:
        tracer = import_symbol(entry.trace_mapping_ref)
        attrs = tracer(
            node_id="contract-test",
            execution_id="exec-contract-1",
            inputs=inputs,
            config=config,
            outputs=outputs,
        )
        if not isinstance(attrs, dict) or not attrs:
            violations.append(
                ContractViolation(entry.node, "trace_mapping", "Trace mapping returned empty dict.")
            )
        elif "clearbox.node_id" not in attrs or "clearbox.capability" not in attrs:
            violations.append(
                ContractViolation(
                    entry.node,
                    "trace_mapping",
                    "Trace mapping must include clearbox.node_id and clearbox.capability.",
                )
            )
        else:
            checks["trace_mapping"] = True
    except Exception as exc:
        violations.append(
            ContractViolation(entry.node, "trace_mapping", f"Trace mapping raised: {exc}")
        )

    # 5. Codegen template contract: AST non-stub check + actual execution + input sensitivity (FIX-05)
    try:
        import ast
        import json as _json

        tpl_path = plugin_dir / entry.codegen_path
        env = Environment(
            loader=FileSystemLoader(str(tpl_path.parent)),
            undefined=StrictUndefined,
            trim_blocks=True,
            lstrip_blocks=True,
        )
        template = env.get_template(tpl_path.name)
        rendered = template.render(
            node_id="sample_node",
            var_id="sample_node",
            config=config,
            input_bindings={k: f"inputs[{k!r}]" for k in entry.inputs},
            output_var="out_sample_node",
            read_bindings={},
            resource_map={"models/lesson-chat": "lesson-chat-v1"},
        )
        if not rendered.strip():
            violations.append(
                ContractViolation(entry.node, "codegen", "Rendered template is empty.")
            )
        else:
            tree = ast.parse(rendered, filename=str(tpl_path))
            non_trivial = [
                stmt
                for stmt in tree.body
                if not isinstance(stmt, ast.Pass)
                and not (
                    isinstance(stmt, ast.Expr)
                    and isinstance(stmt.value, ast.Constant)
                    and (stmt.value.value is Ellipsis or isinstance(stmt.value.value, str))
                )
            ]
            if not non_trivial:
                violations.append(
                    ContractViolation(
                        entry.node,
                        "codegen",
                        "Codegen template contains only pass/stub statements.",
                    )
                )
            else:
                code_obj = compile(tree, str(tpl_path), "exec")
                gw_calls: list[dict[str, Any]] = []

                def _exec_tpl(tpl_inputs: dict[str, Any], fixed_reply: str) -> dict[str, Any]:
                    def _stub_gateway(**kw: Any) -> dict[str, Any]:
                        gw_calls.append(kw)
                        return {
                            "id": "resp-fixed",
                            "model": kw["request"]["model"],
                            "message": {"role": "assistant", "content": fixed_reply},
                            "finish_reasons": ["stop"],
                            "usage": {"input_tokens": 10, "output_tokens": 2},
                        }

                    ns: dict[str, Any] = {
                        "inputs": tpl_inputs,
                        "json": _json,
                        "turn": 1,
                        "call_gateway": _stub_gateway,
                    }
                    exec(code_obj, ns)
                    if "out_sample_node" not in ns or not isinstance(ns["out_sample_node"], dict):
                        raise ValueError("Template did not assign dict to output_var.")
                    return dict(ns["out_sample_node"])

                gw_calls.clear()
                out1 = _exec_tpl(inputs, "CONST_REPLY")
                if not set(entry.outputs.keys()).issubset(out1.keys()):
                    violations.append(
                        ContractViolation(
                            entry.node,
                            "codegen",
                            f"Template output missing declared ports: expected {sorted(entry.outputs)}.",
                        )
                    )
                elif entry.capability == "model.chat":
                    # Check 1: exactly 1 gateway call & exact message list forwarded (FIX-05 / r3 3.5)
                    if len(gw_calls) != 1:
                        violations.append(
                            ContractViolation(
                                entry.node,
                                "codegen",
                                f"model.chat template must call call_gateway once, got {len(gw_calls)}.",
                            )
                        )
                    else:
                        sent_msgs = (gw_calls[0].get("request") or {}).get("messages", [])
                        expected_msgs = inputs.get("messages", [])
                        sent_pairs = [(m.get("role"), m.get("content")) for m in sent_msgs]
                        exp_pairs = [(m.get("role"), m.get("content")) for m in expected_msgs]
                        if sent_pairs != exp_pairs:
                            violations.append(
                                ContractViolation(
                                    entry.node,
                                    "codegen",
                                    f"model.chat template altered/dropped input messages: expected {exp_pairs}, sent {sent_pairs}.",
                                )
                            )
                        else:
                            # Check 2: keep input fixed, change ONLY stub reply -> output must map it!
                            out_r2 = _exec_tpl(inputs, "CONST_REPLY_2")
                            if out_r2 == out1:
                                violations.append(
                                    ContractViolation(
                                        entry.node,
                                        "codegen",
                                        "model.chat template ignored gateway response (possible hardcoded reply).",
                                    )
                                )
                            else:
                                checks["codegen"] = True
                else:
                    varied = dict(inputs)
                    changed_any = False
                    for pname, pval in inputs.items():
                        ptype = entry.inputs[pname]["type"]
                        if ptype == "Text" and isinstance(pval, str):
                            varied[pname] = pval + " [variant-B]"
                            changed_any = True
                        elif ptype == "MessageList" and isinstance(pval, list):
                            varied[pname] = [*pval, {"role": "user", "content": "variant-B"}]
                            changed_any = True
                        elif ptype == "Message" and isinstance(pval, dict):
                            if config.get("mode") == "json":
                                varied[pname] = {**pval, "content": '{"answer": "variant-B"}'}
                            else:
                                varied[pname] = {**pval, "content": "variant-B"}
                            changed_any = True
                    out2 = _exec_tpl(varied, "CONST_REPLY")
                    if changed_any and out1 == out2:
                        violations.append(
                            ContractViolation(
                                entry.node,
                                "codegen",
                                "Codegen template output did not change when input changed (possible hardcoded stub).",
                            )
                        )
                    else:
                        checks["codegen"] = True
    except Exception as exc:
        violations.append(ContractViolation(entry.node, "codegen", f"Codegen failed: {exc}"))

    return NodeContractResult(
        node=entry.node,
        passed=all(checks.values()) and not violations,
        checks=checks,
        violations=tuple(violations),
    )


def verify_plugin_contracts(
    plugin_dir: Path,
    *,
    sample_inputs: dict[str, dict[str, Any]] | None = None,
    sample_configs: dict[str, dict[str, Any]] | None = None,
) -> ContractReport:
    """Validate all 5 ARCH-2 contracts for every node declared in plugin.yaml."""
    try:
        manifest = load_plugin_manifest(plugin_dir, validate_contracts=True)
    except ManifestValidationError as exc:
        return ContractReport(
            plugin_id=plugin_dir.name,
            version="unknown",
            nodes=(
                NodeContractResult(
                    node="<manifest>",
                    passed=False,
                    checks={},
                    violations=(ContractViolation("<manifest>", "manifest", str(exc)),),
                ),
            ),
        )

    s_inputs = sample_inputs or {}
    s_configs = sample_configs or {}
    results = tuple(
        _check_node_contracts(entry, plugin_dir, s_inputs, s_configs) for entry in manifest.provides
    )
    return ContractReport(
        plugin_id=manifest.id,
        version=manifest.version,
        nodes=results,
    )
