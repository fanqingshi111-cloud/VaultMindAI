"""Fail-closed AST safety checks for the REST simulation client."""

from __future__ import annotations

import ast
import sys
from collections import Counter
from pathlib import Path
from typing import Iterable


ALLOWED_IMPORTS = Counter(
    {
        ("from", 0, "copy", (("deepcopy", None),)): 1,
        ("from", 0, "decimal", (("Decimal", None),)): 1,
        ("import", (("json", None),)): 1,
        ("import", (("re", None),)): 1,
        ("from", 0, "typing", (("Any", None), ("Literal", None))): 1,
        ("import", (("httpx", None),)): 1,
        ("from", 0, "app.config", (("Settings", None),)): 1,
        ("from", 0, "app.sanitization", (("sanitize_payload", None),)): 1,
        (
            "from",
            0,
            "app.schemas",
            (("ExecutionReceipt", None), ("ExecutionRequest", None)),
        ): 1,
    }
)
ALLOWED_HTTPX_MEMBERS = {
    "AsyncBaseTransport",
    "AsyncClient",
    "TimeoutException",
    "ConnectError",
    "HTTPError",
    "Response",
}
NETWORK_METHODS = {"post", "get", "put", "patch", "delete", "request", "send", "stream"}
DYNAMIC_PRIMITIVES = {
    "getattr",
    "setattr",
    "__getattribute__",
    "__import__",
    "vars",
    "globals",
    "locals",
    "eval",
    "exec",
}
DYNAMIC_NAME_LOADS = DYNAMIC_PRIMITIVES | {"__builtins__"}


def _alias_signature(aliases: Iterable[ast.alias]) -> tuple[tuple[str, str | None], ...]:
    return tuple((alias.name, alias.asname) for alias in aliases)


def _import_signature(node: ast.Import | ast.ImportFrom) -> tuple[object, ...]:
    if isinstance(node, ast.Import):
        return ("import", _alias_signature(node.names))
    return ("from", node.level, node.module, _alias_signature(node.names))


def _is_name(node: ast.AST, value: str) -> bool:
    return isinstance(node, ast.Name) and node.id == value


def _is_httpx_member(node: ast.AST, member: str) -> bool:
    return (
        isinstance(node, ast.Attribute)
        and node.attr == member
        and _is_name(node.value, "httpx")
    )


def _is_allowed_post_call(node: ast.AST) -> bool:
    if not isinstance(node, ast.Call):
        return False
    if not (
        isinstance(node.func, ast.Attribute)
        and node.func.attr == "post"
        and _is_name(node.func.value, "client")
    ):
        return False
    if len(node.args) != 1 or not _is_name(node.args[0], "url"):
        return False
    if len(node.keywords) != 1:
        return False
    keyword = node.keywords[0]
    return keyword.arg == "json" and _is_name(keyword.value, "body")


def _is_allowed_payload_get(node: ast.Attribute) -> bool:
    return node.attr == "get" and _is_name(node.value, "payload")


def _is_body_with_strict_simulation(node: ast.AST) -> bool:
    if not isinstance(node, ast.Assign) or len(node.targets) != 1:
        return False
    if not _is_name(node.targets[0], "body") or not isinstance(node.value, ast.Dict):
        return False
    for key, value in zip(node.value.keys, node.value.values, strict=True):
        if isinstance(key, ast.Constant) and key.value == "simulate":
            return isinstance(value, ast.Constant) and value.value is True
    return False


def check_source(source: str) -> list[str]:
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        return [f"invalid Python syntax at line {exc.lineno}"]

    errors: list[str] = []
    imports = Counter(
        _import_signature(node)
        for node in ast.walk(tree)
        if isinstance(node, (ast.Import, ast.ImportFrom))
    )
    if imports != ALLOWED_IMPORTS:
        errors.append("invalid import set")

    nodes = list(ast.walk(tree))
    async_withs = [node for node in nodes if isinstance(node, ast.AsyncWith)]
    if len(async_withs) != 1:
        errors.append("expected exactly one async with")
    else:
        with_node = async_withs[0]
        if (
            len(with_node.items) != 1
            or not isinstance(with_node.items[0].context_expr, ast.Call)
            or not _is_httpx_member(with_node.items[0].context_expr.func, "AsyncClient")
            or not _is_name(with_node.items[0].optional_vars, "client")
        ):
            errors.append("async with must be httpx.AsyncClient(...) as client")

    async_client_calls = [
        node
        for node in nodes
        if isinstance(node, ast.Call) and _is_httpx_member(node.func, "AsyncClient")
    ]
    if len(async_client_calls) != 1:
        errors.append("expected exactly one httpx.AsyncClient construction")

    awaited_allowed_posts = [
        node
        for node in nodes
        if isinstance(node, ast.Await) and _is_allowed_post_call(node.value)
    ]
    if len(awaited_allowed_posts) != 1:
        errors.append("expected exactly one awaited client.post(url, json=body)")
    allowed_post_attribute = (
        awaited_allowed_posts[0].value.func if len(awaited_allowed_posts) == 1 else None
    )

    for node in nodes:
        if (
            isinstance(node, ast.Name)
            and isinstance(node.ctx, ast.Load)
            and node.id in DYNAMIC_NAME_LOADS
        ):
            errors.append(f"dynamic primitive reference: {node.id}")
        if isinstance(node, ast.Attribute):
            if _is_name(node.value, "httpx") and node.attr not in ALLOWED_HTTPX_MEMBERS:
                errors.append(f"unapproved httpx member: {node.attr}")
            if node.attr in {"__dict__", "__class__", "__getattribute__"}:
                errors.append(f"dynamic attribute reference: {node.attr}")
            if node.attr in NETWORK_METHODS:
                if node is allowed_post_attribute or _is_allowed_payload_get(node):
                    continue
                errors.append(f"forbidden network attribute reference: {node.attr}")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, (ast.Name, ast.Attribute)):
                errors.append("indirect call target")
            if _is_name(node.func, "attrgetter"):
                errors.append("dynamic primitive: attrgetter")
            if _is_name(node.func, "getattr") or _is_name(node.func, "setattr"):
                errors.append("dynamic primitive")
            if _is_name(node.func, "__getattribute__") or _is_name(node.func, "__import__"):
                errors.append("dynamic primitive")
            if _is_name(node.func, "vars") or _is_name(node.func, "globals"):
                errors.append("dynamic primitive")
            if _is_name(node.func, "locals") or _is_name(node.func, "eval") or _is_name(node.func, "exec"):
                errors.append("dynamic primitive")
            if (
                isinstance(node.func, ast.Attribute)
                and _is_name(node.func.value, "operator")
                and node.func.attr == "attrgetter"
            ):
                errors.append("dynamic primitive: operator.attrgetter")

    strict_bodies = [node for node in nodes if _is_body_with_strict_simulation(node)]
    if len(strict_bodies) != 1:
        errors.append("expected exactly one body with simulate=True")

    return sorted(set(errors))


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: verify_simulation_ast.py <simulation.py>")
        return 2
    path = Path(argv[1])
    try:
        source = path.read_text(encoding="utf-8")
    except OSError:
        print("FAIL simulation-ast [unreadable-simulation-client]")
        return 1
    errors = check_source(source)
    if errors:
        for error in errors:
            print(f"FAIL simulation-ast [{error}]")
        return 1
    print("PASS simulation-ast")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
