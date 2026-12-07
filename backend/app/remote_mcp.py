"""Read-only clients for the public MCP servers used by the running coach."""

import asyncio
import json
from dataclasses import dataclass
from datetime import timedelta

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client


@dataclass(frozen=True)
class Server:
    name: str
    url: str
    docs: str
    methods: tuple[str, ...]


SERVERS = {
    "daylight": Server(
        "Sunrise-Sunset.org",
        "https://api.sunrise-sunset.org/mcp",
        "https://sunrise-sunset.org/mcp",
        ("get_sun_times", "get_sun_times_range"),
    ),
    "elevation": Server(
        "Elevation MCP",
        "https://elevation.caseyjhand.com/mcp",
        "https://github.com/cyanheads/elevation-mcp-server",
        ("elevation_get_profile",),
    ),
    "pubmed": Server(
        "PubMed",
        "https://pubmed.mcp.claude.com/mcp",
        "https://academy.claude.com/tutorials/using-the-pubmed-connector-in-claude",
        ("search_articles", "get_article_metadata"),
    ),
}


async def call(key, method, arguments):
    server = SERVERS[key]
    if method not in server.methods:
        raise ValueError(f"{server.name} does not expose that tool in RunPilot.")
    # Each call owns its transport and session, including teardown on Stop or timeout.
    # Opening on demand lets the workspace and the other tools work if a host is offline.
    try:
        async with asyncio.timeout(18), httpx.AsyncClient(timeout=12, follow_redirects=True) as http:
            async with streamable_http_client(server.url, http_client=http) as (read, write, _):
                async with ClientSession(
                    read, write, read_timeout_seconds=timedelta(seconds=14)
                ) as session:
                    await session.initialize()
                    result = await session.call_tool(method, arguments)
    except TimeoutError as exc:
        raise ValueError(f"{server.name} timed out.") from exc
    except Exception as exc:
        raise ValueError(f"Could not complete the call to {server.name}.") from exc
    if result.isError:
        raise ValueError(f"{server.name} could not complete {method}.")
    data = result.structuredContent
    if data is None:
        for item in result.content:
            if item.type == "text":
                try:
                    data = json.loads(item.text)
                except ValueError:
                    continue
                if isinstance(data, dict):
                    break
    if not isinstance(data, dict):
        raise ValueError(f"{server.name} returned an unreadable result.")
    return data
