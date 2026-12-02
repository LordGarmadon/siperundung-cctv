@echo off
rem Instalasi otomatis SIPERUNDUNG CCTV di Windows.
rem Memasang Python 3.12 jika belum ada, membuat .venv, memasang PyTorch (GPU NVIDIA jika ada,
rem selain itu CPU), dependensi, model YOLO, video contoh, lalu menjalankan uji aturan deteksi.
setlocal
cd /d "%~dp0"

set "PY_VERSION=3.12.10"
set "PY_HOME=%LOCALAPPDATA%\Programs\Python\Python312"
set "PY_CHECK=import sys; sys.exit(0 if (3, 10) <= sys.version_info[:2] <= (3, 12) else 1)"

echo [1/7] Mengecek Python...
rem Urutan: python di PATH, lalu Python 3.12 yang terpasang tapi belum ada di PATH, lalu launcher py.
python -c "%PY_CHECK%" >nul 2>nul
if not errorlevel 1 (
    set "PY=python"
    goto :have_python
)
if exist "%PY_HOME%\python.exe" (
    set PY="%PY_HOME%\python.exe"
    goto :have_python
)
py -3.12 -c "%PY_CHECK%" >nul 2>nul
if not errorlevel 1 (
    set "PY=py -3.12"
    goto :have_python
)

echo Python 3.10 - 3.12 belum terpasang. Mengunduh Python %PY_VERSION% dari python.org...
set "PY_INSTALLER=%TEMP%\python-%PY_VERSION%-amd64.exe"
curl -fSL --progress-bar -o "%PY_INSTALLER%" "https://www.python.org/ftp/python/%PY_VERSION%/python-%PY_VERSION%-amd64.exe"
if errorlevel 1 (
    echo GAGAL mengunduh Python. Periksa koneksi internet, atau pasang manual dari
    echo   https://www.python.org/downloads/  ^(centang "Add python.exe to PATH"^)
    goto :fail
)
echo Memasang Python %PY_VERSION% ^(untuk pengguna ini saja, tanpa hak admin^)...
"%PY_INSTALLER%" /quiet InstallAllUsers=0 PrependPath=1 Include_launcher=1 Include_test=0
if errorlevel 1 (
    echo GAGAL memasang Python. Jalankan "%PY_INSTALLER%" secara manual.
    goto :fail
)
del "%PY_INSTALLER%" >nul 2>nul
if not exist "%PY_HOME%\python.exe" (
    echo GAGAL: Python terpasang tetapi tidak ditemukan di "%PY_HOME%".
    goto :fail
)
rem PATH di jendela ini belum diperbarui, jadi pakai path lengkap.
set PY="%PY_HOME%\python.exe"

:have_python
%PY% --version
if errorlevel 1 goto :fail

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
    %PY% -m venv .venv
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
echo SELESAI. Klik dua kali run.bat untuk menjalankan program.
call :pause_if_double_clicked
exit /b 0

:fail
echo.
echo GAGAL pada langkah di atas. Periksa pesan error, lalu jalankan setup.bat lagi.
call :pause_if_double_clicked
exit /b 1

:pause_if_double_clicked
rem Diklik dua kali dari Explorer: tahan jendela supaya hasilnya bisa dibaca.
echo %cmdcmdline% | find /i "%~nx0" >nul && pause
exit /b 0
