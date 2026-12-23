"""Contract tests run inside the isolated plugins/native virtualenv (ARCH-2 / ARCH-5)."""

from __future__ import annotations

from pathlib import Path

from clearbox_plugin_sdk import verify_plugin_contracts

PLUGIN_DIR = Path(__file__).resolve().parents[1]

SAMPLE_INPUTS = {
    "native/buffer": {"history": [{"role": "user", "content": "你好"}]},
    "native/template": {
        "question": "我叫什么？",
        "history": [
            {"role": "user", "content": "我叫小明。"},
            {"role": "assistant", "content": "记住了。"},
        ],
    },
    "native/chat": {
        "messages": [
            {"role": "system", "content": "只根据对话回答。"},
            {"role": "user", "content": "我叫小明。"},
        ]
    },
    "native/output_parser": {
        "message": {"role": "assistant", "content": '{"answer": "小明"}'},
    },
}

SAMPLE_CONFIGS = {
    "native/buffer": {},
    "native/template": {"system": "只根据对话回答。"},
    "native/chat": {"model": "lesson-chat-v1", "temperature": 0.0},
    "native/output_parser": {"mode": "json"},
}


def test_native_plugin_all_five_contracts() -> None:
    report = verify_plugin_contracts(
        PLUGIN_DIR,
        sample_inputs=SAMPLE_INPUTS,
        sample_configs=SAMPLE_CONFIGS,
    )
    assert report.passed, f"Native plugin contract failures: {report.to_dict()}"
    assert len(report.nodes) == 4
    for node_res in report.nodes:
        assert node_res.passed
        assert all(node_res.checks.values())
