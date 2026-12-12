"""Unit tests for autocheck.dsg.review."""

import json

from autocheck.report.review import agreement, build_html


def answers():
    q = lambda i, t, ans, skipped=False: {"id": i, "type": t, "text": f"q{i}?", "answer": ans, "raw": "x",
                                          "skipped": skipped}
    return {"meta": {}, "images": {
        "a": {"image": "a.png", "prompt_id": "p", "meta": {"verdict": "Pass"},
              "answers": [q(1, "furniture", True), q(2, "color", True), q(3, "material", False)]},
        "b": {"image": "b.png", "prompt_id": "p", "meta": {"verdict": "Fail"},
              "answers": [q(1, "furniture", False), q(2, "color", False, skipped=True)]},
    }}


def test_agreement_counts_only_reviewed_and_asked_questions():
    r = agreement(answers(), {"reviewed": ["a", "b"], "marked": {"a": [2]}})
    assert r["questions_checked"] == 4          # a: 3 asked, b: 1 asked (q2 was skipped)
    assert r["qwen_wrong"] == 1 and r["agreement"] == 75.0
    assert r["by_question_type"]["color"] == {"agreement": 0.0, "n": 1}


def test_unreviewed_images_are_ignored():
    r = agreement(answers(), {"reviewed": ["a"], "marked": {"b": [1]}})
    assert r["questions_checked"] == 3 and r["qwen_wrong"] == 0


def test_html_contains_every_image(tmp_path):
    (tmp_path / "answers.json").write_text(json.dumps(answers()))
    html = build_html(tmp_path)
    assert '"id": "a"' in html and '"id": "b"' in html and "</script>" in html
