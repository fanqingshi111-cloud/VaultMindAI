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
ALLOWED_PRIVATE_SELF_MEMBERS = {
    "_attach_invocation",
    "_failed",
    "_http_response_evidence",
    "_redact_api_key",
    "_request_error",
    "_response_error",
    "_response_evidence",
    "_settings",
    "_simulate_transfer",
    "_timeout_seconds",
    "_transport",
    "_wei_amount",
}
ALLOWED_INIT_STATE_ASSIGNMENTS = {
    "_settings",
    "_transport",
    "_timeout_seconds",
}
EXPECTED_CALL_TARGETS = Counter(
    {
        "attr:attr:attr:name:self._settings.keeperhub_api_key.get_secret_value": 1,
        "attr:attr:name:request.recipient.lower": 1,
        "attr:attr:name:request.recipient.strip": 1,
        "attr:call:attr:attr:attr:name:self._settings.keeperhub_api_key.get_secret_value.strip": 1,
        "attr:call:attr:name:secret.get_secret_value.strip": 2,
        "attr:call:name:str.rstrip": 1,
        "attr:constant:str.join": 1,
        "attr:name:REST_SIMULATION_PUBLIC_ENDPOINT.removeprefix": 1,
        "attr:name:_ADDRESS.fullmatch": 3,
        "attr:name:amount.as_tuple": 2,
        "attr:name:amount.is_finite": 1,
        "attr:name:client.post": 1,
        "attr:name:configured_recipient.lower": 1,
        "attr:name:configured_recipient.strip": 1,
        "attr:name:gas.isdigit": 1,
        "attr:name:httpx.AsyncClient": 1,
        "attr:name:payload.get": 11,
        "attr:name:re.compile": 1,
        "attr:name:receipt.model_copy": 1,
        "attr:name:http_response.json": 1,
        "attr:name:response.json": 1,
        "attr:name:secret.get_secret_value": 2,
        "attr:name:self._attach_invocation": 7,
        "attr:name:self._failed": 9,
        "attr:name:self._http_response_evidence": 2,
        "attr:name:self._redact_api_key": 3,
        "attr:name:self._request_error": 1,
        "attr:name:self._response_error": 1,
        "attr:name:self._response_evidence": 2,
        "attr:name:self._simulate_transfer": 1,
        "attr:name:self._wei_amount": 1,
        "attr:name:value.items": 1,
        "attr:name:value.replace": 1,
        "name:Decimal": 1,
        "name:ExecutionReceipt": 2,
        "name:bool": 1,
        "name:deepcopy": 1,
        "name:divmod": 1,
        "name:int": 2,
        "name:isinstance": 9,
        "name:sanitize_payload": 2,
        "name:str": 5,
        "name:type": 2,
    }
)
EXPECTED_STORE_ASSIGNMENTS = Counter(
    {
        (
            "body",
            "Dict(keys=[Constant(value='chainId'), Constant(value='recipientAddress'), "
            "Constant(value='amount'), Constant(value='simulate')], "
            "values=[Constant(value='11155111'), "
            "Attribute(value=Name(id='request', ctx=Load()), attr='recipient', ctx=Load()), "
            "Call(func=Name(id='str', ctx=Load()), "
            "args=[Attribute(value=Name(id='request', ctx=Load()), attr='amount', ctx=Load())]), "
            "Constant(value=True)])",
        ): 1,
        ("body", "Dict()"): 1,
        (
            "url",
            "JoinedStr(values=[FormattedValue(value=Call(func=Attribute(value=Call("
            "func=Name(id='str', ctx=Load()), args=[Attribute(value=Attribute(value=Name("
            "id='self', ctx=Load()), attr='_settings', ctx=Load()), "
            "attr='keeperhub_direct_api_url', ctx=Load())]), attr='rstrip', ctx=Load()), "
            "args=[Constant(value='/')]), conversion=-1), "
            "FormattedValue(value=Name(id='REST_SIMULATION_PATH', ctx=Load()), conversion=-1)])",
        ): 1,
        (
            "response",
            "Await(value=Call(func=Attribute(value=Name(id='client', ctx=Load()), "
            "attr='post', ctx=Load()), args=[Name(id='url', ctx=Load())], "
            "keywords=[keyword(arg='json', value=Name(id='body', ctx=Load()))]))",
        ): 1,
    }
)
EXPECTED_CLIENT_STORE_SHAPE = (
    "Call(func=Attribute(value=Name(id='httpx', ctx=Load()), attr='AsyncClient', ctx=Load()), "
    "keywords=[keyword(arg='transport', value=Attribute(value=Name(id='self', ctx=Load()), "
    "attr='_transport', ctx=Load())), keyword(arg='timeout', "
    "value=Attribute(value=Name(id='self', ctx=Load()), attr='_timeout_seconds', ctx=Load())), "
    "keyword(arg='headers', value=Name(id='headers', ctx=Load()))])",
    "Name(id='client', ctx=Store())",
)
PROTECTED_STORE_NAMES = {"body", "url", "response", "client"}
NON_NAME_BINDING_FIELDS: dict[type[ast.AST], tuple[str, ...]] = {
    ast.FunctionDef: ("name",),
    ast.AsyncFunctionDef: ("name",),
    ast.ClassDef: ("name",),
    ast.arg: ("arg",),
    ast.ExceptHandler: ("name",),
    ast.MatchAs: ("name",),
    ast.MatchStar: ("name",),
    ast.MatchMapping: ("rest",),
    ast.Global: ("names",),
    ast.Nonlocal: ("names",),
    ast.alias: ("name", "asname"),
}
TYPE_ALIAS_NODE = getattr(ast, "TypeAlias", None)
if TYPE_ALIAS_NODE is not None:
    NON_NAME_BINDING_FIELDS[TYPE_ALIAS_NODE] = ("name",)
TYPE_PARAMETER_NODES = tuple(
    node_type
    for node_type in (
        getattr(ast, "TypeVar", None),
        getattr(ast, "ParamSpec", None),
        getattr(ast, "TypeVarTuple", None),
    )
    if node_type is not None
)
for type_parameter_node in TYPE_PARAMETER_NODES:
    NON_NAME_BINDING_FIELDS[type_parameter_node] = ("name",)
TYPE_PARAMETER_OWNERS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
if TYPE_ALIAS_NODE is not None:
    TYPE_PARAMETER_OWNERS += (TYPE_ALIAS_NODE,)
EXPECTED_PROTECTED_NAME_STORES = Counter(
    {
        (
            name,
            f"Assign(targets=[Name(id='{name}', ctx=Store())], value={value})",
        ): count
        for (name, value), count in EXPECTED_STORE_ASSIGNMENTS.items()
    }
)
EXPECTED_PROTECTED_NAME_STORES.update(
    {
        (
            "body",
            "AnnAssign(target=Name(id='body', ctx=Store()), "
            "annotation=Name(id='Any', ctx=Load()), "
            "value=Call(func=Attribute(value=Name(id='http_response', ctx=Load()), "
            "attr='json', ctx=Load())), simple=1)",
        ): 1,
        (
            "client",
            f"withitem(context_expr={EXPECTED_CLIENT_STORE_SHAPE[0]}, "
            "optional_vars=Name(id='client', ctx=Store()))",
        ): 1,
    }
)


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


def _expression_signature(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return f"name:{node.id}"
    if isinstance(node, ast.Attribute):
        return f"attr:{_expression_signature(node.value)}.{node.attr}"
    if isinstance(node, ast.Call):
        return f"call:{_call_target_signature(node.func)}"
    if isinstance(node, ast.Constant):
        return f"constant:{type(node.value).__name__}"
    return type(node).__name__


def _call_target_signature(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return f"name:{node.id}"
    if isinstance(node, ast.Attribute):
        return f"attr:{_expression_signature(node.value)}.{node.attr}"
    return type(node).__name__


def _stable_ast_dump(node: ast.AST) -> str:
    """Normalize empty-list fields that ast.dump hides only on newer Python."""
    return (
        ast.dump(node, include_attributes=False)
        .replace(", args=[]", "")
        .replace(", keywords=[]", "")
        .replace("keys=[], values=[]", "")
    )


def _indirect_assignment_target(node: ast.AST) -> bool:
    if isinstance(node, (ast.Attribute, ast.Subscript)):
        return True
    if isinstance(node, (ast.Tuple, ast.List)):
        return any(_indirect_assignment_target(element) for element in node.elts)
    return False


def _is_allowed_init_state_assignment(
    node: ast.AST, target: ast.AST, parents: dict[int, ast.AST]
) -> bool:
    if not (
        isinstance(node, ast.Assign)
        and len(node.targets) == 1
        and isinstance(target, ast.Attribute)
        and _is_name(target.value, "self")
        and target.attr in ALLOWED_INIT_STATE_ASSIGNMENTS
    ):
        return False
    function = parents.get(id(node))
    return (
        isinstance(function, ast.FunctionDef)
        and function.name == "__init__"
        and isinstance(parents.get(id(function)), ast.ClassDef)
        and parents[id(function)].name == "KeeperHubSimulationClient"
    )


def _is_body_with_strict_simulation(node: ast.AST) -> bool:
    if not isinstance(node, ast.Assign) or len(node.targets) != 1:
        return False
    if not _is_name(node.targets[0], "body") or not isinstance(node.value, ast.Dict):
        return False
    for key, value in zip(node.value.keys, node.value.values, strict=True):
        if isinstance(key, ast.Constant) and key.value == "simulate":
            return isinstance(value, ast.Constant) and value.value is True
    return False


def _binding_field_values(value: object) -> set[str]:
    if isinstance(value, str):
        return {value}
    if isinstance(value, ast.Name):
        return {value.id}
    if isinstance(value, (list, tuple)):
        return set().union(*(_binding_field_values(item) for item in value))
    return set()


def _non_name_protected_bindings(node: ast.AST) -> set[str]:
    bindings: set[str] = set()
    for node_type, fields in NON_NAME_BINDING_FIELDS.items():
        if not isinstance(node, node_type):
            continue
        for field in fields:
            values = _binding_field_values(getattr(node, field, None))
            if isinstance(node, ast.alias) and field == "name":
                values = {value.split(".", maxsplit=1)[0] for value in values}
            bindings.update(values)
    return bindings & PROTECTED_STORE_NAMES


def _has_type_parameters(node: ast.AST) -> bool:
    return isinstance(node, TYPE_PARAMETER_OWNERS) and bool(
        getattr(node, "type_params", ())
    )


def _has_protected_type_parameter(node: ast.AST) -> bool:
    return isinstance(node, TYPE_PARAMETER_NODES) and bool(
        _non_name_protected_bindings(node)
    )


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
    parents = {
        id(child): parent
        for parent in nodes
        for child in ast.iter_child_nodes(parent)
    }
    call_targets = Counter(
        _call_target_signature(node.func)
        for node in nodes
        if isinstance(node, ast.Call)
    )
    if call_targets != EXPECTED_CALL_TARGETS:
        errors.append("call target set mismatch")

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
        elif (
            _stable_ast_dump(with_node.items[0].context_expr),
            _stable_ast_dump(with_node.items[0].optional_vars),
        ) != EXPECTED_CLIENT_STORE_SHAPE:
            errors.append("unexpected client store shape")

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
        if isinstance(node, (ast.AugAssign, ast.NamedExpr)):
            errors.append("forbidden assignment form")
        if isinstance(node, (ast.Match, ast.MatchAs, ast.MatchStar, ast.MatchMapping)):
            errors.append("forbidden structural pattern matching")
        if _has_type_parameters(node):
            errors.append("forbidden type parameters")
        if _has_protected_type_parameter(node):
            errors.append("unapproved protected type parameter")
        if _non_name_protected_bindings(node):
            errors.append("unapproved protected identifier binding")
        if (
            isinstance(node, ast.Name)
            and isinstance(node.ctx, ast.Load)
            and node.id in DYNAMIC_NAME_LOADS
        ):
            errors.append(f"dynamic primitive reference: {node.id}")
        if (
            isinstance(node, ast.Name)
            and isinstance(node.ctx, ast.Del)
            and node.id in PROTECTED_STORE_NAMES
        ):
            errors.append("unapproved protected identifier binding")
        if isinstance(node, ast.Attribute):
            if _is_name(node.value, "httpx") and node.attr not in ALLOWED_HTTPX_MEMBERS:
                errors.append(f"unapproved httpx member: {node.attr}")
            if node.attr in {"__dict__", "__class__", "__getattribute__"}:
                errors.append(f"dynamic attribute reference: {node.attr}")
            if node.attr.startswith("_") and not (
                _is_name(node.value, "self")
                and node.attr in ALLOWED_PRIVATE_SELF_MEMBERS
            ):
                errors.append(f"private attribute reference: {node.attr}")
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

        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.NamedExpr)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(
                _indirect_assignment_target(target)
                and not _is_allowed_init_state_assignment(node, target, parents)
                for target in targets
            ):
                errors.append("attribute or subscript assignment is forbidden")
        if isinstance(node, ast.Delete) and any(
            _indirect_assignment_target(target) for target in node.targets
        ):
            errors.append("attribute or subscript assignment is forbidden")

    strict_bodies = [node for node in nodes if _is_body_with_strict_simulation(node)]
    if len(strict_bodies) != 1:
        errors.append("expected exactly one body with simulate=True")

    protected_name_stores = Counter(
        (node.id, _stable_ast_dump(parents[id(node)]))
        for node in nodes
        if isinstance(node, ast.Name)
        and isinstance(node.ctx, ast.Store)
        and node.id in PROTECTED_STORE_NAMES
    )
    if protected_name_stores != EXPECTED_PROTECTED_NAME_STORES:
        errors.append("unapproved protected-name store")

    init_state_assignments = Counter(
        target.attr
        for node in nodes
        if isinstance(node, ast.Assign)
        for target in node.targets
        if _is_allowed_init_state_assignment(node, target, parents)
    )
    if init_state_assignments != Counter(
        {member: 1 for member in ALLOWED_INIT_STATE_ASSIGNMENTS}
    ):
        errors.append("unexpected simulation client state assignment")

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
