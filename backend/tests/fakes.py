from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class FakeTool:
    name: str
    inputSchema: dict[str, Any]


@dataclass(frozen=True)
class FakeListToolsResult:
    tools: list[FakeTool]


class FakeSession:
    def __init__(self, tools: list[FakeTool], documentation: Any = None) -> None:
        self._tools = tools
        self._documentation = documentation
        self.calls: list[tuple[str, dict[str, Any] | None]] = []

    async def list_tools(self) -> FakeListToolsResult:
        return FakeListToolsResult(tools=self._tools)

    async def call_tool(
        self, name: str, arguments: dict[str, Any] | None = None
    ) -> Any:
        self.calls.append((name, arguments))
        return self._documentation


class FakeSessionFactory:
    def __init__(self, tools: list[FakeTool], documentation: Any = None) -> None:
        self.fake_session = FakeSession(tools, documentation)

    @asynccontextmanager
    async def session(self) -> AsyncIterator[FakeSession]:
        yield self.fake_session
