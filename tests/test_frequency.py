"""The Frequency Domain nodes (server/algos/frequency/, /api/frequency). Todo C1: Fourier Spectrum."""
import json
import os
import threading
import time

os.environ["AUTO_CREATE_TABLES"] = "false"

import cv2
import numpy as np
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from server import utils_io
from server.algos.frequency import common, spectrum_adapter
from server.algos.frequency.spectrum_adapter import spectrum_pixels
from server.models import AuditLog
from server.routers import frequency as route
from server.schemas import NODE_RESULT_KIND
from test_lesson_assets import env  # noqa: F401  (a fixture)
from test_reference_runner import set_answer
from test_submissions import graded, inline, setup  # noqa: F401  (inline is a fixture)
from test_workflow_runner import asset, edge, graph, lab, node, run  # noqa: F401  (lab is a fixture)

SPECTRUM_URL = "/api/frequency/spectrum"


def wave(width, height, u, v, shift=0.0) -> np.ndarray:
    """Stripes of u cycles across the picture and v down it."""
    y, x = np.mgrid[0:height, 0:width]
    return np.rint(128 + 100 * np.cos(2 * np.pi * (u * x / width + v * y / height) + shift)).astype(np.uint8)


def brightest(pixels: np.ndarray, count: int) -> set:
    """(u, v) of the `count` brightest points, the centre taken as (0, 0)."""
    height, width = pixels.shape
    order = np.argsort(pixels, axis=None)[::-1][:count]
    return {(int(x) - width // 2, int(y) - height // 2) for y, x in zip(*np.unravel_index(order, pixels.shape))}


def png(pixels: np.ndarray, ext=".png") -> bytes:
    return cv2.imencode(ext, pixels)[1].tobytes()


# ---- the calculation ----

@pytest.mark.parametrize("width, height, u, v", [(64, 64, 5, 0), (96, 48, 7, 3), (65, 33, 4, -6), (31, 80, 0, 9)])
def test_a_wave_is_bright_at_its_own_frequency(width, height, u, v):
    pixels = spectrum_pixels(wave(width, height, u, v), "magnitude")

    assert pixels.shape == (height, width) and pixels.dtype == np.uint8
    assert brightest(pixels, 3) == {(0, 0), (u, v), (-u, -v)}


@pytest.mark.parametrize("shape", [(32, 32), (33, 57)])
def test_a_flat_picture_has_only_the_centre(shape):
    flat = np.full(shape, 90, np.uint8)
    magnitude = spectrum_pixels(flat, "magnitude")

    assert magnitude[shape[0] // 2, shape[1] // 2] == 255 and np.count_nonzero(magnitude) == 1
    assert np.all(spectrum_pixels(flat, "phase") == 128)  # phase 0 everywhere
    assert not spectrum_pixels(np.zeros(shape, np.uint8), "magnitude").any()


def test_the_phase_of_a_shifted_wave():
    pixels = spectrum_pixels(wave(64, 64, 4, 0, shift=np.pi / 2), "phase")

    # +pi/2 at (4, 0) and -pi/2 at (-4, 0): three quarters and one quarter of the way from -pi to pi.
    assert abs(int(pixels[32, 36]) - 191) <= 1 and abs(int(pixels[32, 28]) - 64) <= 1


@pytest.mark.parametrize("ext, pixels", [
    (".png", wave(40, 30, 3, 0)),
    (".png", cv2.cvtColor(wave(40, 30, 3, 0), cv2.COLOR_GRAY2BGR)),
    (".png", np.dstack([cv2.cvtColor(wave(40, 30, 3, 0), cv2.COLOR_GRAY2BGR), np.full((30, 40), 7, np.uint8)])),
    (".png", wave(40, 30, 3, 0).astype(np.uint16) * 257),
], ids=["gray", "colour", "transparent", "16-bit"])
def test_every_kind_of_picture_is_read_as_grayscale(tmp_path, ext, pixels):
    path = tmp_path / f"in{ext}"
    path.write_bytes(png(pixels, ext))

    assert np.array_equal(common.read_gray(str(path)), wave(40, 30, 3, 0))


def test_colour_is_weighted_like_the_other_nodes(tmp_path):
    path = tmp_path / "colour.png"
    colour = np.random.default_rng(1).integers(0, 256, (20, 30, 3), np.uint8)
    path.write_bytes(png(colour))

    assert np.array_equal(common.read_gray(str(path)), cv2.cvtColor(colour, cv2.COLOR_BGR2GRAY))


@pytest.mark.parametrize("view", spectrum_adapter.VIEWS)
def test_the_same_input_and_settings_give_the_same_pixels(tmp_path, view):
    path = tmp_path / "in.png"
    path.write_bytes(png(np.random.default_rng(2).integers(0, 256, (41, 50), np.uint8)))

    first, second = (spectrum_adapter.run(str(path), str(tmp_path / name), view=view)[1] for name in "ab")

    assert np.array_equal(cv2.imread(first, cv2.IMREAD_UNCHANGED), cv2.imread(second, cv2.IMREAD_UNCHANGED))
    assert cv2.imread(first, cv2.IMREAD_UNCHANGED).shape == (41, 50)


def test_only_one_large_picture_is_transformed_at_a_time(monkeypatch):
    monkeypatch.setattr(common, "LARGE_PIXELS", 100)
    fft2, release, entered = np.fft.fft2, threading.Event(), []

    def held(values):
        entered.append(values.size)
        if values.size > 100:
            release.wait(10)
        return fft2(values)

    monkeypatch.setattr(np.fft, "fft2", held)

    def start(side):
        picture = np.zeros((side, side), np.uint8)
        thread = threading.Thread(target=spectrum_pixels, args=(picture, "magnitude"), daemon=True)
        thread.start()
        return thread

    large = [start(20), start(20)]
    time.sleep(0.3)
    assert entered == [400]  # the second large one waits
    start(8).join(2)
    assert entered == [400, 64] and not release.is_set()  # a small one does not
    release.set()
    for thread in large:
        thread.join(5)
    assert entered == [400, 64, 400]


def test_the_result_json_stands_for_the_picture(tmp_path, monkeypatch):
    monkeypatch.setattr(utils_io, "OUT", os.path.realpath(tmp_path))
    path = tmp_path / "in.png"
    path.write_bytes(png(wave(16, 16, 2, 0)))

    json_path, picture = spectrum_adapter.run(str(path), str(tmp_path))
    again = spectrum_adapter.run(json_path, str(tmp_path), view="phase")[1]

    assert np.array_equal(cv2.imread(again, 0), spectrum_pixels(cv2.imread(picture, 0), "phase"))


@pytest.mark.parametrize("data, message", [
    (png(np.zeros((4001, 4000), np.uint8)), common.TOO_LARGE),
    (b"not a picture", common.UNREADABLE),
    (png(wave(40, 30, 3, 0))[:60], common.UNREADABLE),
], ids=["too-large", "not-a-picture", "broken"])
def test_a_picture_that_cannot_be_used_is_refused_in_thai(tmp_path, data, message):
    path = tmp_path / "in.png"
    path.write_bytes(data)

    with pytest.raises(ValueError, match=message):
        spectrum_adapter.run(str(path), str(tmp_path))


def test_exactly_the_limit_is_read(tmp_path):
    path = tmp_path / "in.png"
    path.write_bytes(png(np.zeros((4000, 4000), np.uint8)))

    assert common.read_gray(str(path)).shape == (4000, 4000)


# ---- the route ----

@pytest.fixture
def api(lab, monkeypatch):  # noqa: F811
    monkeypatch.setattr(route, "OUT", utils_io.OUT)
    return lab


def post(api, who, **body):
    return api["login"](who).post(SPECTRUM_URL, json=body)


def test_the_route_runs_a_lesson_file_and_is_audited(api):
    url = asset(api, png(wave(96, 48, 7, 3)))

    response = post(api, "learner", image_path=url)

    assert response.status_code == 200, response.text
    body = response.json()
    assert (body["width"], body["height"]) == (96, 48) and body["image_url"].startswith("/static/")
    assert brightest(cv2.imread(utils_io.resolve_image_path(body["image_url"]), 0), 3) == {(0, 0), (7, 3), (-7, -3)}
    with Session(api["engine"]) as db:
        assert db.scalar(select(AuditLog.target_id).where(AuditLog.action == "processing.run")) == "frequency.spectrum"


def test_the_route_refuses_files_the_caller_may_not_read(api):
    hidden = asset(api, png(wave(16, 16, 2, 0)), hidden=True)

    assert post(api, "learner", image_path=hidden).status_code == 404
    assert post(api, "a", image_path=hidden).status_code == 200
    assert post(api, None, image_path=hidden).status_code == 401
    assert post(api, "learner", image_path="/etc/hosts").status_code == 404
    assert post(api, "learner", image_path="/static/uploads/missing.png").status_code == 404


def test_the_route_answers_4xx_in_thai_never_500(api):
    os.makedirs(os.path.join(utils_io.OUT, "uploads"))
    broken = os.path.join(utils_io.OUT, "uploads", "broken.png")
    with open(broken, "wb") as handle:
        handle.write(b"not a picture")

    response = post(api, "learner", image_path="/static/uploads/broken.png")
    assert (response.status_code, response.json()["detail"]) == (400, common.UNREADABLE)
    assert post(api, "learner", image_path="/static/uploads/broken.png", view="both").status_code == 422


# ---- the Lab ----

def spectrum_answer(lab, view="magnitude") -> dict:  # noqa: F811
    url = asset(lab, png(np.random.default_rng(3).integers(0, 256, (48, 64), np.uint8)))
    return graph(
        [node("img", "image-input", url=url), node("spec", "fourier-spectrum", params={"view": view})],
        [edge("img", "spec")],
    )


@pytest.mark.parametrize("view", spectrum_adapter.VIEWS)
def test_the_run_button_and_the_server_give_the_same_pixels(api, view):
    workflow = spectrum_answer(api, view)
    url = workflow["nodes"][0]["data"]["payload"]["url"]

    pressed = post(api, "learner", image_path=url, view=view).json()["image_url"]
    graded_on = run(api, workflow)["spec"]

    assert graded_on.image_path == graded_on.preview_path
    assert np.array_equal(
        cv2.imread(utils_io.resolve_image_path(pressed), cv2.IMREAD_UNCHANGED),
        cv2.imread(graded_on.image_path, cv2.IMREAD_UNCHANGED),
    )


@pytest.mark.parametrize("view, full", [("magnitude", True), ("phase", False)])
def test_an_answer_with_this_node_gets_an_image_criterion(lab, queued_reference_runs, inline, view, full):  # noqa: F811
    assert NODE_RESULT_KIND["fourier-spectrum"] == "image"
    body = set_answer(lab, spectrum_answer(lab))
    assert [(c["kind"], c["metric"], c["node_type"]) for c in body["criteria"] if c["kind"] != "structure"] == [
        ("image", "psnr", "fourier-spectrum")
    ]
    weighted = [{**c, "weight": 100 if c["kind"] == "image" else 0} for c in body["criteria"]]
    setup(lab, queued_reference_runs, answer=spectrum_answer(lab), criteria=weighted)

    result = graded(lab, [node("mine", "fourier-spectrum", params={"view": view})], [edge("img", "mine")])

    assert result["status"] == "done", result
    assert (result["score"] == result["max_score"]) is full, json.dumps(result, ensure_ascii=False)
