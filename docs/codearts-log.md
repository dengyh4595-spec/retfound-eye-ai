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
## 9. H2-B 热力图展示链路（后端装配 + 前端叠加）

### 本轮目标
把 `model_service` 已产出的多张 Grad-CAM 热力图（`/v1/explain`）接入后端报告装配与前端展示：
报告页可按标签切换查看真实热力图，并默认关闭模拟产物，避免 mock 合成图冒充真实解释。
**本轮只改 `backend/` 与 `frontend/`，`model_service` 未改动。**

### 契约变更（这是主动变更，不是迁就实现）
- **默认关闭模拟产物**：新增 `allow_mock_artifacts=False`。默认配置下报告 `image_artifacts`
  只含 `original`，`heatmap` 数量为 0，`explainability` 模块状态 `reason="mock_artifacts_disabled"`。
  这是有意的契约变更——不允许 mock 合成图顶替真实解释；旧行为由显式开关完整保留覆盖。
- **新增 `heatmap_display_min_prob=0.15`**：只对 `positive=true` 且 `calibrated_probability >= 0.15`
  的标签生成热力图；`labels[]` 9 个概率仍全量返回、不参与过滤；该值只决定“是否渲染热力图”，
  **不参与阳性判定，也不写入 `thresholds.json`**。
- **pipeline happy path 只调 `/v1/explain` 一次**，用其 `labels` 作为本次预测；仅在 explain 失败/超时时
  回退 `/v1/predict`，此时 `heatmaps` 置空并写 `reason`，**不允许任何 mock 图补位**。
- `access_path` 始终为相对路径，**不暴露服务器绝对路径**。

### 改动文件
- 后端：`config.py`（4 个开关/参数）、`schemas.py`（Artifact 扩展 label 等字段、ModuleStatus 增 reason）、
  `services/retfound.py`（抽出 `parse_prediction`）、`services/explainability.py`（重写，按标签/概率/上限过滤并装配）、
  `services/pipeline.py`（调用顺序与证据 id）、`services/report.py`（find-1 及说明文案按有无热力图条件化，保留 find-1 结构）。
- 前端：`types/index.ts`、`components/ImageViewer.tsx`（标签切换 + 整图叠加，无图时明确提示不显示占位图）、
  `pages/ReportPage.tsx`（逐张热力图卡片 + 无图卡片）。
- 测试：`tests/test_api.py`（`test_full_flow` 按新契约改写、新增 `test_mock_artifacts_enabled` 与
  `test_real_explain_pipeline_multi_heatmap`）、`tests/test_services.py`（新增多热力图与阈值用例）。

### 测试与验证（真实结果）
- `backend/tests/test_services.py` → **5 passed**（含新增 `test_real_explain_multiple_heatmaps_and_threshold`：
  `[a.label ...] == ["dr","glaucoma"]`、`id=="tid-heatmap-dr"`、`transform["orig_w"]==800`、`status ok`）。
- **沙箱环境限制**：`backend/tests/test_api.py` 的 13 个用例在本沙箱全部
  `OSError: [WinError 10051]`（`TestClient` 建立 localhost socketpair 被禁，发生在任何业务代码之前），
  属环境问题、非代码问题。**该组 API 用例需在非沙箱环境运行**；`model_service/tests/test_api.py` 同理。
- 为在沙箱内仍验证 API 接线，另写一次性 ASGI 直连脚本（`httpx.ASGITransport`，绕开 socketpair，
  **不修改仓库测试**，运行后删除），复现三个核心用例并全部通过：
  - 默认关闭 mock 产物：`types=={"original"}`、heatmap 计数 0、`reason=="mock_artifacts_disabled"`、证据无悬空引用。
  - `allow_mock_artifacts=true`：`{original,heatmap,segmentation}` 齐全、256×256、热力图附件 `200 image/png` 非空。
  - real explain 多热力图：`mode=="real"`、2 张、`label∈{dr,glaucoma}`、768×512、`access_path` 无 `/data/`、
    `*-ev-heatmap-*` 证据存在、附件 `200 image/png` 非空。
- 前端 `npm run build` → **通过**（`tsc --noEmit` 无错）：
  ```
  ✓ 630 modules transformed.
  dist/index.html                     0.47 kB │ gzip:   0.38 kB
  dist/assets/index-BEgRswqv.css     16.18 kB │ gzip:   3.98 kB
  dist/assets/index-CGPKzq70.js   1,250.48 kB │ gzip: 415.72 kB
  ✓ built in 12.03s
  ```
  （仅有常规 chunk >500 kB 提示，属提示不影响运行。）

### 端到端与截图（环境受限说明）
- 沙箱禁止 localhost 跨进程 socket：`uvicorn` 启动即在 `_make_self_pipe` 阶段
  `OSError: [WinError 10051]`，早于业务代码。因此无法启动 `model_service`/`backend`，
  也无法用 headless 浏览器访问 `127.0.0.1` → **真实跨进程端到端与 `docs/img/heatmap-ui.png`
  截图在本沙箱不可行**。按约定退方案 A：以“生产构建产物 + 上述进程内 real 接线验证 + 文字说明”
  替代，**不伪造截图**。
- 另：`.env` 中 `EXPLAINABILITY_BASE_URL` 被注释，真实 explain 端到端需显式设置该环境变量。

### 耗时口径说明（per_cam_ms=183.9 vs 表格 56ms）
- `per_cam_ms=183.9` 的真实口径见 `model_service/tests/test_explain.py`：
  `per_cam_ms = elapsed * 1000 / len(heatmaps)`，其中 `elapsed` 是**整次 `/v1/explain` 请求的总耗时**，
  含视野裁剪预处理、每个标签一次 forward + backward、质量门禁统计、热力图上色与 PNG 编码，
  再除以热力图张数。它是“**每张 CAM 的综合摊销耗时**”，不是纯推理时延。
- 表格中的 `56ms` 若指 `/v1/predict` 的**单次纯 forward 推理**（不含 backward、不含 CAM 计算、
  不含 PNG 编码、不含多标签摊销），则二者测量对象不同、**不可直接比较，也不矛盾**。
  该 `56ms` 的测量上下文本仓库无留档，引用前应以实测命令复核。

### 提交信息
`[codearts] H2-B heatmap display`
## 10. H2-B 修复：解释服务回退与结构指标兜底

### 本轮修复
- **BUG-1（阻断级）**：`Settings` 增加 `@model_validator(mode="after")`，`EXPLAINABILITY_BASE_URL`
  为空时回退到 `RETFOUND_BASE_URL`（二者是同一个 model_service 的不同端点）；回退生效时启动日志打印
  `explainability_base_url 未配置，已回退到 retfound_base_url=<url>`。两者都为空仍保持 missing 语义；
  显式设置以显式值为准。`.env` 未改动（`EXPLAINABILITY_BASE_URL` 仍为注释）。
  - `KNOWLEDGE_BASE_URL` / `REPORT_BASE_URL` 是**独立服务**（`/v1/retrieve`、`/v1/report`），
    不是模型服务端点，**不做回退**，保持 missing，避免把请求打到不存在的接口。
- **BUG-2**：real 模式下 `StructuralMetrics` 增加 `available` 字段；`_real_explain` 与 `pipeline`
  在未接入测量时返回对象 + `available=false`（与 mock 形态一致）；前端 CDR / 盘沿面积比卡片显示
  “未接入”，不显示 0 或占位数值。
- **口径澄清**：`probability`=原始 sigmoid，`calibrated_probability`=温度校准后概率；阳性判定用
  `raw_logit > threshold_logit`。前端热力图卡片与标签表统一显示 `calibrated_probability` 并加
  tooltip“已做温度校准；阈值判定使用 raw_logit”。`docs/heatmap.md` 附实测对照表。
- **排查结论**：全仓未发现用 `probability` 做阳性判定的地方。判定来自 model_service 的 `positive`
  字段；热力图仅用 `calibrated_probability` 做**展示门槛**；报告摘要展示 `calibrated_probability`。

### 单测
- 新增 `tests/test_config.py` 3 例：仅设 `RETFOUND_BASE_URL` → 回退；两者都不设 → `None`；
  显式设置 `EXPLAINABILITY_BASE_URL` → 不被覆盖。
- `tests/test_services.py`：real explain 断言 `metrics.available is False`；新增 real pipeline 在
  explain 未配置时 `structural_metrics.available is False` 且 `cup_disc_ratio is None`。

### 验收（真实结果）
- `pytest backend -q`：**9 passed, 13 errors**。13 个 `test_api` 为沙箱禁止 localhost socketpair 的
  `WinError 10051`（需非沙箱环境），与本次改动无关。
- **真实端到端**（沙箱无法起 9000 端口服务，采用**进程内真实模型 + 进程内 ASGI**，不伪造）：
  - model_service `/v1/explain` 真实输出：`status=ok`，阳性 `normal/glaucoma/myopia/retinal_det`，
    3 张 768×768 热力图（retinal_det cal 0.876 / glaucoma cal 0.176 / normal cal 0.048）。
  - backend 装配：`explainability=ok（2 张）`；`structural_metrics.available=false`。
  - artifacts：`original(768×768)` + `heatmap-retinal_det(cal 0.876)` + `heatmap-glaucoma(cal 0.176)`，
    均 768×768；normal 因 cal 0.048 < `heatmap_display_min_prob=0.15` 被正确地不出图。
- `npm run build` 通过（630 modules，`index-D_SGZSW8.js`）。
- Edge headless 截图：沙箱禁止 localhost，无法起 5173/8000 服务，未生成 `docs/img/heatmap-ui.png`；
  如实记录，不伪造。

### 提交信息
`[codearts] H2-B fix explain fallback and structural metrics`
## 11. L1 LLM 报告生成模块设计（仅设计，不实现）

- 新增 `docs/llm-report-design.md`：以 IHRAS 六段式 prompt 骨架（Capacity/Role/Insight/Statement/Personality/Experiment）设计「结构化 facts → 中文筛查报告」模块；借鉴 Glaucoma-CoT 六步报告顺序（明确本项目 LLM 只看文本 facts、不看图的差异）、RetSTA 术语标准化思路（本项目改用固定 name_zh 映射）、Guardrails AI 的 validator+reask 思想（不引入依赖）、并说明 Instructor 因 MaaS 端点不支持 response_format/tool calling 而不可用。
- 文档含：Facts JSON Schema（白名单，禁 raw_logit/图像/患者信息）、Report Pydantic 契约（summary 60–200 字、findings/evidence_ids、recommendations、report_source、disclaimer）、完整 system+user prompt 原文、四道校验（结构/事实/证据/措辞）伪代码与失败重试 1 次→模板兜底链路、回退 reason 枚举与可观测字段（latency/tokens/reasoning，日志不写 API Key）、3 个真实 case（dr 阳性/全阴性/质量 reject）验收口径。硬契约（9 标签顺序、csc exploratory、normal 口径、禁诊断黑名单、只读 content、max_tokens≥2000）全文落档。
- **本轮只设计不实现**：未改任何代码/配置，未跑测试与服务；所有示例数值均标注「示例值」。
- 提交信息：`[codearts] L1 llm report design`
## 12. L2 LLM 报告生成模块实现

按 `docs/llm-report-design.md` 落地「结构化 facts → 中文筛查报告」链路：报告进程内直调 MaaS，四道校验失败重试 1 次后模板兜底，结果随 `AnalysisResult` 一并返回。分 8 个补丁串行提交。

### 改动文件（合计 12 files, +1025 / -81）
- 新增 `llm_schema.py`（92）：Facts / Report Pydantic 契约，全 `extra="forbid"`，`summary` 约束 60–200 字。
- 新增 `llm_facts.py`（100）：`build_facts()`，固定 9 标签顺序、csc 恒 exploratory，禁 raw_logit / 患者信息 / 图像。
- 新增 `llm_client.py`（80）：`MaaSClient`，只读 `choices[0].message.content`，暴露 `MaaSResult.finish_reason` 与 `truncated` 判定。
- 新增 `llm_report.py`（256）：`generate_report()` 编排——prompt 组装、四道校验、重试 1 次、模板兜底、meta（latency / tokens / reasons）记录。
- 新增 `report_template.py`（107）：`build_template_report()` 模板兜底，含 reject 分支。
- 修改 `report.py`（+175 / -81 重写）：`_real_generate` 改为进程内直调 MaaS，删 `report_base_url` 判断与 503 分支；`ReportOutput` 增 `llm_report` / `llm_meta`；异常降级不抛 500。
- 修改 `schemas.py`（+5）、`pipeline.py`（+2）：`AnalysisResult` 暴露 `llm_report` / `llm_meta` 并透传。
- 修改 `explainability.py`（+3）：heatmap `Artifact` 写 `meta.norm_std` / `meta.neighbor_corr`。
- 修改 `config.py`（+12）：`llm_report_enabled`、`maas_timeout=90`、`maas_max_tokens=6000` 等。
- 修改 `test_api.py`（+5 / -1）、`test_llm_report.py`（+269，15 例）。

### 关键工程决策（经与用户确认）
- **facts 白名单**：只给 9 标签阳性概率（round 2）、阈值、热力图结构指标（`cam_norm_std` / `neighbor_corr`，round 3）；禁 raw_logit / 患者信息 / 图像。质量模块恒 `not_integrated` → `quality_flag="unknown"`、`quality_score=null`，禁编造质量结论。
- **进程内直调 MaaS**：report 不再走 `report_base_url` HTTP，删 503 分支（字段保留、不参与）；失败降级 template 而非 500。
- **四道校验**：结构（schema）→ 事实（数字白名单）→ 证据（`evidence_ids ⊆ facts`）→ 措辞（禁诊断黑名单 / csc exploratory），任一失败重试 1 次后模板兜底。
- **evidence_ids 置空契约**：`report_sections` 与 `findings` 的 `evidence_ids` 一律传 `[]`——否则 pipeline 第 8 步 `evidence_reference_error` 必 500（LLM 给的是 `label:dr` / `heatmap:dr`，不在 evidence 列表）。LLM 原始引用只保留在 `llm_report.findings[]`，**pipeline 第 8 步校验不放宽**。
- **推理预算**：`max_tokens 2000 → 6000`（reasoning 7465 字符耗光预算致 content 为空），`timeout 60 → 90s`（实测 24–40s、偶发更高）；`truncated`（content 空 + `finish_reason=length`）直接 break 不重试。
- **reject 语义**：`quality_flag=reject` 时 `findings` 必须为空数组，只说明质量不合格 + 建议重新采集；模板兜底同步 reject 分支；prompt 加 Experiment H 条。
- **数字规则**：正文禁阿拉伯数字（除 facts 直接给出的概率 / 阈值原样照抄），中文数量用「三项」表述——修复模型名 `CFP9-RETFound-Stage2` 中的「9」触发 `fact_mismatch`。

### 测试与验证（真实结果）
- `python -m compileall -q backend/app backend/tests`：`exit=0`。
- `test_llm_report.py` 共 15 例：`strip_fence` / 数字校验 / 证据校验 / 措辞校验，以及成功、两次超时兜底、HTTP 500、非 JSON、空 content 忽略 reasoning、重试后成功、truncated 不重试、reject 无 findings、prompt reject 规则。
- 真实链路实测（用户外部环境）：`max_tokens=2000` → `finish_reason=length` 截断；提至 4000 / 6000 后 content 正常、单次耗时 24–32s。
- `grep reasoning_content`：仅出现在「绝不读取」注释与测试构造数据，无读取赋值。
- 明文 key 扫描（`sk-{16,}` / `api_key=...`）：无命中；`MAAS_API_KEY` 只读环境变量。
- 沙箱不跑 pytest / uvicorn（WinError 10051），单测由外部环境执行。

### 提交信息（8 补丁序列）
- `e3796c3` L2-a heatmap stats plumbing
- `d96f4df` L2-b llm report orchestration
- `38d9e60` L2-c report wiring
- `f98dc43` L2-d expose llm report
- `9c2de21` L2-e llm report tests
- `3417205` L2-f llm report guard and off switch
- `79a78ee` L2-g fix reasoning budget and digits rule
- `707885b` L2-h reject semantics and timeout
## 13. L3 前端渲染 LLM 报告

按 `docs/llm-report-design.md` §4.2，在前端渲染 L2 后端新增的 `llm_report` / `llm_meta`。核心规则：`llm_report=null`（mock）保持旧渲染、旧代码一行不删；`llm_report` 非 null（real）用三段式替换 `report_sections` 区块；两种模式都不空白。

### 改动文件（5 个前端文件，+282 / -28）
- `types/index.ts`（+34）：新增 `LlmReport` / `LlmFinding` / `LlmRecommendation` / `LlmMeta`；`AnalysisResult` 加可选字段 `llm_report?`、`llm_meta?`。
- `components/ReportSourceBadge.tsx`（新增 27 行）：`maas` → 绿色「AI 摘要 · 华为云 MaaS」；`template` → 橙色「模板生成 · AI 服务不可用」；两者按 source 必显，`title` 展示 attempts 与 latency_ms。
- `components/FindingsList.tsx`（新增 114 行）：findings 逐条（中文标签 + csc 探索性徽标 + statement + evidence 小标签）；`label:<x>` 定位并高亮标签行；`heatmap:<x>` 存在则切到该图、不存在则灰置禁点且 title「本次未生成该标签热力图」（不伪造图）；findings 为空显示「本次未检出本模型覆盖的病变」；recommendations 逐条列出，`soon/urgent` 用醒目徽标。
- `components/DisclaimerBlock.tsx`（新增 6 行）：常显、不可关闭、不可折叠，文案取 `llm_report.disclaimer`，前端不改写。
- `pages/ReportPage.tsx`（+101 / -28）：接入三组件；`label-row` 加定位 id 与高亮；ImageViewer 外层加 `ref` 以支持按序切换热力图 tab；`llm_report` 非 null 走三段式、null 走原 `report_sections`（旧分支原样保留）。

### 关键约束落实
- 前端不计算任何概率 / 阈值；中文标签映射取自 `prediction.labels[]`（code + 中文 label + exploratory），不硬编码；热力图切换按 heatmap 产物顺序索引点击，不伪造图片。
- 不新增轮询逻辑（报告实测 20–40s，渲染层不假设秒回）；不引入图表 / UI / 状态库；后端文件零改动。
- 硬约束：无「确诊 / 诊断为 / 建议手术 / 建议用药」字样，无新增「健康」表述。

### 静态自检（真实结果）
- `tsc --noEmit --pretty false`：`exit=0`（本地 `node_modules` 已存在，未执行 `npm install`）。
- `grep "模拟|mock|示例数据"`：报告页命中均处于 `is_mock` / `mode==="mock"` 分支，real 模式不显示；`ReportPage` 第 274 行为「真实模式不展示模拟内容」的说明、第 633 行为通用免责脚注；其余为类型定义 / CSS 变量 / 上传页 mock 提示（UploadPage 非本轮范围），均保留。
- 未运行 `npm run dev` / `npm run build` / `pytest`（沙箱起不了 vite）。

### 提交信息
`[codearts] L3 llm report frontend`
