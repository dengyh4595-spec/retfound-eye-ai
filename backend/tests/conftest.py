"""pytest 全局配置与夹具。

在导入应用前设置隔离的临时数据库与存储目录，关闭后台工作器以便确定性测试。
"""

from __future__ import annotations

import io
import os
import tempfile

import pytest

_TMP = tempfile.mkdtemp(prefix="tongzhi-test-")
os.environ["DATABASE_URL"] = f"sqlite:///{_TMP}/test.db"
os.environ["STORAGE_LOCAL_DIR"] = _TMP
os.environ["WORKER_ENABLED"] = "false"
os.environ["RUN_MODE"] = "mock"
os.environ["DEMO_ACCESS_TOKEN"] = "test-token"
os.environ["ENABLE_ACCESS_CONTROL"] = "true"

TOKEN = "test-token"


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture
def auth() -> dict[str, str]:
    return {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def valid_png() -> bytes:
    from PIL import Image

    im = Image.new("RGB", (256, 256), (196, 108, 70))
    b = io.BytesIO()
    im.save(b, format="PNG")
    return b.getvalue()


@pytest.fixture
def run_task():
    """同步执行指定任务（替代后台工作器，保证测试确定性）。"""

    def _run(task_id: str) -> None:
        from app import models
        from app.database import SessionLocal
        from app.services.pipeline import pipeline

        db = SessionLocal()
        try:
            t = db.get(models.Task, task_id)
            assert t is not None, "任务不存在"
            t.status = "processing"
            db.commit()
            pipeline.run(db, t)
        finally:
            db.close()

    return _run
