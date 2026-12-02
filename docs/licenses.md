# 第三方依赖与许可证说明

本项目自身代码可自由用于比赛与内部评估。以下为运行时/构建期依赖及其常见开源许可证，**上线前请以各项目官方 LICENSE 为准**并保留相应声明。

## 后端（Python）

| 依赖 | 版本 | 许可证（常见） | 用途 |
| --- | --- | --- | --- |
| fastapi | 0.115.6 | MIT | Web 框架 |
| uvicorn[standard] | 0.34.0 | BSD-3-Clause | ASGI 服务器 |
| SQLAlchemy | 2.0.36 | MIT | ORM |
| alembic | 1.14.0 | MIT | 数据库迁移 |
| pydantic | 2.10.4 | MIT | 数据校验 |
| pydantic-settings | 2.7.0 | MIT | 配置加载 |
| python-multipart | 0.0.20 | Apache-2.0 | 表单/文件上传解析 |
| Pillow | 11.1.0 | HPND (PIL Software License) | 图像处理 |
| PyMySQL | 1.1.1 | MIT | MySQL 驱动 |
| httpx | 0.28.1 | BSD-3-Clause | HTTP 客户端（真实服务接入） |
| pytest（开发） | 8.3.4 | MIT | 测试 |
| torch | 2.8.0+cu128 | BSD-3-Clause | CFP-9 推理 |
| torchvision | 0.23.0+cu128 | BSD-3-Clause | 图像变换 |
| timm | 0.9.2 | Apache-2.0 | ViT 组件 |
| opencv-python-headless | 4.11.0.86 | Apache-2.0 | 视野裁剪 |
| numpy | 1.26.4 | BSD-3-Clause | 数值计算 |

## 前端（Node / TypeScript）

| 依赖 | 版本 | 许可证（常见） | 用途 |
| --- | --- | --- | --- |
| react | 18.3.1 | MIT | UI 框架 |
| react-dom | 18.3.1 | MIT | DOM 渲染 |
| react-router-dom | 6.28.0 | MIT | 路由 |
| echarts | 5.5.1 | Apache-2.0 | 知识链路图谱可视化 |
| echarts-for-react | 3.0.2 | MIT | ECharts 的 React 封装 |
| vite（开发） | 5.4.11 | MIT | 构建工具 |
| typescript（开发） | 5.6.3 | Apache-2.0 | 类型系统 |
| @vitejs/plugin-react（开发） | 4.3.4 | MIT | Vite React 插件 |

## 容器基础镜像

| 镜像 | 许可证（常见） |
| --- | --- |
| `python:3.12-slim` | PSF / 各发行包许可证 |
| `node:22-alpine` | MIT 等（Node.js 及 Alpine 包） |
| `nginx:1.27-alpine` | BSD-2-Clause（Nginx）等 |

## 演示素材

- 示例报告使用的「眼底彩照风格」占位图由本项目代码（`backend/app/utils/imaging.py` 的 `generate_placeholder_fundus`）**程序化合成**，非真实患者照片、非第三方素材，无版权与隐私问题。
- 模拟热力图/分割图同样由代码合成。
- 示例知识节点与来源均为**自拟示例文本**，未引用真实论文、DOI 或医学出处。

## 注意

- 依赖版本已在 `backend/requirements*.txt`、`model_service/requirements.txt` 与 `frontend/package.json` 中锁定，以保证可复现构建。
- RETFound 代码与许可声明见 `model_service/third_party/RETFound-main/LICENSE` 与 `model_service/RETFound_LICENSE.txt`；再分发模型或代码前请核对上游许可。
- 若用于商业分发，请逐一核对各依赖 LICENSE 原文并在发行物中附带声明文件。
