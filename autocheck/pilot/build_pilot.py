"""
Pilot, step 1: prepare the 27 round-1 model-comparison images as a run called "pilot", so they go
through `check` and `report` exactly like a real run. Use it through the main command:

    python -m autocheck pilot                      # images from ../../Result (Senior/Result)
    python -m autocheck check pilot
    python -m autocheck report pilot

Reads:  Senior/Result/{flux_1024p, sdxl_1024p, kandinsky_512p}/*.png (existing images, not regenerated),
        slurm/experiments/inputs/manifest_{1024p,512p}.json and their masks, autocheck/pilot/questions.json.
Writes: outputs/autocheck/pilot/images.json and outputs/autocheck/pilot/config.yaml.

Each image carries your round-1 verdict (Pass / Partial / Fail, Experiment_Pretrain doc, Criteria2,
Table 2). If DSG works, Pass images score clearly higher than Partial, and Partial higher than Fail.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

QUESTIONS = "autocheck/pilot/questions.json"
MODELS = {  # model -> (results subfolder, mask resolution)
    "flux": ("flux_1024p", "1024p"),
    "sdxl": ("sdxl_1024p", "1024p"),
    "kandinsky": ("kandinsky_512p", "512p"),
}
MANIFESTS = {"1024p": "slurm/experiments/inputs/manifest_1024p.json",
             "512p": "slurm/experiments/inputs/manifest_512p.json"}
FURNITURE = {1: "bed", 2: "bed", 3: "bed", 4: "bed", 5: "sofa", 6: "sofa", 7: "sofa", 8: "table", 9: "table"}

# Experiment_Pretrain doc, Criteria2, Table 2 (case -> flux, kandinsky, sdxl)
VERDICTS = {
    1: ("Pass", "Partial", "Partial"),
    2: ("Pass", "Fail", "Partial"),
    3: ("Fail", "Partial", "Fail"),
    4: ("Pass", "Pass", "Fail"),
    5: ("Partial", "Partial", "Partial"),
    6: ("Pass", "Partial", "Fail"),
    7: ("Pass", "Partial", "Fail"),
    8: ("Pass", "Fail", "Partial"),
    9: ("Partial", "Fail", "Partial"),
}
VERDICT_COLUMN = {"flux": 0, "kandinsky": 1, "sdxl": 2}


def build(results_dir: Path) -> list[dict]:
    questions = json.load(open(QUESTIONS))["questions"]
    manifests = {res: {job["id"]: job for job in json.load(open(path))} for res, path in MANIFESTS.items()}
    entries, missing = [], []
    for model, (folder, res) in MODELS.items():
        for case, job in sorted(manifests[res].items()):
            if f"case_{case}" not in questions:
                raise SystemExit(f"{QUESTIONS} has no questions for case_{case}")
            image = results_dir / folder / f"{case}_{job['level']}.png"
            if not image.exists():
                missing.append(str(image))
                continue
            entries.append({
                "image_id": f"{model}_{case}_{job['level']}",
                "image": str(image),
                "mask": job["mask"],
                "prompt_id": f"case_{case}",                  # questions are looked up by this, like a real run
                "prompt_group": f"case_{case}_{model}",       # one "prompt" per model in the scores
                "meta": {"model": model, "case": case, "level": job["level"], "furniture": FURNITURE[case],
                         "verdict": VERDICTS[case][VERDICT_COLUMN[model]], "prompt": job["prompt"]},
            })
    if missing:
        raise SystemExit("Images not found (is --results-dir right?):\n  " + "\n  ".join(missing))
    return entries


def write_pilot(results_dir: str = "../../Result", log=print):
    from autocheck.core.paths import PILOT, run_paths

    import yaml
    paths = run_paths(PILOT)
    entries = build(Path(results_dir))
    paths.root.mkdir(parents=True, exist_ok=True)
    paths.images_json.write_text(json.dumps(entries, indent=2) + "\n")
    paths.config.write_text(yaml.safe_dump({
        "kind": "pilot", "set": "pilot", "style": None, "questions": QUESTIONS,
        "score_by": ["verdict", "model"], "results_dir": str(results_dir),
    }, sort_keys=False))
    log(f"Wrote {paths.images_json} ({len(entries)} images) and {paths.config}")
    log("Next:  python -m autocheck check pilot --limit 3   (quick try)   then   python -m autocheck check pilot")
    return paths


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--results-dir", default="../../Result", help="folder with flux_1024p/, sdxl_1024p/, kandinsky_512p/")
    args = ap.parse_args(argv)
    write_pilot(args.results_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
