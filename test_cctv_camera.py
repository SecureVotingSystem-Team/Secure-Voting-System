
import cv2
from app.ai import CCTVDetector

def main():
    print("Loading YOLO model...")
    detector = CCTVDetector()

    # Try the default webcam.
    camera = cv2.VideoCapture(0)

    if not camera.isOpened():
        print("ERROR: Could not open webcam.")
        print("Check camera permissions and whether another app is using it.")
        return

    print("Camera started.")
    print("Press Q in the camera window to quit.")

    try:
        while True:
            success, frame = camera.read()

            if not success:
                print("Could not read a camera frame.")
                break

            result = detector.detect_frame(frame)

            display_frame = result["annotated_frame"]
            status = result["status"]
            people = result["people_count"]
            phones = result["phone_count"]

            color = (0, 0, 255) if status == "WARNING" else (0, 200, 0)

            cv2.putText(
                display_frame,
                f"{status} | People: {people} | Phones: {phones}",
                (10, 30),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                color,
                2,
            )

            cv2.imshow("CCTV AI Test - Press Q to quit", display_frame)

            if cv2.waitKey(1) & 0xFF == ord("q"):
                break

    finally:
        camera.release()
        cv2.destroyAllWindows()
        print("Camera stopped.")

if __name__ == "__main__":
    main()
