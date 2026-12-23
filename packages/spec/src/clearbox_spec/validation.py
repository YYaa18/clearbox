"""Structural and semantic validators for Clearbox Agent IR v1."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from typing import Any

from jsonschema import Draft202012Validator

from clearbox_spec.models import ValidationIssue, ValidationResult

SUPPORTED_API_VERSION = "clearbox/v1"
RESERVED_BOUNDARIES = frozenset({"$input", "$output"})
LIST_TYPES = frozenset({"MessageList", "DocumentList"})


@dataclass(frozen=True)
class PortSignature:
    type: str
    required: bool = True
    multi: bool = False


@dataclass(frozen=True)
class CapabilityPorts:
    inputs: dict[str, PortSignature]
    outputs: dict[str, PortSignature]


# Default capability port registry used for M1 validation & F02 tests.
# Plugins may register or extend this map at runtime via the manifest loader.
BUILTIN_CAPABILITY_PORTS: dict[str, CapabilityPorts] = {
    "memory.buffer": CapabilityPorts(
        inputs={"history": PortSignature("MessageList", required=False)},
        outputs={"history": PortSignature("MessageList")},
    ),
    "prompt.template": CapabilityPorts(
        inputs={
            "question": PortSignature("Text", required=True),
            "history": PortSignature("MessageList", required=False),
            "context": PortSignature("DocumentList", required=False),
        },
        outputs={
            "messages": PortSignature("MessageList"),
            "current_user": PortSignature("Message"),
        },
    ),
    "prompt.output_parser": CapabilityPorts(
        inputs={"message": PortSignature("Message", required=True)},
        outputs={"text": PortSignature("Text"), "data": PortSignature("JSON")},
    ),
    "model.chat": CapabilityPorts(
        inputs={
            "messages": PortSignature("MessageList", required=True),
            "tools": PortSignature("JSON", required=False),
        },
        outputs={"reply": PortSignature("Message")},
    ),
    "flow.loop": CapabilityPorts(
        inputs={
            "input": PortSignature("MessageList", required=True),
            "iteration": PortSignature("MessageList", required=False),
        },
        outputs={"output": PortSignature("MessageList")},
    ),
}


def _json_path(path_parts: list[Any]) -> str:
    out = "$"
    for part in path_parts:
        if isinstance(part, int):
            out += f"[{part}]"
        else:
            out += f".{part}"
    return out


def _split_ref(ref: str) -> tuple[str, str]:
    owner, port = ref.split(".", 1)
    return owner, port


def validate_ir_structure(data: Any, schema: dict[str, Any]) -> list[ValidationIssue]:
    """Validate raw parsed YAML against version rules and JSON Schema."""
    issues: list[ValidationIssue] = []
    if not isinstance(data, dict):
        return [
            ValidationIssue(
                code="IR_SCHEMA_ERROR",
                field_path="$",
                message=f"Agent IR root must be a mapping, got {type(data).__name__}.",
                suggestion="Provide a valid YAML mapping starting with apiVersion: clearbox/v1.",
            )
        ]

    if "apiVersion" not in data:
        issues.append(
            ValidationIssue(
                code="IR_MISSING_VERSION",
                field_path="$.apiVersion",
                message="Missing required field 'apiVersion'.",
                suggestion="Add 'apiVersion: clearbox/v1' at the top of the Agent IR file.",
            )
        )
        return issues

    version = data.get("apiVersion")
    if version != SUPPORTED_API_VERSION:
        issues.append(
            ValidationIssue(
                code="IR_UNSUPPORTED_VERSION",
                field_path="$.apiVersion",
                message=f"Unsupported apiVersion {version!r}; expected {SUPPORTED_API_VERSION!r}.",
                suggestion=f"Use '{SUPPORTED_API_VERSION}' or run a migration script for older IRs.",
            )
        )
        return issues

    validator = Draft202012Validator(schema)
    for err in sorted(validator.iter_errors(data), key=lambda e: list(e.absolute_path)):
        path = _json_path(list(err.absolute_path))
        issues.append(
            ValidationIssue(
                code="IR_SCHEMA_ERROR",
                field_path=path,
                message=err.message,
                suggestion=f"Fix the value at {path} to satisfy clearbox/v1 schema.",
            )
        )
    return issues


def _check_initial_value(state_type: str, value: Any) -> bool:
    if state_type in LIST_TYPES:
        return isinstance(value, list)
    if state_type == "Text":
        return isinstance(value, str)
    if state_type == "JSON":
        return True
    if state_type in {
        "Message",
        "Document",
        "ToolCall",
        "ToolResult",
        "Embedding",
        "ResourceRef",
        "State",
    }:
        return value is None or isinstance(value, dict)
    return True


def validate_ir_semantics(
    data: dict[str, Any],
    capability_ports: dict[str, CapabilityPorts] | None = None,
) -> list[ValidationIssue]:
    """Validate references, port types, write conflicts, cycles, and loop limits."""
    ports_map = capability_ports or BUILTIN_CAPABILITY_PORTS
    issues: list[ValidationIssue] = []

    spec = data.get("spec", {})
    inputs: dict[str, str] = spec.get("inputs", {})
    outputs: dict[str, str] = spec.get("outputs", {})
    state: dict[str, dict[str, Any]] = spec.get("state", {})
    nodes: list[dict[str, Any]] = spec.get("nodes", [])
    edges: list[dict[str, Any]] = spec.get("edges", [])
    commits: list[dict[str, Any]] = spec.get("commit", [])
    resources: dict[str, dict[str, Any]] = spec.get("resources", {})

    # 1. Check unique node IDs & reserved names
    node_by_id: dict[str, dict[str, Any]] = {}
    for idx, node in enumerate(nodes):
        node_id = node["id"]
        if node_id in RESERVED_BOUNDARIES or node_id.startswith("$"):
            issues.append(
                ValidationIssue(
                    code="IR_RESERVED_NAME_CONFLICT",
                    field_path=f"$.spec.nodes[{idx}].id",
                    message=f"Node id {node_id!r} conflicts with reserved boundary name.",
                    suggestion="Rename the node id without leading '$' or reserved names.",
                    node_id=node_id,
                )
            )
        if node_id in node_by_id:
            issues.append(
                ValidationIssue(
                    code="IR_DUPLICATE_NODE_ID",
                    field_path=f"$.spec.nodes[{idx}].id",
                    message=f"Duplicate node id {node_id!r}.",
                    suggestion="Ensure every node in spec.nodes has a unique id.",
                    node_id=node_id,
                )
            )
        else:
            node_by_id[node_id] = node

    # 2. Check state rules & reserved names
    for state_name, state_spec in state.items():
        if state_name in RESERVED_BOUNDARIES or state_name.startswith("$"):
            issues.append(
                ValidationIssue(
                    code="IR_RESERVED_NAME_CONFLICT",
                    field_path=f"$.spec.state.{state_name}",
                    message=f"State key {state_name!r} conflicts with reserved boundary name.",
                    suggestion="Choose a state key that does not start with '$'.",
                )
            )
        if state_spec.get("update") == "append" and state_spec.get("type") not in LIST_TYPES:
            issues.append(
                ValidationIssue(
                    code="IR_INVALID_STATE_UPDATE",
                    field_path=f"$.spec.state.{state_name}.update",
                    message=(
                        f"State {state_name!r} uses update='append' with non-list type "
                        f"{state_spec.get('type')!r}."
                    ),
                    suggestion="Change update to 'replace' or use a list type (MessageList/DocumentList).",
                )
            )
        if not _check_initial_value(state_spec.get("type", ""), state_spec.get("initial")):
            issues.append(
                ValidationIssue(
                    code="IR_INVALID_STATE_INITIAL",
                    field_path=f"$.spec.state.{state_name}.initial",
                    message=(
                        f"Initial value {state_spec.get('initial')!r} is incompatible with "
                        f"state type {state_spec.get('type')!r}."
                    ),
                    suggestion=f"Provide an initial value matching {state_spec.get('type')!r}.",
                )
            )

    # 3. Check node config (loop limits & resource references) & state reads
    bound_inputs: dict[str, set[str]] = defaultdict(set)
    target_sources: dict[str, list[str]] = defaultdict(list)
    for idx, node in enumerate(nodes):
        node_id = node["id"]
        cap = node["capability"]
        config = node.get("config") or {}
        if cap == "flow.loop":
            max_iter = config.get("max_iterations")
            if isinstance(max_iter, bool) or not isinstance(max_iter, int) or max_iter <= 0:
                issues.append(
                    ValidationIssue(
                        code="IR_INVALID_LOOP_LIMIT",
                        field_path=f"$.spec.nodes[{idx}].config.max_iterations",
                        message=f"Loop node {node_id!r} requires positive integer max_iterations, got {max_iter!r}.",
                        suggestion="Set config.max_iterations to a positive integer (e.g., 5).",
                        node_id=node_id,
                    )
                )
        model_ref = config.get("model")
        if (
            cap == "model.chat"
            and isinstance(model_ref, str)
            and model_ref.startswith("models/")
            and model_ref not in resources
        ):
            issues.append(
                ValidationIssue(
                    code="IR_UNKNOWN_RESOURCE",
                    field_path=f"$.spec.nodes[{idx}].config.model",
                    message=f"Node {node_id!r} references undeclared resource {model_ref!r}.",
                    suggestion=f"Declare {model_ref!r} under spec.resources.",
                    node_id=node_id,
                )
            )

        reads: dict[str, str] = node.get("read") or {}
        cap_def = ports_map.get(cap)
        for port_name, state_key in reads.items():
            if state_key not in state:
                issues.append(
                    ValidationIssue(
                        code="IR_UNKNOWN_STATE_REF",
                        field_path=f"$.spec.nodes[{idx}].read.{port_name}",
                        message=f"Node {node_id!r} reads undeclared state key {state_key!r}.",
                        suggestion=f"Declare {state_key!r} under spec.state.",
                        node_id=node_id,
                    )
                )
                continue
            if cap_def is not None:
                port_sig = cap_def.inputs.get(port_name)
                if port_sig is None:
                    issues.append(
                        ValidationIssue(
                            code="IR_UNKNOWN_PORT_REF",
                            field_path=f"$.spec.nodes[{idx}].read.{port_name}",
                            message=f"Node {node_id!r} ({cap}) has no input port {port_name!r}.",
                            suggestion=f"Valid input ports: {sorted(cap_def.inputs.keys())}.",
                            node_id=node_id,
                        )
                    )
                elif port_sig.type != state[state_key]["type"]:
                    issues.append(
                        ValidationIssue(
                            code="IR_TYPE_MISMATCH",
                            field_path=f"$.spec.nodes[{idx}].read.{port_name}",
                            message=(
                                f"State {state_key!r} ({state[state_key]['type']}) does not match "
                                f"input port {node_id}.{port_name} ({port_sig.type})."
                            ),
                            suggestion="Match state type with target input port canonical type.",
                            node_id=node_id,
                        )
                    )
            bound_inputs[node_id].add(port_name)
            target_sources[f"{node_id}.{port_name}"].append(f"read:{state_key}")

    def _resolve_source_type(ref: str, path: str, edge_index: int | None = None) -> str | None:
        owner, port = _split_ref(ref)
        if owner == "$input":
            if port not in inputs:
                issues.append(
                    ValidationIssue(
                        code="IR_UNKNOWN_PORT_REF",
                        field_path=path,
                        message=f"Input boundary has no field {port!r}.",
                        suggestion=f"Declare {port!r} in spec.inputs or pick one of {sorted(inputs)}.",
                        edge_index=edge_index,
                    )
                )
                return None
            return inputs[port]
        if owner not in node_by_id:
            issues.append(
                ValidationIssue(
                    code="IR_UNKNOWN_NODE_REF",
                    field_path=path,
                    message=f"Reference {ref!r} points to unknown node {owner!r}.",
                    suggestion="Check node IDs in spec.nodes.",
                    node_id=owner,
                    edge_index=edge_index,
                )
            )
            return None
        cap_name = node_by_id[owner]["capability"]
        cap_def = ports_map.get(cap_name)
        if cap_def is None:
            return None
        port_sig = cap_def.outputs.get(port)
        if port_sig is None:
            issues.append(
                ValidationIssue(
                    code="IR_UNKNOWN_PORT_REF",
                    field_path=path,
                    message=f"Node {owner!r} ({cap_name}) has no output port {port!r}.",
                    suggestion=f"Valid output ports: {sorted(cap_def.outputs.keys())}.",
                    node_id=owner,
                    edge_index=edge_index,
                )
            )
            return None
        return port_sig.type

    def _resolve_target_port(ref: str, path: str, edge_index: int) -> tuple[str | None, bool]:
        owner, port = _split_ref(ref)
        if owner == "$output":
            if port not in outputs:
                issues.append(
                    ValidationIssue(
                        code="IR_UNKNOWN_PORT_REF",
                        field_path=path,
                        message=f"Output boundary has no field {port!r}.",
                        suggestion=f"Declare {port!r} in spec.outputs or pick one of {sorted(outputs)}.",
                        edge_index=edge_index,
                    )
                )
                return None, False
            return outputs[port], False
        if owner not in node_by_id:
            issues.append(
                ValidationIssue(
                    code="IR_UNKNOWN_NODE_REF",
                    field_path=path,
                    message=f"Edge target {ref!r} points to unknown node {owner!r}.",
                    suggestion="Check node IDs in spec.nodes.",
                    node_id=owner,
                    edge_index=edge_index,
                )
            )
            return None, False
        cap_name = node_by_id[owner]["capability"]
        cap_def = ports_map.get(cap_name)
        if cap_def is None:
            return None, False
        port_sig = cap_def.inputs.get(port)
        if port_sig is None:
            issues.append(
                ValidationIssue(
                    code="IR_UNKNOWN_PORT_REF",
                    field_path=path,
                    message=f"Node {owner!r} ({cap_name}) has no input port {port!r}.",
                    suggestion=f"Valid input ports: {sorted(cap_def.inputs.keys())}.",
                    node_id=owner,
                    edge_index=edge_index,
                )
            )
            return None, False
        return port_sig.type, port_sig.multi

    # 4. Validate edges, port types, scalar multi-source, reachable outputs, and graph cycles
    connected_outputs: set[str] = set()
    adj: dict[str, list[tuple[str, int]]] = defaultdict(list)

    for idx, edge in enumerate(edges):
        src = edge["from"]
        dst = edge["to"]
        src_type = _resolve_source_type(src, f"$.spec.edges[{idx}].from", edge_index=idx)
        dst_type, is_multi = _resolve_target_port(dst, f"$.spec.edges[{idx}].to", edge_index=idx)

        target_sources[dst].append(f"edge[{idx}]:{src}")
        if not is_multi and len(target_sources[dst]) > 1:
            issues.append(
                ValidationIssue(
                    code="IR_MULTI_SOURCE_PORT",
                    field_path=f"$.spec.edges[{idx}].to",
                    message=(
                        f"Scalar input port {dst!r} has multiple sources: {target_sources[dst]}."
                    ),
                    suggestion="Keep a single source (either edge or read binding) for this scalar port.",
                    edge_index=idx,
                )
            )

        if src_type is not None and dst_type is not None and src_type != dst_type:
            issues.append(
                ValidationIssue(
                    code="IR_TYPE_MISMATCH",
                    field_path=f"$.spec.edges[{idx}]",
                    message=f"Cannot connect {src} ({src_type}) to {dst} ({dst_type}).",
                    suggestion="Connect ports with identical canonical types.",
                    edge_index=idx,
                )
            )

        dst_owner, dst_port = _split_ref(dst)
        src_owner, _ = _split_ref(src)
        if dst_owner == "$output":
            connected_outputs.add(dst_port)
        elif dst_owner in node_by_id:
            bound_inputs[dst_owner].add(dst_port)
            if src_owner in node_by_id:
                adj[src_owner].append((dst_owner, idx))

    # 5. Check required node inputs and reachable declared outputs
    for node_id, node in sorted(node_by_id.items()):
        cap_def = ports_map.get(node["capability"])
        if cap_def is None:
            continue
        for port_name, sig in sorted(cap_def.inputs.items()):
            if sig.required and port_name not in bound_inputs[node_id]:
                issues.append(
                    ValidationIssue(
                        code="IR_MISSING_REQUIRED_INPUT",
                        field_path=f"$.spec.nodes[{node_id}].inputs.{port_name}",
                        message=f"Required input port {node_id}.{port_name} ({sig.type}) is unbound.",
                        suggestion=f"Add an edge or read binding targeting {node_id}.{port_name}.",
                        node_id=node_id,
                    )
                )

    for out_name in sorted(outputs):
        if out_name not in connected_outputs:
            issues.append(
                ValidationIssue(
                    code="IR_UNREACHABLE_OUTPUT",
                    field_path=f"$.spec.outputs.{out_name}",
                    message=f"Declared output {out_name!r} has no incoming edge.",
                    suggestion=f"Connect a node output port to '$output.{out_name}'.",
                )
            )

    # 6. Check commit rules & duplicate commit targets
    commit_targets: set[str] = set()
    for idx, commit_rule in enumerate(commits):
        target_state = commit_rule["to"]
        if target_state not in state:
            issues.append(
                ValidationIssue(
                    code="IR_UNKNOWN_STATE_REF",
                    field_path=f"$.spec.commit[{idx}].to",
                    message=f"Commit target {target_state!r} is not declared in spec.state.",
                    suggestion=f"Declare {target_state!r} in spec.state or fix commit.to.",
                )
            )
            continue
        if target_state in commit_targets:
            issues.append(
                ValidationIssue(
                    code="IR_DUPLICATE_COMMIT_TARGET",
                    field_path=f"$.spec.commit[{idx}].to",
                    message=f"Multiple commit rules target state key {target_state!r}.",
                    suggestion="Merge sources into a single commit rule for this state key.",
                )
            )
        commit_targets.add(target_state)
        state_type = state[target_state]["type"]
        update_mode = state[target_state]["update"]
        sources_list = commit_rule.get("from", [])
        if update_mode == "replace" and len(sources_list) != 1:
            issues.append(
                ValidationIssue(
                    code="IR_INVALID_COMMIT",
                    field_path=f"$.spec.commit[{idx}].from",
                    message=(
                        f"Commit rule for state {target_state!r} with update='replace' "
                        f"requires exactly 1 source, got {len(sources_list)}."
                    ),
                    suggestion="Use update='append' for multiple sources or provide a single matching source.",
                )
            )
        for s_idx, src_ref in enumerate(sources_list):
            src_type = _resolve_source_type(src_ref, f"$.spec.commit[{idx}].from[{s_idx}]")
            if src_type is None:
                continue
            if update_mode == "append":
                if state_type == "MessageList" and src_type in {"Message", "MessageList"}:
                    continue
                if state_type == "DocumentList" and src_type in {"Document", "DocumentList"}:
                    continue
            if src_type != state_type:
                issues.append(
                    ValidationIssue(
                        code="IR_TYPE_MISMATCH",
                        field_path=f"$.spec.commit[{idx}].from[{s_idx}]",
                        message=(
                            f"Commit source {src_ref!r} ({src_type}) is incompatible with "
                            f"state {target_state!r} ({state_type}, update={update_mode!r})."
                        ),
                        suggestion="Ensure commit source types match or use update='append' for list elements.",
                    )
                )

    # 7. Cycle detection on ordinary edges (3-color DFS)
    color: dict[str, int] = dict.fromkeys(node_by_id, 0)  # 0=white, 1=gray, 2=black
    cycle_edges_reported: set[int] = set()

    def _dfs(u: str) -> None:
        color[u] = 1
        for v, edge_idx in adj.get(u, []):
            if color[v] == 1 and edge_idx not in cycle_edges_reported:
                cycle_edges_reported.add(edge_idx)
                issues.append(
                    ValidationIssue(
                        code="IR_CYCLE_DETECTED",
                        field_path=f"$.spec.edges[{edge_idx}]",
                        message=f"Cycle detected involving ordinary edge {u} -> {v}.",
                        suggestion="Remove the cycle or use a bounded flow.loop node with max_iterations.",
                        node_id=u,
                        edge_index=edge_idx,
                    )
                )
            elif color[v] == 0:
                _dfs(v)
        color[u] = 2

    for nid in sorted(node_by_id):
        if color[nid] == 0:
            _dfs(nid)

    return issues


def validate_ir_dict(
    data: Any,
    schema: dict[str, Any],
    capability_ports: dict[str, CapabilityPorts] | None = None,
) -> ValidationResult:
    """Run structural validation first; run semantic validation when structure passes."""
    struct_issues = validate_ir_structure(data, schema)
    if struct_issues:
        return ValidationResult(issues=tuple(struct_issues))
    sem_issues = validate_ir_semantics(data, capability_ports=capability_ports)
    return ValidationResult(issues=tuple(sem_issues))
