from __future__ import annotations

import base64
import binascii
import hashlib
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from django.conf import settings

MODEL_NAME = "opencv_yunet_sface"


class FacialRecognitionError(Exception):
    pass


def _models_dir() -> Path:
    return Path(getattr(settings, "FACIAL_MODELS_DIR", settings.BASE_DIR.parent / "facial-api" / "models"))


def _strip_data_uri(value: str) -> str:
    value = value.strip()
    if "," in value and value.lower().startswith("data:image"):
        return value.split(",", 1)[1]
    return value


def _decode_base64_image(image_base64: str):
    try:
        raw = base64.b64decode(_strip_data_uri(image_base64), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise FacialRecognitionError("Imagen base64 invalida.") from exc

    return decode_image_bytes(raw), raw


def decode_image_bytes(content: bytes):
    try:
        import cv2
    except ImportError as exc:
        raise FacialRecognitionError("Falta instalar opencv-python-headless para usar reconocimiento facial interno.") from exc

    data = np.frombuffer(content, dtype=np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_COLOR)
    if image is None:
        raise FacialRecognitionError("No se pudo leer la imagen.")
    return image


def _check_models() -> tuple[Path, Path]:
    models_dir = _models_dir()
    detector_model = models_dir / "face_detection_yunet_2023mar.onnx"
    recognizer_model = models_dir / "face_recognition_sface_2021dec.onnx"
    missing = [str(path) for path in (detector_model, recognizer_model) if not path.is_file()]
    if missing:
        raise FacialRecognitionError("Faltan modelos ONNX: " + ", ".join(missing))
    return detector_model, recognizer_model


@lru_cache(maxsize=1)
def _models() -> tuple[Any, Any]:
    try:
        import cv2
    except ImportError as exc:
        raise FacialRecognitionError("Falta instalar opencv-python-headless para usar reconocimiento facial interno.") from exc

    detector_model, recognizer_model = _check_models()
    detector = cv2.FaceDetectorYN_create(
        str(detector_model),
        "",
        (320, 320),
        score_threshold=float(getattr(settings, "FACIAL_SCORE_THRESHOLD", 0.82)),
        nms_threshold=0.3,
        top_k=5000,
    )
    recognizer = cv2.FaceRecognizerSF_create(str(recognizer_model), "")
    return detector, recognizer


def _detect_largest_face(image):
    detector, _ = _models()
    height, width = image.shape[:2]
    detector.setInputSize((width, height))
    _, faces = detector.detect(image)
    if faces is None or len(faces) == 0:
        return None
    return max(faces, key=lambda face: face[2] * face[3])


def embedding_from_image(image) -> tuple[list[float] | None, float | None]:
    face = _detect_largest_face(image)
    if face is None:
        return None, None

    _, recognizer = _models()
    aligned = recognizer.alignCrop(image, face)
    feature = recognizer.feature(aligned)
    feature = np.asarray(feature, dtype=np.float32).flatten()
    norm = np.linalg.norm(feature)
    if norm <= 0:
        return None, None

    embedding = feature / norm
    return embedding.astype(float).tolist(), float(face[-1])


def embedding_from_bytes(content: bytes) -> tuple[list[float] | None, str | None]:
    image = decode_image_bytes(content)
    embedding, _confidence = embedding_from_image(image)
    if embedding is None and max(image.shape[:2]) > 1280:
        import cv2

        height, width = image.shape[:2]
        scale = 1280 / max(height, width)
        resized = cv2.resize(
            image, (max(1, round(width * scale)), max(1, round(height * scale))),
            interpolation=cv2.INTER_AREA,
        )
        embedding, _confidence = embedding_from_image(resized)
    image_hash = hashlib.md5(content).hexdigest()
    return embedding, image_hash


def embedding_from_base64(image_base64: str) -> list[float] | None:
    image, _raw = _decode_base64_image(image_base64)
    embedding, _confidence = embedding_from_image(image)
    return embedding


def cosine_distance(left: list[float], right: list[float]) -> float | None:
    if not left or not right or len(left) != len(right):
        return None
    left_vector = np.asarray(left, dtype=np.float32)
    right_vector = np.asarray(right, dtype=np.float32)
    denominator = float(np.linalg.norm(left_vector) * np.linalg.norm(right_vector))
    if denominator <= 0:
        return None
    similarity = float(np.dot(left_vector, right_vector) / denominator)
    return 1.0 - similarity


def recognize_from_base64(image_base64: str, conductores):
    embedding_capture = embedding_from_base64(image_base64)
    if not embedding_capture:
        return None

    best = None
    second_best = None

    for conductor in conductores:
        reference = conductor.rostro_embedding
        if not isinstance(reference, list) or not reference:
            continue

        distance = cosine_distance(embedding_capture, reference)
        if distance is None:
            continue

        candidate = {
            "conductor": conductor,
            "distancia": distance,
            "confianza": max(0.0, round((1 - min(1.0, distance)) * 100, 2)),
            "motor": MODEL_NAME,
        }

        if best is None or distance < best["distancia"]:
            second_best = best
            best = candidate
        elif second_best is None or distance < second_best["distancia"]:
            second_best = candidate

    threshold = float(getattr(settings, "FACIAL_RECOGNITION_THRESHOLD", 0.42))
    margin = float(getattr(settings, "FACIAL_RECOGNITION_SECOND_MARGIN", 0.06))

    if best is None or best["distancia"] > threshold:
        return None

    if second_best and (second_best["distancia"] - best["distancia"]) < margin:
        return None

    return best
