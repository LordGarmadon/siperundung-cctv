"""Aturan perilaku mencurigakan dari hasil pose tracking.

Modul ini tidak bergantung pada kamera atau YOLO: masukannya daftar `Person`
(id track, kotak, keypoint COCO-17) per frame, keluarannya daftar `Event`.
Ukuran jarak dan kecepatan dinormalisasi dengan ukuran tubuh orang tersebut,
jadi aturan tetap berlaku untuk orang yang dekat maupun jauh dari kamera.

AI tidak bisa membaca niat. Setiap Event adalah pola yang SERING menyertai
perundungan dan wajib diverifikasi manusia (Guru BK / petugas).
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field

import numpy as np

# Indeks keypoint COCO-17 (format YOLO pose)
NOSE = 0
L_SHOULDER, R_SHOULDER = 5, 6
L_WRIST, R_WRIST = 9, 10
L_HIP, R_HIP = 11, 12

DEFAULTS = {
    "keypoint_conf": 0.4,
    # Pengepungan: >= crowd_min_others orang dalam radius crowd_radius (x ukuran tubuh),
    # tersebar mengelilingi target minimal crowd_min_spread_deg derajat, selama crowd_seconds.
    # Spread > 180 berarti target benar-benar dikelilingi (bukan sekadar berdiri berjajar).
    "crowd_radius": 1.0,
    "crowd_min_others": 3,
    "crowd_min_spread_deg": 200,
    "crowd_seconds": 5.0,
    # Minimal sekian pengepung yang wajahnya menghadap ke target. Mencegah orang yang berdiri
    # berjajar menghadap kamera dianggap mengepung. 0 = tidak dicek.
    "crowd_min_facing": 0,
    # Kontak agresif: pergelangan tangan bergerak > strike_speed (ukuran tubuh/detik,
    # relatif terhadap badan sendiri) dan masuk ke kotak orang lain, strike_hits kali
    # dalam strike_window detik.
    "strike_speed": 2.5,
    "strike_reach": 0.1,
    "strike_hits": 2,
    "strike_window": 1.5,
    # Terjatuh: badan berubah dari tegak (< upright_angle) ke rebah (> fall_angle)
    # dalam fall_window detik dan tetap rebah selama fall_hold detik.
    "upright_angle": 30,
    "fall_angle": 60,
    "fall_window": 1.2,
    "fall_hold": 0.6,
    "fall_nearby_radius": 1.5,
    # Zona rawan: berada di dalam zona lebih dari loiter_seconds detik.
    "loiter_seconds": 60,
    # Jeda minimal (detik) sebelum kejadian yang sama boleh dilaporkan lagi.
    "cooldown": 30,
    # Track yang tidak terlihat selama ini (detik) dibuang.
    "track_timeout": 2.0,
}


@dataclass
class Person:
    id: int
    box: np.ndarray  # x1, y1, x2, y2 (piksel)
    kpts: np.ndarray | None = None  # (17, 3): x, y, confidence

    @property
    def scale(self) -> float:
        """Ukuran tubuh: tinggi saat berdiri, lebar saat rebah."""
        w = self.box[2] - self.box[0]
        h = self.box[3] - self.box[1]
        return float(max(w, h, 1.0))

    @property
    def center(self) -> np.ndarray:
        return np.array([(self.box[0] + self.box[2]) / 2, (self.box[1] + self.box[3]) / 2])

    @property
    def foot(self) -> np.ndarray:
        return np.array([(self.box[0] + self.box[2]) / 2, self.box[3]])


@dataclass
class Event:
    type: str  # pengepungan | kontak_agresif | terjatuh | zona_rawan
    title: str
    description: str
    urgency: str  # Sedang | Tinggi | Darurat
    track_ids: list[int]
    t: float


@dataclass
class _Track:
    last_t: float
    torso: np.ndarray | None = None
    wrists: dict[int, np.ndarray] = field(default_factory=dict)
    crowd_since: float | None = None
    upright_t: float | None = None
    fallen_since: float | None = None
    zone_since: dict[str, float] = field(default_factory=dict)


def _point_in_polygon(pt: np.ndarray, poly: np.ndarray) -> bool:
    x, y = pt
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _angular_coverage(angles: list[float]) -> float:
    """Sudut (derajat) yang dicakup sekumpulan arah: 360 dikurangi celah terbesar."""
    if len(angles) < 2:
        return 0.0
    a = sorted(angles)
    gaps = [a[i + 1] - a[i] for i in range(len(a) - 1)]
    gaps.append(360.0 - a[-1] + a[0])
    return 360.0 - max(gaps)


class BehaviorAnalyzer:
    def __init__(self, cfg: dict | None = None, zones: list[dict] | None = None):
        self.cfg = {**DEFAULTS, **(cfg or {})}
        # zona: {"name": str, "polygon": [[x, y], ...]} dengan koordinat 0..1 relatif frame
        self.zones = [
            {"name": z["name"], "polygon": np.asarray(z["polygon"], dtype=float)} for z in (zones or [])
        ]
        self.tracks: dict[int, _Track] = {}
        self.strikes: dict[tuple[int, int], deque] = {}
        self.cooldowns: dict[tuple, float] = {}
        # Label per id track pada frame terakhir, untuk anotasi video
        self.flags: dict[int, set[str]] = {}

    # ------------------------------------------------------------------ helpers
    def _kp(self, p: Person, idx: int) -> np.ndarray | None:
        if p.kpts is None or p.kpts[idx, 2] < self.cfg["keypoint_conf"]:
            return None
        return p.kpts[idx, :2]

    def _torso(self, p: Person) -> np.ndarray:
        pts = [k for k in (self._kp(p, i) for i in (L_SHOULDER, R_SHOULDER, L_HIP, R_HIP)) if k is not None]
        return np.mean(pts, axis=0) if pts else p.center

    def _torso_angle(self, p: Person) -> float | None:
        """Sudut badan terhadap garis vertikal (0 = tegak, 90 = rebah).

        None jika bahu atau pinggul tidak terlihat (misalnya duduk dekat kamera,
        badan bawah tertutup meja): posisi badan tidak bisa dinilai, jadi tidak
        boleh ditebak dari bentuk kotak.
        """
        ls, rs, lh, rh = (self._kp(p, i) for i in (L_SHOULDER, R_SHOULDER, L_HIP, R_HIP))
        shoulders = [k for k in (ls, rs) if k is not None]
        hips = [k for k in (lh, rh) if k is not None]
        if not (shoulders and hips):
            return None
        v = np.mean(hips, axis=0) - np.mean(shoulders, axis=0)
        return math.degrees(math.atan2(abs(v[0]), abs(v[1]) + 1e-6))

    def _faces(self, q: Person, target_x: float) -> bool:
        """Apakah q menghadap ke arah target_x (dilihat dari posisi hidung terhadap bahu).

        Wajah menghadap kamera: hidung di tengah bahu -> tidak menghadap target.
        Hidung atau bahu tidak terlihat (membelakangi kamera): tidak bisa dinilai,
        dianggap menghadap supaya pengepung yang membelakangi kamera tetap terhitung.
        """
        nose, ls, rs = self._kp(q, NOSE), self._kp(q, L_SHOULDER), self._kp(q, R_SHOULDER)
        if nose is None or ls is None or rs is None:
            return True
        offset = nose[0] - (ls[0] + rs[0]) / 2
        return offset * np.sign(target_x - q.center[0]) > 0.05 * q.scale

    def _emit(self, key: tuple, t: float, event: Event, out: list[Event]) -> None:
        last = self.cooldowns.get(key)
        if last is not None and t - last < self.cfg["cooldown"]:
            return
        self.cooldowns[key] = t
        out.append(event)

    # ------------------------------------------------------------------ main
    def update(self, t: float, persons: list[Person], frame_wh: tuple[int, int]) -> list[Event]:
        c = self.cfg
        events: list[Event] = []
        self.flags = {p.id: set() for p in persons}

        for p in persons:
            if p.id not in self.tracks:
                self.tracks[p.id] = _Track(last_t=t)

        self._check_crowd(t, persons, events)
        self._check_strikes(t, persons, events)
        self._check_falls(t, persons, events)
        self._check_zones(t, persons, frame_wh, events)

        # Simpan posisi badan & pergelangan untuk perhitungan kecepatan frame berikutnya
        for p in persons:
            tr = self.tracks[p.id]
            tr.last_t = t
            tr.torso = self._torso(p)
            tr.wrists = {i: k for i in (L_WRIST, R_WRIST) if (k := self._kp(p, i)) is not None}

        for tid in [tid for tid, tr in self.tracks.items() if t - tr.last_t > c["track_timeout"]]:
            del self.tracks[tid]
        for pair in [k for k, dq in self.strikes.items() if not dq or t - dq[-1] > c["strike_window"]]:
            del self.strikes[pair]
        for key in [k for k, last in self.cooldowns.items() if t - last > c["cooldown"]]:
            del self.cooldowns[key]
        return events

    def _check_crowd(self, t: float, persons: list[Person], events: list[Event]) -> None:
        c = self.cfg
        by_id = {p.id: p for p in persons}
        for p in persons:
            tr = self.tracks[p.id]
            pc = p.center
            neighbors, angles = [], []
            for q in persons:
                if q.id == p.id:
                    continue
                d = q.center - pc
                if np.hypot(*d) < c["crowd_radius"] * (p.scale + q.scale) / 2:
                    neighbors.append(q.id)
                    angles.append(math.degrees(math.atan2(d[1], d[0])) % 360)
            surrounded = (
                len(neighbors) >= c["crowd_min_others"]
                and _angular_coverage(angles) >= c["crowd_min_spread_deg"]
                and sum(self._faces(by_id[q], pc[0]) for q in neighbors) >= c["crowd_min_facing"]
            )
            if not surrounded:
                tr.crowd_since = None
                continue
            if tr.crowd_since is None:
                tr.crowd_since = t
            duration = t - tr.crowd_since
            if duration < c["crowd_seconds"]:
                continue
            self.flags[p.id].add("dikepung")
            for q in neighbors:
                self.flags[q].add("mengepung")
            self._emit(
                ("pengepungan", frozenset([p.id, *neighbors])),  # satu laporan per kelompok
                t,
                Event(
                    type="pengepungan",
                    title="Siswa dikelilingi beberapa orang",
                    description=(
                        f"Orang #{p.id} dikelilingi {len(neighbors)} orang "
                        f"(#{', #'.join(map(str, neighbors))}) selama {duration:.0f} detik."
                    ),
                    urgency="Sedang",
                    track_ids=[p.id, *neighbors],
                    t=t,
                ),
                events,
            )

    def _check_strikes(self, t: float, persons: list[Person], events: list[Event]) -> None:
        c = self.cfg
        for p in persons:
            tr = self.tracks[p.id]
            dt = t - tr.last_t
            if tr.torso is None or not tr.wrists or not (0 < dt <= 0.5):
                continue
            torso = self._torso(p)
            for idx, prev in tr.wrists.items():
                w = self._kp(p, idx)
                if w is None:
                    continue
                rel_now, rel_prev = w - torso, prev - tr.torso
                speed = np.hypot(*(rel_now - rel_prev)) / p.scale / dt
                if speed < c["strike_speed"]:
                    continue
                for q in persons:
                    if q.id == p.id:
                        continue
                    m = c["strike_reach"] * q.scale
                    x1, y1, x2, y2 = q.box
                    if not (x1 - m <= w[0] <= x2 + m and y1 - m <= w[1] <= y2 + m):
                        continue
                    dq = self.strikes.setdefault((p.id, q.id), deque())
                    if dq and dq[-1] == t:
                        continue  # satu pukulan per pasangan per frame
                    dq.append(t)
                    while dq and t - dq[0] > c["strike_window"]:
                        dq.popleft()
                    if len(dq) < c["strike_hits"]:
                        continue
                    self.flags[p.id].add("agresif")
                    self.flags[q.id].add("korban?")
                    self._emit(
                        ("kontak_agresif", frozenset((p.id, q.id))),  # saling pukul = satu kejadian
                        t,
                        Event(
                            type="kontak_agresif",
                            title="Gerakan tangan agresif ke orang lain",
                            description=(
                                f"Orang #{p.id} melakukan {len(dq)} gerakan tangan cepat yang mengenai area "
                                f"tubuh orang #{q.id} dalam {c['strike_window']:.1f} detik "
                                f"(kecepatan {speed:.1f} x tinggi badan/detik). Kemungkinan memukul atau mendorong."
                            ),
                            urgency="Tinggi",
                            track_ids=[p.id, q.id],
                            t=t,
                        ),
                        events,
                    )

    def _check_falls(self, t: float, persons: list[Person], events: list[Event]) -> None:
        c = self.cfg
        for p in persons:
            tr = self.tracks[p.id]
            angle = self._torso_angle(p)
            if angle is None:
                continue
            if angle <= c["upright_angle"]:
                tr.upright_t = t
                tr.fallen_since = None
                continue
            if angle < c["fall_angle"]:
                continue
            if tr.fallen_since is None:
                if tr.upright_t is None or t - tr.upright_t > c["fall_window"]:
                    continue  # sudah rebah sejak awal (duduk/berbaring), bukan jatuh
                tr.fallen_since = t
            if t - tr.fallen_since < c["fall_hold"]:
                continue
            self.flags[p.id].add("jatuh")
            nearby = [
                q.id
                for q in persons
                if q.id != p.id
                and np.hypot(*(q.center - p.center)) < c["fall_nearby_radius"] * (p.scale + q.scale) / 2
            ]
            desc = f"Orang #{p.id} tiba-tiba terjatuh/rebah."
            if nearby:
                desc += f" Ada orang lain di dekatnya (#{', #'.join(map(str, nearby))}): kemungkinan didorong atau dipukul."
            self._emit(
                ("terjatuh", p.id),
                t,
                Event(
                    type="terjatuh",
                    title="Siswa terjatuh" + (" di dekat orang lain" if nearby else ""),
                    description=desc,
                    urgency="Darurat" if nearby else "Tinggi",
                    track_ids=[p.id, *nearby],
                    t=t,
                ),
                events,
            )

    def _check_zones(self, t: float, persons: list[Person], frame_wh: tuple[int, int], events: list[Event]) -> None:
        if not self.zones:
            return
        c = self.cfg
        size = np.asarray(frame_wh, dtype=float)
        occupants: dict[str, list[int]] = {z["name"]: [] for z in self.zones}
        for p in persons:
            tr = self.tracks[p.id]
            foot = p.foot / size
            for z in self.zones:
                name = z["name"]
                if _point_in_polygon(foot, z["polygon"]):
                    tr.zone_since.setdefault(name, t)
                    occupants[name].append(p.id)
                else:
                    tr.zone_since.pop(name, None)
        for p in persons:
            for name, since in self.tracks[p.id].zone_since.items():
                duration = t - since
                if duration < c["loiter_seconds"]:
                    continue
                self.flags[p.id].add("zona")
                others = [i for i in occupants[name] if i != p.id]
                desc = f"Orang #{p.id} berada di zona rawan '{name}' selama {duration / 60:.1f} menit."
                if others:
                    desc += f" Bersama {len(others)} orang lain (#{', #'.join(map(str, others))})."
                self._emit(
                    ("zona_rawan", p.id, name),
                    t,
                    Event(
                        type="zona_rawan",
                        title=f"Berlama-lama di zona rawan: {name}",
                        description=desc,
                        urgency="Sedang",
                        track_ids=[p.id, *others],
                        t=t,
                    ),
                    events,
                )
