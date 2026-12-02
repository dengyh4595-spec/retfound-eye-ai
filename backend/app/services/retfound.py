"""CFP-9 RETFound 分类服务适配器。

- mock：返回固定、可复现的 9 标签演示结果，不根据文件名或像素内容推断疾病。
- real：调用本地 model_service 的 /v1/predict，严格校验 9 标签顺序与输出结构；
  未配置端点时明确报错，绝不回退 mock。
"""

from __future__ import annotations

from pathlib import Path

from app.config import settings
from app.core.errors import AppError
from app.schemas import LabelPrediction, Prediction

CFP9_LABELS = [
    "normal",
    "dr",
    "glaucoma",
    "csc",
    "disc_edema",
    "macular_scar",
    "myopia",
    "retinal_det",
    "retinitis_pig",
]
CFP9_LABEL_ZH = {
    "normal": "正常眼底",
    "dr": "糖尿病视网膜病变",
    "glaucoma": "青光眼",
    "csc": "中心性浆液性脉络膜视网膜病变",
    "disc_edema": "视盘水肿",
    "macular_scar": "黄斑瘢痕",
    "myopia": "近视性眼底改变",
    "retinal_det": "视网膜脱离",
    "retinitis_pig": "视网膜色素变性",
}


def _mock_scores() -> dict[str, float]:
    return {
        "normal": 0.22,
        "dr": 0.03,
        "glaucoma": 0.78,
        "csc": 0.01,
        "disc_edema": 0.01,
        "macular_scar": 0.01,
        "myopia": 0.01,
        "retinal_det": 0.01,
        "retinitis_pig": 0.01,
    }


class RetFoundService:
    def predict(self, image_path: Path, eye_side: str) -> Prediction:
        if settings.run_mode == "mock":
            return self._mock_predict()
        return self._real_predict(image_path, eye_side)

    # ------------------------------------------------------------ mock
    def _mock_predict(self) -> Prediction:
        scores = _mock_scores()
        labels = [
            LabelPrediction(
                code=code,
                label=CFP9_LABEL_ZH[code],
                probability=scores[code],
                calibrated_probability=scores[code],
                positive=(code == "glaucoma"),
                exploratory=(code == "csc"),
            )
            for code in CFP9_LABELS
        ]
        return Prediction(
            class_code="glaucoma",
            class_label="可疑青光眼改变（模拟）",
            score=0.78,
            score_meaning="模型输出分数（模拟），未经校准，不等同于患病概率",
            class_scores=scores,
            task_type="multi_label",
            labels=labels,
            positive_labels=["glaucoma"],
            model_name="CFP9-RETFound-Stage2",
            model_version="mock-cfp9-v1",
            decision_rule="mock only: 不执行真实阈值判定",
            is_mock=True,
        )

    # ------------------------------------------------------------ real
    def _real_predict(self, image_path: Path, eye_side: str) -> Prediction:
        if not settings.retfound_base_url:
            raise AppError(
                "service_not_configured",
                "RUN_MODE=real 但未配置 RETFOUND_BASE_URL，无法执行真实分类，已中止（不会回退到模拟结果）。",
                status_code=503,
            )

        import httpx

        url = settings.retfound_base_url.rstrip("/") + "/v1/predict"
        headers = {}
        if settings.retfound_api_key:
            headers["Authorization"] = f"Bearer {settings.retfound_api_key}"
        try:
            with open(image_path, "rb") as f:
                resp = httpx.post(
                    url,
                    files={"image": (image_path.name, f, "image/jpeg")},
                    data={"eye_side": eye_side},
                    headers=headers,
                    timeout=settings.real_service_timeout,
                )
            resp.raise_for_status()
            body = resp.json()
        except httpx.TimeoutException as exc:
            raise AppError("model_service_timeout", "真实分类服务超时，请稍后重试。", 504) from exc
        except Exception as exc:  # 网络/HTTP 错误
            raise AppError(
                "model_service_failed",
                f"真实分类服务调用失败：{type(exc).__name__}",
                status_code=502,
            ) from exc

        try:
            raw_labels = body.get("labels")
            if not isinstance(raw_labels, list) or len(raw_labels) != len(CFP9_LABELS):
                raise ValueError("labels must contain exactly 9 entries")
            if [str(x.get("code")) for x in raw_labels] != CFP9_LABELS:
                raise ValueError("label order mismatch")

            labels: list[LabelPrediction] = []
            positive_from_labels: list[str] = []
            scores: dict[str, float] = {}
            for item in raw_labels:
                code = str(item["code"])
                p_cal = float(item["calibrated_probability"])
                positive = bool(item["positive"])
                if not 0.0 <= p_cal <= 1.0:
                    raise ValueError(f"invalid probability for {code}")
                labels.append(
                    LabelPrediction(
                        code=code,
                        label=str(item.get("label") or CFP9_LABEL_ZH[code]),
                        raw_logit=float(item["raw_logit"]),
                        probability=float(item["probability"]),
                        calibrated_probability=p_cal,
                        threshold_logit=float(item["threshold_logit"]),
                        threshold_probability=float(item["threshold_probability"]),
                        positive=positive,
                        exploratory=bool(item.get("exploratory", code == "csc")),
                    )
                )
                scores[code] = p_cal
                if positive:
                    positive_from_labels.append(code)

            declared_positive = [str(x) for x in (body.get("positive_labels") or [])]
            if declared_positive != positive_from_labels:
                raise ValueError("positive_labels is inconsistent with label decisions")

            summary = body.get("summary") or {}
            class_code = str(summary.get("class_code") or "multi_label_positive")
            class_label = str(summary.get("class_label") or "多标签模型输出")
            score = body.get("score")
            return Prediction(
                class_code=class_code,
                class_label=class_label,
                score=float(score) if score is not None else None,
                score_meaning=str(
                    body.get(
                        "score_meaning",
                        "9 个标签独立输出；总览分数仅用于展示，不等同于整体患病概率",
                    )
                ),
                class_scores=scores,
                task_type="multi_label",
                labels=labels,
                positive_labels=positive_from_labels,
                model_name=str(body.get("model_name") or "CFP9-RETFound-Stage2"),
                model_version=str(body.get("model_version") or "cfp9-v1-stage2-seed42"),
                decision_rule=str(
                    body.get("decision_rule", "positive = raw_logit > threshold_logit")
                ),
                is_mock=False,
            )
        except (KeyError, TypeError, ValueError) as exc:
            raise AppError(
                "model_service_invalid",
                "真实分类服务返回格式不符合 CFP-9 多标签协议。",
                status_code=502,
            ) from exc
