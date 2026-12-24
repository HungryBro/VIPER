"""Frequency Filter: low, high or band pass in the frequency domain, ideal, Gaussian or
Butterworth. D is the distance in pixels from the centre of the spectrum.

    low(D0):  ideal D <= D0, Gaussian exp(-D^2 / (2 D0^2)), Butterworth 1 / (1 + (D/D0)^(2n))
    high(D0): 1 - low(D0)
    band:     low(D1) - low(D0)

High and band results lie around zero, so 128 is added to show their negative side."""
from typing import Optional, Tuple

import numpy as np

from server.algos.frequency.common import (
    cached_picture, finite_number, one_large_at_a_time, positive_number, read_gray, to_picture,
)
from server.algos.inputs import image_input

MODES = ("low", "high", "band")
SHAPES = ("ideal", "gaussian", "butterworth")
MAX_ORDER = 20


def _low_pass(distance: np.ndarray, cutoff: float, shape: str, order: Optional[int]) -> np.ndarray:
    if shape == "ideal":
        return (distance <= cutoff).astype(np.float64)
    ratio = distance / cutoff
    if shape == "gaussian":
        return np.exp(-(ratio ** 2) / 2)
    return 1 / (1 + ratio ** (2 * order))


def filter_pixels(
    gray: np.ndarray, mode: str, shape: str, d0: float, d1: Optional[float] = None, order: Optional[int] = None,
) -> np.ndarray:
    with one_large_at_a_time(gray.size):
        return _transform(gray, mode, shape, d0, d1, order)


def _transform(gray, mode, shape, d0, d1, order) -> np.ndarray:
    height, width = gray.shape
    # Distance from zero frequency at every place of rfft2's half spectrum.
    across = np.arange(width // 2 + 1)
    down = np.minimum(np.arange(height), height - np.arange(height))
    distance = np.hypot(across[None, :], down[:, None])
    with np.errstate(over="ignore"):  # a tiny cutoff sends the ratio to infinity, and the gain to 0
        gain = _low_pass(distance, d0, shape, order)
        if mode == "high":
            gain = 1 - gain
        elif mode == "band":
            gain = _low_pass(distance, d1, shape, order) - gain
    filtered = np.fft.irfft2(np.fft.rfft2(gray) * gain, s=gray.shape)
    return to_picture(filtered, 0 if mode == "low" else 128)


def run(
    image_path: str, out_root: str, *, mode: str = "low", shape: str = "gaussian", d0=30, d1=60, order=2,
) -> Tuple[str, str]:
    """Returns (result JSON, picture). d1 is read only in band mode and order only for Butterworth,
    so what is left in an unused field does not stop a run."""
    if mode not in MODES:
        raise ValueError(f"mode ต้องเป็น {' หรือ '.join(MODES)}")
    if shape not in SHAPES:
        raise ValueError(f"shape ต้องเป็น {' หรือ '.join(SHAPES)}")
    params = {"mode": mode, "shape": shape, "d0": positive_number(d0, "D0")}
    if mode == "band":
        params["d1"] = positive_number(d1, "D1")
        if params["d0"] >= params["d1"]:
            raise ValueError("โหมด band ต้องให้ D0 น้อยกว่า D1")
    if shape == "butterworth":
        number = finite_number(order)
        if not (number.is_integer() and 1 <= number <= MAX_ORDER):
            raise ValueError(f"order ต้องเป็นจำนวนเต็มตั้งแต่ 1 ถึง {MAX_ORDER}")
        params["order"] = int(number)
    image_path = image_input(image_path, "Frequency Filter")
    return cached_picture(
        out_root, "filter", "FrequencyFilter", [image_path], params,
        lambda: (filter_pixels(read_gray(image_path), **params), {}),
    )
