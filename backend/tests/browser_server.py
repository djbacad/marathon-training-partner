"""Isolated browser-test server with deterministic model responses."""

import asyncio
import os
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
directory = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ.update(
    RUNPILOT_DATA_DIR=directory.name,
    DATABASE_URL="sqlite:///" + (Path(directory.name) / "ui.db").as_posix(),
    VECTOR_DB_PROVIDER="chroma",
    STORAGE_PROVIDER="local",
    LLM_PROVIDER="openai",
    EMBEDDING_PROVIDER="openai",
)

import uvicorn
from mcp_fixtures import public_call

from app import agent, environment, providers, remote_mcp
from app import settings as cfg
from app.main import app


async def embeddings(texts):
    return [[1.0, float("taper" in t.lower()), float("marathon" in t.lower())] for t in texts]


async def select_tools(model, messages, schema):
    return agent.guess(messages[-1]["content"], "auto")


async def answer(model, effort, messages):
    text = messages[-1]["content"][0]["text"].lower()
    if "interrupt this" in text:
        for _ in range(100):
            yield "running "
            await asyncio.sleep(0.2)
    else:
        yield "Your target pace is **5:41/km**. [1] "
        yield "Your training details are below."


real_call = environment.call


async def local_mcp(session, name, args):
    if name in {"city_forecast", "madrid_forecast"} and not args.get("replay"):
        raise ValueError("Offline browser fixture.")
    return await real_call(session, name, args)


today = datetime.now(cfg.ZONE).date()
monday = today + timedelta(days=(7 - today.weekday()) % 7 + 7)
with (
    patch.object(cfg, "today", return_value=monday),
    patch.object(providers, "embed", embeddings),
    patch.object(providers, "choose_tools", select_tools),
    patch.object(providers, "stream_text", answer),
    patch.object(environment, "call", local_mcp),
    patch.object(remote_mcp, "call", public_call),
):
    uvicorn.run(app, host="127.0.0.1", port=8769, log_level="warning")
