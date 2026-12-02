# 接口说明（API v1）

基准路径：`/api/v1`　交互式文档：`/api/docs`（Swagger）　`/api/redoc`

前端对应的 TypeScript 类型见 `frontend/src/types/index.ts`。

## 1. 访问控制

除 `/health` 外，所有接口与图片/附件访问均需演示口令，二选一：

- 请求头：`Authorization: Bearer <token>`
- 查询参数：`?token=<token>`（供 `<img>` 等无法设置请求头的场景使用）

未提供或错误返回 `401`，结构见下。

## 2. 统一错误结构

```json
{ "error": { "code": "invalid_image", "message": "文件不是有效的图片或已损坏。" } }
```

常见错误码：

| code | HTTP | 含义 |
| --- | --- | --- |
| `unauthorized` | 401 | 口令缺失或无效 |
| `not_found` | 404 | 资源不存在 |
| `validation_error` | 422 | 请求参数校验失败 |
| `empty_file` / `invalid_image` / `unsupported_format` | 400 | 上传校验失败 |
| `file_too_large` | 413 | 超过大小上限 |
| `image_too_large` | 400 | 超过像素上限 |
| `result_not_ready` | 409 | 结果尚未生成 |
| `result_unavailable` | 409 | 任务失败，无结果 |
| `invalid_state` | 409 | 状态不允许该操作 |
| `service_not_configured` | 503 | real 模式必需服务未配置 |
| `model_service_*` / `report_service_*` 等 | 502/504 | 真实服务调用失败/超时 |

## 3. 接口列表

### GET /api/v1/health
健康检查（公开）。返回 `status / app / run_mode / worker_enabled / time`。

### POST /api/v1/images
上传图片（`multipart/form-data`）。
- 字段：`file`（JPG/PNG），`eye_side`（`left|right|unknown`，表单字段，默认 unknown）。
- 校验：真实内容、≤ `MAX_UPLOAD_MB`、≤ `MAX_IMAGE_PIXELS`。
- 返回 `201` `ImageOut`（含 `access_path`、`thumbnail_path`，均**不含**服务器路径）。

```bash
curl -H "Authorization: Bearer tongzhi-demo" \
     -F "file=@eye.png" -F "eye_side=left" \
     http://localhost:8000/api/v1/images
```

### POST /api/v1/analyses
创建分析任务。Body：`{ "image_id": "...", "eye_side": "left|null" }`。
返回 `201` `Task`（`status=queued`）。

### GET /api/v1/analyses
分页列出任务（不含示例任务）。
- 查询：`page`（≥1，默认 1）、`page_size`（默认 10，最大 50）、`status`（可选）。
- 返回 `{ items: Task[], total, page, page_size }`。

### GET /api/v1/analyses/{id}
任务详情（含 `current_step`、`error_*`、`thumbnail_path`）。

### GET /api/v1/analyses/{id}/result
返回完整 `AnalysisResult`。未完成返回 `409 result_not_ready`；失败返回 `409 result_unavailable`。

### POST /api/v1/analyses/{id}/retry
重试失败/已完成任务：清理旧结果与附件，重置为 `queued`。

### DELETE /api/v1/analyses/{id}
删除任务及其结果与附件文件；若该图片无其它任务引用，则一并删除图片文件与记录。返回 `204`。

### GET /api/v1/analyses/example
返回示例报告任务编号 `{ "task_id": "..." }`（仅 mock 模式生成）。

### GET /api/v1/analyses/{id}/artifacts/{artifact_id}
受控访问热力图/分割图（`image/png`）。会校验该附件属于该任务。

### GET /api/v1/images/{image_id}/file
受控访问原图（`?thumb=1` 返回缩略图 JPEG）。

## 4. 核心数据结构（节选）

完整定义见 `backend/app/schemas.py` 与前端 `types/index.ts`。

`Task`: `id, image_id, eye_side, status, current_step, mode, created_at, updated_at, completed_at, error_code, error_message, is_example, thumbnail_path`

`AnalysisResult`: `task_id, mode, model_name, model_version, prediction, quality_result, structural_metrics, findings, image_artifacts, evidence, sources, knowledge_nodes, knowledge_edges, report_sections, limitations, module_statuses, is_mock, generated_at`

`Prediction`: `class_code, class_label, score, score_meaning, class_scores, task_type, labels, positive_labels, model_name, model_version, decision_rule, is_mock`。

`labels` 为 9 个 `LabelPrediction`，每个包含 `code, label, raw_logit, probability, calibrated_probability, threshold_logit, threshold_probability, positive, exploratory`。阳性判定为 `raw_logit > threshold_logit`；`score` 只是最高校准概率的展示值，不是整体患病概率。

`Evidence`: `id, type, title, description, source_id, artifact_id, is_mock`

`Artifact`: `id, type(original/heatmap/segmentation), access_path, width, height, align, transform, method, is_mock, note`

`Source`: `id, title, url, version_or_date, is_mock`

`ReportSection.evidence_ids` 引用已存在的 `Evidence.id`。

## 5. 数据约定

- 缺失数据一律 `null`（如 `structural_metrics.cup_disc_ratio`），**不用 0 假装测量**。
- mock 数据全部带 `is_mock=true`，并在 `AnalysisResult.is_mock` 与页面显著标记。
- real 模式下分类结果 `is_mock=false`；未接入的可选模块标记 `missing`，不生成模拟附件或来源。
- csc 始终标记 `exploratory`，不进入核心 macro 结论。
- 分页参数与返回值在列表接口中保持一致。
