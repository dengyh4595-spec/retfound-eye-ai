from fastapi.testclient import TestClient

from model_service.main import LABELS, create_app


class FakePredictor:
    def health(self):
        return {
            "status": "ok",
            "model_loaded": True,
            "labels": LABELS,
            "model_version": "test",
        }

    def predict(self, image_bytes: bytes):
        assert image_bytes == b"fake-image"
        labels = []
        for code in LABELS:
            positive = code == "glaucoma"
            labels.append(
                {
                    "code": code,
                    "label": code,
                    "raw_logit": 1.0 if positive else -1.0,
                    "probability": 0.7 if positive else 0.3,
                    "calibrated_probability": 0.7 if positive else 0.3,
                    "threshold_logit": 0.0,
                    "threshold_probability": 0.5,
                    "positive": positive,
                    "exploratory": code == "csc",
                }
            )
        return {
            "task_type": "multi_label",
            "labels": labels,
            "positive_labels": ["glaucoma"],
            "is_mock": False,
        }


def test_health_and_predict_contract():
    app = create_app(predictor=FakePredictor())
    with TestClient(app) as client:
        h = client.get("/health")
        assert h.status_code == 200
        assert h.json()["model_loaded"] is True
        assert h.json()["labels"] == LABELS

        r = client.post(
            "/v1/predict",
            files={"image": ("eye.jpg", b"fake-image", "image/jpeg")},
            data={"eye_side": "left"},
        )
        assert r.status_code == 200
        body = r.json()
        assert body["is_mock"] is False
        assert body["eye_side"] == "left"
        assert len(body["labels"]) == 9
        assert body["positive_labels"] == ["glaucoma"]
