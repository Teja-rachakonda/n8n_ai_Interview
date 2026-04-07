# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is an **AI-Powered Technical Interview System** that conducts automated technical interviews. Candidates provide their email and skills, then answer GPT-generated questions via text or speech. Sessions are tracked in Supabase and completed interviews can trigger n8n workflows.

## Running the Project

```bash
# Install dependencies
pip install -r requirements.txt

# Development (auto-reload, serves on http://127.0.0.1:8000)
uvicorn app.main:app --reload

# Production (as deployed on Render.com)
uvicorn app.main:app --host 0.0.0.0 --port 10000
```

The frontend is a single static HTML file at `frontend/index.html`. Open it directly in a browser. The frontend API base URL is hardcoded to `http://127.0.0.1:8000` — update this when deploying.

No test runner or linter is configured.

## Architecture

**Backend** — FastAPI app with CORS middleware (allows all origins). Routes are in `app/routes/interview.py`, registered on the main app in `app/main.py`.

- `POST /start-interview` — takes `email` + `skills`, creates a Supabase session (UUID), generates the first question via OpenAI, returns `session_id` + question.
- `POST /next-question` — takes `session_id` + `answer`, checks elapsed time against the 180-second limit, generates the next question or final evaluation, updates session history in Supabase.
- `GET /test-n8n` — fires a webhook to an n8n instance (URL hardcoded in `app/main.py`).

Request/response models are Pydantic classes in `app/models/schema.py`.

**AI layer** — `app/services/ai_service.py` wraps three OpenAI calls using `gpt-4o-mini`:
1. `generate_first_question(skills)` — opening question based on candidate skills.
2. `generate_next_question(history)` — follow-up using full conversation history.
3. `generate_final_result(history)` — produces Score / Pass-Fail / Feedback when the 180-second session window ends.

The `.env` is loaded from the project root with `override=True` at module import time.

**Database** — `app/db/supabase_client.py` exposes a module-level `supabase` client. The `interviews` table holds: `session_id`, `email`, `skills`, `history` (JSON array of Q&A pairs), `status`, `start_time` (Unix epoch float), `final_result`.

**Frontend** — Single-page vanilla JS/HTML. Screens: Start → Question (180-second countdown) → Result. Uses the Web Speech API for text-to-speech (question playback) and speech-to-text (answer input, Chrome only via `webkitSpeechRecognition`).

## Environment Variables

Required in `.env`:

```
OPENAI_API_KEY=
SUPABASE_URL=
SUPABASE_KEY=
```

# Rules
- Use async FastAPI endpoints
- Maintain clean architecture
- Keep AI prompts structured

## Deployment

Deployed on Render.com — see `render.yaml`. Python 3.10, no build step, start command is `uvicorn app.main:app --host 0.0.0.0 --port 10000`.

