"""Architecture compliance tests — no running services needed."""
import os
import re
import pytest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestNoForbiddenImports:
    """Skills must never import SQLAlchemy directly."""

    def test_skills_no_sqlalchemy(self):
        skills_dir = os.path.join(PROJECT_ROOT, "aria_skills")
        if not os.path.isdir(skills_dir):
            pytest.skip("aria_skills not found")
        violations = []
        for root, _, files in os.walk(skills_dir):
            for f in files:
                if not f.endswith(".py"):
                    continue
                path = os.path.join(root, f)
                with open(path, encoding="utf-8", errors="ignore") as fh:
                    content = fh.read()
                if re.search(r"^\s*(from|import)\s+sqlalchemy", content, re.MULTILINE):
                    violations.append(os.path.relpath(path, PROJECT_ROOT))
        assert not violations, f"Skills importing SQLAlchemy: {violations}"

    def test_agents_no_sqlalchemy(self):
        agents_dir = os.path.join(PROJECT_ROOT, "aria_agents")
        if not os.path.isdir(agents_dir):
            pytest.skip("aria_agents not found")
        violations = []
        for root, _, files in os.walk(agents_dir):
            for f in files:
                if not f.endswith(".py"):
                    continue
                path = os.path.join(root, f)
                with open(path, encoding="utf-8", errors="ignore") as fh:
                    content = fh.read()
                if re.search(r"^\s*(from|import)\s+sqlalchemy", content, re.MULTILINE):
                    violations.append(os.path.relpath(path, PROJECT_ROOT))
        assert not violations, f"Agents importing SQLAlchemy: {violations}"


class TestModelsYaml:
    """models.yaml must be the single source of truth."""

    def test_models_yaml_exists(self):
        path = os.path.join(PROJECT_ROOT, "aria_models", "models.yaml")
        assert os.path.isfile(path), "aria_models/models.yaml not found"

    def test_models_yaml_valid(self):
        import yaml
        path = os.path.join(PROJECT_ROOT, "aria_models", "models.yaml")
        if not os.path.isfile(path):
            pytest.skip("models.yaml not found")
        with open(path) as f:
            data = yaml.safe_load(f)
        assert isinstance(data, (dict, list)), "models.yaml is not valid YAML"


class TestCatalogIsCentralized:
    """Catalog IDs belong in models.yaml, not active agent/runtime configuration."""

    def test_active_config_and_docs_do_not_name_catalog_ids(self):
        from aria_models.loader import list_all_model_ids

        catalog_ids = set(list_all_model_ids())
        scan_roots = [
            "aria_agents",
            "aria_engine",
            "aria_mind",
            "aria_skills",
            "src/api",
            "src/web",
        ]
        allowed_suffixes = {
            "aria_models/models.yaml",
            "src/api/data/stack_components.json",
        }
        violations = []

        for root_name in scan_roots:
            base = os.path.join(PROJECT_ROOT, root_name)
            if not os.path.isdir(base):
                continue
            for root, dirs, files in os.walk(base):
                dirs[:] = [d for d in dirs if d not in {
                    "__pycache__", ".git", "node_modules", ".venv", "venv",
                    "aria_souvenirs",
                }]
                for name in files:
                    if not name.endswith((".py", ".md", ".html", ".js", ".json", ".yaml", ".yml")):
                        continue
                    path = os.path.join(root, name)
                    rel = os.path.relpath(path, PROJECT_ROOT).replace(os.sep, "/")
                    if rel in allowed_suffixes:
                        continue
                    try:
                        content = open(path, encoding="utf-8", errors="ignore").read()
                    except OSError:
                        continue
                    for model_id in catalog_ids:
                        if not model_id:
                            continue
                        patterns = [
                            rf"\blitellm/{re.escape(model_id)}\b",
                            rf"(?i)(?:model|fallback)\s*:\s*[\"']?{re.escape(model_id)}[\"']?",
                            rf"(?:model|fallback)\s*=\s*[\"']{re.escape(model_id)}[\"']",
                        ]
                        if any(re.search(pattern, content) for pattern in patterns):
                            violations.append(f"{rel}: {model_id}")

        assert not violations, "Active files hardcode model catalog IDs:\n" + "\n".join(violations)


class TestNoHardcodedSecrets:
    """No API keys or tokens hardcoded in source."""

    PATTERNS = [
        r'sk-[a-zA-Z0-9]{20,}',  # OpenAI-style keys
        r'xoxb-[0-9]{10,}',       # Slack tokens
    ]

    def test_no_secrets_in_source(self):
        source_dirs = ["aria_skills", "aria_engine", "aria_agents", "aria_mind", "src"]
        violations = []
        for d in source_dirs:
            base = os.path.join(PROJECT_ROOT, d)
            if not os.path.isdir(base):
                continue
            for root, _, files in os.walk(base):
                for f in files:
                    if not f.endswith(".py"):
                        continue
                    path = os.path.join(root, f)
                    with open(path, encoding="utf-8", errors="ignore") as fh:
                        content = fh.read()
                    for pat in self.PATTERNS:
                        if re.search(pat, content):
                            violations.append(os.path.relpath(path, PROJECT_ROOT))
                            break
        assert not violations, f"Hardcoded secrets found: {violations}"


class TestHostPortableProductionPaths:
    """Production scripts must derive host paths instead of naming this checkout."""

    def test_scripts_do_not_contain_najia_host_paths(self):
        scan_roots = ["scripts", "deploy"]
        violations = []
        for root_name in scan_roots:
            base = os.path.join(PROJECT_ROOT, root_name)
            for root, dirs, files in os.walk(base):
                dirs[:] = [d for d in dirs if d not in {"__pycache__"}]
                for name in files:
                    path = os.path.join(root, name)
                    if not name.endswith((".py", ".sh", ".ps1", ".service", ".timer", ".plist")):
                        continue
                    try:
                        content = open(path, encoding="utf-8", errors="ignore").read()
                    except OSError:
                        continue
                    if "/Users/najia" in content:
                        violations.append(os.path.relpath(path, PROJECT_ROOT))
        assert not violations, f"Host-specific Najia paths found: {violations}"

    def test_chat_model_provider_list_is_data_driven(self):
        path = os.path.join(PROJECT_ROOT, "src", "web", "templates", "engine_chat.html")
        content = open(path, encoding="utf-8", errors="ignore").read()
        assert "providerOrder = ['ollama'" not in content
        assert "Object.keys(groups)" in content

    def test_memory_cache_pipeline_is_config_driven(self):
        path = os.path.join(PROJECT_ROOT, "src", "web", "templates", "memory_cache.html")
        content = open(path, encoding="utf-8", errors="ignore").read()
        assert "text-embedding-3-small" not in content
        assert "http://litellm:4000" not in content
        assert "renderPipelineConfig(d)" in content

    def test_provider_balances_are_catalog_driven(self):
        path = os.path.join(PROJECT_ROOT, "src", "api", "routers", "providers.py")
        content = open(path, encoding="utf-8", errors="ignore").read()
        assert "moonshot_default" not in content
        assert "catalog_balance_entries" in content


class TestCriticalFilesExist:
    """Key files must exist in the repo."""

    REQUIRED = [
        "pyproject.toml",
        "Dockerfile",
        "src/api/main.py",
        "src/api/db/models.py",
        "src/api/deps.py",
        "src/web/app.py",
        "aria_engine/__init__.py",
        "aria_skills/__init__.py",
        "aria_agents/__init__.py",
        "aria_mind/__init__.py",
        "aria_models/models.yaml",
    ]

    @pytest.mark.parametrize("path", REQUIRED)
    def test_file_exists(self, path):
        full = os.path.join(PROJECT_ROOT, path)
        assert os.path.isfile(full), f"Missing critical file: {path}"
