"""Fourier Combine: the magnitude of the first picture's transform with the phase of the second's.

A second picture of another size is resized to the first's."""
from typing import Tuple

import cv2
import numpy as np

from server.algos.frequency.common import cached_picture, one_large_at_a_time, read_gray, to_picture
from server.algos.inputs import image_input


def combine_pixels(magnitude: np.ndarray, phase: np.ndarray) -> np.ndarray:
    """Two pictures of one size."""
    with one_large_at_a_time(magnitude.size):
        return _transform(magnitude, phase)


def _transform(magnitude, phase) -> np.ndarray:
    size = np.abs(np.fft.rfft2(magnitude))
    spectrum = np.fft.rfft2(phase)
    length = np.abs(spectrum)
    np.divide(spectrum, length, out=spectrum, where=length > 0)  # length 1: the phase alone
    spectrum[length == 0] = 1  # angle(0) = 0
    del length
    spectrum *= size
    return to_picture(np.fft.irfft2(spectrum, s=magnitude.shape))


def _combined(magnitude_path: str, phase_path: str) -> Tuple[np.ndarray, dict]:
    magnitude, phase = read_gray(magnitude_path), read_gray(phase_path)
    extra = {}
    if phase.shape != magnitude.shape:
        (height, width), (was_high, was_wide) = magnitude.shape, phase.shape
        shrinks = width <= was_wide and height <= was_high
        phase = cv2.resize(phase, (width, height), interpolation=cv2.INTER_AREA if shrinks else cv2.INTER_LINEAR)
        extra["resized_from"] = [was_wide, was_high]  # the node tells the learner
    return combine_pixels(magnitude, phase), extra


def run(magnitude_path: str, phase_path: str, out_root: str) -> Tuple[str, str]:
    """Returns (result JSON, picture)."""
    paths = [image_input(path, "Fourier Combine") for path in (magnitude_path, phase_path)]
    return cached_picture(out_root, "combine", "FourierCombine", paths, {}, lambda: _combined(*paths))
