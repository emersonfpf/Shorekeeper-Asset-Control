@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

:: ==============================================================================
::   SHOREKEEPER ASSET CONTROL - GERADOR DE EXECUTAVEL UNICO PORTATIL (.EXE)
::   Compila em ambiente virtual limpo (.build_venv) para gerar um unico
::   executavel enxuto (dist\ShorekeeperAssetControl.exe) com Python, UI,
::   icone, arte e modulo PowerShell/Ninite 100% embutidos.
:: ==============================================================================

title Shorekeeper - Construir Executavel Unico (.exe)

echo.
echo  ==========================================================================
echo   SHOREKEEPER ASSET CONTROL // CONSTRUTOR DE EXECUTAVEL UNICO (PYINSTALLER)
echo  ==========================================================================
echo.

set "SYS_PY="
for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable) if sys.version_info >= (3,10) else sys.exit(1)" 2^>nul') do (
    if exist "%%~P" set "SYS_PY=%%~P"
)
if not defined SYS_PY (
    for /f "delims=" %%P in ('where python 2^>nul') do (
        echo "%%~P" | findstr /i "WindowsApps" >nul
        if !errorlevel! neq 0 (
            "%%~P" -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>&1
            if !errorlevel! equ 0 if not defined SYS_PY set "SYS_PY=%%~P"
        )
    )
)

if not defined SYS_PY (
    color 0c
    echo  [ERRO] Python 3.10+ nao encontrado para gerar o executavel.
    echo  Instale o Python 3.10+ e tente novamente.
    pause
    exit /b 1
)

set "BUILD_VENV=%~dp0.build_venv"
set "BUILD_PY=%BUILD_VENV%\Scripts\python.exe"

echo  [1/4] Preparando ambiente limpo de build (.build_venv)...
if not exist "%BUILD_PY%" (
    "%SYS_PY%" -m venv "%BUILD_VENV%"
    if !errorlevel! neq 0 (
        color 0c
        echo  [ERRO] Falha ao criar ambiente virtual de build.
        pause
        exit /b 1
    )
)

echo  [2/4] Instalando apenas dependencias necessarias + PyInstaller...
"%BUILD_PY%" -m pip install --upgrade pip >nul 2>&1
"%BUILD_PY%" -m pip install -r "%~dp0requirements.txt" pyinstaller
if !errorlevel! neq 0 (
    color 0c
    echo  [ERRO] Falha ao instalar dependencias ou PyInstaller.
    pause
    exit /b 1
)

echo  [3/4] Verificando icone Shorekeeper.ico...
if not exist "%~dp0Shorekeeper.ico" (
    "%BUILD_PY%" -c "from PIL import Image; im=Image.open('Shorekeeper.png').convert('RGBA'); s=min(im.size); im.crop(((im.width-s)//2,0,(im.width+s)//2,s)).save('Shorekeeper.ico', format='ICO', sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])"
)

set "ICON_ARGS="
set "ICON_DATA="
if exist "%~dp0Shorekeeper.ico" (
    set "ICON_ARGS=--icon Shorekeeper.ico"
    set "ICON_DATA=--add-data Shorekeeper.ico;."
)

echo.
echo  [4/4] Compilando executavel portatil unico na raiz do projeto (aguarde)...
echo.
"%BUILD_PY%" -m PyInstaller ^
    --noconfirm ^
    --clean ^
    --onefile ^
    --windowed ^
    --distpath "." ^
    --name "ShorekeeperAssetControl" ^
    !ICON_ARGS! ^
    --collect-all customtkinter ^
    --add-data "assets\icons;assets\icons" ^
    --add-data "Shorekeeper.png;." ^
    --add-data "Shorekeeper.ps1;." ^
    !ICON_DATA! ^
    main.py

if !errorlevel! neq 0 (
    color 0c
    echo.
    echo  [ERRO] A compilacao com PyInstaller falhou.
    pause
    exit /b 1
)

:: Remove pastas e arquivos temporarios de build
rmdir /s /q "%~dp0build" >nul 2>&1
del /q "%~dp0ShorekeeperAssetControl.spec" >nul 2>&1

echo.
echo  ==========================================================================
echo   [SUCESSO] Executavel unico gerado na raiz do projeto:
echo   %~dp0ShorekeeperAssetControl.exe
echo.
echo   Basta copiar este unico arquivo para qualquer Windows 10/11 (64-bit)
echo   e executar - sem Python, sem pastas extras e sem instalacao!
echo  ==========================================================================
echo.
pause
exit /b 0
