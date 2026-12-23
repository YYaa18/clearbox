"""Unit & contract tests for packages/plugin-sdk-py (M1-04 / ARCH-2)."""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from typing import Annotated

import pytest

from clearbox_canonical_types import Message, MessageList
from clearbox_plugin_sdk import (
    ConfigField,
    InvalidNodeSignatureError,
    ManifestValidationError,
    NodeContext,
    WorkerRuntime,
    load_plugin_manifest,
    node,
    verify_plugin_contracts,
)


def test_decorator_generates_ports_and_config_schema() -> None:
    @node(
        id="test/echo",
        capability="prompt.template",
        outputs={"messages": ("MessageList", "输出消息", "Output messages")},
        title_zh="测试回显",
        title_en="Test Echo",
        beginner_desc_zh="测试节点",
        beginner_desc_en="Test node",
        input_docs={"question": ("问题", "Question")},
    )
    def execute(
        question: str,
        history: MessageList | None = None,
        temperature: Annotated[
            float,
            ConfigField(
                description_zh="温度",
                description_en="Temperature",
                default=0.0,
                minimum=0.0,
                maximum=2.0,
            ),
        ] = 0.0,
        ctx: NodeContext | None = None,
    ) -> dict[str, object]:
        return {"messages": [Message(role="user", content=question)]}

    defn = execute.__clearbox_node__  # type: ignore[attr-defined]
    assert defn.node_id == "test/echo"
    assert defn.inputs["question"].canonical_type == "Text"
    assert defn.inputs["question"].required is True
    assert defn.inputs["history"].canonical_type == "MessageList"
    assert defn.inputs["history"].required is False
    assert defn.outputs["messages"].canonical_type == "MessageList"
    prop = defn.config_schema["properties"]["temperature"]
    assert prop["default"] == 0.0
    assert prop["minimum"] == 0.0
    assert prop["maximum"] == 2.0


def test_decorator_rejects_invalid_signatures() -> None:
    # Missing return annotation
    with pytest.raises(InvalidNodeSignatureError):

        @node(
            id="bad/no_ret",
            capability="prompt.template",
            outputs={"out": "Text"},
            title_zh="坏",
            title_en="Bad",
            beginner_desc_zh="坏",
            beginner_desc_en="Bad",
        )
        def bad_no_ret(x: str):  # type: ignore[no-untyped-def]
            return {"out": x}

    # Missing param annotation
    with pytest.raises(InvalidNodeSignatureError):

        @node(
            id="bad/no_param",
            capability="prompt.template",
            outputs={"out": "Text"},
            title_zh="坏",
            title_en="Bad",
            beginner_desc_zh="坏",
            beginner_desc_en="Bad",
        )
        def bad_no_param(x) -> dict[str, str]:  # type: ignore[no-untyped-def]
            return {"out": str(x)}

    # Unsupported annotation
    with pytest.raises(InvalidNodeSignatureError):

        @node(
            id="bad/type",
            capability="prompt.template",
            outputs={"out": "Text"},
            title_zh="坏",
            title_en="Bad",
            beginner_desc_zh="坏",
            beginner_desc_en="Bad",
        )
        def bad_type(x: object) -> dict[str, str]:
            return {"out": str(x)}

    # Unknown output canonical type
    with pytest.raises(InvalidNodeSignatureError):
        node(
            id="bad/out",
            capability="prompt.template",
            outputs={"out": "UnknownType"},
            title_zh="坏",
            title_en="Bad",
            beginner_desc_zh="坏",
            beginner_desc_en="Bad",
        )

    # Empty outputs
    with pytest.raises(InvalidNodeSignatureError):
        node(
            id="bad/empty_out",
            capability="prompt.template",
            outputs={},
            title_zh="坏",
            title_en="Bad",
            beginner_desc_zh="坏",
            beginner_desc_en="Bad",
        )


def _write_temp_plugin(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    executor_body: str,
    template_body: str,
    include_trace: bool = True,
    include_converter: bool = True,
    mod_name: str = "tmp_fake_plugin",
) -> Path:
    pdir = tmp_path / mod_name
    pdir.mkdir()
    (pdir / f"{mod_name}.py").write_text(
        f"""
from typing import Any
from clearbox_canonical_types import IdentityConverter
from clearbox_plugin_sdk import node

CONVERTERS = {{"Text": IdentityConverter("Text")}} if {include_converter!r} else {{}}

@node(
    id="fake/node",
    capability="prompt.template",
    outputs={{"out": ("Text", "输出", "Output")}},
    title_zh="假节点",
    title_en="Fake Node",
    beginner_desc_zh="测试用",
    beginner_desc_en="For tests",
)
def execute(text: str) -> dict[str, Any]:
{executor_body}

def trace_fn(*, node_id: str, execution_id: str, inputs: dict[str, Any], config: dict[str, Any], outputs: dict[str, Any]) -> dict[str, Any]:
    return {{"clearbox.node_id": node_id, "clearbox.capability": "prompt.template"}}
""",
        encoding="utf-8",
    )
    (pdir / "tpl.py.j2").write_text(template_body, encoding="utf-8")
    (pdir / "plugin.yaml").write_text(
        f"""
id: fake
version: 0.1.0
runtime:
  language: python
provides:
  - node: fake/node
    capability: prompt.template
    display:
      title: {{zh: 假节点, en: Fake Node}}
      beginner_desc: {{zh: 测试用, en: For tests}}
    inputs:
      text: {{type: Text}}
    outputs:
      out: {{type: Text}}
    config_schema:
      type: object
      properties: {{}}
      additionalProperties: false
    executor: {mod_name}:execute
    converters: {mod_name}:CONVERTERS
    {"trace_mapping: " + mod_name + ":trace_fn" if include_trace else ""}
    codegen: tpl.py.j2
""",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(pdir))
    sys.modules.pop(mod_name, None)
    return pdir


@pytest.mark.contract
def test_manifest_and_contract_suite_reject_missing_or_stub_contracts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Valid plugin passes all 5 contracts & runs in WorkerRuntime
    good_dir = _write_temp_plugin(
        tmp_path,
        monkeypatch,
        executor_body='    return {"out": text + "!"}',
        template_body='{{ output_var }} = {"out": {{ input_bindings["text"] }} + "!"}',
        mod_name="tmp_good_plugin",
    )
    manifest = load_plugin_manifest(good_dir, validate_contracts=True)
    assert manifest.id == "fake"
    report = verify_plugin_contracts(good_dir, sample_inputs={"fake/node": {"text": "hi"}})
    assert report.passed, report.to_dict()

    # Exercise WorkerRuntime stdio loop
    requests = (
        "\n".join(
            [
                json.dumps(
                    {"jsonrpc": "2.0", "id": 1, "method": "clearbox/handshake", "params": {}}
                ),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 2,
                        "method": "clearbox/noop",
                        "params": {"payload": "abc"},
                    }
                ),
                json.dumps(
                    {
                        "jsonrpc": "2.0",
                        "id": 3,
                        "method": "clearbox/execute",
                        "params": {
                            "node": "fake/node",
                            "node_id": "n1",
                            "execution_id": "e1",
                            "run_id": "r1",
                            "inputs": {"text": "hello"},
                            "config": {},
                        },
                    }
                ),
                json.dumps({"jsonrpc": "2.0", "id": 4, "method": "unknown/method"}),
                json.dumps({"jsonrpc": "2.0", "id": 5, "method": "clearbox/shutdown"}),
            ]
        )
        + "\n"
    )
    out_buf = io.StringIO()
    runtime = WorkerRuntime(good_dir, in_stream=io.StringIO(requests), out_stream=out_buf)
    runtime.serve_forever()
    responses = [json.loads(line) for line in out_buf.getvalue().splitlines() if line.strip()]
    assert responses[0]["result"]["plugin_id"] == "fake"
    assert responses[1]["result"]["payload"] == "abc"
    assert responses[2]["result"]["outputs"] == {"out": "hello!"}
    assert responses[3]["error"]["code"] == -32601
    assert responses[4]["result"]["ok"] is True

    # 2. Stub executor rejected
    stub_dir = _write_temp_plugin(
        tmp_path,
        monkeypatch,
        executor_body="    pass",
        template_body='{{ output_var }} = {"out": ""}',
        mod_name="tmp_stub_plugin",
    )
    with pytest.raises(ManifestValidationError, match="empty/stub"):
        load_plugin_manifest(stub_dir, validate_contracts=True)

    # 3. Empty codegen template rejected
    empty_tpl_dir = _write_temp_plugin(
        tmp_path,
        monkeypatch,
        executor_body='    return {"out": text}',
        template_body="   \n",
        mod_name="tmp_emptytpl_plugin",
    )
    with pytest.raises(ManifestValidationError, match="empty"):
        load_plugin_manifest(empty_tpl_dir, validate_contracts=True)

    # 4. Missing converter rejected
    no_conv_dir = _write_temp_plugin(
        tmp_path,
        monkeypatch,
        executor_body='    return {"out": text}',
        template_body='{{ output_var }} = {"out": ""}',
        include_converter=False,
        mod_name="tmp_noconv_plugin",
    )
    with pytest.raises(ManifestValidationError, match="non-empty dict"):
        load_plugin_manifest(no_conv_dir, validate_contracts=True)

    # 5. Missing trace_mapping rejected
    no_trace_dir = _write_temp_plugin(
        tmp_path,
        monkeypatch,
        executor_body='    return {"out": text}',
        template_body='{{ output_var }} = {"out": ""}',
        include_trace=False,
        mod_name="tmp_notrace_plugin",
    )
    report_fail = verify_plugin_contracts(no_trace_dir)
    assert not report_fail.passed


def test_config_field_types_and_node_context_reverse_calls() -> None:
    from clearbox_plugin_sdk import ConfigField

    assert (
        ConfigField(description_zh="z", description_en="e").to_json_schema(str)["type"] == "string"
    )
    assert (
        ConfigField(description_zh="z", description_en="e").to_json_schema(bool)["type"]
        == "boolean"
    )
    assert (
        ConfigField(description_zh="z", description_en="e").to_json_schema(int)["type"] == "integer"
    )
    assert (
        ConfigField(description_zh="z", description_en="e").to_json_schema(float)["type"]
        == "number"
    )
    assert (
        ConfigField(description_zh="z", description_en="e").to_json_schema(dict)["type"] == "object"
    )
    assert (
        ConfigField(description_zh="z", description_en="e").to_json_schema(list)["type"] == "array"
    )
    req_schema = ConfigField(
        description_zh="必填",
        description_en="required",
        required_reason_zh="需要明确模型",
        enum=("a", "b"),
        min_length=1,
    ).to_json_schema(str)
    assert req_schema["enum"] == ["a", "b"]
    assert req_schema["minLength"] == 1
    assert "x-clearbox-required-reason" in req_schema

    seen: list[dict[str, object]] = []
    ctx = NodeContext(
        node_id="n",
        execution_id="e",
        run_id="r",
        gateway_chat=lambda payload: {"ok": True, "model": payload["request"]["model"]},
        emit_trace=seen.append,
    )
    resp = ctx.call_model_chat(
        model="m", messages=[{"role": "user", "content": "hi"}], max_tokens=16
    )
    assert resp["ok"] is True
    ctx.emit_event({"event_type": "x"})
    assert len(seen) == 1

    ctx_bare = NodeContext(node_id="n", execution_id="e", run_id="r")
    with pytest.raises(RuntimeError):
        ctx_bare.call_model_chat(model="m", messages=[])
