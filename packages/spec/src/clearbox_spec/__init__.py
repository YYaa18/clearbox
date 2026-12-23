"""Clearbox Agent IR (clearbox/v1) package."""

from __future__ import annotations

from clearbox_spec.io import (
    IRValidationError,
    dump_agent_ir,
    dump_agent_ir_yaml,
    load_agent_ir,
    load_agent_ir_file,
    load_schema,
    roundtrip_agent_ir_yaml,
)
from clearbox_spec.models import (
    AgentIR,
    CommitSpec,
    EdgeSpec,
    LayoutSpec,
    LimitsSpec,
    NodeSpec,
    ResourceSpec,
    StateSpec,
    ValidationIssue,
    ValidationResult,
)
from clearbox_spec.validation import (
    BUILTIN_CAPABILITY_PORTS,
    SUPPORTED_API_VERSION,
    CapabilityPorts,
    PortSignature,
    validate_ir_dict,
    validate_ir_semantics,
    validate_ir_structure,
)

__all__ = [
    "BUILTIN_CAPABILITY_PORTS",
    "SUPPORTED_API_VERSION",
    "AgentIR",
    "CapabilityPorts",
    "CommitSpec",
    "EdgeSpec",
    "IRValidationError",
    "LayoutSpec",
    "LimitsSpec",
    "NodeSpec",
    "PortSignature",
    "ResourceSpec",
    "StateSpec",
    "ValidationIssue",
    "ValidationResult",
    "dump_agent_ir",
    "dump_agent_ir_yaml",
    "load_agent_ir",
    "load_agent_ir_file",
    "load_schema",
    "roundtrip_agent_ir_yaml",
    "validate_ir_dict",
    "validate_ir_semantics",
    "validate_ir_structure",
]
