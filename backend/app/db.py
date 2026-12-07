from datetime import UTC, datetime, timedelta
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    Float,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    create_engine,
    event,
    inspect,
    select,
)
from sqlalchemy.exc import IntegrityError

from . import settings as cfg
from .cities import DEFAULT_CITY

cfg.DATA.mkdir(parents=True, exist_ok=True)
engine = create_engine(cfg.DATABASE_URL, pool_pre_ping=True)
if engine.dialect.name == "sqlite":

    @event.listens_for(engine, "connect")
    def sqlite_settings(connection, _):
        connection.isolation_level = None
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=10000")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.close()

    @event.listens_for(engine, "begin")
    def sqlite_transaction(connection):
        connection.exec_driver_sql("BEGIN IMMEDIATE")


meta = MetaData()
profiles = Table(
    "profiles",
    meta,
    Column("id", String, primary_key=True),
    Column("name", String, nullable=False),
    Column("race_date", String, nullable=False),
    Column("goal_minutes", Integer, nullable=False),
    Column("availability", JSON, nullable=False),
    Column("city", String, nullable=False, server_default=DEFAULT_CITY),
    Column("seed_date", String, nullable=False),
)
activities = Table(
    "activities",
    meta,
    Column("id", String, primary_key=True),
    Column("profile_id", ForeignKey("profiles.id"), index=True),
    Column("date", String, nullable=False),
    Column("original_date", String),
    Column("distance_km", Float, nullable=False),
    Column("duration_min", Float, nullable=False),
    Column("source", String, nullable=False),
    Column("fingerprint", String, nullable=False),
    UniqueConstraint("profile_id", "fingerprint"),
)
workouts = Table(
    "workouts",
    meta,
    Column("id", String, primary_key=True),
    Column("profile_id", ForeignKey("profiles.id"), index=True),
    Column("origin_day", String, nullable=False),
    Column("date", String, nullable=False),
    Column("start", String, nullable=False),
    Column("kind", String, nullable=False),
    Column("purpose", String, nullable=False),
    Column("distance_km", Float, nullable=False),
    Column("duration_min", Integer, nullable=False),
    Column("completed", Boolean, nullable=False),
    Column("revision", Integer, nullable=False),
    UniqueConstraint("profile_id", "origin_day"),
)
proposals = Table(
    "proposals",
    meta,
    Column("id", String, primary_key=True),
    Column("profile_id", ForeignKey("profiles.id"), index=True),
    Column("workout_id", ForeignKey("workouts.id")),
    Column("base_revision", Integer),
    Column("status", String, nullable=False),
    Column("detail", JSON, nullable=False),
)
workout_day = Index("uq_runpilot_workout_date", workouts.c.profile_id, workouts.c.date, unique=True)
threads = Table(
    "threads",
    meta,
    Column("id", String, primary_key=True),
    Column("profile_id", ForeignKey("profiles.id"), index=True),
    Column("title", String),
    Column("updated_at", String, nullable=False),
)
messages = Table(
    "messages",
    meta,
    Column("id", String, primary_key=True),
    Column("thread_id", ForeignKey("threads.id"), index=True),
    Column("role", String, nullable=False),
    Column("text", Text, nullable=False),
    Column("detail", JSON, nullable=False),
    Column("created_at", String),
)
attachments = Table(
    "attachments",
    meta,
    Column("id", String, primary_key=True),
    Column("profile_id", ForeignKey("profiles.id")),
    Column("name", String, nullable=False),
    Column("mime", String, nullable=False),
    Column("size", Integer, nullable=False),
    Column("excerpt", Text, nullable=False),
)

DEFAULT_AVAILABILITY = [
    {"day": day, "start": start, "end": end}
    for day, start, end in [
        (1, "07:00", "09:00"),
        (1, "18:00", "20:30"),
        (3, "07:00", "09:00"),
        (3, "18:00", "20:30"),
        (5, "08:00", "11:30"),
        (6, "08:00", "12:00"),
    ]
]


def uid():
    return uuid4().hex


def now():
    return datetime.now(UTC).isoformat(timespec="microseconds")


def rows(conn, stmt):
    return [dict(row) for row in conn.execute(stmt).mappings()]


def one(conn, stmt):
    row = conn.execute(stmt).mappings().first()
    return dict(row) if row else None


def insert_once(conn, table, **values):
    try:
        with conn.begin_nested():
            conn.execute(table.insert().values(**values))
        return True
    except IntegrityError:
        return False


def init_db(recover_turns=False):
    from datetime import date

    today = cfg.today()
    with engine.begin() as conn:
        meta.create_all(conn)
        if "city" not in {c["name"] for c in inspect(conn).get_columns("profiles")}:
            clause = " IF NOT EXISTS" if conn.dialect.name == "postgresql" else ""
            conn.exec_driver_sql(
                f"ALTER TABLE profiles ADD COLUMN{clause} city VARCHAR DEFAULT 'madrid' NOT NULL"
            )
        workout_day.create(conn, checkfirst=True)
        for key, name in [("demo", "Demo runner"), ("personal", "My running log")]:
            if one(conn, select(profiles).where(profiles.c.id == key)):
                continue
            added = insert_once(
                conn,
                profiles,
                id=key,
                name=name,
                race_date=(today + timedelta(weeks=16)).isoformat(),
                goal_minutes=240,
                availability=DEFAULT_AVAILABILITY,
                seed_date=today.isoformat(),
            )
            if key == "demo" and added:
                data = cfg.asset("runs.json")
                last = max(date.fromisoformat(r["date"]) for r in data)
                # Preserve weekdays and fix the mapping for the lifetime of this profile.
                end = today - timedelta(days=(today.weekday() - last.weekday()) % 7)
                for index, run in enumerate(data):
                    mapped = end + (date.fromisoformat(run["date"]) - last)
                    conn.execute(
                        activities.insert().values(
                            id=uid(),
                            profile_id=key,
                            date=mapped.isoformat(),
                            original_date=run["date"],
                            distance_km=run["distance_km"],
                            duration_min=run["duration_min"],
                            source="Stat2Data Marathon",
                            fingerprint=f"seed-{index}",
                        )
                    )
        # A terminated process can leave an interrupted assistant turn in the database.
        for msg in (
            rows(conn, select(messages).where(messages.c.role == "assistant")) if recover_turns else []
        ):
            if msg["detail"].get("status") == "working":
                conn.execute(
                    messages.update()
                    .where(messages.c.id == msg["id"])
                    .values(detail={**msg["detail"], "status": "stopped"})
                )


def profile(conn, key, *, for_update=False):
    statement = select(profiles).where(profiles.c.id == key)
    result = one(conn, statement.with_for_update() if for_update else statement)
    if not result:
        raise ValueError("Choose the demo runner or your running log.")
    return result
