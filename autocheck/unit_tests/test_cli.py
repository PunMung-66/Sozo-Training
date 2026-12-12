"""The main command: python -m autocheck <prompts|pilot|generate|check|report|list> (fake Qwen, no GPU)."""

import json

import pytest
import yaml
from PIL import Image

from autocheck.__main__ import main
from autocheck.core import paths as P


@pytest.fixture
def outputs(tmp_path, monkeypatch):
    """Send outputs/autocheck to a temp folder."""
    monkeypatch.setattr(P, "outputs_root", lambda cfg=None: tmp_path / "outputs")
    return tmp_path / "outputs"


def make_run_folder(root, name="hand", style="japandi"):
    """A run folder like generate would make, with 2 tiny images."""
    folder = root / name
    (folder / "images").mkdir(parents=True)
    entries = []
    for seed in (42, 123):
        img = folder / "images" / f"ns_m1_s{seed}.png"
        Image.new("RGB", (64, 64), (120, 80, 40)).save(img)
        entries.append({"image_id": f"ns_m1_s{seed}", "image": str(img), "prompt_id": "ns_m1", "bbox": [8, 8, 56, 56],
                        "meta": {"seed": seed, "style": "all", "furniture": "nightstand", "length": "medium",
                                 "format": "tag", "case": "normal"}})
    (folder / "images.json").write_text(json.dumps(entries))
    (folder / "config.yaml").write_text(yaml.safe_dump(
        {"kind": "generate", "style": style, "questions": "autocheck/data/questions.json", "score_by": []}))
    return folder


def test_check_then_report_by_run_name(outputs, capsys):
    folder = make_run_folder(outputs)
    assert main(["check", "hand", "--backend", "fake"]) == 0
    scores = json.load(open(folder / "scores.json"))
    assert scores["overall"]["images"] == 2 and "style_group" in scores["groups"]   # style came from config.yaml
    assert (folder / "crops" / "ns_m1_s42.png").exists()
    assert main(["report", "hand"]) == 0
    assert (folder / "review.html").exists()
    assert main(["list"]) == 0
    assert "hand" in capsys.readouterr().out


def test_check_accepts_a_folder_path(outputs, tmp_path):
    folder = make_run_folder(tmp_path / "elsewhere")
    assert main(["check", str(folder), "--backend", "fake"]) == 0
    assert (folder / "answers.json").exists()


def test_check_without_images_json_explains_what_to_do(outputs):
    with pytest.raises(SystemExit, match="Make it first"):
        main(["check", "nothing_here", "--backend", "fake"])


def test_unknown_run_file_lists_available_runs(outputs):
    with pytest.raises(SystemExit, match="Available runs: .*japandi_base"):
        main(["generate", "japandi_run99"])


def test_pilot_uses_questions_file_like_a_real_run(outputs, tmp_path):
    results = tmp_path / "Result"
    for folder, size in (("flux_1024p", 1024), ("sdxl_1024p", 1024), ("kandinsky_512p", 512)):
        (results / folder).mkdir(parents=True)
        for name in ("1_L1", "2_L2", "3_L2", "4_L1", "5_L2", "6_L1", "7_L2", "8_L1", "9_L2"):
            Image.new("RGB", (size, size)).save(results / folder / f"{name}.png")
    assert main(["pilot", "--results-dir", str(results)]) == 0
    entries = json.load(open(outputs / "pilot" / "images.json"))
    assert len(entries) == 27 and all("questions" not in e for e in entries)
    assert yaml.safe_load(open(outputs / "pilot" / "config.yaml"))["questions"] == "autocheck/pilot/questions.json"
