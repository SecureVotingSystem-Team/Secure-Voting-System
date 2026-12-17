
from app.ai import CCTVDetector
import cv2

print("Loading YOLO model...")
detector = CCTVDetector()

frame = cv2.imread("cctv_test.jpg")

if frame is None:
    raise FileNotFoundError(
        "Could not read cctv_test.jpg. "
        "Check that it is in the project root."
    )

print("Running detection...")
result = detector.detect_frame(frame)

print("People:", result["people_count"])
print("Phones:", result["phone_count"])
print("Status:", result["status"])

cv2.imwrite("cctv_test_result.jpg", result["annotated_frame"])
print("Annotated image saved as cctv_test_result.jpg")