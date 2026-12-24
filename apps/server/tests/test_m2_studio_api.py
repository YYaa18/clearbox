"""End-to-end API tests for M2 first vertical slice: M2-01, 02, 04, 05, 10, 11, NFR-06, DOD-03."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
import yaml
from fastapi.testclient import TestClient

from clearbox_server.app import create_app
from clearbox_server.compiler import compile_agent_ir
from clearbox_server.engine import OrchestratorEngine
from clearbox_server.gateway import ModelGateway, RecordingBook
from clearbox_server.state import LocalDatabase
from clearbox_server.worker_manager import WorkerManager
from clearbox_spec import load_agent_ir

ROOT = Path(__file__).resolve().parents[3]
F01_REC = ROOT / "fixtures" / "f01" / "recording.json"


def _custom_id_f01_ir(
    *, temperature: float = 0.0, system: str = "只根据对话回答。"
) -> dict[str, Any]:
    return {
        "apiVersion": "clearbox/v1",
        "kind": "Agent",
        "metadata": {"name": "自定义节点实验"},
        "spec": {
            "inputs": {"question": "Text"},
            "outputs": {"answer": "Message"},
            "state": {
                "messages": {
                    "type": "MessageList",
                    "scope": "session",
                    "initial": [],
                    "update": "append",
                }
            },
            "limits": {"max_steps": 32, "timeout_ms": 30000},
            "nodes": [
                {
                    "id": "mem_custom",
                    "capability": "memory.buffer",
                    "impl": "native/buffer",
                    "config": {},
                    "read": {"history": "messages"},
                },
                {
                    "id": "tpl_custom",
                    "capability": "prompt.template",
                    "impl": "native/template",
                    "config": {"system": system},
                },
                {
                    "id": "llm_custom",
                    "capability": "model.chat",
                    "impl": "native/chat",
                    "config": {"model": "models/lesson-chat", "temperature": temperature},
                },
            ],
            "edges": [
                {"from": "$input.question", "to": "tpl_custom.question"},
                {"from": "mem_custom.history", "to": "tpl_custom.history"},
                {"from": "tpl_custom.messages", "to": "llm_custom.messages"},
                {"from": "llm_custom.reply", "to": "$output.answer"},
            ],
            "commit": [{"to": "messages", "from": ["tpl_custom.current_user", "llm_custom.reply"]}],
            "resources": {
                "models/lesson-chat": {"kind": "chat", "profile": "lesson-chat-v1"},
            },
        },
        "layout": {
            "nodes": {
                "mem_custom": {"x": 20, "y": 190},
                "tpl_custom": {"x": 280, "y": 60},
                "llm_custom": {"x": 540, "y": 60},
            },
            "blocks": [],
        },
    }


@pytest.fixture
def studio_client(tmp_path: Path) -> TestClient:
    app = create_app(db_path=tmp_path / "studio.sqlite")
    with TestClient(app) as client:
        yield client


def test_m2_catalog_bilingual_metadata_dod_03(studio_client: TestClient) -> None:
    res = studio_client.get("/api/catalog")
    assert res.status_code == 200
    data = res.json()
    assert len(data["nodes"]) >= 4
    for node in data["nodes"]:
        assert node["display"]["title"]["zh"] and node["display"]["title"]["en"]
        assert node["display"]["beginner_desc"]["zh"] and node["display"]["beginner_desc"]["en"]
        for port in list(node["inputs"].values()) + list(node["outputs"].values()):
            assert port["description"]["zh"] and port["description"]["en"]
        for prop in (node["config_schema"].get("properties") or {}).values():
            xcb = prop["x-clearbox"]
            assert xcb["label"]["zh"] and xcb["label"]["en"]
            assert xcb["description"]["zh"] and xcb["description"]["en"]
    assert any(r["id"] == "f01-remember-name" for r in data["recordings"])
    assert any(p["id"] == "f01" for p in data["presets"])


@pytest.mark.worker
def test_m2_01_and_m2_10_custom_ids_a1_a2_b1_and_immutable_provenance(
    studio_client: TestClient,
) -> None:
    ir = _custom_id_f01_ir()

    # Bindings resolve uniquely even though node ID is 'llm_custom' instead of 'brain'
    bres = studio_client.post(
        "/api/bindings/resolve",
        json={"ir": ir, "recording_id": "f01-remember-name", "node_bindings": {}},
    )
    assert bres.status_code == 200
    bdata = bres.json()
    assert bdata["ambiguous"] == []
    assert bdata["resolved"]["llm_custom"] == {
        "logical_node": "brain",
        "binding_source": "unique_capability",
    }

    # A1
    r1 = studio_client.post(
        "/api/studio/run",
        json={
            "ir": ir,
            "recording_id": "f01-remember-name",
            "branch": "A",
            "session_id": "S_A",
            "question": "我叫小明。",
        },
    ).json()
    assert r1["status"] == "succeeded"
    assert r1["outputs"]["answer"]["content"] == "记住了。"
    assert r1["initial_session_version"] == 0 and r1["final_session_version"] == 1
    assert r1["outbound_attempts"] == 0
    assert r1["binding_map"]["llm_custom"]["logical_node"] == "brain"

    # A2
    r2 = studio_client.post(
        "/api/studio/run",
        json={
            "ir": ir,
            "recording_id": "f01-remember-name",
            "branch": "A",
            "session_id": "S_A",
            "question": "我叫什么？",
        },
    ).json()
    assert r2["status"] == "succeeded"
    assert r2["outputs"]["answer"]["content"] == "小明。"
    assert r2["initial_session_version"] == 1 and r2["final_session_version"] == 2
    assert r2["outbound_attempts"] == 0

    # Provenance traces system -> tpl_custom, history -> mem_custom (v1), user -> $input.question
    req2 = r2["captured_requests"][0]
    prov = req2["provenance"]
    sys_span = next(p for p in prov if p["source_kind"] == "system_prompt")
    assert sys_span["origin_node_id"] == "tpl_custom"
    assert sys_span["origin_field"] == "config.system"
    hist_spans = [p for p in prov if p["source_kind"] == "history_message"]
    assert len(hist_spans) == 2
    assert hist_spans[0]["origin_node_id"] == "mem_custom"
    assert hist_spans[0]["session_version"] == 1
    assert hist_spans[0]["history_index"] == 0
    user_span = next(p for p in prov if p["source_kind"] == "user_input")
    assert user_span["origin_node_id"] == "$input"
    assert user_span["origin_port"] == "question"

    # B1 (fresh session -> isolated)
    r3 = studio_client.post(
        "/api/studio/run",
        json={
            "ir": ir,
            "recording_id": "f01-remember-name",
            "branch": "B",
            "session_id": "S_B",
            "question": "我叫什么？",
        },
    ).json()
    assert r3["status"] == "succeeded"
    assert r3["outputs"]["answer"]["content"] == "没有名字信息。"
    assert r3["initial_session_version"] == 0 and r3["final_session_version"] == 1

    # Immutable snapshot persists in DB even after user inspects past run separately (M2-10)
    detail = studio_client.get(f"/api/runs/{r2['run_id']}").json()
    assert detail["ir_snapshot"]["spec"]["nodes"][1]["id"] == "tpl_custom"
    assert detail["ir_snapshot"]["spec"]["nodes"][1]["config"]["system"] == "只根据对话回答。"
    assert len(detail["captured_requests"]) == 1
    assert detail["captured_requests"][0]["request"]["messages"][1]["content"] == "我叫小明。"


@pytest.mark.worker
def test_m2_01_ambiguous_recording_requires_explicit_choice(tmp_path: Path) -> None:
    rec_data = json.loads(F01_REC.read_text(encoding="utf-8"))
    rec_data["bindings"]["critic"] = {"capability": "model.chat", "impl": "native/chat"}
    extra_entry = json.loads(json.dumps(rec_data["entries"][0]))
    extra_entry["id"] = "critic-a1"
    extra_entry["logical_node"] = "critic"
    rec_data["entries"].append(extra_entry)
    rec = RecordingBook(
        recording_id="ambig",
        version="1",
        entries=rec_data["entries"],
        bindings=rec_data["bindings"],
    )

    d = _custom_id_f01_ir()
    plan = compile_agent_ir(load_agent_ir(yaml.safe_dump(d, allow_unicode=True)))

    db = LocalDatabase(tmp_path / "ambig.sqlite")
    wm = WorkerManager()
    wm.ensure_started("native")
    try:
        eng = OrchestratorEngine(db=db, workers=wm)
        r_amb = eng.run(
            plan=plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="AMB",
        )
        assert r_amb.status == "failed"
        assert r_amb.error is not None
        assert r_amb.error["error_type"] == "recording_binding_ambiguous"
        assert r_amb.error["first_diff"]["expected"] == ["brain", "critic"]
        assert r_amb.dispatched_nodes == []
        assert db.get_session("default", "AMB").version == 0

        # Explicit binding succeeds!
        r_ok = eng.run(
            plan=plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(
                mode="replay", recording=rec, branch="A", node_bindings={"llm_custom": "brain"}
            ),
            session_id="AMB",
        )
        assert r_ok.status == "succeeded"
        assert r_ok.outputs is not None
        assert r_ok.outputs["answer"]["content"] == "记住了。"
    finally:
        wm.shutdown_all()
        db.close()


@pytest.mark.worker
def test_m2_02_04_05_11_edge_checks_temperature_miss_and_yaml_roundtrip(
    studio_client: TestClient,
) -> None:
    # M2-02: Message -> Text & duplicate scalar blocked
    bad_type = studio_client.post(
        "/api/ir/check-edge",
        json={"source_type": "Message", "target_type": "Text"},
    ).json()
    assert not bad_type["allowed"] and bad_type["reason"] == "type_mismatch"

    dup = studio_client.post(
        "/api/ir/check-edge",
        json={
            "source_type": "Text",
            "target_type": "Text",
            "target_is_scalar": True,
            "existing_sources": ["$input.question"],
        },
    ).json()
    assert not dup["allowed"] and dup["reason"] == "duplicate_scalar_input"

    # M2-04: Out-of-range temperature blocked at compile time (422)
    bad_temp_ir = _custom_id_f01_ir(temperature=3.0)
    r_422 = studio_client.post(
        "/api/studio/run",
        json={"ir": bad_temp_ir, "recording_id": "f01-remember-name", "question": "我叫小明。"},
    )
    assert r_422.status_code == 422

    # M2-11: temperature=0.5 triggers replay_miss with first_diff and 0 outbound calls
    miss_ir = _custom_id_f01_ir(temperature=0.5)
    r_miss = studio_client.post(
        "/api/studio/run",
        json={
            "ir": miss_ir,
            "recording_id": "f01-remember-name",
            "branch": "A",
            "session_id": "S_MISS",
            "question": "我叫小明。",
        },
    ).json()
    assert r_miss["status"] == "failed"
    assert r_miss["error"]["error_type"] == "replay_miss"
    assert r_miss["error"]["first_diff"]["path"] == "$.temperature"
    assert r_miss["outbound_attempts"] == 0

    # Save copy preserving temperature=0.5 (M2-05 / M2-11)
    saved = studio_client.post(
        "/api/agents",
        json={"name": "温度 0.5 副本", "ir": miss_ir, "recording_id": "f01-remember-name"},
    ).json()
    assert saved["agent_id"]
    listed = studio_client.get("/api/agents").json()["agents"]
    assert any(a["agent_id"] == saved["agent_id"] for a in listed)

    # Export YAML -> validate/re-import preserves IDs, layout, config, edges, plan_hash
    reloaded = studio_client.post("/api/ir/validate", json={"yaml": saved["yaml"]}).json()
    assert reloaded["valid"] is True
    assert reloaded["ir"]["layout"]["nodes"]["llm_custom"] == {"x": 540, "y": 60}
    assert reloaded["ir"]["spec"]["nodes"][2]["config"]["temperature"] == 0.5


def test_nfr_06_loopback_host_and_origin_guard(studio_client: TestClient) -> None:
    bad_host = studio_client.get("/health", headers={"host": "evil.example.com"})
    assert bad_host.status_code == 403
    assert bad_host.json()["error_type"] == "forbidden_host"

    bad_origin = studio_client.post(
        "/api/agents",
        headers={"origin": "https://evil.example.com"},
        json={"name": "blocked", "ir": _custom_id_f01_ir()},
    )
    assert bad_origin.status_code == 403
    assert bad_origin.json()["error_type"] == "forbidden_origin"
