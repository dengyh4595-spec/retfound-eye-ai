"""分析任务接口：创建、列表、详情、结果、重试、删除、示例、附件访问。"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app import models
from app.config import settings
from app.core.errors import AppError
from app.core.security import require_access
from app.database import get_db
from app.models import utcnow
from app.schemas import (
    AnalysisResult,
    CreateAnalysisIn,
    EyeSide,
    RunMode,
    TaskListOut,
    TaskOut,
    TaskStatus,
)
from app.services.seed import EXAMPLE_TASK_ID
from app.services.storage import get_storage

router = APIRouter(
    prefix="/analyses", tags=["analyses"], dependencies=[Depends(require_access)]
)


def _task_out(task: models.Task) -> TaskOut:
    return TaskOut(
        id=task.id,
        image_id=task.image_id,
        eye_side=EyeSide(task.eye_side),
        status=TaskStatus(task.status),
        current_step=task.current_step,
        mode=RunMode(task.mode),
        created_at=task.created_at,
        updated_at=task.updated_at,
        completed_at=task.completed_at,
        error_code=task.error_code,
        error_message=task.error_message,
        is_example=task.is_example,
        thumbnail_path=f"{settings.api_prefix}/images/{task.image_id}/file?thumb=1",
    )


def _cleanup_result(db: Session, task: models.Task) -> None:
    """删除任务的结果行与已生成的附件文件（保留原图，由删除任务时按需处理）。"""
    row = db.get(models.AnalysisResultRow, task.id)
    if row is None:
        return
    storage = get_storage()
    for art in (row.payload or {}).get("image_artifacts", []):
        if art.get("type") in ("heatmap", "segmentation"):
            storage.delete("artifacts", f"{task.id}_{art['id']}.png")
    db.delete(row)


# ---------------------------------------------------------------- 示例（需在 /{task_id} 前定义）
@router.get("/example")
def get_example() -> dict:
    return {"task_id": EXAMPLE_TASK_ID}


# ---------------------------------------------------------------- 创建任务
@router.post("", response_model=TaskOut, status_code=201)
def create_analysis(body: CreateAnalysisIn, db: Session = Depends(get_db)) -> TaskOut:
    image = db.get(models.Image, body.image_id)
    if image is None:
        raise AppError("not_found", "图片不存在，请先上传图片。", 404)
    eye_side = body.eye_side.value if body.eye_side else image.eye_side
    task = models.Task(
        id=str(uuid.uuid4()),
        image_id=image.id,
        eye_side=eye_side,
        status="queued",
        current_step="已排队",
        mode=settings.run_mode,
        is_example=False,
        created_at=utcnow(),
        updated_at=utcnow(),
    )
    db.add(task)
    db.commit()
    db.refresh(task)
    return _task_out(task)


# ---------------------------------------------------------------- 列表（分页/筛选）
@router.get("", response_model=TaskListOut)
def list_analyses(
    page: int = Query(1, ge=1),
    page_size: int | None = Query(None, ge=1),
    status: TaskStatus | None = Query(None),
    db: Session = Depends(get_db),
) -> TaskListOut:
    ps = page_size or settings.default_page_size
    ps = min(max(ps, 1), settings.max_page_size)

    query = db.query(models.Task).filter(models.Task.is_example.is_(False))
    if status is not None:
        query = query.filter(models.Task.status == status.value)
    total = query.count()
    items = (
        query.order_by(models.Task.created_at.desc())
        .offset((page - 1) * ps)
        .limit(ps)
        .all()
    )
    return TaskListOut(
        items=[_task_out(t) for t in items], total=total, page=page, page_size=ps
    )


# ---------------------------------------------------------------- 详情
@router.get("/{task_id}", response_model=TaskOut)
def get_analysis(task_id: str, db: Session = Depends(get_db)) -> TaskOut:
    task = db.get(models.Task, task_id)
    if task is None:
        raise AppError("not_found", "任务不存在。", 404)
    return _task_out(task)


# ---------------------------------------------------------------- 结果
@router.get("/{task_id}/result", response_model=AnalysisResult)
def get_result(task_id: str, db: Session = Depends(get_db)) -> AnalysisResult:
    task = db.get(models.Task, task_id)
    if task is None:
        raise AppError("not_found", "任务不存在。", 404)
    row = db.get(models.AnalysisResultRow, task_id)
    if row is None:
        if task.status == "failed":
            raise AppError("result_unavailable", "任务已失败，没有可用的分析结果。", 409)
        raise AppError("result_not_ready", "分析尚未完成，请稍后再试。", 409)
    return AnalysisResult.model_validate(row.payload)


# ---------------------------------------------------------------- 附件访问
@router.get("/{task_id}/artifacts/{artifact_id}")
def get_artifact(
    task_id: str, artifact_id: str, db: Session = Depends(get_db)
) -> Response:
    task = db.get(models.Task, task_id)
    if task is None:
        raise AppError("not_found", "任务不存在。", 404)
    row = db.get(models.AnalysisResultRow, task_id)
    if row is None:
        raise AppError("result_not_ready", "分析尚未完成，暂无附件。", 409)
    artifact_ids = {a.get("id") for a in (row.payload or {}).get("image_artifacts", [])}
    if artifact_id not in artifact_ids:
        raise AppError("not_found", "附件不存在或不属于该任务。", 404)

    filename = f"{task_id}_{artifact_id}.png"
    storage = get_storage()
    try:
        raw = storage.read("artifacts", filename)
    except Exception as exc:  # noqa: BLE001
        raise AppError("not_found", "附件文件不可用。", 404) from exc
    return Response(content=raw, media_type="image/png")


# ---------------------------------------------------------------- 重试
@router.post("/{task_id}/retry", response_model=TaskOut)
def retry_analysis(task_id: str, db: Session = Depends(get_db)) -> TaskOut:
    task = db.get(models.Task, task_id)
    if task is None:
        raise AppError("not_found", "任务不存在。", 404)
    if task.status not in ("failed", "completed"):
        raise AppError("invalid_state", "仅失败或已完成的任务可以重试。", 409)

    _cleanup_result(db, task)
    task.status = "queued"
    task.current_step = "已重新排队"
    task.error_code = None
    task.error_message = None
    task.completed_at = None
    task.updated_at = utcnow()
    db.commit()
    db.refresh(task)
    return _task_out(task)


# ---------------------------------------------------------------- 删除
@router.delete("/{task_id}", status_code=204)
def delete_analysis(task_id: str, db: Session = Depends(get_db)) -> Response:
    task = db.get(models.Task, task_id)
    if task is None:
        raise AppError("not_found", "任务不存在。", 404)

    image_id = task.image_id
    # 统计删除该任务后，是否还有其它任务引用同一图片
    remaining = (
        db.query(models.Task)
        .filter(models.Task.image_id == image_id, models.Task.id != task_id)
        .count()
    )

    _cleanup_result(db, task)
    db.delete(task)

    if remaining == 0:
        image = db.get(models.Image, image_id)
        if image is not None:
            storage = get_storage()
            storage.delete("images", image.stored_filename)
            db.delete(image)

    db.commit()
    return Response(status_code=204)
