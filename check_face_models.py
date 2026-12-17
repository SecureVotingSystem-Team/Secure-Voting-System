
from pathlib import Path

model_dir = Path("models")

yunet = model_dir / "face_detection_yunet_2023mar.onnx"
sface = model_dir / "face_recognition_sface_2021dec.onnx"

print("Checking face recognition models...")

if yunet.exists():
    print("YuNet model: FOUND")
else:
    print("YuNet model: MISSING")

if sface.exists():
    print("SFace model: FOUND")
else:
    print("SFace model: MISSING")

if yunet.exists() and sface.exists():
    print("\nBoth models are ready.")
else:
    print("\nPlease check your model downloads.")