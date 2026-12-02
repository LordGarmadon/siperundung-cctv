# SIPERUNDUNG lokal + Kamera AI

Salinan lokal portal [SIPERUNDUNG](https://siperundung.github.io/siperundung/) yang disambungkan ke
server Python dan pemantauan kamera berbasis YOLO pose + OpenCV. Repo GitHub aslinya tidak diubah.

## Cara menjalankan

```bat
run.bat                          :: webcam (source di config.json, default 0)
run.bat --source samples\people.mp4   :: video contoh
run.bat --source rtsp://user:pass@192.168.1.10/stream   :: kamera CCTV/IP
run.bat --no-camera              :: portal saja, tanpa kamera
run.bat --config config_demo.json    :: demo webcam untuk 3 orang
```

Buka http://127.0.0.1:5000. Klik **Dashboard Admin**, lalu masukkan kode dari `config.json` (`admin_code`, default `1234`).

`config_demo.json` sama dengan pengaturan normal, kecuali aturan pengepungan yang dibuat untuk 3 orang: satu orang diapit dua orang di kiri-kanannya yang **menoleh ke arahnya** selama 5 detik. Tiga orang yang berdiri berjajar menghadap kamera tidak dianggap mengepung. Zona uji ada di seperempat kanan layar (30 detik).

## Yang dideteksi

| Aturan | Pola | Urgensi |
|---|---|---|
| Pengepungan | Satu orang dikelilingi ≥ 3 orang dari berbagai arah selama ≥ 5 detik | Sedang |
| Kontak agresif | Pergelangan tangan bergerak sangat cepat dan mengenai badan orang lain ≥ 2 kali dalam 1,5 detik (memukul/mendorong) | Tinggi |
| Terjatuh | Badan tiba-tiba berubah dari tegak ke rebah. Jika ada orang lain di dekatnya, urgensinya Darurat | Tinggi / Darurat |
| Zona rawan | Berada di zona yang ditentukan (misalnya toilet atau belakang kantin) lebih dari 60 detik | Sedang |

Setiap kejadian otomatis:
- menyimpan cuplikan foto ke `data/snapshots/`,
- membuat laporan `CAM-2026-XXXX` di Dashboard Admin,
- memunculkan notifikasi di dashboard.

Laporan siswa dan laporan kamera tersimpan di `data/reports.json`.

**Keterbatasan:** AI tidak bisa membaca niat. Bercanda, olahraga, atau bermain dorong-dorongan juga bisa memicu peringatan, dan perundungan verbal atau sosial tidak terlihat oleh kamera. Semua peringatan wajib diverifikasi petugas. Sistem tidak memakai pengenalan wajah; nomor `#id` hanyalah nomor pelacakan sementara.

## Pengaturan (`config.json`)

- `camera.source`: `0` untuk webcam, path file video, atau URL RTSP.
- `camera.location` / `camera.name`: muncul di laporan.
- `camera.model`: `yolo11n-pose.pt` (cepat) atau `yolo11s-pose.pt` / `yolo11m-pose.pt` (lebih akurat, lebih berat).
- `camera.rules`: ambang setiap aturan. Jarak dan kecepatan diukur dalam satuan tinggi badan, jadi tidak bergantung pada jarak orang ke kamera.
- `camera.zones`: zona rawan dengan koordinat 0–1 relatif terhadap frame, contoh:
  ```json
  "zones": [{"name": "Belakang Kantin", "polygon": [[0.6, 0.4], [1.0, 0.4], [1.0, 1.0], [0.6, 1.0]]}]
  ```

## Instalasi di PC lain

Cara termudah: klik dua kali `setup.bat`. Script ini memasang Python 3.12 jika belum ada (tanpa hak admin), membuat `.venv`, lalu memasang PyTorch (versi GPU jika ada NVIDIA, versi CPU jika tidak), dependensi, model YOLO, dan video contoh, kemudian menjalankan tes. Laptop harus tersambung internet.

Dengan Claude Code: buka Claude Code di folder proyek ini, lalu ketik `/setup-project-cctv`. Claude akan memasang semuanya (termasuk Python jika belum ada, setelah meminta izin) dan memberikan petunjuk penggunaan. Isi perintahnya ada di `.claude/commands/setup-project-cctv.md`.

Instalasi manual:

```bat
python -m venv .venv
.venv\Scripts\python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu124
.venv\Scripts\python -m pip install -r requirements.txt
```

Tanpa GPU NVIDIA, instal `torch` biasa (CPU). Sistem tetap jalan, tetapi FPS-nya lebih rendah.

File model `yolo11n-pose.pt` tidak ikut di repo; Ultralytics mengunduhnya otomatis saat pertama dijalankan.
Video contoh juga tidak ikut di repo. Unduh dengan:

```bat
mkdir samples
curl -L -o samples\people.mp4 https://github.com/intel-iot-devkit/sample-videos/raw/master/people-detection.mp4
```

## Uji aturan deteksi

```bat
.venv\Scripts\python tests\test_behavior.py
```

## Struktur

- `app.py`: server Flask (API laporan, stream video MJPEG, cuplikan foto).
- `camera.py`: thread kamera, YOLO pose + ByteTrack, dan anotasi video.
- `behavior.py`: aturan perilaku (tidak bergantung pada kamera, bisa diuji terpisah).
- `store.py`: penyimpanan laporan JSON.
- `web/index.html`: portal SIPERUNDUNG, disambungkan ke API dan ditambah panel kamera.
