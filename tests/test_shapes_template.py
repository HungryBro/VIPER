"""The shipped Shapes training Template (Q89) and the script that updates it in a database (Q97)."""

import copy
import json
import sys
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from server.models import Base, Template
from server.official_templates import SEED_FILE, ensure_official_template_records

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from make_shapes_samples import NEW_IMAGES, make  # noqa: E402
from migrate_shapes_template import KEY, OLD_FILE, migrate  # noqa: E402

SHAPES = ROOT / "outputs" / "samples" / "shapes-yolo"
NEW = next(e["workflow"] for e in json.loads(SEED_FILE.read_text(encoding="utf-8")) if e["official_key"] == KEY)
OLD_SEEDS = json.loads(OLD_FILE.read_text(encoding="utf-8"))
OLD = OLD_SEEDS[-1]  # the one just before Q89


def payloads(workflow):
    return {node["type"]: node["data"]["payload"] for node in workflow["nodes"]}


def test_the_seed_uses_every_sample_picture_with_its_labels():
    seed = payloads(NEW)
    images = seed["multi-image-input"]["dataset_images"]
    boxes = seed["yolo-dataset"]["annotations_by_image"]

    assert sorted(image["name"] for image in images) == sorted(path.name for path in SHAPES.glob("*.jpg"))
    assert len(images) == 30 and set(boxes) == {image["path"] for image in images}
    assert images[:9] == payloads(OLD)["multi-image-input"]["dataset_images"]
    assert seed["yolo-train"]["params"]["epochs"] == 30
    for image in images:
        lines = (SHAPES / "labels" / image["name"].replace(".jpg", ".txt")).read_text().split("\n")
        expected = [
            (int(c), float(cx) - float(w) / 2, float(cy) - float(h) / 2, float(w), float(h))
            for c, cx, cy, w, h in (line.split() for line in lines if line)
        ]
        got = [tuple(box[k] for k in ("class_id", "x", "y", "width", "height")) for box in boxes[image["path"]]]
        assert got == [pytest.approx(row, abs=2e-6) for row in expected], image["name"]


def test_the_sample_script_is_repeatable_and_writes_only_new_names(tmp_path):
    assert make(tmp_path) == NEW_IMAGES
    assert sorted(path.stem for path in tmp_path.glob("*.jpg")) == sorted(NEW_IMAGES)
    for name in NEW_IMAGES:
        assert (tmp_path / "labels" / f"{name}.txt").read_text() == (SHAPES / "labels" / f"{name}.txt").read_text()


@pytest.fixture()
def engine():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        ensure_official_template_records(db)
    return engine


def stored(engine, change=None):
    """The Template's (workflow, updated_at); `change` replaces the workflow first."""
    with Session(engine) as db:
        template = db.scalar(select(Template).where(Template.official_key == KEY))
        if change is not None:
            template.workflow = change
            db.commit()
        return template.workflow, template.updated_at


def test_a_new_database_gets_the_new_workflow_and_needs_no_migration(engine):
    assert stored(engine)[0] == NEW
    assert migrate(engine, dry_run=False) == "current"


def test_the_old_seeds_are_the_100_and_10_epoch_ones():
    assert [payloads(seed)["yolo-train"]["params"]["epochs"] for seed in OLD_SEEDS] == [100, 10]


@pytest.mark.parametrize("old", OLD_SEEDS, ids=["100-epochs", "10-epochs"])
def test_the_untouched_old_workflow_is_replaced_only_without_dry_run(engine, old):
    before = stored(engine, change=old)

    assert migrate(engine, dry_run=True) == "replaced"
    assert stored(engine) == before
    assert migrate(engine, dry_run=False) == "replaced"
    assert stored(engine)[0] == NEW
    assert migrate(engine, dry_run=False) == "current"


@pytest.mark.parametrize("old", OLD_SEEDS, ids=["100-epochs", "10-epochs"])
@pytest.mark.parametrize("edit", ["epochs", "float", "position"])
def test_a_workflow_an_admin_changed_is_left_alone(engine, edit, old):
    changed = copy.deepcopy(old)
    if edit == "position":
        changed["nodes"][0]["position"]["x"] += 1
    else:
        params = payloads(changed)["yolo-train"]["params"]
        params["epochs"] = 50 if edit == "epochs" else float(params["epochs"])
    before = stored(engine, change=changed)

    assert migrate(engine, dry_run=False) == "edited"
    assert stored(engine) == before
