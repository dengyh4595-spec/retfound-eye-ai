# CFP-9 RETFound 模型服务

本目录是已接入的真实推理服务，不是占位规划。它加载 Stage 2 seed-42 完整 checkpoint，
对外提供与后端 `RetFoundService` 严格对应的 9 标签多标签 HTTP 接口。

## 1. 模型与资产

- 模型：`CFP9-RETFound-Stage2`，`cfp9-v1-stage2-seed42`
- checkpoint：`checkpoints/stage2_seed42_best.pt`
- checkpoint SHA256：
  `083a529a90c99723df0f1c49847894ebcb51cc9f837135061a72de19c8995137`
- manifest SHA256：
  `87cd436aad0118119b884b14f7f17b041c699699f7bc0cf84f4fd66960249c8e`
- best epoch：33
- 标签顺序（强制）：

```text
normal, dr, glaucoma, csc, disc_edema,
macular_scar, myopia, retinal_det, retinitis_pig
```

`csc` 始终为 `exploratory`，不进入核心 macro 结论。

## 2. 推理协议

- `GET /health` 或 `GET /v1/health`
- `POST /v1/predict`
  - `multipart/form-data`
  - `image`: JPG/PNG 眼底彩照
  - `eye_side`: `left|right|unknown`（只透传，不作为模型输入）

每个标签独立输出：

```json
{
  "code": "dr",
  "label": "糖尿病视网膜病变",
  "raw_logit": -0.12,
  "probability": 0.47,
  "calibrated_probability": 0.45,
  "threshold_logit": -0.74,
  "threshold_probability": 0.32,
  "positive": true,
  "exploratory": false
}
```

判定规则：

```text
positive = raw_logit > threshold_logit
```

温度只影响 `calibrated_probability`，不改变阈值判定。阈值和温度均只在验证集拟合，
没有使用 test 或 IDRID official holdout 调整。

## 3. 预处理

必须与训练一致：

1. 最大外轮廓视野裁剪 + 2% margin；
2. 覆盖率 < 0.30 时改为中心正方形裁剪；
3. resize 256×256（cubic）；
4. `Resize(256, BICUBIC)`；
5. `CenterCrop(224)`；
6. ImageNet normalize；
7. 编码器特征 L2 normalize；
8. 9 标签 head。

实现见 `main.py`，契约见 `preprocess.yaml`。单图命令行推理：

```powershell
python model_service\predict.py --image path\to\fundus.jpg --device cuda
```

## 4. 启动

在项目根目录：

```powershell
$env:PYTHON = "python"   # 指向已安装 torch/timm/opencv/fastapi 的 Python
.\scripts\start_model_service.ps1
```

或：

```powershell
python -m uvicorn model_service.main:app --host 127.0.0.1 --port 9000
```

首次启动会校验 3.65 GB checkpoint 的 SHA256 并加载模型，通常需要数十秒。
建议绑定 `127.0.0.1`，不要直接暴露到公网。

## 5. 环境变量

| 变量 | 默认 | 说明 |
|---|---|---|
| `CFP9_CHECKPOINT` | `checkpoints/stage2_seed42_best.pt` | 完整 Stage 2 checkpoint |
| `CFP9_CHECKPOINT_SHA256` | 内置固定值 | 启动时校验 |
| `CFP9_MAX_UPLOAD_MB` | `20` | 单图大小上限 |
| `CFP9_RETFOUND_DIR` | `third_party/RETFound-main` | `models_vit.py` 所在目录 |

## 6. 测试

```powershell
python -m pytest -q model_service\tests
```

测试使用 fake predictor，不会加载 3.65 GB 权重。完整权重 smoke 应单独运行，并确认
`/health` 返回 `model_loaded=true`、`/v1/predict` 返回 9 个标签且 `is_mock=false`。

## 7. 限制

- 研究用途，不构成临床诊断。
- 不是严格 unseen-dataset external validation：IDRID train/val 已参与训练，只有官方
  test 103 张是 holdout。
- 热力图、分割、杯盘比、知识来源未在模型服务中实现，不能伪造。
