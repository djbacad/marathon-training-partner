"""Provider verification and corpus maintenance. Run from backend/."""

import argparse
import asyncio
import hashlib

from sqlalchemy import select

from . import db, providers, retrieval
from . import settings as cfg


async def run(args):
    if args.command == "reindex":
        count = await retrieval.reindex()
        print(f"Indexed {count} passages in {cfg.VECTOR} using {providers.embedding_model()}.")
        return
    if args.command == "copy-files":
        db.init_db()
        source = providers.files()
        target = providers.Files(args.to)
        with db.engine.connect() as conn:
            keys = list(conn.scalars(select(db.attachments.c.id)))
        for key in keys:
            data = source.get(key)
            target.put(key, data)
            if hashlib.sha256(target.get(key)).digest() != hashlib.sha256(data).digest():
                raise RuntimeError("The destination copy did not match the source.")
        print(f"Verified {len(keys)} copied attachments. Set STORAGE_PROVIDER={args.to} and restart.")
        return
    component = args.component
    if component in {"all", "storage"}:
        store = providers.files()
        key = "verify-" + db.uid()
        store.put(key, b"RunPilot storage check")
        try:
            if store.get(key) != b"RunPilot storage check":
                raise RuntimeError("Storage round trip failed.")
        finally:
            store.delete(key)
        print(f"Storage verified: {cfg.STORAGE}.")
    if component in {"all", "retrieval"}:
        await retrieval.reindex()
        vector = (await providers.embed(["marathon taper"]))[0]
        store = retrieval.vector_store(cfg.VECTOR, retrieval.edition(), len(vector))
        ids = await retrieval.indexed_results(store, vector, 2)
        if not ids or any(i not in retrieval.passages() for i in ids):
            raise RuntimeError("The selected index did not return research passages.")
        print(f"Embeddings and vector search verified: {cfg.EMBEDDINGS}, {cfg.VECTOR}.")
    if component in {"all", "chat"}:
        options = cfg.model_options()
        if not options:
            raise ValueError("Configure a model ID or deployment for this provider.")
        name = options[0]["key"]
        prompt = [{"role": "user", "content": "Reply with the single word ready."}]
        answer = "".join([t async for t in providers.stream_text(name, None, prompt)])
        if not answer.strip():
            raise RuntimeError("The model returned an empty response.")
        print(f"Chat streaming verified: {cfg.LLM}, {name}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    cmds = parser.add_subparsers(dest="command", required=True)
    cmds.add_parser("reindex")
    verify = cmds.add_parser("verify")
    verify.add_argument(
        "component", choices=["all", "storage", "retrieval", "chat"], default="all", nargs="?"
    )
    copy = cmds.add_parser("copy-files")
    copy.add_argument("--to", choices=["local", "s3", "azure_blob"], required=True)
    try:
        asyncio.run(run(parser.parse_args()))
    except Exception as exc:
        # SDK exceptions sometimes contain credential-bearing request URLs.
        msg = str(exc) if isinstance(exc, (ValueError, RuntimeError)) else type(exc).__name__
        raise SystemExit("Verification failed: " + msg) from None
