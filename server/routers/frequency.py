# server/routers/frequency.py
from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..algos.frequency import spectrum_adapter
from ..database import get_db
from ..processing import failures_as, public_url, record_result, require_file
from ..utils_io import OUT, read_json, static_url

router = APIRouter()


class SpectrumReq(BaseModel):
    image_path: str
    view: Literal["magnitude", "phase"] = "magnitude"


@router.post("/spectrum")
def fourier_spectrum(req: SpectrumReq, db: Session = Depends(get_db)):
    img_path = require_file(req.image_path, "ไม่พบไฟล์ภาพ")

    with failures_as(400):
        json_path, out_path = spectrum_adapter.run(img_path, OUT, view=req.view)
        height, width = read_json(json_path)["input_image"]["shape"]
        web_json_url = static_url(json_path)
        web_image_url = static_url(out_path)

        record_id = record_result(
            db, "fourier_spectrum", req.model_dump(exclude={"image_path"}),
            json_path=json_path,
            vis_path=out_path,
            json_url=public_url(web_json_url),
            vis_url=public_url(web_image_url),
        )

        return {
            "status": "success",
            "tool": "FourierSpectrum",
            "json_path": json_path,
            "json_url": web_json_url,
            "image_url": web_image_url,
            "width": width,
            "height": height,
            "db_record_id": record_id,
        }
