"""Central configuration (all values overridable through environment variables)."""
import os
from pathlib import Path
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent.parent / ".env")

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("DATA_DIR", ROOT / "data"))
DB_PATH = Path(os.getenv("DB_PATH", DATA_DIR / "paisa.db"))
CHART_DIR = Path(os.getenv("CHART_DIR", DATA_DIR / "charts"))
CHROMA_DIR = Path(os.getenv("CHROMA_DIR", DATA_DIR / "chroma"))
KB_DIR = ROOT / "data_prep" / "knowledge"

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")
LLM_MODEL = os.getenv("LLM_MODEL", "gemini-3.5-flash-lite")
EMBED_MODEL = os.getenv("EMBED_MODEL", "models/gemini-embedding-001")
ENABLE_WEB_SEARCH = os.getenv("ENABLE_WEB_SEARCH", "1") == "1"
MAX_UPLOAD_BYTES = int(os.getenv("MAX_UPLOAD_BYTES", 8 * 1024 * 1024))

CATEGORIES = [
    "Food", "Groceries", "Transport", "Bills & Utilities", "Shopping",
    "Health", "Education", "Entertainment", "Rent", "Other",
]
