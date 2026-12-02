"""单实例后台工作器。

并发限制：默认 WORKER_CONCURRENCY=1，串行处理任务（同一时刻最多一个分析在跑）。
轮询数据库获取 queued 任务；进程重启时把遗留的 processing 任务明确标记为中断并允许重试。
"""

from __future__ import annotations

import logging
import threading

from app import models
from app.config import settings
from app.database import SessionLocal
from app.models import utcnow
from app.services.pipeline import pipeline

logger = logging.getLogger("tongzhi.worker")


class BackgroundWorker:
    def __init__(self) -> None:
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._recover_interrupted()
        self._thread = threading.Thread(target=self._loop, name="tongzhi-worker", daemon=True)
        self._thread.start()
        logger.info("后台工作器已启动（串行，并发=%s）", settings.worker_concurrency)

    def stop(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=5)

    def _recover_interrupted(self) -> None:
        """把重启前遗留的 processing 任务标记为中断（可重试），避免永久停留处理中。"""
        db = SessionLocal()
        try:
            stuck = db.query(models.Task).filter(models.Task.status == "processing").all()
            for t in stuck:
                t.status = "failed"
                t.current_step = "已中断"
                t.error_code = "interrupted"
                t.error_message = "服务重启导致该任务中断，可点击“重试”重新分析。"
                t.completed_at = utcnow()
                t.updated_at = utcnow()
            if stuck:
                db.commit()
                logger.warning("已将 %d 个遗留 processing 任务标记为中断", len(stuck))
        finally:
            db.close()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._tick()
            except Exception:  # noqa: BLE001
                logger.exception("工作器轮询异常")
            self._stop.wait(settings.worker_poll_interval)

    def _tick(self) -> None:
        db = SessionLocal()
        task: models.Task | None = None
        try:
            task = (
                db.query(models.Task)
                .filter(models.Task.status == "queued")
                .order_by(models.Task.created_at.asc())
                .first()
            )
            if task is None:
                return
            task.status = "processing"
            task.current_step = "开始处理"
            task.error_code = None
            task.error_message = None
            task.completed_at = None
            task.updated_at = utcnow()
            db.commit()

            pipeline.run(db, task)
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            logger.exception("任务 %s 分析失败", getattr(task, "id", "?"))
            if task is not None:
                fresh = db.get(models.Task, task.id)
                if fresh is not None:
                    fresh.status = "failed"
                    fresh.current_step = "失败"
                    fresh.error_code = getattr(exc, "code", "analysis_failed")
                    fresh.error_message = getattr(exc, "message", "分析流程失败，请重试。")
                    fresh.completed_at = utcnow()
                    fresh.updated_at = utcnow()
                    db.commit()
        finally:
            db.close()


worker = BackgroundWorker()
