"""What the Frequency Domain nodes share: reading the picture, the limit on its size, and the
turn a large one waits for.

Unit of all the nodes: a frequency is a distance in pixels from the centre of the shifted
spectrum, u to the right and v down. The centre is at (width // 2, height // 2).
"""
import contextlib
import threading

import cv2
import numpy as np
from PIL import Image

from server import utils_io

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
