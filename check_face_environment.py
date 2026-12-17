
import sys
import cv2
import numpy as np
import onnxruntime as ort
import cryptography

print("=" * 45)
print("FACE RECOGNITION ENVIRONMENT CHECK")
print("=" * 45)

print("Python:", sys.version)
print("OpenCV:", cv2.__version__)
print("NumPy:", np.__version__)
print("ONNX Runtime:", ort.__version__)
print("Cryptography:", cryptography.__version__)

print("\nChecking OpenCV face recognition modules...")

if hasattr(cv2, "FaceDetectorYN"):
    print("YuNet API: Available")
else:
    print("YuNet API: Missing")

if hasattr(cv2, "FaceRecognizerSF"):
    print("SFace API: Available")
else:
    print("SFace API: Missing")

print("\nAvailable ONNX providers:")
print(ort.get_available_providers())

print("\nEnvironment check completed.")
