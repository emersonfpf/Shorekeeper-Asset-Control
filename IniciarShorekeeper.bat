@echo off
chcp 65001 >nul
cd /d "%~dp0"

:: Localiza executaveis no .venv ou no sistema
set "VENV_PYTHON=%~dp0.venv\Scripts\python.exe"
set "VENV_PYTHONW=%~dp0.venv\Scripts\pythonw.exe"

if exist "%VENV_PYTHONW%" (
    set "USE_VENV=1"
    set "CLI_CMD=%VENV_PYTHON%"
    goto :check_deps
)

:: Procura pythonw no PATH do sistema
where pythonw >nul 2>&1
if %errorlevel% equ 0 (
    set "RUN_CMD=pythonw"
    set "CLI_CMD=python"
    goto :check_deps
)

where py >nul 2>&1
if %errorlevel% equ 0 (
    set "RUN_CMD=py -3"
    set "CLI_CMD=py"
    goto :check_deps
)

where python >nul 2>&1
if %errorlevel% equ 0 (
    set "RUN_CMD=python"
    set "CLI_CMD=python"
    goto :check_deps
)

title Shorekeeper - Erro
color 0c
echo.
echo  [ERRO] Python nao foi encontrado no sistema nem no ambiente .venv!
echo.
echo  Por favor, instale o Python 3.10+ marcando "Add Python to PATH":
echo  https://www.python.org/downloads/
echo.
pause
exit /b

:check_deps
:: Verifica silenciosamente se os pacotes essenciais estao presentes
"%CLI_CMD%" -c "import customtkinter, PIL, psutil" >nul 2>&1
if %errorlevel% neq 0 (
    title Shorekeeper - Instalando dependencias...
    echo.
    echo  [SHOREKEEPER] Instalando dependencias necessarias (customtkinter, Pillow, psutil)...
    echo.
    "%CLI_CMD%" -m pip install -r requirements.txt
)

:: Dispara a interface grafica usando pythonw de forma independente e fecha o CMD imediatamente
if defined USE_VENV (
    start "" "%VENV_PYTHONW%" "%~dp0main.py"
) else (
    start "" %RUN_CMD% "%~dp0main.py"
)
exit /b
