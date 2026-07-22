from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any, AsyncContextManager, Protocol

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from app.config import Settings


class McpSession(Protocol):
    async def list_tools(self) -> Any: ...

    async def call_tool(
        self, name: str, arguments: dict[str, Any] | None = None
    ) -> Any: ...


class SessionFactory(Protocol):
    def session(self) -> AsyncContextManager[McpSession]: ...


class McpConfigurationError(RuntimeError):
    """Safe configuration error suitable for readiness diagnostics."""


class McpSessionFactory:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    @asynccontextmanager
    async def session(self) -> AsyncIterator[McpSession]:
        secret = self._settings.keeperhub_api_key
        api_key = secret.get_secret_value() if secret is not None else ""
        if not api_key.strip():
            raise McpConfigurationError("KeeperHub API key is not configured")

        async with httpx.AsyncClient(
            headers={"Authorization": f"Bearer {api_key}"},
            follow_redirects=True,
        ) as http_client:
            async with streamable_http_client(
                str(self._settings.keeperhub_mcp_url), http_client=http_client
            ) as (read, write, _):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    yield session
