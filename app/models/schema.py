from pydantic import BaseModel

class StartInterviewRequest(BaseModel):
    email: str
    skills: str

class NextQuestionRequest(BaseModel):
    session_id: str
    answer: str