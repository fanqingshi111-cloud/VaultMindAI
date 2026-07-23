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
