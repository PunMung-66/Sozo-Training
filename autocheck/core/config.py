"""Load autocheck settings: configs/base.yaml (shared) + an optional run file (style, adapter)."""

from __future__ import annotations

from pathlib import Path

BASE_CONFIG = Path("autocheck/configs/base.yaml")


def load_yaml(path: str | Path) -> dict:
    try:
        import yaml
    except ImportError as exc:  # pragma: no cover - depends on the environment
        raise SystemExit("PyYAML is missing: pip install -r autocheck/requirements.txt") from exc
    with open(path) as f:
        return yaml.safe_load(f) or {}


def load_config(run_file: str | Path | None = None, base_file: str | Path = BASE_CONFIG) -> dict:
    """Return base settings, plus a `run` section when a run file is given."""
    if not Path(base_file).exists():
        raise SystemExit(f"{base_file} not found. Run commands from the Sozo-Training folder.")
    cfg = load_yaml(base_file)
    if run_file is not None:
        run = load_yaml(run_file)
        for key in ("name", "style", "adapter"):
            if key not in run:
                raise SystemExit(f"{run_file}: missing '{key}'")
        run.setdefault("lora_scale", 1.0)
        cfg["run"] = run
    return cfg
