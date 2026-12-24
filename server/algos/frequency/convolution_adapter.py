"""Gaussian Convolution: the picture convolved with a Gaussian of `sigma` pixels, in the picture
itself and never through the Fourier transform, so that a lesson can check the convolution theorem
against the Frequency Filter. The edges wrap around, as they do for a product of transforms.

The Gaussian low pass of the Frequency Filter with D0 = N / (2 pi sigma) gives the same picture.
That holds for a square N x N picture only: D0 is in pixels of the spectrum, and on a picture
that is not square one pixel across and one down are not the same frequency."""
from typing import Tuple

import numpy as np
from scipy.ndimage import gaussian_filter

from server.algos.frequency.common import (
    cached_picture, finite_number, one_large_at_a_time, read_gray, to_picture,
)
from server.algos.inputs import image_input

# Below 1 pixel the sampled Gaussian no longer matches the frequency filter; above 50 a large
# picture takes many seconds.
MIN_SIGMA, MAX_SIGMA = 1, 50
TRUNCATE = 4  # the kernel's radius in sigmas: 3 gives about 64 dB against the filter, 4 about 80


def convolve_pixels(gray: np.ndarray, sigma: float) -> np.ndarray:
    with one_large_at_a_time(gray.size):
        return to_picture(gaussian_filter(gray.astype(np.float64), sigma, mode="wrap", truncate=TRUNCATE))


def run(image_path: str, out_root: str, *, sigma=2) -> Tuple[str, str]:
    """Returns (result JSON, picture)."""
    number = finite_number(sigma)
    if not MIN_SIGMA <= number <= MAX_SIGMA:
        raise ValueError(f"sigma ต้องเป็นตัวเลขตั้งแต่ {MIN_SIGMA} ถึง {MAX_SIGMA}")
    image_path = image_input(image_path, "Gaussian Convolution")
    return cached_picture(
        out_root, "convolution", "GaussianConvolution", [image_path], {"sigma": number},
        lambda: (convolve_pixels(read_gray(image_path), number), {}),
    )
