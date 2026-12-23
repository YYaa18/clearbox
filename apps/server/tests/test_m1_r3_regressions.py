"""Regression tests reproducing every finding from M1 r2 independent re-check (v0.1.0-m1-r2 -> r3)."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
import yaml

from clearbox_canonical_types import validate_gen_ai_event
from clearbox_plugin_sdk import verify_plugin_contracts
from clearbox_server.compiler import compile_agent_ir
from clearbox_server.engine import OrchestratorEngine
from clearbox_server.exporter import export_minimal_python
from clearbox_server.gateway import ModelGateway, RecordingBook, ReplayMissError
from clearbox_server.state import LocalDatabase
from clearbox_server.worker_manager import WorkerManager
from clearbox_spec import (
    IRValidationError,
    dump_agent_ir,
    load_agent_ir,
    load_agent_ir_file,
    load_schema,
    validate_ir_dict,
)

ROOT = Path(__file__).resolve().parents[3]
F01_IR = ROOT / "fixtures" / "f01" / "agent.clearbox.yaml"
F01_REC = ROOT / "fixtures" / "f01" / "recording.json"


@pytest.fixture
def isolated_workers() -> WorkerManager:
    wm = WorkerManager()
    wm.ensure_started("native")
    try:
        yield wm
    finally:
        wm.shutdown_all()


# --- S2 (FATAL, M1-07): Cross-session / cross-project / mismatched retry must be rejected ---


@pytest.mark.worker
def test_r3_s2_cross_session_retry_cannot_overwrite_other_session(
    tmp_path: Path, isolated_workers: WorkerManager
) -> None:
    db_path = tmp_path / "s2.sqlite"
    db = LocalDatabase(db_path)
    plan = compile_agent_ir(load_agent_ir_file(F01_IR))
    rec = RecordingBook.from_file(F01_REC)
    eng = OrchestratorEngine(db=db, workers=isolated_workers)
    try:
        # Session A -> version 1 ("我叫小明。", "记住了。")
        a1 = eng.run(
            plan=plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="A",
        )
        assert a1.status == "succeeded" and a1.final_session_version == 1

        # Session B -> version 1 ("我叫什么？", "没有名字信息。")
        b1 = eng.run(
            plan=plan,
            inputs={"question": "我叫什么？"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="B"),
            session_id="B",
        )
        assert b1.status == "succeeded" and b1.final_session_version == 1
        b1_before = db.get_session("default", "B").data["messages"]

        # Session A attempt 2 fails at gateway
        a2_fail = eng.run(
            plan=plan,
            inputs={"question": "我叫什么？"},
            gateway=ModelGateway(
                mode="replay", recording=rec, branch="A", fault_injection="gateway_error"
            ),
            session_id="A",
        )
        assert a2_fail.status == "failed"

        # Retry A's failed run targeting session B (SAME version 1!) -> MUST be rejected with 0 dispatch!
        bad_retry = eng.run(
            plan=plan,
            inputs={"question": "我叫什么？"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="B",
            retry_of_run_id=a2_fail.run_id,
        )
        assert bad_retry.status == "failed"
        assert bad_retry.dispatched_nodes == []
        assert bad_retry.error is not None
        assert bad_retry.error["error_type"] == "retry_target_mismatch"
    finally:
        db.close()

    # Reopen DB from disk and verify session B is 100% intact!
    db2 = LocalDatabase(db_path)
    try:
        b_after = db2.get_session("default", "B")
        assert b_after.version == 1
        assert b_after.data["messages"] == b1_before
        a_after = db2.get_session("default", "A")
        assert a_after.version == 1
    finally:
        db2.close()


# --- S1 (BLOCKER, DOD-04 / NFR-08): Synthetic secret redacted in success RunResult & CLI JSON ---


@pytest.mark.worker
def test_r3_s1_success_output_redacts_synthetic_secret(
    tmp_path: Path, isolated_workers: WorkerManager
) -> None:
    marker = "cb_test_" + "secret_" + "SuccessPath99"
    rec_data = json.loads(F01_REC.read_text(encoding="utf-8"))
    rec_data["entries"][0]["response"]["message"]["content"] = f"记住啦 {marker}"
    rec_path = tmp_path / "rec_s1.json"
    rec_path.write_text(json.dumps(rec_data, ensure_ascii=False), encoding="utf-8")

    db_path = tmp_path / "s1.sqlite"
    db = LocalDatabase(db_path, secret_literals=(marker,))
    plan = compile_agent_ir(load_agent_ir_file(F01_IR))
    try:
        res = OrchestratorEngine(db=db, workers=isolated_workers, secret_literals=(marker,)).run(
            plan=plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(
                mode="replay",
                recording=RecordingBook.from_file(rec_path),
                branch="A",
                secret_literals=(marker,),
            ),
            session_id="S1",
        )
        assert res.status == "succeeded"
        serialized = json.dumps(res.to_dict(), ensure_ascii=False)
        assert marker not in serialized
        assert marker not in json.dumps(res.trace_events, ensure_ascii=False)
    finally:
        db.close()

    assert marker.encode("utf-8") not in db_path.read_bytes()


# --- 3.1 (SEVERE, M1-06 / M1-07 / NFR-10): SQLite write-lock wait respects timeout & cancel ---


@pytest.mark.worker
def test_r3_3_1_write_lock_timeout_and_cancel(
    tmp_path: Path, isolated_workers: WorkerManager
) -> None:
    db_path = tmp_path / "lock.sqlite"
    db = LocalDatabase(db_path)
    rec = RecordingBook.from_file(F01_REC)

    def _hold_lock(duration_s: float, ready: threading.Event) -> None:
        conn = sqlite3.connect(str(db_path), isolation_level=None)
        conn.execute("BEGIN IMMEDIATE")
        ready.set()
        try:
            time.sleep(duration_s)
        finally:
            conn.execute("ROLLBACK")
            conn.close()

    try:
        # 1. Timeout 100ms while lock held 320ms -> MUST return timed_out, version 0, duration >= 100ms
        d_to = dump_agent_ir(load_agent_ir_file(F01_IR))
        d_to["spec"]["limits"]["timeout_ms"] = 100
        plan_to = compile_agent_ir(load_agent_ir(yaml.safe_dump(d_to, allow_unicode=True)))

        ready1 = threading.Event()
        holder1: list[threading.Thread] = []

        def _lock_before_commit_1() -> None:
            t = threading.Thread(target=_hold_lock, args=(0.32, ready1))
            t.start()
            holder1.append(t)
            ready1.wait(timeout=2.0)

        t0 = time.monotonic()
        res_to = OrchestratorEngine(db=db, workers=isolated_workers).run(
            plan=plan_to,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="LOCK_TO",
            before_commit_hook=_lock_before_commit_1,
        )
        wall_ms = (time.monotonic() - t0) * 1000.0
        for t in holder1:
            t.join()
        assert res_to.status == "timed_out"
        assert res_to.duration_ms >= 95.0
        assert wall_ms >= 95.0
        assert db.get_session("default", "LOCK_TO").version == 0

        # 2. Timeout 2000ms, cancel after 70ms while lock held 320ms -> MUST return cancelled, version 0
        d_c = dump_agent_ir(load_agent_ir_file(F01_IR))
        d_c["spec"]["limits"]["timeout_ms"] = 2000
        plan_c = compile_agent_ir(load_agent_ir(yaml.safe_dump(d_c, allow_unicode=True)))
        cancel_ev = threading.Event()
        ready2 = threading.Event()
        holder2: list[threading.Thread] = []

        def _lock_and_cancel() -> None:
            t = threading.Thread(target=_hold_lock, args=(0.32, ready2))
            t.start()
            holder2.append(t)
            ready2.wait(timeout=2.0)
            threading.Timer(0.07, cancel_ev.set).start()

        res_c = OrchestratorEngine(db=db, workers=isolated_workers).run(
            plan=plan_c,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="LOCK_CANCEL",
            cancel_event=cancel_ev,
            before_commit_hook=_lock_and_cancel,
        )
        for t in holder2:
            t.join()
        assert res_c.status == "cancelled"
        assert db.get_session("default", "LOCK_CANCEL").version == 0

        # 3. Positive control: lock released early (40ms < 2000ms) -> MUST succeed!
        ready3 = threading.Event()
        holder3: list[threading.Thread] = []

        def _lock_brief() -> None:
            t = threading.Thread(target=_hold_lock, args=(0.04, ready3))
            t.start()
            holder3.append(t)
            ready3.wait(timeout=2.0)

        res_ok = OrchestratorEngine(db=db, workers=isolated_workers).run(
            plan=plan_c,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="LOCK_OK",
            before_commit_hook=_lock_brief,
        )
        for t in holder3:
            t.join()
        assert res_ok.status == "succeeded"
        assert db.get_session("default", "LOCK_OK").version == 1
    finally:
        db.close()


# --- 3.2 (SEVERE, M1-02): Invalid IR caught at compile time ---


def test_r3_3_2_compile_rejects_replace_mismatch_unknown_cap_and_cap_impl_mismatch() -> None:
    schema = load_schema()
    base = yaml.safe_load(F01_IR.read_text(encoding="utf-8"))

    # 1. messages.update=replace with two Message sources -> rejected at validation/compile
    rep_bad = json.loads(json.dumps(base))
    rep_bad["spec"]["state"]["messages"]["update"] = "replace"
    r1 = validate_ir_dict(rep_bad, schema)
    assert not r1.is_valid
    assert any(i.code in {"IR_TYPE_MISMATCH", "IR_INVALID_COMMIT"} for i in r1.issues)

    # 2. Unknown capability with valid impl -> rejected at compile time
    unk_cap = json.loads(json.dumps(base))
    unk_cap["spec"]["nodes"][0]["capability"] = "memory.unknown"
    with pytest.raises(IRValidationError) as exc_cap:
        compile_agent_ir(load_agent_ir(yaml.safe_dump(unk_cap, allow_unicode=True)))
    assert any(i.code == "IR_UNKNOWN_CAPABILITY" for i in exc_cap.value.result.issues)

    # 3. Valid capability paired with mismatched impl -> rejected at compile time
    mismatch = json.loads(json.dumps(base))
    mismatch["spec"]["nodes"][0]["impl"] = "native/template"
    with pytest.raises(IRValidationError) as exc_mm:
        compile_agent_ir(load_agent_ir(yaml.safe_dump(mismatch, allow_unicode=True)))
    assert any(i.code == "IR_CAPABILITY_IMPL_MISMATCH" for i in exc_mm.value.result.issues)


# --- 3.3 (SEVERE, ARCH-3 / M1-05 / NFR-10): Started events & malformed responses ---


@pytest.mark.worker
def test_r3_3_3_started_event_valid_and_malformed_responses_fail_honestly(
    tmp_path: Path, isolated_workers: WorkerManager
) -> None:
    db = LocalDatabase(tmp_path / "ev.sqlite")
    plan = compile_agent_ir(load_agent_ir_file(F01_IR))
    rec = RecordingBook.from_file(F01_REC)
    eng = OrchestratorEngine(db=db, workers=isolated_workers)
    try:
        # Normal run: BOTH started AND finished gen_ai.chat events pass validate_gen_ai_event
        ok = eng.run(
            plan=plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="EV_OK",
        )
        assert ok.status == "succeeded"
        llm_started = [e for e in ok.trace_events if e["event_type"] == "gen_ai.chat.started"]
        llm_finished = [e for e in ok.trace_events if e["event_type"] == "gen_ai.chat.finished"]
        assert len(llm_started) == 1 and len(llm_finished) == 1
        assert validate_gen_ai_event(llm_started[0]["payload"], is_error=False) == []
        assert validate_gen_ai_event(llm_finished[0]["payload"], is_error=False) == []

        # Malformed responses: content=42, finish_reasons=5, role="user"
        for label, mutator in (
            ("non_str_content", lambda r: r["message"].__setitem__("content", 42)),
            ("bad_finish_reasons", lambda r: r.__setitem__("finish_reasons", 5)),
            ("bad_role_user", lambda r: r["message"].__setitem__("role", "user")),
        ):
            data = json.loads(F01_REC.read_text(encoding="utf-8"))
            mutator(data["entries"][0]["response"])
            bad_rec_path = tmp_path / f"bad_{label}.json"
            bad_rec_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            bad_res = eng.run(
                plan=plan,
                inputs={"question": "我叫小明。"},
                gateway=ModelGateway(
                    mode="replay", recording=RecordingBook.from_file(bad_rec_path), branch="A"
                ),
                session_id=f"EV_{label}",
            )
            assert bad_res.status == "failed", f"{label} should fail"
            assert bad_res.error is not None and bad_res.error["error_type"] == "invalid_response"
            starts = [e for e in bad_res.trace_events if e["event_type"] == "gen_ai.chat.started"]
            fins = [e for e in bad_res.trace_events if e["event_type"] == "gen_ai.chat.finished"]
            assert len(starts) == 1 and len(fins) == 1, f"{label} must emit paired start+finish"
            assert fins[0]["status"] == "failed"
            assert validate_gen_ai_event(fins[0]["payload"], is_error=True) == []
            assert db.get_session("default", f"EV_{label}").version == 0
    finally:
        db.close()


# --- 3.4 (IMPORTANT, M1-08 / DOD-03): Branch ambiguity independent of recording order ---


def test_r3_3_4_branch_ambiguity_order_independent() -> None:
    base_data = json.loads(F01_REC.read_text(encoding="utf-8"))
    dup_entry = json.loads(json.dumps(base_data["entries"][0]))
    dup_entry["id"] = "f01-a1-alt"
    dup_entry["branch"] = "ALT"
    dup_entry["response"]["message"]["content"] = "另一分支"

    req = {
        "logical_node": "brain",
        "turn": 1,
        "call_index": 0,
        "request": {
            "model": "lesson-chat-v1",
            "temperature": 0,
            "messages": [
                {"role": "system", "content": "只根据对话回答。"},
                {"role": "user", "content": "我叫小明。"},
            ],
            "tools": [],
        },
    }

    for order_name, entries in (
        ("A_first", [base_data["entries"][0], dup_entry]),
        ("ALT_first", [dup_entry, base_data["entries"][0]]),
    ):
        book = RecordingBook(recording_id=order_name, version="1", entries=entries)
        gw = ModelGateway(mode="replay", recording=book, branch=None)
        with pytest.raises(ReplayMissError, match="ambiguous"):
            gw.chat(req)
        assert gw.outbound_attempts == 0

        # Explicit branches still resolve unambiguously regardless of order!
        resp_a, _ = ModelGateway(mode="replay", recording=book, branch="A").chat(req)
        resp_alt, _ = ModelGateway(mode="replay", recording=book, branch="ALT").chat(req)
        assert resp_a["message"]["content"] == "记住了。"
        assert resp_alt["message"]["content"] == "另一分支"


# --- 3.5 (IMPORTANT, ARCH-2): Contract test rejects chat template dropping all messages ---


def test_r3_3_5_contract_suite_rejects_chat_template_dropping_messages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = "tmp_drop_msgs_plugin"
    pdir = tmp_path / mod
    pdir.mkdir()
    (pdir / f"{mod}.py").write_text(
        "from typing import Any\n"
        "from clearbox_canonical_types import IdentityConverter, MessageList\n"
        "from clearbox_plugin_sdk import NodeContext, node\n"
        "CONVERTERS = {'MessageList': IdentityConverter('MessageList'), 'Message': IdentityConverter('Message')}\n"
        "@node(id='t/chat', capability='model.chat', outputs={'reply': ('Message','r','r')}, "
        "title_zh='c', title_en='c', beginner_desc_zh='b', beginner_desc_en='b')\n"
        "def execute(messages: MessageList, ctx: NodeContext | None = None) -> dict[str, Any]:\n"
        "    return {'reply': {'role': 'assistant', 'content': 'ok'}}\n"
        "def trace_fn(*, node_id, execution_id, inputs, config, outputs):\n"
        "    return {'clearbox.node_id': node_id, 'clearbox.capability': 'model.chat'}\n",
        encoding="utf-8",
    )
    # Template drops ALL input messages by passing "messages": []
    (pdir / "chat.py.j2").write_text(
        "_resp = call_gateway(logical_node={{ node_id | tojson }}, "
        'request={"model": "m", "temperature": 0.0, "messages": [], "tools": []}, '
        "turn=turn, call_index=0)\n"
        '{{ output_var }} = {"reply": dict(_resp["message"])}\n',
        encoding="utf-8",
    )
    (pdir / "plugin.yaml").write_text(
        f"id: {mod}\nversion: 0.1.0\nruntime:\n  language: python\nprovides:\n"
        f"  - node: t/chat\n    capability: model.chat\n"
        f"    display: {{title: {{zh: c, en: c}}, beginner_desc: {{zh: b, en: b}}}}\n"
        f"    inputs: {{messages: {{type: MessageList}}}}\n"
        f"    outputs: {{reply: {{type: Message}}}}\n"
        f"    config_schema: {{type: object, properties: {{}}, additionalProperties: false}}\n"
        f"    executor: {mod}:execute\n    converters: {mod}:CONVERTERS\n"
        f"    trace_mapping: {mod}:trace_fn\n    codegen: chat.py.j2\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(pdir))
    sys.modules.pop(mod, None)
    report = verify_plugin_contracts(
        pdir,
        sample_inputs={"t/chat": {"messages": [{"role": "user", "content": "hi"}]}},
        sample_configs={"t/chat": {}},
    )
    assert not report.passed, "Contract suite MUST reject chat template that drops input messages!"


# --- 3.6: Export strict parity on temperature=false, max_steps=2, malformed responses ---


def test_r3_3_6_export_rejects_bool_temp_step_limit_and_malformed_response(tmp_path: Path) -> None:
    plan = compile_agent_ir(load_agent_ir_file(F01_IR))

    # 1. Recording temperature=false must NOT match request temperature=0.0
    rec_bool = json.loads(F01_REC.read_text(encoding="utf-8"))
    rec_bool["entries"][0]["request"]["temperature"] = False
    p_bool = tmp_path / "rec_bool.json"
    p_bool.write_text(json.dumps(rec_bool, ensure_ascii=False), encoding="utf-8")
    out_bool = export_minimal_python(
        plan=plan, recording_path=p_bool, output_dir=tmp_path / "e_bool"
    )
    r_bool = subprocess.run(
        [sys.executable, str(out_bool / "main.py"), "--questions", "我叫小明。", "--branch", "A"],
        capture_output=True,
        text=True,
        cwd=str(out_bool),
        check=False,
    )
    assert r_bool.returncode != 0

    # 2. max_steps=2 must fail inside standalone export too
    d2 = dump_agent_ir(load_agent_ir_file(F01_IR))
    d2["spec"]["limits"]["max_steps"] = 2
    p2 = compile_agent_ir(load_agent_ir(yaml.safe_dump(d2, allow_unicode=True)))
    out_step = export_minimal_python(
        plan=p2, recording_path=F01_REC, output_dir=tmp_path / "e_step"
    )
    r_step = subprocess.run(
        [sys.executable, str(out_step / "main.py"), "--questions", "我叫小明。", "--branch", "A"],
        capture_output=True,
        text=True,
        cwd=str(out_step),
        check=False,
    )
    assert r_step.returncode != 0
    assert "limit_exceeded" in r_step.stderr

    # 3. Malformed response content=42 must fail inside standalone export too
    rec_bad = json.loads(F01_REC.read_text(encoding="utf-8"))
    rec_bad["entries"][0]["response"]["message"]["content"] = 42
    p_bad = tmp_path / "rec_bad.json"
    p_bad.write_text(json.dumps(rec_bad, ensure_ascii=False), encoding="utf-8")
    out_bad = export_minimal_python(plan=plan, recording_path=p_bad, output_dir=tmp_path / "e_bad")
    r_bad = subprocess.run(
        [sys.executable, str(out_bad / "main.py"), "--questions", "我叫小明。", "--branch", "A"],
        capture_output=True,
        text=True,
        cwd=str(out_bad),
        check=False,
    )
    assert r_bad.returncode != 0


# --- M2-10 prep: Unconnected sibling prompt node provenance must NOT leak into brain request ---


@pytest.mark.worker
def test_r3_provenance_isolated_to_upstream_nodes(
    tmp_path: Path, isolated_workers: WorkerManager
) -> None:
    d = dump_agent_ir(load_agent_ir_file(F01_IR))
    d["spec"]["outputs"]["other_msg"] = "Message"
    d["spec"]["nodes"].append(
        {
            "id": "other",
            "capability": "prompt.template",
            "impl": "native/template",
            "config": {"system": "UNRELATED OTHER SYSTEM"},
        }
    )
    d["spec"]["edges"].append({"from": "$input.question", "to": "other.question"})
    d["spec"]["edges"].append({"from": "other.current_user", "to": "$output.other_msg"})
    plan = compile_agent_ir(load_agent_ir(yaml.safe_dump(d, allow_unicode=True)))

    db = LocalDatabase(tmp_path / "prov.sqlite")
    rec = RecordingBook.from_file(F01_REC)
    try:
        res = OrchestratorEngine(db=db, workers=isolated_workers).run(
            plan=plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="PROV",
        )
        assert res.status == "succeeded"
        prov = res.captured_requests[0]["provenance"]
        assert prov, "Expected prompt provenance linked to brain request"
        assert all(p["node_id"] == "prompt" for p in prov), (
            f"Unconnected sibling node leaked into brain provenance: {prov}"
        )
    finally:
        db.close()


# --- 3.7: Pure Schema constraint coverage (kind, additionalProperties, node ID, loop positive) ---


def test_r3_3_7_extra_schema_constraints() -> None:
    schema = load_schema()
    base = yaml.safe_load(F01_IR.read_text(encoding="utf-8"))

    # Missing kind
    no_kind = json.loads(json.dumps(base))
    no_kind.pop("kind")
    assert any(i.code == "IR_SCHEMA_ERROR" for i in validate_ir_dict(no_kind, schema).issues)

    # Top-level additionalProperties
    extra_top = json.loads(json.dumps(base))
    extra_top["unexpected"] = True
    assert any(i.code == "IR_SCHEMA_ERROR" for i in validate_ir_dict(extra_top, schema).issues)

    # Invalid node ID pattern (contains space / dot)
    bad_id = json.loads(json.dumps(base))
    bad_id["spec"]["nodes"][0]["id"] = "bad node!"
    assert any(i.code == "IR_SCHEMA_ERROR" for i in validate_ir_dict(bad_id, schema).issues)

    # Positive flow.loop max_iterations validation
    good_loop = json.loads(json.dumps(base))
    good_loop["spec"]["nodes"].append(
        {
            "id": "looper",
            "capability": "flow.loop",
            "impl": "native/loop",
            "config": {"max_iterations": 2},
        }
    )
    good_loop["spec"]["edges"] = [
        {"from": "$input.question", "to": "prompt.question"},
        {"from": "memory.history", "to": "prompt.history"},
        {"from": "prompt.messages", "to": "looper.input"},
        {"from": "looper.output", "to": "brain.messages"},
        {"from": "brain.reply", "to": "$output.answer"},
    ]
    assert validate_ir_dict(good_loop, schema).is_valid
