# 后端镜像（FastAPI + SQLite/MySQL 客户端）
# 构建上下文需为项目根目录：docker build -f backend/Dockerfile -t tongzhi-backend .
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

COPY backend/requirements.txt ./requirements.txt
RUN pip install --no-cache-dir -r requirements.txt

COPY backend/app ./app
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./alembic.ini

# 数据目录（SQLite 与本地私有文件存储），生产建议挂载卷或改用 RDS+OBS
RUN mkdir -p /app/data/images /app/data/artifacts
VOLUME ["/app/data"]

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
