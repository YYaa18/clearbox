"""Plugin manifest (plugin.yaml) loader and strict ARCH-2 validator."""

from __future__ import annotations

import ast
import hashlib
import importlib
import inspect
import textwrap
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from clearbox_canonical_types import CanonicalConverter
from clearbox_plugin_sdk.decorator import NodeDefinition


class ManifestValidationError(ValueError):
    """Raised when a plugin manifest is missing fields or violates ARCH-2 contracts."""


@dataclass(frozen=True)
class NodeManifestEntry:
    node: str
    capability: str
    display: dict[str, Any]
    inputs: dict[str, dict[str, Any]]
    outputs: dict[str, dict[str, Any]]
    config_schema: dict[str, Any]
    executor_ref: str
    converters_ref: str
    trace_mapping_ref: str
    codegen_path: str
    raw: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PluginManifest:
    id: str
    version: str
    language: str
    lock_file: str | None
    lock_digest: str | None
    root_dir: Path
    provides: tuple[NodeManifestEntry, ...]


def import_symbol(ref: str) -> Any:
    """Import ``module.path:attr`` strictly."""
    if ":" not in ref:
        raise ManifestValidationError(f"Invalid symbol reference {ref!r}; expected 'module:attr'.")
    mod_name, attr_name = ref.split(":", 1)
    module = importlib.import_module(mod_name)
    if not hasattr(module, attr_name):
        raise ManifestValidationError(f"Module {mod_name!r} has no attribute {attr_name!r}.")
    return getattr(module, attr_name)


def _is_empty_or_stub_function(fn: Any) -> bool:
    """Detect pass / Ellipsis / NotImplementedError-only stub functions."""
    try:
        src = textwrap.dedent(inspect.getsource(fn))
        tree = ast.parse(src)
    except (OSError, TypeError, SyntaxError):
        return False
    func_nodes = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    if not func_nodes:
        return False
    body = list(func_nodes[0].body)
    # Strip docstring
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        body = body[1:]
    if not body:
        return True
    if len(body) == 1:
        stmt = body[0]
        if isinstance(stmt, ast.Pass):
            return True
        if (
            isinstance(stmt, ast.Expr)
            and isinstance(stmt.value, ast.Constant)
            and stmt.value.value is Ellipsis
        ):
            return True
        if (
            isinstance(stmt, ast.Raise)
            and isinstance(stmt.exc, ast.Call)
            and isinstance(stmt.exc.func, ast.Name)
            and stmt.exc.func.id == "NotImplementedError"
        ):
            return True
        if (
            isinstance(stmt, ast.Raise)
            and isinstance(stmt.exc, ast.Name)
            and stmt.exc.id == "NotImplementedError"
        ):
            return True
    return False


def verify_node_matches_manifest(entry: NodeManifestEntry, defn: NodeDefinition) -> list[str]:
    """Compare @clearbox.node signature against plugin.yaml declaration."""
    errors: list[str] = []
    if defn.node_id != entry.node:
        errors.append(f"node id mismatch: manifest={entry.node!r}, decorator={defn.node_id!r}")
    if defn.capability != entry.capability:
        errors.append(
            f"capability mismatch for {entry.node}: manifest={entry.capability!r}, decorator={defn.capability!r}"
        )
    if set(entry.inputs.keys()) != set(defn.inputs.keys()):
        errors.append(
            f"input ports mismatch for {entry.node}: manifest={sorted(entry.inputs)}, decorator={sorted(defn.inputs)}"
        )
    for name, m_spec in entry.inputs.items():
        if name in defn.inputs and m_spec.get("type") != defn.inputs[name].canonical_type:
            errors.append(
                f"input port {entry.node}.{name} type mismatch: "
                f"manifest={m_spec.get('type')!r}, decorator={defn.inputs[name].canonical_type!r}"
            )
    if set(entry.outputs.keys()) != set(defn.outputs.keys()):
        errors.append(
            f"output ports mismatch for {entry.node}: manifest={sorted(entry.outputs)}, decorator={sorted(defn.outputs)}"
        )
    for name, m_spec in entry.outputs.items():
        if name in defn.outputs and m_spec.get("type") != defn.outputs[name].canonical_type:
            errors.append(
                f"output port {entry.node}.{name} type mismatch: "
                f"manifest={m_spec.get('type')!r}, decorator={defn.outputs[name].canonical_type!r}"
            )
    m_props = set(entry.config_schema.get("properties", {}).keys())
    d_props = set(defn.config_schema.get("properties", {}).keys())
    if m_props != d_props:
        errors.append(
            f"config properties mismatch for {entry.node}: manifest={sorted(m_props)}, decorator={sorted(d_props)}"
        )
    return errors


def load_plugin_manifest(plugin_dir: Path, *, validate_contracts: bool = True) -> PluginManifest:
    """Load plugin.yaml and optionally verify all 5 contract entries exist."""
    manifest_path = plugin_dir / "plugin.yaml"
    if not manifest_path.exists():
        raise ManifestValidationError(f"Missing plugin manifest: {manifest_path}")

    raw = yaml.safe_load(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict):
        raise ManifestValidationError("plugin.yaml root must be a mapping.")

    for key in ("id", "version", "runtime", "provides"):
        if key not in raw:
            raise ManifestValidationError(f"plugin.yaml missing required field {key!r}.")

    runtime = raw["runtime"]
    if not isinstance(runtime, dict) or "language" not in runtime:
        raise ManifestValidationError("plugin.yaml runtime.language is required.")

    lock_name = runtime.get("lock")
    lock_digest: str | None = None
    if isinstance(lock_name, str):
        lock_path = plugin_dir / lock_name
        if lock_path.exists():
            lock_digest = hashlib.sha256(lock_path.read_bytes()).hexdigest()

    provides_raw = raw["provides"]
    if not isinstance(provides_raw, list) or not provides_raw:
        raise ManifestValidationError("plugin.yaml 'provides' must be a non-empty list.")

    entries: list[NodeManifestEntry] = []
    for idx, item in enumerate(provides_raw):
        required_keys = (
            "node",
            "capability",
            "display",
            "inputs",
            "outputs",
            "config_schema",
            "executor",
            "converters",
            "trace_mapping",
            "codegen",
        )
        for req in required_keys:
            if req not in item or item[req] is None or item[req] == "":
                raise ManifestValidationError(
                    f"provides[{idx}] ({item.get('node', '?')}) missing required contract field {req!r}."
                )
        entry = NodeManifestEntry(
            node=item["node"],
            capability=item["capability"],
            display=dict(item["display"]),
            inputs=dict(item["inputs"]),
            outputs=dict(item["outputs"]),
            config_schema=dict(item["config_schema"]),
            executor_ref=item["executor"],
            converters_ref=item["converters"],
            trace_mapping_ref=item["trace_mapping"],
            codegen_path=item["codegen"],
            raw=dict(item),
        )
        if validate_contracts:
            # 1. Bilingual display check (DOD-03)
            for disp_key in ("title", "beginner_desc"):
                val = entry.display.get(disp_key)
                if not isinstance(val, dict) or not val.get("zh") or not val.get("en"):
                    raise ManifestValidationError(
                        f"{entry.node}: display.{disp_key} must provide both 'zh' and 'en'."
                    )
            # 2. Executor check
            executor = import_symbol(entry.executor_ref)
            if not callable(executor):
                raise ManifestValidationError(f"{entry.node}: executor is not callable.")
            if _is_empty_or_stub_function(executor):
                raise ManifestValidationError(f"{entry.node}: executor is an empty/stub function.")
            # 3. Converters check
            converters = import_symbol(entry.converters_ref)
            if not isinstance(converters, dict) or not converters:
                raise ManifestValidationError(f"{entry.node}: converters must be a non-empty dict.")
            for ctype, conv in converters.items():
                if not isinstance(conv, CanonicalConverter):
                    raise ManifestValidationError(
                        f"{entry.node}: converter for {ctype!r} must subclass CanonicalConverter."
                    )
            # 4. Trace mapping check
            tracer = import_symbol(entry.trace_mapping_ref)
            if not callable(tracer):
                raise ManifestValidationError(f"{entry.node}: trace_mapping must be callable.")
            if _is_empty_or_stub_function(tracer):
                raise ManifestValidationError(
                    f"{entry.node}: trace_mapping is an empty/stub function."
                )
            # 5. Codegen template check
            tpl_path = plugin_dir / entry.codegen_path
            if not tpl_path.exists():
                raise ManifestValidationError(
                    f"{entry.node}: codegen template not found: {tpl_path}"
                )
            if not tpl_path.read_text(encoding="utf-8").strip():
                raise ManifestValidationError(
                    f"{entry.node}: codegen template is empty: {tpl_path}"
                )
        entries.append(entry)

    return PluginManifest(
        id=str(raw["id"]),
        version=str(raw["version"]),
        language=str(runtime["language"]),
        lock_file=lock_name,
        lock_digest=lock_digest,
        root_dir=plugin_dir,
        provides=tuple(entries),
    )
