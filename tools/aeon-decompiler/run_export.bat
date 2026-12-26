@echo off
setlocal
REM Force zero-JDK execution to prove no Java dependency
set JAVA_HOME=

if "%~1"=="" (
    echo Usage:
    echo   run_export.bat ^<aeon_firmware.bin^> [output_dir] [symbols.json]
    echo.
    echo Example:
    echo   run_export.bat aeon-loaded-at-0x200000.bin out_27ud10 presets\symbols_27ud10.json
    exit /b 1
)

set INPUT=%~1
set OUTDIR=%~2
if "%OUTDIR%"=="" set OUTDIR=%~dp0out
set SYMS=%~3

if "%SYMS%"=="" (
    py -3.12 "%~dp0aeon_export.py" --input "%INPUT%" --out "%OUTDIR%"
) else (
    py -3.12 "%~dp0aeon_export.py" --input "%INPUT%" --out "%OUTDIR%" --symbols "%SYMS%"
)
endlocal
