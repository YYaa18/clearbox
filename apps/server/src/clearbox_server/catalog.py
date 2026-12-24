"""Read-only catalog discovery for plugins, node metadata, and built-in replay assets (ARCH-4)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from clearbox_canonical_types import PORT_COLORS, PORT_ICONS
from clearbox_plugin_sdk import load_plugin_manifest
from clearbox_server.worker_manager import resolve_native_plugin_dir

ROOT_DIR = Path(__file__).resolve().parents[4]

# Bilingual parameter guides supplementing plugin.yaml (DOD-03 / M2-13) without mutating plugins.
PARAM_DOCS: dict[str, dict[str, dict[str, str]]] = {
    "native/template": {
        "system": {
            "label_zh": "系统提示",
            "label_en": "System Prompt",
            "description_zh": "告诉模型应该遵守的系统指令。会作为第一条 system 消息发送给模型。",
            "description_en": "System instruction guiding how the model responds. Sent as the first system message.",
            "impact_zh": "改变系统提示会直接改变发给模型的请求体，回放模式下可能切换分支或未命中。",
            "impact_en": "Changing the system prompt alters the model request body and can switch branches or miss replay.",
        }
    },
    "native/chat": {
        "model": {
            "label_zh": "模型引用",
            "label_en": "Model Reference",
            "description_zh": "模型资源引用名（如 models/lesson-chat）或具体模型版本标识。",
            "description_en": "Model resource reference (e.g. models/lesson-chat) or explicit model version ID.",
            "required_reason_zh": "必须明确指定模型标识，否则编译与回放无法验证请求归属。",
            "required_reason_en": "A model identifier is required so compilation and replay can verify request identity.",
            "impact_zh": "更换模型版本会改变 gen_ai.request.model 并导致与旧录制不匹配。",
            "impact_en": "Changing the model version updates gen_ai.request.model and breaks replay matches for older recordings.",
        },
        "temperature": {
            "label_zh": "采样温度",
            "label_en": "Temperature",
            "description_zh": "控制输出随机性，范围 0～2。0 表示最确定，越高输出越发散。",
            "description_en": "Controls output randomness from 0 to 2. 0 is most deterministic; higher values increase variation.",
            "impact_zh": "将 0 改为 0.5 会改变真实请求指纹；回放模式会明确未命中且绝不联网。",
            "impact_en": "Changing 0 to 0.5 alters the request fingerprint; replay mode reports a miss without calling the network.",
        },
        "max_tokens": {
            "label_zh": "最大输出 Token",
            "label_en": "Max Tokens",
            "description_zh": "可选：限制模型单次生成的最大 Token 数。留空时不写入请求体。",
            "description_en": "Optional cap on generated tokens per call. Omitted from the request when empty.",
            "impact_zh": "填入数值后会作为业务字段参与回放匹配。",
            "impact_en": "When set, it becomes part of the business request matched during replay.",
        },
    },
    "native/output_parser": {
        "mode": {
            "label_zh": "解析模式",
            "label_en": "Parse Mode",
            "description_zh": "text 提取纯文本；json 严格按 JSON 解析模型输出，格式不对会报错。",
            "description_en": "text extracts plain text; json strictly parses JSON and reports errors on invalid output.",
            "impact_zh": "切换到 json 后，纯文本回复（如“记住了。”）会触发解析失败且不提交会话。",
            "impact_en": "In json mode, plain-text replies fail parsing honestly without committing session state.",
        }
    },
}

DEFAULT_RECORDING_FILES: dict[str, tuple[Path, str, str]] = {
    "f01-remember-name": (
        ROOT_DIR / "fixtures" / "f01" / "recording.json",
        "F01 记住名字",
        "F01 Remember Name",
    ),
}

DEFAULT_PRESET_FILES: dict[str, tuple[Path, str, str, str]] = {
    "f01": (
        ROOT_DIR / "fixtures" / "f01" / "agent.clearbox.yaml",
        "f01-remember-name",
        "F01 · 记住名字",
        "F01 · Remember Name",
    ),
}


def resolve_recording_path(recording_id: str) -> Path | None:
    """Resolve an allowlisted recording_id to a local JSON file (no path traversal)."""
    item = DEFAULT_RECORDING_FILES.get(recording_id)
    if item is None:
        return None
    path = item[0]
    return path if path.exists() else None


def load_recording_summary(recording_id: str) -> dict[str, Any] | None:
    item = DEFAULT_RECORDING_FILES.get(recording_id)
    if item is None or not item[0].exists():
        return None
    path, title_zh, title_en = item
    raw = json.loads(path.read_text(encoding="utf-8"))
    entries = list(raw.get("entries", []))
    raw_bindings = dict(raw.get("bindings", {}))

    logical_nodes: dict[str, dict[str, Any]] = {}
    for ln, meta in raw_bindings.items():
        logical_nodes[str(ln)] = {
            "logical_node": str(ln),
            "capability": str(meta.get("capability", "model.chat")),
            "impl": meta.get("impl"),
        }
    for entry in entries:
        ln = str(entry.get("logical_node", ""))
        if ln and ln not in logical_nodes:
            logical_nodes[ln] = {
                "logical_node": ln,
                "capability": "model.chat",
                "impl": None,
            }

    branch_map: dict[str, list[dict[str, Any]]] = {}
    for entry in entries:
        br = str(entry.get("branch", "default"))
        msgs = list((entry.get("request") or {}).get("messages") or [])
        user_text = ""
        for msg in reversed(msgs):
            if msg.get("role") == "user" and isinstance(msg.get("content"), str):
                user_text = msg["content"]
                break
        sys_text = ""
        for msg in msgs:
            if msg.get("role") == "system" and isinstance(msg.get("content"), str):
                sys_text = msg["content"]
                break
        branch_map.setdefault(br, []).append(
            {
                "id": entry.get("id"),
                "logical_node": entry.get("logical_node"),
                "turn": entry.get("turn"),
                "call_index": entry.get("call_index"),
                "sample_input": user_text,
                "system_prompt": sys_text,
                "temperature": (entry.get("request") or {}).get("temperature", 0),
                "model": (entry.get("request") or {}).get("model"),
            }
        )

    branches: list[dict[str, Any]] = []
    for br in sorted(branch_map):
        br_entries = sorted(
            branch_map[br],
            key=lambda x: (int(x.get("turn") or 0), int(x.get("call_index") or 0)),
        )
        branches.append({"id": br, "entries": br_entries})

    return {
        "id": str(raw.get("id", recording_id)),
        "version": str(raw.get("version", "1.0.0")),
        "title": {"zh": title_zh, "en": title_en},
        "description": str(raw.get("description", "")),
        "logical_nodes": sorted(logical_nodes.values(), key=lambda x: x["logical_node"]),
        "branches": branches,
    }


def list_recordings() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for rec_id in sorted(DEFAULT_RECORDING_FILES):
        summary = load_recording_summary(rec_id)
        if summary is not None:
            out.append(summary)
    return out


def list_presets() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for preset_id, (path, rec_id, title_zh, title_en) in sorted(DEFAULT_PRESET_FILES.items()):
        if not path.exists():
            continue
        out.append(
            {
                "id": preset_id,
                "title": {"zh": title_zh, "en": title_en},
                "recording_id": rec_id,
                "yaml": path.read_text(encoding="utf-8"),
            }
        )
    return out


def build_catalog(plugin_dirs: tuple[Path, ...] | None = None) -> dict[str, Any]:
    """Return full studio catalog from installed plugin manifests without importing plugin code."""
    dirs = plugin_dirs if plugin_dirs is not None else (resolve_native_plugin_dir(),)
    nodes: list[dict[str, Any]] = []
    for pdir in dirs:
        if not (pdir / "plugin.yaml").exists():
            continue
        manifest = load_plugin_manifest(pdir, validate_contracts=False)
        for entry in manifest.provides:
            param_docs = PARAM_DOCS.get(entry.node, {})
            schema = dict(entry.config_schema)
            raw_props = dict(schema.get("properties") or {})
            required_list = list(schema.get("required") or [])
            enriched_props: dict[str, Any] = {}
            for pname, pspec in raw_props.items():
                pdoc = param_docs.get(pname, {})
                fallback_desc = str(pspec.get("description", ""))
                enriched_props[pname] = {
                    **pspec,
                    "x-clearbox": {
                        "label": {
                            "zh": pdoc.get("label_zh", pname),
                            "en": pdoc.get("label_en", pname),
                        },
                        "description": {
                            "zh": pdoc.get("description_zh", fallback_desc),
                            "en": pdoc.get("description_en", fallback_desc),
                        },
                        "impact": {
                            "zh": pdoc.get("impact_zh", ""),
                            "en": pdoc.get("impact_en", ""),
                        },
                        **(
                            {
                                "required_reason": {
                                    "zh": pdoc.get("required_reason_zh", ""),
                                    "en": pdoc.get("required_reason_en", ""),
                                }
                            }
                            if pname in required_list or "required_reason_zh" in pdoc
                            else {}
                        ),
                    },
                }
            schema["properties"] = enriched_props
            nodes.append(
                {
                    "node": entry.node,
                    "plugin_id": manifest.id,
                    "plugin_version": manifest.version,
                    "capability": entry.capability,
                    "display": entry.display,
                    "inputs": entry.inputs,
                    "outputs": entry.outputs,
                    "config_schema": schema,
                }
            )

    return {
        "nodes": nodes,
        "port_colors": dict(PORT_COLORS),
        "port_icons": dict(PORT_ICONS),
        "recordings": list_recordings(),
        "presets": list_presets(),
    }
