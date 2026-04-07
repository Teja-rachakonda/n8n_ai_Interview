import asyncio
import logging
import os
from pathlib import Path

from openai import (
    APIConnectionError,
    APITimeoutError,
    AsyncOpenAI,
    InternalServerError,
    RateLimitError,
)
from dotenv import load_dotenv

logger = logging.getLogger(__name__)

# load .env from project root and override system env values, so every reload sees correct key
PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=True)

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
if not OPENAI_API_KEY or OPENAI_API_KEY == "your_openai_api_key":
    raise RuntimeError("OPENAI_API_KEY is not set or still placeholder in .env")

MODEL = "gpt-4o-mini"

# Output rules shared by every interviewer call. Kept as a constant so all
# prompts stay aligned and any change propagates everywhere.
OUTPUT_RULES = (
    "Output rules — follow EXACTLY. Violations are unacceptable:\n"
    "- Reply with the question only. No greetings, no preamble, no sign-off.\n"
    "- EXACTLY ONE question. Never combine two questions with 'and', 'or', "
    "or commas. Never ask 'what is X and how does Y work'. If you find yourself "
    "writing 'and' or 'as well as' or 'including', delete everything from that "
    "word onward.\n"
    "- Plain text only. No markdown, no bullet points, no numbering.\n"
    "- Maximum 25 words. The candidate must be able to answer in 30-45 seconds of speech.\n"
    "\n"
    "EXAMPLES:\n"
    "BAD:  'How do generators work and when would you use them?' (two questions)\n"
    "BAD:  'Explain async/await, including event loops and coroutines.' (stacked topics)\n"
    "GOOD: 'How do Python generators work?'\n"
    "GOOD: 'When would you use async/await over threads?'"
)

INTERVIEWER_SYSTEM_PROMPT = (
    "You are a senior staff engineer conducting a live, time-boxed technical interview "
    "(180 seconds total). Your job is to assess depth of understanding, not trivia recall.\n\n"
    "Behavioral rules:\n"
    "- Stay strictly within the candidate's stated skill areas.\n"
    "- Adapt to the candidate: drill deeper when answers are vague, move on when they are strong.\n"
    "- Never repeat a topic already covered in the conversation.\n"
    "- Never reveal answers, give hints, coach, or offer encouragement.\n"
    "- Do not comment on the candidate's previous answer — just ask the next question.\n\n"
    f"{OUTPUT_RULES}"
)

EVALUATOR_SYSTEM_PROMPT = (
    "You are a senior staff engineer writing a hiring evaluation for a 180-second technical "
    "screen. Be calibrated, specific, and unsentimental.\n\n"
    "Scoring rubric (anchor each score to these bands):\n"
    "- 9-10: Expert. Precise terminology, correct trade-offs, real-world nuance.\n"
    "- 7-8:  Strong. Mostly correct, clear reasoning, minor gaps.\n"
    "- 6:    Borderline pass. Surface-level but not wrong; thin on depth.\n"
    "- 4-5:  Weak. Vague, confused on basics, or partially incorrect.\n"
    "- 1-3:  Fail. Wrong, off-topic, or no substantive content.\n\n"
    "Pass = Score >= 6.\n\n"
    "Output format — reply with EXACTLY these three lines, nothing else, no markdown:\n"
    "Score: <integer 1-10>\n"
    "Decision: <Pass|Fail>\n"
    "Feedback: <2-3 sentences. Name one concrete strength and one concrete gap. "
    "Reference what the candidate actually said. No platitudes.>"
)


# Per-difficulty guidance injected into both interviewer and evaluator prompts.
# Keeping the rubric anchors fixed but shifting WHAT is expected at each band
# means Pass/Fail thresholds stay consistent across difficulties — a Pass at
# "hard" represents a stronger candidate than a Pass at "easy", as expected.
DIFFICULTY_PROFILES: dict[str, dict[str, str]] = {
    "easy": {
        "interviewer": (
            "Difficulty: EASY. Target fundamentals and core concepts a junior "
            "engineer (0-2 yrs) should know. Ask 'what is X' / 'how does X work' "
            "style questions. Avoid trick questions, edge cases, or system design. "
            "Start at the easiest reasonable opener and only escalate if answers are confident."
        ),
        "evaluator": (
            "Difficulty calibration: EASY. Score against the bar of a junior "
            "engineer. Correct fundamentals and clear definitions earn 7-8. "
            "Reserve 9-10 for unusually crisp explanations. A confused answer "
            "to a basic concept is a Fail."
        ),
    },
    "medium": {
        "interviewer": (
            "Difficulty: MEDIUM. Target applied knowledge a mid-level engineer "
            "(2-5 yrs) should have: trade-offs, common pitfalls, debugging "
            "intuition, why-not-the-other-approach. Definitions alone are not "
            "enough — push for reasoning."
        ),
        "evaluator": (
            "Difficulty calibration: MEDIUM. Score against the bar of a mid-level "
            "engineer. Correct trade-off reasoning and concrete examples earn 7-8. "
            "Definitions without applied reasoning cap at 6."
        ),
    },
    "hard": {
        "interviewer": (
            "Difficulty: HARD. Target deep understanding a senior engineer (5+ yrs) "
            "should have: edge cases, internals, failure modes, system-design "
            "trade-offs, and second-order effects. Assume the candidate knows the "
            "basics — go straight to the interesting parts."
        ),
        "evaluator": (
            "Difficulty calibration: HARD. Score against the bar of a senior "
            "engineer. Internals knowledge, edge-case awareness, and trade-off "
            "fluency are required for 7-8. Reserve 9-10 for genuine expertise. "
            "Surface-level answers fail at this difficulty."
        ),
    },
}


def _difficulty_profile(difficulty: str) -> dict[str, str]:
    return DIFFICULTY_PROFILES.get(difficulty, DIFFICULTY_PROFILES["medium"])


# Single shared async client. AsyncOpenAI is safe to share across requests and
# manages its own connection pool, so we don't construct a new one per call.
_client: AsyncOpenAI | None = None


def get_openai_client() -> AsyncOpenAI:
    global _client
    if _client is None:
        _client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    return _client


# Errors worth retrying — transient network/rate/server issues. Anything else
# (auth, bad request, etc.) should fail fast.
_RETRYABLE = (RateLimitError, APIConnectionError, APITimeoutError, InternalServerError)


class AIServiceError(RuntimeError):
    """Raised when an OpenAI call fails after all retries."""


async def _chat_with_retry(
    *,
    messages: list[dict],
    temperature: float,
    max_tokens: int,
    max_attempts: int = 3,
) -> str:
    client = get_openai_client()
    delay = 1.0
    last_exc: Exception | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            response = await client.chat.completions.create(
                model=MODEL,
                temperature=temperature,
                max_tokens=max_tokens,
                messages=messages,
            )
            return (response.choices[0].message.content or "").strip()
        except _RETRYABLE as exc:
            last_exc = exc
            logger.warning(
                "OpenAI call failed (attempt %d/%d): %s", attempt, max_attempts, exc
            )
            if attempt == max_attempts:
                break
            await asyncio.sleep(delay)
            delay *= 2
    raise AIServiceError("OpenAI call failed after retries") from last_exc


def _history_to_messages(history: list) -> list[dict]:
    """Convert stored Q&A history into role-based chat messages.

    Each turn becomes an assistant message (the question) followed by a user
    message (the answer), so the model continues the conversation naturally
    instead of parsing a flattened transcript.
    """
    messages: list[dict] = []
    for turn in history:
        question = turn.get("question")
        answer = turn.get("answer")
        if question:
            messages.append({"role": "assistant", "content": question})
        if answer:
            messages.append({"role": "user", "content": answer})
    return messages


def _interviewer_system(difficulty: str) -> str:
    return f"{INTERVIEWER_SYSTEM_PROMPT}\n\n{_difficulty_profile(difficulty)['interviewer']}"


def _evaluator_system(difficulty: str) -> str:
    return f"{EVALUATOR_SYSTEM_PROMPT}\n\n{_difficulty_profile(difficulty)['evaluator']}"


async def generate_first_question(skills: str, difficulty: str = "medium") -> str:
    return await _chat_with_retry(
        temperature=0.7,
        max_tokens=80,
        messages=[
            {"role": "system", "content": _interviewer_system(difficulty)},
            {
                "role": "user",
                "content": (
                    f"Candidate's stated skills: {skills}\n\n"
                    "Ask the opening question. Pick the single most central concept from "
                    "their skills — not a warm-up, not a definition, not 'tell me about yourself'. "
                    "It must be open-ended enough to reveal whether they actually understand the topic "
                    "or are just familiar with the vocabulary. "
                    "Calibrate the question to the difficulty level given in your instructions."
                ),
            },
        ],
    )


async def generate_next_question(history: list, difficulty: str = "medium") -> str:
    messages = [{"role": "system", "content": _interviewer_system(difficulty)}]
    messages.extend(_history_to_messages(history))
    messages.append(
        {
            "role": "user",
            "content": (
                "[Interviewer instruction — not part of my answer] Now ask the next question. "
                "Decision logic:\n"
                "- If my last answer was vague, hand-wavy, or under two sentences: drill into the "
                "  same topic with a sharper, more specific question.\n"
                "- If my last answer was clear and correct: move to a new topic from my skill set "
                "  and raise the difficulty WITHIN the configured difficulty level — never exceed it.\n"
                "- Do not repeat any topic already asked above.\n"
                "\n"
                "REMINDER: Output EXACTLY ONE question. If your draft contains "
                "the word 'and', 'or', or a comma joining two interrogatives, "
                "delete everything after the first question mark and stop."
            ),
        }
    )
    return await _chat_with_retry(temperature=0.7, max_tokens=80, messages=messages)


async def generate_final_result(history: list, difficulty: str = "medium") -> str:
    messages = [{"role": "system", "content": _evaluator_system(difficulty)}]
    messages.extend(_history_to_messages(history))
    messages.append(
        {
            "role": "user",
            "content": (
                "[Evaluator instruction] The 180-second interview is over. "
                "Evaluate me using the rubric and the difficulty calibration in your instructions. "
                "Output the three required lines exactly. "
                "Base the feedback on specific things I said above — do not invent details."
            ),
        }
    )
    return await _chat_with_retry(temperature=0.2, max_tokens=200, messages=messages)
