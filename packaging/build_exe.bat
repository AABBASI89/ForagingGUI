@echo off
setlocal

rem  Builds packaging\dist\Mousetrack.exe (single file, no install needed to
rem  RUN it; this script is only for BUILDING a new one after code changes).
rem
rem  Needs the "mousetrack" conda environment from setup_mousetrack.bat.
rem  PyInstaller comes from requirements.txt; it is installed here if missing.

cd /d "%~dp0"

set "RUN=conda run -n mousetrack --no-capture-output"

call %RUN% python -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo Installing PyInstaller into the mousetrack environment...
    call %RUN% python -m pip install -r "%~dp0..\requirements.txt"
    if errorlevel 1 goto :fail
)

call %RUN% python -m PyInstaller --noconfirm --clean ^
    --distpath "%~dp0dist" --workpath "%~dp0build_tmp\work" ^
    mousetrack.spec
if errorlevel 1 goto :fail

echo.
echo Built: %~dp0dist\Mousetrack.exe
goto :done

:fail
echo.
echo Build failed.

:done
endlocal
