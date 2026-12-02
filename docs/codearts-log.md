# CodeArts 开发与验证记录

> 本文档如实记录本项目在 CodeArts 环境中的关键开发与验证步骤，便于后续制作比赛材料。
> **不含任何虚构的 Skill 调用或云资源操作。**

## 1. 环境勘察

- 操作系统：openEuler 22.03 (aarch64)，内核 5.10。
- Python：3.12.13；Node：v22.22.0；npm：10.9.4；git：2.33.0。
- 当前工作目录 `/workspace` 无既有项目；构建产物放在子目录 `/workspace/tongzhi`。
- **Docker 未安装**（`docker --version` 无输出）：容器化配置已提供，但未在本机实际 `docker build/run`。
- pip 直连官方源超时，改用清华镜像 `https://mirrors.tuna.tsinghua.edu.cn/pypi/web/simple` 安装成功；npm 可直接安装依赖。

## 2. 开发过程（按阶段）

1. 定义接口与数据结构：`backend/app/schemas.py`（Pydantic 契约）+ `frontend/src/types/index.ts`（TS 类型）。
2. 后端闭环：上传 → 任务 → 持久化 → mock 分析 → 结果查询；服务适配层 `backend/app/services/*`；单实例工作器 `worker.py`；示例报告种子 `seed.py`。
3. 前端三页：上传分析页、报告详情页、历史任务页，配合 `api/client.ts` 联调。
4. 图像叠加（同画布对齐 + 透明度/缩放）、知识链路（ECharts 图形视图 + 列表视图）、证据跳转。
5. 错误处理、演示口令访问保护、打印样式。
6. 测试与容器化配置：`backend/tests/*`、`Dockerfile`、`docker-compose.yml`、`docker/nginx.conf`。

## 3. 依赖安装

- 后端：`pip install -r requirements-dev.txt`（清华镜像）成功。安装 FastAPI 0.115.6、uvicorn 0.34.0、SQLAlchemy 2.0.36、alembic 1.14.0、pydantic 2.10.4、Pillow 11.1.0、PyMySQL 1.1.1、httpx 0.28.1、pytest 8.3.4 等。
- 前端：`npm install` 成功（77 包）。

## 4. 构建与测试（真实结果）

- 后端测试：`python -m pytest -q` → **12 passed**（覆盖健康检查、访问保护、非法/超大文件拒绝、完整流程、证据引用校验、历史筛选、重试、删除与文件清理、real 模式未配置不回退 mock 等）。
- 前端构建：`npm run build`（`tsc --noEmit && vite build`）→ **类型检查通过**，产物：
  - `dist/index.html` 0.47 kB
  - `dist/assets/index-*.css` 15.61 kB
  - `dist/assets/index-*.js` 1247.61 kB（gzip 414.72 kB；构建提示可进一步代码分割，属提示不影响运行）

## 5. 运行与联调验证（真实结果）

- 启动后端（uvicorn）于端口 **3000**（启动前用脚本探测空闲端口，未终止任何既有服务）。
- 通过真实 HTTP 请求验证：
  - `GET /api/v1/health` → `run_mode=mock`。
  - 无口令访问 `/api/v1/analyses` → `401 unauthorized`。
  - `GET /` 与深链路 `/reports/<id>` → 返回前端 `index.html`（SPA 由后端同源托管）。
  - 示例报告：`is_mock=true`，预测「可疑青光眼改变（模拟）」分数 0.78，附件含 `original/heatmap/segmentation`，`cup_disc_ratio=null`，模块状态 `retfound=mock / quality=not_integrated / explainability=mock / knowledge=mock / report=mock`，证据无悬空引用。
  - 受控附件访问：热力图返回 `200 image/png`（约 72KB），原图返回 `200`（约 60KB）。
  - 完整上传 → 创建任务 → 后台工作器自动处理 → `completed` → 结果可读，证据引用校验通过。
  - 非法文件上传 → `400 invalid_image`。
  - 历史列表 `total=1`、模式均为 `mock`。

## 6. 未完成 / 受环境限制

- **浏览器端可视化验证未执行**：环境中无 Chromium/Chrome，尝试安装 Playwright Chromium 因系统缺少 `libnss3/libatk/...` 且依赖安装受文件系统空间限制（`dnf` 报 `/etc` 空间不足）而中止。因此前端仅通过「类型检查 + 生产构建 + SPA 静态可达」验证，未做真实浏览器的交互回归（上传、热力图开关、知识节点点击、历史流程）截图。
- 未实际构建/运行 Docker 容器（无 Docker 守护进程）。
- 未接入真实 RETFound / 知识图谱 / LLM / OBS（协议已在 `docs/model-integration.md` 说明，`real` 模式未配置会明确报错）。
- 未执行任何华为云资源开通（无凭据与工具）。

## 7. Skill 使用说明

- 开发入口使用了内置的 `huawei-cloud-codearts-coding` 技能获取沙箱/预览规范。
- 未调用任何「云开通 / 部署」类 Skill；不存在虚构调用记录。
## 8. H2-A Grad-CAM 服务与热力图质量门禁

### 本轮目标
在 `model_service` 实现 Grad-CAM 推理侧扩展（`/v1/explain`），只做推理、不动权重，并对热力图建立可追溯的质量门禁。

### 改动文件
- 新增 `model_service/gradcam.py`：Grad-CAM 封装、`CropMeta`、质量门禁 `evaluate_cam_quality` / `neighbor_correlation`。
- 改 `model_service/main.py`：新增 `/v1/explain` 与统一口径的 `_build_labels`；加载时 `del ckpt + gc.collect()` 修复 8G 卡首次 CUDA 分配 OOM。
- 改 `model_service/predict.py`：新增 `crop_fundus_with_meta()`（保留 `crop_fundus()` 原签名）。
- 改 `model_service/preprocess.yaml`：补写遗漏的 `crop_fundus` 步骤。
- 改 `model_service/requirements.txt`：`grad-cam==1.5.5`、`ttach==0.0.3`。
- 新增 `model_service/tests/test_explain.py`、`docs/heatmap.md`。

### 关键工程决策（经与用户确认）
- 8GB 显存下“单次 forward + retain_graph + 3 次 backward”会随机 OOM；改为**每标签独立 forward + backward(retain_graph=False)，算完即释放**，峰值显存降到 0.6GB 级。
- 判定“热力图有没有内容”用**归一化后 `norm_std`**，raw_std 仅作参考打印，不作门禁。
- 质量门禁：G1 非全黑（硬失败）、G2 `norm_std>=0.05`、G3 `neighbor_corr>=0.30`、G4 两两相关 `>0.98` 记 warning（不阻断）。

### 测试与验证（真实结果）
- 快速子集：`python -m pytest model_service/tests/test_explain.py -k "not real and not peak"` → **8 passed, 4 deselected**（numpy 1.26.4）。
- 真实子集：`... -k "real or peak"` → **4 passed**，parity logits 一致，3 张热力图全 PASS：
  - retinal_det：norm_std=0.2985，neighbor_corr=0.7181
  - glaucoma：norm_std=0.1736，neighbor_corr=0.5237
  - normal：norm_std=0.2619，neighbor_corr=0.7049
  - peak_vram_gb=0.613，per_cam_ms≈184，单图体积≈333KB，pairwise_corr 无 >0.98。
- 全量 `model_service/tests` → **12 passed, 1 failed**；唯一失败 `test_api.py::test_health_and_predict_contract` 为沙箱禁止 `127.0.0.1` 网络（`WinError 10051`，发生在 TestClient 建 localhost socketpair 时），与本次改动无关。
- 提交信息：`[codearts] H2-A heatmap quality gate fix`。
