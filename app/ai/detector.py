
from ultralytics import YOLO


class CCTVDetector:
    """Detect people and mobile phones in a CCTV frame."""

    PERSON_CLASS = 0
    PHONE_CLASS = 67  # COCO cell phone class

    def __init__(self, model_path="yolov8n.pt", confidence=0.40):
        self.model = YOLO(model_path)
        self.confidence = confidence

    def detect_frame(self, frame):
        """
        Accept an OpenCV BGR image.

        Returns:
            people_count: number of detected people
            phone_count: number of detected phones
            status: NORMAL or WARNING
            annotated_frame: image with detection boxes
        """
        results = self.model.predict(
            source=frame,
            conf=self.confidence,
            verbose=False
        )

        result = results[0]
        people_count = 0
        phone_count = 0

        for box in result.boxes:
            class_id = int(box.cls[0])

            if class_id == self.PERSON_CLASS:
                people_count += 1
            elif class_id == self.PHONE_CLASS:
                phone_count += 1

        status = "WARNING" if phone_count > 0 else "NORMAL"
        annotated_frame = result.plot()

        return {
            "people_count": people_count,
            "phone_count": phone_count,
            "status": status,
            "annotated_frame": annotated_frame,
        }
