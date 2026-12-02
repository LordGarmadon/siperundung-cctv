"""Server lokal SIPERUNDUNG + pemantauan kamera AI.

Jalankan:  .venv\\Scripts\\python app.py [--source 0|video.mp4|rtsp://...] [--no-camera]
Lalu buka http://127.0.0.1:5000
"""

from __future__ import annotations

import argparse
import hmac
import json
import logging
from functools import wraps
from pathlib import Path

from flask import Flask, Response, abort, jsonify, request, send_from_directory

from store import ReportStore

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SNAPSHOTS = DATA / "snapshots"

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("app")

app = Flask(__name__, static_folder=None)
cfg: dict = {}
store: ReportStore
camera = None  # CameraWorker | None


def admin_required(fn):
    """Kode akses Guru BK dikirim lewat header X-Admin-Key (atau ?key= untuk <img>)."""

    @wraps(fn)
    def wrapper(*args, **kwargs):
        key = request.headers.get("X-Admin-Key") or request.args.get("key") or ""
        if not hmac.compare_digest(key, str(cfg["admin_code"])):
            abort(401)
        return fn(*args, **kwargs)

    return wrapper


# ---------------------------------------------------------------- halaman
@app.get("/")
def index():
    return send_from_directory(ROOT / "web", "index.html")


# ---------------------------------------------------------------- siswa
@app.post("/api/reports")
def create_report():
    return jsonify(store.create_student(request.get_json(force=True) or {})), 201


@app.get("/api/reports/<report_id>")
def get_report(report_id: str):
    """Lacak tiket: siswa hanya bisa melihat laporan dengan kode tiketnya sendiri."""
    report = next((r for r in store.list() if r["id"] == report_id.upper()), None)
    if report is None:
        abort(404)
    return jsonify(report)


@app.post("/api/reports/<report_id>/append")
def append_report(report_id: str):
    try:
        report = store.append_info(report_id.upper(), (request.get_json(force=True) or {}).get("text", ""))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    if report is None:
        abort(404)
    return jsonify(report)


# ---------------------------------------------------------------- admin
@app.get("/api/admin/check")
@admin_required
def admin_check():
    return jsonify(ok=True)


@app.get("/api/reports")
@admin_required
def list_reports():
    return jsonify(store.list())


@app.patch("/api/reports/<report_id>")
@admin_required
def update_report(report_id: str):
    body = request.get_json(force=True) or {}
    try:
        report = store.update_admin(report_id, body.get("status", ""), body.get("adminFeedback", ""))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    if report is None:
        abort(404)
    return jsonify(report)


@app.get("/api/camera/status")
@admin_required
def camera_status():
    if camera is None:
        return jsonify(enabled=False)
    return jsonify(enabled=True, **camera.status)


@app.post("/api/camera/pause")
@admin_required
def camera_pause():
    if camera is None:
        abort(404)
    camera.set_paused(bool((request.get_json(force=True) or {}).get("paused")))
    return jsonify(camera.status)


@app.get("/video_feed")
@admin_required
def video_feed():
    if camera is None:
        abort(404)

    def stream():
        for jpeg in camera.frames():
            yield b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpeg + b"\r\n"

    return Response(stream(), mimetype="multipart/x-mixed-replace; boundary=frame")


@app.get("/snapshots/<path:name>")
@admin_required
def snapshot(name: str):
    return send_from_directory(SNAPSHOTS, name)


# ---------------------------------------------------------------- main
def on_camera_event(ev, snapshot_name: str) -> None:
    report = store.create_camera(
        title=ev.title,
        description=ev.description,
        urgency=ev.urgency,
        track_ids=ev.track_ids,
        location=cfg["camera"].get("location", "Kamera"),
        camera=cfg["camera"].get("name", "Kamera 1"),
        snapshot=snapshot_name,
    )
    log.info("Laporan kamera dibuat: %s (%s)", report["id"], ev.urgency)


def main() -> None:
    global cfg, store, camera
    ap = argparse.ArgumentParser(description="SIPERUNDUNG lokal + kamera AI")
    ap.add_argument("--config", default=str(ROOT / "config.json"))
    ap.add_argument("--source", help="Override sumber kamera: indeks webcam (0), file video, atau URL RTSP")
    ap.add_argument("--no-camera", action="store_true", help="Jalankan portal tanpa kamera")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=5000)
    args = ap.parse_args()

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    if args.source is not None:
        cfg["camera"]["source"] = args.source

    SNAPSHOTS.mkdir(parents=True, exist_ok=True)
    store = ReportStore(DATA / "reports.json")

    if not args.no_camera:
        from camera import CameraWorker

        camera = CameraWorker(cfg["camera"], SNAPSHOTS, on_camera_event)
        camera.start()

    log.info("Buka http://%s:%d  (kode admin di config.json)", args.host, args.port)
    app.run(host=args.host, port=args.port, threaded=True, use_reloader=False)


if __name__ == "__main__":
    main()
