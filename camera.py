"""Thread kamera: baca frame, YOLO pose + ByteTrack, analisis perilaku, stream MJPEG."""

from __future__ import annotations

import logging
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Callable

import cv2
import numpy as np

from behavior import BehaviorAnalyzer, Event, Person

log = logging.getLogger("camera")

SKELETON = [
    (5, 6), (5, 7), (7, 9), (6, 8), (8, 10), (5, 11), (6, 12),
    (11, 12), (11, 13), (13, 15), (12, 14), (14, 16),
]
FLAG_COLORS = {  # BGR
    "agresif": (0, 0, 255),
    "jatuh": (0, 0, 255),
    "korban?": (0, 140, 255),
    "dikepung": (0, 140, 255),
    "mengepung": (0, 200, 255),
    "zona": (255, 0, 255),
}
NORMAL_COLOR = (80, 200, 80)


def _parse_source(src):
    """'0' / 0 -> indeks webcam, selain itu path file atau URL RTSP/HTTP."""
    if isinstance(src, int):
        return src
    return int(src) if str(src).isdigit() else str(src)


class CameraWorker(threading.Thread):
    def __init__(self, cfg: dict, snapshot_dir: Path, on_event: Callable[[Event, str], None]):
        super().__init__(daemon=True, name="camera")
        self.cfg = cfg
        self.source = _parse_source(cfg["source"])
        self.is_file = isinstance(self.source, str) and Path(self.source).is_file()
        self.snapshot_dir = snapshot_dir
        self.on_event = on_event
        self.analyzer = BehaviorAnalyzer(cfg.get("rules"), cfg.get("zones"))
        self._stop_evt = threading.Event()
        self.paused = False
        self._frame_cond = threading.Condition()
        self._jpeg: bytes | None = None
        self._frame_no = 0
        self.status = {
            "online": False,
            "source": str(cfg["source"]),
            "location": cfg.get("location", ""),
            "model": cfg.get("model", ""),
            "device": "",
            "fps": 0.0,
            "persons": 0,
            "events": 0,
            "paused": False,
            "error": "",
        }

    # ------------------------------------------------------------------ public
    def stop(self) -> None:
        self._stop_evt.set()

    def set_paused(self, paused: bool) -> None:
        self.paused = paused
        self.status["paused"] = paused

    def frames(self):
        """Generator JPEG terbaru untuk stream MJPEG; menunggu frame baru."""
        last = -1
        while not self._stop_evt.is_set():
            with self._frame_cond:
                self._frame_cond.wait_for(lambda: self._frame_no != last or self._stop_evt.is_set(), timeout=2.0)
                jpeg, last = self._jpeg, self._frame_no
            if jpeg is not None:
                yield jpeg

    # ------------------------------------------------------------------ thread
    def run(self) -> None:
        try:
            import torch
            from ultralytics import YOLO

            device = 0 if torch.cuda.is_available() else "cpu"
            self.status["device"] = torch.cuda.get_device_name(0) if device == 0 else "CPU"
            model = YOLO(self.cfg.get("model", "yolo11n-pose.pt"))
        except Exception as e:  # model gagal dimuat: tampilkan di dashboard
            log.exception("Gagal memuat model")
            self.status["error"] = f"Gagal memuat model: {e}"
            return

        while not self._stop_evt.is_set():
            cap = self._open()
            if cap is None:
                time.sleep(3)
                continue
            self._loop(cap, model, device)
            cap.release()
            self.status["online"] = False

    def _open(self):
        if isinstance(self.source, int):
            cap = cv2.VideoCapture(self.source, cv2.CAP_DSHOW)
        else:
            cap = cv2.VideoCapture(self.source)
        if not cap.isOpened():
            self.status.update(online=False, error=f"Kamera/sumber '{self.source}' tidak bisa dibuka")
            log.warning(self.status["error"])
            return None
        w, h = self.cfg.get("width"), self.cfg.get("height")
        if isinstance(self.source, int) and w and h:
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h)
        self.status.update(online=True, error="")
        return cap

    def _loop(self, cap, model, device) -> None:
        file_fps = cap.get(cv2.CAP_PROP_FPS) or 25.0
        persist = False  # frame pertama: reset tracker
        fps_t0, fps_n = time.monotonic(), 0
        while not self._stop_evt.is_set():
            if self.paused:
                time.sleep(0.2)
                continue
            loop_t0 = time.monotonic()
            ok, frame = cap.read()
            if not ok:
                if self.is_file:  # video demo: ulang dari awal dengan tracker & analisis baru
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    self.analyzer = BehaviorAnalyzer(self.cfg.get("rules"), self.cfg.get("zones"))
                    persist = False
                    continue
                self.status["error"] = "Frame kamera terputus, mencoba menyambung ulang..."
                return

            # Waktu kejadian: jam video untuk file (deterministik), jam sistem untuk kamera live
            t = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000.0 if self.is_file else loop_t0

            result = model.track(
                frame,
                persist=persist,
                tracker=self.cfg.get("tracker", "bytetrack.yaml"),
                classes=[0],
                conf=self.cfg.get("detect_conf", 0.4),
                imgsz=self.cfg.get("imgsz", 640),
                quantize=16 if device == 0 else None,
                device=device,
                verbose=False,
            )[0]
            persist = True
            persons = self._persons(result)
            h, w = frame.shape[:2]
            events = self.analyzer.update(t, persons, (w, h))

            annotated = self._draw(frame, persons)
            for ev in events:
                self._handle_event(ev, annotated)

            ok, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 80])
            if ok:
                with self._frame_cond:
                    self._jpeg = buf.tobytes()
                    self._frame_no += 1
                    self._frame_cond.notify_all()

            fps_n += 1
            now = time.monotonic()
            if now - fps_t0 >= 1.0:
                self.status["fps"] = round(fps_n / (now - fps_t0), 1)
                fps_t0, fps_n = now, 0
            self.status["persons"] = len(persons)

            if self.is_file:  # putar video sesuai kecepatan aslinya
                delay = 1.0 / file_fps - (time.monotonic() - loop_t0)
                if delay > 0:
                    time.sleep(delay)

    @staticmethod
    def _persons(result) -> list[Person]:
        boxes = result.boxes
        if boxes is None or boxes.id is None:
            return []
        xyxy = boxes.xyxy.cpu().numpy()
        ids = boxes.id.int().cpu().tolist()
        kpts = result.keypoints.data.cpu().numpy() if result.keypoints is not None else None
        return [
            Person(id=tid, box=xyxy[i], kpts=kpts[i] if kpts is not None else None)
            for i, tid in enumerate(ids)
        ]

    def _handle_event(self, ev: Event, annotated: np.ndarray) -> None:
        self.status["events"] += 1
        img = annotated.copy()
        cv2.rectangle(img, (0, 0), (img.shape[1], 34), (0, 0, 180), -1)
        cv2.putText(img, f"{ev.title} | {datetime.now():%Y-%m-%d %H:%M:%S}", (8, 23),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2, cv2.LINE_AA)
        name = f"{datetime.now():%Y%m%d_%H%M%S}_{ev.type}_{'-'.join(map(str, ev.track_ids))}.jpg"
        cv2.imwrite(str(self.snapshot_dir / name), img)
        log.info("Kejadian: %s - %s", ev.title, ev.description)
        try:
            self.on_event(ev, name)
        except Exception:
            log.exception("Gagal menyimpan laporan kejadian kamera")

    def _draw(self, frame: np.ndarray, persons: list[Person]) -> np.ndarray:
        img = frame.copy()
        h, w = img.shape[:2]
        for z in self.analyzer.zones:
            pts = (z["polygon"] * [w, h]).astype(np.int32)
            cv2.polylines(img, [pts], True, (255, 0, 255), 2)
            cv2.putText(img, z["name"], tuple(pts[0]), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 0, 255), 1, cv2.LINE_AA)

        kp_conf = self.analyzer.cfg["keypoint_conf"]
        for p in persons:
            flags = self.analyzer.flags.get(p.id, set())
            color = next((FLAG_COLORS[f] for f in FLAG_COLORS if f in flags), NORMAL_COLOR)
            x1, y1, x2, y2 = p.box.astype(int)
            cv2.rectangle(img, (x1, y1), (x2, y2), color, 3 if flags else 2)
            label = f"#{p.id}" + (" " + ",".join(sorted(flags)) if flags else "")
            cv2.putText(img, label, (x1, max(y1 - 6, 12)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2, cv2.LINE_AA)
            if p.kpts is not None:
                for a, b in SKELETON:
                    if p.kpts[a, 2] >= kp_conf and p.kpts[b, 2] >= kp_conf:
                        cv2.line(img, tuple(p.kpts[a, :2].astype(int)), tuple(p.kpts[b, :2].astype(int)),
                                 color, 2, cv2.LINE_AA)

        cv2.putText(img, f"{self.status['fps']:.0f} FPS | {len(persons)} orang | AI = alat bantu, wajib verifikasi",
                    (8, h - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 2, cv2.LINE_AA)
        return img
