import importlib.util
from pathlib import Path


SOURCE = Path(__file__).resolve().parents[2] / "stacks" / "sandbox" / "server.py"


def _load_server_module():
    spec = importlib.util.spec_from_file_location("sandbox_server", SOURCE)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_keyed_sandbox_code_is_detected():
    module = _load_server_module()
    assert module.contains_key_reference("headers={'Authorization': 'Bearer secret'}")
    assert module.contains_key_reference('api_key = "sk-live-secret"')
    assert module.contains_key_reference("import os; os.environ['OPEN_ROUTER_KEY']")
    assert not module.contains_key_reference("print('public data')")
