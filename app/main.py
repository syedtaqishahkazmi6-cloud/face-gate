"""
main.py — FastAPI application
Routes:
  GET  /              → SPA shell (React frontend served separately in prod)
  GET  /api/status    → system status
  GET  /api/stream    → MJPEG camera stream
  WS   /ws/frames     → WebSocket live frame + detections
  GET  /api/sessions  → pending sessions
  POST /api/sessions/{id}/authorize
  POST /api/sessions/{id}/deny
  GET  /api/people    → enrolled people
  POST /api/people    → enroll new person
  PUT  /api/people/{id}
  DELETE /api/people/{id}
  POST /api/people/{id}/photos → upload additional photo
  GET  /api/logs      → access logs
  POST /api/camera/start|stop
  POST /api/reload    → reload recognition database
  GET  /api/health
"""
from __future__ import annotations
import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import (
    Depends, FastAPI, File, Form, Header, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
import json

from .settings import get_settings
from .store import create_stores
from .recognition import create_backend
from .security import RecognitionPipeline

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# App state (initialized in lifespan)
# ---------------------------------------------------------------------------

pipeline: Optional[RecognitionPipeline] = None
_loop_task: Optional[asyncio.Task] = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global pipeline, _loop_task
    settings = get_settings()
    person_store, log_store, session_store, relay_store = create_stores(settings)
    backend = create_backend(settings)

    enrolled_dir = settings.enrolled_dir
    logger.info("Building recognition database from %s ...", enrolled_dir)
    await asyncio.to_thread(backend.build_database, enrolled_dir)

    pipeline = RecognitionPipeline(settings, backend, person_store, session_store, log_store, relay_store)
    if settings.CAMERA_AUTO_START:
        pipeline.start()

    _loop_task = asyncio.create_task(pipeline.run_loop())
    logger.info("Face Gate Access started")
    yield

    pipeline.stop()
    if _loop_task:
        _loop_task.cancel()


app = FastAPI(title="Face Gate Access", version="2.0.0", lifespan=lifespan)

settings = get_settings()
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

settings.enrolled_dir.mkdir(parents=True, exist_ok=True)
app.mount("/data", StaticFiles(directory=str(settings.enrolled_dir)), name="data")

# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------

def require_admin(x_admin_token: str = Header(default="")):
    if get_settings().ADMIN_TOKEN and x_admin_token != get_settings().ADMIN_TOKEN:
        raise HTTPException(status_code=401, detail="Invalid admin token")


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------

@app.get("/api/health")
def health():
    return {"status": "ok", "ts": time.time()}


@app.get("/api/auth/verify", dependencies=[Depends(require_admin)])
def verify_auth():
    return {"ok": True}



@app.get("/api/status")
def status():
    s = get_settings()
    return {
        "camera_running": pipeline.is_running() if pipeline else False,
        "recognition_mode": getattr(s, "CAMERA_RECOGNITION_MODE", "manual"),
        "recognition_backend": pipeline.backend.name if pipeline else "none",
        "deepface_model": getattr(s, "DEEPFACE_MODEL", ""),
        "relay_mode": s.RELAY_MODE,
        "relay_state": pipeline.get_relay_state() if pipeline else {},
        "pending_sessions": len(pipeline.session_store.get_pending()) if pipeline else 0,
    }


# ---------------------------------------------------------------------------
# Camera stream
# ---------------------------------------------------------------------------

@app.get("/api/stream")
async def mjpeg_stream():
    async def generate():
        while True:
            if pipeline:
                frame = pipeline.get_jpeg_frame()
                if frame:
                    yield (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n\r\n" + frame + b"\r\n"
                    )
            await asyncio.sleep(0.04)

    return StreamingResponse(generate(), media_type="multipart/x-mixed-replace; boundary=frame")


@app.websocket("/ws/frames")
async def ws_frames(websocket: WebSocket):
    await websocket.accept()
    try:
        while True:
            if pipeline:
                frame_b64 = pipeline.get_latest_frame_b64()
                detections = pipeline.get_detections()
                await websocket.send_json({
                    "frame": frame_b64,
                    "detections": detections,
                    "pending": pipeline.session_store.get_pending(),
                    "ts": time.time(),
                })
            await asyncio.sleep(0.1)
    except WebSocketDisconnect:
        pass


@app.post("/api/camera/start")
def camera_start():
    if not pipeline:
        raise HTTPException(503, "Pipeline not ready")
    pipeline.start()
    return {"ok": True}


@app.post("/api/camera/stop")
def camera_stop():
    if not pipeline:
        raise HTTPException(503, "Pipeline not ready")
    pipeline.stop()
    return {"ok": True}


@app.post("/api/camera/capture-match")
async def camera_capture_match():
    if not pipeline:
        raise HTTPException(503, "Pipeline not ready")
    result = await pipeline.capture_and_match()
    if not result.get("ok"):
        raise HTTPException(400, result.get("error", "Capture failed"))
    return result


# ---------------------------------------------------------------------------
# Sessions
# ---------------------------------------------------------------------------

@app.get("/api/sessions")
def get_sessions():
    if not pipeline:
        return {"sessions": []}
    return {"sessions": pipeline.session_store.get_pending()}


@app.post("/api/sessions/{session_id}/authorize")
async def authorize(session_id: str, body: dict = {}):
    pin = body.get("pin") if body else None
    result = await pipeline.authorize_session(session_id, pin=pin)
    if not result["ok"]:
        raise HTTPException(400, result["error"])
    return result


@app.post("/api/sessions/{session_id}/deny")
async def deny(session_id: str):
    result = await pipeline.deny_session(session_id)
    if not result["ok"]:
        raise HTTPException(400, result["error"])
    return result


# ---------------------------------------------------------------------------
# People
# ---------------------------------------------------------------------------

@app.get("/api/people", dependencies=[Depends(require_admin)])
def get_people():
    if not pipeline:
        raise HTTPException(503, "Pipeline not ready")
    people = pipeline.person_store.get_all()
    # Strip PINs before returning
    for p in people:
        p.pop("pin", None)
    return {"people": people}


@app.post("/api/people", dependencies=[Depends(require_admin)])
async def create_person(
    person_id: str = Form(...),
    name: str = Form(...),
    card_id: str = Form(default=""),
    phone: str = Form(default=""),
    pin: str = Form(default=""),
    photo: UploadFile = File(default=None),
):
    profile = {
        "person_id": person_id,
        "name": name,
        "card_id": card_id,
        "phone": phone,
        "pin": pin,
        "active": True,
    }
    if photo:
        photo_bytes = await photo.read()
        url = pipeline.person_store.upload_photo(person_id, photo_bytes, photo.filename)
        profile["profile_photo_url"] = url
    pipeline.person_store.save(profile)
    await asyncio.to_thread(
        pipeline.backend.reload, settings.enrolled_dir
    )
    return {"ok": True, "person_id": person_id}


@app.put("/api/people/{person_id}", dependencies=[Depends(require_admin)])
async def update_person(person_id: str, body: dict):
    existing = pipeline.person_store.get(person_id)
    if not existing:
        raise HTTPException(404, "Person not found")
    existing.update(body)
    existing["person_id"] = person_id  # prevent override
    pipeline.person_store.save(existing)
    return {"ok": True}


@app.delete("/api/people/{person_id}", dependencies=[Depends(require_admin)])
async def delete_person(person_id: str):
    pipeline.person_store.delete(person_id)
    await asyncio.to_thread(pipeline.backend.reload, settings.enrolled_dir)
    return {"ok": True}


@app.post("/api/people/{person_id}/photos", dependencies=[Depends(require_admin)])
async def upload_photo(person_id: str, photo: UploadFile = File(...)):
    photo_bytes = await photo.read()
    url = pipeline.person_store.upload_photo(person_id, photo_bytes, photo.filename)
    await asyncio.to_thread(pipeline.backend.reload, settings.enrolled_dir)
    return {"ok": True, "url": url}


# ---------------------------------------------------------------------------
# Logs
# ---------------------------------------------------------------------------

@app.get("/api/logs", dependencies=[Depends(require_admin)])
def get_logs(limit: int = 50):
    logs = pipeline.log_store.get_recent(limit)
    return {"logs": logs}


# ---------------------------------------------------------------------------
# Reload recognition DB
# ---------------------------------------------------------------------------

@app.post("/api/reload")
async def reload_db():
    if not pipeline:
        raise HTTPException(503, "Pipeline not ready")
    await asyncio.to_thread(pipeline.backend.reload, settings.enrolled_dir)
    return {"ok": True}

# ---------------------------------------------------------------------------
# Relay control
# ---------------------------------------------------------------------------

@app.post("/api/relay/{action}", dependencies=[Depends(require_admin)])
async def control_relay(action: str):
    """Turn the gate relay on/off/open/close."""
    if not pipeline:
        raise HTTPException(503, "Pipeline not ready")
    action = action.lower()
    if action not in ("on", "off", "open", "close"):
        raise HTTPException(status_code=400, detail="Invalid action; use open/close or on/off")
    relay_on = action in ("on", "open")
    result = await pipeline.set_relay(relay_on, source="manual")
    return {"ok": True, "action": "open" if relay_on else "close", "relay": result}


@app.get("/api/relay/status", dependencies=[Depends(require_admin)])
async def relay_status():
    if not pipeline:
        raise HTTPException(503, "Pipeline not ready")
    return {"ok": True, "relay": pipeline.get_relay_state()}



# ---------------------------------------------------------------------------
# Serve React SPA (production)
# ---------------------------------------------------------------------------

frontend_dist = settings.base_dir / "frontend" / "dist"
if frontend_dist.exists():
    app.mount("/assets", StaticFiles(directory=str(frontend_dist / "assets")), name="assets")

    @app.get("/{full_path:path}")
    async def spa(full_path: str):
        index = frontend_dist / "index.html"
        if index.exists():
            return Response(index.read_text(), media_type="text/html")
        return Response("Frontend not built. Run: cd frontend && npm run build", status_code=404)
