"""What the Frequency Domain nodes share: reading the picture, the limit on its size, the turn a
large one waits for, checking a number that was typed in, and keeping the result.

Unit of all the nodes: a frequency is a distance in pixels from the centre of the shifted
spectrum, u to the right and v down. The centre is at (width // 2, height // 2).
"""
import contextlib
import json
import math
import os
import threading
from typing import Callable, Tuple

import cv2
import numpy as np
from PIL import Image

from server import utils_io
from server.cache_utils import config_hash, load_cached_json

MAX_PIXELS = 16_000_000
TOO_LARGE = f"ภาพใหญ่เกินไป รับได้ไม่เกิน {MAX_PIXELS // 1_000_000} ล้านพิกเซล"
UNREADABLE = "อ่านไฟล์ภาพไม่ได้ ไฟล์อาจเสียหรือไม่ใช่ภาพ"

# A transform of MAX_PIXELS takes about 800 MB, and many learners may press Run at once.
LARGE_PIXELS = 4_000_000
_large_turn = threading.Lock()


def one_large_at_a_time(pixels: int) -> contextlib.AbstractContextManager:
    """Hold this around the transform of a picture of `pixels`: one over LARGE_PIXELS at a time
    in this process, a smaller one never waits. Not re-entrant."""
    return _large_turn if pixels > LARGE_PIXELS else contextlib.nullcontext()


def read_gray(path: str) -> np.ndarray:
    """The picture as 8-bit grayscale (transparency ignored), or ValueError in Thai."""
    try:
        # The size from the header: a huge picture is refused before it is decoded.
        with utils_io._pillow_open()(path) as header:
            width, height = header.size
    except Image.DecompressionBombError as exc:
        raise ValueError(TOO_LARGE) from exc
    except Exception as exc:
        raise ValueError(UNREADABLE) from exc
    if width * height > MAX_PIXELS:
        raise ValueError(TOO_LARGE)

    image = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if image is not None and image.dtype != np.uint8:  # 16-bit and float files: cv2 scales them to 8
        image = cv2.imread(path, cv2.IMREAD_GRAYSCALE)
    if image is None:
        raise ValueError(UNREADABLE)
    if image.ndim == 2:
        return image
    return cv2.cvtColor(image, cv2.COLOR_BGRA2GRAY if image.shape[2] == 4 else cv2.COLOR_BGR2GRAY)


def finite_number(value) -> float:
    """`value` (a number, or the text of one) as a finite number, else NaN, which fails every check."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return math.nan
    return number if math.isfinite(number) else math.nan


def positive_number(value, name: str) -> float:
    number = finite_number(value)
    if not number > 0:
        raise ValueError(f"{name} ต้องเป็นตัวเลขมากกว่า 0")
    return number


def to_picture(values: np.ndarray, offset: float = 0) -> np.ndarray:
    """A float result as 8-bit pixels. `values` is changed in place."""
    values += offset
    np.rint(values, out=values)
    np.clip(values, 0, 255, out=values)
    return values.astype(np.uint8)


def cached_picture(
    out_root: str, prefix: str, tool: str, images: list, params: dict,
    compute: Callable[[], Tuple[np.ndarray, dict]],
) -> Tuple[str, str]:
    """(result JSON, picture) of one node, computed once for the same input files and settings.

    `images` are the input files in the order of the node's inputs, `params` only the settings in
    use, and `compute` returns the pixels and any further fields of the result JSON."""
    out_dir = os.path.join(out_root, "features", "frequency_outputs")
    utils_io.ensure_dirs(out_dir)
    config = {"images": [os.path.basename(path) for path in images], **params}
    # Cut short: every node of a chain adds to the name, and the hash already tells inputs apart.
    stem = f"{prefix}_{os.path.splitext(config['images'][0])[0][:80]}_{config_hash(config)}"
    out_path = os.path.join(out_dir, f"{stem}.png")
    json_path = os.path.join(out_dir, f"{stem}.json")

    if load_cached_json(json_path, out_path) is None:
        pixels, extra = compute()
        if not cv2.imwrite(out_path, pixels):
            raise OSError("บันทึกภาพผลลัพธ์ไม่ได้")
        result = {
            "tool": tool,
            "input_image": {"path": images[0], "shape": list(pixels.shape)},
            "parameters": config,
            # What a node wired to this JSON reads (algos/inputs.py).
            "output": {"result_image_url": utils_io.static_url(out_path)},
            **extra,
        }
        with open(json_path, "w", encoding="utf-8") as handle:
            json.dump(result, handle, indent=2, ensure_ascii=False)

    return json_path, out_path
