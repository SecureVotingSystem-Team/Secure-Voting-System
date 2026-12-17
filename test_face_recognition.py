
import cv2

from app.ai.face_recognition import FaceRecognitionEngine


def main():

    print("Loading face recognition engine...")

    engine = FaceRecognitionEngine()

    print("Opening laptop webcam...")

    camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)

    camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    if not camera.isOpened():
        print("ERROR: Could not open webcam.")
        return

    print("Webcam started. Press Q to exit.")

    last_status = ""

    while True:

        success, frame = camera.read()

        if not success or frame is None:
            print("Frame capture failed. Retrying...")
            continue

        faces = engine.detect_faces(frame)

        # Draw rectangle around detected faces
        for face in faces:

            x, y, w, h = face[:4].astype(int)

            cv2.rectangle(
                frame,
                (x, y),
                (x + w, y + h),
                (0, 255, 0),
                2
            )

        # Case 1: Exactly one face detected
        if len(faces) == 1:

            embedding = engine.extract_embedding(
                frame,
                faces[0]
            )

            message = (
                f"Face detected | Embedding: {len(embedding)}"
            )

            if last_status != "single":
                print(
                    "SUCCESS: Face detected successfully!"
                )
                print(
                    f"Embedding dimensions: {len(embedding)}"
                )
                print(
                    "Embedding extraction successful."
                )

                last_status = "single"

            cv2.putText(
                frame,
                message,
                (20, 35),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (0, 255, 0),
                2
            )

        # Case 2: No face detected
        elif len(faces) == 0:

            if last_status != "none":
                print("No face detected.")

                last_status = "none"

            cv2.putText(
                frame,
                "No face detected",
                (20, 35),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 0, 255),
                2
            )

        # Case 3: Multiple faces detected
        else:

            if last_status != "multiple":
                print(
                    f"Multiple faces detected: {len(faces)}"
                )

                last_status = "multiple"

            cv2.putText(
                frame,
                "Multiple faces detected",
                (20, 35),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 0, 255),
                2
            )

        # Display webcam window
        cv2.imshow(
            "Face Recognition Test - YuNet + SFace",
            frame
        )

        # Press Q to exit
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break

    camera.release()
    cv2.destroyAllWindows()

    print("\nFace recognition test stopped.")


if __name__ == "__main__":
    main()
