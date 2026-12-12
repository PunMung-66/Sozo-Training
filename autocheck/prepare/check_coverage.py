"""
Check the prompt files against the shared vocabulary (autocheck/vocab.py).

    python -m autocheck prompts                              # runs this check first, then writes the questions
    python -m autocheck.prepare.check_coverage --test X.json --holdout Y.json

Reads: data/test_set.json, data/holdout_set.json, core/vocab.py.  Writes nothing (prints the result).

Checks:
1. every part / color / material is in the vocabulary and allowed for that part
2. color and material combine correctly (light wood / dark wood never take a color)
3. the shared prompts (style = "all") in the test set cover every part, color and material of each furniture
4. style-specific prompts use only colors/materials common in that style (warning only)
5. no duplicated combinations, and no holdout prompt repeats a test prompt

Run it again every time you edit a prompt file. Exit code 1 when an error is found.
"""

import argparse
import json
import sys
from collections import Counter

from autocheck.core.vocab import COLORS, MATERIALS, PAIRING, SPEC, STYLE_COMMON

def validate(items, name):
    errors = []
    for it in items:
        pid, parts = it["prompt_id"], SPEC[it["furniture"]]
        for a in it["attributes"]:
            part, color, mat = a["part"], a["color"], a["material"]
            if part not in parts:
                errors.append(f"{pid}: {it['furniture']} has no part '{part}'")
                continue
            _, _, colors, mats = parts[part]
            if color and color not in COLORS:
                errors.append(f"{pid}: '{color}' is not in the color vocabulary")
            elif color and color not in colors:
                errors.append(f"{pid}: {part} cannot be '{color}'")
            if mat and mat not in MATERIALS:
                errors.append(f"{pid}: '{mat}' is not in the material vocabulary")
            elif mat and mat not in mats:
                errors.append(f"{pid}: {part} cannot be made of '{mat}'")
            elif mat and color and color not in PAIRING[mat]:
                hint = "no color allowed" if not PAIRING[mat] else f"allowed: {sorted(PAIRING[mat])}"
                errors.append(f"{pid}: {mat} cannot be '{color}' ({hint})")
    print(f"[{name}] rule errors: {len(errors)}")
    for e in errors:
        print("   ", e)
    return not errors


def coverage(items):
    ok = True
    core = [it for it in items if it["style"] == "all"]
    for furniture, parts in SPEC.items():
        mine = [a for it in core if it["furniture"] == furniture for a in it["attributes"]]
        # colors reachable in this furniture = part colors that pair with at least one of that part's materials
        reachable_colors = {c for p in parts.values() for m in p[3] for c in (p[2] & PAIRING[m])}
        all_mats = set().union(*(p[3] for p in parts.values()))
        miss = {
            "part": set(parts) - {a["part"] for a in mine},
            "color": reachable_colors - {a["color"] for a in mine if a["color"]},
            "material": all_mats - {a["material"] for a in mine if a["material"]},
        }
        counts = Counter(a["part"] for a in mine)
        print(f"{'✅' if not any(miss.values()) else '❌'} {furniture:<10} {dict(counts)}")
        for kind, missing in miss.items():
            if missing:
                ok = False
                print(f"     missing {kind}: {sorted(missing)}")
    return ok


def style_check(items, name):
    warns = []
    for it in items:
        if it["style"] == "all":
            continue
        colors, mats = STYLE_COMMON[it["style"]]
        for a in it["attributes"]:
            if a["color"] and a["color"] not in colors:
                warns.append(f"{it['prompt_id']}: '{a['color']}' is not a common color in {it['style']}")
            if a["material"] and a["material"] not in mats:
                warns.append(f"{it['prompt_id']}: '{a['material']}' is not a common material in {it['style']}")
    print(f"[{name}] style warnings: {len(warns)}")
    for w in warns:
        print("   ", w)


def key(it):
    return (it["furniture"], tuple(sorted((a["part"], a["color"] or "", a["material"] or "") for a in it["attributes"])))


def duplicates(test, hold):
    ok = True
    for name, items in (("test", test), ("holdout", hold)):
        c = Counter(key(it) for it in items if it["format"] == "tag")
        dup = [k for k, n in c.items() if n > 1]
        if dup:
            ok = False
            print(f"[{name}] duplicated combinations: {dup}")
    seen = {key(it) for it in test}
    cross = [it["prompt_id"] for it in hold if key(it) in seen]
    print(f"holdout prompts that repeat a test prompt: {cross or 'none ✅'}")
    return ok and not cross


def summary(items, name):
    print(f"[{name}] {len(items)} prompts")
    for style in ("japandi", "industrial", "glam"):
        n = sum(1 for it in items if it["style"] in ("all", style))
        print(f"    LoRA {style:<10} uses {n} prompts × 3 seeds = {n * 3} images per run")
    c = Counter((it["style"], it["length"], it["format"], it["case"]) for it in items)
    for (s, l, f, k), n in sorted(c.items()):
        print(f"    {s:<10} {l:<6} {f:<4} {k:<12} {n}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--test", default="autocheck/data/test_set.json")
    ap.add_argument("--holdout", default="autocheck/data/holdout_set.json")
    args = ap.parse_args(argv)
    test = json.load(open(args.test))
    hold = json.load(open(args.holdout))
    summary(test, "test")
    summary(hold, "holdout")
    print()
    ok = validate(test, "test") & validate(hold, "holdout")
    print()
    style_check(test, "test")
    style_check(hold, "holdout")
    print("\nCoverage of the shared prompts in the test set:")
    ok &= coverage(test)
    print()
    ok &= duplicates(test, hold)
    print("\nRESULT:", "OK" if ok else "ERRORS FOUND")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
