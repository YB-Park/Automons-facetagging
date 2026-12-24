from pathlib import Path

import numpy as np

from .domain import Label
from .paths import local_path

DETECTOR = "face_detection_yunet_2023mar.onnx"
RECOGNIZER = "face_recognition_sface_2021dec.onnx"


def unit_vector(values):
    vector = np.asarray(values, dtype="<f4").reshape(-1)
    norm = np.linalg.norm(vector)
    if len(vector) != 128 or not np.isfinite(norm) or norm <= 0:
        return None
    return vector / norm


def best_match(vector, references):
    scores = {}
    for person_id, name, raw in references:
        if len(raw) != 512:
            continue
        reference = unit_vector(np.frombuffer(raw, dtype="<f4"))
        if reference is None:
            continue
        score = float(vector @ reference)
        if person_id not in scores or score > scores[person_id][0]:
            scores[person_id] = (score, person_id, name)
    ranked = sorted(scores.values(), reverse=True)
    if ranked and ranked[0][0] >= 0.48:
        if len(ranked) == 1 or ranked[0][0] - ranked[1][0] >= 0.07:
            return ranked[0][1], ranked[0][2]
    return None, ""


class FaceEngine:
    def __init__(self, model_dir: Path):
        import cv2

        try:
            detector = local_path(model_dir / DETECTOR)
            recognizer = local_path(model_dir / RECOGNIZER)
        except FileNotFoundError:
            raise FileNotFoundError("얼굴 인식 모델을 찾을 수 없습니다.") from None
        # Read weights through Python so Korean and other Unicode paths work on Windows.
        empty = np.empty(0, dtype=np.uint8)
        self.detector = cv2.FaceDetectorYN.create(
            "onnx", np.frombuffer(detector.read_bytes(), dtype=np.uint8), empty, (320, 320),
            0.72, 0.3, 5000, cv2.dnn.DNN_BACKEND_OPENCV, cv2.dnn.DNN_TARGET_CPU,
        )
        self.recognizer = cv2.FaceRecognizerSF.create(
            "onnx", np.frombuffer(recognizer.read_bytes(), dtype=np.uint8), empty,
            cv2.dnn.DNN_BACKEND_OPENCV, cv2.dnn.DNN_TARGET_CPU,
        )

    def analyze(self, photo, references):
        import cv2

        rgb = np.asarray(photo.convert("RGB"))
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        height, width = bgr.shape[:2]
        scale = min(1.0, 2400 / max(width, height))
        size = (max(1, round(width * scale)), max(1, round(height * scale)))
        working = bgr if size == (width, height) else cv2.resize(bgr, size, interpolation=cv2.INTER_AREA)
        self.detector.setInputSize(size)
        _, faces = self.detector.detect(working)
        labels = []
        if faces is None:
            return labels
        for face in sorted(faces, key=lambda row: (row[1] + row[3] / 2, row[0])):
            face = face.copy()
            face[:14:2] *= width / size[0]
            face[1:14:2] *= height / size[1]
            x, y, w, h = map(float, face[:4])
            left, top = max(0, round(x)), max(0, round(y))
            right, bottom = min(width, round(x + w)), min(height, round(y + h))
            if right <= left or bottom <= top:
                continue
            label = Label(((left + right) // 2, (top + bottom) // 2), (left, top, right, bottom))
            aligned = self.recognizer.alignCrop(bgr, face)
            vector = unit_vector(self.recognizer.feature(aligned))
            if vector is not None:
                label.embedding = vector.tobytes()
                label.person_id, label.name = best_match(vector, references)
                gray = cv2.cvtColor(aligned, cv2.COLOR_BGR2GRAY)
                landmarks = face[4:14].reshape(5, 2)
                label.trainable = (
                    face[14] >= 0.86 and min(w, h) >= 48
                    and x >= 0 and y >= 0 and x + w <= width and y + h <= height
                    and np.linalg.norm(landmarks[0] - landmarks[1]) >= 13
                    and cv2.Laplacian(gray, cv2.CV_64F).var() >= 28
                )
            labels.append(label)
        # A real person appears at most once in a normal photo. Leave competing
        # automatic matches unassigned when neither has been reviewed yet.
        count = {}
        for label in labels:
            if label.person_id is not None:
                count[label.person_id] = count.get(label.person_id, 0) + 1
        for label in labels:
            if count.get(label.person_id, 0) > 1:
                label.person_id, label.name = None, ""
        return labels
