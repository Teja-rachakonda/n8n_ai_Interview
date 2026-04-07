import asyncio
import logging
import time
import uuid

from fastapi import APIRouter, HTTPException

from app.db.supabase_client import supabase
from app.models.schema import NextQuestionRequest, StartInterviewRequest
from app.routes.webhook import notify_interview_completed
from app.services.ai_service import (
    AIServiceError,
    generate_final_result,
    generate_first_question,
    generate_next_question,
)

logger = logging.getLogger(__name__)

router = APIRouter()

INTERVIEW_DURATION_SECONDS = 180

# Cached schema flag — set to False the first time an insert fails because the
# `difficulty` column doesn't exist. Lets the system run against an old schema
# without crashing while still using the column when it's present.
_difficulty_column_supported: bool | None = None


def _insert_session(session_data: dict) -> None:
    """Insert a new interview row, gracefully handling old schemas that don't
    yet have the `difficulty` column."""
    global _difficulty_column_supported

    if _difficulty_column_supported is False:
        payload = {k: v for k, v in session_data.items() if k != "difficulty"}
        supabase.table("interviews").insert(payload).execute()
        return

    try:
        supabase.table("interviews").insert(session_data).execute()
        if _difficulty_column_supported is None:
            _difficulty_column_supported = True
    except Exception as exc:
        msg = str(exc)
        if "difficulty" in msg and ("PGRST204" in msg or "column" in msg):
            logger.warning(
                "Supabase schema is missing the `difficulty` column — falling "
                "back to legacy insert. Run: ALTER TABLE interviews ADD COLUMN "
                "difficulty text DEFAULT 'medium';"
            )
            _difficulty_column_supported = False
            payload = {k: v for k, v in session_data.items() if k != "difficulty"}
            supabase.table("interviews").insert(payload).execute()
        else:
            raise


@router.post("/start-interview")
async def start_interview(data: StartInterviewRequest):
    session_id = str(uuid.uuid4())

    try:
        question = await generate_first_question(data.skills, data.difficulty)
    except AIServiceError as exc:
        logger.error("start-interview failed for %s: %s", data.email, exc)
        raise HTTPException(
            status_code=503, detail="AI service unavailable. Please try again."
        )

    session_data = {
        "session_id": session_id,
        "email": data.email,
        "skills": data.skills,
        "difficulty": data.difficulty,
        "history": [{"question": question, "answer": None}],
        "status": "ongoing",
        "start_time": time.time(),
    }
    _insert_session(session_data)

    return {
        "status": "started",
        "session_id": session_id,
        "question": question,
        "difficulty": data.difficulty,
        "time_left": INTERVIEW_DURATION_SECONDS,
    }


@router.post("/next-question")
async def next_question(data: NextQuestionRequest):
    session_id = data.session_id
    answer = data.answer

    response = (
        supabase.table("interviews").select("*").eq("session_id", session_id).execute()
    )
    if not response.data:
        raise HTTPException(status_code=404, detail="Invalid session_id")

    session = response.data[0]

    # Guard: don't accept answers for an interview that's already finished.
    if session.get("status") == "completed":
        raise HTTPException(status_code=409, detail="Interview already completed")

    history = session["history"]

    # Optimistic concurrency: the latest question's answer slot must still be
    # empty. If it's already filled, this is a duplicate submission (e.g. user
    # double-clicked Submit, or a retried request). Reject instead of racing.
    if not history or history[-1].get("answer") is not None:
        raise HTTPException(
            status_code=409, detail="Answer for current question already submitted"
        )

    history[-1]["answer"] = answer
    elapsed_time = time.time() - session["start_time"]
    # Default to medium for sessions created before the difficulty column existed.
    difficulty = session.get("difficulty") or "medium"

    # Time's up → generate final result and notify n8n.
    if elapsed_time > INTERVIEW_DURATION_SECONDS:
        try:
            final_result = await generate_final_result(history, difficulty)
        except AIServiceError as exc:
            logger.error("final result failed for %s: %s", session_id, exc)
            # Persist the answer so the candidate's input isn't lost; leave
            # status ongoing so an operator/cron can retry.
            supabase.table("interviews").update({"history": history}).eq(
                "session_id", session_id
            ).execute()
            raise HTTPException(
                status_code=503, detail="AI service unavailable. Please try again."
            )

        supabase.table("interviews").update(
            {
                "history": history,
                "status": "completed",
                "final_result": final_result,
            }
        ).eq("session_id", session_id).execute()

        # Fire-and-forget n8n notification — never block the response on it.
        asyncio.create_task(notify_interview_completed(session_id, final_result))

        return {"status": "completed", "final_result": final_result}

    # Continue interview.
    try:
        next_q = await generate_next_question(history, difficulty)
    except AIServiceError as exc:
        logger.error("next question failed for %s: %s", session_id, exc)
        # Persist the answer so it isn't lost on retry.
        supabase.table("interviews").update({"history": history}).eq(
            "session_id", session_id
        ).execute()
        raise HTTPException(
            status_code=503, detail="AI service unavailable. Please try again."
        )

    history.append({"question": next_q, "answer": None})
    supabase.table("interviews").update({"history": history}).eq(
        "session_id", session_id
    ).execute()

    return {
        "status": "ongoing",
        "question": next_q,
        "time_left": max(0, int(INTERVIEW_DURATION_SECONDS - elapsed_time)),
    }
