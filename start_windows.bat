@echo off
setlocal enabledelayedexpansion
if not defined in_subprocess (cmd /k set in_subprocess=y ^& "%~f0" %*) & exit

:: Change to project directory
cd /d "%~dp0"
if errorlevel 1 (
    echo Failed to change to project directory.
    goto end
)

:: Find uv, it can be on PATH or in the user's .local\bin
set "PATH=%PATH%;%USERPROFILE%\.local\bin"
where uv >nul 2>nul
if errorlevel 1 (
    echo uv is not installed, installing it for your user
    set UV_NO_MODIFY_PATH=1
    powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"
)
where uv >nul 2>nul
if errorlevel 1 (
    echo Failed to install uv. See https://docs.astral.sh/uv/getting-started/installation/ to install it yourself.
    goto end
)

:: Pick the PyTorch build for the graphics card, set NARRATE_TORCH to cpu, cu126 or cu132 to pick it yourself
set "TORCH=%NARRATE_TORCH%"
if defined TORCH goto install
set "TORCH=cpu"
set "CARD=0"
set "DRIVER=0"
where nvidia-smi >nul 2>nul
if errorlevel 1 goto install
for /f "tokens=1-3 delims=., " %%a in ('nvidia-smi --query-gpu^=compute_cap^,driver_version --format^=csv^,noheader 2^>nul') do (
    set /a CARD=%%a*10+%%b
    set /a DRIVER=%%c
)
if !CARD! geq 50 if !DRIVER! geq 528 set "TORCH=cu126"
if !CARD! geq 75 if !DRIVER! geq 580 set "TORCH=cu132"
if "!TORCH!"=="cpu" echo No NVIDIA card with a new enough driver found, using the processor

:: Install Python and everything else, this is quick when nothing changed
:install
echo Installing what's missing, the first time takes a few minutes
uv sync --locked --extra !TORCH!
if errorlevel 1 (
    echo Failed to install. Check your internet connection and run this again.
    goto end
)

:: Run NarrateAI
echo Starting NarrateAI
.venv\Scripts\python.exe -m narrateai

:end
pause
endlocal
