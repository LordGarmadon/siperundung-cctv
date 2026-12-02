"""Uji aturan perilaku dengan data pose sintetis (tanpa kamera).

Jalankan:  .venv\\Scripts\\python tests\\test_behavior.py
"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from behavior import (  # noqa: E402
    L_HIP, L_SHOULDER, L_WRIST, NOSE, R_HIP, R_SHOULDER, R_WRIST, BehaviorAnalyzer, Person,
)

FPS = 30
FRAME = (1280, 720)
H = 200  # tinggi badan dalam piksel


def person(pid, cx, foot_y=600, wrist_x=None, lying=False, nose_dx=None):
    kpts = np.zeros((17, 3))
    if lying:
        box = np.array([cx - H / 2, foot_y - 0.3 * H, cx + H / 2, foot_y])
        y = foot_y - 0.15 * H
        kpts[L_SHOULDER] = kpts[R_SHOULDER] = (cx - 0.3 * H, y, 0.9)
        kpts[L_HIP] = kpts[R_HIP] = (cx + 0.1 * H, y, 0.9)
        kpts[L_WRIST] = kpts[R_WRIST] = (cx - 0.4 * H, y, 0.9)
    else:
        box = np.array([cx - 0.2 * H, foot_y - H, cx + 0.2 * H, foot_y])
        kpts[L_SHOULDER] = (cx - 0.1 * H, foot_y - 0.8 * H, 0.9)
        kpts[R_SHOULDER] = (cx + 0.1 * H, foot_y - 0.8 * H, 0.9)
        kpts[L_HIP] = (cx - 0.08 * H, foot_y - 0.5 * H, 0.9)
        kpts[R_HIP] = (cx + 0.08 * H, foot_y - 0.5 * H, 0.9)
        kpts[L_WRIST] = (cx - 0.15 * H, foot_y - 0.5 * H, 0.9)
        kpts[R_WRIST] = (wrist_x if wrist_x is not None else cx + 0.15 * H, foot_y - 0.6 * H, 0.9)
        if nose_dx is not None:  # 0 = wajah menghadap kamera, +/- = menoleh ke kanan/kiri
            kpts[NOSE] = (cx + nose_dx, foot_y - 0.9 * H, 0.9)
    return Person(id=pid, box=box, kpts=kpts)


def run(frames, seconds, fps=FPS, **cfg):
    """frames(i, t) -> list[Person]; kembalikan semua event."""
    an = BehaviorAnalyzer(cfg, cfg.pop("zones", None))
    events = []
    for i in range(int(seconds * fps)):
        t = i / fps
        events += an.update(t, frames(i, t), FRAME)
    return events


def surrounded(i, t):
    """#1 di tengah; #2 kiri-belakang, #3 kanan-belakang, #4 depan."""
    return [person(1, 600), person(2, 500, foot_y=560), person(3, 700, foot_y=560), person(4, 600, foot_y=680)]


def test_dikepung_tiga_orang_terdeteksi_sekali():
    ev = run(surrounded, 8)
    assert [e.type for e in ev] == ["pengepungan"], ev
    assert ev[0].track_ids[0] == 1 and sorted(ev[0].track_ids[1:]) == [2, 3, 4]
    assert 5.0 <= ev[0].t < 5.1


def test_pengepungan_berulang_setelah_cooldown():
    ev = run(surrounded, 40, fps=5)
    assert [round(e.t) for e in ev if e.type == "pengepungan"] == [5, 35]


DEMO_3_ORANG = {"crowd_min_others": 2, "crowd_min_spread_deg": 150, "crowd_min_facing": 2}


def test_demo_tiga_orang_diapit_dua_orang_yang_menghadapnya():
    def frames(i, t):
        return [person(1, 600, nose_dx=0), person(2, 480, nose_dx=30), person(3, 720, nose_dx=-30)]

    ev = run(frames, 7, **DEMO_3_ORANG)
    assert [(e.type, e.track_ids[0]) for e in ev] == [("pengepungan", 1)], ev


def test_demo_tiga_orang_berjajar_menghadap_kamera_bukan_pengepungan():
    def frames(i, t):
        return [person(1, 600, nose_dx=0), person(2, 480, nose_dx=0), person(3, 720, nose_dx=0)]

    assert run(frames, 7, **DEMO_3_ORANG) == []


def test_duduk_dekat_kamera_setengah_badan_bukan_jatuh():
    """Pinggul tidak terlihat dan kotak terpotong; bentuk kotak berganti sempit/lebar saat bergerak."""

    def frames(i, t):
        width = 950 if (i // 15) % 2 else 500
        kpts = np.zeros((17, 3))
        kpts[L_SHOULDER] = (200, 450, 0.9)
        kpts[R_SHOULDER] = (600, 450, 0.9)
        return [Person(id=1, box=np.array([100, 30, 100 + width, 720]), kpts=kpts)]

    assert run(frames, 10) == []


def test_berdiri_berjajar_bukan_pengepungan():
    def frames(i, t):
        return [person(k, 400 + 60 * k) for k in range(1, 6)]

    assert run(frames, 8) == []


def test_pukulan_berulang_ke_orang_lain():
    def frames(i, t):
        punching = (i // 3) % 2 == 1  # tangan maju-mundur tiap 3 frame
        return [person(1, 400, wrist_x=510 if punching else 430), person(2, 520)]

    ev = run(frames, 2)
    assert [e.type for e in ev] == ["kontak_agresif"], ev
    assert ev[0].track_ids == [1, 2] and ev[0].urgency == "Tinggi"


def test_ayunan_tangan_pelan_tidak_dianggap_pukulan():
    def frames(i, t):
        swing = 10 * np.sin(2 * np.pi * t)  # ayunan ringan saat ngobrol
        return [person(1, 400, wrist_x=430 + swing), person(2, 470)]

    assert run(frames, 5) == []


def test_saling_pukul_satu_laporan():
    def frames(i, t):
        punching = (i // 3) % 2 == 1
        return [person(1, 400, wrist_x=510 if punching else 430), person(2, 560, wrist_x=450 if punching else 590)]

    ev = run(frames, 3)
    assert [e.type for e in ev] == ["kontak_agresif"], ev


def test_tangan_cepat_tanpa_mengenai_orang_lain():
    def frames(i, t):
        punching = (i // 3) % 2 == 1
        return [person(1, 400, wrist_x=510 if punching else 430), person(2, 900)]

    assert run(frames, 3) == []


def test_terjatuh_di_dekat_orang_lain_darurat():
    def frames(i, t):
        return [person(1, 600, lying=t >= 1.0), person(2, 760)]

    ev = run(frames, 3)
    assert [e.type for e in ev] == ["terjatuh"], ev
    assert ev[0].urgency == "Darurat" and ev[0].track_ids == [1, 2]
    assert 1.6 <= ev[0].t < 1.7


def test_terjatuh_sendirian_tinggi():
    def frames(i, t):
        return [person(1, 600, lying=t >= 1.0)]

    ev = run(frames, 3)
    assert [(e.type, e.urgency) for e in ev] == [("terjatuh", "Tinggi")]


def test_berbaring_sejak_awal_bukan_jatuh():
    def frames(i, t):
        return [person(1, 600, lying=True)]

    assert run(frames, 5) == []


def test_zona_rawan_setelah_batas_waktu():
    zone = [{"name": "Belakang Kantin", "polygon": [[0.5, 0], [1, 0], [1, 1], [0.5, 1]]}]

    def frames(i, t):
        return [person(1, 1000), person(2, 200)]  # #1 di zona, #2 di luar

    ev = run(frames, 65, fps=5, zones=zone, loiter_seconds=60)
    assert [(e.type, e.track_ids) for e in ev] == [("zona_rawan", [1])], ev

    assert run(frames, 30, fps=5, zones=zone, loiter_seconds=60) == []


if __name__ == "__main__":
    tests = [(n, f) for n, f in globals().items() if n.startswith("test_")]
    failed = 0
    for name, fn in tests:
        try:
            fn()
            print(f"OK    {name}")
        except AssertionError as e:
            failed += 1
            print(f"GAGAL {name}: {e}")
    print(f"\n{len(tests) - failed}/{len(tests)} lulus")
    sys.exit(1 if failed else 0)
