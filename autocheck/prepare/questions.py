"""
Turn each test prompt's attributes into DSG yes/no questions.

    python -m autocheck prompts                  # checks the prompts, then writes data/questions.json + holdout_questions.json
    python -m autocheck prompts --force          # overwrite (only before the first official baseline!)
    python -m autocheck prompts --show ns_m1     # questions of one prompt

Reads: data/test_set.json, data/holdout_set.json, core/vocab.py.  Writes: data/questions.json, data/holdout_questions.json.

Questions are made once, checked by hand, then frozen, so every run is scored with
exactly the same questions. Structure for one prompt:

    1  Is there a nightstand in the image?                  furniture
    2  Is the nightstand body made of dark wood?            material  (depends on 1)
    3  Does the nightstand have legs?                       part      (optional parts only, depends on 1)
    4  Are the nightstand legs black?                       color     (depends on 3)
    5  Are the nightstand legs made of metal?               material  (depends on 3)

If a parent is answered "no", its children are not asked and count as "no".
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from autocheck.core.vocab import PLURAL_PARTS, is_optional, main_part

# parts that read better without the furniture name in front
_SUBJECT_OVERRIDE = {"bedding": "the bedding", "pillows": "the pillows"}


def _subject(furniture: str, part: str, other_parts_named: bool) -> str:
    """'the nightstand' when the prompt is only about the main part; otherwise name the part,
    so the bed frame is not judged by its bedding or the lamp stand by its shade."""
    if part == main_part(furniture) and not other_parts_named:
        return f"the {furniture}"
    return _SUBJECT_OVERRIDE.get(part, f"the {furniture} {part}")


def _be(furniture: str, part: str) -> str:
    plural = part in PLURAL_PARTS and part != main_part(furniture)
    return "Are" if plural else "Is"


def _with_article(part: str) -> str:
    if part in PLURAL_PARTS:
        return part
    return ("an " if part[0] in "aeiou" else "a ") + part


def questions_for(furniture: str, attributes: list[dict]) -> list[dict]:
    """Build the ordered question list for one prompt (parents always come before children)."""
    qs: list[dict] = []

    def add(qtype, part, value, text, depends_on):
        qs.append({"id": len(qs) + 1, "type": qtype, "part": part, "value": value,
                   "text": text, "depends_on": depends_on})
        return len(qs)

    root = add("furniture", None, furniture, f"Is there a {furniture} in the image?", [])
    other_parts_named = any(a["part"] != main_part(furniture) for a in attributes)

    for attr in attributes:
        part, color, material = attr["part"], attr.get("color"), attr.get("material")
        parent = root
        if is_optional(furniture, part):
            parent = add("part", part, part,
                         f"Does the {furniture} have {_with_article(part)}?", [root])
        subj, be = _subject(furniture, part, other_parts_named), _be(furniture, part)
        if color:
            add("color", part, color, f"{be} {subj} {color}?", [parent])
        if material:
            add("material", part, material, f"{be} {subj} made of {material}?", [parent])
    return qs


def build(items: list[dict]) -> dict[str, list[dict]]:
    out = {}
    for it in items:
        if it["prompt_id"] in out:
            raise ValueError(f"duplicate prompt_id {it['prompt_id']}")
        out[it["prompt_id"]] = questions_for(it["furniture"], it["attributes"])
    return out


def write(items_path: str, out_path: str, force: bool) -> int:
    out = Path(out_path)
    if out.exists() and not force:
        print(f"SKIP {out} already exists (questions are frozen). Use `python -m autocheck prompts --force` to overwrite.")
        return 0
    items = json.load(open(items_path))
    questions = build(items)
    payload = {"source": items_path, "questions": questions}
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
    n = sum(len(v) for v in questions.values())
    print(f"WROTE {out}: {len(questions)} prompts, {n} questions")
    return n


def main(argv=None) -> int:
    from autocheck.core.config import load_config

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="overwrite existing question files")
    ap.add_argument("--show", metavar="PROMPT_ID", help="print the questions for one prompt and exit")
    args = ap.parse_args(argv)
    data = load_config()["data"]

    if args.show:
        for src in (data["prompt_set"], data["holdout_set"]):
            for it in json.load(open(src)):
                if it["prompt_id"] == args.show:
                    print(it["prompt"])
                    for q in questions_for(it["furniture"], it["attributes"]):
                        dep = f"  (after {q['depends_on']})" if q["depends_on"] else ""
                        print(f"  {q['id']}. [{q['type']}] {q['text']}{dep}")
                    return 0
        print(f"prompt_id {args.show} not found")
        return 1

    write(data["prompt_set"], data["questions"], args.force)
    write(data["holdout_set"], data["holdout_questions"], args.force)
    return 0


if __name__ == "__main__":
    sys.exit(main())
