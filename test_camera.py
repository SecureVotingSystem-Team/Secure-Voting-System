
import cv2
import time

def test_camera(camera_index, backend, backend_name):

    print(f"\nTesting camera index {camera_index} using {backend_name}...")

    camera = cv2.VideoCapture(camera_index, backend)

    if not camera.isOpened():
        print("Camera could not be opened.")
        camera.release()
        return False

    camera.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

    print("Camera opened. Trying to capture frames...")

    successful_frames = 0
    start_time = time.time()

    while time.time() - start_time < 10:

        success, frame = camera.read()

        if success and frame is not None:
            successful_frames += 1

            cv2.putText(
                frame,
                "WEBCAM TEST SUCCESSFUL",
                (20, 35),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.7,
                (0, 255, 0),
                2
            )

            cv2.imshow("Independent Webcam Test", frame)

        else:
            print("Frame capture failed.")
            break

        if cv2.waitKey(1) & 0xFF == ord("q"):
            break

    camera.release()
    cv2.destroyAllWindows()

    print("Successful frames:", successful_frames)

    return successful_frames > 0


if __name__ == "__main__":

    # Try DirectShow first, then Media Foundation.
    backends = [
        (cv2.CAP_DSHOW, "DirectShow"),
        (cv2.CAP_MSMF, "Media Foundation")
    ]

    working = False

    for index in [0, 1]:

        for backend, name in backends:

            if test_camera(index, backend, name):
                working = True
                print("\nWEBCAM WORKING!")
                break

        if working:
            break

    if not working:
        print("\nNo working camera configuration found.")
