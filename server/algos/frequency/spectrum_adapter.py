"""Fourier Spectrum: the magnitude or the phase of a picture's 2-D Fourier transform, zero
frequency in the centre. The result has the input's size and nothing drawn on it, because
later nodes and the grader read its pixels."""
from typing import Tuple

import numpy as np

from server.algos.frequency.common import cached_picture, one_large_at_a_time, read_gray
from server.algos.inputs import image_input

VIEWS = ("magnitude", "phase")
# A coefficient this small is rounding noise of a zero one, whose angle would be anything.
_ZERO = 1e-5


def spectrum_pixels(gray: np.ndarray, view: str) -> np.ndarray:
    """log(1 + |F|) scaled so the largest is 255, or the phase with -pi..pi mapped to 0..255."""
    with one_large_at_a_time(gray.size):
        return _transform(gray, view)  # its own function: the big arrays are freed before the turn ends


def _transform(gray: np.ndarray, view: str) -> np.ndarray:
    spectrum = np.fft.fftshift(np.fft.fft2(gray.astype(np.float64)))
    magnitude = np.abs(spectrum)
    if view == "phase":
        # Written this way round so that phase 0 is exactly 127.5, and rounds to 128.
        values = (np.where(magnitude > _ZERO, np.angle(spectrum), 0.0) / (2 * np.pi) + 0.5) * 255
    else:
        values = np.log1p(np.where(magnitude > _ZERO, magnitude, 0.0))
        values *= 255 / (values.max() or 1.0)
    return np.rint(values).astype(np.uint8)


def run(image_path: str, out_root: str, *, view: str = "magnitude") -> Tuple[str, str]:
    """Returns (result JSON, picture)."""
    if view not in VIEWS:
        raise ValueError(f"view ต้องเป็น {' หรือ '.join(VIEWS)}")
    image_path = image_input(image_path, "Fourier Spectrum")
    return cached_picture(
        out_root, "spectrum", "FourierSpectrum", [image_path], {"view": view},
        lambda: (spectrum_pixels(read_gray(image_path), view), {}),
    )
