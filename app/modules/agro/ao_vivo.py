"""One transient preview per controller. Shared only within one Gunicorn instance."""

import io
import json
import os
import secrets
import struct
from contextlib import contextmanager
from pathlib import Path
from threading import Lock, Thread
from time import monotonic, sleep
from uuid import UUID

from flask import Response, abort, current_app, request
from PIL import Image


MAX_BYTES = 128 * 1024
FRAME_TTL = 4
SESSION_TTL = 12
MAX_FRAMES_PER_SECOND = 12
# Fixed-size viewer expiry, then a JSON metadata line and the JPEG. A viewer
# refresh only changes these first eight bytes under the existing worker lock.
_VIEWER = struct.Struct("!d")


def read_action():
    try:
        session = str(UUID(request.headers.get("X-Live-Session", "")))
    except ValueError:
        abort(409, "Sessão inválida.")
    action = request.headers.get("X-Live-Action")
    if action not in {"open", "ping", "frame", "stop"}:
        abort(400, "Ação inválida.")
    limit = MAX_BYTES if action == "frame" else 0
    if (request.content_length or 0) > limit:
        abort(413)
    if action == "frame" and request.mimetype != "image/jpeg":
        abort(415)
    body = request.stream.read(limit + 1)
    if len(body) > limit:
        abort(413)
    return session, action, body


def _check_jpeg(body):
    # Only inspect the JPEG header. No full decode, scaling or encoding per frame.
    if not body.endswith(b"\xff\xd9"):
        abort(400, "Quadro inválido.")
    try:
        with Image.open(io.BytesIO(body), formats=["JPEG"]) as image:
            if max(image.size) > 800:
                abort(413)
    except (OSError, ValueError, Image.DecompressionBombError):
        abort(400, "Quadro inválido.")


def preview():
    return current_app.extensions["agro_live"]


class LivePreview:
    def __init__(self, directory=None):
        self.directory = Path(directory) if directory else None
        self.memory = {}
        self.lock = Lock()
        self.cleaning = False

    @contextmanager
    def _locked(self):
        # No database calls, network reads or image decoding inside this section.
        with self.lock:
            if not self.directory:
                yield
                return
            import fcntl

            fd = os.open(self.directory, os.O_RDONLY | os.O_DIRECTORY)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                yield
            finally:
                os.close(fd)

    def _load(self, device, *, skip_pixels=False, known=None):
        if not self.directory:
            return self.memory.get(device, {}).copy()
        path = self.directory / device
        try:
            with path.open("rb") as source:
                viewer, = _VIEWER.unpack(source.read(_VIEWER.size))
                state = json.loads(source.readline())
                if viewer:
                    state["viewer"] = viewer
                length = state.pop("length")
                # Do not copy pixels about to be replaced or already in the browser.
                if length and not skip_pixels and not (known and known.contains(state["tag"])):
                    jpeg = source.read()
                    if len(jpeg) != length:
                        raise ValueError
                    state["jpeg"] = jpeg
                return state
        except FileNotFoundError:
            return {}
        except (ValueError, KeyError, struct.error):
            # A worker may have been terminated mid-write. Never serve a partial frame.
            path.unlink(missing_ok=True)
            return {}

    def _save(self, device, state, *, renew_only=False):
        if self.directory:
            path = self.directory / device
            if not state:
                path.unlink(missing_ok=True)
                return
            viewer = _VIEWER.pack(state.pop("viewer", 0.0))
            if renew_only:
                with path.open("r+b") as target:
                    target.write(viewer)
                return
            jpeg = state.pop("jpeg", b"")
            header = json.dumps(dict(state, length=len(jpeg))).encode("ascii")
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "wb") as target:
                target.write(viewer + header + b"\n")
                target.write(jpeg)
        elif state:
            self.memory[device] = state
            # In dev without a scheduler, discard frames even if no request follows.
            if not self.cleaning:
                self.cleaning = True
                Thread(target=self._clean_local, name="agro-preview", daemon=True).start()
        else:
            self.memory.pop(device, None)

    @staticmethod
    def _expire(state, now):
        if state.get("viewer", 0) <= now:
            state.pop("viewer", None)
        if "pilot" in state and state["until"] <= now:
            state.setdefault("closed", {})[state.pop("pilot")] = now + 60
            del state["until"]
        if "pilot" not in state or "viewer" not in state or state.get("at", 0) + FRAME_TTL <= now:
            for key in ("at", "jpeg", "tag", "interval"):
                state.pop(key, None)
        if "rates" in state and now - state["rates"][-1] >= 1:
            del state["rates"]
        closed = {sid: end for sid, end in state.get("closed", {}).items() if end > now}
        if closed:
            state["closed"] = closed
        else:
            state.pop("closed", None)

    def _clean_local(self):
        while True:
            sleep(0.5)
            self.sweep()
            with self.lock:
                if not self.memory:
                    self.cleaning = False
                    return

    def sweep(self):
        with self._locked():
            devices = os.listdir(self.directory) if self.directory else list(self.memory)
            now = monotonic()
            for device in devices:
                state = self._load(device, skip_pixels=True)
                old = state.copy()
                self._expire(state, now)
                # A valid frame will be replaced or expired within four seconds.
                # Do not rewrite its pixels just to trim old rate timestamps.
                if state != old and "tag" not in state:
                    self._save(device, state)

    def clear(self, device):
        with self._locked():
            self._save(str(UUID(device)), {})

    def publish(self, device, session, action, body):
        device = str(UUID(device))
        with self._locked():
            state = self._load(device, skip_pixels=action == "frame")
            now = monotonic()
            self._expire(state, now)
            if action == "open" and state.get("pilot") is None and session not in state.get("closed", {}):
                state["pilot"] = session
            if state.get("pilot") != session:
                abort(409, "Sessão indisponível.")
            watching = "viewer" in state
            if action == "stop":
                state["until"] = now
                self._expire(state, now)
            else:
                state["until"] = now + SESSION_TTL
                if action == "frame":
                    # Allow some jitter around 10 fps across all workers.
                    recent = [at for at in state.get("rates", []) if now - at < 1]
                    if len(recent) >= MAX_FRAMES_PER_SECOND:
                        abort(429)
                    _check_jpeg(body)
                    state["rates"] = recent + [now]
                    if watching:
                        delta = now - state.get("at", now)
                        if 0 < delta <= 1:
                            state["interval"] = max(1, round(delta * 1000))
                        else:
                            state.pop("interval", None)
                        state.update(at=now, jpeg=body, tag=secrets.token_hex(12))
            self._save(device, state)
            return watching

    def watch(self, device):
        device = str(UUID(device))
        known = request.if_none_match
        with self._locked():
            state = self._load(device, known=known)
            now = monotonic()
            self._expire(state, now)
            state["viewer"] = now + FRAME_TTL
            tag, at, jpeg = state.get("tag"), state.get("at"), state.get("jpeg")
            self._save(device, state, renew_only=bool(tag))
        response = Response(status=204)
        response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
        if tag:
            age = int((monotonic() - at) * 1000)
            if age < FRAME_TTL * 1000:
                response.set_etag(tag)
                response.headers["X-Frame-Age-Ms"] = str(age)
                if "interval" in state:
                    response.headers["X-Frame-Interval-Ms"] = str(state["interval"])
                if not known.contains(tag):
                    response.status_code = 200
                    response.mimetype = "image/jpeg"
                    response.set_data(jpeg)
        return response
