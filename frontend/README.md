# 前端（React + TypeScript + Vite）

## 运行

```powershell
npm install
npm run dev
```

默认 <http://127.0.0.1:5173>，`/api` 代理到后端 8000。

## 构建

```powershell
npm run build
```

构建产物在 `dist/`，可由后端同源托管。

## 结果展示

- 9 个标签逐项展示：中文名、校准概率、验证集阈值、是否阳性；
- `csc` 标注 exploratory；
- real 模式不显示 mock 横幅或模拟热力图；
- 未接入的可选模块显示“未接入/缺失”，不伪造内容。
