import os
from pathlib import Path

from dotenv import load_dotenv
from supabase import create_client

# Make this module self-sufficient: load .env from project root regardless of
# whether the importer (FastAPI app, script, test) has already done so. This
# avoids fragile import-order dependencies between main.py and the db client.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(dotenv_path=PROJECT_ROOT / ".env", override=False)

url = os.getenv("SUPABASE_URL")
key = os.getenv("SUPABASE_KEY")

if not url or not key:
    raise RuntimeError("SUPABASE_URL and SUPABASE_KEY must be set in .env")

supabase = create_client(url, key)
