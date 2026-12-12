# autocheck

Scores how well generated furniture matches its prompt, so each LoRA adapter can be compared with the
baseline (SDXL inpainting without an adapter). Report section 3.2.3 "Auto-Check System".

Every run goes through the same 3 steps. Only step 1 differs between a real run and the pilot:

```
 1. prepare images                 2. check                        3. report
 ─────────────────                 ────────                        ─────────
 generate <run>  (SDXL + adapter)  ─►  Qwen answers yes/no      ─►  score summary
 pilot           (27 old images)       questions -> scores          + review page
```

Run every command from the `Sozo-Training` folder.

## Setup

```bash
pip install -r experiments/requirement.txt -r autocheck/requirements.txt
ollama pull qwen2.5vl:7b            # if `ollama list` shows another tag, set dsg.model in configs/base.yaml
ollama serve                        # if Ollama is not already running
python -m pytest autocheck/unit_tests       # 42 tests, no GPU, no Ollama needed
```

## Commands

| Command | Step | What it does |
|---|---|---|
| `python -m autocheck prompts` | before testing | checks the prompt files, then writes `data/questions.json` (skips if it exists) |
| `python -m autocheck pilot` | 1 | prepares the 27 round-1 images as run `pilot` |
| `python -m autocheck generate <run>` | 1 | SDXL + the adapter in `configs/runs/<run>.yaml` -> images |
| `python -m autocheck check <run>` | 2 | Qwen answers the questions -> `answers.json`, then `scores.json` |
| `python -m autocheck report <run>` | 3 | prints the scores, writes `review.html` |
| `python -m autocheck list` | – | every run: images, how many checked, score |

Useful options (`-h` after a command shows all):

| Option | Command | Meaning |
|---|---|---|
| `--quick` | generate | first seed only (48 images instead of 144) |
| `--dry-run` | generate | checks rooms, bboxes and adapter; makes nothing |
| `--holdout` | generate, check, report | holdout prompts, into `<run>_holdout/` (once, at the very end) |
| `--limit N` | check | only the first N images (quick try) |
| `--model TAG` | check | another Qwen model |
| `--corrections FILE` | report | Qwen's agreement with your marks from the review page |
| `--embed` | report | crops inside `review.html` (one file to send) |

## Pilot: check the checker first

The pilot runs DSG on the 27 images you already rated by hand (Pass / Partial / Fail) in round 1.

```bash
python -m autocheck pilot                 # images from ../../Result (Senior/Result); --results-dir to change
python -m autocheck check pilot --limit 3 # quick try: is Qwen answering?
python -m autocheck check pilot           # all 27 (continues where it stopped)
python -m autocheck report pilot
```

What to look for in the report:
- **by verdict:** Pass clearly above Partial, Partial above Fail. If they are close, the questions or Qwen need fixing.
- **by model:** FLUX > Kandinsky > SDXL, as in the report (Table 3.2).
- Open `outputs/autocheck/pilot/review.html` and check Qwen's answers by eye (see "Review page").
- Pilot limit: the round-1 masks also cover the fireplace, nightstand and coffee table, so they are inside
  the crops and can confuse questions like "Does the sofa have a metal frame?". The new test rooms use tight boxes.

## Test an adapter

Needs a GPU for `generate`, the test rooms (`dvc pull datasets/testing.dvc`) and the adapter (`dvc pull adapters.dvc`).

```bash
python -m autocheck generate japandi_base --dry-run   # baseline = no adapter; check the inputs first
python -m autocheck generate japandi_base --quick     # 48 images (seed 42)
python -m autocheck generate japandi_base             # adds the other 96 (seeds 123, 2024)
python -m autocheck check  japandi_base
python -m autocheck report japandi_base

python -m autocheck generate japandi_run01            # then each adapter the same way
python -m autocheck check  japandi_run01
python -m autocheck report japandi_run01
```

- **New adapter:** copy a file in `configs/runs/`, change `name` (= the file name) and `adapter`. Nothing else changes.
- **Adding seeds later** only makes and checks the new images.
- A run folder **refuses images made with different settings** (steps, guidance, adapter, scale…): use a new run name.
- **Holdout**, once, with the final adapter: `generate <run> --holdout`, then `check <run> --holdout` and
  `report <run> --holdout`. The holdout questions file is picked automatically.
- `generate` and `check` are separate commands, so SDXL and Qwen never share the GPU.

## Run on a server (sozo_ctl)

From `ansible/`: `python sozo_ctl.py`, pick the server, then the actions.

| Action | Playbook | What it does |
|---|---|---|
| `autocheck-setup` | `slurm5_autocheck_setup.yml` | Once per server: checks the venv packages, installs Ollama into `~/.local`, pulls `dsg.model` from `base.yaml`. Running it again changes nothing. |
| `autocheck` | `slurm6_autocheck_run.yml` | Asks for the run (scanned from the server's `configs/runs/`, or type a name), the step (`both` / `generate` / `check`) and options (`quick`, `holdout`). |
| `autocheck-fetch` | `slurm7_autocheck_fetch.yml` | Downloads `outputs/autocheck/<run>/` to this computer. Images are optional (~190 MB per run); you need them for the "full image" link and SSIM/LPIPS. |

Typical order: `code` (push the new run file) → `autocheck` (both) → wait → `autocheck-fetch`.
Pick `code` and `autocheck` together if the run file is new: type its name, since the scan happens before the push.

How it runs on the server:
- **With Slurm:** two jobs, `slurm/autocheck/job_generate.sbatch` and `job_check.sbatch` (gpu4090, 3 h each).
  With `both`, the check job waits for generate (`--dependency=afterok`), so a failed generate never gets checked.
  Watch with `squeue -u $USER`; logs in `outputs/logs/`.
- **Without Slurm:** the same two scripts run one after the other in the background with bash;
  log in `outputs/logs/autocheck_<run>_<time>.log`.
- The check job starts its own `ollama serve` on port `20000 + job id % 20000`, so two jobs on one node don't clash,
  and stops it at the end.
- Discord gets a message when each job finishes (`ansible/hooks/run_with_notify.sh`).

Disk space on the server's home: ~6 GB for Qwen (`~/.ollama/models`), ~7 GB for the SDXL cache,
~190 MB of images per run. The pilot can't run on the server (its images are only on your computer).

## Review page

`python -m autocheck report <run>` writes `outputs/autocheck/<run>/review.html`. Open it in a browser:

- every image: the crop Qwen saw, its meta (verdict, model, seed…), its score, every question with Qwen's answer
- filters (verdict, model, furniture, length…), "has a no", "marked wrong"; hover an answer for Qwen's exact words; click a crop to zoom
- click **Qwen wrong** on a wrong answer, tick **Reviewed** on each image you checked, then **Export corrections**
  (marks are also kept in the browser; **Import** loads an exported file back)

```bash
python -m autocheck report pilot --corrections ~/Downloads/pilot_corrections.json
```

prints Qwen's agreement with you over the reviewed images, overall and by question type, plus every wrong
answer, and saves `qwen_agreement.json`. That percentage is the number to report for the checker.

## The files you touch

| File | When |
|---|---|
| `configs/runs/<run>.yaml` | one new file per adapter: `name`, `style`, `adapter` (`none` = baseline), `lora_scale` |
| `datasets/testing/rooms/*.png` | once: 12 room photos, 1024×1024, named like `nightstand_room1.png` … `closet_room3.png` |
| `datasets/testing/rooms.json` | once: `{"bed_room1.png": [x1, y1, x2, y2], …}` — where to draw the furniture in each room |
| `configs/base.yaml` | once; **lock it after the first official baseline** |
| `data/test_set.json` | only before the first baseline, then `python -m autocheck prompts --force` |

Everything else is code or is written by the commands.

## Folder layout

```
autocheck/
├── __main__.py            the main command (python -m autocheck ...)
├── configs/
│   ├── base.yaml          settings shared by every run: generation (steps, guidance, strength, seeds) + dsg (Qwen, crop)
│   └── runs/*.yaml        one file per run: style + adapter
├── data/                  test_set.json, holdout_set.json  -> questions.json, holdout_questions.json
├── core/                  shared: vocab.py (colors, materials, parts), config.py, paths.py (run name -> paths)
├── prepare/               before testing: check_coverage.py, questions.py
├── generate/              step 1: generate.py
├── check/                 step 2: vlm.py (asks Qwen), run.py (crop, ask, skip), score.py
├── report/                step 3: review.py
├── pilot/                 build_pilot.py (step 1 for the pilot), questions.json
└── unit_tests/
```

## Who reads and writes what

```
you prepare                     once                             every run
───────────                     ────                             ─────────
test_set.json ─┬─► prompts ─► questions.json ──────────────────────────────┐
               │                                                            ▼
               └──────────────────────────► generate ─► images/ + images.json ─► check ─► answers.json + crops/ + scores.json
base.yaml, runs/<run>.yaml ────────────────►   ▲                                                       │
rooms/ + rooms.json, adapter ──────────────►   ┘                                         report ◄──────┘ ─► review.html
```

| File | Reads | Writes |
|---|---|---|
| `prepare/check_coverage.py` | `data/test_set.json`, `data/holdout_set.json`, `core/vocab.py` | nothing (prints the check) |
| `prepare/questions.py` | the same | `data/questions.json`, `data/holdout_questions.json` |
| `generate/generate.py` | `configs/base.yaml`, `configs/runs/<run>.yaml`, `data/test_set.json` (or holdout), `datasets/testing/rooms/`, `rooms.json`, the adapter, the SDXL model | `<run>/images/`, `images.json`, `config.yaml`, `run_info.json` |
| `pilot/build_pilot.py` | `Senior/Result/` images, `slurm/experiments/inputs/` manifests + masks, `pilot/questions.json` | `pilot/images.json`, `pilot/config.yaml` |
| `check/run.py` (+ `vlm.py`) | `<run>/images.json`, `<run>/config.yaml` (which questions file), that questions file, the full images, `configs/base.yaml` (dsg) | `<run>/answers.json`, `<run>/crops/` |
| `check/score.py` | `<run>/answers.json`, `<run>/config.yaml` (style, extra groups), `core/vocab.py` | `<run>/scores.json` |
| `report/review.py` | `<run>/answers.json`, `scores.json`, `crops/`, the full images | `<run>/review.html`, `qwen_agreement.json` |

## Inside a run folder

```
outputs/autocheck/<run>/              (<run>_holdout/ for the holdout; not in Git)
├── config.yaml     what this run is: settings, questions file, style       generate / pilot
├── images/         FULL generated images, never cropped or edited          generate
├── images.json     list of images: path, bbox, prompt_id, meta             generate / pilot
├── run_info.json   adapter SHA-256, git commit, timing                     generate
├── answers.json    Qwen's answers, with its exact words                    check
├── crops/          copies of what Qwen saw (safe to delete)                check
├── scores.json     scores                                                  check
└── review.html     review page                                             report
```

- **Full images vs crops:** `check` crops a copy in memory; the files in `images/` are never changed.
  Use the full images for SSIM / LPIPS / CLIP: everything they need is in `images.json`
  (`image` = generated image, `meta.room_image` = original room, `bbox` = the area to leave out).
- **`images.json`** is the hand-off between steps 1 and 2. `generate` or `pilot` writes it; write one by hand
  only to check images from somewhere else (then `check` that folder by path).

## Prompts and questions

- `test_set.json` / `holdout_set.json`: prompts chosen by hand, each with `attributes` (part, color, material).
- `questions.json` / `holdout_questions.json`: made from the attributes by `python -m autocheck prompts`, then frozen,
  so every run is scored with the same questions. `python -m autocheck prompts --show ns_m1` shows one prompt's questions.
- After editing a prompt (only before the first baseline): `python -m autocheck prompts --force`. A unit test fails
  if the frozen questions no longer match the prompts.

## Scoring rules (DSG)

Every question counts the same. "yes" = 1; "no", unclear and skipped (its parent was "no") = 0.
- **image score:** share of its questions answered yes
- **prompt score:** average over its seeds; **best of seeds:** its best image (users pick 1 of 3 in the web app)
- **group scores:** share of yes among all questions in the group (all color questions, all `nightstand legs` questions…)
- **style groups** (from the run's style): `style_common` (prompts written for this style), `in_style` / `off_style`
  (color and material questions whose word is / is not common in the style, e.g. "gold" is off-style for japandi).
  A big drop in `off_style` vs the baseline means the LoRA locks the style look and stops following the prompt.

Compare runs only when they used the same `base.yaml` and the same seeds.

## Planned (not built yet)

| Item | What it does |
|---|---|
| `report/compare.py` | several runs side by side (vs baseline; in-style / off-style; by part, color/material, length, format) |
| `metrics.py` | SSIM, LPIPS (outside the box) and CLIP (inside) from the full images |
| Slurm jobs | generate job, then check job (`--dependency=afterok`) |
| `sozo_ctl` menu entry | run autocheck from the existing control tool |
