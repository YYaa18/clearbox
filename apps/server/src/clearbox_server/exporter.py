"""Minimal standalone Python exporter driven by ExecutionPlan + plugin templates (ADR-0008 / M1-10)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from clearbox_canonical_types import redact_value
from clearbox_plugin_sdk import load_plugin_manifest
from clearbox_server.compiler import ExecutionPlan
from clearbox_server.worker_manager import resolve_native_plugin_dir


def build_var_id_map(node_ids: tuple[str, ...]) -> dict[str, str]:
    """Build deterministic, collision-free Python identifier suffixes for arbitrary IR node IDs."""
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for nid in node_ids:
        base = re.sub(r"[^A-Za-z0-9_]", "_", nid)
        if not base or base[0].isdigit():
            base = f"n_{base}"
        candidate = base
        counter = 1
        while candidate in used:
            candidate = f"{base}_{counter}"
            counter += 1
        used.add(candidate)
        mapping[nid] = candidate
    return mapping


def _render_input_expr(source_kind: str, source_ref: str, var_map: dict[str, str]) -> str:
    if source_kind == "input":
        return f"inputs[{source_ref!r}]"
    if source_kind == "state":
        return f"session_state.get({source_ref!r}, [])"
    if source_kind == "node":
        owner, port = source_ref.split(".", 1)
        return f"out_{var_map[owner]}[{port!r}]"
    raise ValueError(f"Unknown binding source_kind: {source_kind!r}")


def export_minimal_python(
    *,
    plan: ExecutionPlan,
    recording_path: Path,
    output_dir: Path,
    plugin_dir: Path | None = None,
    secret_literals: tuple[str, ...] = (),
) -> Path:
    """Export a self-contained Python replay project with ZERO Clearbox imports."""
    pdir = plugin_dir or resolve_native_plugin_dir()
    manifest = load_plugin_manifest(pdir, validate_contracts=False)
    manifest_map = {e.node: e for e in manifest.provides}

    output_dir.mkdir(parents=True, exist_ok=True)
    resource_map = plan.resolved_model_map()
    var_map = build_var_id_map(tuple(n.id for n in plan.nodes))

    node_snippets: list[str] = []
    for node in plan.nodes:
        if node.impl not in manifest_map:
            raise ValueError(
                f"Export blocked: missing codegen template for node implementation {node.impl!r}."
            )
        entry = manifest_map[node.impl]
        tpl_path = pdir / entry.codegen_path
        if not tpl_path.exists():
            raise FileNotFoundError(f"Export blocked: codegen template missing at {tpl_path}.")
        env = Environment(
            loader=FileSystemLoader(str(tpl_path.parent)),
            undefined=StrictUndefined,
            trim_blocks=True,
            lstrip_blocks=True,
        )
        template = env.get_template(tpl_path.name)
        input_bindings = {
            b.port: _render_input_expr(b.source_kind, b.source_ref, var_map)
            for b in node.input_bindings
        }
        vid = var_map[node.id]
        snippet = template.render(
            node_id=node.id,
            var_id=vid,
            config=redact_value(node.config, extra_literals=secret_literals),
            input_bindings=input_bindings,
            output_var=f"out_{vid}",
            read_bindings=node.read_bindings,
            resource_map=resource_map,
        )
        node_snippets.append(snippet.rstrip())

    output_entries = []
    for out_key, out_ref in plan.output_bindings.items():
        owner, port = out_ref.split(".", 1)
        if owner == "$input":
            output_entries.append(f"{out_key!r}: inputs[{port!r}]")
        else:
            output_entries.append(f"{out_key!r}: out_{var_map[owner]}[{port!r}]")
    output_lines = [f"    outputs = {{ {', '.join(output_entries)} }}"]

    commit_lines: list[str] = []
    for commit in plan.commits:
        commit_lines.append(
            f"    # Commit -> session_state[{commit.target_state!r}] ({commit.update_mode})"
        )
        if commit.update_mode == "append":
            commit_lines.append(f"    _items = list(new_state.get({commit.target_state!r}, []))")
            for src in commit.sources:
                owner, port = src.split(".", 1)
                commit_lines.append(f"    _val = out_{var_map[owner]}[{port!r}]")
                commit_lines.append(
                    "    _items.extend(_val) if isinstance(_val, list) else _items.append(_val)"
                )
            commit_lines.append(f"    new_state[{commit.target_state!r}] = _items")
        else:
            owner, port = commit.sources[-1].split(".", 1)
            commit_lines.append(
                f"    new_state[{commit.target_state!r}] = out_{var_map[owner]}[{port!r}]"
            )

    indented_nodes = "\n\n".join(
        "    steps_used += 1\n"
        "    if steps_used > MAX_STEPS:\n"
        "        raise RuntimeError(f'limit_exceeded: exceeded max_steps={MAX_STEPS}')\n"
        + "\n".join(f"    {line}" if line else "" for line in snippet.splitlines())
        for snippet in node_snippets
    )
    max_steps = int(plan.limits.get("max_steps", 32))

    main_py = f'''#!/usr/bin/env python3
"""Standalone Clearbox export (generated from ExecutionPlan).

Plan hash: {plan.plan_hash}
Compiler:  {plan.compiler_version}
Zero Clearbox package imports required. Stdlib only.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
MAX_STEPS = {max_steps}


def _normalize(value: Any) -> Any:
    if isinstance(value, dict):
        out = {{}}
        for k in sorted(value.keys()):
            v = value[k]
            if k == "temperature" and isinstance(v, int) and not isinstance(v, bool):
                v = float(v)
            out[k] = _normalize(v)
        return out
    if isinstance(value, list):
        return [_normalize(x) for x in value]
    return value


def _strict_equal(a: Any, b: Any) -> bool:
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        if a.keys() != b.keys():
            return False
        return all(_strict_equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        if len(a) != len(b):
            return False
        return all(_strict_equal(x, y) for x, y in zip(a, b))
    return bool(a == b)


def _validate_response(resp: Any) -> dict[str, Any]:
    if not isinstance(resp, dict):
        raise RuntimeError(f"invalid_response: response must be an object, got {{type(resp).__name__}}")
    msg = resp.get("message")
    if not isinstance(msg, dict) or msg.get("role") != "assistant":
        raise RuntimeError("invalid_response: message must be an object with role='assistant'")
    content = msg.get("content")
    if isinstance(content, list):
        if not all(isinstance(item, dict) for item in content):
            raise RuntimeError("invalid_response: message.content list elements must be objects")
    elif not isinstance(content, str):
        raise RuntimeError(f"invalid_response: message.content must be str or list, got {{type(content).__name__}}")
    fr = resp.get("finish_reasons")
    if fr is not None and (not isinstance(fr, list) or not all(isinstance(r, str) for r in fr)):
        raise RuntimeError(f"invalid_response: finish_reasons must be list[str], got {{fr!r}}")
    usage = resp.get("usage")
    if usage is not None:
        if not isinstance(usage, dict):
            raise RuntimeError("invalid_response: usage must be an object")
        for uk in ("input_tokens", "output_tokens"):
            if uk in usage and usage[uk] is not None:
                val = usage[uk]
                if isinstance(val, bool) or not isinstance(val, int) or val < 0:
                    raise RuntimeError(f"invalid_response: {{uk}} must be non-negative int")
    return dict(resp)


def run_once(
    inputs: dict[str, Any],
    session_state: dict[str, Any],
    recording: dict[str, Any],
    *,
    turn: int = 1,
    branch: str | None = None,
) -> dict[str, Any]:
    """Execute one turn of the exported Agent offline in strict replay mode."""
    captured_requests: list[dict[str, Any]] = []
    steps_used = 0

    def call_gateway(
        *,
        logical_node: str,
        request: dict[str, Any],
        turn: int,
        call_index: int,
    ) -> dict[str, Any]:
        nonlocal steps_used
        steps_used += 1
        if steps_used > MAX_STEPS:
            raise RuntimeError(f"limit_exceeded: exceeded max_steps={{MAX_STEPS}}")
        norm = _normalize(request)
        captured_requests.append(
            {{
                "logical_node": logical_node,
                "turn": turn,
                "call_index": call_index,
                "request": norm,
            }}
        )
        entries = list(recording.get("entries", []))
        if branch is not None:
            available = sorted({{str(e.get("branch", "default")) for e in entries}})
            if branch not in available:
                raise RuntimeError(
                    f"Replay miss: branch {{branch!r}} does not exist (available: {{available}})"
                )
        candidates = [
            e
            for e in entries
            if e.get("logical_node") == logical_node
            and (branch is None or e.get("branch") == branch)
        ]
        if not candidates:
            raise RuntimeError(
                f"Replay miss: no entry for logical_node={{logical_node!r}}, branch={{branch!r}}"
            )
        for e in candidates:
            tv = e.get("turn")
            if tv is not None and (isinstance(tv, bool) or not isinstance(tv, int)):
                raise RuntimeError(f"invalid_index_type: recording 'turn' must be int, got {{tv!r}}")
        turn_cands = [e for e in candidates if type(e.get("turn")) is int and e.get("turn") == turn]
        if not turn_cands:
            raise RuntimeError(
                f"Replay miss: no entry for logical_node={{logical_node!r}}, turn={{turn}}"
            )
        for e in turn_cands:
            cv = e.get("call_index")
            if cv is not None and (isinstance(cv, bool) or not isinstance(cv, int)):
                raise RuntimeError(f"invalid_index_type: recording 'call_index' must be int, got {{cv!r}}")
        idx_cands = [e for e in turn_cands if type(e.get("call_index")) is int and e.get("call_index") == call_index]
        if not idx_cands:
            raise RuntimeError(
                f"Replay miss: no entry for logical_node={{logical_node!r}}, call_index={{call_index}}"
            )
        matches = [e for e in idx_cands if _strict_equal(_normalize(e["request"]), norm)]
        if len(matches) == 1:
            return _validate_response(matches[0].get("response"))
        if len(matches) > 1:
            branches = sorted({{str(e.get("branch", "default")) for e in matches}})
            raise RuntimeError(f"Replay ambiguous: multiple branches match {{branches}}")
        raise RuntimeError(f"Replay miss in standalone export for {{logical_node!r}}: {{norm}}")

{indented_nodes}

{chr(10).join(output_lines)}

    new_state = {{k: (list(v) if isinstance(v, list) else v) for k, v in session_state.items()}}
{chr(10).join(commit_lines)}
    return {{
        "outputs": outputs,
        "state_before": session_state,
        "state_after": new_state,
        "state_delta": {{
            k: new_state[k][len(session_state.get(k, [])):]
            if isinstance(new_state[k], list) and isinstance(session_state.get(k, []), list)
            else new_state[k]
            for k in new_state
        }},
        "requests": captured_requests,
        "outbound_attempts": 0,
    }}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run exported Clearbox Agent offline")
    parser.add_argument("--questions", nargs="+", required=True, help="Ordered turn inputs")
    parser.add_argument("--branch", default=None, help="Optional recording branch")
    parser.add_argument("--recording", type=Path, default=HERE / "recording.json")
    args = parser.parse_args()

    recording = json.loads(args.recording.read_text(encoding="utf-8"))
    state: dict[str, Any] = {json.dumps({k: v["initial"] for k, v in plan.state.items() if v.get("scope") == "session"}, ensure_ascii=False)}
    results = []
    for idx, q in enumerate(args.questions, start=1):
        res = run_once({{"question": q}}, state, recording, turn=idx, branch=args.branch)
        state = res["state_after"]
        results.append(res)
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
'''

    # Mandatory syntax validation before writing export success artifacts (FIX-07)
    compile(main_py, str(output_dir / "main.py"), "exec")

    sanitized_plan = redact_value(plan.to_dict(), extra_literals=secret_literals)
    raw_recording = json.loads(recording_path.read_text(encoding="utf-8"))
    sanitized_recording = redact_value(raw_recording, extra_literals=secret_literals)

    (output_dir / "main.py").write_text(main_py, encoding="utf-8")
    (output_dir / "plan.json").write_text(
        json.dumps(sanitized_plan, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output_dir / "recording.json").write_text(
        json.dumps(sanitized_recording, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output_dir / "requirements.txt").write_text(
        "# Stdlib-only standalone native export (zero Clearbox or third-party dependencies)\n",
        encoding="utf-8",
    )
    (output_dir / "README.md").write_text(
        f"# Exported Clearbox Agent: {plan.agent_name}\n\n"
        f"- Plan hash: `{plan.plan_hash}`\n"
        f"- Compiler: `{plan.compiler_version}`\n\n"
        "## Run offline (zero Clearbox imports required)\n\n"
        "```bash\n"
        'python main.py --questions "我叫小明。" "我叫什么？" --branch A\n'
        "```\n",
        encoding="utf-8",
    )
    return output_dir
