# Secure Voting System - Dependency Installation

## Supported environment

- Windows x64
- Python 3.11
- PyTorch CPU build
- NumPy 1.26.4
- OpenCV 4.11.0.86

## Fresh installation

Run these commands from the project directory using PowerShell.

### 1. Create a new virtual environment

py -3.11 -m venv venv

### 2. Activate the environment

.\venv\Scripts\Activate.ps1

### 3. Install PyTorch CPU packages

python -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.11.0+cpu torchvision==0.26.0+cpu

### 4. Install remaining project dependencies

python -m pip install --index-url https://pypi.org/simple -r requirements.txt

### 5. Verify dependencies

python -m pip check

### 6. Verify AI runtime

python -c "import torch, torchvision, cv2, numpy; print(torch.__version__, torchvision.__version__, cv2.__version__, numpy.__version__)"

## Important precautions

- Do not install multiple OpenCV distributions together.
- Do not upgrade NumPy or PyTorch without compatibility testing.
- Do not disable Windows security policies.
- Preserve existing databases and model files.
- Never overwrite a working virtual environment without a backup.

## Validation status

The repaired main environment passed dependency checks and
synthetic AI model runtime tests.

A complete fresh installation and full application regression
test are still required.
