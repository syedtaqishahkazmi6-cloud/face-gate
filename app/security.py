"""
security.py — Camera loop, face recognition pipeline, session lifecycle
"""
from __future__ import annotations
import asyncio
import base64
import logging
import time
from collections import defaultdict, deque
from typing import Optional

import cv2
import numpy as np

logger = logging.getLogger(__name__)


class RecognitionPipeline:
    """
    Runs the camera in a background thread.
    Tracks face recognition hits per person; creates a pending session after
    CONFIRMATION_HITS consecutive matches above MIN_RECOGNITION_CONFIDENCE.
    """

    def __init__(self, settings, recognition_backend, person_store, session_store, access_log_store, relay_store=None):
        self.settings = settings
        self.backend = recognition_backend
        self.person_store = person_store
        self.session_store = session_store
        self.log_store = access_log_store
        self.relay_store = relay_store

        self._cap: Optional[cv2.VideoCapture] = None
        self._running = False
        self._frame_count = 0
        self._latest_frame: Optional[bytes] = None
        self._latest_raw_frame: Optional[np.ndarray] = None
        self._latest_detections: list[dict] = []

        # hit counter: person_id → deque of recent match timestamps
        self._hits: dict[str, deque] = defaultdict(lambda: deque(maxlen=settings.CONFIRMATION_HITS))
        # recently triggered sessions: person_id → timestamp (to avoid re-triggering)
        self._cooldown: dict[str, float] = {}
        self._COOLDOWN_SECONDS = 10.0

    # -------------------------------------------------------------------------
    # Camera control
    # -------------------------------------------------------------------------

    def start(self) -> None:
        if self._running:
            return
        src = self.settings.camera_source
        self._cap = cv2.VideoCapture(src)
        if not self._cap.isOpened():
            logger.error("Cannot open camera: %s", src)
            self._cap = None
            return
        self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.settings.FRAME_WIDTH)
        self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.settings.FRAME_HEIGHT)
        self._running = True
        logger.info("Camera started: %s", src)

    def stop(self) -> None:
        self._running = False
        if self._cap:
            self._cap.release()
            self._cap = None

    def is_running(self) -> bool:
        return self._running and self._cap is not None

    # -------------------------------------------------------------------------
    # Main loop (called from async task)
    # -------------------------------------------------------------------------

    async def run_loop(self) -> None:
        while True:
            if not self._running or self._cap is None:
                await asyncio.sleep(0.5)
                continue
            ret, frame = await asyncio.to_thread(self._cap.read)
            if not ret:
                await asyncio.sleep(0.1)
                continue

            self._frame_count += 1
            self._latest_raw_frame = frame.copy()

            # In manual mode the camera only streams preview frames. Recognition
            # runs from capture_and_match() on a single still image.
            realtime = str(getattr(self.settings, "CAMERA_RECOGNITION_MODE", "manual")).lower() == "realtime"
            detect_every = max(1, int(self.settings.DETECT_EVERY_N_FRAMES))
            if realtime and self._frame_count % detect_every == 0:
                detections = await asyncio.to_thread(self.backend.recognize, frame)
                for det in detections:
                    if det["confidence"] >= self.settings.MIN_RECOGNITION_CONFIDENCE:
                        await self._on_match(det)
                self._latest_detections = detections

            # Draw the latest detections on the frame for preview
            annotated = frame.copy()
            for det in self._latest_detections:
                bbox = det.get("bbox")
                if bbox:
                    x, y, w, h = bbox
                    # Color: Green for recognized above threshold, red for unknown, yellow for recognized but below threshold
                    if det["person_id"] == "unknown":
                        color = (0, 0, 255) # Red in BGR
                    elif det["confidence"] >= self.settings.MIN_RECOGNITION_CONFIDENCE:
                        color = (0, 200, 80) # Green in BGR
                    else:
                        color = (0, 165, 255) # Orange/Yellow in BGR
                    cv2.rectangle(annotated, (x, y), (x + w, y + h), color, 2)
                    text = f"{det['name']} ({det['confidence']:.0%})"
                    cv2.putText(annotated, text, (x, max(y - 8, 15)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)

            _, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 75])
            self._latest_frame = buf.tobytes()

            await asyncio.sleep(0.03)  # ~30 fps cap

    # -------------------------------------------------------------------------
    # Match handling
    # -------------------------------------------------------------------------

    async def capture_and_match(self) -> dict:
        if not self.is_running():
            return {"ok": False, "error": "Camera is not running"}

        frame = self._latest_raw_frame
        if frame is None and self._cap is not None:
            ret, captured = await asyncio.to_thread(self._cap.read)
            frame = captured if ret else None

        if frame is None:
            return {"ok": False, "error": "No camera frame available yet"}

        detections = await asyncio.to_thread(self.backend.recognize, frame.copy())
        self._latest_detections = detections

        matches = []
        for det in detections:
            if det.get("person_id") != "unknown" and det.get("confidence", 0) >= self.settings.MIN_RECOGNITION_CONFIDENCE:
                session_id = await self._on_match(det, require_confirmation=False)
                matches.append({**det, "session_id": session_id})

        return {
            "ok": True,
            "detections": detections,
            "matches": matches,
            "matched": len(matches) > 0,
            "ts": time.time(),
        }

    async def _on_match(self, det: dict, require_confirmation: bool = True) -> Optional[str]:
        person_id = det["person_id"]
        if person_id == "unknown":
            return None
        now = time.time()

        # Return the existing pending session instead of creating duplicates.
        pending = self.session_store.get_pending()
        existing = next((s for s in pending if s.get("person_id") == person_id), None)
        if existing:
            return existing.get("session_id")

        # Cooldown: don't re-trigger within N seconds
        if now - self._cooldown.get(person_id, 0) < self._COOLDOWN_SECONDS:
            return None

        if require_confirmation:
            self._hits[person_id].append(now)
            q = self._hits[person_id]

            # Need CONFIRMATION_HITS recent matches
            if len(q) < self.settings.CONFIRMATION_HITS:
                return None

            # All within the last 5 seconds
            if now - q[0] > 5.0:
                self._hits[person_id].clear()
                return None

        profile = self.person_store.get(person_id)
        if not profile:
            return None

        self._cooldown[person_id] = now
        self._hits[person_id].clear()

        session = {
            "person_id": person_id,
            "name": profile.get("name", person_id),
            "confidence": det["confidence"],
            "profile_photo_url": profile.get("profile_photo_url", ""),
        }
        sid = self.session_store.create(session)
        logger.info("Pending authorization created for %s (session %s)", profile.get("name"), sid)
        return sid

    # -------------------------------------------------------------------------
    # Relay control
    # -------------------------------------------------------------------------

    async def authorize_session(self, session_id: str, pin: Optional[str] = None) -> dict:
        session = self.session_store.get(session_id)
        if not session:
            return {"ok": False, "error": "Session not found or expired"}

        if session["status"] != "pending":
            return {"ok": False, "error": f"Session already {session['status']}"}

        if self.settings.REQUIRE_PERSON_PIN:
            profile = self.person_store.get(session["person_id"])
            stored_pin = profile.get("pin") if profile else None
            if stored_pin and str(pin) != str(stored_pin):
                self.log_store.append({
                    "type": "access_denied",
                    "reason": "wrong_pin",
                    "person_id": session["person_id"],
                    "session_id": session_id,
                })
                return {"ok": False, "error": "Incorrect PIN"}

        # Trigger relay
        relay_result = await asyncio.to_thread(self._trigger_relay, True)
        if self.settings.RELAY_MODE in ("firebase", "mock"):
            asyncio.create_task(self._auto_close_relay())
        self.session_store.update_status(session_id, "authorized", relay_result=relay_result)

        self.log_store.append({
            "type": "access_granted",
            "person_id": session["person_id"],
            "name": session.get("name"),
            "session_id": session_id,
            "confidence": session.get("confidence"),
            "relay": relay_result,
        })
        logger.info("Access granted to %s", session.get("name"))
        return {"ok": True, "session_id": session_id, "relay": relay_result}

    async def deny_session(self, session_id: str) -> dict:
        session = self.session_store.get(session_id)
        if not session:
            return {"ok": False, "error": "Session not found"}
        self.session_store.update_status(session_id, "denied")
        self.log_store.append({
            "type": "access_denied",
            "reason": "manual_deny",
            "person_id": session["person_id"],
            "session_id": session_id,
        })
        return {"ok": True}

    async def set_relay(self, relay_on: bool, source: str = "manual") -> dict:
        return await asyncio.to_thread(self._trigger_relay, relay_on, source)

    async def _auto_close_relay(self) -> None:
        await asyncio.sleep(max(1, int(self.settings.UNLOCK_SECONDS)))
        await self.set_relay(False, source="auto_lock")

    def get_relay_state(self) -> dict:
        if self.relay_store:
            return self.relay_store.get_state()
        return {"relay_on": False, "gate": "unknown", "updated_at": time.time(), "source": "unconfigured"}

    def _trigger_relay(self, relay_on: bool = True, source: str = "access") -> dict:
        mode = self.settings.RELAY_MODE
        seconds = self.settings.UNLOCK_SECONDS if relay_on else None

        if self.relay_store:
            self.relay_store.set_state(relay_on, source=source, seconds=seconds)

        if mode == "firebase":
            logger.info("[FIREBASE] Relay %s", "open" if relay_on else "closed")
            return {"mode": "firebase", "status": "open" if relay_on else "closed"}

        if mode == "mock":
            logger.info("[MOCK] Relay %s", "open" if relay_on else "closed")
            return {"mode": "mock", "status": "open" if relay_on else "closed"}

        if mode != "esp32":
            return {"mode": mode, "status": "error", "error": f"Unsupported relay mode: {mode}"}

        try:
            import requests
            endpoint = "unlock" if relay_on else "lock"
            resp = requests.post(
                f"{self.settings.ESP32_BASE_URL}/{endpoint}",
                json={"token": self.settings.ESP32_TOKEN, "seconds": self.settings.UNLOCK_SECONDS},
                timeout=3,
            )
            resp.raise_for_status()
            return {"mode": "esp32", "status": "open" if relay_on else "closed", "response": resp.json()}
        except Exception as e:
            logger.error("Relay error: %s", e)
            return {"mode": "esp32", "status": "error", "error": str(e)}

    # -------------------------------------------------------------------------
    # Frame streaming helpers
    # -------------------------------------------------------------------------

    def get_jpeg_frame(self) -> Optional[bytes]:
        return self._latest_frame

    def get_detections(self) -> list[dict]:
        return self._latest_detections

    def get_latest_frame_b64(self) -> Optional[str]:
        if self._latest_frame:
            return base64.b64encode(self._latest_frame).decode()
        return None
