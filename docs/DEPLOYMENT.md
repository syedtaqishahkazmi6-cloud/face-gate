# Face Gate Access — Complete Setup & Deployment Guide

## What's New in v2

| Feature | Before | After |
|---|---|---|
| Recognition accuracy | LBPH ~80% | DeepFace FaceNet512 **99.65% LFW** |
| Database | Local JSON files | Firebase Firestore (real-time) |
| Photo storage | Local disk | Firebase Storage |
| Frontend | Jinja + vanilla JS | React + React Router (PWA-ready) |
| Deployment | Local laptop only | Railway / Render + Firebase Hosting |
| Auth | Admin token only | Firebase Auth + admin token |
| Anti-spoofing | None | Configurable (optional) |

---

## 1. Quick Local Start

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# For best accuracy (downloads ~600MB weights on first run)
pip install deepface tf-keras

# Copy and edit config
Copy-Item .env.example .env

# Run backend
uvicorn app.main:app --host 0.0.0.0 --port 8000

# In a second terminal — run React frontend
cd frontend
npm install
npm run dev
```

Open: http://localhost:5173

---

## 2. Recognition Model Comparison

| Model | LFW Accuracy | Speed (CPU) | Notes |
|---|---|---|---|
| DeepFace ArcFace | **99.83%** | ~800ms/frame | Best accuracy |
| DeepFace FaceNet512 | **99.65%** | ~400ms/frame | Recommended default |
| SFace ONNX | 99.60% | ~50ms/frame | Fastest, needs ONNX download |
| dlib face_recognition | ~99.38% | ~300ms/frame | Classic, needs CMake |
| LBPH (fallback) | ~80% | ~5ms/frame | Last resort only |

Set `RECOGNITION_BACKEND=deepface` and `DEEPFACE_MODEL=FaceNet512` in `.env`.

For maximum accuracy: `DEEPFACE_MODEL=ArcFace`

### Enrolling photos for best accuracy
Enroll **5–10 photos per person**:
- Direct front face
- Slight left turn
- Slight right turn  
- Different lighting conditions
- With/without glasses (if applicable)

---

## 3. Firebase Setup (Free Tier)

### 3a. Create Firebase project
1. Go to https://console.firebase.google.com
2. Create a new project (free Spark plan)
3. Enable **Firestore Database** (start in production mode)
4. Enable **Storage** (start in production mode)
5. Enable **Authentication** (email/password)

### 3b. Get service account credentials (backend)
1. Project Settings → Service Accounts
2. Click "Generate new private key" → downloads JSON
3. Save as `firebase-credentials.json` in project root
4. Set `FIREBASE_CREDENTIALS_JSON=./firebase-credentials.json` in `.env`
5. Set `FIREBASE_STORAGE_BUCKET=your-project-id.appspot.com`

### 3c. Get web config (frontend)
1. Project Settings → Your apps → Add web app
2. Copy the config object
3. Create `frontend/.env.local`:

```
VITE_FIREBASE_API_KEY=...
VITE_FIREBASE_AUTH_DOMAIN=your-project.firebaseapp.com
VITE_FIREBASE_PROJECT_ID=your-project-id
VITE_FIREBASE_STORAGE_BUCKET=your-project.appspot.com
VITE_FIREBASE_MESSAGING_SENDER_ID=...
VITE_FIREBASE_APP_ID=...
VITE_API_BASE_URL=https://your-railway-app.railway.app
```

### 3d. Firestore security rules

```
rules_version = '2';
service cloud.firestore {
  match /databases/{database}/documents {
    match /enrolled_people/{id} {
      allow read, write: if request.auth != null;
    }
    match /access_logs/{id} {
      allow read, write: if request.auth != null;
    }
    match /pending_sessions/{id} {
      allow read, write: if true;  // public — sessions expire in 45s
    }
  }
}
```

### 3e. Storage security rules

```
rules_version = '2';
service firebase.storage {
  match /b/{bucket}/o {
    match /enrolled/{personId}/{filename} {
      allow read: if true;
      allow write: if request.auth != null;
    }
  }
}
```

---

## 4. Deploy Backend — Railway (Free)

Railway gives 500 hours/month free — enough for a gate system.

1. Sign up at https://railway.app with GitHub
2. Click "New Project" → "Deploy from GitHub repo"
3. Select your repo
4. Add environment variables (same as `.env`):
   - `RECOGNITION_BACKEND=deepface`
   - `DEEPFACE_MODEL=FaceNet512`
   - `RELAY_MODE=esp32`
   - `ESP32_BASE_URL=http://YOUR_ESP32_IP`
   - `ESP32_TOKEN=your-token`
   - `ADMIN_TOKEN=your-admin-token`
   - `FIREBASE_STORAGE_BUCKET=your-project.appspot.com`
   - `FIREBASE_CREDENTIALS_JSON` — paste JSON contents as env var (see note below)
   - `CORS_ORIGINS=https://your-app.web.app,http://localhost:5173`
5. Railway auto-detects Python and runs `Procfile`

> **Note on Firebase credentials:** In Railway, set a `FIREBASE_CREDENTIALS_CONTENT` env var
> containing the full JSON string, then in `app/settings.py` write a small helper that writes
> it to a temp file if the path doesn't exist.

**Alternative: Render.com** (free tier, sleeps after 15min inactivity)
- Same process, uses `Procfile` automatically

---

## 5. Deploy Frontend — Firebase Hosting (Free)

```bash
cd frontend
npm install
npm run build

npm install -g firebase-tools
firebase login
firebase init hosting
# Public directory: dist
# Single-page app: Yes
firebase deploy
```

Your app is live at: `https://your-project-id.web.app`

---

## 6. Enroll People

### Via web UI (recommended)
1. Open the admin app
2. Go to People → Enroll person
3. Fill in details, upload a clear photo

### Via command line
```powershell
python tools\create_person.py \
  --person-id P001 \
  --name "Ali Khan" \
  --card-id "35202-1234567-1" \
  --phone "+92 300 1234567" \
  --pin 1234 \
  --photo "C:\Photos\ali_front.jpg"
```

---

## 7. ESP32 Relay Setup

1. Open `firmware/esp32_relay/` in Arduino IDE
2. Copy `config.example.h` → `config.h`
3. Fill WiFi credentials and token (must match `ESP32_TOKEN` in `.env`)
4. Install ESP32 board package: Boards Manager → "esp32" by Espressif
5. Install library: ArduinoJson (by Benoit Blanchon)
6. Select your ESP32 board → Upload
7. Open Serial Monitor to see IP address
8. Set `ESP32_BASE_URL=http://IP_FROM_SERIAL` in `.env`

**Relay wiring:** See `docs/WIRING.md` — NEVER connect to mains or a real gate without review.

---

## 8. Access the Authorization Screen on Mobile

The `/authorize` route requires no admin login — share this URL with people at the gate:

```
https://your-app.web.app/authorize
```

The page auto-refreshes every 3 seconds. When a face is detected:
1. A card appears with the person's photo and name
2. Person enters their PIN
3. Tap "Authorize access"
4. Gate unlocks

---

## 9. System Architecture

```
Camera (USB/IP/Raspberry Pi)
  ↓ OpenCV frames
FastAPI + DeepFace FaceNet512 (Railway)
  ↓ Recognition hit
Firebase Firestore (pending session)
  ↓ Real-time push
React PWA (Firebase Hosting) ← Mobile phone polls
  ↓ Authorize + PIN
FastAPI → ESP32 relay → Gate lock
  ↓
Firebase access log
```

---

## 10. Production Checklist

- [ ] Change `ADMIN_TOKEN` and `ESP32_TOKEN` to strong random strings
- [ ] Change `SECRET_KEY` in `.env`
- [ ] Set `CORS_ORIGINS` to your actual frontend domain only
- [ ] Enable HTTPS (Railway and Firebase Hosting both provide this)
- [ ] Set Firestore rules to require authentication
- [ ] Test fail-closed behavior (gate stays locked if backend is down)
- [ ] Install a physical emergency override / manual release on the gate
- [ ] Enroll 5–10 photos per person for best accuracy
- [ ] Get consent from anyone whose face is stored
- [ ] Review wiring with a qualified electrician before connecting to gate hardware
