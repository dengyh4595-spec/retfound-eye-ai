# 瞳知 · 眼底多病辅助筛查与证据可视化平台

面向 CFP（彩色眼底照片）的 **9 标签多标签研究平台**。上传一张眼底图后，平台返回
9 个彼此独立的 sigmoid 概率、验证集阈值判定与温度校准概率，并给出 Grad-CAM 解释图和
基于模型事实的结构化报告；配置华为云 MaaS 后可再生成一段自然语言报告。

> **研究用途，不构成临床诊断。**
> `csc` 为 exploratory 标签，不进入核心 macro 结论。
> IDRID 的 train/val **已参与训练**，只有官方 official test 103 张是 holdout，
> 不能宣称是"严格 unseen-dataset external validation"。

---

## 1. 当前完成度

| 模块 | 状态 | 说明 |
|---|---|---|
| CFP-9 分类 | ✅ 真实模型 | RETFound ViT-L + CFP9Head，Stage 2 seed 42 |
| Grad-CAM 解释 | ✅ 真实 | `POST /v1/explain`，一次 forward 出 9 个标签 + 最多 3 张热力图 |
| LLM 报告 | ✅ 真实（可选） | 华为云 MaaS，纯文本 facts 输入，四道校验 + 模板兜底 |
| 前端 | ✅ | 上传、历史、报告、热力图标签切换 / 透明度 / bbox 叠加 |
| 图像质量评估 | ⚠️ 规则版 | 极简启发式检查，标记 `not_integrated` |
| 病灶分割 / 杯盘比 | ❌ 未接入 | 返回 `null` 或 `available=false`，**不伪造数值** |
| 知识图谱 | ❌ 未接入 | `knowledge_service/` 仅占位 README |

> 说明：仓库早期版本的 README 曾写"热力图/LLM 报告未接入、backend 15 passed"，
> 那是 H2 / L1–L3 之前的快照，已过期。以本文档第 8 节的实测结果为准。

---

## 2. 目录结构

```text
backend/            FastAPI 后端（任务、存储、报告编排、LLM 报告）
frontend/           React + TypeScript + Vite 前端
model_service/      CFP-9 真实推理服务（分类 + Grad-CAM）+ 模型卡 + 阈值/校准
knowledge_service/  知识图谱服务（当前仅占位）
scripts/            本地启动脚本（model_service / backend / frontend）
docker/             nginx 配置
docs/               架构、API、模型接入、热力图、LLM 报告设计、云部署
docker-compose.yml  Docker 演示编排（backend + 前端 nginx，**仅 mock**）
```

模型资产不在仓库里（3.4 GB，被 `.gitignore` 排除），见 3.1。

---

## 3. 验证能力矩阵（clone 后先看这里）

| 档位 | 能验证什么 | 前置条件 | 耗时 |
|---|---|---|---|
| **A. Docker** | 前后端流程、页面交互、状态机、降级行为 | Docker Desktop | ~5 分钟 |
| **B. 源码 + pytest** | 代码正确性、契约、LLM 报告校验逻辑 | Python 3.10 | ~10 分钟 |
| **C. 真实推理** | 模型真实输出、Grad-CAM、真实 LLM 报告 | 上述 + **GPU + 3.4 GB 权重 + MaaS Key** | ~30 分钟 |

> **A 档只验证流程，不代表模型效果。** mock 模式下产物一律带 `is_mock=true`，
> 且 `ALLOW_MOCK_ARTIFACTS` 默认为 `false`，不会生成模拟热力图/分割图。

### 3.1 模型权重

仓库不含权重，需要单独获取（网盘 / OBS / 内部共享），放到：

```text
model_service/checkpoints/stage2_seed42_best.pt
```

| 项 | 值 |
|---|---|
| 文件名 | `stage2_seed42_best.pt`（**不可改名**） |
| 大小 | 3,652,670,853 bytes（3.40 GiB） |
| SHA256 | `083a529a90c99723df0f1c49847894ebcb51cc9f837135061a72de19c8995137` |
| 内容 | 完整 Stage 2 模型（ViT-L backbone + CFP9Head），不含优化器状态 |
| 训练来源 | Stage 1 v2 `seed_42` head → Stage 2 微调，best epoch 33 |

校验（必须先通过再启动，否则服务会主动报错退出）：

```powershell
Get-FileHash .\model_service\checkpoints\stage2_seed42_best.pt -Algorithm SHA256
```

服务启动时会自动做同样的校验（`CFP9_CHECKPOINT_SHA256` 可覆盖期望值，仅供换模型调试）。
路径也可用环境变量 `CFP9_CHECKPOINT` 指定。

---

## 4. 快速开始

### A. Docker（mock 流程演示，无需 GPU / 权重）

```powershell
docker compose up --build
```

打开 <http://localhost:8080>，访问口令 `tongzhi-demo`。

> ⚠️ **不要先把 `.env.example` 复制成 `.env`**：示例里是 `RUN_MODE=real`，
> 而 compose 容器内没有模型服务，复制后所有任务都会失败。
> 只做 Docker 演示时不要创建 `.env`（compose 默认 `RUN_MODE=mock`），
> 或显式设置 `RUN_MODE=mock`。

### B. 源码 + 测试（无需权重）

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\pip install -r backend\requirements-dev.txt
.\.venv\Scripts\python -m pytest backend -q            # 期望 38 passed
.\.venv\Scripts\python -m pytest model_service\tests\test_api.py -q   # 期望 1 passed

cd frontend
npm ci
npm run build                                          # 期望 tsc + vite 通过
```

`model_service\tests\test_explain.py` 需要权重与 CUDA，无权重会失败，属预期，请在 C 档执行。

### C. 真实推理（GPU）

```powershell
# 0) 放权重并校验（见 3.1）
.\.venv\Scripts\pip install -r model_service\requirements.txt

# 1) 配置 .env（从示例复制，不要提交）
Copy-Item .env.example .env
#   确保：RUN_MODE=real
#         RETFOUND_BASE_URL=http://127.0.0.1:9000
#         MAAS_API_KEY=（可选，不填则 LLM 报告回退模板）

# 2) 三个终端分别启动
$env:PYTHON = ".\.venv\Scripts\python.exe"
.\scripts\start_model_service.ps1     # :9000，首次加载会校验 3.4 GB SHA256
.\scripts\start_backend.ps1           # :8000
.\scripts\start_frontend.ps1          # :5173
```

健康检查：

```powershell
Invoke-RestMethod http://127.0.0.1:9000/health
# 期望：model_loaded=true，labels 为 9 个且顺序固定
```

单图命令行推理：

```powershell
.\.venv\Scripts\python model_service\predict.py --image data\smoke_fundus.jpg --device cuda
```

浏览器打开 <http://127.0.0.1:5173>，口令 `tongzhi-demo`，上传一张眼底图即可走完整链路。

---

## 5. 模型输出与决策规则

9 个标签独立 sigmoid（不是 softmax，不是互斥分类），顺序**固定不可变**：

```text
normal, dr, glaucoma, csc, disc_edema,
macular_scar, myopia, retinal_det, retinitis_pig
```

每个标签返回：原始 logit、原始 sigmoid 概率、温度校准概率、val 阈值（logit 与概率两种表示）、
是否阳性、是否 exploratory。

```text
阳性判定：positive = raw_logit > threshold_logit
展示排序：calibrated_probability 降序（只影响展示与 top-3 出图，不参与判定）
```

- 阈值：validation split，specificity = 0.90
- 校准：validation split，逐标签温度缩放
- **阈值与温度均未使用 test / IDRID official holdout 拟合**
- `normal` 表示"未检出本模型覆盖的病变"，**不等于健康人**

---

## 6. 可选模块与降级

| 模块 | 已配置 | 未配置 / 失败时 |
|---|---|---|
| 分类（`/v1/predict`） | 真实模型 | real 模式直接报错，**不回退 mock** |
| Grad-CAM（`/v1/explain`） | 真实 | 回退 `/v1/predict`，`heatmaps=[]` 并写 reason；不生成替代图 |
| LLM 报告 | 真实（MaaS） | 自动回退**规则模板**，`report_source=template`，不伪造内容 |
| 分割 / 杯盘比 | — | 返回 `null` / `available=false` |
| 知识图谱 | — | `missing`，不伪造来源 |

热力图出图规则：只看 `calibrated_probability >= HEATMAP_DISPLAY_MIN_PROB`（默认 0.15）
且该标签为阳性；最多 `GRADCAM_MAX_CAMS`（默认 3）张。质量门禁：

- G1 非全黑（硬失败）
- G2 `norm_std >= 0.05`
- G3 相邻像素相关系数 `>= 0.30`
- G4 两张 CAM 相关 `> 0.98` 仅告警

---

## 7. 华为云 MaaS 配置（可选）

LLM 报告走华为云 ModelArts MaaS 的 OpenAI 兼容接口，**只发送纯文本 facts，不发送图像**。

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `MAAS_API_KEY` | 空 | 不填则 LLM 报告自动回退模板 |
| `MAAS_BASE_URL` | `https://api.modelarts-maas.com/v2` | 区域不同需改 |
| `MAAS_MODEL` | `deepseek-v4.1-flash-1017` | 需在 MaaS 控制台开通 |
| `MAAS_MAX_TOKENS` | `6000` | 推理模型思考会吃 token，低于 4000 易被截断 |
| `MAAS_TIMEOUT` | `90` | 推理模型单次 24–40 s |
| `LLM_REPORT_ENABLED` | `true` | 关闭则直接走模板 |

关键约束（踩过的坑）：

1. 推理模型返回 `reasoning_content`（思考）与 `content`（答案），**只读 `content`**
2. 不支持 `response_format` / `json_schema` / function calling，靠 prompt + 四道校验兜底
3. `finish_reason=length` 视为截断，**不重试**，直接回退模板
4. Key 只放 `.env`（已 gitignore），永不进代码、日志、前端

成本参考：单份报告约 0.02 元（输入 2 元 / 百万 token，输出 8 元 / 百万 token）。

---

## 8. 测试与验收（实测）

| 项 | 命令 | 结果 |
|---|---|---|
| 后端 | `.\.venv\Scripts\python -m pytest backend -q` | **38 passed**（5.4 s） |
| 模型服务契约 | `... -m pytest model_service\tests\test_api.py -q` | **1 passed**（32 s，含权重校验） |
| 模型服务真实解释 | `... -m pytest model_service\tests\test_explain.py -q` | 需 GPU + 权重 |
| 前端 | `npm run build` | tsc + vite 通过 |

真实链路人工验收（本机已完成，外部机器需自备权重）：

- 单图推理 → 9 个概率，`is_mock=false`，峰值显存 < 1 GB
- `/v1/explain` → 3 张热力图，`norm_std` 0.17–0.30，单张 CAM 55–60 ms
- LLM 报告 → `report_source=maas`，1 次成功，24–35 s；错 Key 时 1.2 s 回退 `template`

---

## 9. 已知限制

1. **内部 test 提升不等于外部泛化**。Stage 2 相对 Stage 1 的提升是在同一数据分布内测得的。
2. **IDRID 官方 103 张 holdout 上未证明优势**，方向不利但 95% CI 跨 0，不能宣称显著退化。
3. **校准在域偏移下失效**：holdout 上 ECE 约 0.14–0.21，跨数据集使用需重新校准。
4. `csc` 为 exploratory（val 阳性样本过少），不进入核心 macro 结论。
5. 分割、杯盘比、知识图谱未接入，相关字段返回空，页面显示"未接入"。
6. 图片像素内可能含可识别文字，EXIF 清理不等于完整脱敏。
7. 本平台不重新训练、不重跑 test、不使用 test 选 seed 或调阈值。

---

## 10. 文档索引

- `docs/architecture.md` — 系统架构与数据流
- `docs/api.md` — 接口契约
- `docs/model-integration.md` — 模型接入细节
- `docs/heatmap.md` — Grad-CAM 契约与质量门禁
- `docs/llm-report-design.md` — LLM 报告设计（facts schema、prompt、四道校验）
- `docs/huawei-cloud-deployment.md` — 华为云部署
- `docs/licenses.md` — 数据与依赖许可
- `model_service/model_card.md` — 模型卡
- `docs/codearts-log.md` — CodeArts 开发过程记录

---

## 11. 许可证

代码与文档见仓库根目录许可说明；模型权重基于 RETFound（见 `model_service/RETFound_LICENSE.txt`），
数据集许可与引用见 `docs/licenses.md`。使用前请自行确认各数据集条款。