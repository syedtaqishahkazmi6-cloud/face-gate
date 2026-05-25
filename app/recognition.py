"""
recognition.py — Face recognition backends
Priority: DeepFace (FaceNet512/ArcFace) > SFace ONNX > LBPH fallback

DeepFace FaceNet512 achieves 99.65% on LFW benchmark.
ArcFace achieves 99.83% on LFW — use for maximum accuracy.
"""
from __future__ import annotations
import os
import logging
import numpy as np
import cv2
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Utilities
# ---------------------------------------------------------------------------

def _cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    na, nb = np.linalg.norm(a), np.linalg.norm(b)
    if na == 0 or nb == 0:
        return 0.0
    return float(np.dot(a, b) / (na * nb))


# ---------------------------------------------------------------------------
# Base class
# ---------------------------------------------------------------------------

class RecognitionBackend:
    name: str = "base"

    def build_database(self, enrolled_dir: Path) -> None:
        raise NotImplementedError

    def recognize(self, frame: np.ndarray) -> list[dict]:
        """Return list of {person_id, name, confidence, bbox}."""
        raise NotImplementedError

    def reload(self, enrolled_dir: Path) -> None:
        self.build_database(enrolled_dir)


# ---------------------------------------------------------------------------
# DeepFace backend (FaceNet512 / ArcFace / VGG-Face)
# ---------------------------------------------------------------------------

class DeepFaceBackend(RecognitionBackend):
    """
    Uses DeepFace library with configurable model.
    FaceNet512 — 99.65% LFW, recommended.
    ArcFace    — 99.83% LFW, higher accuracy, slightly slower.
    """
    name = "deepface"

    def __init__(
        self,
        model_name: str = "FaceNet512",
        detector_backend: str = "retinaface",
        distance_metric: str = "cosine",
        threshold: float = 0.30,
    ):
        self.model_name = model_name
        self.detector_backend = detector_backend
        self.distance_metric = distance_metric
        self.threshold = threshold
        self._db: dict[str, list[np.ndarray]] = {}  # person_id → list of embeddings
        self._meta: dict[str, dict] = {}             # person_id → profile info
        self._df = None
        self._load_deepface()

    def _load_deepface(self):
        try:
            from deepface import DeepFace  # type: ignore
            self._df = DeepFace
            # Pre-warm the model (downloads weights on first call)
            logger.info("DeepFace warming up model: %s ...", self.model_name)
            self._df.build_model(self.model_name)
            logger.info("DeepFace ready - model: %s", self.model_name)
        except ImportError:
            logger.warning("deepface not installed - falling back to SFace")
            self._df = None

    def build_database(self, enrolled_dir: Path) -> None:
        if self._df is None:
            return
        self._db.clear()
        self._meta.clear()
        import json
        for person_dir in enrolled_dir.iterdir():
            if not person_dir.is_dir():
                continue
            profile_path = person_dir / "profile.json"
            if not profile_path.exists():
                continue
            try:
                with open(profile_path) as f:
                    profile = json.load(f)
            except Exception:
                continue
            if profile.get("active") is False:
                continue
            person_id = profile.get("person_id", person_dir.name)
            self._meta[person_id] = profile
            embeddings = []
            photos_dir = person_dir / "photos"
            if photos_dir.exists():
                for img_path in photos_dir.iterdir():
                    if img_path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
                        continue
                    try:
                        result = self._df.represent(
                            img_path=str(img_path),
                            model_name=self.model_name,
                            detector_backend=self.detector_backend,
                            enforce_detection=True,
                        )
                        if result:
                            face = result[0] if isinstance(result, list) else result
                            emb = np.array(face["embedding"], dtype=np.float32)
                            embeddings.append(emb)
                    except Exception as e:
                        logger.warning("Failed embedding %s: %s", img_path, e)
            if embeddings:
                self._db[person_id] = embeddings
                logger.info("Enrolled %s with %d photos", person_id, len(embeddings))

    def recognize(self, frame: np.ndarray) -> list[dict]:
        if self._df is None or not self._db:
            return []
        try:
            results = self._df.represent(
                img_path=frame,
                model_name=self.model_name,
                detector_backend=self.detector_backend,
                enforce_detection=True,
            )
        except Exception as e:
            logger.debug("DeepFace represent skipped frame: %s", e)
            return []

        if isinstance(results, dict):
            results = [results]

        detections = []
        for face_data in results:
            query_emb = np.array(face_data["embedding"], dtype=np.float32)
            facial_area = face_data.get("facial_area", {})
            bbox = (
                facial_area.get("x", 0),
                facial_area.get("y", 0),
                facial_area.get("w", 0),
                facial_area.get("h", 0),
            )

            best_person = None
            best_score = -1.0
            for person_id, embeddings in self._db.items():
                scores = [_cosine_similarity(query_emb, e) for e in embeddings]
                score = float(np.mean(sorted(scores, reverse=True)[:3]))
                if score > best_score:
                    best_score = score
                    best_person = person_id

            # Cosine similarity: 1.0 = identical, threshold ~0.70 for FaceNet512
            # Convert threshold from distance to similarity
            sim_threshold = 1.0 - self.threshold
            if best_person and best_score >= sim_threshold:
                meta = self._meta.get(best_person, {})
                detections.append({
                    "person_id": best_person,
                    "name": meta.get("name", best_person),
                    "confidence": round(best_score, 4),
                    "bbox": bbox,
                })
            else:
                detections.append({
                    "person_id": "unknown",
                    "name": "Unknown",
                    "confidence": round(best_score, 4) if best_score >= 0 else 0.0,
                    "bbox": bbox,
                })
        return detections


# ---------------------------------------------------------------------------
# SFace ONNX backend (OpenCV DNN — 99.60% LFW)
# ---------------------------------------------------------------------------

class SFaceBackend(RecognitionBackend):
    """
    OpenCV YuNet detector + SFace recognizer using ONNX models.
    Models: face_detection_yunet_2023mar.onnx + face_recognition_sface_2021dec.onnx
    """
    name = "sface"
    def __init__(
        self,
        models_dir: Path,
        match_threshold: float = 0.363,
        detection_score: float = 0.9,
        frame_width: int = 960,
        frame_height: int = 540,
    ):
        self.detector_model = str(models_dir / "face_detection_yunet_2023mar.onnx")
        self.recognizer_model = str(models_dir / "face_recognition_sface_2021dec.onnx")
        self.match_threshold = match_threshold
        self.detection_score = detection_score
        self._db: dict[str, list[np.ndarray]] = {}
        self._meta: dict[str, dict] = {}
        self._detector = None
        self._recognizer = None
        self._init_models(frame_width, frame_height)

    def _init_models(self, w: int, h: int):
        if not (Path(self.detector_model).exists() and Path(self.recognizer_model).exists()):
            logger.warning("SFace ONNX models not found. Run: python tools/download_models.py")
            return
        self._detector = cv2.FaceDetectorYN.create(
            self.detector_model, "", (w, h),
            score_threshold=self.detection_score,
        )
        self._recognizer = cv2.FaceRecognizerSF.create(self.recognizer_model, "")
        logger.info("SFace backend ready")

    def build_database(self, enrolled_dir: Path) -> None:
        if not self._recognizer:
            return
        self._db.clear()
        self._meta.clear()
        import json
        for person_dir in enrolled_dir.iterdir():
            if not person_dir.is_dir():
                continue
            profile_path = person_dir / "profile.json"
            if not profile_path.exists():
                continue
            with open(profile_path) as f:
                profile = json.load(f)
            if profile.get("active") is False:
                continue
            person_id = profile.get("person_id", person_dir.name)
            self._meta[person_id] = profile
            embeddings = []
            photos_dir = person_dir / "photos"
            if photos_dir.exists():
                for img_path in photos_dir.iterdir():
                    if img_path.suffix.lower() not in {".jpg", ".jpeg", ".png", ".webp"}:
                        continue
                    img = cv2.imread(str(img_path))
                    if img is None:
                        continue
                    emb = self._embed(img)
                    if emb is not None:
                        embeddings.append(emb)
            if embeddings:
                self._db[person_id] = embeddings

    def _embed(self, img: np.ndarray) -> Optional[np.ndarray]:
        h, w = img.shape[:2]
        self._detector.setInputSize((w, h))
        _, faces = self._detector.detect(img)
        if faces is None or len(faces) == 0:
            return None
        aligned = self._recognizer.alignCrop(img, faces[0])
        return self._recognizer.feature(aligned)

    def recognize(self, frame: np.ndarray) -> list[dict]:
        if not self._detector or not self._recognizer or not self._db:
            return []
        h, w = frame.shape[:2]
        self._detector.setInputSize((w, h))
        _, faces = self._detector.detect(frame)
        if faces is None:
            return []
        detections = []
        for face in faces:
            aligned = self._recognizer.alignCrop(frame, face)
            query_feat = self._recognizer.feature(aligned)
            best_person, best_score = None, -1.0
            for person_id, feats in self._db.items():
                for feat in feats:
                    score = self._recognizer.match(query_feat, feat, cv2.FaceRecognizerSF_FR_COSINE)
                    if score > best_score:
                        best_score = score
                        best_person = person_id
            x, y, fw, fh = int(face[0]), int(face[1]), int(face[2]), int(face[3])
            if best_person and best_score >= self.match_threshold:
                meta = self._meta.get(best_person, {})
                detections.append({
                    "person_id": best_person,
                    "name": meta.get("name", best_person),
                    "confidence": round(float(best_score), 4),
                    "bbox": (x, y, fw, fh),
                })
            else:
                detections.append({
                    "person_id": "unknown",
                    "name": "Unknown",
                    "confidence": round(float(best_score), 4) if best_score >= 0 else 0.0,
                    "bbox": (x, y, fw, fh),
                })
        return detections


# ---------------------------------------------------------------------------
# LBPH fallback (OpenCV — ~80% LFW, low accuracy)
# ---------------------------------------------------------------------------

class LBPHBackend(RecognitionBackend):
    """Legacy fallback. Lower accuracy (~80%). Use only if other backends fail."""
    name = "lbph"

    def __init__(self, confidence_threshold: float = 70.0):
        self.confidence_threshold = confidence_threshold
        self._recognizer = cv2.face.LBPHFaceRecognizer_create()
        self._label_map: dict[int, tuple[str, str]] = {}
        self._trained = False
        self._cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
        )

    def build_database(self, enrolled_dir: Path) -> None:
        import json
        faces_data, labels = [], []
        self._label_map.clear()
        label_idx = 0
        for person_dir in enrolled_dir.iterdir():
            if not person_dir.is_dir():
                continue
            profile_path = person_dir / "profile.json"
            if not profile_path.exists():
                continue
            with open(profile_path) as f:
                profile = json.load(f)
            if profile.get("active") is False:
                continue
            person_id = profile.get("person_id", person_dir.name)
            self._label_map[label_idx] = (person_id, profile.get("name", person_id))
            photos_dir = person_dir / "photos"
            if photos_dir.exists():
                for img_path in photos_dir.iterdir():
                    img = cv2.imread(str(img_path), cv2.IMREAD_GRAYSCALE)
                    if img is None:
                        continue
                    faces = self._cascade.detectMultiScale(img, 1.1, 5)
                    for (x, y, w, h) in faces:
                        face_roi = cv2.resize(img[y:y+h, x:x+w], (100, 100))
                        faces_data.append(face_roi)
                        labels.append(label_idx)
            label_idx += 1
        if faces_data:
            self._recognizer.train(faces_data, np.array(labels))
            self._trained = True
            logger.info("LBPH trained on %d face samples", len(faces_data))

    def recognize(self, frame: np.ndarray) -> list[dict]:
        if not self._trained:
            return []
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
        faces = self._cascade.detectMultiScale(gray, 1.1, 5)
        detections = []
        for (x, y, w, h) in faces:
            face_roi = cv2.resize(gray[y:y+h, x:x+w], (100, 100))
            label, confidence = self._recognizer.predict(face_roi)
            if confidence < self.confidence_threshold:
                person_id, name = self._label_map.get(label, ("unknown", "Unknown"))
                norm_conf = round(1.0 - (confidence / self.confidence_threshold), 4)
                detections.append({
                    "person_id": person_id,
                    "name": name,
                    "confidence": norm_conf,
                    "bbox": (x, y, w, h),
                })
        return detections


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def create_backend(settings) -> RecognitionBackend:
    """
    Create the best available recognition backend based on settings.
    
    Accuracy ranking (LFW benchmark):
    1. DeepFace ArcFace    99.83%
    2. DeepFace FaceNet512 99.65%
    3. SFace ONNX          99.60%
    4. dlib face_recognition ~99.38%
    5. LBPH                ~80%
    """
    backend = getattr(settings, "RECOGNITION_BACKEND", "auto").lower()

    if backend in ("deepface", "auto"):
        try:
            b = DeepFaceBackend(
                model_name=getattr(settings, "DEEPFACE_MODEL", "FaceNet512"),
                detector_backend=getattr(settings, "DEEPFACE_DETECTOR", "retinaface"),
                distance_metric=getattr(settings, "DEEPFACE_DISTANCE_METRIC", "cosine"),
                threshold=float(getattr(settings, "DEEPFACE_THRESHOLD", 0.30)),
            )
            if b._df is not None:
                logger.info("Using DeepFace backend (%s)", b.model_name)
                return b
        except Exception as e:
            logger.warning("DeepFace init failed: %s", e)

    if backend in ("sface", "auto"):
        b = SFaceBackend(
            models_dir=getattr(settings, "models_dir", Path("models")),
            match_threshold=float(getattr(settings, "SFACE_MATCH_THRESHOLD", 0.363)),
            detection_score=float(getattr(settings, "SFACE_DETECTION_SCORE_THRESHOLD", 0.9)),
        )
        if b._detector is not None:
            logger.info("Using SFace ONNX backend")
            return b

    logger.warning("Falling back to LBPH backend (low accuracy). Install deepface for better results.")
    return LBPHBackend(
        confidence_threshold=float(getattr(settings, "LBPH_CONFIDENCE_THRESHOLD", 70))
    )
