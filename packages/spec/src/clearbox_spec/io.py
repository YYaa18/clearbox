"""YAML loading, serialization, and round-trip helpers for Agent IR v1."""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path
from typing import Any

import yaml

from clearbox_spec.models import (
    AgentIR,
    CommitSpec,
    EdgeSpec,
    LayoutSpec,
    LimitsSpec,
    NodeSpec,
    ResourceSpec,
    StateSpec,
    ValidationResult,
)
from clearbox_spec.validation import CapabilityPorts, validate_ir_dict


class IRValidationError(ValueError):
    """Raised when an Agent IR fails structural or semantic validation."""

    def __init__(self, result: ValidationResult) -> None:
        self.result = result
        summary = "; ".join(f"[{i.code}] {i.field_path}: {i.message}" for i in result.issues)
        super().__init__(f"Invalid Agent IR: {summary}")


def load_schema() -> dict[str, Any]:
    """Load the bundled clearbox/v1 JSON Schema."""
    schema_file = resources.files("clearbox_spec.schemas").joinpath("agent-ir-v1.schema.json")
    return dict(json.loads(schema_file.read_text(encoding="utf-8")))


def _dict_to_agent_ir(data: dict[str, Any]) -> AgentIR:
    spec = data["spec"]
    state_map = {
        key: StateSpec(
            type=val["type"],
            scope=val["scope"],
            initial=val["initial"],
            update=val["update"],
        )
        for key, val in spec.get("state", {}).items()
    }
    raw_limits = spec.get("limits", {})
    limits = LimitsSpec(
        max_steps=int(raw_limits.get("max_steps", 32)),
        timeout_ms=int(raw_limits.get("timeout_ms", 30000)),
    )
    nodes = tuple(
        NodeSpec(
            id=n["id"],
            capability=n["capability"],
            impl=n["impl"],
            config=dict(n.get("config") or {}),
            read=dict(n.get("read") or {}),
            role=n.get("role"),
        )
        for n in spec["nodes"]
    )
    edges = tuple(
        EdgeSpec(
            source=e["from"],
            target=e["to"],
            condition=e.get("condition"),
            order=e.get("order"),
        )
        for e in spec["edges"]
    )
    commits = tuple(
        CommitSpec(target_state=c["to"], sources=tuple(c["from"])) for c in spec.get("commit", [])
    )
    resources_map: dict[str, ResourceSpec] = {}
    for res_id, raw_res in spec.get("resources", {}).items():
        extra = {
            k: v
            for k, v in raw_res.items()
            if k not in {"kind", "profile", "version", "digest", "api_key_ref"}
        }
        resources_map[res_id] = ResourceSpec(
            kind=raw_res["kind"],
            profile=raw_res.get("profile"),
            version=raw_res.get("version"),
            digest=raw_res.get("digest"),
            api_key_ref=raw_res.get("api_key_ref"),
            extra=extra,
        )
    raw_layout = data.get("layout") or {}
    layout_extra = {k: v for k, v in raw_layout.items() if k not in {"nodes", "blocks"}}
    layout = LayoutSpec(
        nodes={
            k: {"x": float(v["x"]), "y": float(v["y"])}
            for k, v in raw_layout.get("nodes", {}).items()
        },
        blocks=list(raw_layout.get("blocks", [])),
        extra=layout_extra,
    )
    return AgentIR(
        api_version=data["apiVersion"],
        kind=data["kind"],
        metadata=dict(data["metadata"]),
        inputs=dict(spec["inputs"]),
        outputs=dict(spec["outputs"]),
        state=state_map,
        limits=limits,
        nodes=nodes,
        edges=edges,
        commit=commits,
        resources=resources_map,
        layout=layout,
    )


def dump_agent_ir(ir: AgentIR) -> dict[str, Any]:
    """Convert an AgentIR instance back to a JSON/YAML-serializable dict."""
    doc: dict[str, Any] = {
        "apiVersion": ir.api_version,
        "kind": ir.kind,
        "metadata": dict(ir.metadata),
        "spec": {
            "inputs": dict(ir.inputs),
            "outputs": dict(ir.outputs),
            "state": {
                k: {
                    "type": s.type,
                    "scope": s.scope,
                    "initial": s.initial,
                    "update": s.update,
                }
                for k, s in ir.state.items()
            },
            "limits": {
                "max_steps": ir.limits.max_steps,
                "timeout_ms": ir.limits.timeout_ms,
            },
            "nodes": [
                {
                    "id": n.id,
                    "capability": n.capability,
                    "impl": n.impl,
                    "config": dict(n.config),
                    **({"read": dict(n.read)} if n.read else {}),
                    **({"role": n.role} if n.role is not None else {}),
                }
                for n in ir.nodes
            ],
            "edges": [
                {
                    "from": e.source,
                    "to": e.target,
                    **({"condition": e.condition} if e.condition is not None else {}),
                    **({"order": e.order} if e.order is not None else {}),
                }
                for e in ir.edges
            ],
            "commit": [{"to": c.target_state, "from": list(c.sources)} for c in ir.commit],
            "resources": {
                k: {
                    "kind": r.kind,
                    **({"profile": r.profile} if r.profile is not None else {}),
                    **({"version": r.version} if r.version is not None else {}),
                    **({"digest": r.digest} if r.digest is not None else {}),
                    **({"api_key_ref": r.api_key_ref} if r.api_key_ref is not None else {}),
                    **r.extra,
                }
                for k, r in ir.resources.items()
            },
        },
        "layout": {
            "nodes": {k: dict(v) for k, v in ir.layout.nodes.items()},
            "blocks": list(ir.layout.blocks),
            **ir.layout.extra,
        },
    }
    return doc


def dump_agent_ir_yaml(ir: AgentIR) -> str:
    """Serialize an AgentIR instance into readable UTF-8 YAML."""
    return yaml.safe_dump(dump_agent_ir(ir), allow_unicode=True, sort_keys=False)


def load_agent_ir(
    yaml_text: str,
    *,
    capability_ports: dict[str, CapabilityPorts] | None = None,
) -> AgentIR:
    """Parse, validate, and construct an AgentIR from YAML text."""
    try:
        raw = yaml.safe_load(yaml_text)
    except yaml.YAMLError as exc:
        from clearbox_spec.models import ValidationIssue

        raise IRValidationError(
            ValidationResult(
                issues=(
                    ValidationIssue(
                        code="IR_SCHEMA_ERROR",
                        field_path="$",
                        message=f"YAML parse error: {exc}",
                        suggestion="Check YAML indentation, colons, and quotes.",
                    ),
                )
            )
        ) from exc

    result = validate_ir_dict(raw, load_schema(), capability_ports=capability_ports)
    if not result.is_valid:
        raise IRValidationError(result)
    assert isinstance(raw, dict)
    return _dict_to_agent_ir(raw)


def load_agent_ir_file(
    path: Path,
    *,
    capability_ports: dict[str, CapabilityPorts] | None = None,
) -> AgentIR:
    """Load and validate an Agent IR YAML file from disk."""
    return load_agent_ir(path.read_text(encoding="utf-8"), capability_ports=capability_ports)


def roundtrip_agent_ir_yaml(ir: AgentIR) -> AgentIR:
    """Serialize an AgentIR to YAML and parse it back for lossless round-trip checks."""
    return load_agent_ir(dump_agent_ir_yaml(ir))
