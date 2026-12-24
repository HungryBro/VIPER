"""The Frequency Domain nodes (server/algos/frequency/, /api/frequency). Todo C1-C5."""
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
from server.algos.frequency import (
    combine_adapter, common, convolution_adapter, filter_adapter, notch_adapter, spectrum_adapter,
)
from server.algos.frequency.combine_adapter import combine_pixels
from server.algos.frequency.convolution_adapter import convolve_pixels
from server.grading import structure_pct
from server.workflow_runner import WorkflowError
from server.algos.frequency.filter_adapter import filter_pixels
from server.algos.frequency.notch_adapter import notch_pixels
from server.algos.frequency.spectrum_adapter import spectrum_pixels
from server.models import AuditLog
from server.routers import frequency as route
from server.schemas import NODE_RESULT_KIND
from test_lesson_assets import env  # noqa: F401  (a fixture)
from test_reference_runner import set_answer
from test_submissions import graded, inline, save_draft, setup  # noqa: F401  (inline is a fixture)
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


# ---- C2: Frequency Filter ----


def expected_gain(shape, distance, cutoff, order=2) -> float:
    if shape == "ideal":
        return 1.0 if distance <= cutoff else 0.0
    if shape == "gaussian":
        return float(np.exp(-distance ** 2 / (2 * cutoff ** 2)))
    return 1 / (1 + (distance / cutoff) ** (2 * order))


@pytest.mark.parametrize("shape", filter_adapter.SHAPES)
@pytest.mark.parametrize("mode", filter_adapter.MODES)
@pytest.mark.parametrize("width, height", [(128, 128), (120, 75)])
def test_each_mode_and_shape_scales_a_wave_by_its_gain(mode, shape, width, height):
    """A wave at distance 20 on a mean of 128: the filter's gain at 0 scales the mean and its
    gain at 20 the stripes."""
    params = {"mode": mode, "shape": shape, "d0": 10 if mode == "band" else 25}
    if mode == "band":
        params["d1"] = 40
    if shape == "butterworth":
        params["order"] = 2

    def gain(distance):
        low = expected_gain(shape, distance, params["d0"])
        return {"low": low, "high": 1 - low, "band": expected_gain(shape, distance, 40) - low}[mode]

    stripes = wave(width, height, 20, 0).astype(float) - 128
    expected = 128 * gain(0) + stripes * gain(20) + (0 if mode == "low" else 128)

    pixels = filter_pixels(wave(width, height, 20, 0), **params)

    assert pixels.shape == (height, width) and pixels.dtype == np.uint8
    assert np.abs(pixels - np.clip(expected, 0, 255)).max() <= 1


@pytest.mark.parametrize("shape", filter_adapter.SHAPES)
@pytest.mark.parametrize("width, height", [(64, 64), (65, 40)])
def test_low_and_high_of_one_cutoff_add_up_to_the_picture(shape, width, height):
    # Values near the middle, so that neither result is clipped.
    picture = np.random.default_rng(4).integers(100, 157, (height, width), np.uint8)
    params = {"shape": shape, "d0": 9, **({"order": 2} if shape == "butterworth" else {})}

    low = filter_pixels(picture, mode="low", **params).astype(int)
    high = filter_pixels(picture, mode="high", **params).astype(int)

    assert np.abs(low + (high - 128) - picture).max() <= 1


@pytest.mark.parametrize("params, word", [
    ({"d0": 0}, "D0"), ({"d0": -3}, "D0"), ({"d0": float("nan")}, "D0"), ({"d0": float("inf")}, "D0"),
    ({"d0": ""}, "D0"), ({"d0": "abc"}, "D0"), ({"d0": None}, "D0"), ({"d0": 10 ** 400}, "D0"),
    ({"mode": "band", "d0": 40, "d1": 40}, "น้อยกว่า D1"), ({"mode": "band", "d0": 50, "d1": 40}, "น้อยกว่า D1"),
    ({"mode": "band", "d1": float("nan")}, "D1"), ({"mode": "band", "d1": -1}, "D1"),
    ({"shape": "butterworth", "order": 0}, "order"), ({"shape": "butterworth", "order": 1.5}, "order"),
    ({"shape": "butterworth", "order": 21}, "order"), ({"shape": "butterworth", "order": float("nan")}, "order"),
    ({"mode": "both"}, "mode"), ({"shape": "square"}, "shape"),
])
def test_a_setting_in_use_that_cannot_work_is_refused_in_thai(tmp_path, params, word):
    path = tmp_path / "in.png"
    path.write_bytes(png(wave(16, 16, 2, 0)))

    with pytest.raises(ValueError, match=word):
        filter_adapter.run(str(path), str(tmp_path), **params)


def test_what_is_left_in_an_unused_field_does_not_stop_a_run(tmp_path):
    path = tmp_path / "in.png"
    path.write_bytes(png(wave(16, 16, 2, 0)))

    plain = filter_adapter.run(str(path), str(tmp_path))[1]

    assert filter_adapter.run(str(path), str(tmp_path), d1="", order=float("nan"))[1] == plain


@pytest.mark.parametrize("cutoff", [1e-320, 1e308])
@pytest.mark.parametrize("shape", filter_adapter.SHAPES)
def test_an_extreme_cutoff_gives_no_warning_and_no_broken_pixels(shape, cutoff):
    picture = wave(16, 16, 2, 0)

    pixels = filter_pixels(picture, "low", shape, cutoff, order=20)

    # Nothing but the mean passes a tiny cutoff, everything passes a huge one.
    assert np.abs(pixels - (128.0 if cutoff < 1 else picture)).max() <= 1


def test_the_filter_route_refuses_in_thai_never_500(api):
    url = asset(api, png(wave(16, 16, 2, 0)))
    client = api["login"]("learner")

    assert client.post("/api/frequency/filter", json={"image_path": url, "mode": "high"}).status_code == 200
    band = client.post("/api/frequency/filter", json={"image_path": url, "mode": "band", "d0": 9, "d1": 3})
    assert (band.status_code, band.json()["detail"]) == (400, "โหมด band ต้องให้ D0 น้อยกว่า D1")
    for value in ("NaN", "Infinity", "-Infinity"):  # not JSON, but Python's parser takes them
        sent = client.post("/api/frequency/filter", content=f'{{"image_path": "{url}", "d0": {value}}}',
                           headers={"Content-Type": "application/json"})
        assert (sent.status_code, sent.json()["detail"]) == (400, "D0 ต้องเป็นตัวเลขมากกว่า 0")
    assert post_to(api, "learner", "filter", image_path=asset(api, png(wave(8, 8, 1, 0)), hidden=True)).status_code == 404


# ---- C3: Notch Filter ----


def psnr(a, b) -> float:
    return cv2.PSNR(a.astype(np.uint8), b.astype(np.uint8))


def test_notching_a_wave_raises_psnr_by_10_db_or_more():
    y, x = np.mgrid[0:128, 0:160]
    clean = np.full((128, 160), 90.0) + 60 * ((x - 70) ** 2 + (y - 60) ** 2 < 900) + x / 4
    clean = np.rint(clean).astype(np.uint8)
    noisy = np.rint(clean + 30 * np.sin(2 * np.pi * (40 * x / 160 + 25 * y / 128))).astype(np.uint8)

    cleaned = notch_pixels(noisy, [[40, 25]], 3)

    assert cleaned.shape == clean.shape and cleaned.dtype == np.uint8
    assert psnr(cleaned, clean) - psnr(noisy, clean) >= 10


@pytest.mark.parametrize("width, height", [(64, 48), (65, 39)])
def test_a_point_its_mirror_and_a_repeat_are_notched_once(width, height):
    picture = np.random.default_rng(1).integers(60, 196, (height, width), np.uint8)

    once = notch_pixels(picture, [[5, -3]], 4)

    assert not np.array_equal(once, picture)
    for points in ([[-5, 3]], [[5, -3], [-5, 3]], [[5, -3], [5, -3]]):
        assert np.array_equal(notch_pixels(picture, points, 4), once), points


def test_several_points_each_remove_their_own_wave():
    y, x = np.mgrid[0:64, 0:64]
    waves = 128 + 40 * np.sin(2 * np.pi * 10 * x / 64) + 40 * np.sin(2 * np.pi * 12 * y / 64)
    picture = np.rint(waves).astype(np.uint8)

    one = notch_pixels(picture, [[10, 0]], 1.5)
    both = notch_pixels(picture, [[10, 0], [0, 12]], 1.5)

    assert one.std() > 20 and np.abs(both.astype(int) - 128).max() <= 2


def test_a_notch_at_the_edge_wraps_to_the_other_side():
    """u = -32 and u = 32 are one frequency on a picture 64 wide."""
    y, x = np.mgrid[0:64, 0:64]
    picture = (128 + 50 * (-1) ** x).astype(np.uint8)

    assert np.abs(notch_pixels(picture, [[32, 0]], 1).astype(int) - 128).max() <= 1
    assert np.array_equal(notch_pixels(picture, [[32, 0]], 1), notch_pixels(picture, [[-32, 0]], 1))


@pytest.mark.parametrize("params, word", [
    ({}, "อย่างน้อย 1 จุด"), ({"points": []}, "อย่างน้อย 1 จุด"), ({"points": "40,25"}, "อย่างน้อย 1 จุด"),
    ({"points": None}, "อย่างน้อย 1 จุด"), ({"points": [[1, 1]] * 21}, "ไม่เกิน 20"),
    ({"points": [[1]]}, "จุดที่ 1 ต้องมี"), ({"points": [[1, 1], 5]}, "จุดที่ 2 ต้องมี"),
    ({"points": [["", 3]]}, "ตัวเลข"), ({"points": [[1, float("nan")]]}, "ตัวเลข"), ({"points": [[float("inf"), 1]]}, "ตัวเลข"),
    ({"points": [[0, 0]]}, "ความสว่างเฉลี่ย"), ({"points": [[9, 0]]}, "นอกสเปกตรัม"), ({"points": [[0, -7]]}, "นอกสเปกตรัม"),
    ({"points": [[2, 0]], "r": 0}, "รัศมี"), ({"points": [[2, 0]], "r": -1}, "รัศมี"),
    ({"points": [[2, 0]], "r": float("inf")}, "รัศมี"), ({"points": [[2, 0]], "r": ""}, "รัศมี"),
])
def test_points_and_radius_that_cannot_work_are_refused_in_thai(tmp_path, params, word):
    path = tmp_path / "in.png"
    path.write_bytes(png(wave(16, 12, 2, 0)))

    with pytest.raises(ValueError, match=word):
        notch_adapter.run(str(path), str(tmp_path), **params)


@pytest.mark.parametrize("r", [1e-320, 1e308])
def test_an_extreme_radius_gives_no_warning(r):
    pixels = notch_pixels(wave(16, 16, 2, 0), [[2, 0]], r)

    assert pixels.shape == (16, 16) and (np.ptp(pixels) == 0)


def test_the_notch_route_refuses_in_thai_never_500(api):
    url = asset(api, png(wave(16, 16, 2, 0)))

    assert post_to(api, "learner", "notch", image_path=url, points=[[2, 0]]).status_code == 200
    empty = post_to(api, "learner", "notch", image_path=url)
    assert (empty.status_code, empty.json()["detail"]) == (400, "ใส่จุดที่ต้องการลบอย่างน้อย 1 จุด")
    outside = post_to(api, "learner", "notch", image_path=url, points=[[99, 0]])
    assert outside.status_code == 400 and "นอกสเปกตรัม" in outside.json()["detail"]
    hidden = asset(api, png(wave(8, 8, 1, 0)), hidden=True)
    assert post_to(api, "learner", "notch", image_path=hidden, points=[[2, 0]]).status_code == 404


# ---- every node of one picture: the run button, the server and the grade ----


def post_to(api, who, endpoint, **body):
    return api["login"](who).post(f"/api/frequency/{endpoint}", json=body)


# node type: (route, the answer's settings, settings that give another picture)
ONE_PICTURE = {
    "frequency-filter": ("filter", {"mode": "low", "shape": "gaussian", "d0": 12}, {"mode": "low", "shape": "gaussian", "d0": 4}),
    "notch-filter": ("notch", {"points": [[8, 4]], "r": 2}, {"points": [[20, 10]], "r": 2}),
    "gaussian-convolution": ("convolve", {"sigma": 2}, {"sigma": 4}),
}


def striped() -> np.ndarray:
    """Noise with stripes at (8, 4) on it."""
    noise = np.random.default_rng(3).integers(60, 196, (48, 64)).astype(float)
    y, x = np.mgrid[0:48, 0:64]
    return np.clip(np.rint(noise + 50 * np.sin(2 * np.pi * (8 * x / 64 + 4 * y / 48))), 0, 255).astype(np.uint8)


def one_node_answer(lab, kind, params) -> dict:  # noqa: F811
    url = asset(lab, png(striped()))
    return graph([node("img", "image-input", url=url), node("it", kind, params=params)], [edge("img", "it")])


@pytest.mark.parametrize("kind", ONE_PICTURE)
def test_every_node_gives_the_same_pixels_from_the_button_and_the_server(api, kind):
    endpoint, params, _ = ONE_PICTURE[kind]
    workflow = one_node_answer(api, kind, params)
    url = workflow["nodes"][0]["data"]["payload"]["url"]

    pressed = post_to(api, "learner", endpoint, image_path=url, **params)
    assert pressed.status_code == 200, pressed.text
    graded_on = run(api, workflow)["it"]

    assert np.array_equal(
        cv2.imread(utils_io.resolve_image_path(pressed.json()["image_url"]), cv2.IMREAD_UNCHANGED),
        cv2.imread(graded_on.image_path, cv2.IMREAD_UNCHANGED),
    )


@pytest.mark.parametrize("right", [True, False])
@pytest.mark.parametrize("kind", ONE_PICTURE)
def test_every_node_is_graded_by_its_picture(lab, queued_reference_runs, inline, kind, right):  # noqa: F811
    _, params, wrong = ONE_PICTURE[kind]
    body = set_answer(lab, one_node_answer(lab, kind, params))
    assert [(c["kind"], c["node_type"]) for c in body["criteria"] if c["kind"] != "structure"] == [("image", kind)]
    weighted = [{**c, "weight": 100 if c["kind"] == "image" else 0} for c in body["criteria"]]
    setup(lab, queued_reference_runs, answer=one_node_answer(lab, kind, params), criteria=weighted)

    result = graded(lab, [node("mine", kind, params=params if right else wrong)], [edge("img", "mine")])

    assert result["status"] == "done", result
    assert (result["score"] == result["max_score"]) is right, json.dumps(result, ensure_ascii=False)


def test_a_locked_nodes_list_of_points_stays_the_answers(lab, queued_reference_runs):  # noqa: F811
    answer = one_node_answer(lab, "notch-filter", {"points": [[8, 4]], "r": 2})
    setup(lab, queued_reference_runs, answer=answer, states={"img": "locked", "it": "locked"})

    saved = save_draft(lab, [node("it", "notch-filter", params={"points": [[1, 1], [2, 2]], "r": 9})])

    kept = next(n for n in saved["nodes"] if n["id"] == "it")
    assert kept["data"]["payload"]["params"] == {"points": [[8, 4]], "r": 2}


# ---- C4: Fourier Combine ----


def test_the_same_picture_on_both_inputs_comes_back_and_swapping_two_changes_the_result():
    a = np.random.default_rng(5).integers(0, 256, (48, 65), np.uint8)
    b = np.random.default_rng(6).integers(0, 256, (48, 65), np.uint8)

    assert np.abs(combine_pixels(a, a).astype(int) - a).max() <= 1
    assert not np.array_equal(combine_pixels(a, b), combine_pixels(b, a))


def test_the_magnitude_is_the_first_inputs_and_the_phase_the_seconds():
    y, x = np.mgrid[0:64, 0:64]

    def stripes(amplitude, shift):
        return np.rint(128 + amplitude * np.cos(2 * np.pi * 5 * x / 64 + shift)).astype(np.uint8)

    combined = combine_pixels(stripes(40, 0), stripes(100, 2.0))

    assert np.abs(combined.astype(int) - stripes(40, 2.0)).max() <= 2


@pytest.mark.parametrize("other", [(20, 30), (96, 128), (10, 200)])
def test_a_second_picture_of_another_size_is_resized_to_the_first_and_says_so(tmp_path, other):
    first, second = tmp_path / "a.png", tmp_path / "b.png"
    first.write_bytes(png(wave(64, 48, 3, 0)))
    second.write_bytes(png(np.random.default_rng(2).integers(0, 256, other, np.uint8)))

    json_path, out_path = combine_adapter.run(str(first), str(second), str(tmp_path))

    with open(json_path, encoding="utf-8") as handle:
        assert json.load(handle)["resized_from"] == [other[1], other[0]]
    assert cv2.imread(out_path, cv2.IMREAD_UNCHANGED).shape == (48, 64)


def test_each_order_of_two_pictures_has_its_own_result_file(tmp_path):
    first, second = tmp_path / "a.png", tmp_path / "b.png"
    first.write_bytes(png(wave(32, 32, 3, 0)))
    second.write_bytes(png(wave(32, 32, 0, 7)))

    one = combine_adapter.run(str(first), str(second), str(tmp_path))
    other = combine_adapter.run(str(second), str(first), str(tmp_path))

    assert one[1] != other[1]
    with open(one[0], encoding="utf-8") as handle:
        assert "resized_from" not in json.load(handle)


def two_pictures(lab) -> list:  # noqa: F811
    rng = np.random.default_rng(8)
    return [
        node(name, "image-input", url=asset(lab, png(rng.integers(0, 256, (48, 64), np.uint8))))
        for name in ("a", "b")
    ]


def combined(lab, magnitude="a", phase="b", *, pictures) -> dict:  # noqa: F811
    wires = [edge(phase, "it", "input2"), edge(magnitude, "it", "input1")]  # phase drawn first
    return graph([*pictures, node("it", "fourier-combine")], wires)


def test_the_server_reads_the_inputs_by_handle_and_matches_the_button(api):
    pictures = two_pictures(api)
    urls = [picture["data"]["payload"]["url"] for picture in pictures]

    pressed = post_to(api, "learner", "combine", magnitude_path=urls[0], phase_path=urls[1])
    assert pressed.status_code == 200, pressed.text
    graded_on = run(api, combined(api, pictures=pictures))["it"]

    assert np.array_equal(
        cv2.imread(utils_io.resolve_image_path(pressed.json()["image_url"]), cv2.IMREAD_UNCHANGED),
        cv2.imread(graded_on.image_path, cv2.IMREAD_UNCHANGED),
    )


def test_an_input_that_is_missing_or_not_a_picture_fails_with_a_thai_reason(api):
    pictures = two_pictures(api)
    half = graph([*pictures, node("it", "fourier-combine")], [edge("a", "it", "input1")])
    numbers = graph(
        [*pictures, node("s", "sift"), node("it", "fourier-combine")],
        [edge("a", "s"), edge("a", "it", "input1"), edge("s", "it", "input2")],
    )

    with pytest.raises(WorkflowError, match="ครบ"):
        run(api, half)
    with pytest.raises(WorkflowError, match="ต้องเป็นภาพ"):
        run(api, numbers)


@pytest.mark.parametrize("field", ["magnitude_path", "phase_path"])
def test_the_combine_route_hides_a_file_on_either_input(api, field):
    seen, hidden = asset(api, png(wave(8, 8, 1, 0))), asset(api, png(wave(8, 8, 2, 0)), hidden=True)
    body = {"magnitude_path": seen, "phase_path": seen, field: hidden}

    assert post_to(api, "learner", "combine", **body).status_code == 404
    assert post_to(api, "learner", "combine", magnitude_path=seen, phase_path=seen).status_code == 200


def test_structure_tells_the_two_inputs_apart():
    nodes = [node("a", "image-input"), node("f", "frequency-filter"), node("it", "fourier-combine")]
    wires = [edge("a", "f"), edge("a", "it", "input1"), edge("f", "it", "input2")]
    swapped = [edge("a", "f"), edge("a", "it", "input2"), edge("f", "it", "input1")]

    assert structure_pct(graph(nodes, wires), graph(nodes, wires[::-1])) == 100
    assert structure_pct(graph(nodes, wires), graph(nodes, swapped)) < 100


@pytest.mark.parametrize("right", [True, False])
def test_a_combined_picture_is_graded_and_swapped_inputs_do_not_pass(lab, queued_reference_runs, inline, right):  # noqa: F811
    pictures = two_pictures(lab)
    body = set_answer(lab, combined(lab, pictures=pictures))
    weighted = [{**c, "weight": 100 if c["kind"] == "image" else 0} for c in body["criteria"]]
    setup(lab, queued_reference_runs, answer=combined(lab, pictures=pictures), criteria=weighted,
          states={"a": "locked", "b": "locked"})
    order = ("a", "b") if right else ("b", "a")

    result = graded(
        lab, [node("mine", "fourier-combine")],
        [edge(order[0], "mine", "input1"), edge(order[1], "mine", "input2")],
    )

    assert result["status"] == "done", result
    assert (result["score"] == result["max_score"]) is right, json.dumps(result, ensure_ascii=False)


# ---- C5: Gaussian Convolution ----


@pytest.mark.parametrize("sigma", [1, 2.5, 8, 50])
@pytest.mark.parametrize("size", [64, 129])
def test_on_a_square_picture_it_equals_the_gaussian_filter_at_d0_of_n_over_2_pi_sigma(size, sigma):
    picture = np.random.default_rng(9).integers(0, 256, (size, size), np.uint8)

    convolved = convolve_pixels(picture, sigma)
    filtered = filter_pixels(picture, "low", "gaussian", size / (2 * np.pi * sigma))

    assert cv2.PSNR(convolved, filtered) >= 50


def test_it_is_a_convolution_of_the_picture_that_wraps_around_not_a_fourier_transform(monkeypatch):
    def no_transform(*args, **kwargs):
        raise AssertionError("must not go through the Fourier transform")

    for name in ("fft2", "ifft2", "rfft2", "irfft2"):
        monkeypatch.setattr(np.fft, name, no_transform)
    dot = np.zeros((32, 40), np.uint8)
    dot[0, 0] = 255

    blurred = convolve_pixels(dot, 1.5)

    assert blurred[0, 0] == blurred.max() > 10
    assert blurred[0, 1] == blurred[0, -1] == blurred[1, 0] == blurred[-1, 0] > 0


@pytest.mark.parametrize("sigma", [0, -1, 0.99, 50.01, float("nan"), float("inf"), "", "abc", None, 10 ** 400])
def test_a_sigma_out_of_range_is_refused_in_thai(tmp_path, sigma):
    path = tmp_path / "in.png"
    path.write_bytes(png(wave(16, 16, 2, 0)))

    with pytest.raises(ValueError, match="sigma ต้องเป็นตัวเลขตั้งแต่ 1 ถึง 50"):
        convolution_adapter.run(str(path), str(tmp_path), sigma=sigma)


def test_the_convolution_route_refuses_in_thai_and_hides_what_may_not_be_read(api):
    url = asset(api, png(wave(16, 16, 2, 0)))

    assert post_to(api, "learner", "convolve", image_path=url).status_code == 200
    wrong = post_to(api, "learner", "convolve", image_path=url, sigma=0)
    assert (wrong.status_code, wrong.json()["detail"]) == (400, "sigma ต้องเป็นตัวเลขตั้งแต่ 1 ถึง 50")
    hidden = asset(api, png(wave(8, 8, 1, 0)), hidden=True)
    assert post_to(api, "learner", "convolve", image_path=hidden).status_code == 404


def test_every_frequency_transform_waits_its_turn_when_the_picture_is_large(monkeypatch):
    """One large picture at a time, whichever node asks."""
    entered = []

    class Turn:
        def __enter__(self):
            entered.append(True)

        def __exit__(self, *args):
            pass

    picture = wave(16, 16, 2, 0)
    for module in (spectrum_adapter, filter_adapter, notch_adapter, combine_adapter, convolution_adapter):
        monkeypatch.setattr(module, "one_large_at_a_time", lambda pixels: Turn())

    spectrum_adapter.spectrum_pixels(picture, "magnitude")
    filter_pixels(picture, "low", "ideal", 3)
    notch_pixels(picture, [[2, 0]], 1)
    combine_pixels(picture, picture)
    convolve_pixels(picture, 2)

    assert len(entered) == 5
