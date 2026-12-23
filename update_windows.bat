@echo off
setlocal enabledelayedexpansion
if not defined in_subprocess (cmd /k set in_subprocess=y ^& "%~f0" %*) & exit

:: Change to project directory
cd /d "%~dp0"
if errorlevel 1 (
    echo Failed to change to project directory.
    goto end
)

:: The update runs with the environment start_windows.bat makes
if not exist .venv\Scripts\python.exe (
    echo NarrateAI is not installed yet. Run start_windows.bat first.
    goto end
)

:: Update with git or from GitHub, in one block so cmd reads it all before the update replaces this file
(
    .venv\Scripts\python.exe -m narrateai.update
    if errorlevel 1 echo Failed to update NarrateAI.
    pause
    exit /b
)

:end
pause
endlocal
