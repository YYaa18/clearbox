"""Unit & fixture tests for packages/spec (M1-02 / ARCH-1)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from clearbox_spec import (
    IRValidationError,
    dump_agent_ir,
    dump_agent_ir_yaml,
    load_agent_ir,
    load_agent_ir_file,
    load_schema,
    roundtrip_agent_ir_yaml,
    validate_ir_dict,
)

ROOT = Path(__file__).resolve().parents[3]
F01_IR = ROOT / "fixtures" / "f01" / "agent.clearbox.yaml"
F02_DIR = ROOT / "fixtures" / "f02"


def test_f01_yaml_roundtrip_and_layout_invariance() -> None:
    ir = load_agent_ir_file(F01_IR)
    reloaded = roundtrip_agent_ir_yaml(ir)
    assert reloaded.semantic_dict() == ir.semantic_dict()
    assert reloaded.layout.nodes == ir.layout.nodes

    # Changing only layout preserves semantic representation
    raw = dump_agent_ir(ir)
    raw["layout"]["nodes"]["brain"] = {"x": 999, "y": -50}
    moved = load_agent_ir(yaml.safe_dump(raw, allow_unicode=True))
    assert moved.semantic_dict() == ir.semantic_dict()


def test_f02_all_invalid_variants() -> None:
    expected = json.loads((F02_DIR / "expected.json").read_text(encoding="utf-8"))
    schema = load_schema()
    checked = 0
    for variant in expected["variants"]:
        if "expected_error_code" not in variant:
            continue
        raw = yaml.safe_load((F02_DIR / variant["file"]).read_text(encoding="utf-8"))
        res = validate_ir_dict(raw, schema)
        assert not res.is_valid, f"Expected F02 variant {variant['id']} to fail validation"
        codes = {issue.code for issue in res.issues}
        assert variant["expected_error_code"] in codes, (
            f"Variant {variant['id']}: expected {variant['expected_error_code']}, got {res.to_dict()}"
        )
        # Every issue must include non-empty field_path, message, suggestion
        for issue in res.issues:
            assert issue.field_path.startswith("$")
            assert issue.message
            assert issue.suggestion
        checked += 1
    assert checked >= 13


def test_invalid_yaml_syntax_and_root_type() -> None:
    with pytest.raises(IRValidationError) as exc_info:
        load_agent_ir("apiVersion: [unclosed")
    assert exc_info.value.result.issues[0].code == "IR_SCHEMA_ERROR"

    schema = load_schema()
    res = validate_ir_dict(["not-a-dict"], schema)
    assert not res.is_valid
    assert res.issues[0].code == "IR_SCHEMA_ERROR"


def test_semantic_edge_cases_reserved_names_and_state_rules() -> None:
    base = yaml.safe_load(F01_IR.read_text(encoding="utf-8"))
    schema = load_schema()

    # Unknown resource
    bad_res = json.loads(json.dumps(base))
    bad_res["spec"]["resources"] = {}
    r1 = validate_ir_dict(bad_res, schema)
    assert any(i.code == "IR_UNKNOWN_RESOURCE" for i in r1.issues)

    # append on scalar Text state
    bad_upd = json.loads(json.dumps(base))
    bad_upd["spec"]["state"]["note"] = {
        "type": "Text",
        "scope": "session",
        "initial": "",
        "update": "append",
    }
    r2 = validate_ir_dict(bad_upd, schema)
    assert any(i.code == "IR_INVALID_STATE_UPDATE" for i in r2.issues)

    # Unknown state in read
    bad_read = json.loads(json.dumps(base))
    bad_read["spec"]["nodes"][0]["read"] = {"history": "no_such_state"}
    r3 = validate_ir_dict(bad_read, schema)
    assert any(i.code == "IR_UNKNOWN_STATE_REF" for i in r3.issues)

    # Reserved state name
    bad_name = json.loads(json.dumps(base))
    bad_name["spec"]["state"]["$input"] = {
        "type": "MessageList",
        "scope": "session",
        "initial": [],
        "update": "append",
    }
    r4 = validate_ir_dict(bad_name, schema)
    assert any(i.code == "IR_RESERVED_NAME_CONFLICT" for i in r4.issues)

    # Unreachable output & missing required input
    bad_edges = json.loads(json.dumps(base))
    bad_edges["spec"]["edges"] = [
        {"from": "memory.history", "to": "prompt.history"},
        {"from": "prompt.messages", "to": "brain.messages"},
    ]
    r5 = validate_ir_dict(bad_edges, schema)
    codes = {i.code for i in r5.issues}
    assert "IR_MISSING_REQUIRED_INPUT" in codes
    assert "IR_UNREACHABLE_OUTPUT" in codes

    # Unknown commit state
    bad_commit = json.loads(json.dumps(base))
    bad_commit["spec"]["commit"] = [{"to": "missing_state", "from": ["brain.reply"]}]
    r6 = validate_ir_dict(bad_commit, schema)
    assert any(i.code == "IR_UNKNOWN_STATE_REF" for i in r6.issues)

    # Invalid port ref in read
    bad_rport = json.loads(json.dumps(base))
    bad_rport["spec"]["nodes"][0]["read"] = {"nonexistent": "messages"}
    r7 = validate_ir_dict(bad_rport, schema)
    assert any(i.code == "IR_UNKNOWN_PORT_REF" for i in r7.issues)

    # Type mismatch in read
    bad_rtype = json.loads(json.dumps(base))
    bad_rtype["spec"]["state"]["text_state"] = {
        "type": "Text",
        "scope": "run",
        "initial": "",
        "update": "replace",
    }
    bad_rtype["spec"]["nodes"][0]["read"] = {"history": "text_state"}
    r8 = validate_ir_dict(bad_rtype, schema)
    assert any(i.code == "IR_TYPE_MISMATCH" for i in r8.issues)

    # YAML dump helper smoke check
    ir = load_agent_ir_file(F01_IR)
    text = dump_agent_ir_yaml(ir)
    assert "记住名字" in text
    assert "clearbox/v1" in text
