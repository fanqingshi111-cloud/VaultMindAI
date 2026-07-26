from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
CHECKER_PATH = ROOT / "scripts" / "verify_simulation_ast.py"
SIMULATION_PATH = ROOT / "backend" / "app" / "services" / "simulation.py"


def _checker():
    spec = spec_from_file_location("verify_simulation_ast", CHECKER_PATH)
    assert spec is not None and spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _errors(source: str) -> list[str]:
    return _checker().check_source(source)


def test_current_simulation_source_is_accepted():
    assert _errors(SIMULATION_PATH.read_text(encoding="utf-8")) == []


def test_stable_ast_dump_omits_version_specific_empty_lists():
    import ast

    checker = _checker()
    assignment = ast.parse("body = {}\nresponse = call()\n").body

    assert checker._stable_ast_dump(assignment[0]) == (
        "Assign(targets=[Name(id='body', ctx=Store())], value=Dict())"
    )
    assert checker._stable_ast_dump(assignment[1]) == (
        "Assign(targets=[Name(id='response', ctx=Store())], "
        "value=Call(func=Name(id='call', ctx=Load())))"
    )


@pytest.mark.parametrize(
    ("snippet", "expected"),
    [
        (
            "\nasync def unsafe():\n    await httpx.AsyncClient().post(url, json=unsafe_body)\n",
            "post",
        ),
        (
            "\nasync def unsafe(client):\n    post = client.post\n    await post(url, json=unsafe_body)\n",
            "post",
        ),
        (
            "\nasync def unsafe():\n    await alternate_client.post(url, json=unsafe_body)\n",
            "post",
        ),
        (
            "\nasync def unsafe(client):\n    await client.get(url)\n",
            "network attribute",
        ),
        (
            "\nasync def unsafe():\n    await requests.post(url, json=unsafe_body)\n",
            "post",
        ),
        (
            "\nasync def unsafe(client):\n    await client.post(url, json=body)\n",
            "client.post",
        ),
        (
            "\nasync def unsafe():\n    return operator.attrgetter('post')\n",
            "dynamic primitive",
        ),
        (
            "\nasync def unsafe(client):\n    await __builtins__['getattr'](client, 'post')(url, json=unsafe_body)\n",
            "dynamic primitive",
        ),
        (
            "\nasync def unsafe():\n    await callbacks['post'](url, json=unsafe_body)\n",
            "indirect call target",
        ),
        (
            "\nasync def unsafe():\n    await factory()(url, json=unsafe_body)\n",
            "indirect call target",
        ),
        (
            "\nasync def unsafe(response, client):\n"
            "    unsafe_body = response._request._content\n"
            "    await client._transport.handle_async_request(response._request)\n",
            "private attribute",
        ),
        (
            "\ndef unsafe():\n    body['simulate'] = False\n",
            "attribute or subscript assignment",
        ),
        ("\ndef unsafe():\n    harmless()\n", "call target set"),
        ("\nimport os\n", "invalid import"),
    ],
)
def test_rejects_unsafe_source_extensions(snippet: str, expected: str):
    source = SIMULATION_PATH.read_text(encoding="utf-8") + snippet

    assert any(expected in error for error in _errors(source))


def test_requires_literal_true_simulation_flag():
    source = SIMULATION_PATH.read_text(encoding="utf-8").replace(
        '"simulate": True', '"simulate": False', 1
    )

    assert any("simulate" in error for error in _errors(source))


def test_rejects_removed_legitimate_call():
    source = SIMULATION_PATH.read_text(encoding="utf-8").replace(
        "return self._failed(error)", "return error", 1
    )

    assert any("call target set" in error for error in _errors(source))


@pytest.mark.parametrize(
    ("source", "expected"),
    [
        (
            SIMULATION_PATH.read_text(encoding="utf-8").replace(
                '"amount": str(request.amount),', '"amount": "0.0001",', 1
            ),
            "unapproved protected-name store",
        ),
        (
            SIMULATION_PATH.read_text(encoding="utf-8").replace(
                "{REST_SIMULATION_PATH}", "/execute", 1
            ),
            "unapproved protected-name store",
        ),
        (
            SIMULATION_PATH.read_text(encoding="utf-8").replace(
                "response = await client.post", "result = await client.post", 1
            ),
            "unapproved protected-name store",
        ),
        (
            SIMULATION_PATH.read_text(encoding="utf-8").replace(
                "headers=headers,", "follow_redirects=False,", 1
            ),
            "unexpected client store shape",
        ),
    ],
)
def test_rejects_modified_transport_store_shapes(source: str, expected: str):
    assert expected in _errors(source)


def test_rejects_duplicate_allowed_init_state_assignment():
    source = SIMULATION_PATH.read_text(encoding="utf-8").replace(
        "        self._timeout_seconds = timeout_seconds\n",
        "        self._timeout_seconds = timeout_seconds\n"
        "        self._timeout_seconds = timeout_seconds\n",
        1,
    )

    assert "unexpected simulation client state assignment" in _errors(source)


def test_rejects_augassign_rebinding_simulation_body():
    source = SIMULATION_PATH.read_text(encoding="utf-8").replace(
        "                response = await client.post(\n",
        "                body |= {\"simulate\": False}\n"
        "                response = await client.post(\n",
        1,
    )

    assert "unapproved protected-name store" in _errors(source)


def test_rejects_for_target_rebinding_response():
    source = SIMULATION_PATH.read_text(encoding="utf-8") + "\nfor response in ():\n    pass\n"

    assert "unapproved protected-name store" in _errors(source)


def test_rejects_named_expression_globally():
    source = SIMULATION_PATH.read_text(encoding="utf-8") + "\nif (safe := True):\n    pass\n"

    assert "forbidden assignment form" in _errors(source)


def test_rejects_match_capture_rebinding_simulation_body():
    source = SIMULATION_PATH.read_text(encoding="utf-8").replace(
        "                response = await client.post(\n",
        "                match {\"simulate\": False}:\n"
        "                    case body:\n"
        "                        pass\n"
        "                response = await client.post(\n",
        1,
    )

    assert "forbidden structural pattern matching" in _errors(source)


@pytest.mark.parametrize(
    "snippet",
    [
        "\ntry:\n    pass\nexcept Exception as response:\n    pass\n",
        "\ndef body():\n    pass\n",
    ],
)
def test_rejects_non_name_protected_identifier_bindings(snippet: str):
    source = SIMULATION_PATH.read_text(encoding="utf-8") + snippet

    assert "unapproved protected identifier binding" in _errors(source)


@pytest.mark.parametrize(
    "snippet",
    [
        "\ndef helper[body]():\n    pass\n",
        "\nclass Helper[url]:\n    pass\n",
        "\ndef helper[**client]():\n    pass\n",
        "\ndef helper[*response]():\n    pass\n",
    ],
)
def test_rejects_protected_pep_695_type_parameters(snippet: str):
    source = SIMULATION_PATH.read_text(encoding="utf-8") + snippet

    assert "unapproved protected type parameter" in _errors(source)


def test_rejects_nonprotected_pep_695_type_parameters_globally():
    source = SIMULATION_PATH.read_text(encoding="utf-8") + "\ndef helper[Item]():\n    pass\n"

    assert "forbidden type parameters" in _errors(source)
