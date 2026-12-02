# 真实模型与服务接入说明

平台采用 `mock | real` 双模式：

- `mock`：固定演示输出，全部带 `is_mock=true`。
- `real`：分类模型调用本地 `model_service`；解释/知识/报告为可选模块。
- 真实分类服务未配置或失败时，任务失败，绝不回退 mock。
- 可选模块未配置时标记为 `missing`，任务仍完成；不生成模拟热力图、杯盘比、知识或报告内容。

---

## 1. CFP-9 分类服务（已实现）

服务代码：`model_service/main.py`  
后端适配器：`backend/app/services/retfound.py`

环境变量：

```text
RUN_MODE=real
RETFOUND_BASE_URL=http://127.0.0.1:9000
RETFOUND_API_KEY=<可选>
REAL_SERVICE_TIMEOUT=60
```

请求：`POST {RETFOUND_BASE_URL}/v1/predict`，`multipart/form-data`

| 字段 | 说明 |
|---|---|
| `image` | JPEG/PNG 眼底彩照 |
| `eye_side` | `left` / `right` / `unknown` |

响应必须包含 9 个按固定顺序排列的标签：

```json
{
  "task_type": "multi_label",
  "model_name": "CFP9-RETFound-Stage2",
  "model_version": "cfp9-v1-stage2-seed42",
  "labels": [
    {
      "code": "normal",
      "label": "正常眼底",
      "raw_logit": -3.43,
      "probability": 0.031,
      "calibrated_probability": 0.048,
      "threshold_logit": -3.546875,
      "threshold_probability": 0.028,
      "positive": true,
      "exploratory": false
    }
  ],
  "positive_labels": ["normal"],
  "summary": {
    "class_code": "normal",
    "class_label": "正常眼底",
    "positive_labels": ["normal"],
    "positive_count": 1
  },
  "class_scores": {"normal": 0.048},
  "score": 0.048,
  "score_meaning": "9 个标签独立输出；score 为最高校准概率，仅用于展示",
  "decision_rule": "positive = raw_logit > threshold_logit",
  "is_mock": false
}
```

严格校验：

- 标签必须恰好 9 个，顺序与 `normal, dr, glaucoma, csc, disc_edema, macular_scar, myopia, retinal_det, retinitis_pig` 一致；
- `positive_labels` 必须与逐标签 `positive` 一致；
- 概率必须在 `[0,1]`；
- 不符合协议返回 `model_service_invalid`。

---

## 2. 图像解释服务（可选，当前未接入）

环境变量：`EXPLAINABILITY_BASE_URL`、`EXPLAINABILITY_API_KEY`。

请求：`POST {BASE}/v1/explain`，multipart 字段 `image`。

期望返回热力图/分割图 base64、尺寸、对齐 transform 与可选结构指标。未配置时：

- `module_statuses.explainability = missing`
- 不生成热力图/分割图
- `structural_metrics = null`
- 不使用 mock 图像冒充真实解释

---

## 3. 知识检索服务（可选，当前未接入）

环境变量：`KNOWLEDGE_BASE_URL`、`KNOWLEDGE_API_KEY`。

请求：`POST {BASE}/v1/retrieve`，JSON `{prediction_label, limit}`。

未配置时：

- `module_statuses.knowledge = missing`
- `sources / knowledge_nodes / knowledge_edges` 为空
- 不生成示例文献或伪造来源

---

## 4. 报告生成服务（可选，当前未接入）

环境变量：`REPORT_BASE_URL`、`REPORT_API_KEY`。

未配置时后端不会失败，而是调用 `ReportService.fallback_generate()`：

- 生成仅复述模型摘要、逐标签概率和阈值的本地规则摘要；
- 证据为 `model_output` 与 `report_statement`；
- `module_statuses.report = missing`；
- 明确标注“不代表大语言模型报告”。

若真实报告服务接入，仍强制校验 `evidence_ids` 只能引用已有证据。

---

## 5. real 模式启动顺序

```powershell
$env:PYTHON = "python"
.\scripts\start_model_service.ps1   # 终端 1，端口 9000
.\scripts\start_backend.ps1         # 终端 2，端口 8000
.\scripts\start_frontend.ps1        # 终端 3，端口 5173
```

验证：

```powershell
Invoke-RestMethod http://127.0.0.1:9000/health
Invoke-RestMethod http://127.0.0.1:8000/api/v1/health
```

分析完成后应满足：

- `result.mode = real`
- `result.is_mock = false`
- `prediction.labels` 长度为 9
- `retfound` 模块状态为 `ok`
- 未配置的可选模块为 `missing`
- 无 mock 热力图/模拟知识来源
