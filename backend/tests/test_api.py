"""API 端到端测试：健康检查、访问保护、上传校验、完整流程、重试、删除、示例。"""

from __future__ import annotations

API = "/api/v1"


def _upload(client, auth, content: bytes, name: str = "eye.png", eye_side: str = "left"):
    return client.post(
        f"{API}/images",
        files={"file": (name, content, "image/png")},
        data={"eye_side": eye_side},
        headers=auth,
    )


def test_health(client):
    r = client.get(f"{API}/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["run_mode"] == "mock"


def test_access_protected(client):
    r = client.get(f"{API}/analyses")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "unauthorized"


def test_reject_invalid_file(client, auth):
    r = client.post(
        f"{API}/images",
        files={"file": ("fake.png", b"this is not an image", "image/png")},
        headers=auth,
    )
    assert r.status_code == 400
    assert r.json()["error"]["code"] in ("invalid_image", "unsupported_format")


def test_reject_oversize(client, auth, valid_png, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "max_upload_mb", 0)
    r = _upload(client, auth, valid_png)
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "file_too_large"


def test_full_flow(client, auth, valid_png, run_task):
    # 1) 上传
    up = _upload(client, auth, valid_png, eye_side="right")
    assert up.status_code == 201, up.text
    image = up.json()
    assert image["width"] == 256 and image["height"] == 256
    image_id = image["id"]

    # 2) 创建任务
    created = client.post(
        f"{API}/analyses", json={"image_id": image_id, "eye_side": "right"}, headers=auth
    )
    assert created.status_code == 201, created.text
    task = created.json()
    assert task["status"] == "queued"
    assert task["mode"] == "mock"
    task_id = task["id"]

    # 3) 执行分析
    run_task(task_id)

    detail = client.get(f"{API}/analyses/{task_id}", headers=auth).json()
    assert detail["status"] == "completed"
    assert detail["completed_at"] is not None

    # 4) 取结果并校验
    res = client.get(f"{API}/analyses/{task_id}/result", headers=auth)
    assert res.status_code == 200, res.text
    data = res.json()
    assert data["is_mock"] is True
    assert data["mode"] == "mock"
    assert data["prediction"]["score"] == 0.78
    assert "概率" in data["prediction"]["score_meaning"] or "分数" in data["prediction"]["score_meaning"]

    # 结构测量缺失 → null，不伪造 0
    assert data["structural_metrics"]["cup_disc_ratio"] is None
    assert data["quality_result"]["status"] == "not_integrated"

    # 附件：契约变更——默认关闭模拟产物，只返回原图，heatmap 数量为 0
    types = {a["type"] for a in data["image_artifacts"]}
    assert types == {"original"}
    assert sum(1 for a in data["image_artifacts"] if a["type"] == "heatmap") == 0
    explain_mod = next(m for m in data["module_statuses"] if m["name"] == "explainability")
    assert explain_mod["reason"] == "mock_artifacts_disabled"
    for a in data["image_artifacts"]:
        assert a["width"] == 256 and a["height"] == 256
        assert "/data/" not in a["access_path"]

    # 证据引用必须都存在
    ev_ids = {e["id"] for e in data["evidence"]}
    refs = set()
    for f in data["findings"]:
        refs |= set(f["evidence_ids"])
    for s in data["report_sections"]:
        refs |= set(s["evidence_ids"])
    assert refs <= ev_ids, f"存在悬空引用: {refs - ev_ids}"

    # 模块状态包含未接入/模拟标记
    names = {m["name"]: m["status"] for m in data["module_statuses"]}
    assert names["quality"] == "not_integrated"
    assert names["retfound"] == "mock"

    # 5) 默认未生成热力图：不存在可访问的 heatmap 附件
    assert all(a["type"] != "heatmap" for a in data["image_artifacts"])

    # 6) 受控访问原图 + 缩略图
    img = client.get(f"{API}/images/{image_id}/file", headers=auth)
    assert img.status_code == 200
    thumb = client.get(f"{API}/images/{image_id}/file?thumb=1", headers=auth)
    assert thumb.status_code == 200


def test_mock_artifacts_enabled(client, auth, valid_png, run_task, monkeypatch):
    """契约：显式开启 allow_mock_artifacts 后，恢复原图+热力图+分割图的旧行为覆盖。"""
    from app.config import settings

    monkeypatch.setattr(settings, "allow_mock_artifacts", True)

    up = _upload(client, auth, valid_png, eye_side="right")
    assert up.status_code == 201, up.text
    image_id = up.json()["id"]
    task_id = client.post(
        f"{API}/analyses", json={"image_id": image_id, "eye_side": "right"}, headers=auth
    ).json()["id"]
    run_task(task_id)

    data = client.get(f"{API}/analyses/{task_id}/result", headers=auth).json()
    types = {a["type"] for a in data["image_artifacts"]}
    assert {"original", "heatmap", "segmentation"} <= types
    for a in data["image_artifacts"]:
        assert a["width"] == 256 and a["height"] == 256
        assert "/data/" not in a["access_path"]

    heat = next(a for a in data["image_artifacts"] if a["type"] == "heatmap")
    art = client.get(f"{API}/analyses/{task_id}/artifacts/{heat['id']}", headers=auth)
    assert art.status_code == 200
    assert art.headers["content-type"].startswith("image/png")
    assert len(art.content) > 0


def test_history_persists_and_filter(client, auth, valid_png, run_task):
    up = _upload(client, auth, valid_png)
    image_id = up.json()["id"]
    t1 = client.post(f"{API}/analyses", json={"image_id": image_id}, headers=auth).json()["id"]
    run_task(t1)

    listing = client.get(f"{API}/analyses?page=1&page_size=5", headers=auth)
    assert listing.status_code == 200
    body = listing.json()
    assert body["page"] == 1
    assert body["page_size"] == 5
    assert body["total"] >= 1

    completed = client.get(f"{API}/analyses?status=completed", headers=auth).json()
    assert all(i["status"] == "completed" for i in completed["items"])


def test_retry_example(client, auth, run_task):
    ex = client.get(f"{API}/analyses/example", headers=auth).json()
    task_id = ex["task_id"]

    r = client.post(f"{API}/analyses/{task_id}/retry", headers=auth)
    assert r.status_code == 200
    assert r.json()["status"] == "queued"

    # 结果已清理
    assert client.get(f"{API}/analyses/{task_id}/result", headers=auth).status_code == 409

    # 重新分析成功
    run_task(task_id)
    assert client.get(f"{API}/analyses/{task_id}/result", headers=auth).status_code == 200


def test_delete_task_cleans_files(client, auth, valid_png, run_task):
    from app import models
    from app.database import SessionLocal
    from app.services.storage import get_storage

    up = _upload(client, auth, valid_png)
    image_id = up.json()["id"]
    task_id = client.post(f"{API}/analyses", json={"image_id": image_id}, headers=auth).json()["id"]
    run_task(task_id)

    storage = get_storage()
    db = SessionLocal()
    image = db.get(models.Image, image_id)
    stored = image.stored_filename
    db.close()
    assert storage.path("images", stored).exists()

    d = client.delete(f"{API}/analyses/{task_id}", headers=auth)
    assert d.status_code == 204
    assert client.get(f"{API}/analyses/{task_id}", headers=auth).status_code == 404
    # 关联图片文件被清理
    assert not storage.path("images", stored).exists()


def test_result_not_ready(client, auth, valid_png):
    up = _upload(client, auth, valid_png)
    image_id = up.json()["id"]
    task_id = client.post(f"{API}/analyses", json={"image_id": image_id}, headers=auth).json()["id"]
    r = client.get(f"{API}/analyses/{task_id}/result", headers=auth)
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "result_not_ready"


def test_missing_explainability_no_fake_data(client, auth, valid_png, run_task, monkeypatch):
    """解释模块失败时应返回部分结果，且不伪造热力图/测量值。"""
    from app.core.errors import AppError
    from app.services.pipeline import pipeline

    def boom(*args, **kwargs):
        raise AppError("explain_service_failed", "模拟解释服务失败", 502)

    monkeypatch.setattr(pipeline.explain, "explain", boom)

    up = _upload(client, auth, valid_png)
    image_id = up.json()["id"]
    task_id = client.post(f"{API}/analyses", json={"image_id": image_id}, headers=auth).json()["id"]
    run_task(task_id)

    data = client.get(f"{API}/analyses/{task_id}/result", headers=auth).json()

    types = {a["type"] for a in data["image_artifacts"]}
    assert "original" in types
    assert "heatmap" not in types and "segmentation" not in types

    # 不存在热力图证据，也没有带热力图引用的发现
    assert not any(e["id"].endswith("-ev-heatmap") for e in data["evidence"])
    find1 = next(f for f in data["findings"] if f["id"].endswith("-find-1"))
    assert find1["evidence_ids"] == []

    # 结构测量整体为 null（无对象、无测量值），不伪造
    assert data["structural_metrics"] is None

    # 解释模块被标记为失败
    mods = {m["name"]: m["status"] for m in data["module_statuses"]}
    assert mods["explainability"] == "failed"
    # 仍产出部分结果（任务完成，含报告）
    assert data["report_sections"]

def test_real_model_with_missing_optional_modules_degrades(
    client, auth, valid_png, run_task, monkeypatch
):
    """真实分类可用、可选模块未配置时，任务应完成且不伪造模拟内容。"""
    from app.config import settings
    from app.schemas import LabelPrediction, Prediction
    from app.services.pipeline import pipeline

    monkeypatch.setattr(settings, "run_mode", "real")
    monkeypatch.setattr(settings, "retfound_base_url", "http://model-service.invalid")
    monkeypatch.setattr(settings, "explainability_base_url", None)
    monkeypatch.setattr(settings, "knowledge_base_url", None)
    monkeypatch.setattr(settings, "report_base_url", None)
    monkeypatch.setattr(settings, "llm_report_enabled", False)

    codes = [
        "normal", "dr", "glaucoma", "csc", "disc_edema",
        "macular_scar", "myopia", "retinal_det", "retinitis_pig",
    ]
    details = [
        LabelPrediction(
            code=c,
            label=c,
            raw_logit=0.0,
            probability=0.5,
            calibrated_probability=0.5,
            threshold_logit=0.0,
            threshold_probability=0.5,
            positive=(c == "dr"),
            exploratory=(c == "csc"),
        )
        for c in codes
    ]
    pred = Prediction(
        class_code="dr",
        class_label="糖尿病视网膜病变",
        score=0.5,
        score_meaning="测试用多标签输出",
        class_scores={c: 0.5 for c in codes},
        task_type="multi_label",
        labels=details,
        positive_labels=["dr"],
        model_name="CFP9-RETFound-Stage2",
        model_version="test-real",
        decision_rule="positive = raw_logit > threshold_logit",
        is_mock=False,
    )
    monkeypatch.setattr(pipeline.retfound, "predict", lambda *args, **kwargs: pred)

    up = _upload(client, auth, valid_png)
    image_id = up.json()["id"]
    task_id = client.post(
        f"{API}/analyses", json={"image_id": image_id}, headers=auth
    ).json()["id"]
    run_task(task_id)

    data = client.get(f"{API}/analyses/{task_id}/result", headers=auth).json()
    assert data["mode"] == "real"
    assert data["is_mock"] is False
    assert data["prediction"]["task_type"] == "multi_label"
    assert len(data["prediction"]["labels"]) == 9
    assert data["prediction"]["positive_labels"] == ["dr"]

    types = {a["type"] for a in data["image_artifacts"]}
    assert types == {"original"}
    mods = {m["name"]: m["status"] for m in data["module_statuses"]}
    assert mods["explainability"] == "missing"
    assert mods["knowledge"] == "missing"
    assert mods["report"] == "ok"
    assert data["llm_report"] is not None
    assert data["llm_report"]["report_source"] == "template"
    assert data["report_sections"]
    assert data["findings"]
    # 契约变更：real 模式未接入结构测量时返回对象 + available=false，不再返回 null。
    sm = data["structural_metrics"]
    assert sm is not None
    assert sm["available"] is False
    assert sm["cup_disc_ratio"] is None

def test_real_explain_pipeline_multi_heatmap(client, auth, valid_png, run_task, monkeypatch):
    """进程内 real 接线：/v1/explain 返回多热力图时，pipeline 正确组装附件与证据。

    说明：沙箱禁止 localhost 跨进程 HTTP（WinError 10051），无法启动真实
    model_service；此处用符合 /v1/explain 契约的响应验证后端接线（多热力图数量、
    label、证据 id、受控访问），不涉及 GPU 推理。
    """
    import base64

    import httpx

    from app.config import settings
    from app.services.retfound import CFP9_LABELS

    monkeypatch.setattr(settings, "run_mode", "real")
    monkeypatch.setattr(settings, "explainability_base_url", "http://model-service.test")
    monkeypatch.setattr(settings, "retfound_base_url", "http://model-service.test")
    monkeypatch.setattr(settings, "knowledge_base_url", None)
    monkeypatch.setattr(settings, "report_base_url", None)

    positives = ("dr", "glaucoma")
    labels = []
    for code in CFP9_LABELS:
        positive = code in positives
        labels.append(
            {
                "code": code,
                "label": code,
                "raw_logit": 1.0 if positive else -1.0,
                "probability": 0.6 if positive else 0.1,
                "calibrated_probability": 0.6 if positive else 0.1,
                "threshold_logit": 0.2,
                "threshold_probability": 0.55,
                "positive": positive,
                "exploratory": code == "csc",
            }
        )

    def _hm(code):
        return {
            "label": code,
            "label_zh": code,
            "probability": 0.6,
            "calibrated_probability": 0.6,
            "threshold_probability": 0.55,
            "exploratory": code == "csc",
            "width": 768,
            "height": 512,
            "method": "Grad-CAM (blocks[-1].norm1)",
            "note": "Grad-CAM 表示模型关注区域，不是病灶分割。",
            "meta": {
                "crop_bbox": {
                    "orig_w": 256,
                    "orig_h": 256,
                    "x0": 0,
                    "y0": 0,
                    "x1": 256,
                    "y1": 256,
                }
            },
            "png_base64": base64.b64encode(b"fake-png").decode(),
        }

    body = {
        "labels": labels,
        "positive_labels": list(positives),
        "heatmaps": [_hm("dr"), _hm("glaucoma")],
    }

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return body

    monkeypatch.setattr(httpx, "post", lambda *args, **kwargs: FakeResponse())

    up = _upload(client, auth, valid_png)
    image_id = up.json()["id"]
    task_id = client.post(
        f"{API}/analyses", json={"image_id": image_id}, headers=auth
    ).json()["id"]
    run_task(task_id)

    data = client.get(f"{API}/analyses/{task_id}/result", headers=auth).json()
    assert data["mode"] == "real"
    heatmaps = [a for a in data["image_artifacts"] if a["type"] == "heatmap"]
    assert len(heatmaps) == 2
    assert {h["label"] for h in heatmaps} == {"dr", "glaucoma"}
    assert all(h["width"] == 768 and h["height"] == 512 for h in heatmaps)
    assert all(
        h["access_path"].startswith("/api/v1/") and "/data/" not in h["access_path"]
        for h in heatmaps
    )

    ev_ids = {e["id"] for e in data["evidence"]}
    assert f"{task_id}-ev-heatmap-dr" in ev_ids
    assert f"{task_id}-ev-heatmap-glaucoma" in ev_ids

    art = client.get(f"{API}/analyses/{task_id}/artifacts/{heatmaps[0]['id']}", headers=auth)
    assert art.status_code == 200
    assert art.headers["content-type"].startswith("image/png")
    assert len(art.content) > 0

