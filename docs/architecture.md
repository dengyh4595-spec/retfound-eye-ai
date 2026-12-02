# 系统架构说明

## 1. 总览

瞳知平台是一个前后端分离的 CFP-9 多标签应用，围绕「上传眼底彩照 → 异步分析 → 9 标签结果与部分报告」闭环。真实分类由独立 `model_service` 承担：

```
┌──────────────┐      HTTP/JSON      ┌────────────────────────────┐
│  React SPA   │ ──────────────────▶ │  FastAPI 后端 (API 层)       │
│ (Vite+TS)    │ ◀────────────────── │  统一口令保护 / 统一错误结构  │
└──────────────┘                     └────────────┬───────────────┘
                                                   │ 业务编排
                                          ┌────────▼─────────┐
                                          │ Pipeline 编排器   │
                                          └────────┬─────────┘
        ┌──────────────┬──────────────┬────────────┼──────────────┬──────────────┐
        ▼              ▼              ▼            ▼              ▼              ▼
 ImageQuality   RetFoundService  Explainability  KnowledgeService  ReportService  StorageService
 (未接入)       (CFP-9 HTTP)     (未接入)         (未接入)          (规则摘要)      (本地/OBS)
        └──────────────┴──────────────┴────────────┴──────────────┴──────────────┘
                                                   │ 持久化
                                          ┌────────▼─────────┐
                                          │  SQLAlchemy      │
                                          │ SQLite / MySQL   │
                                          └──────────────────┘
```

- 数据库：SQLAlchemy 2.x + Alembic；本地 SQLite，可通过 `DATABASE_URL` 切换到华为云 RDS for MySQL。
- 存储：`StorageService` 抽象；`LocalStorage`（本地私有目录）已实现，`OBSStorage` 预留。
- 异步任务：数据库状态机 + 单实例后台工作器（线程），默认串行处理。

## 2. 后端分层

| 层 | 位置 | 职责 |
| --- | --- | --- |
| API 路由 | `backend/app/api/` | 参数校验、权限、调用服务、序列化；**不写模型逻辑** |
| 服务适配层 | `backend/app/services/` | 每类能力独立封装，mock/real 双模式 |
| 编排 | `services/pipeline.py` | 串联各服务，处理部分失败与证据校验 |
| 工作器 | `worker.py` | 轮询 queued 任务、处理、重启恢复 |
| 数据模型 | `models.py` / `schemas.py` | ORM 表 + Pydantic 契约 |
| 工具 | `utils/imaging.py` | 真实内容校验、EXIF 方向校正与清理、模拟热力图/分割图合成 |

服务接口（均在 `services/`）：

- `ImageQualityService.analyze()` — 图像质量检查，**第一版未接入**，返回 `not_integrated`。
- `RetFoundService.predict()` — 调用 `model_service` 的 CFP-9 9 标签多标签推理。
- `ExplainabilityService.explain()` — 热力图 / 分割图 / 结构指标。
- `KnowledgeService.retrieve()` — 知识节点、关系、来源。
- `ReportService.generate()` — 依据 findings + evidence 生成报告段落。
- `StorageService` — 文件存储（本地 / OBS 预留）。

## 3. 任务状态机

```
queued ──▶ processing ──▶ completed
   ▲            │
   │            └──────▶ failed ──(retry)──▶ queued
   └───────────────────────────────────────────┘
```

- 状态：`queued` / `processing` / `completed` / `failed`。
- `current_step` 记录当前步骤文字（如「调用分类模型」「生成报告」），**不使用虚假百分比**。
- 进程重启时，遗留 `processing` 任务会被明确标记为 `failed`（`error_code=interrupted`）并允许重试，不会永久停留处理中（见 `worker._recover_interrupted`）。

## 4. 分析流程与失败处理

```
质量检查 → 分类模型 → 图像解释 → 知识检索 → 报告生成 → 保存结果
```

- **分类模型失败**：整个任务失败，绝不假装成功（无 result 行）。
- **解释 / 知识 / 报告是可选模块**：未配置或运行失败时标记 `missing/failed`，任务仍完成。
- **只在分类服务未配置时**：任务失败，**绝不回退 mock**。
- **报告 fallback**：报告服务缺失时只生成依据模型输出的本地规则摘要，并标记 `missing`。
- **证据引用校验**：保存前校验所有段落/发现引用的 `evidence_id` 均存在于证据集合，否则报错拒绝。

## 5. 并发限制

第一版为单实例单工作器，`WORKER_CONCURRENCY=1`，即**同一时刻最多一个分析任务在运行**，其余任务串行排队。
不适合高并发生产；扩展方向：多工作器 + 分布式队列（Redis/Celery）或由华为云任务编排服务托管（本版不引入以保持简单）。

## 6. 图像对齐

- 上传时按 EXIF 方向校正后重新绘制并转 JPEG，清除元数据（不宣称像素级脱敏）。
- 热力图/分割图以**与原图完全相同的画布尺寸**生成，`transform` 为单位矩阵，前端以相同画布叠加实现像素对齐。
- `Artifact` 携带 `width/height/align/transform/method/note`，为后续替换为真实服务预留尺寸与坐标契约。

## 7. 安全与数据处理

- 后端用 Pillow 解码校验真实图像内容（非仅扩展名），并限制文件大小与解码像素规模。
- 随机文件标识、`LocalStorage._safe_path` 防止路径穿越；API 不返回服务器文件系统路径。
- 演示访问口令同时保护 API 与图片/附件访问（`Authorization: Bearer` 或 `?token=`）。
- 密钥仅走后端环境变量；前端不内置密钥。
- 日志不记录图片内容、口令或个人信息。
- 演示环境为单用户级别，**不是多租户系统**；公网部署必须修改口令并启用更强的访问控制（如 IAM/网关鉴权）。

## 8. mock 与 real

- `RUN_MODE=mock`：无需外部密钥，固定可复现的演示结果，页面/接口/导出均带 mock 标记。
- `RUN_MODE=real`：分类调用本地 `model_service`；解释/知识/报告可选。协议见 `model-integration.md`。
- CFP-9 输出 9 个独立 sigmoid，阳性判定为 `raw_logit > threshold_logit`；不是互斥单分类。
