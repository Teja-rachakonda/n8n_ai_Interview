import logging
import os

import httpx
from fastapi import APIRouter

logger = logging.getLogger(__name__)

router = APIRouter()

N8N_WEBHOOK_URL = os.getenv(
    "N8N_WEBHOOK_URL",
    "https://n8n.srv1528803.hstgr.cloud/webhook-test/interview-result",
)


async def notify_interview_completed(session_id: str, final_result: str) -> None:
    """Fire the n8n completion webhook. Failures are logged, never raised —
    we never want a downstream notifier to break the candidate's response."""
    payload = {"session_id": session_id, "final_result": final_result}
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            await client.post(N8N_WEBHOOK_URL, json=payload)
    except Exception as exc:
        logger.warning("n8n notification failed for session %s: %s", session_id, exc)


@router.get("/test-n8n")
async def test_n8n():
    """Manual smoke test for the n8n webhook."""
    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.post(
            N8N_WEBHOOK_URL,
            json={"session_id": "0f60d511-ca1d-4191-a0a5-7b5b9cb13f18"},
        )
    return {"status": "sent", "response": response.text}
