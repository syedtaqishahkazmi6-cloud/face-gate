# Face Gate Access v2

A professional face-recognition gate access system — local prototype on a laptop, deployable to **Railway + Firebase** in production.

> **Safety:** Keep RELAY_MODE=mock during testing. Never connect to a real gate, mains voltage, or any dangerous load until wiring has been reviewed by a qualified person. The system fails closed.

## Accuracy

| Backend | LFW Accuracy |
|---|---|
| DeepFace FaceNet512 (default) | **99.65%** |
| DeepFace ArcFace | **99.83%** |
| SFace ONNX (fallback) | 99.60% |
| LBPH (last resort) | ~80% |

## Quick Start

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Frontend:
```bash
cd frontend && npm install && npm run dev
```

Open: http://localhost:5173

## Camera Matching Mode

The default camera mode is `CAMERA_RECOGNITION_MODE=manual`. In this mode the
camera preview stays smooth and recognition runs only when you press
`Capture and match` on the dashboard. Use `realtime` only if you want the older
continuous detection behavior.

## Firebase Relay Mode

Set `RELAY_MODE=firebase` and configure `FIREBASE_CREDENTIALS_JSON` plus
`FIREBASE_STORAGE_BUCKET` in `.env`. The dashboard Open gate / Close gate
buttons write:

- `relay_state/gate` with `relay_on`, `gate`, `updated_at`, and `last_command_id`
- `relay_commands/{command_id}` with each requested open/close command

For ESP32 Firebase polling, copy `firmware/esp32_relay/config.example.h` to
`config.h`, set `FIREBASE_ENABLED=1`, then fill `FIREBASE_PROJECT_ID` and
`FIREBASE_WEB_API_KEY`.

## Deployment

- **Backend:** Railway or Render (free tier)
- **Frontend:** Firebase Hosting (free)
- **Database:** Firebase Firestore (free)
- **Photos:** Firebase Storage (free 5GB)

See [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md) for the full guide.

## Project Structure

```
app/
  main.py          FastAPI routes
  security.py      Camera loop + recognition pipeline
  recognition.py   DeepFace / SFace / LBPH backends
  store.py         Firebase Firestore + local JSON fallback
  settings.py      Config from .env
frontend/
  src/
    pages/         Dashboard, People, Authorize, Logs, Login
    lib/           API client, Firebase config
firmware/
  esp32_relay/     Arduino sketch for ESP32 + relay
tools/
  create_person.py Enroll from command line
  download_models.py Download SFace ONNX models
docs/
  DEPLOYMENT.md   Full setup guide
```
