# server/routers/frequency.py
from typing import Any, Callable, Literal, Tuple

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..algos.frequency import (
    combine_adapter, convolution_adapter, filter_adapter, notch_adapter, spectrum_adapter,
)
from ..database import get_db
from ..processing import failures_as, public_url, record_result, require_file
from ..utils_io import OUT, read_json, static_url

router = APIRouter()


class SpectrumReq(BaseModel):
    image_path: str
    view: Literal["magnitude", "phase"] = "magnitude"


# Any: the adapter checks the settings in use, so that the message is in Thai and an unused field
# may hold anything.
class FilterReq(BaseModel):
    image_path: str
    mode: str = "low"
    shape: str = "gaussian"
    d0: Any = 30
    d1: Any = 60
    order: Any = 2


class NotchReq(BaseModel):
    image_path: str
    points: Any = []  # [[u, v], ...]
    r: Any = 3


class CombineReq(BaseModel):
    magnitude_path: str
    phase_path: str


class ConvolveReq(BaseModel):
    image_path: str
    sigma: Any = 2


def _answer(db: Session, node_type: str, tool: str, make: Callable[[], Tuple[str, str]]) -> dict:
    """What every route does with a node's (result JSON, picture)."""
    with failures_as(400):
        json_path, out_path = make()
        data = read_json(json_path)
        height, width = data["input_image"]["shape"]
        web_json_url = static_url(json_path)
        web_image_url = static_url(out_path)

        record_id = record_result(
            db, node_type, {key: value for key, value in data["parameters"].items() if key != "images"},
            json_path=json_path,
            vis_path=out_path,
            json_url=public_url(web_json_url),
            vis_url=public_url(web_image_url),
        )

        return {
            "status": "success",
            "tool": tool,
            "json_path": json_path,
            "json_url": web_json_url,
            "image_url": web_image_url,
            "width": width,
            "height": height,
            "db_record_id": record_id,
            **({"resized_from": data["resized_from"]} if "resized_from" in data else {}),
        }


@router.post("/spectrum")
def fourier_spectrum(req: SpectrumReq, db: Session = Depends(get_db)):
    img_path = require_file(req.image_path, "ไม่พบไฟล์ภาพ")
    return _answer(db, "fourier_spectrum", "FourierSpectrum",
                   lambda: spectrum_adapter.run(img_path, OUT, view=req.view))


@router.post("/filter")
def frequency_filter(req: FilterReq, db: Session = Depends(get_db)):
    img_path = require_file(req.image_path, "ไม่พบไฟล์ภาพ")
    return _answer(db, "frequency_filter", "FrequencyFilter",
                   lambda: filter_adapter.run(img_path, OUT, **req.model_dump(exclude={"image_path"})))


@router.post("/notch")
def notch_filter(req: NotchReq, db: Session = Depends(get_db)):
    img_path = require_file(req.image_path, "ไม่พบไฟล์ภาพ")
    return _answer(db, "notch_filter", "NotchFilter",
                   lambda: notch_adapter.run(img_path, OUT, **req.model_dump(exclude={"image_path"})))


@router.post("/combine")
def fourier_combine(req: CombineReq, db: Session = Depends(get_db)):
    magnitude = require_file(req.magnitude_path, "ไม่พบไฟล์ภาพของช่อง magnitude")
    phase = require_file(req.phase_path, "ไม่พบไฟล์ภาพของช่อง phase")
    return _answer(db, "fourier_combine", "FourierCombine",
                   lambda: combine_adapter.run(magnitude, phase, OUT))


@router.post("/convolve")
def gaussian_convolution(req: ConvolveReq, db: Session = Depends(get_db)):
    img_path = require_file(req.image_path, "ไม่พบไฟล์ภาพ")
    return _answer(db, "gaussian_convolution", "GaussianConvolution",
                   lambda: convolution_adapter.run(img_path, OUT, **req.model_dump(exclude={"image_path"})))
