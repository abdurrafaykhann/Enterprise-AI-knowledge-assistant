"""Human-approved execution of consequential actions.

The only external effect supported is a notification POST to ONE organization-configured webhook
(AGENT_WEBHOOK_URL). The agent cannot choose the destination, so it cannot exfiltrate data to an
arbitrary URL. HTTPS is required and private/loopback targets are refused.
"""

import ipaddress
import socket
import uuid
from datetime import UTC, datetime
from urllib.parse import urlparse

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import PendingAction
from app.services.documents import Actor, NotFound, audit


class ActionError(Exception):
    pass


def validate_webhook(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname:
        raise ActionError("The configured webhook must be an https URL.")
    try:
        infos = socket.getaddrinfo(parsed.hostname, parsed.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise ActionError("The webhook host could not be resolved.") from None
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise ActionError("The webhook resolves to a private address, which is not allowed.")
    return url


def decide(
    db: Session, actor: Actor, action_id: uuid.UUID, approve: bool, transport=None
) -> PendingAction:
    if actor.role != "admin":
        raise ActionError("Only an administrator can decide on actions.")
    action = db.get(PendingAction, action_id)
    if action is None or action.org_id != actor.org_id:
        raise NotFound("action not found")
    if action.status != "pending":
        raise ActionError(f"This action was already {action.status}.")
    action.decided_by, action.decided_at = actor.user_id, datetime.now(UTC)
    if not approve:
        action.status = "rejected"
        audit(db, actor, "action.rejected", "pending_action", action.id)
        db.commit()
        return action

    url = get_settings().agent_webhook_url
    result: dict
    if not url:
        action.status = "approved"
        result = {"executed": False, "reason": "No webhook is configured (AGENT_WEBHOOK_URL)."}
    else:
        try:
            if transport is None:
                validate_webhook(url)
            resp = httpx.Client(timeout=10, transport=transport).post(
                url,
                json={
                    "subject": action.payload["subject"],
                    "body": action.payload["body"],
                    "requested_by": str(action.user_id),
                },
            )
            action.status = "approved"
            result = {"executed": resp.status_code < 400, "http_status": resp.status_code}
        except (ActionError, httpx.HTTPError) as exc:
            action.status = "approved"
            result = {
                "executed": False,
                "reason": str(exc) if isinstance(exc, ActionError) else "Delivery failed.",
            }
    action.payload = {**action.payload, "result": result}
    audit(db, actor, "action.approved", "pending_action", action.id, **result)
    db.commit()
    return action
