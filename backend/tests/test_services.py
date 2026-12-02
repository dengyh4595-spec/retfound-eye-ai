"""服务层测试：real 模式未配置不回退 mock、失败标记等。"""

from __future__ import annotations

import pytest

from app.config import settings
from app.core.errors import AppError
from app.services.explainability import ExplainabilityService
from app.services.retfound import RetFoundService


def _tiny_image(tmp_path):
    from PIL import Image

    p = tmp_path / "x.jpg"
    Image.new("RGB", (64, 64), (180, 100, 60)).save(p, "JPEG")
    return p


def test_retfound_real_missing_config_no_fallback(tmp_path):
    old_mode, old_url = settings.run_mode, settings.retfound_base_url
    settings.run_mode = "real"
    settings.retfound_base_url = None
    try:
        with pytest.raises(AppError) as exc:
            RetFoundService().predict(_tiny_image(tmp_path), "unknown")
        assert exc.value.code == "service_not_configured"
        assert exc.value.status_code == 503
    finally:
        settings.run_mode = old_mode
        settings.retfound_base_url = old_url


def test_explain_real_missing_config(tmp_path):
    from app.services.storage import get_storage

    old_mode, old_url = settings.run_mode, settings.explainability_base_url
    settings.run_mode = "real"
    settings.explainability_base_url = None
    try:
        with pytest.raises(AppError) as exc:
            ExplainabilityService().explain(
                _tiny_image(tmp_path), (64, 64), "tid", get_storage()
            )
        assert exc.value.code == "service_not_configured"
    finally:
        settings.run_mode = old_mode
        settings.explainability_base_url = old_url


def test_mock_quality_not_integrated(tmp_path):
    from app.services.quality import ImageQualityService

    q = ImageQualityService().analyze(_tiny_image(tmp_path))
    assert q.status.value == "not_integrated"
    assert q.metrics is None

def test_retfound_real_parses_nine_label_contract(tmp_path, monkeypatch):
    import httpx

    from app.services.retfound import CFP9_LABELS

    old_mode, old_url = settings.run_mode, settings.retfound_base_url
    settings.run_mode = "real"
    settings.retfound_base_url = "http://model-service.test"

    labels = []
    for code in CFP9_LABELS:
        positive = code == "dr"
        labels.append(
            {
                "code": code,
                "label": code,
                "raw_logit": 1.0 if positive else -1.0,
                "probability": 0.73 if positive else 0.27,
                "calibrated_probability": 0.70 if positive else 0.30,
                "threshold_logit": 0.2,
                "threshold_probability": 0.55,
                "positive": positive,
                "exploratory": code == "csc",
            }
        )
    body = {
        "model_name": "CFP9-RETFound-Stage2",
        "model_version": "test",
        "summary": {
            "class_code": "dr",
            "class_label": "糖尿病视网膜病变",
        },
        "labels": labels,
        "positive_labels": ["dr"],
        "class_scores": {x["code"]: x["calibrated_probability"] for x in labels},
        "score": 0.70,
        "score_meaning": "测试",
        "decision_rule": "positive = raw_logit > threshold_logit",
    }

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return body

    monkeypatch.setattr(httpx, "post", lambda *args, **kwargs: FakeResponse())
    try:
        pred = RetFoundService().predict(_tiny_image(tmp_path), "left")
        assert pred.task_type == "multi_label"
        assert pred.is_mock is False
        assert [x.code for x in pred.labels] == CFP9_LABELS
        assert pred.positive_labels == ["dr"]
        assert pred.model_name == "CFP9-RETFound-Stage2"
    finally:
        settings.run_mode = old_mode
        settings.retfound_base_url = old_url

def test_real_explain_multiple_heatmaps_and_threshold(tmp_path, monkeypatch):
    """真实 explain：保留多张阳性热力图，过滤低阈值与非阳性标签，解析 crop bbox。"""
    import base64

    import httpx

    from app.services.retfound import CFP9_LABELS
    from app.services.storage import get_storage

    old_mode, old_url = settings.run_mode, settings.explainability_base_url
    old_min = settings.heatmap_display_min_prob
    settings.run_mode = "real"
    settings.explainability_base_url = "http://model-service.test"
    settings.heatmap_display_min_prob = 0.15

    positives = ("dr", "glaucoma", "retinal_det")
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

    def _hm(code, calibrated):
        return {
            "label": code,
            "label_zh": code,
            "probability": calibrated,
            "calibrated_probability": calibrated,
            "threshold_probability": 0.55,
            "exploratory": code == "csc",
            "width": 768,
            "height": 512,
            "method": "Grad-CAM",
            "note": "n",
            "meta": {
                "crop_bbox": {
                    "orig_w": 800,
                    "orig_h": 600,
                    "x0": 10,
                    "y0": 20,
                    "x1": 500,
                    "y1": 400,
                }
            },
            "png_base64": base64.b64encode(b"fake-png").decode(),
        }

    body = {
        "labels": labels,
        "positive_labels": list(positives),
        "heatmaps": [
            _hm("dr", 0.60),
            _hm("glaucoma", 0.60),
            _hm("retinal_det", 0.10),
            _hm("csc", 0.60),
        ],
    }

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return body

    monkeypatch.setattr(httpx, "post", lambda *args, **kwargs: FakeResponse())
    try:
        artifacts, metrics, status, prediction = ExplainabilityService()._real_explain(
            _tiny_image(tmp_path), (64, 64), "tid", get_storage()
        )
    finally:
        settings.run_mode = old_mode
        settings.explainability_base_url = old_url
        settings.heatmap_display_min_prob = old_min

    assert prediction is not None
    assert prediction.positive_labels == list(positives)
    # real 模式结构测量未接入也必须返回对象 + available=false（与 mock 形态一致）。
    assert metrics is not None
    assert metrics.available is False
    assert metrics.cup_disc_ratio is None
    # 多张阳性热力图保留；retinal_det(0.10<0.15) 被阈值过滤；csc 非阳性被过滤
    assert [a.label for a in artifacts] == ["dr", "glaucoma"]
    assert artifacts[0].id == "tid-heatmap-dr"
    assert artifacts[0].transform["orig_w"] == 800
    assert status.status.value == "ok"

def test_real_pipeline_structural_metrics_available_false(tmp_path, monkeypatch):
    """real 模式下 explain 未配置时，pipeline 仍返回 StructuralMetrics(available=False)。"""
    import io
    import uuid

    from PIL import Image

    from app import models
    from app.database import Base, SessionLocal, engine
    from app.schemas import Prediction
    from app.services import pipeline as pipeline_module
    from app.services.storage import get_storage

    Base.metadata.create_all(bind=engine)

    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (180, 100, 60)).save(buf, "PNG")
    data = buf.getvalue()
    stored = get_storage().save(data, "images", ".png")
    suffix = uuid.uuid4().hex
    image_id = f"pipe-img-{suffix}"
    task_id = f"pipe-task-{suffix}"

    db = SessionLocal()
    try:
        img = models.Image(
            id=image_id,
            original_filename="x.png",
            stored_filename=stored,
            mime_type="image/png",
            size_bytes=len(data),
            width=64,
            height=64,
            eye_side="left",
        )
        task = models.Task(
            id=task_id,
            image_id=image_id,
            eye_side="left",
            status="processing",
            current_step="",
            mode="real",
        )
        db.add_all([img, task])
        db.commit()

        saved = (
            settings.run_mode,
            settings.explainability_base_url,
            settings.retfound_base_url,
            settings.knowledge_base_url,
            settings.report_base_url,
        )
        settings.run_mode = "real"
        settings.explainability_base_url = None  # 触发 service_not_configured
        settings.retfound_base_url = "http://model-service.test"
        settings.knowledge_base_url = None
        settings.report_base_url = None

        def fake_predict(image_path, eye_side):
            return Prediction(
                class_code="normal",
                class_label="未见明显异常",
                score=0.5,
                labels=[],
                positive_labels=[],
                is_mock=False,
            )

        monkeypatch.setattr(pipeline_module.pipeline.retfound, "predict", fake_predict)
        try:
            pipeline_module.pipeline.run(db, task)
        finally:
            (
                settings.run_mode,
                settings.explainability_base_url,
                settings.retfound_base_url,
                settings.knowledge_base_url,
                settings.report_base_url,
            ) = saved

        row = db.get(models.AnalysisResultRow, task_id)
        assert row is not None
        sm = row.payload["structural_metrics"]
        assert sm is not None
        assert sm["available"] is False
        assert sm["cup_disc_ratio"] is None
    finally:
        db.close()

def test_raw_probability_kept_when_calibrated_below_threshold():
    """判定在 raw 概率空间：raw 超阈但校准后低于阈，仍为阳性，且两字段都在。"""
    from app.services.retfound import CFP9_LABELS, parse_prediction

    labels = []
    for code in CFP9_LABELS:
        if code == "myopia":
            labels.append(
                {
                    "code": code,
                    "label": code,
                    "raw_logit": -3.42,
                    "probability": 0.0316,
                    "calibrated_probability": 0.022,
                    "threshold_logit": -3.51,
                    "threshold_probability": 0.029,
                    "positive": True,
                    "exploratory": False,
                }
            )
        else:
            labels.append(
                {
                    "code": code,
                    "label": code,
                    "raw_logit": -5.0,
                    "probability": 0.01,
                    "calibrated_probability": 0.01,
                    "threshold_logit": -3.51,
                    "threshold_probability": 0.029,
                    "positive": False,
                    "exploratory": code == "csc",
                }
            )
    body = {
        "labels": labels,
        "positive_labels": ["myopia"],
        "summary": {"class_code": "myopia", "class_label": "近视性眼底改变"},
    }
    pred = parse_prediction(body)
    item = next(x for x in pred.labels if x.code == "myopia")
    assert item.positive is True
    assert item.raw_probability == pytest.approx(0.0316)
    assert item.calibrated_probability == pytest.approx(0.022)
    # 展示层会出现 raw > τ 而 calibrated < τ 的“表象矛盾”，判定仍以 raw 为准。
    assert item.raw_probability > item.threshold_probability
    assert item.calibrated_probability < item.threshold_probability

