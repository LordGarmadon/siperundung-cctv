"""Penyimpanan laporan di file JSON (pengganti localStorage versi GitHub Pages)."""

from __future__ import annotations

import json
import random
import threading
from datetime import datetime
from pathlib import Path

# Data contoh dari versi asli SIPERUNDUNG
DEFAULT_REPORTS = [
    {
        "id": "REP-2026-X89A",
        "isAnonymous": False,
        "reporterName": "Rian Perkasa",
        "reporterClass": "XI IPA 1",
        "bullyingType": "Fisik",
        "urgencyLevel": "Tinggi",
        "incidentDate": "2026-03-01",
        "incidentTime": "10:30",
        "location": "Kantin Sekolah",
        "perpetratorInfo": "Doni (XII IPS 3) dan 2 temannya",
        "chronology": "Saat mau membeli makan di kantin, saya ditarik ke belakang kantin lalu diancam dan dimintai uang saku secara paksa. Jika tidak memberi, tas saya ditarik.",
        "proofFile": "bukti_pemaksaan.jpg",
        "status": "Diproses",
        "createdAt": "2026-03-01 11:00",
        "adminFeedback": "Tim BK telah memanggil saksi penjaga kantin dan sedang mengumpulkan rekaman CCTV.",
        "appendedInfo": "",
    },
    {
        "id": "REP-2026-B44C",
        "isAnonymous": True,
        "reporterName": "Anonim (Rahasia)",
        "reporterClass": "-",
        "bullyingType": "Cyberbullying",
        "urgencyLevel": "Sedang",
        "incidentDate": "2026-03-02",
        "incidentTime": "19:00",
        "location": "Dunia Maya / Online (Sosmed)",
        "perpetratorInfo": "Akun IG kloningan @siswa_fake_123",
        "chronology": "Membuat grup WhatsApp tanpa izin dan menyebarkan foto-foto editan editan yang menghina teman kelas kami di grup angkatan.",
        "proofFile": "screenshot_chat.png",
        "status": "Diterima",
        "createdAt": "2026-03-02 20:15",
        "adminFeedback": "Laporan baru diterima dan sedang dijadwalkan verifikasi akun.",
        "appendedInfo": "",
    },
    {
        "id": "REP-2026-M77Z",
        "isAnonymous": False,
        "reporterName": "Siti Rahma",
        "reporterClass": "X IPS 2",
        "bullyingType": "Sosial/Relasional",
        "urgencyLevel": "Sedang",
        "incidentDate": "2026-02-25",
        "incidentTime": "12:00",
        "location": "Ruang Kelas",
        "perpetratorInfo": "Kelompok mading kelas",
        "chronology": "Menyebarkan rumor tidak benar dan mengajak seluruh anak perempuan di kelas untuk tidak mengobrol dengan saya selama 2 minggu.",
        "proofFile": "Tidak ada",
        "status": "Selesai",
        "createdAt": "2026-02-25 14:00",
        "adminFeedback": "Telah dilakukan konseling kelompok dan mediasi wali kelas. Pihak-pihak terkait sudah saling meminta maaf.",
        "appendedInfo": "Situasi kelas sudah kondusif kembali. Terima kasih Ibu BK.",
    },
]

STATUSES = {"Diterima", "Diproses", "Mediasi", "Selesai"}
URGENCIES = {"Sedang", "Tinggi", "Darurat"}
# Kolom yang boleh diisi siswa lewat formulir
STUDENT_FIELDS = (
    "reporterName", "reporterClass", "bullyingType", "urgencyLevel", "incidentDate",
    "incidentTime", "location", "perpetratorInfo", "chronology", "proofFile",
)
MAX_LEN = 5000
TICKET_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


class ReportStore:
    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        if path.exists():
            self._reports = json.loads(path.read_text(encoding="utf-8"))
        else:
            self._reports = [dict(r) for r in DEFAULT_REPORTS]
            self._save()

    def _save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._reports, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    def _new_id(self, prefix: str) -> str:
        existing = {r["id"] for r in self._reports}
        while True:
            code = f"{prefix}-{datetime.now().year}-" + "".join(random.choices(TICKET_CHARS, k=4))
            if code not in existing:
                return code

    def _find(self, report_id: str) -> dict | None:
        return next((r for r in self._reports if r["id"] == report_id), None)

    def list(self) -> list[dict]:
        with self._lock:
            return [dict(r) for r in self._reports]

    def create_student(self, data: dict) -> dict:
        report = {k: str(data.get(k, ""))[:MAX_LEN] for k in STUDENT_FIELDS}
        anon = bool(data.get("isAnonymous"))
        if anon:
            report["reporterName"], report["reporterClass"] = "Anonim (Rahasia)", "-"
        if report["urgencyLevel"] not in URGENCIES:
            report["urgencyLevel"] = "Sedang"
        report.update(
            isAnonymous=anon,
            source="siswa",
            status="Diterima",
            createdAt=_now(),
            adminFeedback="Laporan baru diterima oleh sistem dan sedang menunggu tinjauan awal Guru BK.",
            appendedInfo="",
        )
        with self._lock:
            report["id"] = self._new_id("REP")
            self._reports.insert(0, report)
            self._save()
        return dict(report)

    def create_camera(self, *, title: str, description: str, urgency: str, track_ids: list[int],
                      location: str, camera: str, snapshot: str) -> dict:
        now = datetime.now()
        report = {
            "isAnonymous": False,
            "reporterName": "Sistem Kamera AI",
            "reporterClass": camera,
            "bullyingType": "Terdeteksi Kamera",
            "urgencyLevel": urgency if urgency in URGENCIES else "Sedang",
            "incidentDate": now.strftime("%Y-%m-%d"),
            "incidentTime": now.strftime("%H:%M"),
            "location": location,
            "perpetratorInfo": (
                f"Orang terdeteksi: #{', #'.join(map(str, track_ids))} (nomor track kamera, bukan identitas). "
                "Identitas perlu diverifikasi dari rekaman/foto."
            ),
            "chronology": f"{title}.\n{description}\n\nCatatan: deteksi otomatis AI, wajib diverifikasi petugas sebelum ditindaklanjuti.",
            "proofFile": snapshot,
            "snapshot": snapshot,
            "source": "kamera",
            "status": "Diterima",
            "createdAt": now.strftime("%Y-%m-%d %H:%M:%S"),
            "adminFeedback": "Peringatan otomatis dari kamera. Menunggu verifikasi petugas.",
            "appendedInfo": "",
        }
        with self._lock:
            report["id"] = self._new_id("CAM")
            self._reports.insert(0, report)
            self._save()
        return dict(report)

    def update_admin(self, report_id: str, status: str, feedback: str) -> dict | None:
        if status not in STATUSES:
            raise ValueError("Status tidak valid")
        with self._lock:
            report = self._find(report_id)
            if report is None:
                return None
            report["status"] = status
            report["adminFeedback"] = str(feedback)[:MAX_LEN]
            self._save()
            return dict(report)

    def append_info(self, report_id: str, text: str) -> dict | None:
        text = str(text).strip()[:MAX_LEN]
        if not text:
            raise ValueError("Keterangan kosong")
        with self._lock:
            report = self._find(report_id)
            if report is None:
                return None
            line = f"[Update Siswa {datetime.now():%d/%m/%Y}]: {text}"
            report["appendedInfo"] = (report["appendedInfo"] + "\n" if report.get("appendedInfo") else "") + line
            self._save()
            return dict(report)
