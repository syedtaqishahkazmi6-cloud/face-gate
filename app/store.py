"""
store.py — Data layer
Supports two modes:
  - Firebase (Firestore + Storage): production
  - Local JSON (data/enrolled_people): development / offline

Set FIREBASE_CREDENTIALS_JSON in .env to enable Firebase mode.
"""
from __future__ import annotations
import json
import logging
import os
import time
import uuid
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Firebase helpers
# ---------------------------------------------------------------------------

def _init_firebase(credentials_path: str, storage_bucket: str):
    try:
        import firebase_admin
        from firebase_admin import credentials, firestore, storage as fb_storage

        if not firebase_admin._apps:
            cred = credentials.Certificate(credentials_path)
            if storage_bucket:
                firebase_admin.initialize_app(cred, {"storageBucket": storage_bucket})
            else:
                firebase_admin.initialize_app(cred)
        db = firestore.client()
        bucket = fb_storage.bucket() if storage_bucket else None
        logger.info("Firebase initialized (Firestore + Storage)")
        return db, bucket
    except Exception as e:
        logger.warning("Firebase init failed: %s — using local store", e)
        return None, None


# ---------------------------------------------------------------------------
# Enrolled people
# ---------------------------------------------------------------------------

class PersonStore:
    """Read/write enrolled people. Firebase when available, local JSON otherwise."""

    def __init__(self, enrolled_dir: Path, firebase_db=None, firebase_bucket=None):
        self.enrolled_dir = enrolled_dir
        self.db = firebase_db
        self.bucket = firebase_bucket
        self.enrolled_dir.mkdir(parents=True, exist_ok=True)

    # -- Local helpers -------------------------------------------------------

    def _local_load_all(self) -> list[dict]:
        people = []
        for person_dir in self.enrolled_dir.iterdir():
            if not person_dir.is_dir():
                continue
            profile_path = person_dir / "profile.json"
            if profile_path.exists():
                try:
                    with open(profile_path) as f:
                        people.append(json.load(f))
                except Exception:
                    pass
        return people

    def _local_save(self, profile: dict) -> None:
        person_dir = self.enrolled_dir / profile["person_id"]
        person_dir.mkdir(parents=True, exist_ok=True)
        with open(person_dir / "profile.json", "w") as f:
            json.dump(profile, f, indent=2)

    def _local_delete(self, person_id: str) -> None:
        import shutil
        person_dir = self.enrolled_dir / person_id
        if person_dir.exists():
            shutil.rmtree(person_dir)

    # -- Public API ----------------------------------------------------------

    def get_all(self) -> list[dict]:
        if self.db:
            try:
                docs = self.db.collection("enrolled_people").stream()
                return [d.to_dict() for d in docs]
            except Exception as e:
                logger.warning("Firestore get_all failed: %s", e)
        return self._local_load_all()

    def get(self, person_id: str) -> Optional[dict]:
        if self.db:
            try:
                doc = self.db.collection("enrolled_people").document(person_id).get()
                return doc.to_dict() if doc.exists else None
            except Exception as e:
                logger.warning("Firestore get failed: %s", e)
        profile_path = self.enrolled_dir / person_id / "profile.json"
        if profile_path.exists():
            with open(profile_path) as f:
                return json.load(f)
        return None

    def save(self, profile: dict) -> None:
        profile.setdefault("person_id", str(uuid.uuid4())[:8].upper())
        profile.setdefault("created_at", time.time())
        if self.db:
            try:
                self.db.collection("enrolled_people").document(profile["person_id"]).set(profile)
                logger.info("Saved person %s to Firestore", profile["person_id"])
            except Exception as e:
                logger.warning("Firestore save failed: %s — saving locally", e)
        self._local_save(profile)

    def delete(self, person_id: str) -> None:
        if self.db:
            try:
                self.db.collection("enrolled_people").document(person_id).delete()
            except Exception as e:
                logger.warning("Firestore delete failed: %s", e)
        self._local_delete(person_id)

    def upload_photo(self, person_id: str, photo_bytes: bytes, filename: str) -> str:
        """Upload photo to Firebase Storage (or save locally). Returns URL or local path."""
        person_dir = self.enrolled_dir / person_id / "photos"
        person_dir.mkdir(parents=True, exist_ok=True)
        local_path = person_dir / filename
        with open(local_path, "wb") as f:
            f.write(photo_bytes)

        if self.bucket:
            try:
                blob_path = f"enrolled/{person_id}/{filename}"
                blob = self.bucket.blob(blob_path)
                blob.upload_from_bytes(photo_bytes, content_type="image/jpeg")
                blob.make_public()
                return blob.public_url
            except Exception as e:
                logger.warning("Storage upload failed: %s", e)
        return f"/data/{person_id}/photos/{filename}"


# ---------------------------------------------------------------------------
# Access logs
# ---------------------------------------------------------------------------

class AccessLogStore:
    """Append-only access event log. Firestore + local JSONL."""

    COLLECTION = "access_logs"

    def __init__(self, local_path: Path, firebase_db=None):
        self.db = firebase_db
        self.local_path = local_path
        self.local_path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, event: dict) -> None:
        event.setdefault("event_id", str(uuid.uuid4()))
        event.setdefault("ts", time.time())

        # Always write locally
        with open(self.local_path, "a") as f:
            f.write(json.dumps(event) + "\n")

        # Also write to Firestore
        if self.db:
            try:
                self.db.collection(self.COLLECTION).document(event["event_id"]).set(event)
            except Exception as e:
                logger.warning("Firestore log write failed: %s", e)

    def get_recent(self, limit: int = 50) -> list[dict]:
        if self.db:
            try:
                from google.cloud.firestore_v1.base_query import FieldFilter
                docs = (
                    self.db.collection(self.COLLECTION)
                    .order_by("ts", direction="DESCENDING")
                    .limit(limit)
                    .stream()
                )
                return [d.to_dict() for d in docs]
            except Exception as e:
                logger.warning("Firestore get_recent failed: %s", e)

        # Fall back to local JSONL
        if not self.local_path.exists():
            return []
        lines = self.local_path.read_text().strip().splitlines()
        events = []
        for line in reversed(lines[-limit:]):
            try:
                events.append(json.loads(line))
            except Exception:
                pass
        return events


# ---------------------------------------------------------------------------
# Session store (in-memory; Firestore for real-time push to mobile)
# ---------------------------------------------------------------------------

class SessionStore:
    """Pending authorization sessions. In-memory + optional Firestore real-time."""

    COLLECTION = "pending_sessions"

    def __init__(self, firebase_db=None, expiry_seconds: int = 45):
        self.db = firebase_db
        self.expiry = expiry_seconds
        self._sessions: dict[str, dict] = {}

    def create(self, session: dict) -> str:
        sid = session.get("session_id") or str(uuid.uuid4())
        session["session_id"] = sid
        session["created_at"] = time.time()
        session["status"] = "pending"
        self._sessions[sid] = session

        if self.db:
            try:
                self.db.collection(self.COLLECTION).document(sid).set(session)
            except Exception as e:
                logger.warning("Firestore session create failed: %s", e)
        return sid

    def get(self, session_id: str) -> Optional[dict]:
        session = self._sessions.get(session_id)
        if session and time.time() - session["created_at"] > self.expiry:
            self.expire(session_id)
            return None
        if session is None and self.db:
            try:
                doc = self.db.collection(self.COLLECTION).document(session_id).get()
                if doc.exists:
                    return doc.to_dict()
            except Exception:
                pass
        return session

    def update_status(self, session_id: str, status: str, **kwargs) -> None:
        if session_id in self._sessions:
            self._sessions[session_id]["status"] = status
            self._sessions[session_id].update(kwargs)
        if self.db:
            try:
                update = {"status": status, **kwargs}
                self.db.collection(self.COLLECTION).document(session_id).update(update)
            except Exception as e:
                logger.warning("Firestore session update failed: %s", e)

    def expire(self, session_id: str) -> None:
        self._sessions.pop(session_id, None)
        if self.db:
            try:
                self.db.collection(self.COLLECTION).document(session_id).delete()
            except Exception:
                pass

    def get_pending(self) -> list[dict]:
        now = time.time()
        expired = [
            sid for sid, s in self._sessions.items()
            if now - s.get("created_at", now) > self.expiry
        ]
        for sid in expired:
            self.expire(sid)
        return [s for s in self._sessions.values() if s.get("status") == "pending"]


# ---------------------------------------------------------------------------
# Relay store
# ---------------------------------------------------------------------------

class RelayStore:
    """Relay command/state bridge. Firestore when available, local state always."""

    COMMANDS_COLLECTION = "relay_commands"
    STATE_COLLECTION = "relay_state"
    STATE_DOCUMENT = "gate"

    def __init__(self, firebase_db=None):
        self.db = firebase_db
        self._state = {
            "relay_on": False,
            "gate": "closed",
            "updated_at": time.time(),
            "source": "startup",
            "last_command_id": "",
        }

    def set_state(self, relay_on: bool, source: str = "api", seconds: int | None = None) -> dict:
        command_id = str(uuid.uuid4())
        state = {
            "relay_on": bool(relay_on),
            "gate": "open" if relay_on else "closed",
            "updated_at": time.time(),
            "source": source,
            "last_command_id": command_id,
        }
        if seconds is not None:
            state["seconds"] = int(seconds)
        self._state = state

        if self.db:
            try:
                command = {
                    "command_id": command_id,
                    "action": "on" if relay_on else "off",
                    "relay_on": bool(relay_on),
                    "gate": state["gate"],
                    "seconds": seconds,
                    "created_at": state["updated_at"],
                    "source": source,
                }
                self.db.collection(self.COMMANDS_COLLECTION).document(command_id).set(command)
                self.db.collection(self.STATE_COLLECTION).document(self.STATE_DOCUMENT).set(state)
            except Exception as e:
                logger.warning("Firestore relay write failed: %s", e)
        return state

    def get_state(self) -> dict:
        if self.db:
            try:
                doc = self.db.collection(self.STATE_COLLECTION).document(self.STATE_DOCUMENT).get()
                if doc.exists:
                    data = doc.to_dict()
                    if data:
                        self._state = data
            except Exception as e:
                logger.warning("Firestore relay state read failed: %s", e)
        return self._state


# ---------------------------------------------------------------------------
# Factory
# ---------------------------------------------------------------------------

def create_stores(settings):
    creds_path = getattr(settings, "FIREBASE_CREDENTIALS_JSON", "")
    bucket_name = getattr(settings, "FIREBASE_STORAGE_BUCKET", "")

    db, bucket = None, None
    if creds_path:
        creds_path = str((settings.base_dir / creds_path).resolve()) if not Path(creds_path).is_absolute() else creds_path
    if creds_path and Path(creds_path).exists():
        db, bucket = _init_firebase(creds_path, bucket_name)

    enrolled_dir = settings.enrolled_dir
    expiry = int(getattr(settings, "SESSION_EXPIRY_SECONDS", 45))

    return (
        PersonStore(enrolled_dir, db, bucket),
        AccessLogStore(settings.access_logs_path, db),
        SessionStore(db, expiry),
        RelayStore(db),
    )
