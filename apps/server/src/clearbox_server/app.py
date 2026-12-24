"""Local-first HTTP service (127.0.0.1 only) serving Clearbox Studio API and built web assets."""

from __future__ import annotations

import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from clearbox_canonical_types import is_type_compatible
from clearbox_server.catalog import build_catalog, resolve_recording_path
from clearbox_server.compiler import compile_agent_ir
from clearbox_server.engine import OrchestratorEngine
from clearbox_server.gateway import GatewayError, ModelGateway, RecordingBook
from clearbox_server.state import LocalDatabase
from clearbox_server.worker_manager import WorkerManager
from clearbox_spec import (
    BUILTIN_CAPABILITY_PORTS,
    IRValidationError,
    dump_agent_ir,
    load_agent_ir,
    load_agent_ir_file,
    load_schema,
    validate_ir_dict,
)

ROOT_DIR = Path(__file__).resolve().parents[4]
DEFAULT_WEB_DIST = ROOT_DIR / "apps" / "web" / "dist"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
MUTATING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})


class RunRequest(BaseModel):
    agent_path: str
    recording_path: str
    question: str
    session_id: str = "default"
    project_id: str = "default"
    branch: str | None = None
    fault_injection: str | None = None


class ValidateIRRequest(BaseModel):
    ir: dict[str, Any] | None = None
    yaml_text: str | None = Field(default=None, alias="yaml")

    model_config = {"populate_by_name": True}


class CheckEdgeRequest(BaseModel):
    source_type: str
    target_type: str
    target_is_scalar: bool = True
    existing_sources: list[str] = Field(default_factory=list)


class SaveAgentRequest(BaseModel):
    agent_id: str | None = None
    name: str = Field(min_length=1, max_length=120)
    ir: dict[str, Any]
    recording_id: str | None = None


class ResolveBindingsRequest(BaseModel):
    ir: dict[str, Any]
    recording_id: str
    node_bindings: dict[str, str] = Field(default_factory=dict)


class StudioRunRequest(BaseModel):
    ir: dict[str, Any]
    recording_id: str = "f01-remember-name"
    branch: str | None = None
    project_id: str = "default"
    session_id: str = "default"
    question: str
    node_bindings: dict[str, str] = Field(default_factory=dict)
    fault_injection: str | None = None
    retry_of_run_id: str | None = None


def _parse_ir_input(ir_dict: dict[str, Any] | None, yaml_text: str | None) -> Any:
    if yaml_text is not None:
        return load_agent_ir(yaml_text)
    if ir_dict is not None:
        return load_agent_ir(yaml.safe_dump(ir_dict, allow_unicode=True, sort_keys=False))
    raise HTTPException(status_code=400, detail="Provide either 'ir' or 'yaml'.")


def _extract_host_port(host_header: str) -> tuple[str, int | None]:
    parsed = urlparse(f"//{host_header}")
    return (parsed.hostname or "").lower(), parsed.port


def _is_origin_allowed(origin: str, request_host: str) -> bool:
    extra_env = os.environ.get("CLEARBOX_ALLOWED_ORIGINS", "")
    extra_allowed = {item.strip().rstrip("/") for item in extra_env.split(",") if item.strip()}
    norm_origin = origin.rstrip("/")
    if norm_origin in extra_allowed:
        return True
    parsed_origin = urlparse(norm_origin)
    if parsed_origin.scheme not in ("http", "https"):
        return False
    origin_host = (parsed_origin.hostname or "").lower()
    if origin_host not in LOOPBACK_HOSTS:
        return False
    req_host, req_port = _extract_host_port(request_host)
    if req_host == "testserver":
        return True
    # Allow same port on loopback (e.g. http://127.0.0.1:8765 vs http://localhost:8765)
    # and standard Vite dev server only when explicitly running on loopback.
    return parsed_origin.port == req_port


def create_app(
    *,
    db_path: Path | str = ":memory:",
    workers: WorkerManager | None = None,
    web_dist_dir: Path | None = None,
) -> FastAPI:
    db = LocalDatabase(db_path)
    wm = workers or WorkerManager()
    wm.ensure_started("native")
    engine = OrchestratorEngine(db=db, workers=wm)
    static_dir = web_dist_dir if web_dist_dir is not None else DEFAULT_WEB_DIST

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> Any:
        try:
            yield
        finally:
            wm.shutdown_all()
            db.close()

    app = FastAPI(title="Clearbox Local Runtime", version="0.2.0", lifespan=lifespan)
    app.state.db = db
    app.state.workers = wm
    app.state.engine = engine

    @app.middleware("http")
    async def loopback_origin_guard(request: Request, call_next: Any) -> Any:
        """Reject non-loopback Host headers and unauthorized cross-origin mutations (NFR-06)."""
        host_header = request.headers.get("host", "")
        if host_header:
            hostname, _ = _extract_host_port(host_header)
            if hostname and hostname not in LOOPBACK_HOSTS and hostname != "testserver":
                return JSONResponse(
                    status_code=403,
                    content={
                        "error_type": "forbidden_host",
                        "message": f"Refused request for non-loopback Host {host_header!r}.",
                    },
                )
        if request.method in MUTATING_METHODS:
            origin = request.headers.get("origin")
            if origin and not _is_origin_allowed(origin, host_header):
                return JSONResponse(
                    status_code=403,
                    content={
                        "error_type": "forbidden_origin",
                        "message": f"Refused cross-origin state mutation from {origin!r}.",
                    },
                )
        return await call_next(request)

    # --- Existing M1 endpoints (preserved unchanged) ---

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "server_pid": os.getpid(), "workers": wm.list_workers()}

    @app.get("/workers")
    def list_workers() -> dict[str, Any]:
        return {"workers": wm.list_workers()}

    @app.post("/workers/{plugin_id}/restart")
    def restart_worker(plugin_id: str) -> dict[str, Any]:
        try:
            info = wm.restart(plugin_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"worker": info.to_dict()}

    @app.post("/runs")
    def trigger_run(body: RunRequest) -> dict[str, Any]:
        try:
            ir = load_agent_ir_file(Path(body.agent_path))
            plan = compile_agent_ir(ir)
        except IRValidationError as exc:
            raise HTTPException(status_code=422, detail=exc.result.to_dict()) from exc
        recording = RecordingBook.from_file(Path(body.recording_path))
        gateway = ModelGateway(
            mode="replay",
            recording=recording,
            branch=body.branch,
            fault_injection=body.fault_injection,
        )
        res = engine.run(
            plan=plan,
            inputs={"question": body.question},
            gateway=gateway,
            project_id=body.project_id,
            session_id=body.session_id,
        )
        return res.to_dict()

    # --- M2 Studio API ---

    @app.get("/api/catalog")
    def api_catalog() -> dict[str, Any]:
        return build_catalog()

    @app.post("/api/ir/validate")
    def api_validate_ir(body: ValidateIRRequest) -> dict[str, Any]:
        try:
            raw_dict = body.ir if body.ir is not None else yaml.safe_load(body.yaml_text or "")
            if not isinstance(raw_dict, dict):
                return {
                    "valid": False,
                    "issues": [
                        {
                            "code": "IR_ROOT_TYPE",
                            "field_path": "$",
                            "message": "Agent IR YAML must parse to a mapping object.",
                            "suggestion": "Provide a valid clearbox/v1 YAML document.",
                        }
                    ],
                }
            validation = validate_ir_dict(raw_dict, load_schema())
            if not validation.is_valid:
                return validation.to_dict()
            ir = load_agent_ir(yaml.safe_dump(raw_dict, allow_unicode=True, sort_keys=False))
            plan = compile_agent_ir(ir)
            dumped = dump_agent_ir(ir)
            return {
                "valid": True,
                "issues": [],
                "ir": dumped,
                "yaml": yaml.safe_dump(dumped, allow_unicode=True, sort_keys=False),
                "plan_hash": plan.plan_hash,
                "execution_order": list(plan.execution_order),
            }
        except IRValidationError as exc:
            return exc.result.to_dict()
        except yaml.YAMLError as exc:
            return {
                "valid": False,
                "issues": [
                    {
                        "code": "IR_YAML_SYNTAX",
                        "field_path": "$",
                        "message": f"YAML syntax error: {exc}",
                        "suggestion": "Fix indentation, quotes, or colons in the YAML text.",
                    }
                ],
            }

    @app.post("/api/ir/check-edge")
    def api_check_edge(body: CheckEdgeRequest) -> dict[str, Any]:
        if not is_type_compatible(body.source_type, body.target_type):
            return {
                "allowed": False,
                "reason": "type_mismatch",
                "message_zh": f"端口类型不兼容：不能将 {body.source_type} 连接到 {body.target_type}。",
                "message_en": f"Incompatible port types: cannot connect {body.source_type} to {body.target_type}.",
            }
        if body.target_is_scalar and body.existing_sources:
            return {
                "allowed": False,
                "reason": "duplicate_scalar_input",
                "message_zh": f"标量输入端口已有连线（{body.existing_sources[0]}），不能重复接入。",
                "message_en": f"Scalar input port already connected to {body.existing_sources[0]}.",
            }
        return {"allowed": True}

    @app.post("/api/bindings/resolve")
    def api_resolve_bindings(body: ResolveBindingsRequest) -> dict[str, Any]:
        rec_path = resolve_recording_path(body.recording_id)
        if rec_path is None:
            raise HTTPException(
                status_code=404, detail=f"Unknown recording_id {body.recording_id!r}."
            )
        rec = RecordingBook.from_file(rec_path)
        nodes = list((body.ir.get("spec") or {}).get("nodes") or [])
        resolved: dict[str, dict[str, str]] = {}
        ambiguous: list[dict[str, Any]] = []
        used: dict[str, str] = {}
        for node in nodes:
            cap = str(node.get("capability", ""))
            nid = str(node.get("id", ""))
            if cap != "model.chat":
                continue
            try:
                ln, src = rec.resolve_logical_node(
                    node_id=nid,
                    capability=cap,
                    node_role=node.get("role"),
                    explicit_bindings=body.node_bindings,
                )
                if ln in used and nid not in body.node_bindings:
                    ambiguous.append(
                        {
                            "node_id": nid,
                            "capability": cap,
                            "candidates": rec.logical_nodes_by_capability(cap),
                            "reason": "binding_collision",
                        }
                    )
                else:
                    used[ln] = nid
                    resolved[nid] = {"logical_node": ln, "binding_source": src}
            except GatewayError as exc:
                ambiguous.append(
                    {
                        "node_id": nid,
                        "capability": cap,
                        "candidates": rec.logical_nodes_by_capability(cap),
                        "reason": exc.error_type,
                        "message": str(exc),
                    }
                )
        return {"resolved": resolved, "ambiguous": ambiguous}

    @app.post("/api/studio/run")
    def api_studio_run(body: StudioRunRequest) -> Any:
        rec_path = resolve_recording_path(body.recording_id)
        if rec_path is None:
            raise HTTPException(
                status_code=404, detail=f"Unknown recording_id {body.recording_id!r}."
            )
        try:
            ir = _parse_ir_input(body.ir, None)
            plan = compile_agent_ir(ir, capability_ports=BUILTIN_CAPABILITY_PORTS)
        except IRValidationError as exc:
            return JSONResponse(status_code=422, content=exc.result.to_dict())

        ir_dump = dump_agent_ir(ir)
        recording = RecordingBook.from_file(rec_path)
        gateway = ModelGateway(
            mode="replay",
            recording=recording,
            branch=body.branch,
            fault_injection=body.fault_injection,
            node_bindings=body.node_bindings,
        )
        res = engine.run(
            plan=plan,
            inputs={"question": body.question},
            gateway=gateway,
            project_id=body.project_id,
            session_id=body.session_id,
            node_bindings=body.node_bindings,
            ir_snapshot=ir_dump,
            retry_of_run_id=body.retry_of_run_id,
        )
        payload = res.to_dict()
        payload["trace_events"] = res.trace_events
        payload["binding_map"] = res.binding_map
        payload["ir_snapshot"] = res.ir_snapshot
        payload["recording_id"] = body.recording_id
        payload["branch"] = body.branch
        return payload

    @app.get("/api/agents")
    def api_list_agents() -> dict[str, Any]:
        return {"agents": db.list_agents()}

    @app.get("/api/agents/{agent_id}")
    def api_get_agent(agent_id: str) -> dict[str, Any]:
        agent = db.get_agent(agent_id)
        if agent is None:
            raise HTTPException(status_code=404, detail=f"Agent {agent_id!r} not found.")
        return agent

    @app.post("/api/agents")
    def api_save_agent(body: SaveAgentRequest) -> dict[str, Any]:
        # Save drafts even if incomplete (with valid YAML), while sanitizing metadata name.
        agent_id = body.agent_id or f"agent-{uuid.uuid4().hex[:10]}"
        ir_copy = dict(body.ir)
        meta = dict(ir_copy.get("metadata") or {})
        meta["name"] = body.name
        ir_copy["metadata"] = meta
        yaml_text = yaml.safe_dump(ir_copy, allow_unicode=True, sort_keys=False)
        return db.save_agent(
            agent_id=agent_id,
            name=body.name,
            yaml_text=yaml_text,
            ir_dict=ir_copy,
            recording_id=body.recording_id,
        )

    @app.delete("/api/agents/{agent_id}")
    def api_delete_agent(agent_id: str) -> dict[str, Any]:
        deleted = db.delete_agent(agent_id)
        if not deleted:
            raise HTTPException(status_code=404, detail=f"Agent {agent_id!r} not found.")
        return {"deleted": True, "agent_id": agent_id}

    @app.get("/api/sessions/{project_id}/{session_id}")
    def api_get_session(project_id: str, session_id: str) -> dict[str, Any]:
        snap = db.get_session(project_id, session_id, initial_defaults={"messages": []})
        return snap.to_dict()

    @app.delete("/api/sessions/{project_id}/{session_id}")
    def api_delete_session(project_id: str, session_id: str) -> dict[str, Any]:
        db.delete_session(project_id, session_id)
        return {"deleted": True, "project_id": project_id, "session_id": session_id}

    @app.get("/api/runs")
    def api_list_runs(
        project_id: str = "default", session_id: str | None = None, limit: int = 50
    ) -> dict[str, Any]:
        return {
            "runs": db.list_runs(
                project_id=project_id, session_id=session_id, limit=min(limit, 200)
            )
        }

    @app.get("/api/runs/{run_id}")
    def api_get_run(run_id: str) -> dict[str, Any]:
        run = db.get_run(run_id)
        if run is None:
            raise HTTPException(status_code=404, detail=f"Run {run_id!r} not found.")
        run["trace_events"] = db.get_trace_events(run_id)
        return run

    # --- Serve built frontend SPA when available (apps/web/dist) ---

    if static_dir.exists() and (static_dir / "index.html").exists():
        assets_dir = static_dir / "assets"
        if assets_dir.exists():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/", include_in_schema=False)
        def serve_index() -> FileResponse:
            return FileResponse(static_dir / "index.html")

        @app.get("/{full_path:path}", include_in_schema=False)
        def serve_spa_fallback(full_path: str) -> Any:
            reserved = ("api/", "docs", "redoc", "openapi.json", "health", "workers", "runs")
            if any(full_path == r or full_path.startswith(r) for r in reserved):
                raise HTTPException(status_code=404, detail="Not found")
            candidate = (static_dir / full_path).resolve()
            if str(candidate).startswith(str(static_dir.resolve())) and candidate.is_file():
                return FileResponse(candidate)
            return FileResponse(static_dir / "index.html")

    return app
