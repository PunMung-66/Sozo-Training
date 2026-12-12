"""
Step 1 of a run: generate the test images with SDXL inpainting + the adapter named in a run file.
Use it through the main command:

    python -m autocheck generate japandi_run01              # all seeds
    python -m autocheck generate japandi_run01 --quick      # first seed only
    python -m autocheck generate japandi_base --dry-run     # check inputs, no GPU
    python -m autocheck generate japandi_run02 --holdout    # once, at the very end

Reads:  configs/base.yaml (generation), configs/runs/<run>.yaml (style, adapter), data/test_set.json
        (or holdout_set.json), datasets/testing/rooms/*.png, datasets/testing/rooms.json, the adapter file,
        the SDXL model (downloaded from Hugging Face the first time).

For every prompt of the run's style (shared prompts "all" + prompts written for this style):
room photo + bbox -> mask (white = redraw) -> "<style>, <prompt>" -> image for each seed.

Writes outputs/autocheck/<run name>[_holdout]/:
    images/<prompt_id>_s<seed>.png    FULL generated images, never cropped or edited (use them for SSIM / LPIPS)
                                      existing ones are skipped, so seeds can be added later
    images.json                       list of the images for `check`: path, bbox, prompt_id, meta (incl. room_image)
    config.yaml                       what this run is: settings, questions file, style; different settings are refused
    run_info.json                     adapter file hash, git commit, timing

The model is loaded once and the adapter once; then all images are made in one process.
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

from PIL import Image

from autocheck.core.config import load_config
from autocheck.core.paths import outputs_root

MIN_FREE_VRAM_BYTES = 12 * 1024**3


# ---------------------------------------------------------------- planning (no GPU)
def load_rooms(rooms_dir: str, bbox_file: str) -> dict[str, list[int]]:
    if not Path(bbox_file).exists():
        raise SystemExit(f"{bbox_file} not found. Get the test rooms with: dvc pull datasets/testing.dvc")
    rooms = json.load(open(bbox_file))
    return {name: list(box) for name, box in rooms.items()}


def mask_from_bbox(size: tuple[int, int], bbox: list[int]) -> Image.Image:
    mask = Image.new("L", size, 0)
    mask.paste(255, tuple(bbox))
    return mask


def plan(cfg: dict, set_name: str, seeds: list[int], limit: int | None = None) -> list[dict]:
    """List every image to make: one entry per (prompt, seed). Checks rooms and bboxes; loads no model."""
    run, data = cfg["run"], cfg["data"]
    prompt_file = data["prompt_set"] if set_name == "test" else data["holdout_set"]
    items = [it for it in json.load(open(prompt_file)) if it["style"] in ("all", run["style"])]
    if limit:
        items = items[:limit]
    rooms = load_rooms(data["rooms_dir"], data["rooms_bbox"])
    style_word = run.get("style_word", run["style"])

    problems, jobs, checked = [], [], {}
    for it in items:
        room = it["room"]
        if room not in rooms:
            problems.append(f"{it['prompt_id']}: no bbox for room '{room}' in {data['rooms_bbox']}")
            continue
        path = Path(data["rooms_dir"]) / room
        if room not in checked:
            if not path.exists():
                problems.append(f"{it['prompt_id']}: room photo not found {path}")
                checked[room] = None
                continue
            with Image.open(path) as im:
                checked[room] = im.size
            w, h = checked[room]
            x1, y1, x2, y2 = rooms[room]
            if w % 8 or h % 8:
                problems.append(f"{room}: size {w}x{h} must be a multiple of 8 (SDXL)")
            if not (0 <= x1 < x2 <= w and 0 <= y1 < y2 <= h):
                problems.append(f"{room}: bbox {rooms[room]} is outside the image {w}x{h}")
        if checked.get(room) is None:
            continue
        for seed in seeds:
            image_id = f"{it['prompt_id']}_s{seed}"
            jobs.append({
                "image_id": image_id,
                "prompt_id": it["prompt_id"],
                "room": str(path),
                "bbox": rooms[room],
                "seed": seed,
                "prompt": f"{style_word}, {it['prompt']}",
                "meta": {
                    "seed": seed, "run_style": run["style"], "style": it["style"],
                    "furniture": it["furniture"], "length": it["length"], "format": it["format"],
                    "case": it["case"], "pair_id": it.get("pair_id"), "room": room, "room_image": str(path),
                    "prompt": it["prompt"], "attributes": it["attributes"],
                },
            })
    if problems:
        raise SystemExit("Cannot start:\n  " + "\n  ".join(problems))
    return jobs


def out_dir_for(cfg: dict, set_name: str) -> Path:
    suffix = "" if set_name == "test" else "_holdout"
    return outputs_root(cfg) / f"{cfg['run']['name']}{suffix}"


def settings_fingerprint(cfg: dict, set_name: str) -> dict:
    """Everything that must stay the same for images in one run folder (seeds may be added)."""
    gen = {k: v for k, v in cfg["generation"].items() if k != "seeds"}
    run = {k: cfg["run"].get(k) for k in ("style", "style_word", "adapter", "lora_scale")}
    return {"generation": gen, "run": run, "set": set_name}


def check_same_settings(out: Path, fingerprint: dict) -> None:
    saved = out / "config.yaml"
    if not saved.exists():
        return
    import yaml
    old = yaml.safe_load(open(saved)).get("fingerprint")
    if old != fingerprint:
        raise SystemExit(
            f"{out} was made with different settings:\n  before: {old}\n  now:    {fingerprint}\n"
            "Use a new run name (copy the run file and change `name`) instead of mixing images."
        )


def write_config(out: Path, cfg: dict, fingerprint: dict, seeds: list[int]) -> None:
    import yaml
    saved = out / "config.yaml"
    all_seeds = set(seeds)
    if saved.exists():
        all_seeds |= set(yaml.safe_load(open(saved)).get("seeds", []))
    data = cfg["data"]
    payload = {
        "kind": "generate",
        "set": fingerprint["set"],
        "style": cfg["run"]["style"],
        "questions": data["questions"] if fingerprint["set"] == "test" else data["holdout_questions"],
        "rooms_dir": data["rooms_dir"],
        "score_by": [],
        "fingerprint": fingerprint, "seeds": sorted(all_seeds), "run": cfg["run"],
        "generation": cfg["generation"], "data": data,
    }
    saved.write_text(yaml.safe_dump(payload, sort_keys=False))


def file_sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def git_commit() -> str:
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain", "--untracked-files=no"],
                               capture_output=True, text=True, check=True).stdout.strip()
        return sha + ("-dirty" if dirty else "")
    except Exception:
        return "unknown"


def write_images_json(out: Path, jobs: list[dict]) -> Path:
    """images.json lists every image of this run that exists on disk (all seeds made so far)."""
    path = out / "images.json"
    entries = {e["image_id"]: e for e in (json.load(open(path)) if path.exists() else [])}
    for j in jobs:
        img = out / "images" / f"{j['image_id']}.png"
        if img.exists():
            entries[j["image_id"]] = {"image_id": j["image_id"], "image": str(img), "prompt_id": j["prompt_id"],
                                      "bbox": j["bbox"], "meta": j["meta"]}
    path.write_text(json.dumps(sorted(entries.values(), key=lambda e: e["image_id"]), indent=2) + "\n")
    return path


# ---------------------------------------------------------------- SDXL (GPU)
def load_pipeline(gen_cfg: dict, adapter: str | None, lora_scale: float, device: str = "auto"):
    """Load SDXL inpainting (+ LoRA) once. Returns render(room, mask, prompt, seed) -> PIL image."""
    import torch
    from diffusers import StableDiffusionXLInpaintPipeline

    use_cuda = torch.cuda.is_available() and device != "cpu"
    if device == "cuda" and not use_cuda:
        raise SystemExit("CUDA was requested but PyTorch cannot see a GPU.")
    dtype = torch.float16 if use_cuda else torch.float32
    pipe = StableDiffusionXLInpaintPipeline.from_pretrained(
        gen_cfg["model"], torch_dtype=dtype, variant="fp16" if use_cuda else None, use_safetensors=True)
    if adapter:
        try:
            pipe.load_lora_weights(adapter, adapter_name="sozo")
        except ImportError as exc:
            raise SystemExit("LoRA loading needs peft: pip install -r autocheck/requirements.txt") from exc
        pipe.set_adapters(["sozo"], adapter_weights=[lora_scale])
        print(f"Adapter loaded: {adapter} (scale {lora_scale})")
    if use_cuda:
        free, _ = torch.cuda.mem_get_info()
        if free < MIN_FREE_VRAM_BYTES:
            print(f"Only {free / 1024**3:.1f} GiB VRAM free: using CPU offload (slower).")
            pipe.enable_model_cpu_offload()
        else:
            pipe.to("cuda")
    else:
        print("No GPU: generation on CPU will be very slow.")
        pipe.to("cpu")
    run_device = "cuda" if use_cuda else "cpu"

    def render(room: Image.Image, mask: Image.Image, prompt: str, seed: int) -> Image.Image:
        generator = torch.Generator(device=run_device).manual_seed(seed)
        return pipe(
            prompt=prompt, negative_prompt=gen_cfg.get("negative_prompt") or None,
            image=room, mask_image=mask, height=room.height, width=room.width,
            strength=gen_cfg["strength"], num_inference_steps=gen_cfg["steps"],
            guidance_scale=gen_cfg["guidance"], generator=generator,
        ).images[0]

    def close():
        nonlocal pipe
        del pipe
        gc.collect()
        if use_cuda:
            torch.cuda.empty_cache()

    render.close = close
    return render


def generate(cfg: dict, set_name: str, seeds: list[int], limit: int | None = None, dry_run: bool = False,
             device: str = "auto", pipeline_factory=load_pipeline, log=print) -> Path:
    jobs = plan(cfg, set_name, seeds, limit)
    out = out_dir_for(cfg, set_name)
    fingerprint = settings_fingerprint(cfg, set_name)
    check_same_settings(out, fingerprint)
    todo = [j for j in jobs if not (out / "images" / f"{j['image_id']}.png").exists()]
    adapter = cfg["run"]["adapter"]
    adapter = None if str(adapter).lower() == "none" else adapter
    if adapter and not Path(adapter).exists():
        raise SystemExit(f"Adapter not found: {adapter}  (dvc pull adapters.dvc?)")

    prompts = len({j["prompt_id"] for j in jobs})
    log(f"Run {cfg['run']['name']} ({set_name}), style {cfg['run']['style']}, adapter {adapter or 'none'}")
    log(f"{prompts} prompts x {len(seeds)} seeds = {len(jobs)} images; {len(jobs) - len(todo)} exist, {len(todo)} to make")
    log(f"Output: {out}")
    if dry_run:
        for j in todo[:5]:
            log(f"  {j['image_id']}: {j['prompt']}")
        if len(todo) > 5:
            log(f"  ... and {len(todo) - 5} more")
        log("Dry run: nothing generated.")
        return out

    (out / "images").mkdir(parents=True, exist_ok=True)
    write_config(out, cfg, fingerprint, seeds)
    info_path = out / "run_info.json"
    info = json.load(open(info_path)) if info_path.exists() else {"sessions": []}
    info.update({"adapter": adapter, "adapter_sha256": file_sha256(adapter) if adapter else None})
    session = {"started": time.strftime("%Y-%m-%d %H:%M:%S"), "git_commit": git_commit(),
               "seeds": seeds, "made": 0}
    info["sessions"].append(session)

    if todo:
        t0 = time.time()
        render = pipeline_factory(cfg["generation"], adapter, cfg["run"].get("lora_scale", 1.0), device)
        log(f"Model ready in {time.time() - t0:.0f}s")
        try:
            for i, j in enumerate(todo, 1):
                t1 = time.time()
                with Image.open(j["room"]) as im:
                    room = im.convert("RGB")
                image = render(room, mask_from_bbox(room.size, j["bbox"]), j["prompt"], j["seed"])
                image.save(out / "images" / f"{j['image_id']}.png")
                session["made"] = i
                write_images_json(out, jobs)          # keep images.json usable even if the job stops
                info_path.write_text(json.dumps(info, indent=2) + "\n")
                log(f"[{i}/{len(todo)}] {j['image_id']} {time.time() - t1:.1f}s")
        finally:
            getattr(render, "close", lambda: None)()
        session["seconds"] = round(time.time() - t0)
    path = write_images_json(out, jobs)
    session["finished"] = time.strftime("%Y-%m-%d %H:%M:%S")
    info_path.write_text(json.dumps(info, indent=2) + "\n")

    flag = " --holdout" if set_name == "holdout" else ""
    log(f"Done: {path}\nNext:  python -m autocheck check {cfg['run']['name']}{flag}")
    return out


def main(argv=None) -> int:
    """Same as `python -m autocheck generate`, but takes the run file path."""
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", required=True, help="run file, e.g. autocheck/configs/runs/japandi_run01.yaml")
    ap.add_argument("--holdout", action="store_true", help="use the holdout prompts (once, at the very end)")
    ap.add_argument("--seeds", type=int, nargs="+", help="override seeds (default: generation.seeds in base.yaml)")
    ap.add_argument("--quick", action="store_true", help="first seed only (for trying things out)")
    ap.add_argument("--limit", type=int, help="only the first N prompts (for trying things out)")
    ap.add_argument("--dry-run", action="store_true", help="check rooms, bboxes and adapter; generate nothing")
    ap.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    args = ap.parse_args(argv)
    run_cli(load_config(args.run), args)
    return 0


def run_cli(cfg: dict, args) -> Path:
    seeds = args.seeds or cfg["generation"]["seeds"]
    if args.quick:
        seeds = seeds[:1]
    return generate(cfg, "holdout" if args.holdout else "test", seeds, args.limit, args.dry_run, args.device)


if __name__ == "__main__":
    sys.exit(main())
