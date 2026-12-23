"""Typed dataclasses representing a validated Clearbox Agent IR v1 document."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal


@dataclass(frozen=True)
class ValidationIssue:
    """Structured validation diagnostic pinpointing the exact field and fix."""

    code: str
    field_path: str
    message: str
    suggestion: str
    node_id: str | None = None
    edge_index: int | None = None

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "code": self.code,
            "field_path": self.field_path,
            "message": self.message,
            "suggestion": self.suggestion,
        }
        if self.node_id is not None:
            data["node_id"] = self.node_id
        if self.edge_index is not None:
            data["edge_index"] = self.edge_index
        return data


@dataclass(frozen=True)
class ValidationResult:
    """Collection of structural and semantic validation diagnostics."""

    issues: tuple[ValidationIssue, ...] = ()

    @property
    def is_valid(self) -> bool:
        return len(self.issues) == 0

    def to_dict(self) -> dict[str, Any]:
        return {"valid": self.is_valid, "issues": [i.to_dict() for i in self.issues]}


@dataclass(frozen=True)
class StateSpec:
    type: str
    scope: Literal["run", "session"]
    initial: Any
    update: Literal["replace", "append"]


@dataclass(frozen=True)
class LimitsSpec:
    max_steps: int = 32
    timeout_ms: int = 30000


@dataclass(frozen=True)
class NodeSpec:
    id: str
    capability: str
    impl: str
    config: dict[str, Any] = field(default_factory=dict)
    read: dict[str, str] = field(default_factory=dict)
    role: str | None = None


@dataclass(frozen=True)
class EdgeSpec:
    source: str  # mapped from YAML "from"
    target: str  # mapped from YAML "to"
    condition: str | None = None
    order: int | None = None


@dataclass(frozen=True)
class CommitSpec:
    target_state: str  # mapped from YAML "to"
    sources: tuple[str, ...]  # mapped from YAML "from"


@dataclass(frozen=True)
class ResourceSpec:
    kind: str
    profile: str | None = None
    version: str | None = None
    digest: str | None = None
    api_key_ref: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LayoutSpec:
    nodes: dict[str, dict[str, float]] = field(default_factory=dict)
    blocks: list[dict[str, Any]] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AgentIR:
    """In-memory representation of a clearbox/v1 Agent IR document."""

    api_version: str
    kind: str
    metadata: dict[str, Any]
    inputs: dict[str, str]
    outputs: dict[str, str]
    state: dict[str, StateSpec]
    limits: LimitsSpec
    nodes: tuple[NodeSpec, ...]
    edges: tuple[EdgeSpec, ...]
    commit: tuple[CommitSpec, ...]
    resources: dict[str, ResourceSpec]
    layout: LayoutSpec = field(default_factory=LayoutSpec)

    def node_map(self) -> dict[str, NodeSpec]:
        return {node.id: node for node in self.nodes}

    def semantic_dict(self) -> dict[str, Any]:
        """Return IR dictionary excluding layout (used for plan hashing & ARCH-1 checks)."""
        return {
            "apiVersion": self.api_version,
            "kind": self.kind,
            "metadata": {"name": self.metadata.get("name", "")},
            "spec": {
                "inputs": dict(sorted(self.inputs.items())),
                "outputs": dict(sorted(self.outputs.items())),
                "state": {
                    k: {
                        "type": v.type,
                        "scope": v.scope,
                        "initial": v.initial,
                        "update": v.update,
                    }
                    for k, v in sorted(self.state.items())
                },
                "limits": {
                    "max_steps": self.limits.max_steps,
                    "timeout_ms": self.limits.timeout_ms,
                },
                "nodes": [
                    {
                        "id": n.id,
                        "capability": n.capability,
                        "impl": n.impl,
                        "config": n.config,
                        "read": dict(sorted(n.read.items())),
                        **({"role": n.role} if n.role is not None else {}),
                    }
                    for n in sorted(self.nodes, key=lambda x: x.id)
                ],
                "edges": [
                    {
                        "from": e.source,
                        "to": e.target,
                        **({"condition": e.condition} if e.condition is not None else {}),
                        **({"order": e.order} if e.order is not None else {}),
                    }
                    for e in sorted(self.edges, key=lambda x: (x.source, x.target, x.order or 0))
                ],
                "commit": [
                    {"to": c.target_state, "from": list(c.sources)}
                    for c in sorted(self.commit, key=lambda x: x.target_state)
                ],
                "resources": {
                    k: {
                        "kind": r.kind,
                        **({"profile": r.profile} if r.profile is not None else {}),
                        **({"version": r.version} if r.version is not None else {}),
                        **({"digest": r.digest} if r.digest is not None else {}),
                        **({"api_key_ref": r.api_key_ref} if r.api_key_ref is not None else {}),
                        **r.extra,
                    }
                    for k, r in sorted(self.resources.items())
                },
            },
        }
