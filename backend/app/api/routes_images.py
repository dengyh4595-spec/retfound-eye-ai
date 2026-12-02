"""图片上传与受控访问接口。"""

from __future__ import annotations

import io
import uuid

from fastapi import APIRouter, Depends, File, Form, UploadFile
from fastapi.responses import Response
from PIL import Image
from sqlalchemy.orm import Session

from app import models
from app.config import settings
from app.core.errors import AppError
from app.core.security import require_access
from app.database import get_db
from app.models import utcnow
from app.schemas import EyeSide, ImageOut
from app.services.storage import get_storage
from app.utils import imaging

router = APIRouter(
    prefix="/images", tags=["images"], dependencies=[Depends(require_access)]
)


def _image_out(image: models.Image) -> ImageOut:
    return ImageOut(
        id=image.id,
        original_filename=image.original_filename,
        mime_type=image.mime_type,
        size_bytes=image.size_bytes,
        width=image.width,
        height=image.height,
        eye_side=EyeSide(image.eye_side),
        created_at=image.created_at,
        access_path=f"{settings.api_prefix}/images/{image.id}/file",
        thumbnail_path=f"{settings.api_prefix}/images/{image.id}/file?thumb=1",
    )


@router.post("", response_model=ImageOut, status_code=201)
async def upload_image(
    file: UploadFile = File(...),
    eye_side: EyeSide = Form(EyeSide.unknown),
    db: Session = Depends(get_db),
) -> ImageOut:
    max_bytes = settings.max_upload_mb * 1024 * 1024
    data = await file.read()
    if not data:
        raise AppError("empty_file", "上传文件为空。", 400)
    if len(data) > max_bytes:
        raise AppError(
            "file_too_large",
            f"文件超过 {settings.max_upload_mb}MB 上限，请压缩后重试。",
            413,
        )

    try:
        im, _mime, _fmt = imaging.open_and_validate(data, settings.max_image_pixels)
    except imaging.ImageValidationError as exc:
        raise AppError(exc.code, exc.message, 400) from exc

    # 方向校正 + 清理 EXIF；统一转 JPEG 存储
    im = imaging.correct_and_clean(im)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90, optimize=True)
    out_bytes = buf.getvalue()

    storage = get_storage()
    stored_filename = storage.save(out_bytes, "images", ".jpg")

    image = models.Image(
        id=str(uuid.uuid4()),
        original_filename=(file.filename or "upload.jpg")[:255],
        stored_filename=stored_filename,
        mime_type="image/jpeg",
        size_bytes=len(out_bytes),
        width=im.width,
        height=im.height,
        eye_side=eye_side.value,
        created_at=utcnow(),
    )
    db.add(image)
    db.commit()
    db.refresh(image)
    return _image_out(image)


@router.get("/{image_id}/file")
def get_image_file(
    image_id: str, thumb: int = 0, db: Session = Depends(get_db)
) -> Response:  # noqa: D401
    image = db.get(models.Image, image_id)
    if image is None:
        raise AppError("not_found", "图片不存在。", 404)
    storage = get_storage()
    try:
        raw = storage.read("images", image.stored_filename)
    except Exception as exc:  # noqa: BLE001
        raise AppError("not_found", "图片文件不可用。", 404) from exc

    if thumb:
        im = Image.open(io.BytesIO(raw)).convert("RGB")
        im.thumbnail((360, 360), Image.LANCZOS)
        b = io.BytesIO()
        im.save(b, format="JPEG", quality=80)
        return Response(content=b.getvalue(), media_type="image/jpeg")
    return Response(content=raw, media_type=image.mime_type)
