"""Agent API: status, admin controls, direct tool runs, planned runs (SSE), approvals, reports."""

import json
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agent import actions
from app.agent.runtime import run_agent
from app.agent.tools import REGISTRY, ToolContext, ToolError, execute_tool
from app.ai.llm import llm_mode
from app.api.deps import get_actor, get_embedder, get_llm, get_session_factory
from app.api.documents import require_admin
from app.core.config import get_settings
from app.db.models import OrgSettings, PendingAction, Report, ToolCall
from app.db.session import bind_org, get_db
from app.ratelimit import limiter
from app.services import usage
from app.services.documents import Actor, NotFound, audit

router = APIRouter(prefix="/api")


def _settings_row(db: Session, org_id: uuid.UUID) -> OrgSettings:
    row = db.get(OrgSettings, org_id)
    if row is None:
        row = OrgSettings(org_id=org_id, enabled_tools=[], agent_enabled=False)
        db.add(row)
        db.flush()
    return row


def _allowed(db: Session, actor: Actor) -> set[str]:
    row = db.get(OrgSettings, actor.org_id)
    if row is None or not row.agent_enabled:
        return set()
    return set(row.enabled_tools or []) & set(REGISTRY)


@router.get("/agent/status")
def agent_status(actor: Actor = Depends(get_actor), db: Session = Depends(get_db)):
    row = db.get(OrgSettings, actor.org_id)
    allowed = _allowed(db, actor)
    return {
        "enabled": bool(row and row.agent_enabled),
        "planning_available": llm_mode() == "live",
        "webhook_configured": bool(get_settings().agent_webhook_url),
        "tools": [
            {
                "name": t.name,
                "description": t.description,
                "kind": t.kind,
                "enabled": t.name in allowed,
                "schema": t.args.model_json_schema().get("properties", {}),
            }
            for t in REGISTRY.values()
        ],
    }


class AgentSettingsIn(BaseModel):
    enabled: bool
    enabled_tools: list[str] = Field(default_factory=list, max_length=20)


@router.put("/admin/agent")
def configure_agent(
    body: AgentSettingsIn, actor: Actor = Depends(require_admin), db: Session = Depends(get_db)
):
    unknown = set(body.enabled_tools) - set(REGISTRY)
    if unknown:
        raise HTTPException(422, f"Unknown tools: {sorted(unknown)}")
    row = _settings_row(db, actor.org_id)
    row.agent_enabled, row.enabled_tools = body.enabled, sorted(set(body.enabled_tools))
    audit(
        db,
        actor,
        "agent.configure",
        "org_settings",
        actor.org_id,
        enabled=body.enabled,
        tools=row.enabled_tools,
    )
    db.commit()
    return {"enabled": row.agent_enabled, "enabled_tools": row.enabled_tools}


def _ctx(db, actor, llm, embedder) -> ToolContext:
    return ToolContext(db=db, actor=actor, llm=llm, embedder=embedder)


@router.post("/agent/tools/{name}")
def run_tool(
    name: str,
    arguments: dict,
    actor: Actor = Depends(get_actor),
    db: Session = Depends(get_db),
    llm=Depends(get_llm),
    embedder=Depends(get_embedder),
):
    """Run one tool directly (no model planning). Same allow-list, validation and logging."""
    allowed = _allowed(db, actor)
    if not allowed:
        raise HTTPException(403, "The agent is not enabled for this organization.")
    try:
        result = execute_tool(_ctx(db, actor, llm, embedder), name, arguments, allowed)
        db.commit()
    except ToolError as exc:
        db.commit()  # keeps the audit row for the denied/failed call
        raise HTTPException(400, str(exc)) from None
    return {
        "summary": result.summary,
        "data": result.data,
        "pending_action_id": result.pending_action_id,
    }


class RunIn(BaseModel):
    task: str = Field(min_length=1, max_length=1500)


@router.post("/agent/run", dependencies=[Depends(limiter("agent_run", 10, 60, per="user"))])
def run(
    body: RunIn,
    actor: Actor = Depends(get_actor),
    llm=Depends(get_llm),
    embedder=Depends(get_embedder),
    session_factory=Depends(get_session_factory),
):
    if llm_mode() == "extractive":
        raise HTTPException(
            409,
            "Planning needs a connected AI model (no API key is configured). "
            "You can still run individual tools.",
        )

    def events():
        with session_factory() as db:
            bind_org(db, actor.org_id)
            allowed = _allowed(db, actor)
            if not allowed:
                yield {
                    "event": "error",
                    "message": "The agent is not enabled for this organization.",
                }
                return
            if (
                usage.org_total_today(db, actor.org_id, "agent_run")
                >= get_settings().agent_daily_run_limit
            ):
                yield {"event": "error", "message": "The daily agent run limit has been reached."}
                return
            usage.increment(db, actor.org_id, actor.user_id, "agent_run")
            audit(db, actor, "agent.run", "agent", "run", task=body.task[:200])
            db.commit()
            yield from run_agent(_ctx(db, actor, llm, embedder), body.task, allowed)

    return StreamingResponse(
        (f"event: {e['event']}\ndata: {json.dumps(e, default=str)}\n\n" for e in events()),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache"},
    )


@router.get("/agent/calls")
def tool_calls(actor: Actor = Depends(get_actor), db: Session = Depends(get_db)):
    stmt = select(ToolCall).where(ToolCall.org_id == actor.org_id)
    if actor.role != "admin":
        stmt = stmt.where(ToolCall.user_id == actor.user_id)
    rows = db.execute(stmt.order_by(ToolCall.created_at.desc()).limit(100)).scalars()
    return [
        {
            "id": r.id,
            "tool": r.tool,
            "arguments": r.arguments,
            "status": r.status,
            "summary": r.result_summary,
            "user_id": r.user_id,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.get("/agent/actions")
def pending_actions(actor: Actor = Depends(get_actor), db: Session = Depends(get_db)):
    stmt = select(PendingAction).where(PendingAction.org_id == actor.org_id)
    if actor.role != "admin":
        stmt = stmt.where(PendingAction.user_id == actor.user_id)
    rows = db.execute(stmt.order_by(PendingAction.created_at.desc()).limit(100)).scalars()
    return [
        {
            "id": r.id,
            "action": r.action,
            "payload": r.payload,
            "status": r.status,
            "requested_by": r.user_id,
            "created_at": r.created_at,
        }
        for r in rows
    ]


def _decide(action_id: uuid.UUID, approve: bool, actor: Actor, db: Session):
    try:
        a = actions.decide(db, actor, action_id, approve)
    except NotFound:
        raise HTTPException(404, "action not found") from None
    except actions.ActionError as exc:
        raise HTTPException(403 if "Only an administrator" in str(exc) else 409, str(exc)) from None
    return {"id": a.id, "status": a.status, "result": a.payload.get("result")}


@router.post("/agent/actions/{action_id}/approve")
def approve(action_id: uuid.UUID, actor: Actor = Depends(get_actor), db: Session = Depends(get_db)):
    return _decide(action_id, True, actor, db)


@router.post("/agent/actions/{action_id}/reject")
def reject(action_id: uuid.UUID, actor: Actor = Depends(get_actor), db: Session = Depends(get_db)):
    return _decide(action_id, False, actor, db)


@router.get("/reports")
def list_reports(actor: Actor = Depends(get_actor), db: Session = Depends(get_db)):
    stmt = select(Report).where(Report.org_id == actor.org_id)
    if actor.role != "admin":
        stmt = stmt.where(Report.user_id == actor.user_id)
    return [
        {"id": r.id, "title": r.title, "created_at": r.created_at}
        for r in db.execute(stmt.order_by(Report.created_at.desc()).limit(100)).scalars()
    ]


@router.get("/reports/{report_id}")
def get_report(
    report_id: uuid.UUID, actor: Actor = Depends(get_actor), db: Session = Depends(get_db)
):
    r = db.get(Report, report_id)
    if (
        r is None
        or r.org_id != actor.org_id
        or (actor.role != "admin" and r.user_id != actor.user_id)
    ):
        raise HTTPException(404, "report not found")
    return {
        "id": r.id,
        "title": r.title,
        "body_md": r.body_md,
        "sources": r.sources,
        "created_at": r.created_at,
    }
