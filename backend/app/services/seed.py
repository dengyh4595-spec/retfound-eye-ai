"""示例报告种子数据。

仅在 mock 模式下创建一份固定的示例任务，供"不知道如何开始"的用户直接查看：
- 使用自制的合成"眼底彩照风格"占位图（不是真实患者照片）。
- 走完整 mock 分析流程，产出与普通任务一致的结构化结果。
"""

from __future__ import annotations

import io
import logging

from sqlalchemy.orm import Session

from app import models
from app.config import settings
from app.models import utcnow
from app.services.pipeline import pipeline
from app.services.storage import get_storage
from app.utils import imaging

logger = logging.getLogger("tongzhi.seed")

EXAMPLE_TASK_ID = "example-glaucoma-0001"
EXAMPLE_IMAGE_ID = "example-image-0001"


def ensure_example(db: Session) -> None:
    if settings.run_mode != "mock":
        return  # 示例报告是 mock 演示素材，real 模式不生成
    if db.get(models.Task, EXAMPLE_TASK_ID) is not None:
        return

    storage = get_storage()
    im = imaging.generate_placeholder_fundus((1024, 1024))
    im = imaging.correct_and_clean(im)
    buf = io.BytesIO()
    im.save(buf, format="JPEG", quality=90)
    stored_filename = storage.save(buf.getvalue(), "images", ".jpg")

    image = models.Image(
        id=EXAMPLE_IMAGE_ID,
        original_filename="synthetic_example_fundus.jpg",
        stored_filename=stored_filename,
        mime_type="image/jpeg",
        size_bytes=len(buf.getvalue()),
        width=im.width,
        height=im.height,
        eye_side="unknown",
        created_at=utcnow(),
    )
    db.add(image)

    task = models.Task(
        id=EXAMPLE_TASK_ID,
        image_id=EXAMPLE_IMAGE_ID,
        eye_side="unknown",
        status="processing",
        current_step="生成示例报告",
        mode="mock",
        is_example=True,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(task)
    db.commit()

    try:
        pipeline.run(db, task)
        logger.info("示例报告已生成：%s", EXAMPLE_TASK_ID)
    except Exception:  # noqa: BLE001
        db.rollback()
        logger.exception("示例报告生成失败，将回滚示例数据")
        # 回滚示例任务，避免留下半成品
        t = db.get(models.Task, EXAMPLE_TASK_ID)
        if t is not None:
            db.delete(t)
        img = db.get(models.Image, EXAMPLE_IMAGE_ID)
        if img is not None:
            db.delete(img)
        db.commit()
