
from pathlib import Path

import cv2
import numpy as np


class FaceRecognitionEngine:
    """
    Face detection using YuNet and face feature extraction using SFace.
    """

    MODEL_NAME = "OpenCV-SFace-2021Dec"
    EMBEDDING_SIZE = 128

    def __init__(self):
        # Project root directory
        project_root = Path(__file__).resolve().parents[2]

        models_dir = project_root / "models"

        yunet_path = (
            models_dir / "face_detection_yunet_2023mar.onnx"
        )

        sface_path = (
            models_dir / "face_recognition_sface_2021dec.onnx"
        )

        # Check model files
        if not yunet_path.is_file():
            raise FileNotFoundError(
                f"YuNet model not found: {yunet_path}"
            )

        if not sface_path.is_file():
            raise FileNotFoundError(
                f"SFace model not found: {sface_path}"
            )

        # Load YuNet face detector
        self.detector = cv2.FaceDetectorYN.create(
            str(yunet_path),
            "",
            (320, 320),
            0.8,
            0.3,
            5000
        )

        # Load SFace face recognizer
        self.recognizer = cv2.FaceRecognizerSF.create(
            str(sface_path),
            ""
        )

        print("YuNet face detector loaded.")
        print("SFace face recognizer loaded.")

    def detect_faces(self, frame):
        """
        Detect faces in an OpenCV BGR frame.
        Returns a list of detected faces.
        """

        if frame is None or frame.size == 0:
            raise ValueError("Invalid image frame.")

        height, width = frame.shape[:2]

        self.detector.setInputSize((width, height))

        result = self.detector.detect(frame)

        faces = result[1]

        if faces is None:
            return []

        return faces

    def extract_embedding(self, frame, face):
        """
        Extract a normalized 128-dimensional SFace embedding.
        """

        aligned_face = self.recognizer.alignCrop(
            frame,
            face
        )

        feature = self.recognizer.feature(aligned_face)

        embedding = np.asarray(
            feature,
            dtype=np.float32
        ).reshape(-1)

        if embedding.size != self.EMBEDDING_SIZE:
            raise ValueError(
                f"Unexpected embedding size: {embedding.size}"
            )

        if not np.all(np.isfinite(embedding)):
            raise ValueError("Invalid embedding values.")

        norm = np.linalg.norm(embedding)

        if norm <= 1e-12:
            raise ValueError("Embedding has zero magnitude.")

        embedding = embedding / norm

        return embedding.tolist()

    def extract_single_face_embedding(self, frame):
        """
        Extract an embedding only when exactly one face is visible.
        """

        faces = self.detect_faces(frame)

        if len(faces) == 0:
            raise ValueError("No face detected.")

        if len(faces) > 1:
            raise ValueError(
                "Multiple faces detected. Only one person is allowed."
            )

        return self.extract_embedding(
            frame,
            faces[0]
        )

    @staticmethod
    def cosine_similarity(embedding1, embedding2):
        """
        Calculate cosine similarity between two embeddings.
        """

        first = np.asarray(
            embedding1,
            dtype=np.float32
        ).reshape(-1)

        second = np.asarray(
            embedding2,
            dtype=np.float32
        ).reshape(-1)

        if first.size != 128 or second.size != 128:
            raise ValueError("Both embeddings must contain 128 values.")

        if not np.all(np.isfinite(first)) or not np.all(np.isfinite(second)):
            raise ValueError("Invalid embedding values.")

        norm1 = np.linalg.norm(first)
        norm2 = np.linalg.norm(second)

        if norm1 <= 1e-12 or norm2 <= 1e-12:
            raise ValueError("Invalid zero-magnitude embedding.")

        return float(
            np.dot(first, second) / (norm1 * norm2)
        )