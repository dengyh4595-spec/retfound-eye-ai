# 瞳知 · 眼底多病辅助筛查与证据可视化平台

面向 CFP（彩色眼底照片）的 **9 标签多标签研究平台**。前端上传图片后，后端调用本地
CFP-9 RETFound 推理服务，返回 9 个彼此独立的 sigmoid 概率、验证集阈值判定与校准概率，
并生成可追溯的部分报告。

> **研究用途，不构成临床诊断。**  
> csc 为 exploratory 标签；IDRID train/val 已参与训练，只有官方 test 103 张是 holdout，
> 不能宣称是严格 unseen-dataset external validation。

---

## 1. 当前完成度

已实现：

- 前端：上传、预览、眼别、异步状态、历史、重试、删除、报告、9 标签结果表。
- 后端：FastAPI + SQLite + 单实例后台任务；真实/模拟双模式。
- 真实模型服务：`model_service/`，加载 Stage 2 seed-42 checkpoint，提供 `/v1/predict`。
- 9 标签契约：`normal, dr, glaucoma, csc, disc_edema, macular_scar, myopia, retinal_det, retinitis_pig`。
- 可选模块降级：解释/知识/报告未配置时标记 `missing`，任务仍完成，不伪造模拟内容。
- 模型完整性：启动时校验 checkpoint SHA256，并校验标签顺序。
- 测试：后端 15 passed；模型服务契约测试 1 passed；前端 TypeScript + Vite 构建通过。

当前未接入：

- 真实热力图 / 分割图；
- 真实杯盘比等结构测量；
- 真实知识图谱；
- 真实 LLM 报告。

未接入模块在页面和 `module_statuses` 中明确显示，不用 mock 冒充 real。

---

## 2. 目录

```text
backend/          FastAPI 后端
frontend/         React + TypeScript + Vite 前端
model_service/    CFP-9 真实推理服务 + checkpoint + 模型卡
docs/             架构、API、模型接入、部署文档
scripts/          本地启动脚本
.docker/          Docker 相关文件（可选）
```

模型资产：

```text
model_service/checkpoints/stage2_seed42_best.pt
```

checkpoint SHA256：

```text
083a529a90c99723df0f1c49847894ebcb51cc9f837135061a72de19c8995137
```

manifest SHA256：

```text
87cd436aad0118119b884b14f7f17b041c699699f7bc0cf84f4fd66960249c8e
```

---

## 3. 环境要求

- Python 3.10（已验证 3.10.19）
- torch 2.8.0+cu128 / torchvision 0.23.0+cu128
- timm 0.9.2、opencv、Pillow、FastAPI、uvicorn
- Node.js + npm（前端）
- 建议 NVIDIA GPU；CPU 也可运行但较慢

安装后端与模型服务依赖：

```powershell
$env:PYTHON = "python"
& $env:PYTHON -m pip install -r backend\requirements-dev.txt
& $env:PYTHON -m pip install -r model_service\requirements.txt
```

> `model_service/requirements.txt` 包含 torch/torchvision。已有匹配 CUDA 环境时，不必重复安装。

---

## 4. 启动

### 4.1 模型服务（端口 9000）

```powershell
$env:PYTHON = "python"
.\scripts\start_model_service.ps1
```

首次启动会校验约 3.65 GB checkpoint 并加载模型。健康检查：

```powershell
Invoke-RestMethod http://127.0.0.1:9000/health
```

应看到 `model_loaded=true` 和 9 个标签。

### 4.2 后端（端口 8000）

另开终端：

```powershell
$env:PYTHON = "python"
.\scripts\start_backend.ps1
```

`.env` 已配置：

```text
RUN_MODE=real
RETFOUND_BASE_URL=http://127.0.0.1:9000
```

### 4.3 前端（端口 5173）

另开终端：

```powershell
.\scripts\start_frontend.ps1
```

打开 <http://127.0.0.1:5173>，默认访问口令 `tongzhi-demo`。

### 4.4 单端口（可选）

```powershell
cd frontend
npm install
npm run build

cd ..\backend
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000>。

---

## 5. 模型输出与决策规则

9 个标签独立 sigmoid，不是 softmax，不是互斥单分类：

```text
normal, dr, glaucoma, csc, disc_edema,
macular_scar, myopia, retinal_det, retinitis_pig
```

每个标签展示：

- 原始 logit
- 原始 sigmoid 概率
- 温度校准概率
- 验证集阈值（logit 与概率两种表示）
- 是否阳性
- 是否 exploratory

决策：

```text
positive = raw_logit > threshold_logit
```

阈值与温度只在 validation 上确定，未使用 test 或 IDRID official holdout 调参。
前端“最高校准概率”只是展示值，不是整体患病概率。

单图命令行推理：

```powershell
python model_service\predict.py --image path\to\fundus.jpg --device cuda
```

---

## 6. 可选模块与降级

| 模块 | 当前状态 | 未配置时 |
|---|---|---|
| CFP-9 分类 | 已接入真实模型 | 未配置则任务失败，不回退 mock |
| 图像质量 | `not_integrated` | 仅显示状态 |
| 热力图/分割 | 未接入 | `missing`，不生成模拟图 |
| 结构测量 | 未接入 | `null`，不伪造杯盘比 |
| 知识图谱 | 未接入 | `missing`，不伪造来源 |
| 报告生成 | 未接入 | 生成本地规则摘要，标记 `missing` |

---

## 7. 测试与验收

```powershell
cd backend
python -m pytest -q

cd ..\
python -m pytest -q model_service\tests

cd frontend
npm run build
```

已执行结果：

- backend：**15 passed**
- model_service：**1 passed**
- frontend：**tsc + vite build 通过**
- 真实 checkpoint：加载成功，9 标签推理成功，`is_mock=false`
- 端到端：上传 → 真实模型 → 部分报告完成；可选模块均为 `missing`，无 mock 附件

---

## 8. 数据与限制

- 训练数据版本：manifest v1，SHA256 `87cd436aad0118119b884b14f7f17b041c699699f7bc0cf84f4fd66960249c8e`。
- 不使用 OCT、`06_Fundus_CFP` 伪标签、Pterygium、DDR grade 5。
- csc 为 exploratory，不进入核心 macro 结论。
- 本平台不重新训练、不重跑 test、不使用 test 选 seed 或调阈值。
- 模型输出不能替代医师诊断；任何阳性标签均需人工复核。
- 图片像素内可能含可识别文字，EXIF 清理不等于完整脱敏。

---

## 9. 文档

- `docs/architecture.md`
- `docs/api.md`
- `docs/model-integration.md`
- `model_service/README.md`
- `model_service/model_card.md`
- `docs/licenses.md`
