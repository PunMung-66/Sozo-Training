"""
Sozo autocheck. Run from the Sozo-Training folder:

  Before testing (once, and after every edit of data/test_set.json)
    python -m autocheck prompts                     check the prompts, then write data/questions.json

  Every run: 1 prepare images -> 2 check -> 3 report
    python -m autocheck generate japandi_run01      1. SDXL + adapter (configs/runs/japandi_run01.yaml) -> images
    python -m autocheck pilot                       1. (pilot) the 27 old round-1 images instead
    python -m autocheck check japandi_run01         2. Qwen answers the questions -> answers.json, scores.json
    python -m autocheck report japandi_run01        3. score summary + review.html

  Overview
    python -m autocheck list                        every run: images, checked, score

Add -h after a command for its options, e.g. python -m autocheck generate -h
"""

from __future__ import annotations

import argparse
import json
import sys

from autocheck.core.config import load_config
from autocheck.core.paths import PILOT, outputs_root, read_run_config, run_file, run_paths


def cmd_prompts(args) -> int:
    from autocheck.prepare import check_coverage, questions

    if args.show:
        return questions.main(["--show", args.show])
    code = check_coverage.main([])
    if code != 0:
        print("\nFix the prompt files first; questions were not written.")
        return code
    print()
    return questions.main(["--force"] if args.force else [])


def cmd_pilot(args) -> int:
    from autocheck.pilot.build_pilot import write_pilot

    write_pilot(args.results_dir)
    return 0


def cmd_generate(args) -> int:
    from autocheck.generate.generate import run_cli

    cfg = load_config(run_file(args.run))
    if cfg["run"]["name"] != args.run:
        raise SystemExit(f"configs/runs/{args.run}.yaml has name '{cfg['run']['name']}'. "
                         f"Make the file name and `name` the same.")
    run_cli(cfg, args)
    return 0


def cmd_check(args) -> int:
    from autocheck.check.run import check_run

    paths = run_paths(args.run, args.holdout)
    check_run(paths, args.limit, args.backend, args.model, save_crops=not args.no_crops, ollama_host=args.ollama_host)
    print(f"Next:  python -m autocheck report {args.run}{' --holdout' if args.holdout else ''}")
    return 0


def cmd_report(args) -> int:
    from autocheck.report.review import report_run

    report_run(run_paths(args.run, args.holdout), args.embed, args.corrections)
    return 0


def cmd_list(args) -> int:
    root = outputs_root()
    folders = sorted(p for p in root.glob("*") if p.is_dir()) if root.exists() else []
    if not folders:
        print(f"No runs yet in {root}/. Start with: python -m autocheck pilot")
        return 0
    print(f"{'run':<24} {'kind':<9} {'style':<11} {'adapter':<34} {'images':>6} {'checked':>7} {'score':>6}")
    for folder in folders:
        paths = run_paths(str(folder))
        rc = read_run_config(paths)
        images = len(json.load(open(paths.images_json))) if paths.images_json.exists() else 0
        checked = len(json.load(open(paths.answers))["images"]) if paths.answers.exists() else 0
        score = f"{json.load(open(paths.scores))['overall']['questions_yes']}%" if paths.scores.exists() else "-"
        adapter = str((rc.get("run") or {}).get("adapter", "-"))
        print(f"{folder.name:<24} {rc.get('kind', '?'):<9} {str(rc.get('style') or '-'):<11} "
              f"{adapter[-34:]:<34} {images:>6} {checked:>7} {score:>6}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python -m autocheck", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", metavar="command")

    p = sub.add_parser("prompts", help="check the prompt files and write the questions files")
    p.add_argument("--force", action="store_true", help="overwrite questions files (only before the first baseline)")
    p.add_argument("--show", metavar="PROMPT_ID", help="print the questions of one prompt, e.g. ns_m1")
    p.set_defaults(func=cmd_prompts)

    p = sub.add_parser("pilot", help="prepare the 27 round-1 images as run 'pilot'")
    p.add_argument("--results-dir", default="../../Result", help="folder with flux_1024p/, sdxl_1024p/, kandinsky_512p/")
    p.set_defaults(func=cmd_pilot)

    p = sub.add_parser("generate", help="make the images of a run (SDXL + adapter)")
    p.add_argument("run", help="run name = file name in autocheck/configs/runs/, e.g. japandi_run01")
    p.add_argument("--holdout", action="store_true", help="holdout prompts (once, with the final adapter)")
    p.add_argument("--quick", action="store_true", help="first seed only")
    p.add_argument("--seeds", type=int, nargs="+", help="override the seeds in base.yaml")
    p.add_argument("--limit", type=int, help="only the first N prompts")
    p.add_argument("--dry-run", action="store_true", help="check rooms, bboxes and adapter; make nothing")
    p.add_argument("--device", choices=("auto", "cuda", "cpu"), default="auto")
    p.set_defaults(func=cmd_generate)

    p = sub.add_parser("check", help="DSG check with Qwen, then scores")
    p.add_argument("run", help=f"run name (e.g. japandi_run01, {PILOT}) or a folder with images.json")
    p.add_argument("--holdout", action="store_true", help="the run's holdout folder")
    p.add_argument("--limit", type=int, help="only the first N images (quick try)")
    p.add_argument("--model", help="Qwen model tag, overrides dsg.model in base.yaml")
    p.add_argument("--backend", help="ollama (default) or fake (no model, for tests)")
    p.add_argument("--no-crops", action="store_true", help="do not save the crops")
    p.add_argument("--ollama-host", help="Ollama server URL, overrides dsg.ollama_host (the Slurm job sets this)")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("report", help="score summary + review page")
    p.add_argument("run", help=f"run name (e.g. japandi_run01, {PILOT}) or a folder with answers.json")
    p.add_argument("--holdout", action="store_true", help="the run's holdout folder")
    p.add_argument("--embed", action="store_true", help="crops inside review.html (one file to share)")
    p.add_argument("--corrections", metavar="FILE", help="file exported from the review page -> Qwen agreement")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("list", help="every run: images, checked, score")
    p.set_defaults(func=cmd_list)
    return ap


def main(argv=None) -> int:
    ap = build_parser()
    args = ap.parse_args(argv)
    if not getattr(args, "func", None):
        ap.print_help()
        return 0
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
