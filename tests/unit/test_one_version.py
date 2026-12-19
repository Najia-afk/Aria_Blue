"""U-8: the version is written once, in aria_engine/version.py, and everything else reads it."""
import importlib.util
import re
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "aria_engine" / "version.py"
PYPROJECT = ROOT / "pyproject.toml"
if not (SOURCE.is_file() and PYPROJECT.is_file() and (ROOT / "src" / "api" / "config.py").is_file()):
    pytest.skip("aria_engine/version.py, pyproject.toml and src/api are not all in this tree", allow_module_level=True)

# The places that held a version of their own: three values in seven strings, and aria_skills.
READERS = ["aria_engine/__init__.py", "aria_engine/tracing.py", "aria_engine/entrypoint.py", "aria_engine/metrics.py",
           "aria_mind/__init__.py", "aria_skills/__init__.py", "src/api/config.py"]
NUMBER = re.compile(r"""["']v?\d+\.\d+(?:\.\d+)?["']""")
# How hatchling's default version source finds the line (DEFAULT_PATTERN of hatchling/version/core.py).
HATCH = re.compile(r"""(?i)^(__version__|VERSION) *= *(['"])v?(?P<version>.+?)\2""", re.M)


def _written():
    return HATCH.search(SOURCE.read_text(encoding="utf-8")).group("version")


def _loaded(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("name", READERS)
def test_a_reader_names_the_version_and_writes_none_of_its_own(name):
    lines = [line for line in (ROOT / name).read_text(encoding="utf-8").splitlines() if "version" in line.lower()]
    assert any("__version__" in line for line in lines), f"{name} no longer reads aria_engine/version.py"
    assert [line.strip() for line in lines if NUMBER.search(line)] == []


def test_the_engine_and_the_api_answer_with_the_written_version():
    import aria_engine

    assert re.fullmatch(r"\d+\.\d+\.\d+", _written())
    assert aria_engine.__version__ == _written()
    assert _loaded("api_config_of_the_version_test", ROOT / "src" / "api" / "config.py").API_VERSION == _written()


def test_the_package_metadata_reads_the_same_line_at_build_time():
    project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    assert "version" not in project["project"] and project["project"]["dynamic"] == ["version"]
    assert project["build-system"]["build-backend"] == "hatchling.build"
    assert ROOT / project["tool"]["hatch"]["version"]["path"] == SOURCE
    assert len(HATCH.findall(SOURCE.read_text(encoding="utf-8"))) == 1
