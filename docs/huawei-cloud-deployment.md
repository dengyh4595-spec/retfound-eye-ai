# 华为云部署说明（含 RDS / OBS 预留）

> 本文档给出接入华为云的手动部署路径。**当前执行环境未提供华为云凭据与部署工具，未实际创建任何付费云资源**；
> 本地可运行、容器化配置已完成，云上开通需你确认后按本文执行。见文末「阻塞项」。

## 1. 资源规划与费用风险（开通前需确认）

| 资源 | 用途 | 费用风险 |
| --- | --- | --- |
| ECS（弹性云服务器） | 运行 Docker Compose（backend + web/nginx） | 按规格/时长计费 |
| RDS for MySQL | 生产数据库（替换本地 SQLite） | 实例 + 存储 + 备份计费 |
| OBS 对象存储 | 图片与结果文件存储（替换本地目录） | 存储 + 请求 + 流量计费 |
| EIP / 带宽 | 公网访问 | 按带宽/流量计费 |
| （可选）域名 + 证书 | HTTPS 访问 | 域名与证书费用 |

> 请在创建任何付费资源前确认规格与预算。本仓库不包含自动化开通脚本。

## 2. 数据库：切换到 RDS for MySQL

1. 在 RDS 创建 MySQL 实例与库 `tongzhi`（字符集 `utf8mb4`）。
2. 配置安全组放通来自 ECS 的 3306。
3. 设置环境变量：
   ```
   DATABASE_URL=mysql+pymysql://<user>:<password>@<rds-host>:3306/tongzhi?charset=utf8mb4
   ```
   （`PyMySQL` 已在 `backend/requirements.txt` 中。）
4. 初始化表结构（二选一）：
   - Alembic：`cd backend && alembic upgrade head`
   - 或首次启动时应用自动 `create_all`
5. 迁移前先备份；生产变更建议走 Alembic 版本管理。

## 3. 文件存储：切换 OBS

1. 创建 OBS 桶（私有读写），记录 endpoint/bucket。
2. 实现 `backend/app/services/storage.py` 中 `OBSStorage` 的 `save/read/path/delete`（可用华为云 OBS Python SDK）。
3. 设置 `STORAGE_BACKEND=obs` 及 OBS 凭据（建议使用 IAM 委托或临时凭证，不写入仓库）。
4. 受控访问仍走后端 `/api/v1/...` 接口（后端从 OBS 读取后流转发），不直接暴露对象 URL。

> 当前 `OBSStorage` 为占位，调用会抛出明确异常，不会静默降级到本地。

## 4. 应用部署（Docker Compose）

在 ECS 上：

```bash
git clone <your-private-repo> tongzhi && cd tongzhi
cp .env.example .env
# 编辑 .env：RUN_MODE、DEMO_ACCESS_TOKEN（强口令）、DATABASE_URL、STORAGE_* 等
docker compose up -d --build
# 访问 http://<ECS-EIP>:8080
```

- `web` 容器内 Nginx 托管前端静态资源，并将 `/api` 反代到 `backend:8000`。
- `backend` 挂载 `./data` 卷（若用 RDS + OBS，则本地卷仅作临时）。
- 建议在 web 前再加一层华为云 WAF/ELB 与 HTTPS 证书。

## 5. 公网安全清单

- [ ] 修改 `DEMO_ACCESS_TOKEN` 为强口令，或接入 IAM / API 网关鉴权替换演示口令。
- [ ] `ENABLE_ACCESS_CONTROL=true`，确认图片接口同样受控。
- [ ] 只暴露 80/443；数据库、8000 不暴露公网，仅内网。
- [ ] 配置 HTTPS，开启安全组最小化。
- [ ] 关闭 `APP_ENV=production` 下的调试信息；日志不记录图像内容/口令。
- [ ] 定期备份 RDS；OBS 桶设为私有。

## 6. 关于 CodeArts / 官方 Skills

- 本项目在 CodeArts 环境中开发，使用了内置开发与测试能力（见 `docs/codearts-log.md`，仅记录真实发生的操作）。
- 云资源开通应使用官方 Skills / 控制台完成；**本次未执行任何云开通 Skill**，因为当前环境无云凭据与部署工具。

## 7. 阻塞项（如实说明）

1. 无可用的华为云账号凭据 / AK/SK / IAM 委托。
2. 当前环境无 Docker 守护进程（`docker` 命令不可用），因此未在本机实际构建运行容器，仅提供并校验了 Dockerfile/Compose/Nginx 配置文本。
3. 未实际创建 ECS/RDS/OBS 资源，未部署到公网。
4. `OBSStorage` 与真实服务适配器需在拿到端点与凭据后接入（协议见 `model-integration.md`）。

完成上述准备后，按本文即可上线；届时补充真实的部署记录与截图用于比赛材料。
