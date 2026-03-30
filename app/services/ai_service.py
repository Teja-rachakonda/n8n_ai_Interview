import os
from pathlib import Path
from openai import OpenAI
from dotenv import load_dotenv

# load .env from project root and override system env values, so every reload sees correct key
PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=True)

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if not OPENAI_API_KEY or OPENAI_API_KEY == "your_openai_api_key":
    raise RuntimeError("OPENAI_API_KEY is not set or still placeholder in .env")


def get_openai_client():
    return OpenAI(api_key=os.getenv("OPENAI_API_KEY"))


def generate_first_question(skills: str):
    prompt = f"""
    You are an AI interviewer.

    Generate the first interview question based on these skills:
    {skills}

    Ask only one clear question.
    """
    client = get_openai_client()
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": "You are a professional interviewer."},
            {"role": "user", "content": prompt}
        ]
    )

    return response.choices[0].message.content


def generate_next_question(history):
    prompt = f"""
    You are an AI interviewer.

    Based on this interview conversation:
    {history}

    Ask the next relevant technical question.
    Only ask one question.
    """

    client = get_openai_client()
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": "You are a strict technical interviewer."},
            {"role": "user", "content": prompt}
        ]
    )

    return response.choices[0].message.content


def generate_final_result(history):
    prompt = f"""
    You are an AI interviewer.

    Based on the full interview:

    {history}

    Evaluate the candidate overall.

    Give:
    - Final Score (out of 10)
    - Decision (Pass/Fail)
    - Short feedback

    Format:
    Score: <number>
    Decision: <Pass/Fail>
    Feedback: <text>
    """

    client = get_openai_client()
    response = client.chat.completions.create(
        model="gpt-4o-mini",
        messages=[
            {"role": "system", "content": "You are a strict technical interviewer."},
            {"role": "user", "content": prompt}
        ]
    )

    return response.choices[0].message.content