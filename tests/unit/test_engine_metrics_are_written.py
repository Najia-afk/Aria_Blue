"""S-248: the engine defines the Prometheus series it writes, and no other."""
import re
from pathlib import Path

ENGINE = Path(__file__).resolve().parents[2] / "aria_engine"


def test_every_series_is_written_somewhere_and_every_write_has_its_series():
    from aria_engine.metrics import METRICS

    source = "".join(file.read_text(encoding="utf-8") for file in ENGINE.glob("*.py") if file.name != "metrics.py")
    assert set(re.findall(r"\bMETRICS\.(\w+)", source)) == set(vars(METRICS))
    assert not (ENGINE / "tracing.py").exists() and "tracing" not in (ENGINE / "entrypoint.py").read_text(encoding="utf-8")
