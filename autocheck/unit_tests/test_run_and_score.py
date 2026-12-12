"""Unit tests for autocheck.dsg.run and autocheck.dsg.score with a fake Qwen (no GPU, no Ollama)."""

import json

import pytest
from PIL import Image

from autocheck.check.run import ask_all, bbox_from_mask, crop_box, load_entries, run
from autocheck.check.score import score, style_group
from autocheck.check.vlm import FakeVLM, parse_answer

QS = [
    {"id": 1, "type": "furniture", "part": None, "value": "nightstand", "text": "Is there a nightstand in the image?", "depends_on": []},
    {"id": 2, "type": "material", "part": "body", "value": "dark wood", "text": "Is the nightstand body made of dark wood?", "depends_on": [1]},
    {"id": 3, "type": "part", "part": "legs", "value": "legs", "text": "Does the nightstand have legs?", "depends_on": [1]},
    {"id": 4, "type": "color", "part": "legs", "value": "black", "text": "Are the nightstand legs black?", "depends_on": [3]},
]


@pytest.mark.parametrize("raw,expected", [("Yes", True), ("yes.", True), ("**No**", False), (" no, it is not", False),
                                          ("I cannot tell", None), ("", None)])
def test_parse_answer(raw, expected):
    assert parse_answer(raw) is expected


def test_children_of_no_are_skipped_and_not_asked():
    vlm = FakeVLM(lambda img, q: "no" if "have legs" in q else "yes")
    res = ask_all(vlm, None, QS)
    assert [r["answer"] for r in res] == [True, True, False, False]
    assert res[3]["skipped"] is True
    assert "Are the nightstand legs black?" not in vlm.calls


def test_missing_furniture_makes_everything_no():
    vlm = FakeVLM(lambda img, q: "no")
    res = ask_all(vlm, None, QS)
    assert [r["answer"] for r in res] == [False] * 4 and len(vlm.calls) == 1


def test_unclear_parent_also_skips_children():
    vlm = FakeVLM(lambda img, q: "maybe" if "have legs" in q else "yes")
    res = ask_all(vlm, None, QS)
    assert res[2]["answer"] is None and res[3]["skipped"] is True


def test_crop_box_adds_margin_and_clamps():
    assert crop_box([100, 100, 200, 300], (1024, 1024), 0.1) == (90, 80, 210, 320)
    assert crop_box([0, 0, 1024, 1024], (1024, 1024), 0.2) == (0, 0, 1024, 1024)
    with pytest.raises(ValueError):
        crop_box([10, 10, 2000, 20], (1024, 1024))


def test_bbox_from_mask(tmp_path):
    m = Image.new("L", (64, 64), 0)
    m.paste(255, (10, 20, 30, 40))
    m.save(tmp_path / "m.png")
    assert bbox_from_mask(str(tmp_path / "m.png")) == [10, 20, 30, 40]


def _entries(tmp_path, n=2):
    entries = []
    for i in range(n):
        p = tmp_path / f"img{i}.png"
        Image.new("RGB", (128, 128), (i * 80, 50, 50)).save(p)
        entries.append({"image_id": f"ns_m1_s{i}", "image": str(p), "prompt_id": "ns_m1", "bbox": [20, 20, 100, 100],
                        "meta": {"furniture": "nightstand", "length": "medium", "format": "tag", "case": "normal",
                                 "seed": i}})
    qfile = tmp_path / "questions.json"
    qfile.write_text(json.dumps({"questions": {"ns_m1": QS}}))
    path = tmp_path / "images.json"
    path.write_text(json.dumps(entries))
    return str(path), str(qfile)


def test_run_saves_answers_and_crops_then_resumes(tmp_path):
    images, qfile = _entries(tmp_path)
    vlm = FakeVLM()
    run(load_entries(images, qfile), vlm, str(tmp_path / "out"), {}, log=lambda *a: None)
    data = json.load(open(tmp_path / "out" / "answers.json"))
    assert set(data["images"]) == {"ns_m1_s0", "ns_m1_s1"}
    assert (tmp_path / "out" / "crops" / "ns_m1_s0.png").exists()
    calls = len(vlm.calls)
    run(load_entries(images, qfile), vlm, str(tmp_path / "out"), {}, log=lambda *a: None)
    assert len(vlm.calls) == calls, "already checked images must not be asked again"


def test_load_entries_reports_problems(tmp_path):
    images, qfile = _entries(tmp_path, 1)
    entries = json.load(open(images))
    entries[0]["prompt_id"] = "unknown"
    (tmp_path / "bad.json").write_text(json.dumps(entries))
    with pytest.raises(SystemExit, match="no questions"):
        load_entries(str(tmp_path / "bad.json"), qfile)


def _answers(values_per_image):
    images = {}
    for i, values in enumerate(values_per_image):
        images[f"ns_m1_s{i}"] = {"prompt_id": "ns_m1", "meta": {"furniture": "nightstand"},
                                 "answers": [{**q, "answer": v, "skipped": False} for q, v in zip(QS, values)]}
    return {"images": images}


def test_score_numbers():
    s = score(_answers([[True, True, True, True], [True, False, True, False]]))
    o = s["overall"]
    assert o["questions_yes"] == 75.0             # 6 of 8
    assert o["mean_image_score"] == 75.0          # (100 + 50) / 2
    assert o["mean_best_of_seeds"] == 100.0
    assert o["prompts_fully_correct_in_some_seed"] == 100.0
    assert s["groups"]["question_type"]["material"] == {"yes": 50.0, "n": 2}
    assert s["groups"]["part"]["nightstand legs"] == {"yes": 75.0, "n": 4}


def test_unclear_counts_as_no_and_is_reported():
    s = score(_answers([[True, None, True, True]]))
    assert s["overall"]["questions_yes"] == 75.0 and s["overall"]["unclear_answers"] == 1


def test_style_groups():
    shared = {"style": "all"}
    color = {"type": "color", "value": "gold"}
    material = {"type": "material", "value": "light wood"}
    assert style_group(shared, "japandi", material) == "in_style"      # light wood is common in japandi
    assert style_group(shared, "japandi", color) == "off_style"        # gold is not
    assert style_group(shared, "glam", color) == "in_style"            # but it is in glam
    assert style_group(shared, "japandi", {"type": "furniture", "value": "bed"}) is None
    assert style_group({"style": "japandi"}, "japandi", color) == "style_common"
    assert style_group({"style": "glam"}, "japandi", color) is None
