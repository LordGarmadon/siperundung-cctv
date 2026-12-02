@echo off
rem Instalasi otomatis SIPERUNDUNG CCTV di Windows.
rem Membuat .venv, memasang PyTorch (GPU NVIDIA jika ada, selain itu CPU), dependensi,
rem model YOLO, video contoh, lalu menjalankan uji aturan deteksi.
setlocal
cd /d "%~dp0"

echo [1/7] Mengecek Python...
python -c "import sys; sys.exit(0 if (3, 10) <= sys.version_info[:2] <= (3, 12) else 1)" >nul 2>nul
if errorlevel 1 (
    echo GAGAL: butuh Python 3.10 - 3.12 di PATH. Disarankan Python 3.12:
    echo   winget install -e --id Python.Python.3.12
    exit /b 1
)
python --version

echo [2/7] Menyiapkan virtual environment .venv...
rem .venv hasil salinan dari PC lain (misalnya ikut di file .rar) menunjuk ke Python milik PC itu
rem dan tidak bisa dipakai di sini: buang dan buat ulang.
if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" -c "import pip" >nul 2>nul
    if errorlevel 1 (
        echo .venv lama tidak bisa dipakai di PC ini, membuat ulang...
        rmdir /s /q .venv
    )
)
if not exist ".venv\Scripts\python.exe" (
    python -m venv .venv
    if errorlevel 1 goto :fail
)
set "VPY=.venv\Scripts\python.exe"
"%VPY%" -m pip install -q --upgrade pip
if errorlevel 1 goto :fail

echo [3/7] Memasang PyTorch...
where nvidia-smi >nul 2>nul
if errorlevel 1 (
    echo GPU NVIDIA tidak terdeteksi: memasang PyTorch versi CPU.
    "%VPY%" -m pip install -q torch torchvision
) else (
    echo GPU NVIDIA terdeteksi: memasang PyTorch CUDA 12.4.
    "%VPY%" -m pip install -q torch torchvision --index-url https://download.pytorch.org/whl/cu124
)
if errorlevel 1 goto :fail

echo [4/7] Memasang dependensi (ultralytics, flask, lap)...
"%VPY%" -m pip install -q -r requirements.txt
if errorlevel 1 goto :fail

echo [5/7] Mengunduh model YOLO pose...
"%VPY%" -c "from ultralytics import YOLO; YOLO('yolo11n-pose.pt')"
if errorlevel 1 goto :fail

echo [6/7] Mengunduh video contoh...
if not exist "samples\people.mp4" (
    if not exist samples mkdir samples
    curl -sSL -o samples\people.mp4 https://github.com/intel-iot-devkit/sample-videos/raw/master/people-detection.mp4
    if errorlevel 1 echo Peringatan: video contoh gagal diunduh, tidak wajib.
)

echo [7/7] Menguji aturan deteksi...
"%VPY%" tests\test_behavior.py
if errorlevel 1 goto :fail

"%VPY%" -c "import torch, cv2, ultralytics; print('torch', torch.__version__, '| GPU:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'tidak ada (CPU)', '| opencv', cv2.__version__, '| ultralytics', ultralytics.__version__)"
echo.
echo SELESAI. Jalankan:  run.bat   (atau run.bat --config config_demo.json untuk demo)
exit /b 0

:fail
echo.
echo GAGAL pada langkah di atas. Periksa pesan error, lalu jalankan setup.bat lagi.
exit /b 1
