"""Run name -> every path of that run, so commands only need the run name.

    outputs/autocheck/<run>/            (or <run>_holdout/)
    ├── config.yaml     what this run is: which questions file, style, settings   (pilot / generate)
    ├── images/         full generated images                                   (generate)
    ├── images.json     list of images to check: path, bbox, prompt_id, meta    (pilot / generate)
    ├── run_info.json   adapter hash, git commit, timing                        (generate)
    ├── answers.json    Qwen's answers                                          (check)
    ├── crops/          what Qwen saw                                           (check)
    ├── scores.json     scores                                                  (check)
    └── review.html     review page                                             (report)
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from autocheck.core.config import load_config, load_yaml

RUNS_DIR = Path("autocheck/configs/runs")
PILOT = "pilot"


@dataclass(frozen=True)
class RunPaths:
    root: Path

    @property
    def config(self) -> Path: return self.root / "config.yaml"
    @property
    def images_dir(self) -> Path: return self.root / "images"
    @property
    def images_json(self) -> Path: return self.root / "images.json"
    @property
    def run_info(self) -> Path: return self.root / "run_info.json"
    @property
    def answers(self) -> Path: return self.root / "answers.json"
    @property
    def crops(self) -> Path: return self.root / "crops"
    @property
    def scores(self) -> Path: return self.root / "scores.json"
    @property
    def review(self) -> Path: return self.root / "review.html"
    @property
    def agreement(self) -> Path: return self.root / "qwen_agreement.json"


def outputs_root(cfg: dict | None = None) -> Path:
    cfg = cfg or load_config()
    return Path(cfg.get("outputs_dir", "outputs/autocheck"))


def available_runs() -> list[str]:
    return sorted(p.stem for p in RUNS_DIR.glob("*.yaml"))


def run_file(name: str) -> Path:
    """configs/runs/<name>.yaml; a clear error lists the run files that exist."""
    path = RUNS_DIR / f"{name}.yaml"
    if not path.exists():
        runs = ", ".join(available_runs()) or "(none)"
        raise SystemExit(f"No run file {path}. Available runs: {runs}\n"
                         f"New run: copy a file in {RUNS_DIR}/ and change `name` and `adapter`.")
    return path


def run_paths(name: str, holdout: bool = False, cfg: dict | None = None) -> RunPaths:
    """A run name (japandi_run01, pilot) or a folder path that already contains images.json."""
    as_path = Path(name)
    if as_path.is_dir() and (as_path / "images.json").exists():
        return RunPaths(as_path)
    return RunPaths(outputs_root(cfg) / (f"{name}_holdout" if holdout else name))


def read_run_config(paths: RunPaths) -> dict:
    """The run folder's config.yaml (written by pilot / generate); {} for a hand-made folder."""
    return load_yaml(paths.config) if paths.config.exists() else {}
