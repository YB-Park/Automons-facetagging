"""Check that the two local model files match the expected OpenCV Zoo versions."""
from hashlib import file_digest
from pathlib import Path

MODELS = {
    "face_detection_yunet_2023mar.onnx":
        "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4",
    "face_recognition_sface_2021dec.onnx":
        "0ba9fbfa01b5270c96627c4ef784da859931e02f04419c829e83484087c34e79",
}


if __name__ == "__main__":
    directory = Path(__file__).resolve().parents[1] / "assets" / "models"
    for name, expected in MODELS.items():
        path = directory / name
        if not path.is_file():
            raise SystemExit(f"Missing model: {path}")
        with path.open("rb") as model:
            if file_digest(model, "sha256").hexdigest() != expected:
                raise SystemExit(f"Incorrect model: {path}")
