"""Authenticated scheduled task trigger for Vercel Schedules / external cron.

The route reuses the trusted worker's per-owner transaction locks, occurrence
identities and notification dedupe keys, so duplicate deliveries and retries are
safe and never create a second financial mutation for the same due date.
"""

from secrets import compare_digest

from fastapi import APIRouter, HTTPException, Request

from app.core.logging import logger
from app.core.rate_limit import client_ip
from app.scheduler import run

router = APIRouter(tags=["Scheduled tasks"])


@router.post("/tasks/run")
def run_tasks(request: Request) -> dict[str, int]:
    cfg = request.app.state.settings
    if not cfg.cron_secret:
        raise HTTPException(status_code=503, detail="Scheduled tasks are not configured.")
    request.app.state.limiter.take("tasks", client_ip(request), 60, 60)
    supplied = request.headers.get("authorization", "")
    expected = f"Bearer {cfg.cron_secret.get_secret_value()}"
    if not compare_digest(supplied.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="Unauthorized")
    try:
        processed, failed, reminders = run(request.app.state.database, 50)
    except Exception as exc:
        logger.error(
            "tasks.run_failed",
            extra={
                "request_id": getattr(request.state, "request_id", None),
                "exception_type": type(exc).__name__,
            },
        )
        raise HTTPException(
            status_code=503, detail="Scheduled tasks are temporarily unavailable; safe to retry."
        ) from None
    result = {"processed": processed, "failed": failed, "reminders": reminders}
    logger.info("tasks.run_completed", extra=result)
    return result
