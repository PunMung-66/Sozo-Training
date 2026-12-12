"""Unit tests for autocheck.dsg.questions. Run: python -m pytest autocheck/unit_tests"""

import json

from autocheck.prepare.questions import build, questions_for


def texts(qs):
    return [q["text"] for q in qs]


def test_short_prompt_uses_furniture_name():
    qs = questions_for("closet", [{"part": "body", "color": "brown", "material": None}])
    assert texts(qs) == ["Is there a closet in the image?", "Is the closet brown?"]
    assert qs[1]["depends_on"] == [1]


def test_main_part_is_named_when_other_parts_appear():
    qs = questions_for("bed", [{"part": "frame", "color": None, "material": "light wood"},
                               {"part": "bedding", "color": "beige", "material": "fabric"}])
    assert texts(qs)[1:] == ["Is the bed frame made of light wood?", "Is the bedding beige?",
                             "Is the bedding made of fabric?"]


def test_wood_has_no_color_question():
    qs = questions_for("nightstand", [{"part": "body", "color": None, "material": "dark wood"}])
    assert [q["type"] for q in qs] == ["furniture", "material"]


def test_optional_part_gets_existence_question_and_children_depend_on_it():
    qs = questions_for("nightstand", [{"part": "body", "color": None, "material": "dark wood"},
                                      {"part": "legs", "color": "black", "material": "metal"}])
    legs = [q for q in qs if q["part"] == "legs"]
    assert legs[0]["text"] == "Does the nightstand have legs?" and legs[0]["type"] == "part"
    assert legs[1]["text"] == "Are the nightstand legs black?"
    assert legs[1]["depends_on"] == [legs[0]["id"]] and legs[2]["depends_on"] == [legs[0]["id"]]


def test_singular_optional_part_gets_article():
    qs = questions_for("lamp", [{"part": "arm", "color": "gold", "material": "metal"}])
    assert "Does the lamp have an arm?" in texts(qs)
    assert "Is the lamp arm gold?" in texts(qs)


def test_every_real_prompt_builds_valid_questions():
    for path in ("autocheck/data/test_set.json", "autocheck/data/holdout_set.json"):
        items = json.load(open(path))
        bank = build(items)
        assert len(bank) == len(items)
        for pid, qs in bank.items():
            ids = [q["id"] for q in qs]
            assert ids == list(range(1, len(qs) + 1)), pid
            assert qs[0]["type"] == "furniture" and qs[0]["depends_on"] == []
            for q in qs:
                assert all(p < q["id"] for p in q["depends_on"]), f"{pid} q{q['id']} depends on a later question"
                assert q["text"].endswith("?")


def test_free_form_prompt_gets_same_questions_as_its_pair():
    items = {it["prompt_id"]: it for it in json.load(open("autocheck/data/test_set.json"))}
    bank = build(items.values())
    pairs = [(pid, it["pair_id"]) for pid, it in items.items() if it.get("pair_id")]
    assert pairs
    for free, tag in pairs:
        assert bank[free] == bank[tag]


def test_frozen_question_files_match_the_generator():
    """questions.json must still match the prompts; regenerate with --force if prompts changed."""
    for src, frozen in (("autocheck/data/test_set.json", "autocheck/data/questions.json"),
                        ("autocheck/data/holdout_set.json", "autocheck/data/holdout_questions.json")):
        assert json.load(open(frozen))["questions"] == build(json.load(open(src)))
