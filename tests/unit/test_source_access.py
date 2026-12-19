"""E12-S124: read-only source access (/source/tree, /source/file, api_client tools).

Everything runs against a temporary directory tree on a minimal FastAPI app
that mounts only the source router: no database, no live API, no containers.
"""
from __future__ import annotations

import ast
import errno
import json
import os
import re
from pathlib import Path

import httpx
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from routers import source as source_router

REPO = Path(__file__).resolve().parents[2]
OUTSIDE_SECRET = "OUTSIDE-ROOT-CONTENT-MUST-NEVER-LEAK"
MEMORY_SECRET = "ARIA-MEMORIES-CONTENT-MUST-NEVER-LEAK"
DENIED_SECRET = "DENIED-FILE-CONTENT-MUST-NEVER-LEAK"

DENIED_FILES = [
    ".env", ".env.local", ".envrc", "server.pem", "tls.key", "ca.crt", "bundle.p12",
    "id_rsa", "id_ed25519.pub", "my_secret.txt", "client_secrets.json",
    "aws_credentials.json", "data.sqlite", "data.sqlite3", "cache.db",
    ".hidden_notes", "store.pfx", "trust.jks",
]
DENIED_DIRS = [".git", "__pycache__", "certs", "node_modules", "aria_memories", "operator"]


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A fake checkout plus a directory outside it; returns the checkout path."""
    repo = tmp_path / "repo"
    skills = repo / "aria_skills"
    _write(skills / "focus" / "__init__.py", "".join(f"line {n}\n" for n in range(1, 11)))
    _write(skills / "focus" / "skill.json", "{}\n")
    _write(skills / "big.py", "".join(f"x = {n}\n" for n in range(1, 1501)))
    (skills / "huge.txt").write_bytes(b"a" * (source_router.MAX_FILE_BYTES + 1))
    (skills / "blob.bin").write_bytes(b"\x89PNG\x00\x01\x02")
    (skills / "latin1.txt").write_bytes("caf\xe9\n".encode("latin-1"))
    for name in DENIED_FILES:
        _write(skills / name, DENIED_SECRET)
    for name in DENIED_DIRS:
        _write(skills / name / "inner.txt", DENIED_SECRET)
    _write(repo / "aria_engine" / "ok.py", "print('engine')\n")
    _write(repo / "aria_agents" / "base.py", "pass\n")
    _write(repo / "aria_models" / "models.yaml", "models: {}\n")
    _write(repo / "aria_mind" / "SOUL.md", "# soul\n")
    _write(repo / "aria_mind" / "aria_memories" / "memory" / "context.json", MEMORY_SECRET)
    _write(repo / "src" / "api" / "main.py", "app = None\n")
    _write(repo / "aria_memories" / "note.md", MEMORY_SECRET)
    _write(repo / "stacks" / "brain" / "docker-compose.yml", OUTSIDE_SECRET)
    _write(repo / "deploy" / "run.sh", OUTSIDE_SECRET)
    _write(repo / "scripts" / "backup.sh", OUTSIDE_SECRET)
    _write(repo / "tests" / "test_x.py", OUTSIDE_SECRET)
    _write(repo / "pyproject.toml", OUTSIDE_SECRET)
    _write(tmp_path / "outside" / "passwd", OUTSIDE_SECRET)

    os.symlink(tmp_path / "outside" / "passwd", skills / "escape_file")
    os.symlink(tmp_path / "outside", skills / "escape_dir")
    os.symlink("../../outside/passwd", skills / "escape_relative")
    os.symlink(repo / "aria_memories", skills / "to_memories")
    os.symlink(repo / "aria_engine", skills / "cross_root")
    os.symlink("focus/__init__.py", skills / "inner_link.py")
    os.symlink(".env", skills / "alias.txt")

    monkeypatch.setenv("ARIA_SOURCE_REPO_ROOT", str(repo))
    return repo


@pytest.fixture
def client(tree):
    app = FastAPI()
    app.include_router(source_router.router)
    with TestClient(app) as test_client:
        yield test_client


def _file(client, path, **params):
    return client.get("/source/file", params={"path": path, **params})


def _tree(client, path=""):
    return client.get("/source/tree", params={"path": path})


def _assert_refused(response, statuses, tree):
    assert response.status_code in statuses, response.text
    for forbidden in (OUTSIDE_SECRET, MEMORY_SECRET, DENIED_SECRET, str(tree.parent)):
        assert forbidden not in response.text


# ── Listing ──────────────────────────────────────────────────────────────────

def test_root_listing_is_exactly_the_allowlist(client):
    body = _tree(client).json()
    assert [entry["path"] for entry in body["entries"]] == [
        "aria_skills", "aria_engine", "aria_agents", "aria_models", "aria_mind", "src/api",
    ]
    assert _tree(client, "src").json()["entries"] == [{"name": "api", "type": "dir", "path": "src/api"}]


def test_tree_lists_one_level_with_types_sizes_and_hides_denied_names(client):
    body = _tree(client, "aria_skills").json()
    by_name = {entry["name"]: entry for entry in body["entries"]}
    assert by_name["focus"] == {"name": "focus", "type": "dir", "path": "aria_skills/focus"}
    assert by_name["big.py"]["type"] == "file" and by_name["big.py"]["size"] > 0
    assert by_name["escape_file"]["type"] == "symlink" and "size" not in by_name["escape_file"]
    assert "__init__.py" not in by_name  # non-recursive
    assert not set(by_name) & set(DENIED_FILES + DENIED_DIRS)
    assert body["hidden"] == len(DENIED_FILES) + len(DENIED_DIRS)
    assert body["truncated"] is False

    nested = _tree(client, "aria_skills/focus").json()
    assert [entry["path"] for entry in nested["entries"]] == [
        "aria_skills/focus/__init__.py", "aria_skills/focus/skill.json",
    ]


def test_tree_is_capped(client, tree):
    for index in range(source_router.MAX_TREE_ENTRIES + 20):
        (tree / "aria_engine" / f"m{index:04d}.py").write_text("")
    body = _tree(client, "aria_engine").json()
    assert body["count"] == len(body["entries"]) == source_router.MAX_TREE_ENTRIES
    assert body["truncated"] is True


def test_tree_on_a_file_and_file_on_a_directory_say_which_tool_to_use(client):
    response = _tree(client, "aria_skills/big.py")
    assert response.status_code == 400 and "read_source" in response.json()["detail"]
    for path in ("aria_skills/focus", "aria_skills"):
        response = _file(client, path)
        assert response.status_code == 400 and "list_source" in response.json()["detail"]


# ── Reading ──────────────────────────────────────────────────────────────────

def test_file_returns_numbered_lines_and_range_metadata(client):
    body = _file(client, "aria_skills/focus/__init__.py", start_line=3, max_lines=4).json()
    assert body["content"] == "3\tline 3\n4\tline 4\n5\tline 5\n6\tline 6"
    assert (body["total_lines"], body["start_line"], body["end_line"], body["returned_lines"]) == (10, 3, 6, 4)
    assert body["truncated"] is True and body["next_start_line"] == 7

    tail = _file(client, "aria_skills/focus/__init__.py", start_line=7).json()
    assert tail["end_line"] == 10 and tail["truncated"] is False and tail["next_start_line"] is None


def test_file_defaults_and_max_lines_cap(client):
    default = _file(client, "aria_skills/big.py").json()
    assert default["returned_lines"] == source_router.DEFAULT_MAX_LINES == 400
    capped = _file(client, "aria_skills/big.py", max_lines=100000).json()
    assert capped["returned_lines"] == source_router.MAX_LINES_CAP == 800
    assert capped["total_lines"] == 1500 and capped["next_start_line"] == 801


def test_file_handles_crlf_missing_final_newline_and_empty_files(client, tree):
    (tree / "aria_engine" / "crlf.py").write_bytes(b"a = 1\r\nb = 2")
    (tree / "aria_engine" / "empty.py").write_bytes(b"")
    body = _file(client, "aria_engine/crlf.py").json()
    assert body["content"] == "1\ta = 1\n2\tb = 2" and body["total_lines"] == 2
    empty = _file(client, "aria_engine/empty.py").json()
    assert (empty["total_lines"], empty["returned_lines"], empty["content"]) == (0, 0, "")


def test_file_output_is_bounded_for_long_lines(client, tree, monkeypatch):
    (tree / "aria_engine" / "wide.py").write_text(("y" * 5000 + "\n") * 50)
    body = _file(client, "aria_engine/wide.py").json()
    first = body["content"].split("\n")[0]
    assert len(first) < source_router.MAX_LINE_CHARS + 60 and "line truncated: 5000 chars" in first

    monkeypatch.setattr(source_router, "MAX_CONTENT_CHARS", 5000)
    body = _file(client, "aria_engine/wide.py").json()
    assert len(body["content"]) <= 5000
    assert body["truncated"] is True and body["next_start_line"] == body["end_line"] + 1


@pytest.mark.parametrize("params, fragment", [
    ({"start_line": 0}, "start_line must be 1 or greater"),
    ({"start_line": 11}, "total_lines=10"),
    ({"max_lines": 0}, "max_lines must be between 1 and 800"),
])
def test_file_rejects_bad_ranges_with_guidance(client, params, fragment):
    response = _file(client, "aria_skills/focus/__init__.py", **params)
    assert response.status_code == 400 and fragment in response.json()["detail"]


def test_file_refuses_oversized_binary_and_non_utf8(client, tree):
    assert _file(client, "aria_skills/huge.txt").status_code == 413
    assert _file(client, "aria_skills/blob.bin").status_code == 415
    assert _file(client, "aria_skills/latin1.txt").status_code == 415


def test_missing_path_tells_her_to_list_the_parent(client, tree):
    response = _file(client, "aria_skills/focus/nope.py")
    assert response.status_code == 404
    assert "call list_source with path='aria_skills/focus'" in response.json()["detail"]
    _assert_refused(response, {404}, tree)
    assert _tree(client, "aria_skills/nope").status_code == 404
    assert _file(client, "aria_skills/big.py/child").status_code == 404
    assert _file(client, "").status_code == 400


# ── Path syntax: traversal, absolute paths, NUL bytes ────────────────────────

@pytest.mark.parametrize("path", [
    "..", "../outside/passwd", "aria_skills/..", "aria_skills/../../outside/passwd",
    "aria_skills/focus/../../aria_memories/note.md", "aria_skills/focus/../big.py",
    "aria_skills/./../aria_memories/note.md", "aria_skills//../stacks/brain/docker-compose.yml",
    "aria_skills\\..\\..\\outside\\passwd", "aria_skills/..\\..\\outside/passwd",
    "aria_skills/%2e%2e/%2e%2e/outside/passwd", "aria_skills/..%2f..%2foutside%2fpasswd",
    "aria_skills/‥/big.py", "aria_skills/．．/big.py",
])
def test_traversal_is_rejected(client, tree, path):
    _assert_refused(_file(client, path), {400}, tree)
    _assert_refused(_tree(client, path), {400}, tree)


def test_url_encoded_traversal_is_rejected(client, tree):
    for query in ("path=aria_skills/%2e%2e/%2e%2e/outside/passwd", "path=aria_skills%2F..%2F..%2Foutside%2Fpasswd"):
        _assert_refused(client.get(f"/source/file?{query}"), {400}, tree)
        _assert_refused(client.get(f"/source/tree?{query}"), {400}, tree)


def test_absolute_and_home_paths_are_rejected(client, tree):
    real_file = tree / "aria_skills" / "big.py"
    for path in ("/etc/passwd", "/", str(real_file), str(tree / "aria_skills"), "//etc/passwd",
                 "~/.ssh/id_rsa", "~root/.bashrc"):
        _assert_refused(_file(client, path), {400}, tree)
        _assert_refused(_tree(client, path), {400}, tree)


def test_nul_and_control_bytes_are_rejected(client, tree):
    for query in ("path=aria_skills/big.py%00", "path=aria_skills/.env%00.py",
                  "path=aria_skills/big.py%0a", "path=%00"):
        _assert_refused(client.get(f"/source/file?{query}"), {400}, tree)
        _assert_refused(client.get(f"/source/tree?{query}"), {400}, tree)
    with pytest.raises(Exception) as excinfo:
        source_router._split_logical("aria_skills/big.py\x00.png")
    assert excinfo.value.status_code == 400 and "NUL" in excinfo.value.detail


def test_overlong_path_is_rejected(client):
    assert _file(client, "aria_skills/" + "a" * 600).status_code == 400


# ── Allowlist ────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("path", [
    "aria_memories", "aria_memories/note.md", "stacks", "stacks/brain/docker-compose.yml",
    "deploy/run.sh", "scripts/backup.sh", "tests/test_x.py", "pyproject.toml", ".env",
    "aria_souvenirs", "src/web", "src/database", "ARIA_SKILLS/big.py", "aria_skills_extra/x.py",
])
def test_anything_outside_the_allowlist_is_refused(client, tree, path):
    response = _file(client, path)
    _assert_refused(response, {403}, tree)
    assert "Readable roots: aria_skills, aria_engine, aria_agents, aria_models, aria_mind, src/api" in response.json()["detail"]
    _assert_refused(_tree(client, path), {403}, tree)


def test_nested_aria_memories_inside_aria_mind_is_not_exposed(client, tree):
    _assert_refused(_file(client, "aria_mind/aria_memories/memory/context.json"), {403}, tree)
    _assert_refused(_tree(client, "aria_mind/aria_memories"), {403}, tree)
    assert "aria_memories" not in {entry["name"] for entry in _tree(client, "aria_mind").json()["entries"]}


def test_the_operators_folder_is_not_exposed(client, tree, monkeypatch):
    from aria_engine.config import EngineConfig

    for name in ("NOTICE.md", "NOTICE.example.md", "archive/2026-12-18_1405.md", "refused.md"):
        _write(tree / "aria_mind" / "operator" / name, DENIED_SECRET)
    os.symlink("operator/NOTICE.md", tree / "aria_mind" / "CURRENT.md")
    os.symlink("operator", tree / "aria_mind" / "notes")

    for path in ("NOTICE.md", "NOTICE.example.md", "archive/2026-12-18_1405.md", "refused.md", "absent.md"):
        _assert_refused(_file(client, f"aria_mind/operator/{path}"), {403}, tree)
    for path in ("aria_mind/operator", "aria_mind/operator/archive", "aria_mind/Operator", "aria_mind/notes"):
        _assert_refused(_tree(client, path), {403}, tree)
    for path in ("aria_mind/CURRENT.md", "aria_mind/notes/NOTICE.md", "aria_mind/OPERATOR/NOTICE.md"):
        _assert_refused(_file(client, path), {403}, tree)
    listed = _tree(client, "aria_mind").json()
    assert "operator" not in {entry["name"] for entry in listed["entries"]} and listed["hidden"] >= 1
    assert _file(client, "aria_mind/SOUL.md").status_code == 200  # the rest of the root is read as before

    # The folder that is refused is the one the notice lies in by default.
    monkeypatch.delenv("ARIA_OPERATOR_NOTICE_PATH", raising=False)
    notice = Path(EngineConfig().operator_notice_path)
    assert notice.parent.name in source_router.DENY_DIR_NAMES and notice.parent.parent.name == "aria_mind"


# ── Deny by name ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name", DENIED_FILES + [
    ".ENV", "Server.PEM", "TLS.KEY", "ID_RSA", "MySecretStuff.py", "Credentials.yaml", "CACHE.DB",
])
def test_denied_file_names_are_refused(client, tree, name):
    _assert_refused(_file(client, f"aria_skills/{name}"), {403}, tree)


@pytest.mark.parametrize("name", DENIED_DIRS + ["CERTS", "Node_Modules", "my_secrets", ".ssh"])
def test_denied_directory_names_are_refused_at_any_depth(client, tree, name):
    _assert_refused(_tree(client, f"aria_skills/{name}"), {403}, tree)
    _assert_refused(_file(client, f"aria_skills/{name}/inner.txt"), {403}, tree)
    _assert_refused(_file(client, f"aria_skills/focus/{name}/deeper/inner.txt"), {403}, tree)


def test_denied_names_answer_the_same_whether_or_not_the_file_exists(client):
    existing = _file(client, "aria_skills/.env")
    missing = _file(client, "aria_skills/focus/.env")
    assert existing.status_code == missing.status_code == 403
    assert existing.json()["detail"].replace("aria_skills/.env", "X") == \
        missing.json()["detail"].replace("aria_skills/focus/.env", "X")


@pytest.mark.parametrize("name", [
    "__init__.py", "skill.json", "identity.py", "tokenizer.py", "environment.py", "keys.py", "db.py",
    "SECURITY.md", "idle.py", "operator_notice.py", "operators.py",
])
def test_ordinary_source_names_are_not_denied(name):
    assert source_router._is_denied_name(name) is False


# ── Symlinks ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("path", [
    "aria_skills/escape_file", "aria_skills/escape_relative", "aria_skills/escape_dir/passwd",
    "aria_skills/to_memories/note.md", "aria_skills/cross_root/ok.py", "aria_skills/alias.txt",
])
def test_symlinks_leaving_the_root_or_reaching_a_denied_file_are_refused(client, tree, path):
    _assert_refused(_file(client, path), {403}, tree)


@pytest.mark.parametrize("path", ["aria_skills/escape_dir", "aria_skills/to_memories", "aria_skills/cross_root"])
def test_symlinked_directories_leaving_the_root_cannot_be_listed(client, tree, path):
    _assert_refused(_tree(client, path), {403}, tree)


def test_symlink_staying_inside_the_root_is_readable(client):
    body = _file(client, "aria_skills/inner_link.py", max_lines=1).json()
    assert body["content"] == "1\tline 1" and body["path"] == "aria_skills/inner_link.py"


def test_open_never_follows_a_symlink_even_if_the_check_is_bypassed(tree):
    """A path swapped for a symlink after _resolve() must still fail closed."""
    root = os.path.realpath(tree / "aria_skills")
    for parts, want_dir in (
        (["escape_file"], False), (["escape_dir", "passwd"], False),
        (["escape_dir"], True), (["inner_link.py"], False),
    ):
        with pytest.raises(OSError) as excinfo:
            os.close(source_router._open_beneath(root, parts, want_dir=want_dir))
        assert excinfo.value.errno in (errno.ELOOP, errno.ENOTDIR, errno.EMLINK)
    for parts in (["..", "outside", "passwd"], ["focus", "..", "..", "aria_memories", "note.md"],
                  ["focus/../../aria_memories/note.md"], ["."]):
        with pytest.raises(PermissionError):
            os.close(source_router._open_beneath(root, parts, want_dir=False))


def test_special_files_are_refused_without_blocking(client, tree):
    os.mkfifo(tree / "aria_skills" / "pipe")
    _assert_refused(_file(client, "aria_skills/pipe"), {403}, tree)
    assert "pipe" not in {entry["name"] for entry in _tree(client, "aria_skills").json()["entries"]}


# ── Secret-shaped content ────────────────────────────────────────────────────

def test_secret_shaped_values_are_redacted_and_private_keys_refused(client, tree):
    token = "sk-" + "A1b2C3d4" * 5
    _write(tree / "aria_engine" / "leaky.py", f"API = '{token}'\nprint('ok')\n")
    body = _file(client, "aria_engine/leaky.py").json()
    assert token not in json.dumps(body)
    assert body["content"] == "1\tAPI = '[REDACTED]'\n2\tprint('ok')" and body["redacted_lines"] == 1

    body_line = "MIIEvQIBADANBgkqhkiG9w0BAQEFAASCBKcwggSjAgEAAoIBAQC7VJTUt9Us8cKj"
    pem = f"-----BEGIN RSA PRIVATE KEY-----\n{body_line}\n-----END RSA PRIVATE KEY-----\n"
    _write(tree / "aria_engine" / "notes.txt", pem)
    _write(tree / "aria_engine" / "inline.py", "KEY = " + repr(pem) + "\n")
    for path in ("aria_engine/notes.txt", "aria_engine/inline.py"):
        response = _file(client, path)
        assert response.status_code == 403 and body_line not in response.text

    # A file that only names the marker (a detector, this router itself) stays readable.
    _write(tree / "aria_engine" / "detector.py", "PATTERN = r'-----BEGIN RSA PRIVATE KEY-----'\n")
    assert _file(client, "aria_engine/detector.py").json()["redacted_lines"] == 0
    own_source = Path(source_router.__file__).read_text(encoding="utf-8")
    assert not source_router._PRIVATE_KEY_RE.search(own_source)
    assert all(source_router._redact(line) == (line, False) for line in own_source.split("\n"))


# ── Read-only surface and authentication ─────────────────────────────────────

def test_only_get_is_routed(client):
    routes = {route.path: route.methods for route in source_router.router.routes}
    assert routes == {"/source/tree": {"GET"}, "/source/file": {"GET"}}
    for method in ("post", "put", "patch", "delete"):
        for url in ("/source/tree?path=aria_skills", "/source/file?path=aria_skills/big.py"):
            assert getattr(client, method)(url).status_code == 405


def test_router_module_cannot_write_delete_or_execute():
    module = ast.parse(Path(source_router.__file__).read_text(encoding="utf-8"))
    imported = {alias.name for node in ast.walk(module) if isinstance(node, (ast.Import, ast.ImportFrom))
                for alias in node.names}
    assert not imported & {"subprocess", "shutil", "tempfile", "importlib", "pickle", "socket"}

    # The whole os surface the module touches, pinned.
    os_names = {ast.unparse(node) for node in ast.walk(module) if isinstance(node, ast.Attribute)}
    assert {name for name in os_names if re.fullmatch(r"os(\.\w+)+", name)} == {
        "os.open", "os.close", "os.read", "os.fstat", "os.scandir", "os.sep",
        "os.environ", "os.environ.get",
        "os.path", "os.path.realpath", "os.path.isdir", "os.path.join", "os.path.relpath",
        "os.O_RDONLY", "os.O_DIRECTORY", "os.O_NOFOLLOW", "os.O_NONBLOCK",
    }
    called = {ast.unparse(node.func) for node in ast.walk(module) if isinstance(node, ast.Call)}
    assert not {name.rsplit(".", 1)[-1] for name in called} & {
        "write", "write_text", "write_bytes", "read_text", "read_bytes", "unlink", "remove", "rmdir",
        "rmtree", "rename", "replace", "mkdir", "makedirs", "chmod", "chown", "truncate", "symlink",
        "link", "touch", "system", "popen", "exec", "eval", "__import__", "fdopen",
    }
    assert "open" not in called  # no builtin open(); os.open with read-only flags is the only way in


def test_endpoints_sit_behind_the_api_key(tree, monkeypatch):
    import auth

    monkeypatch.setattr(auth, "ARIA_API_KEY", "unit-test-key")
    app = FastAPI()
    app.include_router(source_router.router, dependencies=[Depends(auth.require_api_key)])
    with TestClient(app) as test_client:
        for url in ("/source/tree?path=aria_skills", "/source/file?path=aria_skills/big.py"):
            assert test_client.get(url).status_code == 401
            assert test_client.get(url, headers={"X-API-Key": "wrong"}).status_code == 401
            assert test_client.get(url, headers={"X-API-Key": "unit-test-key"}).status_code == 200


def test_main_registers_the_router_with_the_api_key_dependency():
    module = ast.parse((REPO / "src" / "api" / "main.py").read_text(encoding="utf-8"))
    registrations = [
        node for node in ast.walk(module)
        if isinstance(node, ast.Call) and getattr(node.func, "attr", "") == "include_router"
        and node.args and getattr(node.args[0], "id", "") == "source_code_router"
    ]
    assert len(registrations) == 1
    keywords = {keyword.arg: getattr(keyword.value, "id", None) for keyword in registrations[0].keywords}
    assert keywords == {"dependencies": "_api_deps"}


# ── Root resolution ──────────────────────────────────────────────────────────

def test_roots_fall_back_to_the_checkout_and_env_only_moves_the_base(tmp_path, monkeypatch):
    monkeypatch.delenv("ARIA_SOURCE_REPO_ROOT", raising=False)
    roots = source_router._source_roots()
    assert roots["src/api"] == os.path.realpath(REPO / "src" / "api")
    if not os.path.isdir("/aria_skills"):
        assert roots["aria_skills"] == os.path.realpath(REPO / "aria_skills")

    (tmp_path / "aria_engine").mkdir()
    monkeypatch.setenv("ARIA_SOURCE_REPO_ROOT", str(tmp_path))
    assert source_router._source_roots() == {"aria_engine": os.path.realpath(tmp_path / "aria_engine")}
    monkeypatch.setenv("ARIA_SOURCE_REPO_ROOT", "/")
    assert all(os.path.basename(real) in {"aria_skills", "aria_engine", "aria_agents", "aria_models",
                                          "aria_mind", "api"} for real in source_router._source_roots().values())


def test_unavailable_root_is_reported(client, tree):
    (tree / "aria_agents" / "base.py").unlink()
    (tree / "aria_agents").rmdir()
    response = _file(client, "aria_agents/base.py")
    assert response.status_code == 404 and "not available in this deployment" in response.json()["detail"]
    assert "aria_agents" not in [entry["path"] for entry in _tree(client).json()["entries"]]


# ── api_client methods and tool declarations ─────────────────────────────────

@pytest.fixture
def api_client(tree):
    """AriaAPIClient wired to the minimal app in-process (no network)."""
    from aria_skills.api_client import AriaAPIClient
    from aria_skills.base import SkillConfig

    app = FastAPI()
    app.include_router(source_router.router, prefix="/api")
    skill = AriaAPIClient(SkillConfig(name="api_client", config={"max_retries": 1}))
    skill._client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://aria-api/api")
    return skill


@pytest.mark.asyncio
async def test_api_client_list_and_read_source(api_client):
    roots = await api_client.list_source()
    assert roots.success and len(roots.data["entries"]) == 6
    listing = await api_client.list_source("aria_skills/focus")
    assert listing.success and listing.data["entries"][0]["path"] == "aria_skills/focus/__init__.py"

    result = await api_client.read_source("aria_skills/focus/__init__.py", start_line="2", max_lines=2)
    assert result.success and result.data["content"] == "2\tline 2\n3\tline 3"


@pytest.mark.asyncio
async def test_api_client_errors_say_what_to_do_next(api_client):
    missing = await api_client.read_source("aria_skills/focus/guessed.py")
    assert not missing.success and "call list_source with path='aria_skills/focus'" in missing.error

    denied = await api_client.read_source("aria_skills/.env")
    assert not denied.success and "do not retry" in denied.error and DENIED_SECRET not in denied.error

    outside = await api_client.list_source("aria_memories")
    assert not outside.success and "list_artifacts" in outside.error

    bad = await api_client.read_source("aria_skills/big.py", start_line="abc")
    assert not bad.success and "must be integers" in bad.error

    api_client._client = None
    down = await api_client.read_source("aria_skills/big.py")
    assert not down.success and "do not guess file contents" in down.error


@pytest.mark.asyncio
async def test_api_client_explains_an_api_that_predates_the_route(api_client):
    api_client._client = httpx.AsyncClient(
        transport=httpx.ASGITransport(app=FastAPI()), base_url="http://aria-api/api",
    )
    result = await api_client.read_source("aria_skills/big.py")
    assert not result.success and "needs an operator restart" in result.error
    assert "says nothing about whether the file exists" in result.error


def test_tools_are_declared_bound_and_not_consent_gated():
    from aria_engine.tool_registry import ToolRegistry

    registry = ToolRegistry()
    registry.discover_from_manifests(REPO / "aria_skills")
    for name, required in (("api_client__list_source", []), ("api_client__read_source", ["path"])):
        tool = registry._tools[name]
        assert callable(tool._handler)
        assert tool.parameters.get("required", []) == required
        assert "Read-only" in tool.description and "aria_skills/focus" in tool.description
        assert ToolRegistry._is_high_impact(name) == (False, "safe")
    assert set(registry._tools["api_client__read_source"].parameters["properties"]) == {
        "path", "start_line", "max_lines",
    }
