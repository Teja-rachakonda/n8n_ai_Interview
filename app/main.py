from fastapi import FastAPI
from dotenv import load_dotenv
from fastapi.middleware.cors import CORSMiddleware
from app.routes.interview import router

load_dotenv()

app = FastAPI()

# ✅ CORS (frontend connection)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(router)



from fastapi import FastAPI
import requests

@app.get("/test-n8n")
def test_n8n():
    url = "https://n8n.srv1528803.hstgr.cloud/webhook-test/interview-result"

    response = requests.post(
        url,
        json={"session_id": "0f60d511-ca1d-4191-a0a5-7b5b9cb13f18"}
    )

    return {
        "status": "sent",
        "response": response.text
    }