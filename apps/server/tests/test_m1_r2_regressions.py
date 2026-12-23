"""Regression tests reproducing every finding in the M1 r1 independent pre-check (FIX-01..FIX-08)."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest
import yaml

from clearbox_plugin_sdk import verify_plugin_contracts
from clearbox_server.compiler import compile_agent_ir
from clearbox_server.engine import FakeClock, OrchestratorEngine
from clearbox_server.exporter import export_minimal_python
from clearbox_server.gateway import ModelGateway, RecordingBook, ReplayMissError
from clearbox_server.state import LocalDatabase
from clearbox_server.worker_manager import PluginWorkerProcess, WorkerManager, WorkerTimeoutError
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


# --- FIX-01: Execution budget, timeout boundaries, hung worker, step limits 2/3/4 ---


@pytest.mark.worker
def test_fix01_timeout_boundaries_99_100_101_and_before_commit(
    tmp_path: Path, isolated_workers: WorkerManager
) -> None:
    rec = RecordingBook.from_file(F01_REC)
    db = LocalDatabase(tmp_path / "fix01.sqlite")
    try:
        ir_dict = dump_agent_ir(load_agent_ir_file(F01_IR))
        ir_dict["spec"]["limits"]["timeout_ms"] = 100
        plan = compile_agent_ir(load_agent_ir(yaml.safe_dump(ir_dict, allow_unicode=True)))

        # 99 ms elapsed right before commit -> MUST SUCCEED
        c99 = FakeClock(0.0)
        e99 = OrchestratorEngine(db=db, workers=isolated_workers, clock=c99)
        r99 = e99.run(
            plan=plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="T99",
            before_commit_hook=lambda: c99.advance(99.0),
        )
        assert r99.status == "succeeded"
        assert r99.final_session_version == 1

        # 100 ms elapsed right before commit -> MUST TIME OUT without committing
        c100 = FakeClock(0.0)
        e100 = OrchestratorEngine(db=db, workers=isolated_workers, clock=c100)
        r100 = e100.run(
            plan=plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="T100",
            before_commit_hook=lambda: c100.advance(100.0),
        )
        assert r100.status == "timed_out"
        assert r100.final_session_version is None
        assert db.get_session("default", "T100").version == 0

        # 101 ms elapsed right before commit -> MUST TIME OUT without committing
        c101 = FakeClock(0.0)
        e101 = OrchestratorEngine(db=db, workers=isolated_workers, clock=c101)
        r101 = e101.run(
            plan=plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="T101",
            before_commit_hook=lambda: c101.advance(101.0),
        )
        assert r101.status == "timed_out"
        assert r101.final_session_version is None
        assert db.get_session("default", "T101").version == 0
    finally:
        db.close()


@pytest.mark.worker
def test_fix01_step_limits_2_3_4(tmp_path: Path, isolated_workers: WorkerManager) -> None:
    rec = RecordingBook.from_file(F01_REC)
    db = LocalDatabase(tmp_path / "steps.sqlite")
    base = dump_agent_ir(load_agent_ir_file(F01_IR))
    try:
        # max_steps=2: memory(1), prompt(2) -> limit_exceeded before brain
        d2 = json.loads(json.dumps(base))
        d2["spec"]["limits"]["max_steps"] = 2
        r2 = OrchestratorEngine(db=db, workers=isolated_workers).run(
            plan=compile_agent_ir(load_agent_ir(yaml.safe_dump(d2, allow_unicode=True))),
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="S2",
        )
        assert r2.status == "limit_exceeded"
        assert r2.dispatched_nodes == ["memory", "prompt"]

        # max_steps=3: memory(1), prompt(2), brain(3) -> gateway/chat hits limit_exceeded
        d3 = json.loads(json.dumps(base))
        d3["spec"]["limits"]["max_steps"] = 3
        r3 = OrchestratorEngine(db=db, workers=isolated_workers).run(
            plan=compile_agent_ir(load_agent_ir(yaml.safe_dump(d3, allow_unicode=True))),
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="S3",
        )
        assert r3.status == "limit_exceeded"
        assert r3.dispatched_nodes == ["memory", "prompt", "brain"]
        assert db.get_session("default", "S3").version == 0

        # max_steps=4: exactly enough steps (memory, prompt, brain, chat) -> succeeded!
        d4 = json.loads(json.dumps(base))
        d4["spec"]["limits"]["max_steps"] = 4
        r4 = OrchestratorEngine(db=db, workers=isolated_workers).run(
            plan=compile_agent_ir(load_agent_ir(yaml.safe_dump(d4, allow_unicode=True))),
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="S4",
        )
        assert r4.status == "succeeded"
        assert r4.steps_used == 4
        assert r4.final_session_version == 1
    finally:
        db.close()


def test_fix01_hung_worker_rpc_times_out(tmp_path: Path) -> None:
    """A worker that blocks forever must terminate wait once remaining timeout elapses."""
    hung_script = tmp_path / "hung_worker.py"
    hung_script.write_text(
        "import json, sys, time\n"
        "for line in sys.stdin:\n"
        "    req = json.loads(line)\n"
        "    if req.get('method') == 'clearbox/handshake':\n"
        "        print(json.dumps({'jsonrpc':'2.0','id':req['id'],'result':{\n"
        "            'plugin_id':'hung','plugin_version':'0.1.0','pid':12345,\n"
        "            'python_executable':sys.executable,'sys_prefix':sys.prefix,\n"
        "            'base_prefix':sys.base_prefix,'python_version':'3.12'}}), flush=True)\n"
        "    else:\n"
        "        time.sleep(30)\n",
        encoding="utf-8",
    )
    proc_wrapper = PluginWorkerProcess(
        plugin_id="hung",
        plugin_dir=tmp_path,
        module="hung_worker",
        python_exe=Path(sys.executable),
    )
    # Run via PYTHONPATH containing tmp_path
    import os

    os.environ["PYTHONPATH"] = str(tmp_path)
    try:
        proc_wrapper.start()
        t0 = time.monotonic()
        with pytest.raises(WorkerTimeoutError):
            proc_wrapper.noop("hello", timeout_s=0.15)
        elapsed = time.monotonic() - t0
        assert elapsed < 2.0
    finally:
        os.environ.pop("PYTHONPATH", None)
        proc_wrapper.stop()


# --- FIX-02: Replay exact branch / turn / call_index / max_tokens ---


def test_fix02_no_cross_branch_fallback_and_turn_call_index() -> None:
    rec = RecordingBook.from_file(F01_REC)
    gw = ModelGateway(mode="replay", recording=rec, branch="nonexistent_branch")
    with pytest.raises(ReplayMissError, match="nonexistent_branch"):
        gw.chat(
            {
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
        )

    # Wrong turn must miss!
    gw_turn = ModelGateway(mode="replay", recording=rec, branch="A")
    with pytest.raises(ReplayMissError, match="turn"):
        gw_turn.chat(
            {
                "logical_node": "brain",
                "turn": 99,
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
        )

    # Wrong call_index must miss!
    with pytest.raises(ReplayMissError, match="call_index"):
        gw_turn.chat(
            {
                "logical_node": "brain",
                "turn": 1,
                "call_index": 5,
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
        )


@pytest.mark.worker
def test_fix02_second_turn_and_max_tokens_effective(
    tmp_path: Path, isolated_workers: WorkerManager
) -> None:
    rec = RecordingBook.from_file(F01_REC)
    db = LocalDatabase(tmp_path / "turn.sqlite")
    plan = compile_agent_ir(load_agent_ir_file(F01_IR))
    try:
        eng = OrchestratorEngine(db=db, workers=isolated_workers)
        a1 = eng.run(
            plan=plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="A",
        )
        assert a1.status == "succeeded"
        assert a1.captured_requests[0]["turn"] == 1

        a2 = eng.run(
            plan=plan,
            inputs={"question": "我叫什么？"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="A",
        )
        assert a2.status == "succeeded"
        assert a2.captured_requests[0]["turn"] == 2

        # max_tokens configured explicitly MUST appear in request & cause replay miss if unrecorded
        d_mt = dump_agent_ir(load_agent_ir_file(F01_IR))
        d_mt["spec"]["nodes"][2]["config"]["max_tokens"] = 128
        mt_res = eng.run(
            plan=compile_agent_ir(load_agent_ir(yaml.safe_dump(d_mt, allow_unicode=True))),
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="MT",
        )
        assert mt_res.status == "failed"
        assert mt_res.captured_requests[0]["request"]["max_tokens"] == 128
        assert mt_res.error is not None and "max_tokens" in mt_res.error["first_diff"]["path"]
    finally:
        db.close()


# --- FIX-03: IR read+edge conflict, state initial/type checks, compiler impl & config schema ---


def test_fix03_read_and_edge_conflict_and_state_initial_type() -> None:
    schema = load_schema()
    base = yaml.safe_load(F01_IR.read_text(encoding="utf-8"))

    # Node memory already has read: {history: messages}; adding edge to memory.history MUST conflict!
    conflict = json.loads(json.dumps(base))
    conflict["spec"]["edges"].append({"from": "prompt.messages", "to": "memory.history"})
    res = validate_ir_dict(conflict, schema)
    assert any(i.code == "IR_MULTI_SOURCE_PORT" for i in res.issues)

    # Initial value incompatible with state type (e.g. MessageList with initial: "oops")
    bad_init = json.loads(json.dumps(base))
    bad_init["spec"]["state"]["messages"]["initial"] = "not-a-list"
    res2 = validate_ir_dict(bad_init, schema)
    assert any(i.code == "IR_INVALID_STATE_INITIAL" for i in res2.issues)

    # Unknown impl rejected at compile time
    bad_impl = json.loads(json.dumps(base))
    bad_impl["spec"]["nodes"][2]["impl"] = "ghost/missing"
    with pytest.raises(IRValidationError) as exc_impl:
        compile_agent_ir(load_agent_ir(yaml.safe_dump(bad_impl, allow_unicode=True)))
    assert any(i.code == "IR_UNKNOWN_IMPL" for i in exc_impl.value.result.issues)

    # Out-of-range temperature rejected by plugin config_schema at compile time
    bad_cfg = json.loads(json.dumps(base))
    bad_cfg["spec"]["nodes"][2]["config"]["temperature"] = 99.0
    with pytest.raises(IRValidationError) as exc_cfg:
        compile_agent_ir(load_agent_ir(yaml.safe_dump(bad_cfg, allow_unicode=True)))
    assert any(i.code == "IR_INVALID_CONFIG" for i in exc_cfg.value.result.issues)


# --- FIX-04: Trace honesty for invalid_response ---


@pytest.mark.worker
def test_fix04_invalid_response_records_failed_llm_event_and_error_type(
    tmp_path: Path, isolated_workers: WorkerManager
) -> None:
    rec = RecordingBook.from_file(F01_REC)
    db = LocalDatabase(tmp_path / "fix04.sqlite")
    plan = compile_agent_ir(load_agent_ir_file(F01_IR))
    try:
        res = OrchestratorEngine(db=db, workers=isolated_workers).run(
            plan=plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(
                mode="replay", recording=rec, branch="A", fault_injection="invalid_response"
            ),
            session_id="INV",
        )
        assert res.status == "failed"
        assert res.error is not None
        assert res.error["error_type"] == "invalid_response"
        llm_fin = [e for e in res.trace_events if e["event_type"] == "gen_ai.chat.finished"]
        assert len(llm_fin) == 1
        assert llm_fin[0]["status"] == "failed"
        assert llm_fin[0]["payload"]["error.type"] == "invalid_response"
        # Provenance side-channel is linked to the gateway request
        assert res.captured_requests[0]["provenance"]
    finally:
        db.close()


# --- FIX-05: Contract test rejects pass-only / hardcoded codegen templates ---


def test_fix05_contract_suite_rejects_pass_and_hardcoded_templates(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def _make(mod: str, tpl: str) -> Path:
        pdir = tmp_path / mod
        pdir.mkdir()
        (pdir / f"{mod}.py").write_text(
            "from typing import Any\n"
            "from clearbox_canonical_types import IdentityConverter\n"
            "from clearbox_plugin_sdk import node\n"
            "CONVERTERS = {'Text': IdentityConverter('Text')}\n"
            "@node(id='t/echo', capability='prompt.template', "
            "outputs={'out': ('Text','o','o')}, title_zh='t', title_en='t', "
            "beginner_desc_zh='b', beginner_desc_en='b')\n"
            "def execute(text: str) -> dict[str, Any]:\n"
            "    return {'out': text + '!'}\n"
            "def trace_fn(*, node_id, execution_id, inputs, config, outputs):\n"
            "    return {'clearbox.node_id': node_id, 'clearbox.capability': 'prompt.template'}\n",
            encoding="utf-8",
        )
        (pdir / "tpl.py.j2").write_text(tpl, encoding="utf-8")
        (pdir / "plugin.yaml").write_text(
            f"id: {mod}\nversion: 0.1.0\nruntime:\n  language: python\nprovides:\n"
            f"  - node: t/echo\n    capability: prompt.template\n"
            f"    display: {{title: {{zh: t, en: t}}, beginner_desc: {{zh: b, en: b}}}}\n"
            f"    inputs: {{text: {{type: Text}}}}\n"
            f"    outputs: {{out: {{type: Text}}}}\n"
            f"    config_schema: {{type: object, properties: {{}}, additionalProperties: false}}\n"
            f"    executor: {mod}:execute\n    converters: {mod}:CONVERTERS\n"
            f"    trace_mapping: {mod}:trace_fn\n    codegen: tpl.py.j2\n",
            encoding="utf-8",
        )
        monkeypatch.syspath_prepend(str(pdir))
        sys.modules.pop(mod, None)
        return pdir

    pass_dir = _make("tmp_pass_tpl", "pass\n")
    r_pass = verify_plugin_contracts(pass_dir, sample_inputs={"t/echo": {"text": "hi"}})
    assert not r_pass.passed

    hc_dir = _make("tmp_hardcoded_tpl", '{{ output_var }} = {"out": "constant"}\n')
    r_hc = verify_plugin_contracts(hc_dir, sample_inputs={"t/echo": {"text": "hi"}})
    assert not r_hc.passed


# --- FIX-06: Retry uses original initial state & detects concurrent version conflict ---


@pytest.mark.worker
def test_fix06_retry_reuses_original_snapshot_and_detects_conflict(
    tmp_path: Path, isolated_workers: WorkerManager
) -> None:
    rec = RecordingBook.from_file(F01_REC)
    db = LocalDatabase(tmp_path / "retry.sqlite")
    plan = compile_agent_ir(load_agent_ir_file(F01_IR))
    eng = OrchestratorEngine(db=db, workers=isolated_workers)
    try:
        # Turn 1 succeeds (version 1)
        a1 = eng.run(
            plan=plan,
            inputs={"question": "我叫小明。"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="R",
        )
        assert a1.final_session_version == 1

        # Turn 2 fails at gateway (initial_version was 1)
        f2 = eng.run(
            plan=plan,
            inputs={"question": "我叫什么？"},
            gateway=ModelGateway(
                mode="replay", recording=rec, branch="A", fault_injection="gateway_error"
            ),
            session_id="R",
        )
        assert f2.status == "failed"

        # Another run advances session R to version 2 in between!
        intervening = eng.run(
            plan=plan,
            inputs={"question": "我叫什么？"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="R",
        )
        assert intervening.status == "succeeded"
        assert intervening.final_session_version == 2

        # Retrying f2 MUST reuse f2's initial version 1 & detect session_version_conflict!
        r2 = eng.run(
            plan=plan,
            inputs={"question": "我叫什么？"},
            gateway=ModelGateway(mode="replay", recording=rec, branch="A"),
            session_id="R",
            retry_of_run_id=f2.run_id,
        )
        assert r2.status == "failed"
        assert r2.initial_session_version == 1
        assert r2.error is not None
        assert r2.error["error_type"] == "session_version_conflict"
        assert db.get_session("default", "R").version == 2
    finally:
        db.close()


# --- FIX-07: Export supports hyphenated node IDs like memory-1 & validates syntax ---


def test_fix07_export_hyphenated_node_ids_and_collision_free_vars(tmp_path: Path) -> None:
    d = dump_agent_ir(load_agent_ir_file(F01_IR))
    d["spec"]["nodes"][0]["id"] = "memory-1"
    d["spec"]["nodes"][1]["id"] = "memory_1"
    d["spec"]["nodes"][2]["id"] = "brain-1"
    d["spec"]["edges"] = [
        {"from": "$input.question", "to": "memory_1.question"},
        {"from": "memory-1.history", "to": "memory_1.history"},
        {"from": "memory_1.messages", "to": "brain-1.messages"},
        {"from": "brain-1.reply", "to": "$output.answer"},
    ]
    d["spec"]["commit"] = [{"to": "messages", "from": ["memory_1.current_user", "brain-1.reply"]}]
    plan = compile_agent_ir(load_agent_ir(yaml.safe_dump(d, allow_unicode=True)))

    out_dir = export_minimal_python(
        plan=plan, recording_path=F01_REC, output_dir=tmp_path / "exp_hyph"
    )
    main_src = (out_dir / "main.py").read_text(encoding="utf-8")
    compile(main_src, "main.py", "exec")
    assert "out_memory-1" not in main_src
    assert "out_brain-1" not in main_src

    # Wrong branch must fail honestly in standalone export too (no cross-branch fallback!)
    bad_proc = __import__("subprocess").run(
        [
            sys.executable,
            str(out_dir / "main.py"),
            "--questions",
            "我叫小明。",
            "--branch",
            "nonexistent",
        ],
        capture_output=True,
        text=True,
        cwd=str(out_dir),
        check=False,
    )
    assert bad_proc.returncode != 0
    assert "nonexistent" in bad_proc.stderr


def test_fix08_export_redacts_synthetic_secrets(tmp_path: Path) -> None:
    secret = "cb_test_" + "secret_" + "ExpLeak987654"
    d = dump_agent_ir(load_agent_ir_file(F01_IR))
    d["spec"]["nodes"][1]["config"]["system"] = f"sys {secret}"
    plan = compile_agent_ir(load_agent_ir(yaml.safe_dump(d, allow_unicode=True)))

    bad_rec = tmp_path / "rec_sec.json"
    rec_data = json.loads(F01_REC.read_text(encoding="utf-8"))
    rec_data["entries"][0]["response"]["message"]["content"] = f"reply {secret}"
    bad_rec.write_text(json.dumps(rec_data, ensure_ascii=False), encoding="utf-8")

    out_dir = export_minimal_python(
        plan=plan,
        recording_path=bad_rec,
        output_dir=tmp_path / "exp_sec",
        secret_literals=(secret,),
    )
    for f in out_dir.iterdir():
        if f.is_file():
            assert secret not in f.read_text(encoding="utf-8"), f"Secret leaked in {f.name}"
