import asyncio
import io
import json
from contextlib import AsyncExitStack, asynccontextmanager, suppress
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from anyio import BrokenResourceError, ClosedResourceError, EndOfStream
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from mcp.shared.exceptions import McpError
from pydantic import BaseModel, Field, model_validator
from pypdf import PdfReader
from sqlalchemy import select
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import activities, agent, db, environment, providers, remote_mcp, retrieval, training
from . import settings as cfg
from .cities import CITIES

Profile = Literal["demo", "personal"]
UPLOAD_LIMIT = 12 * 1024 * 1024


@asynccontextmanager
async def lifespan(app):
    db.init_db(recover_turns=True)
    app.state.turns = {}
    async with AsyncExitStack() as stack:
        try:
            app.state.mcp = await stack.enter_async_context(environment.connection())
        except (OSError, RuntimeError, ExceptionGroup):
            app.state.mcp = None
        yield
        for task in list(app.state.turns.values()):
            task.cancel()
        await asyncio.gather(*app.state.turns.values(), return_exceptions=True)


app = FastAPI(title="RunPilot", version="0.1.0", lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]", "testserver"])


@app.middleware("http")
async def local_writes(request, call_next):
    from urllib.parse import urlparse

    origin = request.headers.get("origin")
    if (
        request.method not in {"GET", "HEAD", "OPTIONS"}
        and origin
        and urlparse(origin).hostname not in {"localhost", "127.0.0.1", "::1"}
    ):
        return Response("Local browser origin required.", status_code=403)
    return await call_next(request)


class Turn(BaseModel):
    profile: Profile = "demo"
    text: str = Field("", max_length=12000)
    thread_id: str | None = None
    attachment_ids: list[str] = Field(default_factory=list, max_length=5)
    model: str | None = None
    effort: str | None = None
    action: Literal[
        "auto",
        "plan",
        "analysis",
        "replan",
        "route",
        "research",
        "weather",
        "daylight",
        "general",
        "summary",
        "replay",
    ] = "auto"
    session_id: str | None = None


class Window(BaseModel):
    day: int = Field(ge=0, le=6)
    start: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    end: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")

    @model_validator(mode="after")
    def ordered(self):
        if self.end <= self.start:
            raise ValueError("A window must end after it starts.")
        return self


class Preferences(BaseModel):
    race_date: date
    goal_minutes: int = Field(ge=60, le=1440)
    availability: list[Window] = Field(max_length=42)


class CitySelection(BaseModel):
    city: str


def pending(conn, key):
    valid = (
        select(db.proposals)
        .join(db.workouts, db.proposals.c.workout_id == db.workouts.c.id)
        .where(
            db.proposals.c.profile_id == key,
            db.proposals.c.status == "pending",
            db.proposals.c.base_revision == db.workouts.c.revision,
            db.workouts.c.completed.is_(False),
        )
    )
    return [{"id": p["id"], "status": p["status"], **p["detail"]} for p in db.rows(conn, valid)]


@app.get("/api/health")
def health(request: Request):
    return {
        "status": "ok",
        "mcp": bool(request.app.state.mcp),
        "llm": cfg.LLM,
        "embeddings": cfg.EMBEDDINGS,
        "vector_db": cfg.VECTOR,
        "storage": cfg.STORAGE,
        "database": db.engine.dialect.name,
    }


@app.get("/api/workspace")
def workspace(profile: Profile = "demo"):
    with db.engine.begin() as conn:
        runner = db.profile(conn, profile)
        plan = training.week(conn, runner)
        chats = db.rows(
            conn,
            select(db.threads)
            .where(db.threads.c.profile_id == profile)
            .order_by(db.threads.c.updated_at.desc()),
        )
        return {
            "profile": {**runner, "city_name": CITIES[runner["city"]].name},
            "cities": [{"id": key, "name": place.name} for key, place in CITIES.items()],
            "remote_mcp": [
                {"id": key, "name": s.name, "endpoint": s.url, "docs": s.docs, "methods": s.methods}
                for key, s in remote_mcp.SERVERS.items()
            ],
            "models": cfg.model_options(),
            "threads": chats,
            "plan": plan,
            "pending": pending(conn, profile),
            "activities": activities.history(conn, profile),
            "today": cfg.today().isoformat(),
            "providers": {
                "chat": cfg.LLM,
                "vectors": cfg.VECTOR,
                "files": cfg.STORAGE,
                "embeddings": cfg.EMBEDDINGS,
            },
            "sources": list(retrieval.passages().values()),
            "demo_source": cfg.asset("runs.source.json"),
            "routes": training.route_options(8, runner["city"]),
            "server_dictation": bool(cfg.openai_key()),
        }


@app.get("/api/activities")
def activity_log(profile: Profile = "demo"):
    with db.engine.connect() as conn:
        data = activities.history(conn, profile)
        return {"activities": data, "metrics": activities.metrics(data)}


@app.get("/api/plan")
def calendar_plan(profile: Profile = "demo"):
    with db.engine.begin() as conn:
        return training.week(conn, db.profile(conn, profile))


@app.put("/api/profile/{profile}/city")
def select_city(profile: Profile, body: CitySelection):
    if body.city not in CITIES:
        raise HTTPException(422, "Choose a running city from the workspace.")
    with db.engine.begin() as conn:
        runner = db.profile(conn, profile, for_update=True)
        if runner["city"] != body.city:
            conn.execute(db.profiles.update().where(db.profiles.c.id == profile).values(city=body.city))
            conn.execute(
                db.proposals.update()
                .where(db.proposals.c.profile_id == profile, db.proposals.c.status == "pending")
                .values(status="expired")
            )
    return workspace(profile)


async def updated_forecast(session, city):
    try:
        return await environment.call(session, "city_forecast", {"city": city, "replay": False})
    except (
        ValueError,
        RuntimeError,
        OSError,
        McpError,
        BrokenResourceError,
        ClosedResourceError,
        EndOfStream,
    ):
        return None


async def review_update(profile, trigger, session):
    with db.engine.begin() as conn:
        runner = db.profile(conn, profile)
        city = runner["city"]
        plan = training.week(conn, runner)
    if not any(not w["completed"] for w in plan["workouts"]):
        return None, "There are no upcoming sessions to move."
    # Fetch outside the transaction and compare against the latest committed plan.
    forecast = await updated_forecast(session, city)
    with db.engine.begin() as conn:
        runner = db.profile(conn, profile, for_update=True)
        if runner["city"] != city:
            return None, "Your running city changed. Compare the windows again using the new location."
        return training.make_proposal(conn, runner, training.week(conn, runner), forecast, trigger=trigger)


@app.patch("/api/profile/{profile}")
async def preferences(profile: Profile, body: Preferences, request: Request):
    if body.race_date < cfg.today():
        raise HTTPException(422, "Choose a race date today or later.")
    with db.engine.begin() as conn:
        db.profile(conn, profile)
        conn.execute(
            db.profiles.update()
            .where(db.profiles.c.id == profile)
            .values(
                race_date=body.race_date.isoformat(),
                goal_minutes=body.goal_minutes,
                availability=[w.model_dump() for w in body.availability],
            )
        )
    prop, reason = await review_update(profile, "availability", request.app.state.mcp)
    return {"proposal": prop, "message": reason}


async def read_upload(file):
    data = await file.read(UPLOAD_LIMIT + 1)
    if not data or len(data) > UPLOAD_LIMIT:
        raise HTTPException(422, "Choose a nonempty file under 12 MB.")
    return Path((file.filename or "file").replace("\\", "/")).name[:200], data


@app.post("/api/activities/import")
async def import_activities(files: Annotated[list[UploadFile], File()], request: Request):
    if len(files) > 10:
        raise HTTPException(422, "Import up to ten activity files at a time.")
    parsed = []
    try:
        for file in files:
            name, raw = await read_upload(file)
            parsed.append((name, activities.parse_file(name, raw)))
    except (ValueError, UnicodeError) as exc:
        raise HTTPException(422, str(exc)) from exc
    with db.engine.begin() as conn:
        added = sum(activities.import_runs(conn, name, data) for name, data in parsed)
    prop, reason = (
        await review_update("personal", "activity", request.app.state.mcp)
        if added
        else (None, "Already imported.")
    )
    return {
        "profile": "personal",
        "added": added,
        "duplicates": sum(len(data) for _, data in parsed) - added,
        "proposal": prop,
        "message": reason,
    }


@app.post("/api/attachments")
async def attachment(file: Annotated[UploadFile, File()], profile: Profile = "demo"):
    name, raw = await read_upload(file)
    ext = Path(name).suffix.lower()
    excerpt = ""
    try:
        if ext in {".txt", ".md", ".csv", ".gpx"}:
            excerpt = raw.decode("utf-8-sig")[:16000]
            mime = "text/plain"
        elif ext == ".pdf":
            reader = PdfReader(io.BytesIO(raw))
            excerpt = "\n".join((page.extract_text() or "")[:4000] for page in reader.pages[:10])[:16000]
            mime = "application/pdf"
        elif raw.startswith(b"\x89PNG\r\n\x1a\n"):
            mime = "image/png"
        elif raw.startswith(b"\xff\xd8\xff"):
            mime = "image/jpeg"
        elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
            mime = "image/webp"
        else:
            raise HTTPException(422, "Choose a PNG, JPEG, WebP, PDF, CSV, GPX, Markdown, or text file.")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(422, "Could not read the file. Check its format and try again.") from exc
    key = db.uid()
    store = providers.files()
    await asyncio.to_thread(store.put, key, raw)
    try:
        with db.engine.begin() as conn:
            conn.execute(
                db.attachments.insert().values(
                    id=key, profile_id=profile, name=name, mime=mime, size=len(raw), excerpt=excerpt
                )
            )
    except Exception:
        await asyncio.to_thread(store.delete, key)
        raise
    return {"id": key, "name": name}


@app.get("/api/attachments/{key}")
async def read_attachment(key: str, profile: Profile = "demo"):
    with db.engine.connect() as conn:
        f = db.one(
            conn,
            select(db.attachments).where(
                db.attachments.c.id == key, db.attachments.c.profile_id == profile
            ),
        )
    if not f:
        raise HTTPException(404, "Attachment not found.")
    data = await asyncio.to_thread(providers.files().get, key)
    from urllib.parse import quote

    return Response(
        data,
        media_type=f["mime"],
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Disposition": "inline; filename*=UTF-8''" + quote(f["name"], safe=""),
            "Content-Security-Policy": "default-src 'none'; sandbox",
        },
    )


@app.post("/api/transcribe")
async def transcribe(file: Annotated[UploadFile, File()]):
    name, raw = await read_upload(file)
    try:
        result = await providers.openai_client("openai").audio.transcriptions.create(
            model="whisper-1", file=(name, raw, file.content_type or "audio/webm")
        )
        return {"text": result.text}
    except Exception as exc:
        raise HTTPException(
            503, "Audio transcription is unavailable. Check the OpenAI connection or use browser dictation."
        ) from exc


@app.get("/api/threads/{key}")
def thread(key: str, profile: Profile = "demo"):
    with db.engine.connect() as conn:
        chat = db.one(
            conn, select(db.threads).where(db.threads.c.id == key, db.threads.c.profile_id == profile)
        )
        if not chat:
            raise HTTPException(404, "Conversation not found.")
        data = db.rows(
            conn,
            select(db.messages).where(db.messages.c.thread_id == key).order_by(db.messages.c.created_at),
        )
        for m in data:
            prop = m["detail"].get("cards", {}).get("proposal")
            if prop:
                status = conn.scalar(select(db.proposals.c.status).where(db.proposals.c.id == prop["id"]))
                prop["status"] = status or "expired"
        return {"thread": chat, "messages": data}


@app.post("/api/chat")
async def chat(req: Turn, request: Request):
    if not req.text.strip() and not req.attachment_ids:
        raise HTTPException(422, "Enter a message or attach a file.")
    options = cfg.model_options()
    model = (
        next((x for x in options if x["key"] == (req.model or options[0]["key"])), None)
        if options
        else None
    )
    if req.model and not model:
        raise HTTPException(422, "Select a configured model.")
    if req.effort and (not model or req.effort not in model["efforts"]):
        raise HTTPException(422, "Select a supported effort level.")
    try:
        state = agent.begin_turn(req)
    except (ValueError, LookupError) as exc:
        raise HTTPException(422, str(exc)) from exc
    key = state[2]["id"]
    queue = asyncio.Queue()

    def emit(event):
        queue.put_nowait((event["type"], json.dumps(event, ensure_ascii=False) + "\n"))

    async def stream():
        task = asyncio.create_task(agent.coach(req, state, request.app.state.mcp, emit))
        request.app.state.turns[key] = task
        try:
            while True:
                kind, payload = await queue.get()
                yield payload
                if kind == "end":
                    break
        finally:
            if not task.done():
                task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            request.app.state.turns.pop(key, None)

    return StreamingResponse(
        stream(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


@app.post("/api/turns/{key}/stop")
async def stop(key: str, request: Request):
    task = request.app.state.turns.get(key)
    if task:
        task.cancel()
    return {"stopped": bool(task)}


@app.post("/api/proposals/{key}/{action}")
def resolve_proposal(key: str, action: Literal["apply", "dismiss"], profile: Profile = "demo"):
    try:
        with db.engine.begin() as conn:
            if action == "apply":
                return {"status": training.apply_proposal(conn, key, profile)}
            row = db.one(
                conn,
                select(db.proposals)
                .where(db.proposals.c.id == key, db.proposals.c.profile_id == profile)
                .with_for_update(),
            )
            if not row:
                raise LookupError("Proposal not found.")
            if row["status"] == "pending":
                conn.execute(
                    db.proposals.update().where(db.proposals.c.id == key).values(status="dismissed")
                )
            return {"status": "dismissed" if row["status"] == "pending" else row["status"]}
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@app.post("/api/workouts/{key}/complete")
def complete(key: str, profile: Profile = "demo"):
    with db.engine.begin() as conn:
        w = db.workouts
        if not db.one(conn, select(w).where(w.c.id == key, w.c.profile_id == profile)):
            raise HTTPException(404, "Workout not found.")
        conn.execute(
            w.update()
            .where(w.c.id == key, w.c.completed.is_(False))
            .values(completed=True, revision=w.c.revision + 1)
        )
        conn.execute(
            db.proposals.update()
            .where(db.proposals.c.workout_id == key, db.proposals.c.status == "pending")
            .values(status="expired")
        )
    return {"completed": True}


@app.get("/api/calendar.ics")
def export_calendar(profile: Profile = "demo"):
    with db.engine.begin() as conn:
        training.week(conn, db.profile(conn, profile))
        items = db.rows(
            conn,
            select(db.workouts).where(db.workouts.c.profile_id == profile).order_by(db.workouts.c.date),
        )
    return Response(
        training.calendar_file(items),
        media_type="text/calendar",
        headers={"Content-Disposition": 'attachment; filename="runpilot-training.ics"'},
    )


dist = cfg.ROOT.parent / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="RunPilot")
