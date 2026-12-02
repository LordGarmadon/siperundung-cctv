---
description: Pasang dan siapkan SIPERUNDUNG CCTV (Python, PyTorch, YOLO, OpenCV, Flask) di perangkat ini, lalu beri petunjuk penggunaan
---

Kamu sedang menyiapkan proyek **SIPERUNDUNG CCTV** di perangkat baru. Proyek ini terdiri dari portal pengaduan perundungan dan pemantauan kamera AI (YOLO11-pose + OpenCV + Flask). Folder proyek adalah folder kerja saat ini. Baca `README.md` untuk konteks. Gunakan Bahasa Indonesia saat berbicara dengan pengguna.

Ikuti langkah ini secara berurutan. Laporkan hasil setiap langkah secara singkat.

1. **Cek sistem operasi.** `setup.bat` dan `run.bat` hanya untuk Windows. Jika perangkat ini Mac atau Linux, beri tahu pengguna dan lakukan langkah setara secara manual:
   - buat venv,
   - pasang `torch torchvision` (CPU, atau CUDA jika ada GPU NVIDIA),
   - jalankan `pip install -r requirements.txt`,
   - ubah `cv2.VideoCapture(self.source, cv2.CAP_DSHOW)` di `camera.py` menjadi `cv2.VideoCapture(self.source)`. Mintalah izin pengguna sebelum mengubah file ini.

2. **Cek Python.** Jalankan `python --version`. Proyek butuh Python 3.10–3.12, disarankan 3.12.
   - Jika tidak ada atau versinya tidak cocok, `setup.bat` akan mengunduh dan memasang Python 3.12 sendiri (khusus pengguna ini, tanpa hak admin). **Beri tahu pengguna dan minta izin dulu** sebelum lanjut ke langkah 4.

3. **Cek GPU.** Jalankan `nvidia-smi`. Jika ada GPU NVIDIA, PyTorch CUDA akan dipasang. Jika tidak ada, versi CPU yang dipasang. Beri tahu pengguna bahwa versi CPU jalan lebih lambat.

4. **Jalankan instalasi.** Jalankan `setup.bat < nul` dari folder proyek (`< nul` mencegah `pause` di akhir script menunggu input). Proses ini bisa memakan waktu 5–15 menit karena unduhan PyTorch sekitar 2–3 GB, jadi beri batas waktu yang panjang. Setup ini juga:
   - mengunduh model `yolo11n-pose.pt`,
   - mengunduh video contoh ke `samples\people.mp4`,
   - menjalankan `tests\test_behavior.py`.

   Jika gagal, baca pesan errornya, perbaiki penyebabnya, lalu ulangi.

5. **Cek kamera.** Pastikan webcam terbaca:
   ```
   .venv\Scripts\python -c "import cv2; c=cv2.VideoCapture(0, cv2.CAP_DSHOW); ok,f=c.read(); print('webcam 0:', ok, None if f is None else f.shape); c.release()"
   ```
   Jika tidak terbaca, sarankan pengguna menutup aplikasi lain yang memakai kamera, atau mencoba indeks `1`.

6. **Uji coba singkat (opsional, tanyakan dulu).** Jalankan `.venv\Scripts\python app.py --source samples\people.mp4` di latar belakang. Cek bahwa `http://127.0.0.1:5000` merespons dan `curl -H "X-Admin-Key: 1234" http://127.0.0.1:5000/api/camera/status` menunjukkan `"online": true`, lalu matikan servernya.

7. **Beri petunjuk penggunaan** kepada pengguna, dengan isi berikut:
   - **Menjalankan:**
     - `run.bat` untuk webcam dengan pengaturan normal,
     - `run.bat --config config_demo.json` untuk demo 3 orang,
     - `run.bat --source samples\people.mp4` untuk video contoh,
     - `run.bat --source rtsp://user:pass@IP:554/stream` untuk CCTV/IP camera,
     - `run.bat --no-camera` untuk portal saja.
   - **Membuka dashboard:** buka `http://127.0.0.1:5000`, klik **Dashboard Admin**, masukkan kode `admin_code` dari `config.json` (default `1234`). Sarankan pengguna mengganti kode ini.
   - **Yang dideteksi:**
     - pengepungan,
     - gerakan tangan agresif,
     - terjatuh,
     - berlama-lama di zona rawan.

     Setiap peringatan menjadi laporan `CAM-...` lengkap dengan foto di dashboard.
   - **Pengaturan:**
     - `camera.source` untuk sumber kamera,
     - `camera.location` untuk nama lokasi,
     - `camera.zones` untuk zona rawan (koordinat 0–1),
     - `camera.rules` untuk ambang deteksi.
   - **Akses dari HP atau laptop lain di jaringan yang sama:** jalankan `.venv\Scripts\python app.py --host 0.0.0.0`, lalu buka `http://<IP-PC>:5000`.
   - **Data:** laporan dan foto tersimpan di folder `data\`. Hapus folder itu untuk mulai bersih.
   - **Batasan:** AI tidak membaca niat, jadi setiap peringatan wajib diverifikasi petugas. Bullying verbal dan sosial tidak terdeteksi oleh kamera. Sistem tidak memakai pengenalan wajah.

Jangan push ke GitHub, dan jangan mengubah kode selain yang disebut di atas, kecuali pengguna memintanya.
