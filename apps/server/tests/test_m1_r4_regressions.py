"""Regression tests reproducing every finding from M1 r3 independent re-check (v0.1.0-m1-r3 -> r4)."""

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

from clearbox_plugin_sdk import verify_plugin_contracts
from clearbox_server.compiler import compile_agent_ir
from clearbox_server.engine import OrchestratorEngine
from clearbox_server.exporter import export_minimal_python
from clearbox_server.gateway import ModelGateway, RecordingBook, ReplayMissError
from clearbox_server.state import LocalDatabase
from clearbox_server.worker_manager import WorkerManager
from clearbox_spec import (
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


# --- 3.1 (SEVERE, M1-05 / M1-06 / M1-07 / NFR-10): Long 6s SQLite write lock ---


@pytest.mark.worker
def test_r4_3_1_long_write_lock_returns_terminal_and_recovers_after_unlock(
    tmp_path: Path, isolated_workers: WorkerManager
) -> None:
    db_path = tmp_path / "long_lock.sqlite"
    db = LocalDatabase(db_path)
    rec = RecordingBook.from_file(F01_REC)
    base_plan = compile_agent_ir(load_agent_ir_file(F01_IR))

    class _HybridClock:
        """Pauses at 0.0 during Worker setup/nodes, then tracks real wall time once armed."""

        def __init__(self) -> None:
            self._lock = threading.Lock()
            self._origin_ms: float | None = None

        def arm(self) -> None:
            with self._lock:
                self._origin_ms = time.monotonic() * 1000.0

        def disarm(self) -> None:
            with self._lock:
                self._origin_ms = None

        def now_ms(self) -> float:
            with self._lock:
                if self._origin_ms is None:
                    return 0.0
                return max(0.0, time.monotonic() * 1000.0 - self._origin_ms)

    def _hold_lock(duration_s: float, ready: threading.Event, release: threading.Event) -> None:
        conn = sqlite3.connect(str(db_path), isolation_level=None)
        conn.execute("BEGIN IMMEDIATE")
        ready.set()
        try:
            release.wait(timeout=duration_s)
        finally:
            conn.execute("ROLLBACK")
            conn.close()

    try:
        # Prepare A1 (version 1) on all three sessions
        eng = OrchestratorEngine(db=db, workers=isolated_workers)
        for sid in ("LL_TO", "LL_CANCEL", "LL_SHORT"):
            a1 = eng.run(
                plan=base_plan,
                inputs={"question": "我叫小明。"},
                gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
                session_id=sid,
            )
            assert a1.status == "succeeded" and a1.final_session_version == 1

        # Case 1: 100ms timeout while lock held 6s (must NOT raise OperationalError or hang 5s!).
        # Use _HybridClock so slow CI Worker IPC never exhausts timeout_ms=100 before _lock1.
        d_to = dump_agent_ir(load_agent_ir_file(F01_IR))
        d_to["spec"]["limits"]["timeout_ms"] = 100
        plan_to = compile_agent_ir(load_agent_ir(yaml.safe_dump(d_to, allow_unicode=True)))

        clock_to = _HybridClock()
        eng_to = OrchestratorEngine(db=db, workers=isolated_workers, clock=clock_to)
        ready1, release1, hook1_entered = (
            threading.Event(),
            threading.Event(),
            threading.Event(),
        )
        t1 = threading.Thread(target=_hold_lock, args=(6.0, ready1, release1))
        t1_started = False
        lock1_t0 = [0.0]

        def _lock1() -> None:
            nonlocal t1_started
            hook1_entered.set()
            t1.start()
            t1_started = True
            assert ready1.wait(timeout=2.0), "t1 failed to acquire BEGIN IMMEDIATE within 2.0s"
            lock1_t0[0] = time.monotonic()
            clock_to.arm()

        try:
            res_to = eng_to.run(
                plan=plan_to,
                inputs={"question": "我叫什么？"},
                gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
                session_id="LL_TO",
                before_commit_hook=_lock1,
            )
        finally:
            release1.set()
            if t1_started:
                t1.join(timeout=2.0)

        assert hook1_entered.is_set(), (
            f"before_commit_hook _lock1 was never entered "
            f"(status={res_to.status}, error={res_to.error})"
        )
        assert t1_started and ready1.is_set(), (
            f"lock thread t1 did not acquire SQLite write lock "
            f"(started={t1_started}, ready={ready1.is_set()}, status={res_to.status}, error={res_to.error})"
        )
        wall_to = (time.monotonic() - lock1_t0[0]) * 1000.0
        assert res_to.status == "timed_out"
        assert res_to.final_session_version is None
        assert wall_to < 2500.0, f"Long lock waited too long: {wall_to:.1f}ms"

        # Case 2: 12s timeout, cancel at 70ms while lock held 6s
        d_c = dump_agent_ir(load_agent_ir_file(F01_IR))
        d_c["spec"]["limits"]["timeout_ms"] = 12000
        plan_c = compile_agent_ir(load_agent_ir(yaml.safe_dump(d_c, allow_unicode=True)))

        cancel_ev = threading.Event()
        ready2, release2, hook2_entered = (
            threading.Event(),
            threading.Event(),
            threading.Event(),
        )
        t2 = threading.Thread(target=_hold_lock, args=(6.0, ready2, release2))
        t2_started = False
        cancel_timer: threading.Timer | None = None
        lock2_t0 = [0.0]

        def _lock2() -> None:
            nonlocal t2_started, cancel_timer
            hook2_entered.set()
            t2.start()
            t2_started = True
            assert ready2.wait(timeout=2.0), "t2 failed to acquire BEGIN IMMEDIATE within 2.0s"
            lock2_t0[0] = time.monotonic()
            cancel_timer = threading.Timer(0.07, cancel_ev.set)
            cancel_timer.start()

        try:
            res_c = eng.run(
                plan=plan_c,
                inputs={"question": "我叫什么？"},
                gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
                session_id="LL_CANCEL",
                cancel_event=cancel_ev,
                before_commit_hook=_lock2,
            )
        finally:
            if cancel_timer is not None:
                cancel_timer.cancel()
            release2.set()
            if t2_started:
                t2.join(timeout=2.0)

        assert hook2_entered.is_set(), (
            f"before_commit_hook _lock2 was never entered "
            f"(status={res_c.status}, error={res_c.error})"
        )
        assert t2_started and ready2.is_set(), (
            f"lock thread t2 did not acquire SQLite write lock "
            f"(started={t2_started}, ready={ready2.is_set()}, status={res_c.status}, error={res_c.error})"
        )
        wall_c = (time.monotonic() - lock2_t0[0]) * 1000.0
        assert res_c.status == "cancelled"
        assert res_c.final_session_version is None
        assert wall_c < 2500.0, f"Cancel waited too long: {wall_c:.1f}ms"

        # Case 3: Short 60ms lock release succeeds cleanly
        ready3, release3, hook3_entered = (
            threading.Event(),
            threading.Event(),
            threading.Event(),
        )
        t3 = threading.Thread(target=_hold_lock, args=(6.0, ready3, release3))
        t3_started = False
        release_timer: threading.Timer | None = None

        def _lock3() -> None:
            nonlocal t3_started, release_timer
            hook3_entered.set()
            t3.start()
            t3_started = True
            assert ready3.wait(timeout=2.0), "t3 failed to acquire BEGIN IMMEDIATE within 2.0s"
            release_timer = threading.Timer(0.06, release3.set)
            release_timer.start()

        try:
            res_ok = eng.run(
                plan=plan_c,
                inputs={"question": "我叫什么？"},
                gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
                session_id="LL_SHORT",
                before_commit_hook=_lock3,
            )
        finally:
            if release_timer is not None:
                release_timer.cancel()
            release3.set()
            if t3_started:
                t3.join(timeout=2.0)

        assert hook3_entered.is_set(), (
            f"before_commit_hook _lock3 was never entered "
            f"(status={res_ok.status}, error={res_ok.error})"
        )
        assert t3_started and ready3.is_set(), (
            f"lock thread t3 did not acquire SQLite write lock "
            f"(started={t3_started}, ready={ready3.is_set()}, status={res_ok.status}, error={res_ok.error})"
        )
        assert res_ok.status == "succeeded"
        assert res_ok.final_session_version == 2
    finally:
        db.close()

    # Reopen DB with fresh connection and verify NO run stuck in 'running', EXACTLY 1 run.finished,
    # and sessions remain completely uncorrupted!
    db2 = LocalDatabase(db_path)
    try:
        r_to_stored = db2.get_run(res_to.run_id)
        assert r_to_stored is not None and r_to_stored["status"] == "timed_out"
        to_fin = [
            e for e in db2.get_trace_events(res_to.run_id) if e["event_type"] == "run.finished"
        ]
        assert len(to_fin) == 1 and to_fin[0]["status"] == "timed_out"
        assert db2.get_session("default", "LL_TO").version == 1
        assert len(db2.get_session("default", "LL_TO").data["messages"]) == 2

        r_c_stored = db2.get_run(res_c.run_id)
        assert r_c_stored is not None and r_c_stored["status"] == "cancelled"
        c_fin = [e for e in db2.get_trace_events(res_c.run_id) if e["event_type"] == "run.finished"]
        assert len(c_fin) == 1 and c_fin[0]["status"] == "cancelled"
        assert db2.get_session("default", "LL_CANCEL").version == 1
        assert len(db2.get_session("default", "LL_CANCEL").data["messages"]) == 2
    finally:
        db2.close()


# --- 3.2 (SEVERE, M1-02 / M1-05): Input -> Output direct passthrough edge ---


@pytest.mark.worker
def test_r4_3_2_input_to_output_passthrough_validate_run_export(
    tmp_path: Path, isolated_workers: WorkerManager
) -> None:
    d = dump_agent_ir(load_agent_ir_file(F01_IR))
    d["spec"]["outputs"]["echo"] = "Text"
    d["spec"]["edges"].append({"from": "$input.question", "to": "$output.echo"})
    ir = load_agent_ir(yaml.safe_dump(d, allow_unicode=True))
    plan = compile_agent_ir(ir)
    rec = RecordingBook.from_file(F01_REC)
    db = LocalDatabase(tmp_path / "echo.sqlite")
    try:
        res = OrchestratorEngine(db=db, workers=isolated_workers).run(
            plan=plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="ECHO",
        )
        assert res.status == "succeeded"
        assert res.outputs is not None
        assert res.outputs["echo"] == "我叫小明。"
        assert res.outputs["answer"]["content"] == "记住了。"
        assert res.final_session_version == 1
    finally:
        db.close()

    out_dir = export_minimal_python(plan=plan, recording_path=F01_REC, output_dir=tmp_path / "exp")
    proc = subprocess.run(
        [sys.executable, str(out_dir / "main.py"), "--questions", "我叫小明。", "--branch", "A"],
        capture_output=True,
        text=True,
        cwd=str(out_dir),
        check=True,
    )
    exported = json.loads(proc.stdout)
    assert exported[0]["outputs"]["echo"] == "我叫小明。"
    assert exported[0]["outputs"]["answer"]["content"] == "记住了。"


# --- 3.3 (SEVERE, M1-05 / NFR-10): Non-dict response & invalid list content blocks ---


@pytest.mark.worker
def test_r4_3_3_non_dict_response_and_bad_content_list(
    tmp_path: Path, isolated_workers: WorkerManager
) -> None:
    plan = compile_agent_ir(load_agent_ir_file(F01_IR))
    db = LocalDatabase(tmp_path / "resp.sqlite")
    try:
        eng = OrchestratorEngine(db=db, workers=isolated_workers)
        for label, bad_resp in (("int", 42), ("str", "bad"), ("null", None)):
            rec_data = json.loads(F01_REC.read_text(encoding="utf-8"))
            rec_data["entries"][0]["response"] = bad_resp
            rec_path = tmp_path / f"rec_{label}.json"
            rec_path.write_text(json.dumps(rec_data, ensure_ascii=False), encoding="utf-8")

            res = eng.run(
                plan=plan,
                inputs={"question": "我叫小明。"},
                gateway=ModelGateway(
                    mode="replay", recording=RecordingBook.from_file(rec_path), branch="A"
                ),
                session_id=f"R_{label}",
            )
            assert res.status == "failed"
            assert res.error is not None
            assert res.error["error_type"] == "invalid_response", (
                f"{label}: expected invalid_response, got {res.error}"
            )
            starts = [e for e in res.trace_events if e["event_type"] == "gen_ai.chat.started"]
            fins = [e for e in res.trace_events if e["event_type"] == "gen_ai.chat.finished"]
            assert len(starts) == 1 and len(fins) == 1, f"{label}: must pair start+finish"
            assert fins[0]["status"] == "failed"
            assert db.get_session("default", f"R_{label}").version == 0
    finally:
        db.close()

    # Export must reject message.content = [42]
    rec_list = json.loads(F01_REC.read_text(encoding="utf-8"))
    rec_list["entries"][0]["response"]["message"]["content"] = [42]
    p_list = tmp_path / "rec_list42.json"
    p_list.write_text(json.dumps(rec_list, ensure_ascii=False), encoding="utf-8")
    out_list = export_minimal_python(plan=plan, recording_path=p_list, output_dir=tmp_path / "e42")
    proc = subprocess.run(
        [sys.executable, str(out_list / "main.py"), "--questions", "我叫小明。", "--branch", "A"],
        capture_output=True,
        text=True,
        cwd=str(out_list),
        check=False,
    )
    assert proc.returncode != 0
    assert "invalid_response" in proc.stderr


# --- 3.4 (IMPORTANT, ARCH-2): Contract test rejects chat executor ignoring gateway ---


def test_r4_3_4_contract_suite_rejects_fixed_reply_executor_without_gateway_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mod = "tmp_fixed_exec_plugin"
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
        "    return {'reply': {'role': 'assistant', 'content': 'hardcoded-no-gateway'}}\n"
        "def trace_fn(*, node_id, execution_id, inputs, config, outputs):\n"
        "    return {'clearbox.node_id': node_id, 'clearbox.capability': 'model.chat'}\n",
        encoding="utf-8",
    )
    (pdir / "chat.py.j2").write_text(
        "_resp = call_gateway(logical_node={{ node_id | tojson }}, "
        'request={"model": "m", "temperature": 0.0, "messages": {{ input_bindings["messages"] }}, "tools": []}, '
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
    assert not report.passed, (
        "Contract suite MUST reject model.chat executor that never calls gateway!"
    )


def test_r4_3_4_contract_suite_executor_variants_pass_and_reject(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _build(mod: str, exec_body: str) -> Path:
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
            f"{exec_body}\n"
            "def trace_fn(*, node_id, execution_id, inputs, config, outputs):\n"
            "    return {'clearbox.node_id': node_id, 'clearbox.capability': 'model.chat'}\n",
            encoding="utf-8",
        )
        (pdir / "chat.py.j2").write_text(
            "_resp = call_gateway(logical_node={{ node_id | tojson }}, "
            'request={"model": "m", "temperature": 0.0, "messages": {{ input_bindings["messages"] }}, "tools": []}, '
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
        return pdir

    samples = {"t/chat": {"messages": [{"role": "user", "content": "hi"}]}}
    good_dir = _build(
        "tmp_good_chat_exec",
        "    assert ctx is not None\n"
        "    raw = [m.model_dump(mode='json') for m in messages.items]\n"
        "    resp = ctx.call_model_chat(model='m', messages=raw)\n"
        "    return {'reply': resp['message']}\n",
    )
    assert verify_plugin_contracts(
        good_dir, sample_inputs=samples, sample_configs={"t/chat": {}}
    ).passed

    drop_dir = _build(
        "tmp_drop_exec_msgs",
        "    assert ctx is not None\n"
        "    resp = ctx.call_model_chat(model='m', messages=[])\n"
        "    return {'reply': resp['message']}\n",
    )
    assert not verify_plugin_contracts(
        drop_dir, sample_inputs=samples, sample_configs={"t/chat": {}}
    ).passed

    ignore_dir = _build(
        "tmp_ignore_exec_reply",
        "    assert ctx is not None\n"
        "    raw = [m.model_dump(mode='json') for m in messages.items]\n"
        "    ctx.call_model_chat(model='m', messages=raw)\n"
        "    return {'reply': {'role': 'assistant', 'content': 'ignored'}}\n",
    )
    assert not verify_plugin_contracts(
        ignore_dir, sample_inputs=samples, sample_configs={"t/chat": {}}
    ).passed


# --- 3.5 (IMPORTANT, M1-08): Replay index bool vs int confusion (turn=true / call_index=false) ---


def test_r4_3_5_replay_rejects_bool_turn_and_call_index(tmp_path: Path) -> None:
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
    plan = compile_agent_ir(load_agent_ir_file(F01_IR))

    for field_name, bad_val in (("turn", True), ("call_index", False)):
        rec_data = json.loads(F01_REC.read_text(encoding="utf-8"))
        rec_data["entries"][0][field_name] = bad_val
        book = RecordingBook(
            recording_id=f"bool_{field_name}", version="1", entries=rec_data["entries"]
        )
        gw = ModelGateway(mode="replay", recording=book, branch="A")
        with pytest.raises(ReplayMissError, match=field_name):
            gw.chat(req)
        assert gw.outbound_attempts == 0

        # Standalone export must also reject bool indices!
        rec_path = tmp_path / f"bool_{field_name}.json"
        rec_path.write_text(json.dumps(rec_data, ensure_ascii=False), encoding="utf-8")
        out_dir = export_minimal_python(
            plan=plan, recording_path=rec_path, output_dir=tmp_path / f"exp_{field_name}"
        )
        proc = subprocess.run(
            [
                sys.executable,
                str(out_dir / "main.py"),
                "--questions",
                "我叫小明。",
                "--branch",
                "A",
            ],
            capture_output=True,
            text=True,
            cwd=str(out_dir),
            check=False,
        )
        assert proc.returncode != 0
        assert field_name in proc.stderr


# --- 3.6: Schema constraints (true replace positive, metadata.name minLength, limits minimum) ---


def test_r4_3_6_schema_replace_positive_and_bounds() -> None:
    schema = load_schema()
    base = yaml.safe_load(F01_IR.read_text(encoding="utf-8"))

    # True update=replace positive sample: single MessageList source replacing MessageList state
    rep_ok = json.loads(json.dumps(base))
    rep_ok["spec"]["state"]["messages"]["update"] = "replace"
    rep_ok["spec"]["commit"] = [{"to": "messages", "from": ["prompt.messages"]}]
    assert validate_ir_dict(rep_ok, schema).is_valid

    # Empty metadata.name violates minLength: 1
    bad_name = json.loads(json.dumps(base))
    bad_name["metadata"]["name"] = ""
    assert any(i.code == "IR_SCHEMA_ERROR" for i in validate_ir_dict(bad_name, schema).issues)

    # max_steps = 0 violates minimum: 1
    bad_steps = json.loads(json.dumps(base))
    bad_steps["spec"]["limits"]["max_steps"] = 0
    assert any(i.code == "IR_SCHEMA_ERROR" for i in validate_ir_dict(bad_steps, schema).issues)

    # timeout_ms = 0 violates minimum: 1
    bad_to = json.loads(json.dumps(base))
    bad_to["spec"]["limits"]["timeout_ms"] = 0
    assert any(i.code == "IR_SCHEMA_ERROR" for i in validate_ir_dict(bad_to, schema).issues)
