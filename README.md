# AI-Powered Secure Voting System

A collaborative academic project demonstrating a local electronic voting application with face-based voter verification, encrypted ballot storage, AI-assisted monitoring, administrative election management, and controlled Firebase/Cloud Firestore integration.

> **Academic prototype:** This is not a certified public-election system. Use only fictional elections and test identities. Do not deploy it for binding elections or upload real voter records, biometric templates, credentials or operational databases.

## Contents

- [Overview](#overview)
- [Key features](#key-features)
- [System architecture](#system-architecture)
- [Technology stack](#technology-stack)
- [Getting started on Windows](#getting-started-on-windows)
- [Application workflow](#application-workflow)
- [AI and cloud services](#ai-and-cloud-services)
- [Project structure](#project-structure)
- [Testing and limitations](#testing-and-limitations)
- [Team and collaboration](#team-and-collaboration)
- [Licensing and acknowledgements](#licensing-and-acknowledgements)

## Overview

The project explores how web application development, computer vision, cryptographic storage and rule-based system monitoring can support a digital voting workflow. It separates voter participation records from encrypted ballot choices, provides a virtual electronic voting machine (EVM), and offers an administrator dashboard for managing elections and reviewing operational health.

The application is designed for local Windows operation. Cloud transmission and optional demo workflows are controlled separately from ordinary local voting.

## Key features

| Area | Implemented functionality |
| --- | --- |
| Authentication | Flask-Login sessions, password hashing, voter registration and administrator registration protected by a configured registration code. |
| Face biometrics | Browser camera capture, YuNet face detection, SFace 128-dimensional embeddings, cosine-similarity verification and Fernet-encrypted stored embeddings. |
| Voting | Election selection, virtual EVM, server-side eligibility and election checks, encrypted candidate selection, and a unique voter/election participation constraint. |
| Election management | Administrator dashboard, candidate management, scheduled election status updates, archive/restore and controlled cleanup review. |
| CCTV | YOLOv8 object detection for people and mobile phones; violation state, snapshot review and voting interruption logic. |
| Central AI monitoring | Component health collection, incident analysis, rule-based diagnosis, recommended actions, operational logs and controlled recovery. |
| Administrative assistant | Optional Gemini-powered administrative chat with fault handling and restricted administrative assistance. |
| Cloud integration | Firebase/Cloud Firestore REST transport, queue and retry mechanisms, authorized ballot backup, final aggregate reporting and separate fictional/synthetic demonstration workflows. |

WebAuthn-related models and templates remain in this snapshot, but the corresponding registration and verification routes in the current authentication module are not implemented. Face verification is the implemented biometric path; production-grade liveness detection is not established.

## System architecture

```mermaid
flowchart TD
    V["Voter browser"] --> A["Flask authentication"]
    Admin["Administrator browser"] --> D["Admin dashboard"]
    Cam["Camera"] --> F["YuNet + SFace"]
    A --> F
    F --> B["Encrypted face templates"]
    A --> E["Virtual EVM and voting checks"]
    Cam --> C["YOLOv8 CCTV"]
    C --> E
    E --> P["Participation record"]
    E --> Q["Encrypted ballot"]
    P --> DB[("Local SQLite")]
    Q --> DB
    B --> DB
    D --> DB
    S["Election scheduler"] --> DB
    DB --> M["Read-only system health checks"]
    C --> M
    M --> I["Central agent and incident analysis"]
    I --> L[("Operational logs and incident store")]
    I --> D
    D --> G["Optional Gemini assistant"]
    DB --> W["Authorized queues and aggregate reporting"]
    W --> Guard["Feature flags and authorization checks"]
    Guard -. "Only when explicitly enabled" .-> Cloud[("Cloud Firestore")]
```

The diagram is a logical overview, not a deployment topology. Waitress serves the Flask application on localhost. The unified runner starts background services after app readiness and coordinates shutdown. The cloud pipelines are conditional, not required for local voting.

## Technology stack

| Layer | Technology |
| --- | --- |
| Application | Python 3.11, Flask, Waitress |
| Interface | HTML, CSS, JavaScript, Jinja templates |
| Data | SQLite, SQLAlchemy, Flask-SQLAlchemy |
| Authentication | Flask-Login, Werkzeug password hashing, Flask-WTF CSRF protection, Flask-Limiter |
| Computer vision | OpenCV, NumPy, YuNet, SFace |
| Object detection | Ultralytics YOLOv8, PyTorch CPU, Torchvision |
| Encryption | Python cryptography (Fernet) |
| AI assistant | Google Gen AI SDK / Gemini (optional) |
| Cloud | Firebase / Cloud Firestore REST, Google Auth, Requests |
| Monitoring | psutil, threading, Python logging and SQLite operational stores |

The inspected requirements file targets Windows x64 and CPU-based PyTorch. It includes pinned versions and transitive dependencies. A completely clean installation has not been independently reproduced for this documentation.

## Getting started on Windows

### 1. Prerequisites

- Windows 64-bit and Python 3.11.
- Git and access to the organization repository.
- A supported camera for face verification and CCTV.
- Sufficient storage for the Python dependencies and model files.
- Approved model usage and distribution rights (see licensing section).

### 2. Clone the repository

After the repository has been populated and you have been granted access:

```powershell
git clone https://github.com/SecureVotingSystem-Team/Secure-Voting-System.git
cd Secure-Voting-System
```

Use the actual repository URL if it differs.

### 3. Create the Python environment

Run from the folder containing `run.py`. Using the virtual environment's Python directly avoids any need to change PowerShell execution policies.

```powershell
py -3.11 -m venv venv
.\venv\Scripts\python.exe -m pip install --upgrade pip
.\venv\Scripts\python.exe -m pip install --index-url https://download.pytorch.org/whl/cpu torch==2.11.0+cpu torchvision==0.26.0+cpu
.\venv\Scripts\python.exe -m pip install --index-url https://pypi.org/simple -r requirements.txt
.\venv\Scripts\python.exe -m pip check
```

For the intended package versions and additional checks, see [INSTALL_DEPENDENCIES.md](INSTALL_DEPENDENCIES.md). Do not install competing OpenCV distributions into the same environment. If dependency resolution fails, review the pinned versions with the team instead of upgrading packages indiscriminately.

### 4. Obtain the model files

Obtain trusted, license-approved copies of the following pretrained files. If model binaries have been intentionally excluded from Git, place them locally at these paths:

| Path | Official upstream source |
| --- | --- |
| `models/face_detection_yunet_2023mar.onnx` | [OpenCV Zoo YuNet](https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet) |
| `models/face_recognition_sface_2021dec.onnx` | [OpenCV Zoo SFace](https://github.com/opencv/opencv_zoo/tree/main/models/face_recognition_sface) |
| `yolov8n.pt` | [Ultralytics YOLOv8](https://docs.ultralytics.com/models/yolov8/) |

Use the exact expected filenames and independently verify provenance and checksums. Do not load an untrusted PyTorch checkpoint. If an upstream directory has replaced an old model, obtain the required version from its official history/releases rather than substituting an incompatible model.

### 5. Configure a local-only environment

For a **fresh test clone only**, create a private `.env` file in the project root. Never copy an existing election database or its keys into a new developer's clone. The values below are labels, not valid keys; replace the placeholders with generated values.

```dotenv
SECRET_KEY=REPLACE_WITH_GENERATED_SECRET
DATABASE_URL=sqlite:///secure_voting.db
VOTE_ENCRYPTION_KEY=REPLACE_WITH_GENERATED_FERNET_KEY
FACE_TEMPLATE_ENCRYPTION_KEY=REPLACE_WITH_DIFFERENT_GENERATED_FERNET_KEY
ADMIN_REGISTRATION_CODE=REPLACE_WITH_PRIVATE_RANDOM_CODE
FACE_MATCH_THRESHOLD=0.40

VOTE_CLOUD_DEMO_ENABLED=false
FIREBASE_SYNC_ENABLED=false
FIREBASE_DEMO_ONLY=true
SYNTHETIC_EXPORT_ENABLED=false
MAIN_FIREBASE_SYNC_ENABLED=false
BALLOT_BACKUP_QUEUE_ENABLED=false
MAIN_FINAL_TOTALS_ENABLED=false
CLOUD_AGGREGATE_REPORTING_ENABLED=false
CLOUD_AGGREGATE_AUTO_AUTHORIZE=false
NON_SECRET_VOTING_ENABLED=false
NON_SECRET_ACTIVATION_ENABLED=false
NON_SECRET_DRAFT_CREATION_ENABLED=false
NON_SECRET_FIREBASE_SYNC_ENABLED=false
NON_SECRET_WORKER_ENABLED=false
LOCAL_TEST_MAINTENANCE_ENABLED=false
MAIN_AUTHORIZED_ELECTION_IDS=
NON_SECRET_AUTHORIZED_ELECTION_IDS=
LOCAL_TEST_AUTHORIZED_ELECTION_IDS=
GEMINI_API_KEY=
```

To generate a random Flask secret or administrator registration code, run this once for each value:

```powershell
.\venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
```

To generate independent Fernet keys, run the following twice:

```powershell
.\venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Copy the generated values privately into your own environment file; do not share terminal output containing them. Preserve existing keys for existing encrypted records. Replacing a key does not migrate encrypted ballots or face templates and can make them unreadable.

The app loads `.env` without overriding already-defined process environment variables. Check that inherited environment settings do not enable cloud features. Keep external credentials unset for ordinary local testing. A separate approved test environment is required for cloud-enabled workflows.

### 6. Start the application

Only after configuring a fresh test database and verifying the above safeguards:

```powershell
.\venv\Scripts\python.exe run.py
```

Open [http://localhost:5000](http://localhost:5000/).

The normal startup creates missing local application tables. The current `run.py` is a unified Waitress entry point: it starts the central monitoring runtime, election scheduler and conditional reporting services. Do not separately start another monitor alongside it unless the team has validated that procedure. Stop with Ctrl+C. The supplied `start_system.ps1` is an alternative unified startup wrapper.

## Application workflow

1. Register a fictional administrator and voter; configure a private administrator registration code first.
2. Create a fictional election and candidate records in the administrator interface.
3. Enroll a consenting test user's face and verify it using the implemented face login route.
4. Select an eligible active election and open the virtual EVM.
5. During voting, application logic checks eligibility, duplicate participation, election state, submitted candidate and applicable CCTV state.
6. Store the encrypted ballot and participation record; display confirmation.
7. Review election status and system health in the administrator dashboard. Optional cloud reporting is disabled in the default setup above.

Useful local routes include `/auth/register`, `/auth/login`, `/auth/face/setup`, `/auth/face/login`, `/vote/elections`, `/admin/dashboard` and `/cctv/`. Authorization and session requirements still apply.

## AI and cloud services

### Face verification

OpenCV YuNet detects a face; SFace produces an embedding used for similarity comparison with an enrolled template. Stored embeddings are encrypted with a separate Fernet key. The default similarity threshold in configuration is 0.40. It is not an independently calibrated acceptance threshold for all users and environments.

### CCTV object detection

The detector uses YOLOv8n and the COCO person and cell-phone classes. CCTV routes maintain a violation state, capture review snapshots and expose administrator-only review controls. The voting route can block voting based on the violation lock. Detection is fallible and should not be the sole basis for a real-world eligibility decision. Do not publish captured images; keep `app/static/cctv_violations/` out of Git and review direct static-file access before any deployment.

### Central monitoring and Gemini

The central agent combines component health checks, incident recording, diagnosis, coordination, notification and recovery policies. The separate monitoring app opens the SQLite voting database read-only. Operational data is stored separately from ballots. Recovery is constrained by policy, execution guards and approval checks; AI recommendations do not grant unrestricted permission to change ballots.

Gemini administrative assistance is optional and uses `GEMINI_API_KEY`, with model settings available through `GEMINI_MODEL`, `GEMINI_FALLBACK_MODEL` and `GEMINI_TIMEOUT_MS`. Keep the key unset for local-only use. Review what context is sent externally and do not send private voter or biometric records.

### Firebase / Cloud Firestore

The code includes several distinct paths: synthetic export and fictional EVM workflows, main encrypted ballot-backup queues, final aggregate reporting, and an explicitly authorized non-secret voting path. They are not all equivalent to anonymous ballot storage.

Cloud connectors use environment-supplied project settings and credentials, including `FIREBASE_PROJECT_ID`, `FIREBASE_DATABASE_ID` and `FIREBASE_CREDENTIALS_PATH`. Queue processing includes retries, authorization checks, verification and guarded recovery. Demo mode requires a separate expected SQLite database; it must not be pointed at real voting data.

Do not enable these paths on a shared test clone without a separately reviewed test project, scoped credentials, explicit election authorization and review of data disclosure. Cloud synchronization is not proof of end-to-end verifiability or a complete disaster-recovery solution.

## Project structure

```text
Secure-Voting-System/
├── app/
│   ├── agent/           # Monitoring, diagnosis, Gemini and recovery policies
│   ├── ai/              # Face recognition and CCTV detection
│   ├── models/          # SQLAlchemy models
│   ├── routes/          # Authentication, voting, admin and CCTV blueprints
│   ├── security/        # Ballot encryption
│   ├── services/        # Runtime, scheduling, cloud queues and guards
│   ├── templates/       # HTML/Jinja interfaces
│   ├── tools/           # Health, incident and recovery data helpers
│   ├── extensions.py
│   └── __init__.py
├── models/              # Locally obtained ONNX model files
├── tests/               # Recovery, authorization and EVM tests
├── config.py
├── run.py               # Unified application entry point
├── monitor_runner.py
├── start_system.ps1
├── requirements.txt
├── INSTALL_DEPENDENCIES.md
├── .gitignore
└── README.md
```

Generated `instance/`, `monitor_logs/`, camera snapshots, environments, backups and secret configuration are local-only and should not be committed.

## Testing and limitations

The included tests cover areas such as recovery authorization, ownership, approval consumption, read-only checks, concurrency, process locks and fictional EVM aggregation. Review test setup and external transport mocks before executing tests. Use an isolated clone, fictional data and no external credentials. The dependency checks and camera/model diagnostics are also included; some standalone diagnostic scripts may need a camera or external service.

Security controls visible in source include password hashing, CSRF protection, authentication rate limits, security headers, role checks, ballot and face-template encryption, unique participation constraints and conditional cloud authorization. These are implementation measures, not a security certification.

Important limitations:

- No independent production security, penetration, load, accessibility or disaster recovery certification.
- Local HTTP configuration; a public deployment would require HTTPS and deployment-specific security hardening.
- Biometric spoof resistance, enrollment integrity, liveness, demographic accuracy and false-match behavior require further validation.
- CCTV can produce false detections; its runtime state and camera snapshots require privacy controls.
- Separating participation from encrypted ballots does not eliminate timing correlation, privileged access or all ballot-secrecy risks.
- In-memory rate limiting is not a distributed protection mechanism.
- Existing schema creation is not a complete database migration strategy.
- No tests were executed as part of this README's static review; previously recorded validation results are not independently reproduced.
- No automatic claim of successful cloud transmission or full backup restoration is made.

## Team and collaboration

Developed as a collaborative academic group project.

| Team member | GitHub profile | Actual contribution |
| --- | --- | --- |
| Susavan Jana | [susavan12](https://github.com/susavan12) | To be completed |
| Member 2 | To be added | To be completed |
| Member 3 | To be added | To be completed |
| Member 4 | To be added | To be completed |
| Member 5 | To be added | To be completed |
| Member 6 (if applicable) | To be added | To be completed |

Update the table with the actual members and their contributions; add or remove rows as needed. The organization owner can invite members, assign appropriate repository access, and review pull requests. Prefer feature branches, peer review, and individual Git identities. Never include credentials or sensitive data in commits, screenshots or issues.

## Licensing and acknowledgements

The selected license for this project's original source code is the **GNU Affero General Public License v3.0 (AGPL-3.0)**. See the [LICENSE](LICENSE) file for the full license text.

The AGPL-3.0 permits use, modification and redistribution subject to its terms, including applicable corresponding-source and network-use requirements. Third-party models and libraries remain subject to their respective licenses.

Before publication, confirm that all relevant copyright holders and the institution (if applicable) authorize the AGPL-3.0 release, and include the complete license text in the repository. Keep credentials, private databases and biometric data out of the distributed project.

- [YuNet MIT license](https://github.com/opencv/opencv_zoo/blob/main/models/face_detection_yunet/LICENSE): retain the applicable upstream copyright and permission notice.
- [SFace Apache-2.0 license](https://github.com/opencv/opencv_zoo/blob/main/models/face_recognition_sface/LICENSE): retain the license and applicable notices; verify the particular checkpoint's provenance.
- [Ultralytics licensing](https://www.ultralytics.com/license): YOLO models are generally AGPL-3.0 under the upstream default; Ultralytics also offers Enterprise licensing. Review terms for the integrated application, not just the weights, before distributing or providing access. Excluding weights alone does not resolve the code integration's license obligations.

Pretrained checkpoints belong to their respective upstream authors. Do not claim the group trained these pretrained models. Confirm exact model provenance, retain required licenses/notices, and resolve third-party obligations before publishing. A private repository is not a substitute for license compliance.

---
Academic demonstration project | Secure local voting and AI-assisted monitoring
