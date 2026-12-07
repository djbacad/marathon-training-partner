import json
import os
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env")
DATA = Path(os.getenv("RUNPILOT_DATA_DIR", str(ROOT / "data"))).resolve()
ASSETS = ROOT / "assets"
ZONE = ZoneInfo("Europe/Madrid")
DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///" + (DATA / "runpilot.db").as_posix())
LLM = os.getenv("LLM_PROVIDER", "openai").lower()
EMBEDDINGS = os.getenv("EMBEDDING_PROVIDER", "openai").lower()
VECTOR = os.getenv("VECTOR_DB_PROVIDER", "chroma").lower()
STORAGE = os.getenv("STORAGE_PROVIDER", "local").lower()


def asset(name):
    return json.loads((ASSETS / name).read_text(encoding="utf-8-sig"))


def today():
    return datetime.now(ZONE).date()


def required(name):
    value = os.getenv(name)
    if not value:
        raise ValueError(f"Configure {name} in backend/.env for this provider.")
    return value


def openai_key():
    return os.getenv("API_KEY_OPENAI") or os.getenv("OPENAI_API_KEY")


def model_options():
    if LLM == "openai":
        rows = [("OPENAI_MODEL_FAST", "gpt-5.4-mini", "Fast"), ("OPENAI_MODEL", "gpt-5.4", "Flagship")]
    elif LLM == "azure_openai":
        rows = [("AZURE_OPENAI_CHAT_DEPLOYMENT", "", "Azure"), ("AZURE_OPENAI_FAST_DEPLOYMENT", "", "Fast")]
    elif LLM == "bedrock":
        rows = [("BEDROCK_MODEL_ID", "", "Bedrock"), ("BEDROCK_FAST_MODEL_ID", "", "Fast")]
    else:
        raise ValueError("LLM_PROVIDER must be openai, azure_openai, or bedrock.")
    models = []
    for setting, default, tag in rows:
        name = os.getenv(setting, default).strip()
        if not name or any(m["key"] == name for m in models):
            continue
        prefix = name.lower()
        efforts = []
        if LLM == "openai" and prefix.startswith(("gpt-5.4", "gpt-5.5")) and "pro" not in prefix:
            efforts = ["Low", "Medium", "High", "Extra"]
        elif LLM == "openai" and prefix in {"gpt-5", "gpt-5-mini", "o3", "o4-mini"}:
            efforts = ["Low", "Medium", "High"]
        explicit = os.getenv(setting + "_EFFORTS")
        if explicit is not None and LLM != "bedrock":
            efforts = [
                x.strip().title()
                for x in explicit.split(",")
                if x.strip().title() in {"Low", "Medium", "High", "Extra"}
            ]
        display = name.replace("gpt-", "GPT-").replace("-mini", " mini") if LLM == "openai" else name
        models.append({"key": name, "name": display, "tag": tag, "efforts": efforts})
    return models
