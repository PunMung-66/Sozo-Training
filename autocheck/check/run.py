"""
Step 2 of a run: the DSG check. Use it through the main command:

    python -m autocheck check japandi_run01          # asks Qwen, then writes scores.json
    python -m autocheck check pilot --limit 3        # quick try on 3 images

Reads:  <run>/images.json, <run>/config.yaml (which questions file), that questions file
        (data/questions.json, data/holdout_questions.json or pilot/questions.json), the full images,
        configs/base.yaml (dsg section), Qwen through Ollama.
Writes: <run>/answers.json, <run>/crops/ (copies of what Qwen saw; the full images are never changed),
        then <run>/scores.json via check/score.py.

`images.json` lists what to check (`generate` or `pilot` writes it):

    [{"image_id": "ns_m1_s42",
      "image": "outputs/autocheck/japandi_run01/images/ns_m1_s42.png",
      "prompt_id": "ns_m1",
      "bbox": [310, 420, 640, 810],          # or "mask": "path/to/mask.png"
      "meta": {"seed": 42, "furniture": "nightstand", ...},
      "prompt_group": "ns_m1",               # optional; images with the same group form one "prompt" in the scores
      "questions": [...]                     # optional; otherwise looked up by prompt_id in the questions file
    }, ...]

For each image: crop around the bbox -> ask the questions in order -> when a parent is "no",
its children are not asked and count as "no". Results go to <out>/answers.json, saved after
every image, so a stopped run continues where it left off. Crops go to <out>/crops/ for checking by eye.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from pathlib import Path

from PIL import Image

from autocheck.check.vlm import VLM, make_vlm


# ---------------------------------------------------------------- image helpers
def bbox_from_mask(mask_path: str) -> list[int]:
    """Bounding box of the white area of a mask (white = regenerated)."""
    with Image.open(mask_path) as m:
        box = m.convert("L").point(lambda v: 255 if v > 127 else 0).getbbox()
    if box is None:
        raise ValueError(f"mask has no white pixels: {mask_path}")
    return list(box)


def crop_box(bbox, image_size, margin: float = 0.15) -> tuple[int, int, int, int]:
    """bbox grown by `margin` x its size on each side, clamped to the image."""
    x1, y1, x2, y2 = bbox
    w, h = image_size
    if not (0 <= x1 < x2 <= w and 0 <= y1 < y2 <= h):
        raise ValueError(f"bbox {bbox} is outside the image {w}x{h}")
    dx, dy = (x2 - x1) * margin, (y2 - y1) * margin
    return (max(0, int(x1 - dx)), max(0, int(y1 - dy)), min(w, int(x2 + dx)), min(h, int(y2 + dy)))


def make_crop(image: Image.Image, box, min_size: int = 256) -> Image.Image:
    crop = image.crop(box)
    short = min(crop.size)
    if short < min_size:
        scale = min_size / short
        crop = crop.resize((round(crop.width * scale), round(crop.height * scale)), Image.LANCZOS)
    return crop


# ---------------------------------------------------------------- DSG core
def ask_all(vlm: VLM, image: Image.Image, questions: list[dict]) -> list[dict]:
    """Ask questions in order. Children of a 'no' (or unclear) answer are skipped and count as 'no'."""
    results: dict[int, dict] = {}
    for q in questions:
        parents = q.get("depends_on", [])
        missing = [p for p in parents if p not in results]
        if missing:
            raise ValueError(f"question {q['id']} depends on {missing}, which come later or do not exist")
        if any(results[p]["answer"] is not True for p in parents):
            results[q["id"]] = {**q, "answer": False, "raw": "", "skipped": True}
            continue
        ans = vlm.ask(image, q["text"])
        results[q["id"]] = {**q, "answer": ans.value, "raw": ans.raw, "skipped": False}
    return [results[q["id"]] for q in questions]


def _signature(questions: list[dict]) -> str:
    return hashlib.sha256(json.dumps(questions, sort_keys=True).encode()).hexdigest()[:16]


def _save(path: Path, data: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def load_entries(images_path: str, questions_path: str | None) -> list[dict]:
    entries = json.load(open(images_path))
    qbank = {}
    if questions_path and Path(questions_path).exists():
        payload = json.load(open(questions_path))
        qbank = payload.get("questions", payload)
    problems = []
    for e in entries:
        if "questions" not in e:
            if e["prompt_id"] not in qbank:
                problems.append(f"{e['image_id']}: no questions for prompt_id {e['prompt_id']}")
                continue
            e["questions"] = qbank[e["prompt_id"]]
        if not Path(e["image"]).exists():
            problems.append(f"{e['image_id']}: image not found {e['image']}")
        if "bbox" not in e and "mask" not in e:
            problems.append(f"{e['image_id']}: needs 'bbox' or 'mask'")
        elif "mask" in e and not Path(e["mask"]).exists():
            problems.append(f"{e['image_id']}: mask not found {e['mask']}")
    ids = [e["image_id"] for e in entries]
    if len(ids) != len(set(ids)):
        problems.append("duplicate image_id values in images.json")
    if problems:
        raise SystemExit("Cannot start:\n  " + "\n  ".join(problems))
    return entries


def run(entries: list[dict], vlm: VLM, out_dir: str, dsg_cfg: dict, save_crops: bool = True,
        log=print) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    answers_path = out / "answers.json"
    data = json.load(open(answers_path)) if answers_path.exists() else {"meta": {}, "images": {}}
    data["meta"].update({"backend": vlm.name, "model": getattr(vlm, "model", None),
                         "crop_margin": dsg_cfg.get("crop_margin", 0.15),
                         "min_crop_size": dsg_cfg.get("min_crop_size", 256)})
    if save_crops:
        (out / "crops").mkdir(exist_ok=True)

    done = skipped = 0
    t0 = time.time()
    for i, e in enumerate(entries, 1):
        sig = _signature(e["questions"])
        old = data["images"].get(e["image_id"])
        if old and old.get("signature") == sig:
            skipped += 1
            continue
        bbox = e["bbox"] if "bbox" in e else bbox_from_mask(e["mask"])
        with Image.open(e["image"]) as im:
            image = im.convert("RGB")
        box = crop_box(bbox, image.size, dsg_cfg.get("crop_margin", 0.15))
        crop = make_crop(image, box, dsg_cfg.get("min_crop_size", 256))
        if save_crops:
            crop.save(out / "crops" / f"{e['image_id']}.png")
        answers = ask_all(vlm, crop, e["questions"])
        data["images"][e["image_id"]] = {
            "image": e["image"], "prompt_id": e["prompt_id"], "prompt_group": e.get("prompt_group", e["prompt_id"]),
            "bbox": bbox, "crop_box": list(box),
            "meta": e.get("meta", {}), "signature": sig, "answers": answers,
        }
        _save(answers_path, data)
        done += 1
        yes = sum(a["answer"] is True for a in answers)
        log(f"[{i}/{len(entries)}] {e['image_id']}: {yes}/{len(answers)} yes")
    log(f"Checked {done} images, skipped {skipped} already checked, {time.time() - t0:.0f}s -> {answers_path}")
    return data


def check_run(paths, limit: int | None = None, backend: str | None = None, model: str | None = None,
              save_crops: bool = True, ollama_host: str | None = None, log=print) -> dict:
    """Check one run folder: questions file from its config.yaml, then score it."""
    from autocheck.check.score import score_run
    from autocheck.core.config import load_config
    from autocheck.core.paths import read_run_config

    if not paths.images_json.exists():
        raise SystemExit(f"{paths.images_json} not found. Make it first with "
                         f"`python -m autocheck generate <run>` or `python -m autocheck pilot`.")
    cfg = load_config()
    dsg_cfg = dict(cfg["dsg"])
    if backend:
        dsg_cfg["backend"] = backend
    if model:
        dsg_cfg["model"] = model
    if ollama_host:
        dsg_cfg["ollama_host"] = ollama_host
    questions = read_run_config(paths).get("questions", cfg["data"]["questions"])
    entries = load_entries(str(paths.images_json), questions)
    if limit:
        entries = entries[:limit]
    log(f"Checking {len(entries)} images in {paths.root} with questions from {questions}")
    run(entries, make_vlm(dsg_cfg), str(paths.root), dsg_cfg, save_crops=save_crops, log=log)
    return score_run(paths, log=log)


def main(argv=None) -> int:
    """Low-level form: any images.json and output folder (the main command is `python -m autocheck check`)."""
    from autocheck.core.config import load_config

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--images", required=True, help="images.json listing images, bbox/mask and prompt_id")
    ap.add_argument("--out", required=True, help="output folder (answers.json, crops/)")
    ap.add_argument("--questions", help="questions file (default: data.questions in base.yaml)")
    ap.add_argument("--backend", help="override dsg.backend (ollama | fake)")
    ap.add_argument("--model", help="override dsg.model, e.g. qwen2.5vl:7b")
    ap.add_argument("--limit", type=int, help="only check the first N images (quick try)")
    ap.add_argument("--no-crops", action="store_true", help="do not save crop images")
    args = ap.parse_args(argv)

    cfg = load_config()
    dsg_cfg = dict(cfg["dsg"])
    if args.backend:
        dsg_cfg["backend"] = args.backend
    if args.model:
        dsg_cfg["model"] = args.model
    entries = load_entries(args.images, args.questions or cfg["data"]["questions"])
    if args.limit:
        entries = entries[: args.limit]
    run(entries, make_vlm(dsg_cfg), args.out, dsg_cfg, save_crops=not args.no_crops)
    return 0


if __name__ == "__main__":
    sys.exit(main())
