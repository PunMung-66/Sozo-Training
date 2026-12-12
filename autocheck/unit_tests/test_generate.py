"""Unit tests for autocheck.generate with a stand-in for SDXL (no GPU, no model download)."""

import json

import pytest
from PIL import Image, ImageDraw

from autocheck.generate import generate as G
from autocheck.core.config import load_config


@pytest.fixture
def cfg(tmp_path):
    rooms = tmp_path / "rooms"
    rooms.mkdir()
    bboxes = {}
    for furniture in ("nightstand", "lamp", "bed", "closet"):
        for i in (1, 2, 3):
            name = f"{furniture}_room{i}.png"
            Image.new("RGB", (64, 64), (200, 200, 200)).save(rooms / name)
            bboxes[name] = [8, 16, 40, 56]
    (tmp_path / "rooms.json").write_text(json.dumps(bboxes))
    c = load_config("autocheck/configs/runs/japandi_base.yaml")
    c["data"]["rooms_dir"] = str(rooms)
    c["data"]["rooms_bbox"] = str(tmp_path / "rooms.json")
    c["outputs_dir"] = str(tmp_path / "out")
    return c


def fake_factory(loads):
    def factory(gen_cfg, adapter, scale, device):
        loads.append(adapter)

        def render(room, mask, prompt, seed):
            img = room.copy()
            ImageDraw.Draw(img).rectangle(mask.getbbox(), fill=(seed % 255, 0, 0))
            return img
        return render
    return factory


def quiet(*args):
    pass


def test_plan_uses_shared_and_own_style_prompts(cfg):
    jobs = G.plan(cfg, "test", [42])
    styles = {j["meta"]["style"] for j in jobs}
    assert styles == {"all", "japandi"} and len(jobs) == 48
    assert all(j["prompt"].startswith("japandi, ") for j in jobs)


def test_mask_from_bbox():
    m = G.mask_from_bbox((64, 64), [8, 16, 40, 56])
    assert m.getbbox() == (8, 16, 40, 56)


def test_quick_then_more_seeds_only_makes_missing_images(cfg):
    loads = []
    out = G.generate(cfg, "test", [42], pipeline_factory=fake_factory(loads), log=quiet)
    assert len(json.load(open(out / "images.json"))) == 48
    G.generate(cfg, "test", [42, 123], pipeline_factory=fake_factory(loads), log=quiet)
    assert len(json.load(open(out / "images.json"))) == 96
    G.generate(cfg, "test", [42, 123], pipeline_factory=fake_factory(loads), log=quiet)
    assert loads == [None, None], "nothing new to make -> model must not be loaded"


def test_changed_settings_are_refused(cfg):
    G.generate(cfg, "test", [42], limit=1, pipeline_factory=fake_factory([]), log=quiet)
    cfg["generation"]["steps"] = 30
    with pytest.raises(SystemExit, match="different settings"):
        G.generate(cfg, "test", [42], limit=1, pipeline_factory=fake_factory([]), log=quiet)


def test_missing_room_bbox_is_reported(cfg, tmp_path):
    (tmp_path / "rooms.json").write_text(json.dumps({"bed_room1.png": [0, 0, 10, 10]}))
    with pytest.raises(SystemExit, match="no bbox for room"):
        G.plan(cfg, "test", [42])


def test_bbox_outside_image_is_reported(cfg, tmp_path):
    rooms = json.load(open(tmp_path / "rooms.json"))
    rooms["bed_room1.png"] = [0, 0, 500, 500]
    (tmp_path / "rooms.json").write_text(json.dumps(rooms))
    with pytest.raises(SystemExit, match="outside the image"):
        G.plan(cfg, "test", [42])


def test_missing_adapter_is_reported(cfg):
    cfg["run"]["adapter"] = "adapters/nope.safetensors"
    with pytest.raises(SystemExit, match="Adapter not found"):
        G.generate(cfg, "test", [42], pipeline_factory=fake_factory([]), log=quiet)


def test_holdout_goes_to_its_own_folder(cfg):
    out = G.generate(cfg, "holdout", [42], dry_run=True, log=quiet)
    assert out.name == "japandi_base_holdout"


def test_run_folder_config_tells_check_what_to_use(cfg):
    import yaml

    out = G.generate(cfg, "test", [42], limit=1, pipeline_factory=fake_factory([]), log=quiet)
    c = yaml.safe_load(open(out / "config.yaml"))
    assert c["kind"] == "generate" and c["style"] == "japandi" and c["questions"] == "autocheck/data/questions.json"
    out_h = G.generate(cfg, "holdout", [42], limit=1, pipeline_factory=fake_factory([]), log=quiet)
    assert yaml.safe_load(open(out_h / "config.yaml"))["questions"] == "autocheck/data/holdout_questions.json"


def test_full_images_and_room_image_are_recorded(cfg):
    out = G.generate(cfg, "test", [42], limit=1, pipeline_factory=fake_factory([]), log=quiet)
    entry = json.load(open(out / "images.json"))[0]
    assert Image.open(entry["image"]).size == (64, 64), "the full image is saved, not a crop"
    assert entry["meta"]["room_image"].endswith(entry["meta"]["room"])
