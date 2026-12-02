# 后端（FastAPI）

## 运行

```powershell
$env:PYTHON = "python"
& $env:PYTHON -m pip install -r requirements-dev.txt
& $env:PYTHON -m uvicorn app.main:app --reload --port 8000
```

接口文档：<http://127.0.0.1:8000/api/docs>

## 模式

- `RUN_MODE=mock`：固定 9 标签演示结果，全部带 `is_mock=true`。
- `RUN_MODE=real`：调用 `RETFOUND_BASE_URL/v1/predict`，严格校验 9 标签顺序；
  可选模块未配置时标记 `missing` 并返回部分结果，不回退 mock。

## 测试

```powershell
python -m pytest -q
```

关键文件：

- `app/schemas.py`：API 契约与 9 标签结构
- `app/services/retfound.py`：CFP-9 HTTP 适配器
- `app/services/pipeline.py`：分析编排与可选模块降级
- `app/services/report.py`：报告适配器 + 本地规则摘要 fallback
