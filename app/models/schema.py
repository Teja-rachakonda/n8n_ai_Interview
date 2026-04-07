from typing import Literal

from pydantic import BaseModel

Difficulty = Literal["easy", "medium", "hard"]


class StartInterviewRequest(BaseModel):
    email: str
    skills: str
    difficulty: Difficulty = "medium"


class NextQuestionRequest(BaseModel):
    session_id: str
    answer: str
