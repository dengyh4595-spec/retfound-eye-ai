"""存储服务适配层。

- LocalStorage 将文件写入本地私有目录，文件名使用随机标识，防止路径穿越。
- OBSStorage 为华为云 OBS 预留适配层（未接入），调用时给出明确提示。
- 路由层不暴露任何服务器文件系统路径，只给出受控 API 访问路径。
"""

from __future__ import annotations

import uuid
from abc import ABC, abstractmethod
from pathlib import Path

from app.config import settings

ALLOWED_AREAS = {"images", "artifacts"}


class StorageService(ABC):
    @abstractmethod
    def save(self, data: bytes, area: str, ext: str) -> str:
        """保存字节内容，返回存储文件名（不含目录）。"""

    @abstractmethod
    def read(self, area: str, filename: str) -> bytes: ...

    @abstractmethod
    def path(self, area: str, filename: str) -> Path: ...

    @abstractmethod
    def delete(self, area: str, filename: str) -> None: ...


class LocalStorage(StorageService):
    def __init__(self, base: Path):
        self.base = Path(base).resolve()
        for area in ALLOWED_AREAS:
            (self.base / area).mkdir(parents=True, exist_ok=True)

    def _safe_path(self, area: str, filename: str) -> Path:
        if area not in ALLOWED_AREAS:
            raise ValueError("非法存储区域")
        name = Path(filename).name  # 去除任何目录成分，防路径穿越
        if not name or name in (".", ".."):
            raise ValueError("非法文件名")
        area_dir = (self.base / area).resolve()
        p = (area_dir / name).resolve()
        if area_dir not in p.parents:
            raise ValueError("非法文件路径")
        return p

    def save(self, data: bytes, area: str, ext: str) -> str:
        ext = ext if ext.startswith(".") else f".{ext}"
        name = f"{uuid.uuid4().hex}{ext}"
        p = self._safe_path(area, name)
        with open(p, "wb") as f:
            f.write(data)
        return name

    def read(self, area: str, filename: str) -> bytes:
        return self._safe_path(area, filename).read_bytes()

    def path(self, area: str, filename: str) -> Path:
        return self._safe_path(area, filename)

    def delete(self, area: str, filename: str) -> None:
        try:
            self._safe_path(area, filename).unlink(missing_ok=True)
        except (ValueError, OSError):
            pass


class OBSStorage(StorageService):
    """华为云 OBS 适配层占位。接入时实现以下方法（需配置 OBS AK/SK/Bucket）。"""

    def __init__(self) -> None:
        raise NotImplementedError(
            "OBS 存储后端尚未接入。请配置 STORAGE_BACKEND=local，"
            "或实现 OBSStorage 的 save/read/path/delete 方法并配置 OBS 凭证。"
        )

    def save(self, data: bytes, area: str, ext: str) -> str:  # pragma: no cover
        raise NotImplementedError

    def read(self, area: str, filename: str) -> bytes:  # pragma: no cover
        raise NotImplementedError

    def path(self, area: str, filename: str) -> Path:  # pragma: no cover
        raise NotImplementedError

    def delete(self, area: str, filename: str) -> None:  # pragma: no cover
        raise NotImplementedError


def _make_storage() -> StorageService:
    if settings.storage_backend == "local":
        return LocalStorage(settings.data_dir)
    if settings.storage_backend == "obs":
        return OBSStorage()
    raise ValueError(f"未知存储后端: {settings.storage_backend}")


# 延迟到首次访问时创建，避免导入即触发目录创建（测试可用临时目录覆盖）
_storage: StorageService | None = None


def get_storage() -> StorageService:
    global _storage
    if _storage is None:
        _storage = _make_storage()
    return _storage


def reset_storage() -> None:
    """测试用：重置单例（配合修改 settings.data_dir）。"""
    global _storage
    _storage = None
