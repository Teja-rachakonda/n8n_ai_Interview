from fastapi import APIRouter
import uuid
import time

from app.models.schema import StartInterviewRequest, NextQuestionRequest
from app.services.ai_service import (
    generate_first_question,
    generate_next_question,
    generate_final_result
)
from app.db.supabase_client import supabase

router = APIRouter()


@router.post("/start-interview")
async def start_interview(data: StartInterviewRequest):
    session_id = str(uuid.uuid4())

    question = generate_first_question(data.skills)

    session_data = {
        "session_id": session_id,
        "email": data.email,
        "skills": data.skills,
        "history": [
            {"question": question, "answer": None}
        ],
        "status": "ongoing",
        "start_time": time.time()
    }

    # ✅ Save to Supabase
    supabase.table("interviews").insert(session_data).execute()

    return {
        "status": "started",
        "session_id": session_id,
        "question": question
    }


@router.post("/next-question")
async def next_question(data: NextQuestionRequest):
    session_id = data.session_id
    answer = data.answer

    # 🔍 Fetch from Supabase
    response = supabase.table("interviews").select("*").eq("session_id", session_id).execute()

    if not response.data:
        return {"error": "Invalid session_id"}

    session = response.data[0]

    elapsed_time = time.time() - session["start_time"]

    history = session["history"]
    history[-1]["answer"] = answer

    # ⛔ Final result
    if elapsed_time > 180:
        final_result = generate_final_result(history)

        supabase.table("interviews").update({
            "history": history,
            "status": "completed",
            "final_result": final_result
        }).eq("session_id", session_id).execute()

        return {
            "status": "completed",
            "final_result": final_result
        }

    # Continue interview
    next_q = generate_next_question(history)

    history.append({
        "question": next_q,
        "answer": None
    })

    supabase.table("interviews").update({
        "history": history
    }).eq("session_id", session_id).execute()

    return {
        "status": "ongoing",
        "question": next_q,
        "time_left": int(180 - elapsed_time)
    }