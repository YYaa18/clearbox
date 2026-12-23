"""Minimal local HTTP service (127.0.0.1 only) for M1-09 worker fault/recovery checks.

Contains ZERO M2 frontend pages.
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from clearbox_server.compiler import compile_agent_ir
from clearbox_server.engine import OrchestratorEngine
from clearbox_server.gateway import ModelGateway, RecordingBook
from clearbox_server.state import LocalDatabase
from clearbox_server.worker_manager import WorkerManager
from clearbox_spec import IRValidationError, load_agent_ir_file


class RunRequest(BaseModel):
    agent_path: str
    recording_path: str
    question: str
    session_id: str = "default"
    project_id: str = "default"
    branch: str | None = None
    fault_injection: str | None = None


def create_app(
    *,
    db_path: Path | str = ":memory:",
    workers: WorkerManager | None = None,
) -> FastAPI:
    db = LocalDatabase(db_path)
    wm = workers or WorkerManager()
    wm.ensure_started("native")
    engine = OrchestratorEngine(db=db, workers=wm)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> Any:
        try:
            yield
        finally:
            wm.shutdown_all()
            db.close()

    app = FastAPI(title="Clearbox Local Runtime (M1)", version="0.1.0", lifespan=lifespan)
    app.state.db = db
    app.state.workers = wm
    app.state.engine = engine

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

    return app
