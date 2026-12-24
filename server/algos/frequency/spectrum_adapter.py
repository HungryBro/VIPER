"""Fourier Spectrum: the magnitude or the phase of a picture's 2-D Fourier transform, zero
frequency in the centre. The result has the input's size and nothing drawn on it, because
later nodes and the grader read its pixels."""
import json
import os
from typing import Tuple

import cv2
import numpy as np

from server.algos.frequency.common import one_large_at_a_time, read_gray
from server.algos.inputs import image_input
from server.cache_utils import config_hash, load_cached_json
from server.utils_io import ensure_dirs, static_url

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

    out_dir = os.path.join(out_root, "features", "frequency_outputs")
    ensure_dirs(out_dir)
    config = {"img": os.path.basename(image_path), "view": view}
    stem = f"spectrum_{os.path.splitext(config['img'])[0]}_{config_hash(config)}"
    out_path = os.path.join(out_dir, f"{stem}.png")
    json_path = os.path.join(out_dir, f"{stem}.json")

    if load_cached_json(json_path, out_path) is None:
        gray = read_gray(image_path)
        if not cv2.imwrite(out_path, spectrum_pixels(gray, view)):
            raise OSError("บันทึกภาพผลลัพธ์ไม่ได้")
        result = {
            "tool": "FourierSpectrum",
            "input_image": {"path": image_path, "shape": list(gray.shape)},
            "parameters": config,
            # What a node wired to this JSON reads (algos/inputs.py).
            "output": {"result_image_url": static_url(out_path)},
        }
        with open(json_path, "w", encoding="utf-8") as handle:
            json.dump(result, handle, indent=2, ensure_ascii=False)

    return json_path, out_path
