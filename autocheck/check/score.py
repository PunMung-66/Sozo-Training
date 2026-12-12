"""
Turn DSG answers into scores. Runs automatically at the end of `python -m autocheck check <run>`.

Reads:  <run>/answers.json, <run>/config.yaml (style for in/off-style; score_by for extra groups,
        e.g. verdict and model for the pilot), core/vocab.py.
Writes: <run>/scores.json.

Scoring (DSG): every question is worth the same. "yes" = 1; "no", unclear and skipped
(parent was "no") = 0.
  image score   = share of that image's questions answered yes
  prompt score  = average image score over its seeds
  best of seeds = best image score of a prompt (the web app shows 3 variations; users pick one)
  group scores  = share of yes over all questions in the group (e.g. all "color" questions)
  style groups  (with --style) = style_common: prompts written for this style; in_style / off_style:
                  color and material questions whose word is / is not common in the style

Writes <run>/scores.json and prints a summary.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

from autocheck.core.vocab import STYLE_COMMON

DEFAULT_IMAGE_GROUPS = ["furniture", "length", "format", "case"]


def _pct(yes: int, total: int) -> float:
    return round(100 * yes / total, 1) if total else 0.0


def style_group(meta: dict, style: str, answer: dict | None = None) -> str | None:
    """Which style group a question belongs to, for a run of `style`:
    style_common  prompt written for this style (all its questions)
    in_style      color/material question whose word is common in this style (e.g. "light wood" for japandi)
    off_style     color/material question whose word is not common in this style (e.g. "gold" for japandi)
    None          prompt written for another style, or a furniture/part question of a shared prompt
    """
    if meta.get("style") not in (None, "all"):
        return "style_common" if meta["style"] == style else None
    if style not in STYLE_COMMON or answer is None or answer.get("type") not in ("color", "material"):
        return None
    colors, materials = STYLE_COMMON[style]
    common = colors if answer["type"] == "color" else materials
    return "in_style" if answer.get("value") in common else "off_style"


def score(data: dict, style: str | None = None, image_groups: list[str] | None = None) -> dict:
    image_groups = image_groups or DEFAULT_IMAGE_GROUPS
    images = data["images"]
    per_image, per_prompt = {}, defaultdict(list)
    groups: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    unclear = skipped = total_q = total_yes = 0

    for image_id, rec in images.items():
        answers = rec["answers"]
        meta = dict(rec.get("meta", {}))
        yes = sum(a["answer"] is True for a in answers)
        per_image[image_id] = {"prompt_id": rec["prompt_id"], "score": _pct(yes, len(answers)),
                               "yes": yes, "questions": len(answers)}
        per_prompt[rec.get("prompt_group", rec["prompt_id"])].append(yes / len(answers) if answers else 0.0)
        total_q += len(answers)
        total_yes += yes
        for a in answers:
            hit = 1 if a["answer"] is True else 0
            unclear += a["answer"] is None and not a.get("skipped")
            skipped += bool(a.get("skipped"))
            keys = {"question_type": a["type"]}
            if a.get("part"):
                keys["part"] = f"{meta.get('furniture', '?')} {a['part']}"
            for field in image_groups:
                if field in meta:
                    keys[field] = str(meta[field])
            if style:
                sg = style_group(meta, style, a)
                if sg:
                    keys["style_group"] = sg
            for field, value in keys.items():
                groups[field][value][0] += hit
                groups[field][value][1] += 1

    prompts = {pid: {"score": round(100 * sum(v) / len(v), 1), "best": round(100 * max(v), 1),
                     "images": len(v)} for pid, v in per_prompt.items()}
    n_prompts = len(prompts)
    return {
        "overall": {
            "questions_yes": _pct(total_yes, total_q),
            "mean_image_score": round(sum(i["score"] for i in per_image.values()) / len(per_image), 1) if per_image else 0.0,
            "mean_best_of_seeds": round(sum(p["best"] for p in prompts.values()) / n_prompts, 1) if n_prompts else 0.0,
            "prompts_fully_correct_in_some_seed": _pct(sum(p["best"] == 100.0 for p in prompts.values()), n_prompts),
            "images": len(per_image), "prompts": n_prompts, "questions": total_q,
            "unclear_answers": unclear, "skipped_questions": skipped,
        },
        "groups": {f: {k: {"yes": _pct(y, t), "n": t} for k, (y, t) in sorted(vals.items())}
                   for f, vals in groups.items()},
        "prompts": prompts,
        "images": per_image,
        "style": style,
    }


def print_summary(s: dict) -> None:
    o = s["overall"]
    print(f"Images {o['images']}  prompts {o['prompts']}  questions {o['questions']}")
    print(f"  questions answered yes : {o['questions_yes']}%")
    print(f"  mean image score       : {o['mean_image_score']}%")
    print(f"  mean best of seeds     : {o['mean_best_of_seeds']}%")
    print(f"  prompts fully correct in at least one seed: {o['prompts_fully_correct_in_some_seed']}%")
    if o["unclear_answers"]:
        print(f"  WARNING: {o['unclear_answers']} answers were not yes/no (counted as no); see 'raw' in answers.json")
    for field, vals in s["groups"].items():
        print(f"\nby {field}:")
        for k, v in vals.items():
            print(f"  {k:<28} {v['yes']:>5}%   (n={v['n']})")


def score_run(paths, log=print) -> dict:
    """Score a run folder using its config.yaml (style, score_by) and write scores.json."""
    from autocheck.core.paths import read_run_config

    if not paths.answers.exists():
        raise SystemExit(f"{paths.answers} not found. Run `python -m autocheck check <run>` first.")
    rc = read_run_config(paths)
    result = score(json.load(open(paths.answers)), rc.get("style"), DEFAULT_IMAGE_GROUPS + rc.get("score_by", []))
    paths.scores.write_text(json.dumps(result, indent=2) + "\n")
    o = result["overall"]
    log(f"Score: {o['questions_yes']}% of questions answered yes ({o['images']} images) -> {paths.scores}")
    return result


def main(argv=None) -> int:
    """Low-level form for any folder with answers.json (normally `check` scores automatically)."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("run_dir", help="folder that contains answers.json")
    ap.add_argument("--style", help="style of this run (japandi | industrial | glam) for in/off-style groups")
    ap.add_argument("--by", nargs="*", default=[], help="extra meta fields to group by, e.g. verdict model")
    args = ap.parse_args(argv)

    path = Path(args.run_dir) / "answers.json"
    if not path.exists():
        print(f"{path} not found.")
        return 1
    result = score(json.load(open(path)), args.style, DEFAULT_IMAGE_GROUPS + args.by)
    (Path(args.run_dir) / "scores.json").write_text(json.dumps(result, indent=2) + "\n")
    print_summary(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
