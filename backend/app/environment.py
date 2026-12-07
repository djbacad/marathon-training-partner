import json
from datetime import timedelta

from mcp.shared.memory import create_connected_server_and_client_session

from .mcp_tools import server


def connection():
    # The single-process app uses MCP's bidirectional memory transport. The same
    # server is independently available over stdio with python -m app.mcp_tools.
    return create_connected_server_and_client_session(server, read_timeout_seconds=timedelta(seconds=30))


async def call(session, name, args):
    if session is None:
        raise ValueError("The local MCP service is unavailable.")
    answer = await session.call_tool(name, args)
    if answer.isError:
        # Upstream exceptions can contain signed URLs. Public failures use known messages.
        raise ValueError(
            "Live weather is unavailable."
            if name in {"city_forecast", "madrid_forecast"}
            else "Custom pedestrian routing is unavailable."
        )
    if answer.structuredContent is not None:
        return answer.structuredContent
    return json.loads(answer.content[0].text)
