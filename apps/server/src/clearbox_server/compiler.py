"""Agent IR -> deterministic ExecutionPlan compiler (ADR-0006)."""

from __future__ import annotations

import hashlib
import heapq
import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from clearbox_plugin_sdk import load_plugin_manifest
from clearbox_server.worker_manager import resolve_native_plugin_dir
from clearbox_spec import (
    AgentIR,
    CapabilityPorts,
    IRValidationError,
    ValidationIssue,
    ValidationResult,
    dump_agent_ir,
    load_schema,
    validate_ir_dict,
)

COMPILER_VERSION = "clearbox-compiler/0.1.0"


@dataclass(frozen=True)
class PlannedInputBinding:
    port: str
    source_kind: str  # "input" | "state" | "node"
    source_ref: str  # e.g. "question", "messages", "prompt.messages"


@dataclass(frozen=True)
class PlannedNode:
    id: str
    capability: str
    impl: str
    config: dict[str, Any]
    input_bindings: tuple[PlannedInputBinding, ...]
    read_bindings: dict[str, str]
    role: str | None = None


@dataclass(frozen=True)
class PlannedCommit:
    target_state: str
    sources: tuple[str, ...]
    update_mode: str  # "replace" | "append"


@dataclass(frozen=True)
class ExecutionPlan:
    """Deterministic plan shared by both orchestrator engine and standalone code exporter."""

    compiler_version: str
    api_version: str
    agent_name: str
    plan_hash: str
    inputs: dict[str, str]
    outputs: dict[str, str]
    output_bindings: dict[str, str]
    state: dict[str, dict[str, Any]]
    limits: dict[str, int]
    nodes: tuple[PlannedNode, ...]
    execution_order: tuple[str, ...]
    commits: tuple[PlannedCommit, ...]
    resources: dict[str, dict[str, Any]]

    def node_map(self) -> dict[str, PlannedNode]:
        return {n.id: n for n in self.nodes}

    def resolved_model_map(self) -> dict[str, str]:
        """Resolve logical resource refs (e.g. models/lesson-chat -> lesson-chat-v1)."""
        resolved: dict[str, str] = {}
        for ref, spec in self.resources.items():
            if spec.get("profile"):
                resolved[ref] = str(spec["profile"])
            elif spec.get("version"):
                resolved[ref] = str(spec["version"])
            else:
                resolved[ref] = ref
        return resolved

    def to_dict(self) -> dict[str, Any]:
        return {
            "compiler_version": self.compiler_version,
            "api_version": self.api_version,
            "agent_name": self.agent_name,
            "plan_hash": self.plan_hash,
            "inputs": dict(self.inputs),
            "outputs": dict(self.outputs),
            "output_bindings": dict(self.output_bindings),
            "state": dict(self.state),
            "limits": dict(self.limits),
            "nodes": [
                {
                    "id": n.id,
                    "capability": n.capability,
                    "impl": n.impl,
                    "config": dict(n.config),
                    "input_bindings": [
                        {
                            "port": b.port,
                            "source_kind": b.source_kind,
                            "source_ref": b.source_ref,
                        }
                        for b in n.input_bindings
                    ],
                    "read_bindings": dict(n.read_bindings),
                    **({"role": n.role} if n.role is not None else {}),
                }
                for n in self.nodes
            ],
            "execution_order": list(self.execution_order),
            "commits": [
                {
                    "target_state": c.target_state,
                    "sources": list(c.sources),
                    "update_mode": c.update_mode,
                }
                for c in self.commits
            ],
            "resources": dict(self.resources),
        }


def compute_plan_hash(ir: AgentIR) -> str:
    """Hash ONLY semantic fields (layout is deliberately excluded per ARCH-1)."""
    payload = json.dumps(
        {
            "compiler_version": COMPILER_VERSION,
            "semantic": ir.semantic_dict(),
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _load_registered_node_schemas(
    plugin_dirs: tuple[Path, ...] | None = None,
) -> dict[str, dict[str, Any]]:
    """Load config_schema and metadata from installed plugin manifests without importing plugin code."""
    schemas: dict[str, dict[str, Any]] = {}
    dirs = plugin_dirs if plugin_dirs is not None else (resolve_native_plugin_dir(),)
    for pdir in dirs:
        if not (pdir / "plugin.yaml").exists():
            continue
        manifest = load_plugin_manifest(pdir, validate_contracts=False)
        for entry in manifest.provides:
            schemas[entry.node] = entry.config_schema
    return schemas


def compile_agent_ir(
    ir: AgentIR,
    *,
    capability_ports: dict[str, CapabilityPorts] | None = None,
    registered_impls: dict[str, dict[str, Any]] | None = None,
) -> ExecutionPlan:
    """Validate and compile an AgentIR into a deterministic ExecutionPlan."""
    raw = dump_agent_ir(ir)
    validation: ValidationResult = validate_ir_dict(
        raw, load_schema(), capability_ports=capability_ports
    )
    if not validation.is_valid:
        raise IRValidationError(validation)

    # Validate node impl existence & config against plugin config_schema (FIX-03)
    impl_schemas = (
        registered_impls if registered_impls is not None else _load_registered_node_schemas()
    )
    compile_issues: list[ValidationIssue] = []
    for idx, node in enumerate(ir.nodes):
        if node.impl not in impl_schemas:
            compile_issues.append(
                ValidationIssue(
                    code="IR_UNKNOWN_IMPL",
                    field_path=f"$.spec.nodes[{idx}].impl",
                    message=f"Unknown node implementation {node.impl!r}.",
                    suggestion=f"Use a registered implementation: {sorted(impl_schemas)}.",
                    node_id=node.id,
                )
            )
            continue
        cfg_validator = Draft202012Validator(impl_schemas[node.impl])
        for err in sorted(
            cfg_validator.iter_errors(node.config), key=lambda e: list(e.absolute_path)
        ):
            sub_path = "".join(
                f"[{p}]" if isinstance(p, int) else f".{p}" for p in err.absolute_path
            )
            compile_issues.append(
                ValidationIssue(
                    code="IR_INVALID_CONFIG",
                    field_path=f"$.spec.nodes[{idx}].config{sub_path}",
                    message=f"Invalid config for {node.id!r} ({node.impl}): {err.message}",
                    suggestion="Update node config to satisfy the plugin config_schema.",
                    node_id=node.id,
                )
            )
    if compile_issues:
        raise IRValidationError(ValidationResult(issues=tuple(compile_issues)))

    node_ids = sorted(n.id for n in ir.nodes)
    node_id_set = set(node_ids)

    indegree: dict[str, int] = dict.fromkeys(node_ids, 0)
    adj: dict[str, list[str]] = defaultdict(list)
    incoming_by_node: dict[str, list[PlannedInputBinding]] = defaultdict(list)
    output_bindings: dict[str, str] = {}

    for edge in ir.edges:
        src_owner, src_port = edge.source.split(".", 1)
        dst_owner, dst_port = edge.target.split(".", 1)
        if dst_owner == "$output":
            output_bindings[dst_port] = edge.source
            continue
        if dst_owner in node_id_set:
            if src_owner == "$input":
                incoming_by_node[dst_owner].append(
                    PlannedInputBinding(port=dst_port, source_kind="input", source_ref=src_port)
                )
            elif src_owner in node_id_set:
                incoming_by_node[dst_owner].append(
                    PlannedInputBinding(port=dst_port, source_kind="node", source_ref=edge.source)
                )
                adj[src_owner].append(dst_owner)
                indegree[dst_owner] += 1

    # Deterministic topological sort using lexicographically smallest ready node ID.
    ready_heap = [nid for nid in node_ids if indegree[nid] == 0]
    heapq.heapify(ready_heap)
    execution_order: list[str] = []
    while ready_heap:
        current = heapq.heappop(ready_heap)
        execution_order.append(current)
        for nxt in sorted(adj.get(current, [])):
            indegree[nxt] -= 1
            if indegree[nxt] == 0:
                heapq.heappush(ready_heap, nxt)

    if len(execution_order) != len(node_ids):
        raise ValueError("Internal compiler error: cycle survived semantic validation.")

    node_lookup = ir.node_map()
    planned_nodes: list[PlannedNode] = []
    for nid in execution_order:
        n = node_lookup[nid]
        bindings = list(incoming_by_node.get(nid, []))
        for port_name, state_key in sorted(n.read.items()):
            bindings.append(
                PlannedInputBinding(port=port_name, source_kind="state", source_ref=state_key)
            )
        bindings.sort(key=lambda b: b.port)
        planned_nodes.append(
            PlannedNode(
                id=n.id,
                capability=n.capability,
                impl=n.impl,
                config=dict(n.config),
                input_bindings=tuple(bindings),
                read_bindings=dict(sorted(n.read.items())),
                role=n.role,
            )
        )

    state_dict = {
        k: {
            "type": s.type,
            "scope": s.scope,
            "initial": s.initial,
            "update": s.update,
        }
        for k, s in sorted(ir.state.items())
    }
    commits = tuple(
        PlannedCommit(
            target_state=c.target_state,
            sources=tuple(c.sources),
            update_mode=ir.state[c.target_state].update,
        )
        for c in ir.commit
    )
    resources = {
        k: {
            "kind": r.kind,
            **({"profile": r.profile} if r.profile is not None else {}),
            **({"version": r.version} if r.version is not None else {}),
            **({"digest": r.digest} if r.digest is not None else {}),
            **({"api_key_ref": r.api_key_ref} if r.api_key_ref is not None else {}),
            **r.extra,
        }
        for k, r in sorted(ir.resources.items())
    }

    return ExecutionPlan(
        compiler_version=COMPILER_VERSION,
        api_version=ir.api_version,
        agent_name=str(ir.metadata.get("name", "")),
        plan_hash=compute_plan_hash(ir),
        inputs=dict(sorted(ir.inputs.items())),
        outputs=dict(sorted(ir.outputs.items())),
        output_bindings=dict(sorted(output_bindings.items())),
        state=state_dict,
        limits={"max_steps": ir.limits.max_steps, "timeout_ms": ir.limits.timeout_ms},
        nodes=tuple(planned_nodes),
        execution_order=tuple(execution_order),
        commits=commits,
        resources=resources,
    )
