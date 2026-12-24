"""Notch Filter: removes chosen frequencies with Gaussian notches. A point (u, v) is a place on the
spectrum, in pixels from its centre, u to the right and v down. Its mirror (-u, -v) goes with it.

    gain = product over the notched places of 1 - exp(-d^2 / (2 r^2)), d = distance to the place"""
from typing import Tuple

import numpy as np

from server.algos.frequency.common import (
    cached_picture, finite_number, one_large_at_a_time, positive_number, read_gray, to_picture,
)
from server.algos.inputs import image_input

MAX_POINTS = 20


def checked_points(points) -> list:
    """The points as [u, v] pairs of numbers, refusing a list that cannot work on any picture."""
    if not isinstance(points, (list, tuple)) or not points:
        raise ValueError("ใส่จุดที่ต้องการลบอย่างน้อย 1 จุด")
    if len(points) > MAX_POINTS:
        raise ValueError(f"ใส่จุดได้ไม่เกิน {MAX_POINTS} จุด")
    checked = []
    for number, point in enumerate(points, start=1):
        if not (isinstance(point, (list, tuple)) and len(point) == 2):
            raise ValueError(f"จุดที่ {number} ต้องมีค่า u และ v")
        u, v = (finite_number(value) for value in point)
        if np.isnan(u) or np.isnan(v):
            raise ValueError(f"จุดที่ {number}: u และ v ต้องเป็นตัวเลข")
        if u == 0 and v == 0:
            raise ValueError(f"จุดที่ {number}: (0, 0) คือค่าความสว่างเฉลี่ยของภาพ ลบไม่ได้")
        checked.append([u, v])
    return checked


def _places(points: list, width: int, height: int) -> set:
    """Every place to notch, once: the points and their mirrors, on a spectrum that wraps around."""
    places = set()
    for number, (u, v) in enumerate(points, start=1):
        if abs(u) > width // 2 or abs(v) > height // 2:
            raise ValueError(
                f"จุดที่ {number} อยู่นอกสเปกตรัม: u ต้องอยู่ในช่วง ±{width // 2} และ v อยู่ในช่วง ±{height // 2}"
            )
        places.add((u % width, v % height))
        places.add((-u % width, -v % height))
    return places


def notch_pixels(gray: np.ndarray, points: list, r: float) -> np.ndarray:
    height, width = gray.shape
    places = _places(points, width, height)
    with one_large_at_a_time(gray.size):
        return _transform(gray, places, r)


def _transform(gray, places, r) -> np.ndarray:
    height, width = gray.shape

    def bell(frequencies: np.ndarray, centre: float, period: int) -> np.ndarray:
        offset = (frequencies - centre + period / 2) % period - period / 2
        return np.exp(-((offset / r) ** 2) / 2)

    across = np.arange(width // 2 + 1)
    down = np.arange(height)
    gain = np.ones((height, width // 2 + 1))
    with np.errstate(over="ignore"):  # a tiny radius sends the ratio to infinity, and the bell to 0
        for u, v in places:
            # exp(-(du^2 + dv^2) / 2r^2) is the product of one bell along each axis.
            gain *= 1 - np.outer(bell(down, v, height), bell(across, u, width))
    return to_picture(np.fft.irfft2(np.fft.rfft2(gray) * gain, s=gray.shape))


def run(image_path: str, out_root: str, *, points=(), r=3) -> Tuple[str, str]:
    """Returns (result JSON, picture)."""
    params = {"points": checked_points(points), "r": positive_number(r, "รัศมี r")}
    image_path = image_input(image_path, "Notch Filter")
    return cached_picture(
        out_root, "notch", "NotchFilter", [image_path], params,
        lambda: (notch_pixels(read_gray(image_path), **params), {}),
    )
