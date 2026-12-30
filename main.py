"""
================================================================================
  SHOREKEEPER ASSET CONTROL // IT ASSET VIEWER & DEVICE CONTROL CENTER
  Versão: 4.0
  Descrição: Central avançada de visualização de ativos de TI, telemetria em
             tempo real, análise térmica & saúde (CPU/GPU/NVMe/WHEA), auditoria
             em PDF executivo, controle operacional do dispositivo e manutenção.
================================================================================
"""

import os
import re
import sys
import json
import html
import mmap
import uuid
import struct
import ctypes
import shutil
import subprocess
import threading
import time
import math
import socket
import traceback
import urllib.request
from pathlib import Path
from datetime import datetime, timedelta
import platform
import tempfile
import hashlib
from concurrent.futures import ThreadPoolExecutor

if sys.platform != "win32":
    raise SystemExit("Shorekeeper Asset Control requer Windows 10 ou Windows 11.")

import winreg

import tkinter as tk
from tkinter import messagebox, filedialog
import customtkinter as ctk
from PIL import Image
import psutil

from svg_icons import IconBank, RadialGauge, LiveSparkline

# --- Configuração de Tema e Aparência ---
ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("dark-blue")


def get_app_dir():
    """Retorna o diretório base do aplicativo (compatível com script Python e executável PyInstaller)."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def resource_path(filename):
    """Resolve caminhos de recursos tanto em execução normal quanto empacotada via PyInstaller."""
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            bundled = os.path.join(meipass, filename)
            if os.path.exists(bundled):
                return bundled
    return os.path.join(get_app_dir(), filename)


SCRIPT_DIR = get_app_dir()
SHOREKEEPER_IMG = resource_path("Shorekeeper.png")
SHOREKEEPER_ICO = resource_path("Shorekeeper.ico")
SHOREKEEPER_PS1 = resource_path("Shorekeeper.ps1")
SYSTEM_DRIVE = os.environ.get("SystemDrive", "C:").rstrip("\\/") or "C:"


def apply_window_icon(window):
    """Aplica o ícone Shorekeeper na janela e barra de tarefas (com reforço pós-init do CTk)."""
    if not os.path.isfile(SHOREKEEPER_ICO):
        return
    def _set():
        try:
            if window.winfo_exists():
                window.iconbitmap(SHOREKEEPER_ICO)
        except Exception:
            pass
    _set()
    try:
        window.after(220, _set)
    except Exception:
        pass

# Paleta Shorekeeper Sci-Fi v4.0
CLR_BG_DARK = "#080B12"
CLR_SIDEBAR = "#0C101B"
CLR_SURFACE = "#0F1524"
CLR_CARD = "#131824"
CLR_CARD_BORDER = "#1E283D"
CLR_CARD_HOVER = "#1A2336"
CLR_ACCENT_BLUE = "#38BDF8"       # Ciano Celeste
CLR_ACCENT_HOVER = "#0284C7"
CLR_VIOLET = "#A78BFA"
CLR_TEXT_PRIMARY = "#F1F5F9"
CLR_TEXT_MUTED = "#94A3B8"
CLR_SUCCESS = "#34D399"
CLR_WARNING = "#FBBF24"
CLR_DANGER = "#F87171"

# Cores oficiais de plataforma / hardware
CLR_BRAND_WIN = "#00ADEF"
CLR_BRAND_AMD = "#ED1C24"
CLR_BRAND_INTEL = "#0071C5"
CLR_BRAND_NVIDIA = "#76B900"


def detect_cpu_brand(cpu_name):
    low = (cpu_name or "").lower()
    if "amd" in low or "ryzen" in low or "epyc" in low or "athlon" in low:
        return "brand_amd", CLR_BRAND_AMD
    if "intel" in low or "core" in low or "xeon" in low:
        return "brand_intel", CLR_BRAND_INTEL
    return "cpu", CLR_ACCENT_BLUE


def detect_gpu_brand(gpus):
    joined = " ".join(gpus or []).lower()
    if "nvidia" in joined or "geforce" in joined or "rtx" in joined or "gtx" in joined or "quadro" in joined:
        return "brand_nvidia", CLR_BRAND_NVIDIA
    if "amd" in joined or "radeon" in joined:
        return "brand_amd", CLR_BRAND_AMD
    if "intel" in joined or "arc" in joined or "iris" in joined or "uhd" in joined:
        return "brand_intel", CLR_BRAND_INTEL
    return "gpu", CLR_ACCENT_BLUE


def section_title(parent, icon_name, title, color=CLR_ACCENT_BLUE, font_size=13, pady=(12, 6), padx=15):
    """Cabeçalho visual com ícone SVG vetorial + título conciso."""
    bar = ctk.CTkFrame(parent, fg_color="transparent")
    bar.pack(fill="x", padx=padx, pady=pady)
    ico = IconBank.get(icon_name, size=17, color=color)
    if ico:
        ctk.CTkLabel(bar, text="", image=ico).pack(side="left", padx=(0, 7))
    ctk.CTkLabel(bar, text=title, font=("Segoe UI", font_size, "bold"), text_color=color).pack(side="left")
    return bar


# ==============================================================================
# 1. UTILITÁRIOS DE SISTEMA & ELEVAÇÃO DE PRIVILÉGIOS
# ==============================================================================

NO_WINDOW_FLAGS = subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0


def get_console_encoding():
    """Detecta a codificação correta de saída de console para o locale do Windows atual."""
    if os.name == 'nt':
        try:
            cp = ctypes.windll.kernel32.GetConsoleOutputCP()
            if cp == 65001:
                return "utf-8"
            if cp and cp > 0:
                return f"cp{cp}"
        except Exception:
            pass
        return "oem"
    return "utf-8"


def run_powershell(ps_script, timeout=6):
    """Executa um trecho PowerShell silenciosamente em UTF-8, imune à ExecutionPolicy."""
    full_cmd = f"[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; {ps_script}"
    ps_exe = shutil.which("powershell.exe") or shutil.which("powershell") or shutil.which("pwsh")
    if not ps_exe:
        return ""
    try:
        res = subprocess.run(
            [ps_exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", full_cmd],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=NO_WINDOW_FLAGS
        )
        return (res.stdout or "").strip()
    except Exception:
        return ""


def silent_run(cmd, timeout=None):
    """Executa comando de forma totalmente oculta sem abrir janelas de console."""
    try:
        return subprocess.run(
            cmd,
            shell=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding=get_console_encoding(),
            errors="replace",
            timeout=timeout,
            creationflags=NO_WINDOW_FLAGS
        )
    except Exception:
        return None


def silent_check_output(cmd, timeout=None):
    """Executa comando e retorna output de texto de forma totalmente oculta."""
    try:
        return subprocess.check_output(
            cmd,
            shell=True,
            text=True,
            encoding=get_console_encoding(),
            errors="replace",
            stderr=subprocess.DEVNULL,
            timeout=timeout,
            creationflags=NO_WINDOW_FLAGS
        ).strip()
    except Exception:
        return ""


def center_window_on_screen(window, width, height):
    """Centraliza uma janela na tela adaptando-se automaticamente a resoluções menores e DPI."""
    window.update_idletasks()
    sw = window.winfo_screenwidth()
    sh = window.winfo_screenheight()
    fit_w = min(width, max(640, int(sw * 0.94)))
    fit_h = min(height, max(480, int(sh * 0.88)))
    x = max(10, (sw - fit_w) // 2)
    y = max(10, (sh - fit_h) // 2)
    window.geometry(f"{fit_w}x{fit_h}+{x}+{y}")


def is_admin():
    """Verifica se o processo atual possui privilégios de Administrador."""
    try:
        return ctypes.windll.shell32.IsUserAnAdmin() != 0
    except Exception:
        return False


def relaunch_as_admin():
    """Reinicia a aplicação (script Python ou executável PyInstaller) com elevação UAC."""
    try:
        if getattr(sys, "frozen", False):
            exe = sys.executable
            params = " ".join(f'"{a}"' for a in sys.argv[1:])
        else:
            exe = sys.executable
            if exe.lower().endswith("python.exe"):
                pyw = exe[:-10] + "pythonw.exe"
                if os.path.isfile(pyw):
                    exe = pyw
            params = " ".join(f'"{a}"' for a in [os.path.abspath(__file__)] + sys.argv[1:])
        ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params, get_app_dir(), 1)
        return ret > 32
    except Exception:
        return False


def run_cmd_async(cmd, on_line=None, on_done=None, as_admin=False):
    """Executa um comando assincronamente com streaming de saída para callback."""
    def _worker():
        try:
            if as_admin and not is_admin():
                # Gera script temporário único para elevar UAC e auto-remover após execução
                bat_path = os.path.join(tempfile.gettempdir(), f"sk_elevated_{uuid.uuid4().hex[:8]}.bat")
                with open(bat_path, "w", encoding="utf-8") as f:
                    f.write("@echo off\r\nchcp 65001 >nul\r\n")
                    f.write(f"{cmd}\r\n")
                    f.write("echo.\r\necho [Shorekeeper] Operacao finalizada.\r\npause\r\n")
                    f.write("del \"%~f0\" >nul 2>&1\r\n")
                ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", bat_path, None, None, 1)
                if ret <= 32:
                    try:
                        os.remove(bat_path)
                    except Exception:
                        pass
                    if on_line:
                        on_line("[SISTEMA] Elevação UAC cancelada pelo usuário ou bloqueada pela política local.")
                    if on_done:
                        on_done(-1)
                    return
                if on_line:
                    on_line("[SISTEMA] Comando enviado para execução com elevação de Administrador (janela externa).")
                if on_done:
                    on_done(0)
                return

            proc = subprocess.Popen(
                cmd,
                shell=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding=get_console_encoding(),
                errors="replace",
                creationflags=NO_WINDOW_FLAGS
            )

            for line in proc.stdout:
                if on_line:
                    on_line(line.rstrip())

            proc.wait()
            if on_done:
                on_done(proc.returncode)
        except Exception as e:
            if on_line:
                on_line(f"[ERRO DE EXECUÇÃO]: {e}")
            if on_done:
                on_done(-1)

    thread = threading.Thread(target=_worker, daemon=True)
    thread.start()
    return thread


def sanitize_server_name(server):
    """Normaliza nome ou IP de servidor removendo barras invertidas iniciais e espaços."""
    if not server:
        return ""
    return server.strip().lstrip("\\/").strip()


def build_shutdown_command(action_str, target_dt, server="", reason="", force=True):
    """
    Constrói comando Windows `shutdown` compatível com Python 3.10+ e valida limites de tempo.
    Retorna (cmd, diff_sec, status_text, status_color).
    """
    clean_server = sanitize_server_name(server)
    server_arg = f" /m \\\\{clean_server}" if clean_server else ""
    clean_reason = (reason or "").strip().replace('"', "'")[:512]
    reason_arg = f' /c "{clean_reason}"' if clean_reason else ""
    force_arg = " /f" if force else ""

    if "Cancelar" in action_str:
        return (
            f"shutdown /a{server_arg}",
            0,
            "Comando de cancelamento selecionado",
            CLR_TEXT_MUTED,
        )

    now = datetime.now()
    diff_sec = int((target_dt - now).total_seconds())
    flag = "/r" if "Reiniciar" in action_str else "/s"
    max_shutdown_sec = 315360000  # Limite oficial do comando shutdown.exe (10 anos)

    if diff_sec < 0:
        status_text = "Data no passado! Ajustando para 0s"
        status_color = CLR_DANGER
        diff_sec = 0
    elif diff_sec > max_shutdown_sec:
        diff_sec = max_shutdown_sec
        status_text = f"Limitado ao máximo do Windows ({max_shutdown_sec}s)"
        status_color = CLR_WARNING
    else:
        hrs = diff_sec // 3600
        mins = (diff_sec % 3600) // 60
        secs = diff_sec % 60
        status_text = f"Faltam {hrs}h {mins}m {secs}s  (Total: {diff_sec} segundos)"
        status_color = CLR_SUCCESS

    cmd = f"shutdown {flag}{force_arg}{server_arg} /t {diff_sec}{reason_arg}"
    return cmd, diff_sec, status_text, status_color


def build_shutdown_abort_command(server=""):
    """Constrói comando `shutdown /a` compatível com Python 3.10+."""
    clean_server = sanitize_server_name(server)
    return f"shutdown /a /m \\\\{clean_server}" if clean_server else "shutdown /a"

def format_bytes(bytes_val):
    """Converte bytes para representação legível (B, KB, MB, GB, TB)."""
    if bytes_val is None or bytes_val < 0:
        return "N/A"
    for unit in ['B', 'KB', 'MB', 'GB', 'TB', 'PB']:
        if bytes_val < 1024:
            return f"{bytes_val:.2f} {unit}"
        bytes_val /= 1024
    return f"{bytes_val:.2f} PB"


# ==============================================================================
# 2. MOTOR DE INVENTÁRIO DO ATIVO (ASSET SCANNER)
# ==============================================================================

class AssetCollector:
    """Coleta informações detalhadas do hardware, BIOS, SO e dispositivo."""

    @staticmethod
    def get_reg_value(hive, key_path, value_name, default="N/A"):
        try:
            with winreg.OpenKey(hive, key_path, 0, winreg.KEY_READ) as key:
                val, _ = winreg.QueryValueEx(key, value_name)
                return str(val).strip() if str(val).strip() else default
        except Exception:
            return default

    INVALID_SERIALS = {
        "", "none", "n/a", "0", "default", "default string", "sku",
        "to be filled by o.e.m.", "system serial number", "system version",
        "chassis serial number", "not specified", "o.e.m.", "invalid",
        "00000000", "123456789"
    }

    @classmethod
    def _is_valid_serial(cls, value):
        if not value:
            return False
        cleaned = str(value).strip()
        return cleaned.lower() not in cls.INVALID_SERIALS

    @classmethod
    def get_serial_number(cls):
        """
        Obtém a Tag do Equipamento / Número de Série (Service Tag) da máquina
        usando Get-CimInstance em uma única chamada PowerShell rápida e silenciosa,
        com fallbacks seguros para Windows 10/11 (inclusive 24H2+ sem WMIC).
        """
        # 1. Consulta única via PowerShell CIM (BIOS -> SystemEnclosure -> ComputerSystemProduct)
        ps_query = (
            "$vals = @("
            "(Get-CimInstance -ClassName Win32_BIOS -ErrorAction SilentlyContinue).SerialNumber,"
            "(Get-CimInstance -ClassName Win32_SystemEnclosure -ErrorAction SilentlyContinue).SerialNumber,"
            "(Get-CimInstance -ClassName Win32_ComputerSystemProduct -ErrorAction SilentlyContinue).IdentifyingNumber"
            "); "
            "foreach ($v in $vals) { if ($v -and $v.ToString().Trim()) { Write-Output $v.ToString().Trim() } }"
        )
        res = run_powershell(ps_query, timeout=5)
        if res:
            for line in res.splitlines():
                if cls._is_valid_serial(line):
                    return line.strip()

        # 2. Fallback via WMIC (apenas se disponível; removido no Windows 11 24H2+)
        if shutil.which("wmic"):
            res_wmic = silent_check_output("wmic bios get serialnumber", timeout=3)
            lines = [l.strip() for l in res_wmic.splitlines() if l.strip() and "serialnumber" not in l.lower()]
            if lines and cls._is_valid_serial(lines[0]):
                return lines[0]

        # 3. Fallback no Registro (SystemSKU)
        sku = cls.get_reg_value(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\BIOS", "SystemSKU", "")
        if cls._is_valid_serial(sku):
            return sku

        return "N/A (Sem Tag BIOS)" if is_admin() else "Consultando via Admin..."

    @classmethod
    def get_full_asset_data(cls):
        data = {}

        # 1. Identificação do Computador / Rede
        data["hostname"] = platform.node()
        data["username"] = os.environ.get("USERNAME", "N/A")
        data["userdomain"] = os.environ.get("USERDOMAIN", "N/A")
        data["logon_server"] = os.environ.get("LOGONSERVER", "N/A").replace("\\", "")

        # 2. Tag do Equipamento (Service Tag / Serial Number da BIOS)
        data["serial_number"] = cls.get_serial_number()

        # 3. Identificação Física / Chassi / Fabricante
        bios_key = r"HARDWARE\DESCRIPTION\System\BIOS"
        data["manufacturer"] = cls.get_reg_value(winreg.HKEY_LOCAL_MACHINE, bios_key, "SystemManufacturer", "Fabricante Genérico")
        data["model"] = cls.get_reg_value(winreg.HKEY_LOCAL_MACHINE, bios_key, "SystemProductName", "Dispositivo Desconhecido")
        data["family"] = cls.get_reg_value(winreg.HKEY_LOCAL_MACHINE, bios_key, "SystemFamily", "Standard")
        data["sku"] = cls.get_reg_value(winreg.HKEY_LOCAL_MACHINE, bios_key, "SystemSKU", "N/A")
        
        # Placa-mãe
        data["motherboard_mfg"] = cls.get_reg_value(winreg.HKEY_LOCAL_MACHINE, bios_key, "BaseBoardManufacturer", "N/A")
        data["motherboard_prod"] = cls.get_reg_value(winreg.HKEY_LOCAL_MACHINE, bios_key, "BaseBoardProduct", "N/A")
        data["motherboard_ver"] = cls.get_reg_value(winreg.HKEY_LOCAL_MACHINE, bios_key, "BaseBoardVersion", "N/A")

        # BIOS
        data["bios_vendor"] = cls.get_reg_value(winreg.HKEY_LOCAL_MACHINE, bios_key, "BIOSVendor", "N/A")
        data["bios_version"] = cls.get_reg_value(winreg.HKEY_LOCAL_MACHINE, bios_key, "BIOSVersion", "N/A")
        data["bios_date"] = cls.get_reg_value(winreg.HKEY_LOCAL_MACHINE, bios_key, "BIOSReleaseDate", "N/A")

        # UUID e Machine GUID
        data["machine_guid"] = cls.get_reg_value(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography", "MachineGuid", "N/A")

        # Tipo de Equipamento (Notebook vs Desktop)
        enclosure = cls.get_reg_value(winreg.HKEY_LOCAL_MACHINE, bios_key, "EnclosureType", "")
        batt = psutil.sensors_battery()
        if batt is not None or enclosure in ["8", "9", "10", "11", "12", "14", "30", "31", "32"]:
            data["chassis_type"] = "Laptop / Portátil"
        else:
            data["chassis_type"] = "Desktop / Estação de Trabalho"

        # 4. Sistema Operacional (Correção de detecção Windows 10 vs Windows 11)
        cv_key = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion"
        prod_name = cls.get_reg_value(winreg.HKEY_LOCAL_MACHINE, cv_key, "ProductName", platform.system())
        disp_ver = cls.get_reg_value(winreg.HKEY_LOCAL_MACHINE, cv_key, "DisplayVersion", "")
        build = cls.get_reg_value(winreg.HKEY_LOCAL_MACHINE, cv_key, "CurrentBuild", platform.version())
        
        # O Windows 11 mantém "Windows 10" em ProductName por compatibilidade de registro.
        # Qualquer build >= 22000 é comprovadamente Windows 11.
        try:
            build_num = int(build)
        except Exception:
            build_num = 0

        if build_num >= 22000:
            if "Windows 10" in prod_name:
                prod_name = prod_name.replace("Windows 10", "Windows 11")
            elif not prod_name.startswith("Windows 11"):
                prod_name = f"Windows 11 ({prod_name})"

        data["os_name"] = prod_name
        data["os_display"] = f"{prod_name} {disp_ver}".strip()
        data["os_build"] = build
        data["os_arch"] = "64-bit (x64)" if platform.machine() in ["AMD64", "x86_64"] else platform.machine()
        data["python_ver"] = platform.python_version()

        # 5. Processador (CPU)
        cpu_key = r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        raw_cpu = cls.get_reg_value(winreg.HKEY_LOCAL_MACHINE, cpu_key, "ProcessorNameString", platform.processor())
        data["cpu_name"] = " ".join(raw_cpu.split())
        data["cpu_mhz"] = cls.get_reg_value(winreg.HKEY_LOCAL_MACHINE, cpu_key, "~MHz", "N/A")
        data["cpu_cores_phys"] = psutil.cpu_count(logical=False) or 1
        data["cpu_cores_log"] = psutil.cpu_count(logical=True) or 1

        # 6. Memória RAM
        vm = psutil.virtual_memory()
        data["ram_total_bytes"] = vm.total
        data["ram_total_str"] = format_bytes(vm.total)
        data["ram_avail_str"] = format_bytes(vm.available)

        # 7. Adaptadores Gráficos (GPU)
        gpus = []
        try:
            base_disp = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base_disp, 0, winreg.KEY_READ) as key:
                i = 0
                while True:
                    try:
                        subkey_name = winreg.EnumKey(key, i)
                        if subkey_name.isdigit():
                            sub_path = f"{base_disp}\\{subkey_name}"
                            driver_desc = cls.get_reg_value(winreg.HKEY_LOCAL_MACHINE, sub_path, "DriverDesc", "")
                            if driver_desc and driver_desc not in gpus:
                                gpus.append(driver_desc)
                        i += 1
                    except OSError:
                        break
        except Exception:
            pass
        data["gpus"] = gpus if gpus else ["Adaptador de Vídeo Padrão"]

        # 8. Unidades de Armazenamento Lógicas
        disks = []
        sys_drive = os.environ.get('SystemDrive', 'C:').upper()
        try:
            for part in psutil.disk_partitions(all=False):
                if 'cdrom' in part.opts or part.fstype == '':
                    continue
                try:
                    usage = psutil.disk_usage(part.mountpoint)
                    label = ""
                    try:
                        vol_name = ctypes.create_unicode_buffer(1024)
                        fs_name = ctypes.create_unicode_buffer(1024)
                        ctypes.windll.kernel32.GetVolumeInformationW(part.mountpoint, vol_name, 1024, None, None, None, fs_name, 1024)
                        label = vol_name.value.strip()
                    except Exception:
                        pass

                    is_sys = part.mountpoint.upper().startswith(sys_drive)
                    name_display = part.device
                    if label:
                        name_display = f"{part.device} [{label}]"
                    elif is_sys:
                        name_display = f"{part.device} (Sistema)"

                    disks.append({
                        "device": part.device,
                        "mountpoint": part.mountpoint,
                        "display_name": name_display,
                        "label": label,
                        "fstype": part.fstype,
                        "total": usage.total,
                        "used": usage.used,
                        "free": usage.free,
                        "percent": usage.percent
                    })
                except PermissionError:
                    continue
        except Exception:
            pass
        data["disks"] = disks

        # 9. Interfaces de Rede (Apenas Rede Principal Ethernet e Wi-Fi se existir)
        data["net_interfaces"] = cls.get_filtered_network_interfaces()

        return data

    @classmethod
    def get_filtered_network_interfaces(cls):
        """
        Retorna exclusivamente as interfaces físicas essenciais do ativo:
        1. Placa de Rede Principal (Ethernet / Conexão Cabeada Física)
        2. Placa de Rede Wi-Fi (Sem Fio Física), caso o dispositivo possua.
        Filtra e descarta qualquer placa virtual, túnel ou de aplicações de terceiros
        (ex: VirtualBox, VMware, WSL, Hyper-V, Tailscale, ZeroTier, Docker, OpenVPN, etc.).
        """
        VIRTUAL_BLACKLIST = (
            "virtual", "vmware", "vbox", "virtualbox", "vethernet", "hyper-v",
            "wsl", "docker", "tailscale", "zerotier", "tap", "tun", "openvpn",
            "wireguard", "hamachi", "loopback", "bluetooth", "npcap", "pda",
            "wan miniport", "teredo", "isatap", "pseudo", "fortinet", "anyconnect",
            "checkpoint", "sonicwall", "nordvpn", "proton", "host-only", "radmin",
            "teamviewer"
        )
        # Prefixos OUI de MAC conhecidos de máquinas virtuais / adaptadores de software
        VIRTUAL_MAC_PREFIXES = (
            "08:00:27", "0A:00:27",  # VirtualBox (Oracle)
            "00:05:69", "00:0C:29", "00:50:56", "00:1C:14",  # VMware
            "00:15:5D",  # Microsoft Hyper-V / WSL / Sandbox
            "02:42:AC",  # Docker
            "00:FF:",    # TAP-Windows / VPN
        )
        WIFI_KEYWORDS = ("wi-fi", "wifi", "wireless", "wlan", "802.11", "sem fio", "inalámbrica", "inalambrica")

        # Tenta obter a lista oficial de nomes de placas puramente FÍSICAS via PowerShell UTF-8
        physical_names = set()
        try:
            ps_out = run_powershell("(Get-NetAdapter -Physical -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Name)", timeout=6)
            if ps_out:
                for line in ps_out.splitlines():
                    line_clean = line.strip().lower()
                    if line_clean:
                        physical_names.add(line_clean)
        except Exception:
            pass

        # Descobre qual é o IPv4 ativo de saída primário da máquina
        primary_ip = None
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.settimeout(1.5)
            s.connect(("8.8.8.8", 80))
            primary_ip = s.getsockname()[0]
            s.close()
        except Exception:
            pass

        candidates_eth = []
        candidates_wifi = []

        try:
            addrs = psutil.net_if_addrs()
            stats = psutil.net_if_stats()

            for if_name, addr_list in addrs.items():
                name_lower = if_name.lower()

                # Se a lista de adaptadores físicos foi detectada, exige que pertença a ela
                if physical_names and name_lower not in physical_names:
                    continue

                # Filtro por palavras-chave de virtualização
                if any(v in name_lower for v in VIRTUAL_BLACKLIST):
                    continue

                stat = stats.get(if_name)
                is_up = stat.isup if stat else False
                speed_str = f"{stat.speed} Mbps" if stat and stat.speed > 0 else ("Conectado" if is_up else "Desconectado")

                ipv4 = "N/A"
                mac = "N/A"
                for a in addr_list:
                    if a.family == socket.AF_INET:
                        if not a.address.startswith("127."):
                            ipv4 = a.address
                    elif hasattr(psutil, 'AF_LINK') and a.family == psutil.AF_LINK:
                        if a.address and a.address != "00:00:00:00:00:00":
                            mac = a.address

                # Descarta adaptadores sem IP nem MAC
                if mac == "N/A" and ipv4 == "N/A":
                    continue

                # Filtro por MAC OUI de virtualização (ex: VirtualBox 08:00:27 / 0A:00:27)
                mac_std = mac.upper().replace("-", ":")
                if any(mac_std.startswith(vp) for vp in VIRTUAL_MAC_PREFIXES):
                    continue

                # Filtro por sub-redes virtuais conhecidas (ex: VirtualBox Host-Only 192.168.56.x)
                if ipv4.startswith("192.168.56."):
                    continue

                is_wifi = any(w in name_lower for w in WIFI_KEYWORDS)
                disconnected_label = "Não conectado (Sem rede Wi-Fi)" if is_wifi else "Não conectado (Cabo desconectado)"

                # Trata endereço APIPA do Windows (quando interface não obteve DHCP / cabo desconectado)
                if ipv4.startswith("169.254."):
                    ipv4 = disconnected_label
                    is_up = False

                is_primary_ip = (ipv4 != "N/A" and not ipv4.startswith("Não conectado") and ipv4 == primary_ip)

                info = {
                    "name": if_name,
                    "category": "Rede Sem Fio (Wi-Fi)" if is_wifi else "Rede Principal (Ethernet)",
                    "type": "Wi-Fi" if is_wifi else "Ethernet",
                    "is_up": is_up,
                    "ipv4": ipv4 if is_up and ipv4 != "N/A" and not ipv4.startswith("Não conectado") else (disconnected_label if not is_up else ipv4),
                    "mac": mac,
                    "speed": speed_str,
                    "is_primary": is_primary_ip
                }

                if is_wifi:
                    candidates_wifi.append(info)
                else:
                    candidates_eth.append(info)

        except Exception:
            pass

        result = []

        # 1. Seleciona a Placa Ethernet Principal do dispositivo
        if candidates_eth:
            def _score_eth(item):
                score = 0
                if item["is_primary"]:
                    score += 100
                if item["is_up"]:
                    score += 50
                # Prefere adaptadores de nome padrão físico (PT/EN/ES)
                if item["name"].lower() in ("ethernet", "conexão local", "rede local", "local area connection", "lan"):
                    score += 30
                if item["ipv4"] != "N/A" and not item["ipv4"].startswith("Não conectado"):
                    score += 10
                return score

            candidates_eth.sort(key=_score_eth, reverse=True)
            result.append(candidates_eth[0])

        # 2. Seleciona a Placa Wi-Fi do dispositivo (caso exista)
        if candidates_wifi:
            def _score_wifi(item):
                score = 0
                if item["is_primary"]:
                    score += 100
                if item["is_up"]:
                    score += 50
                if item["ipv4"] != "N/A" and not item["ipv4"].startswith("Não conectado"):
                    score += 25
                return score

            candidates_wifi.sort(key=_score_wifi, reverse=True)
            result.append(candidates_wifi[0])

        # Fallback de segurança se nada passou no filtro mas há conexão ativa (ex: máquinas virtuais)
        if not result and primary_ip:
            try:
                stats_map = psutil.net_if_stats()
                for if_name, addr_list in psutil.net_if_addrs().items():
                    has_primary = any(a.family == socket.AF_INET and a.address == primary_ip for a in addr_list)
                    if has_primary:
                        mac_fb = "N/A"
                        for a in addr_list:
                            if hasattr(psutil, 'AF_LINK') and a.family == psutil.AF_LINK and a.address and a.address != "00:00:00:00:00:00":
                                mac_fb = a.address
                                break
                        st_fb = stats_map.get(if_name)
                        spd_fb = f"{st_fb.speed} Mbps" if st_fb and st_fb.speed > 0 else "Conectado"
                        is_wifi = any(w in if_name.lower() for w in WIFI_KEYWORDS)
                        result.append({
                            "name": if_name,
                            "category": "Rede Sem Fio (Wi-Fi)" if is_wifi else "Rede Principal (Ethernet)",
                            "type": "Wi-Fi" if is_wifi else "Ethernet",
                            "is_up": True,
                            "ipv4": primary_ip,
                            "mac": mac_fb,
                            "speed": spd_fb,
                            "is_primary": True
                        })
                        break
            except Exception:
                pass

        return result

    @classmethod
    def generate_text_report(cls):
        """Gera um relatório formatado em texto para auditoria ou chamados."""
        d = cls.get_full_asset_data()
        now = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
        lines = [
            "=" * 70,
            "               FICHA TÉCNICA DO ATIVO // SHOREKEEPER",
            "=" * 70,
            f"Data da Coleta: {now}",
            "",
            "--- IDENTIFICAÇÃO DO ATIVO ---",
            f"Nome do Dispositivo (Host) : {d['hostname']}",
            f"Tag do Equipamento (Service Tag) : {d.get('serial_number', 'N/A')}",
            f"Usuário Ativo              : {d['username']} (Domínio: {d['userdomain']})",
            f"Fabricante do Equipamento  : {d['manufacturer']}",
            f"Modelo do Equipamento      : {d['model']}",
            f"Família / SKU              : {d['family']} / {d['sku']}",
            f"Tipo de Chassi             : {d['chassis_type']}",
            f"Identificador (MachineGuid): {d['machine_guid']}",
            "",
            "--- SISTEMA OPERACIONAL ---",
            f"Edição do Windows          : {d['os_display']}",
            f"Build do SO                : {d['os_build']}",
            f"Arquitetura                : {d['os_arch']}",
            "",
            "--- PLACA-MÃE & BIOS ---",
            f"Fabricante da Placa-Mãe    : {d['motherboard_mfg']}",
            f"Modelo da Placa-Mãe        : {d['motherboard_prod']} (Ver: {d['motherboard_ver']})",
            f"Fornecedor da BIOS         : {d['bios_vendor']}",
            f"Versão e Data da BIOS      : {d['bios_version']} ({d['bios_date']})",
            "",
            "--- PROCESSAMENTO & MEMÓRIA ---",
            f"Processador (CPU)          : {d['cpu_name']}",
            f"Núcleos / Threads          : {d['cpu_cores_phys']} Físicos / {d['cpu_cores_log']} Lógicos",
            f"Memória RAM Total          : {d['ram_total_str']}",
            f"Adaptadores de Vídeo (GPU) : {', '.join(d['gpus'])}",
            "",
            "--- ARMAZENAMENTO LOCAL ---"
        ]
        for disk in d['disks']:
            lines.append(f"• {disk.get('display_name', disk['device'])} [{disk['fstype']}]: Total {format_bytes(disk['total'])} | Usado {format_bytes(disk['used'])} | Livre {format_bytes(disk['free'])} ({100 - disk['percent']:.1f}% livre)")

        lines.extend([
            "",
            "--- CONECTIVIDADE & REDE ---"
        ])
        for iface in d['net_interfaces']:
            lines.append(f"• [{iface.get('category', 'Rede')}] {iface['name']} (Status: {'Conectado' if iface['is_up'] else 'Desconectado'}): IPv4: {iface['ipv4']} | MAC: {iface['mac']} | Velocidade: {iface.get('speed', 'Auto')}")

        # Seção 5: Saúde Térmica, Energia, Estabilidade & SMART
        try:
            gpu = ThermalAndHealthCollector.get_gpu_telemetry()
            pwr = ThermalAndHealthCollector.get_power_plan_info()
            whea = ThermalAndHealthCollector.get_whea_and_stability()
            smart = ThermalAndHealthCollector.get_nvme_smart_health()
            lines.extend([
                "",
                "--- SAÚDE TÉRMICA, ENERGIA & SMART ---",
                f"Plano de Energia           : {pwr.get('name', 'N/A')} (CPU Mín {pwr.get('min_pct', '--')}% / Máx {pwr.get('max_pct', '--')}%)",
                f"Estabilidade (24h)         : WHEA={whea.get('whea_24h', 0)} erro(s) | Kernel-Power 41={whea.get('kp41_24h', 0)}",
            ])
            if gpu and gpu.get("temp_c") is not None:
                lines.append(f"Telemetria GPU             : {gpu['name']} | {gpu['temp_c']:.1f} °C | Fan {gpu.get('fan_pct', '--')}% | {gpu.get('power_w', '--')} W")
            for sd in smart:
                t_s = f"{sd['temp_c']} °C" if sd.get("temp_c") else "N/A"
                w_s = f"{sd['wear_pct']}%" if sd.get("wear_pct") is not None else "N/A"
                lines.append(f"• SMART {sd['name']} ({sd.get('media', 'Disk')} {sd.get('size_gb', 0)} GB): {sd.get('health', 'N/A')} | Temp {t_s} | Desgaste {w_s}")
        except Exception:
            pass

        lines.extend([
            "=" * 70,
            "Gerado por Shorekeeper Asset Control System.",
            "=" * 70
        ])
        return "\n".join(lines)

    @classmethod
    def generate_html_report(cls):
        """Gera um relatório formal e executivo da ficha técnica do ativo para PDF/impressão."""
        d = cls.get_full_asset_data()
        now_str = datetime.now().strftime("%d/%m/%Y às %H:%M:%S")

        boot = psutil.boot_time()
        uptime_delta = datetime.now() - datetime.fromtimestamp(boot)
        uptime_str = str(uptime_delta).split('.')[0]

        report_sig = hashlib.sha256(f"{d['machine_guid']}_{d.get('serial_number')}_{now_str}".encode()).hexdigest()[:12].upper()
        esc = lambda v: html.escape(str(v if v is not None else "N/A"))
        gpus_str = esc(" | ".join(d.get('gpus', [])) if d.get('gpus') else "Adaptador de Vídeo Padrão")

        # Tabela de Discos (formato tabular corporativo limpo, sem redundância)
        disks_rows = []
        for disk in d.get('disks', []):
            pct = disk.get('percent', 0)
            pill_class = "pill-danger" if pct > 90 else ("pill-warn" if pct > 75 else "pill-normal")
            status_lbl = "Crítico" if pct > 90 else ("Atenção" if pct > 75 else "Normal")
            display_dev = esc(disk.get('display_name', disk.get('device', 'N/A')))
            disks_rows.append(f"""
            <tr>
              <td style="font-weight:700; color:#0369A1;">{display_dev}</td>
              <td>{esc(disk.get('fstype', 'N/A'))}</td>
              <td style="text-align:right;">{esc(format_bytes(disk.get('total', 0)))}</td>
              <td style="text-align:right;">{esc(format_bytes(disk.get('used', 0)))}</td>
              <td style="text-align:right; font-weight:600; color:#059669;">{esc(format_bytes(disk.get('free', 0)))}</td>
              <td style="text-align:right;">{pct:.1f}%</td>
              <td style="text-align:center;"><span class="status-pill {pill_class}">{status_lbl}</span></td>
            </tr>
            """)
        disks_rendered = "\n".join(disks_rows) if disks_rows else "<tr><td colspan='7' style='text-align:center; color:#64748B;'>Nenhuma unidade de disco detectada.</td></tr>"

        # Tabela de Rede (exclusivamente placa principal cabeada e Wi-Fi)
        net_rows = []
        for iface in d.get('net_interfaces', []):
            category = esc(iface.get('category', iface.get('type', 'Rede')))
            is_up = iface.get('is_up', False)
            pill_class = "pill-normal" if is_up else "pill-offline"
            status_text = "Conectado" if is_up else "Desconectado"
            ipv4_val = iface.get('ipv4', 'N/A')
            if not is_up and ipv4_val in ("N/A", "", "None"):
                ipv4_val = "Não conectado (Sem rede Wi-Fi)" if iface.get('type') == 'Wi-Fi' else "Não conectado (Cabo desconectado)"
            net_rows.append(f"""
            <tr>
              <td style="font-weight:700; color:#0369A1;">{category}</td>
              <td style="font-weight:600;">{esc(iface.get('name', 'N/A'))}</td>
              <td style="font-family:Consolas, monospace;">{esc(ipv4_val)}</td>
              <td style="font-family:Consolas, monospace;">{esc(iface.get('mac', 'N/A'))}</td>
              <td style="text-align:center;">{esc(iface.get('speed', 'Auto'))}</td>
              <td style="text-align:center;"><span class="status-pill {pill_class}">{status_text}</span></td>
            </tr>
            """)
        net_rendered = "\n".join(net_rows) if net_rows else "<tr><td colspan='6' style='text-align:center; color:#64748B;'>Nenhuma interface essencial detectada.</td></tr>"

        # Seção 5: Saúde Térmica, Energia, WHEA & SMART/NVMe
        try:
            gpu_info = ThermalAndHealthCollector.get_gpu_telemetry()
            pwr_info = ThermalAndHealthCollector.get_power_plan_info()
            whea_info = ThermalAndHealthCollector.get_whea_and_stability()
            smart_disks = ThermalAndHealthCollector.get_nvme_smart_health()
        except Exception:
            gpu_info, pwr_info, whea_info, smart_disks = None, {}, {"whea_24h": 0, "kp41_24h": 0}, []

        gpu_summary = (
            f"{gpu_info['name']} ({gpu_info['temp_c']:.0f} °C • Fan {gpu_info.get('fan_pct', '--')}% • {gpu_info.get('power_w', '--')} W)"
            if gpu_info and gpu_info.get("temp_c") is not None else "N/A"
        )
        pwr_summary = f"{pwr_info.get('name', 'N/A')} (Mín {pwr_info.get('min_pct', '--')}% / Máx {pwr_info.get('max_pct', '--')}%)"
        whea_ok = (whea_info.get("whea_24h", 0) == 0 and whea_info.get("kp41_24h", 0) == 0)
        whea_pill = "pill-normal" if whea_ok else "pill-danger"
        whea_text = f"Estável (WHEA: 0 • KP41: 0)" if whea_ok else f"Alertas 24h (WHEA: {whea_info.get('whea_24h', 0)} • KP41: {whea_info.get('kp41_24h', 0)})"

        smart_rows = []
        for sd in smart_disks:
            h_ok = str(sd.get("health", "")).lower() == "healthy"
            s_pill = "pill-normal" if h_ok else "pill-danger"
            t_txt = f"{sd['temp_c']} °C" if sd.get("temp_c") else "N/A"
            w_txt = f"{sd['wear_pct']}%" if sd.get("wear_pct") is not None else "N/A"
            smart_rows.append(f"""
            <tr>
              <td style="font-weight:700; color:#0369A1;">{esc(sd.get('name', 'N/A'))}</td>
              <td>{esc(sd.get('media', 'N/A'))}</td>
              <td style="text-align:right;">{esc(sd.get('size_gb', 0))} GB</td>
              <td style="text-align:center;">{esc(t_txt)}</td>
              <td style="text-align:center;">{esc(w_txt)}</td>
              <td style="text-align:center;"><span class="status-pill {s_pill}">{esc(sd.get('health', 'N/A'))}</span></td>
            </tr>
            """)
        smart_rendered = "\n".join(smart_rows) if smart_rows else "<tr><td colspan='6' style='text-align:center; color:#64748B;'>Sensores SMART indisponíveis sem privilégios administrativos.</td></tr>"

        html_doc = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
<meta charset="UTF-8">
<title>Ficha Técnica do Ativo - {esc(d['hostname'])}</title>
<style>
  @page {{
    size: A4 portrait;
    margin: 12mm 14mm 12mm 14mm;
  }}
  * {{
    box-sizing: border-box;
    -webkit-print-color-adjust: exact !important;
    print-color-adjust: exact !important;
  }}
  body {{
    background-color: #FFFFFF !important;
    color: #0F172A !important;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    margin: 0;
    padding: 0;
    font-size: 10.5px;
    line-height: 1.4;
  }}
  .doc-wrapper {{
    width: 100%;
    margin: 0 auto;
  }}
  /* Header Corporativo Executivo */
  .masthead {{
    background: linear-gradient(135deg, #0F172A 0%, #1E293B 100%);
    color: #FFFFFF;
    border-radius: 6px;
    padding: 14px 18px;
    margin-bottom: 14px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    box-shadow: 0 1px 3px rgba(0,0,0,0.1);
  }}
  .doc-title {{
    font-size: 16px;
    font-weight: 800;
    letter-spacing: 0.6px;
    color: #FFFFFF;
    text-transform: uppercase;
    margin: 0;
  }}
  .doc-sub {{
    font-size: 9.5px;
    color: #38BDF8;
    font-weight: 600;
    letter-spacing: 0.5px;
    text-transform: uppercase;
    margin-top: 3px;
  }}
  .masthead-meta {{
    text-align: right;
    font-family: Consolas, monospace;
    font-size: 9.5px;
    color: #CBD5E1;
    line-height: 1.45;
  }}
  .tag-badge {{
    display: inline-block;
    background-color: #0284C7;
    color: #FFFFFF;
    font-family: Consolas, monospace;
    font-weight: 800;
    font-size: 10px;
    padding: 2px 7px;
    border-radius: 4px;
    letter-spacing: 0.5px;
    margin-bottom: 3px;
  }}
  /* Seções */
  .section-header {{
    font-size: 10.5px;
    font-weight: 700;
    color: #0F172A;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    border-left: 4px solid #0284C7;
    padding-left: 8px;
    margin: 12px 0 6px 0;
    display: flex;
    align-items: center;
    break-after: avoid;
  }}
  table {{ break-inside: avoid; }}
  /* Tabelas */
  table.doc-table, table.data-table {{
    width: 100%;
    border-collapse: collapse;
    margin-bottom: 10px;
    background-color: #FFFFFF;
    border: 1px solid #CBD5E1;
  }}
  table.doc-table td {{
    padding: 5px 8px;
    border: 1px solid #E2E8F0;
    font-size: 10px;
  }}
  table.doc-table td.col-lbl {{
    color: #475569;
    font-weight: 600;
    width: 18%;
    background-color: #F8FAFC;
    border-right: 1px solid #E2E8F0;
  }}
  table.doc-table td.col-val {{
    color: #0F172A;
    font-family: Consolas, monospace;
    font-size: 10px;
  }}
  .tag-val {{
    color: #0284C7;
    font-weight: 800;
    letter-spacing: 0.5px;
  }}
  /* Data Tables (Discos & Rede) */
  table.data-table th {{
    background-color: #F1F5F9;
    color: #334155;
    font-weight: 700;
    font-size: 9px;
    text-transform: uppercase;
    letter-spacing: 0.4px;
    padding: 6px 8px;
    border: 1px solid #CBD5E1;
    text-align: left;
  }}
  table.data-table td {{
    padding: 5px 8px;
    border: 1px solid #E2E8F0;
    font-size: 9.5px;
    color: #1E293B;
  }}
  table.data-table tr:nth-child(even) {{
    background-color: #F8FAFC;
  }}
  /* Status Pills */
  .status-pill {{
    display: inline-block;
    padding: 2px 7px;
    border-radius: 9999px;
    font-size: 8.5px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.3px;
  }}
  .pill-normal {{
    background-color: #DEF7EC;
    color: #03543F;
    border: 1px solid #BCF0DA;
  }}
  .pill-warn {{
    background-color: #FEF08A;
    color: #854D0E;
    border: 1px solid #FDE047;
  }}
  .pill-danger {{
    background-color: #FDE8E8;
    color: #9B1C1C;
    border: 1px solid #F8B4B4;
  }}
  .pill-offline {{
    background-color: #F1F5F9;
    color: #64748B;
    border: 1px solid #CBD5E1;
  }}
  /* Rodapé */
  .doc-footer {{
    border-top: 1px solid #E2E8F0;
    margin-top: 14px;
    padding-top: 7px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    color: #64748B;
    font-size: 8.5px;
  }}
  .footer-auth {{
    font-family: Consolas, monospace;
    color: #475569;
    font-weight: 600;
  }}
</style>
</head>
<body>
<div class="doc-wrapper">
  <!-- Masthead -->
  <div class="masthead">
    <div>
      <div class="doc-title">{IconBank.inline_svg('sparkles', 16, '#38BDF8')}FICHA TÉCNICA E AUDITORIA DO ATIVO</div>
      <div class="doc-sub">Shorekeeper IT Asset Management &amp; Control System v4.0</div>
    </div>
    <div class="masthead-meta">
      <div><span class="tag-badge">{IconBank.inline_svg('tag', 10, '#FFFFFF')}TAG: {esc(d.get('serial_number', 'N/A'))}</span></div>
      <div><strong>Documento:</strong> SHK-DOC-{report_sig}</div>
      <div><strong>Data de Emissão:</strong> {esc(now_str)}</div>
      <div><strong>Tempo de Atividade (Uptime):</strong> {esc(uptime_str)}</div>
    </div>
  </div>

  <!-- 1. Identificação Geral & Sistema -->
  <div class="section-header">{IconBank.inline_svg('brand_windows', 13, '#0284C7')}1. IDENTIFICAÇÃO DO DISPOSITIVO &amp; SISTEMA OPERACIONAL</div>
  <table class="doc-table">
    <tr>
      <td class="col-lbl">Tag (Service Tag)</td>
      <td class="col-val"><span class="tag-val">{esc(d.get('serial_number', 'N/A'))}</span></td>
      <td class="col-lbl">Nome do Host</td>
      <td class="col-val" style="font-weight:700;">{esc(d['hostname'])}</td>
    </tr>
    <tr>
      <td class="col-lbl">Fabricante</td>
      <td class="col-val">{esc(d['manufacturer'])}</td>
      <td class="col-lbl">Usuário / Domínio</td>
      <td class="col-val">{esc(d['username'])} @ {esc(d['userdomain'])}</td>
    </tr>
    <tr>
      <td class="col-lbl">Modelo</td>
      <td class="col-val">{esc(d['model'])}</td>
      <td class="col-lbl">Sistema Operacional</td>
      <td class="col-val">{esc(d['os_display'])}</td>
    </tr>
    <tr>
      <td class="col-lbl">Tipo de Chassi</td>
      <td class="col-val">{esc(d['chassis_type'])}</td>
      <td class="col-lbl">Build / Arquitetura</td>
      <td class="col-val">Build {esc(d['os_build'])} ({esc(d['os_arch'])})</td>
    </tr>
    <tr>
      <td class="col-lbl">Placa-Mãe</td>
      <td class="col-val">{esc(d['motherboard_mfg'])} {esc(d['motherboard_prod'])}</td>
      <td class="col-lbl">Machine GUID</td>
      <td class="col-val" style="font-size:9.5px;">{esc(d['machine_guid'])}</td>
    </tr>
    <tr>
      <td class="col-lbl">Versão BIOS</td>
      <td class="col-val">{esc(d['bios_version'])} ({esc(d['bios_date'])})</td>
      <td class="col-lbl">Fornecedor BIOS</td>
      <td class="col-val">{esc(d['bios_vendor'])}</td>
    </tr>
  </table>

  <!-- 2. Hardware & Processamento -->
  <div class="section-header">{IconBank.inline_svg(detect_cpu_brand(d.get('cpu_name', ''))[0], 13, '#0284C7')}2. ESPECIFICAÇÕES DE HARDWARE &amp; PROCESSAMENTO</div>
  <table class="doc-table">
    <tr>
      <td class="col-lbl" style="width:20%;">Processador (CPU)</td>
      <td class="col-val" style="font-weight:700;">{esc(d['cpu_name'])}</td>
      <td class="col-lbl" style="width:16%;">Núcleos</td>
      <td class="col-val">{d['cpu_cores_phys']} Físicos / {d['cpu_cores_log']} Lógicos</td>
    </tr>
    <tr>
      <td class="col-lbl">Memória RAM Total</td>
      <td class="col-val" style="font-weight:700; color:#0284C7;">{esc(d['ram_total_str'])}</td>
      <td class="col-lbl">Vídeo / GPU</td>
      <td class="col-val">{gpus_str}</td>
    </tr>
  </table>

  <!-- 3. Armazenamento Local -->
  <div class="section-header">{IconBank.inline_svg('harddrive', 13, '#0284C7')}3. UNIDADES DE ARMAZENAMENTO LOCAL</div>
  <table class="data-table">
    <thead>
      <tr>
        <th style="width:20%;">Unidade / Volume</th>
        <th style="width:14%;">Sistema Arq.</th>
        <th style="width:16%; text-align:right;">Capacidade Total</th>
        <th style="width:14%; text-align:right;">Espaço Usado</th>
        <th style="width:14%; text-align:right;">Espaço Livre</th>
        <th style="width:10%; text-align:right;">% Ocupação</th>
        <th style="width:12%; text-align:center;">Status</th>
      </tr>
    </thead>
    <tbody>
      {disks_rendered}
    </tbody>
  </table>

  <!-- 4. Rede & Conectividade -->
  <div class="section-header">{IconBank.inline_svg('globe', 13, '#0284C7')}4. CONECTIVIDADE &amp; ADAPTADORES DE REDE DO DISPOSITIVO</div>
  <table class="data-table">
    <thead>
      <tr>
        <th style="width:25%;">Tipo de Interface</th>
        <th style="width:22%;">Nome do Adaptador</th>
        <th style="width:18%;">Endereço IPv4</th>
        <th style="width:18%;">Endereço Físico (MAC)</th>
        <th style="width:10%; text-align:center;">Velocidade</th>
        <th style="width:7%; text-align:center;">Estado</th>
      </tr>
    </thead>
    <tbody>
      {net_rendered}
    </tbody>
  </table>

  <!-- 5. Saúde Térmica, Estabilidade & SMART -->
  <div class="section-header">{IconBank.inline_svg('thermometer', 13, '#0284C7')}5. SAÚDE TÉRMICA, ENERGIA, ESTABILIDADE &amp; DISCOS FÍSICOS (SMART)</div>
  <table class="doc-table">
    <tr>
      <td class="col-lbl">Plano de Energia</td>
      <td class="col-val">{esc(pwr_summary)}</td>
      <td class="col-lbl">Estabilidade (24h)</td>
      <td class="col-val"><span class="status-pill {whea_pill}">{esc(whea_text)}</span></td>
    </tr>
    <tr>
      <td class="col-lbl">Telemetria GPU</td>
      <td class="col-val" colspan="3">{esc(gpu_summary)}</td>
    </tr>
  </table>
  <table class="data-table">
    <thead>
      <tr>
        <th style="width:36%;">Modelo do Disco Físico</th>
        <th style="width:12%;">Tipo</th>
        <th style="width:14%; text-align:right;">Capacidade</th>
        <th style="width:12%; text-align:center;">Temperatura</th>
        <th style="width:12%; text-align:center;">Desgaste</th>
        <th style="width:14%; text-align:center;">Saúde SMART</th>
      </tr>
    </thead>
    <tbody>
      {smart_rendered}
    </tbody>
  </table>

  <!-- Rodapé -->
  <div class="doc-footer">
    <div class="footer-note">
      Relatório de auditoria técnica consolidado pelo Shorekeeper Asset Control System para inventário e conformidade.
    </div>
    <div class="footer-auth">
      AUTENTICIDADE: SHA256-REF-{report_sig}
    </div>
  </div>
</div>
</body>
</html>
"""
        return html_doc

    @classmethod
    def find_browser_for_pdf(cls):
        """Localiza Microsoft Edge, Google Chrome ou Brave via caminhos padrão, Registro e PATH."""
        candidates = [
            os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe"),
            os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
            os.path.expandvars(r"%ProgramFiles%\BraveSoftware\Brave-Browser\Application\brave.exe"),
            os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"),
        ]
        for exe_name in ("msedge.exe", "chrome.exe", "brave.exe"):
            for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
                reg_path = cls.get_reg_value(
                    hive,
                    rf"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\{exe_name}",
                    "",
                    ""
                )
                if reg_path:
                    candidates.append(reg_path.strip('"'))
            which_path = shutil.which(exe_name)
            if which_path:
                candidates.append(which_path)

        for c in candidates:
            if c and os.path.isfile(c):
                return c
        return None

    @classmethod
    def generate_pdf_report(cls, output_pdf_path):
        """
        Gera a ficha técnica do ativo em formato PDF corporativo executivo em folha A4.
        Utiliza Edge/Chrome/Brave headless com URI file:/// (suporte total a caminhos com acentos/espaços).
        Retorna (sucesso: bool, mensagem: str, caminho_final: str).
        """
        output_pdf_path = os.path.abspath(output_pdf_path)
        html_content = cls.generate_html_report()
        browser_exe = cls.find_browser_for_pdf()

        temp_dir = tempfile.gettempdir()
        run_id = uuid.uuid4().hex[:10]
        temp_html = os.path.join(temp_dir, f"shorekeeper_report_{run_id}.html")
        temp_profile = os.path.join(temp_dir, f"sk_pdf_profile_{run_id}")

        try:
            with open(temp_html, "w", encoding="utf-8") as f:
                f.write(html_content)

            if browser_exe:
                out_dir = os.path.dirname(output_pdf_path)
                if out_dir and not os.path.exists(out_dir):
                    os.makedirs(out_dir, exist_ok=True)

                html_uri = Path(temp_html).resolve().as_uri()
                for headless_flag in ("--headless=new", "--headless"):
                    edge_args = [
                        browser_exe,
                        "--do-not-de-elevate",
                        headless_flag,
                        "--disable-gpu",
                        f"--user-data-dir={temp_profile}",
                        "--no-sandbox",
                        "--no-first-run",
                        "--no-default-browser-check",
                        "--no-pdf-header-footer",
                        "--run-all-compositor-stages-before-draw",
                        f"--print-to-pdf={output_pdf_path}",
                        html_uri
                    ]
                    try:
                        subprocess.run(
                            edge_args,
                            capture_output=True,
                            text=True,
                            encoding="utf-8",
                            errors="replace",
                            timeout=35,
                            creationflags=NO_WINDOW_FLAGS
                        )
                    except Exception:
                        pass

                    if os.path.isfile(output_pdf_path) and os.path.getsize(output_pdf_path) > 0:
                        return True, "Ficha técnica em PDF gerada com sucesso!", output_pdf_path

            # Fallback: Se nenhum navegador Chromium estiver presente ou falhar, salva como HTML de alta fidelidade
            fallback_html = output_pdf_path
            if fallback_html.lower().endswith(".pdf"):
                fallback_html = fallback_html[:-4] + ".html"

            with open(fallback_html, "w", encoding="utf-8") as f:
                f.write(html_content)

            return False, f"Nenhum navegador compatível (Edge/Chrome/Brave) pôde gerar o PDF diretamente.\nA ficha técnica estilizada foi salva em HTML em:\n{fallback_html}", fallback_html

        except Exception as e:
            return False, f"Falha ao gerar relatório: {e}", output_pdf_path
        finally:
            try:
                if os.path.exists(temp_html):
                    os.remove(temp_html)
                if os.path.exists(temp_profile):
                    shutil.rmtree(temp_profile, ignore_errors=True)
            except Exception:
                pass


# ==============================================================================
# 2.5. MOTOR DE ANÁLISE TÉRMICA, SAÚDE NVMe/SMART, ESTABILIDADE & REDE AVANÇADA
# ==============================================================================

class ThermalAndHealthCollector:
    """Coleta sensores térmicos (CPU/GPU/NVMe), planos de energia, WHEA e processos vilões."""

    POWER_PLANS = {
        "balanced": ("381b4222-f694-41f0-9685-ff5bb260df2e", "Equilibrado"),
        "high_perf": ("8c5e7fda-e8bf-4a96-9a85-a6e23a8c635c", "Alto Desempenho"),
        "power_saver": ("a1841308-3541-4fab-bc81-f71556f20b4a", "Economia de Energia"),
    }

    @staticmethod
    def _read_hwinfo_shm():
        """Lê sensores de CPU/GPU via memória compartilhada oficial do HWiNFO64 se ativo."""
        result = {"cpu_temp": None, "cpu_label": "", "gpu_temp": None, "gpu_name": "", "fans": []}
        try:
            hdr_map = mmap.mmap(-1, 44, tagname="Global\\HWiNFO_SENS_SM2", access=mmap.ACCESS_READ)
            hdr = hdr_map.read(44)
            hdr_map.close()
            sig, _ver, _rev, _pt, off_s, sz_s, num_s, off_r, sz_r, num_r = struct.unpack("<4sIIqIIIIII", hdr)
            if sig != b"HWiS" or num_r == 0 or sz_r < 316:
                return result
            total = max(off_s + sz_s * num_s, off_r + sz_r * num_r)
            if total <= 44 or total > 16 * 1024 * 1024:
                return result
            full_map = mmap.mmap(-1, total, tagname="Global\\HWiNFO_SENS_SM2", access=mmap.ACCESS_READ)
            buf = full_map.read(total)
            full_map.close()

            sensors = {}
            for i in range(num_s):
                base = off_s + i * sz_s
                orig = buf[base + 8:base + 136].split(b"\x00", 1)[0].decode("latin-1", "replace")
                user = buf[base + 136:base + 264].split(b"\x00", 1)[0].decode("latin-1", "replace")
                sensors[i] = user or orig

            for i in range(num_r):
                base = off_r + i * sz_r
                r_type, s_idx, _r_id = struct.unpack_from("<III", buf, base)
                lbl_orig = buf[base + 12:base + 140].split(b"\x00", 1)[0].decode("latin-1", "replace")
                lbl_user = buf[base + 140:base + 268].split(b"\x00", 1)[0].decode("latin-1", "replace")
                val = struct.unpack_from("<d", buf, base + 284)[0]
                label = lbl_user or lbl_orig
                low = label.lower()
                sname = sensors.get(s_idx, "")

                if r_type == 1 and 5.0 < val < 125.0:
                    if result["cpu_temp"] is None and any(k in low for k in ("tctl/tdie", "cpu package", "cpu (tctl", "core max", "package")):
                        if "gpu" not in sname.lower():
                            result["cpu_temp"] = round(val, 1)
                            result["cpu_label"] = label
                    elif result["gpu_temp"] is None and "gpu temperature" in low:
                        result["gpu_temp"] = round(val, 1)
                        result["gpu_name"] = sname
                elif r_type == 3 and 100.0 < val < 12000.0:
                    result["fans"].append((label, int(round(val))))
        except Exception:
            pass
        return result

    @classmethod
    def get_cpu_temperature(cls):
        """
        Tenta ler temperatura da CPU de forma multi-fonte e segura:
        1. HWiNFO64 Shared Memory (se aberto)
        2. LibreHardwareMonitor / OpenHardwareMonitor WMI (se aberto)
        3. ACPI Thermal Zone (notebooks e placas-mãe compatíveis)
        """
        # 1. HWiNFO64 Shared Memory
        hw = cls._read_hwinfo_shm()
        if hw["cpu_temp"] is not None:
            return {"temp_c": hw["cpu_temp"], "source": "HWiNFO64", "label": hw["cpu_label"]}

        # 2. LibreHardwareMonitor / OpenHardwareMonitor WMI
        ps_lhm = (
            "foreach ($ns in @('root\\LibreHardwareMonitor','root\\OpenHardwareMonitor')) { "
            "  try { "
            "    $s = Get-CimInstance -Namespace $ns -ClassName Sensor -ErrorAction Stop | "
            "      Where-Object { $_.SensorType -eq 'Temperature' -and $_.Value -gt 5 -and $_.Value -lt 125 -and $_.Name -match 'Tctl|Tdie|Package|CPU Core|Core Average' } | "
            "      Select-Object -First 1; "
            "    if ($s) { Write-Output ($ns.Split('\\')[1] + '|' + $s.Name + '|' + [math]::Round($s.Value,1)); break } "
            "  } catch {} "
            "}"
        )
        out_lhm = run_powershell(ps_lhm, timeout=4)
        if out_lhm and "|" in out_lhm:
            parts = out_lhm.splitlines()[0].split("|")
            if len(parts) >= 3:
                try:
                    return {"temp_c": float(parts[2].replace(",", ".")), "source": parts[0], "label": parts[1]}
                except Exception:
                    pass

        # 3. ACPI Thermal Zone WMI (notebooks / placas compatíveis)
        ps_acpi = (
            "try { "
            "  $z = Get-CimInstance -Namespace root\\WMI -ClassName MSAcpi_ThermalZoneTemperature -ErrorAction Stop | "
            "    Select-Object -First 1; "
            "  if ($z -and $z.CurrentTemperature -gt 2732) { "
            "    Write-Output ([math]::Round(($z.CurrentTemperature / 10.0) - 273.15, 1)) "
            "  } "
            "} catch {}"
        )
        out_acpi = run_powershell(ps_acpi, timeout=3)
        if out_acpi:
            try:
                val = float(out_acpi.splitlines()[0].replace(",", "."))
                if 5.0 < val < 120.0:
                    return {"temp_c": val, "source": "ACPI/WMI", "label": "Zona Térmica ACPI"}
            except Exception:
                pass

        return {"temp_c": None, "source": "Indisponível (Desktop sem HWiNFO/LHM)", "label": "Requer HWiNFO64 ou LHM"}

    @classmethod
    def get_gpu_telemetry(cls):
        """Lê telemetria em tempo real da GPU (NVIDIA via nvidia-smi nativo, ou fallback HWiNFO)."""
        if shutil.which("nvidia-smi"):
            out = silent_check_output(
                "nvidia-smi --query-gpu=name,temperature.gpu,fan.speed,power.draw,utilization.gpu,memory.used,memory.total --format=csv,noheader,nounits",
                timeout=4
            )
            if out:
                first = out.splitlines()[0]
                parts = [p.strip() for p in first.split(",")]
                if len(parts) >= 7:
                    def _f(v):
                        try:
                            return float(v)
                        except Exception:
                            return None
                    return {
                        "name": parts[0],
                        "temp_c": _f(parts[1]),
                        "fan_pct": _f(parts[2]),
                        "power_w": _f(parts[3]),
                        "util_pct": _f(parts[4]),
                        "vram_used_mb": _f(parts[5]),
                        "vram_total_mb": _f(parts[6]),
                        "source": "NVIDIA-SMI",
                    }

        hw = cls._read_hwinfo_shm()
        if hw["gpu_temp"] is not None:
            return {
                "name": hw["gpu_name"] or "GPU",
                "temp_c": hw["gpu_temp"],
                "fan_pct": None,
                "power_w": None,
                "util_pct": None,
                "vram_used_mb": None,
                "vram_total_mb": None,
                "source": "HWiNFO64",
            }
        return None

    @classmethod
    def get_nvme_smart_health(cls):
        """Lê saúde física, temperatura e desgaste (Wear %) dos discos SSD/NVMe/HDD via Windows Storage."""
        ps = (
            "$items = @(Get-PhysicalDisk -ErrorAction SilentlyContinue | ForEach-Object { "
            "  $rel = $_ | Get-StorageReliabilityCounter -ErrorAction SilentlyContinue; "
            "  [PSCustomObject]@{ "
            "    name = $_.FriendlyName; "
            "    media = [string]$_.MediaType; "
            "    health = [string]$_.HealthStatus; "
            "    size_gb = [math]::Round($_.Size / 1GB, 0); "
            "    temp_c = if ($rel -and $rel.Temperature -gt 0) { [int]$rel.Temperature } else { $null }; "
            "    wear_pct = if ($rel -and $null -ne $rel.Wear) { [int]$rel.Wear } else { $null }; "
            "    hours = if ($rel -and $rel.PowerOnHours -gt 0) { [int]$rel.PowerOnHours } else { $null } "
            "  } "
            "}); "
            "if ($items.Count -gt 0) { ConvertTo-Json -InputObject $items -Compress }"
        )
        out = run_powershell(ps, timeout=6)
        if not out:
            return []
        try:
            parsed = json.loads(out)
            return parsed if isinstance(parsed, list) else [parsed]
        except Exception:
            return []

    @classmethod
    def get_power_plan_info(cls):
        """Lê o plano de energia ativo e os percentuais Mínimo/Máximo da CPU."""
        info = {"guid": "", "name": "Desconhecido", "min_pct": None, "max_pct": None}
        out = silent_check_output("powercfg /getactivescheme", timeout=3)
        if out:
            m_guid = re.search(r"([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})", out)
            m_name = re.search(r"\(([^)]+)\)", out)
            if m_guid:
                info["guid"] = m_guid.group(1).lower()
            if m_name:
                info["name"] = m_name.group(1).strip()

        for key, setting in (("min_pct", "PROCTHROTTLEMIN"), ("max_pct", "PROCTHROTTLEMAX")):
            q = silent_check_output(f"powercfg /query SCHEME_CURRENT SUB_PROCESSOR {setting}", timeout=3)
            if q:
                # Busca os dois últimos valores hexadecimais (AC e DC atuais)
                hex_vals = re.findall(r":\s*0x([0-9a-fA-F]+)", q)
                if len(hex_vals) >= 2:
                    try:
                        info[key] = int(hex_vals[-2], 16)
                    except Exception:
                        pass
        return info

    @classmethod
    def set_power_plan(cls, plan_key):
        """Alterna o plano de energia do Windows (balanced / high_perf / power_saver)."""
        entry = cls.POWER_PLANS.get(plan_key)
        if not entry:
            return False, "Plano inválido"
        guid, label = entry
        res = silent_run(f"powercfg /setactive {guid}", timeout=4)
        if res and res.returncode == 0:
            return True, f"Plano '{label}' ativado com sucesso."
        return False, "Plano não disponível neste dispositivo (pode estar oculto pelo fabricante)."

    @classmethod
    def get_whea_and_stability(cls):
        """Verifica erros de hardware WHEA-Logger e reinícios inesperados Kernel-Power 41 nas últimas 24h."""
        ps = (
            "$since = (Get-Date).AddHours(-24); "
            "$w = 0; $kp = 0; "
            "try { $w = @(Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-WHEA-Logger'; StartTime=$since} -ErrorAction Stop).Count } catch {} "
            "try { $kp = @(Get-WinEvent -FilterHashtable @{LogName='System'; ProviderName='Microsoft-Windows-Kernel-Power'; Id=41; StartTime=$since} -ErrorAction Stop).Count } catch {} "
            "Write-Output \"$w|$kp\""
        )
        out = run_powershell(ps, timeout=6)
        whea, kp41 = 0, 0
        if out and "|" in out:
            parts = out.splitlines()[0].split("|")
            try:
                whea = int(parts[0])
                kp41 = int(parts[1])
            except Exception:
                pass
        return {"whea_24h": whea, "kp41_24h": kp41}

    @classmethod
    def get_boost_and_idle_metrics(cls):
        """Obtém frequência real de boost (MHz), % de tempo ocioso (C-states) e flags de throttling."""
        freq_fallback = None
        try:
            f = psutil.cpu_freq()
            if f and f.current:
                freq_fallback = int(round(f.current))
        except Exception:
            pass

        ps = (
            "$set = (Get-Counter -ListSet '*Process*' -ErrorAction SilentlyContinue | "
            "  Select-Object -ExpandProperty CounterSetName | "
            "  Where-Object { $_ -match 'Informa.*Processador|Processor Information' } | Select-Object -First 1); "
            "if ($set) { "
            "  $s = (Get-Counter \"\\$set(_Total)\\*\" -SampleInterval 1 -MaxSamples 1 -ErrorAction SilentlyContinue).CounterSamples; "
            "  $real = ($s | Where-Object { $_.Path -match 'frequência real|actual frequency' } | Select-Object -First 1).CookedValue; "
            "  $perf = ($s | Where-Object { $_.Path -match '% de desempenho|% processor performance' } | Select-Object -First 1).CookedValue; "
            "  $base = ($s | Where-Object { $_.Path -match 'frequência do processador|processor frequency' } | Select-Object -First 1).CookedValue; "
            "  $idle = ($s | Where-Object { $_.Path -match '% de tempo ocioso|% idle time' } | Select-Object -First 1).CookedValue; "
            "  $thr  = ($s | Where-Object { $_.Path -match 'sinalizadores de limite|performance limit flags' } | Select-Object -First 1).CookedValue; "
            "  if (-not $real -and $base -and $perf) { $real = $base * ($perf / 100.0) } "
            "  [PSCustomObject]@{ real_mhz = if($real){[int][math]::Round($real)}else{$null}; idle_pct = if($null -ne $idle){[math]::Round($idle,1)}else{$null}; throttle_flags = if($null -ne $thr){[int]$thr}else{0} } | ConvertTo-Json -Compress "
            "}"
        )
        out = run_powershell(ps, timeout=6)
        data = {"real_mhz": freq_fallback, "idle_pct": None, "throttle_flags": 0}
        if out:
            try:
                parsed = json.loads(out)
                if parsed.get("real_mhz"):
                    data["real_mhz"] = parsed["real_mhz"]
                if parsed.get("idle_pct") is not None:
                    data["idle_pct"] = parsed["idle_pct"]
                data["throttle_flags"] = int(parsed.get("throttle_flags") or 0)
            except Exception:
                pass
        return data

    @classmethod
    def scan_thermal_culprits(cls, sample_sec=1.5):
        """Identifica processos travando threads em alto uso e impedindo a CPU de entrar em C-states."""
        cores = max(1, psutil.cpu_count(logical=True) or 1)
        snapshots = []
        for p in psutil.process_iter(["pid", "name"]):
            try:
                if p.info["pid"] in (0, None):
                    continue
                p.cpu_percent(None)
                snapshots.append(p)
            except Exception:
                pass

        time.sleep(sample_sec)
        culprits = []
        for p in snapshots:
            try:
                raw = p.cpu_percent(None)
                if raw < 3.0:
                    continue
                name = p.name() or "N/A"
                try:
                    exe_path = p.exe() or ""
                except Exception:
                    exe_path = ""
                try:
                    ram_mb = p.memory_info().rss / (1024 * 1024)
                except Exception:
                    ram_mb = 0.0
                severity = "crit" if raw >= 70.0 else ("warn" if raw >= 25.0 else "ok")
                culprits.append({
                    "pid": p.pid,
                    "name": name,
                    "exe": exe_path,
                    "thread_pct": round(raw, 1),
                    "total_pct": round(raw / cores, 1),
                    "ram_mb": round(ram_mb, 0),
                    "severity": severity,
                })
            except Exception:
                pass

        culprits.sort(key=lambda x: x["thread_pct"], reverse=True)
        return culprits[:10]

    @classmethod
    def build_thermal_recommendations(cls, asset_data, cpu_info, gpu_info, power_info, whea_info, culprits, disk_health):
        """Gera lista objetiva de insights com ícones para ações de melhoria térmica e estabilidade."""
        tips = []
        cpu_name = (asset_data.get("cpu_name") or "").upper()

        # 1. Processos travando thread em alta carga
        crit_procs = [c for c in culprits if c["severity"] == "crit"]
        warn_procs = [c for c in culprits if c["severity"] == "warn"]
        if crit_procs:
            names = ", ".join(f"{c['name']} ({c['thread_pct']:.0f}%)" for c in crit_procs[:2])
            tips.append(("🔴", CLR_DANGER, f"Thread travada impedindo repouso da CPU: {names}"))
        elif warn_procs:
            names = ", ".join(f"{c['name']} ({c['thread_pct']:.0f}%)" for c in warn_procs[:2])
            tips.append(("🟡", CLR_WARNING, f"Carga contínua em background: {names}"))
        else:
            tips.append(("🟢", CLR_SUCCESS, "Nenhum processo travando núcleos em background agora."))

        # 2. Plano de energia
        min_p = power_info.get("min_pct")
        if min_p is not None and min_p >= 50:
            tips.append(("⚡", CLR_WARNING, f"Estado Mínimo da CPU está em {min_p}% — troque para 'Equilibrado' (5%) para reduzir temperatura em idle."))
        else:
            tips.append(("🍃", CLR_SUCCESS, f"Plano de Energia '{power_info.get('name', 'N/A')}' adequado para repouso da CPU."))

        # 3. Estabilidade WHEA
        if whea_info.get("whea_24h", 0) > 0:
            tips.append(("🔴", CLR_DANGER, f"{whea_info['whea_24h']} erro(s) WHEA nas últimas 24h — reduza undervolt/Curve Optimizer ou overclock na BIOS."))
        else:
            tips.append(("🛡️", CLR_SUCCESS, "0 erros WHEA nas últimas 24h — estabilidade de hardware confirmada."))

        # 4. Dica específica para AMD X3D / Ryzen / GPU
        if "X3D" in cpu_name:
            tips.append(("❄️", CLR_ACCENT_BLUE, "Ryzen X3D detectado: PBO Curve Optimizer (-15 a -25) na BIOS reduz 8–12 °C sem perder desempenho."))
        if gpu_info and gpu_info.get("temp_c") is not None:
            gt = gpu_info["temp_c"]
            if gt <= 48:
                tips.append(("💨", CLR_SUCCESS, f"Fluxo de ar do gabinete excelente (GPU a apenas {gt:.0f} °C)."))
            elif gt >= 82:
                tips.append(("🔥", CLR_DANGER, f"GPU quente ({gt:.0f} °C) — verifique limpeza dos filtros e curva das ventoinhas."))

        # 5. Saúde SMART dos SSDs/NVMe
        for d in disk_health:
            if d.get("health", "").lower() not in ("healthy", ""):
                tips.append(("🚨", CLR_DANGER, f"Disco {d['name']} reporta status '{d['health']}' — faça backup imediato!"))
            elif d.get("temp_c") and d["temp_c"] >= 65:
                tips.append(("🌡️", CLR_WARNING, f"SSD/NVMe {d['name']} aquecido ({d['temp_c']} °C) — verifique dissipador."))
            elif d.get("wear_pct") is not None and d["wear_pct"] >= 80:
                tips.append(("⚠️", CLR_WARNING, f"Desgaste elevado no SSD {d['name']} ({d['wear_pct']}%)."))

        return tips

    @classmethod
    def get_network_gateway_dns(cls):
        """Retorna Gateway padrão e servidores DNS ativos da interface principal."""
        ps = (
            "$cfg = Get-NetIPConfiguration -ErrorAction SilentlyContinue | Where-Object { $_.IPv4DefaultGateway } | Select-Object -First 1; "
            "if ($cfg) { "
            "  [PSCustomObject]@{ "
            "    alias = $cfg.InterfaceAlias; "
            "    gateway = $cfg.IPv4DefaultGateway.NextHop; "
            "    dns = (($cfg.DNSServer | Where-Object { $_.AddressFamily -eq 2 } | Select-Object -ExpandProperty ServerAddresses) -join ', ') "
            "  } | ConvertTo-Json -Compress "
            "}"
        )
        out = run_powershell(ps, timeout=4)
        if out:
            try:
                return json.loads(out)
            except Exception:
                pass
        return {"alias": "N/A", "gateway": "N/A", "dns": "N/A"}

    @classmethod
    def get_public_ip(cls):
        """Consulta o IP público externo sob demanda (com timeout curto de 4s)."""
        for url in ("https://api.ipify.org", "https://icanhazip.com"):
            try:
                req = urllib.request.Request(url, headers={"User-Agent": "ShorekeeperAssetControl/3.5"})
                with urllib.request.urlopen(req, timeout=4) as resp:
                    ip = resp.read().decode("utf-8", errors="ignore").strip()
                    if ip:
                        return ip
            except Exception:
                continue
        return "Indisponível (Offline)"

    @classmethod
    def get_startup_apps(cls):
        """Lista aplicativos configurados para iniciar junto com o Windows (Registro HKCU/HKLM + Pasta Startup)."""
        items = []
        reg_sources = [
            (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", "👤 Usuário"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Run", "🖥️ Sistema"),
            (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Run", "🖥️ Sistema (32-bit)"),
        ]
        for hive, path, scope in reg_sources:
            try:
                with winreg.OpenKey(hive, path, 0, winreg.KEY_READ) as key:
                    i = 0
                    while True:
                        try:
                            name, val, _ = winreg.EnumValue(key, i)
                            items.append({
                                "name": name,
                                "command": str(val),
                                "scope": scope,
                                "kind": "reg",
                                "hive": hive,
                                "reg_path": path,
                            })
                            i += 1
                        except OSError:
                            break
            except Exception:
                pass

        # Pasta Startup do Usuário
        startup_dir = os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs\Startup")
        if os.path.isdir(startup_dir):
            try:
                for entry in os.scandir(startup_dir):
                    if entry.is_file() and entry.name.lower() != "desktop.ini":
                        items.append({
                            "name": entry.name,
                            "command": entry.path,
                            "scope": "📁 Pasta Inicializar",
                            "kind": "file",
                            "file_path": entry.path,
                        })
            except Exception:
                pass

        items.sort(key=lambda x: x["name"].lower())
        return items


# ==============================================================================
# 2.8. AUDITOR DE INICIALIZAÇÃO DO WINDOWS (STARTUP MANAGER)
# ==============================================================================

class StartupManagerWindow(ctk.CTkToplevel):
    """Janela visual para auditar e remover itens da inicialização do Windows."""

    def __init__(self, parent):
        super().__init__(parent)
        self.title("Shorekeeper // Programas na Inicialização do Windows")
        self.minsize(720, 480)
        self.configure(fg_color=CLR_BG_DARK)
        apply_window_icon(self)
        self.transient(parent)
        center_window_on_screen(self, 860, 560)
        self.lift()
        self.focus_force()

        self.all_items = []

        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x", padx=18, pady=(16, 10))
        ico_start = IconBank.get("rocket", size=20, color=CLR_ACCENT_BLUE)
        ctk.CTkLabel(
            top,
            text=" INICIALIZAÇÃO DO WINDOWS",
            image=ico_start,
            compound="left",
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            text_color=CLR_ACCENT_BLUE
        ).pack(side="left")

        self.lbl_count = ctk.CTkLabel(top, text="0 itens", font=("Consolas", 11, "bold"), text_color=CLR_TEXT_MUTED)
        self.lbl_count.pack(side="right", padx=(10, 0))

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.pack(fill="x", padx=18, pady=(0, 10))
        self.search_entry = ctk.CTkEntry(bar, placeholder_text="Filtrar por nome ou caminho...", height=34, corner_radius=8, fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.search_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.search_entry.bind("<KeyRelease>", lambda e: self.render_items())

        ctk.CTkButton(
            bar, text=" Atualizar", image=IconBank.get("refresh", 14, CLR_TEXT_PRIMARY), compound="left",
            width=106, height=34, corner_radius=8, fg_color="#1E2A40", hover_color=CLR_ACCENT_HOVER,
            command=self.load_items
        ).pack(side="right")

        self.list_frame = ctk.CTkScrollableFrame(self, fg_color=CLR_SIDEBAR, corner_radius=10)
        self.list_frame.pack(fill="both", expand=True, padx=18, pady=(0, 18))

        self.load_items()

    def load_items(self):
        self.all_items = ThermalAndHealthCollector.get_startup_apps()
        self.lbl_count.configure(text=f"{len(self.all_items)} itens")
        self.render_items()

    def render_items(self):
        for w in self.list_frame.winfo_children():
            w.destroy()

        q = self.search_entry.get().strip().lower()
        filtered = [i for i in self.all_items if not q or q in i["name"].lower() or q in i["command"].lower()]
        if not filtered:
            ctk.CTkLabel(self.list_frame, text="Nenhum item encontrado.", text_color=CLR_TEXT_MUTED).pack(pady=24)
            return

        for item in filtered:
            row = ctk.CTkFrame(self.list_frame, fg_color=CLR_CARD, corner_radius=6, border_color=CLR_CARD_BORDER, border_width=1)
            row.pack(fill="x", pady=4, padx=4)

            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="left", fill="x", expand=True, padx=12, pady=8)

            head = ctk.CTkFrame(info, fg_color="transparent")
            head.pack(fill="x")
            ctk.CTkLabel(head, text=item["name"], font=("Segoe UI", 12, "bold"), text_color=CLR_TEXT_PRIMARY).pack(side="left")
            ctk.CTkLabel(head, text=item["scope"], font=("Consolas", 10), text_color=CLR_ACCENT_BLUE).pack(side="left", padx=10)

            cmd_short = item["command"] if len(item["command"]) <= 95 else item["command"][:92] + "..."
            ctk.CTkLabel(info, text=cmd_short, font=("Consolas", 10), text_color=CLR_TEXT_MUTED, anchor="w").pack(fill="x", pady=(2, 0))

            btns = ctk.CTkFrame(row, fg_color="transparent")
            btns.pack(side="right", padx=10, pady=8)
            ctk.CTkButton(
                btns, text="", image=IconBank.get("trash", 14, "#FCA5A5"), width=34, height=28,
                corner_radius=7, fg_color="#3A1C1C", hover_color=CLR_DANGER,
                command=lambda it=item: self.remove_item(it)
            ).pack(side="right")

    def remove_item(self, item):
        if not messagebox.askyesno(
            "Remover da Inicialização",
            f"Deseja remover '{item['name']}' da inicialização automática do Windows?\n\nEscopo: {item['scope']}",
            parent=self
        ):
            return
        try:
            if item["kind"] == "reg":
                with winreg.OpenKey(item["hive"], item["reg_path"], 0, winreg.KEY_SET_VALUE) as key:
                    winreg.DeleteValue(key, item["name"])
            else:
                os.remove(item["file_path"])
            self.load_items()
        except PermissionError:
            messagebox.showwarning("Permissão Necessária", "Este item pertence ao Sistema (HKLM) e requer execução como Administrador.", parent=self)
        except Exception as e:
            messagebox.showerror("Erro", f"Não foi possível remover:\n{e}", parent=self)


# ==============================================================================
# 3. GERENCIADOR DE ARMAZENAMENTO AVANÇADO (STORAGE MANAGER)
# ==============================================================================

class StorageManager(ctk.CTkToplevel):
    def __init__(self, parent):
        super().__init__(parent)

        self.title("Shorekeeper // Gerenciador de Armazenamento do Ativo")
        self.minsize(780, 500)
        self.configure(fg_color=CLR_BG_DARK)
        apply_window_icon(self)
        self.transient(parent)
        center_window_on_screen(self, 1080, 680)
        self.lift()
        self.focus_force()
        self.protocol("WM_DELETE_WINDOW", self.on_close)

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.executor = ThreadPoolExecutor(max_workers=4)
        self._closing = False
        self.caminho_atual = ""
        self.current_items_data = []
        self.max_size_in_folder = 1
        self.sort_desc = True
        self.folder_size_cache = {}
        self.nav_token = 0

        # Sidebar de Discos
        self.sidebar_frame = ctk.CTkFrame(self, width=260, corner_radius=0, fg_color=CLR_SIDEBAR)
        self.sidebar_frame.grid(row=0, column=0, sticky="nsew")
        self.sidebar_frame.grid_rowconfigure(2, weight=1)

        ctk.CTkLabel(
            self.sidebar_frame,
            text=" DISCOS",
            image=IconBank.get("harddrive", 18, CLR_ACCENT_BLUE),
            compound="left",
            font=ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            text_color=CLR_ACCENT_BLUE
        ).grid(row=0, column=0, padx=20, pady=(20, 10), sticky="w")

        self.refresh_btn = ctk.CTkButton(
            self.sidebar_frame,
            text=" Atualizar Unidades",
            image=IconBank.get("refresh", 14, CLR_TEXT_PRIMARY),
            compound="left",
            command=self.carregar_discos,
            fg_color="#1E2638",
            hover_color=CLR_ACCENT_HOVER,
            border_color="#304060",
            border_width=1,
            corner_radius=8
        )
        self.refresh_btn.grid(row=1, column=0, padx=15, pady=10, sticky="ew")

        self.scrollable_drives = ctk.CTkScrollableFrame(self.sidebar_frame, fg_color="transparent")
        self.scrollable_drives.grid(row=2, column=0, sticky="nsew", padx=10, pady=10)

        # Área Principal
        self.main_frame = ctk.CTkFrame(self, corner_radius=0, fg_color="transparent")
        self.main_frame.grid(row=0, column=1, sticky="nsew", padx=15, pady=15)
        self.main_frame.grid_rowconfigure(2, weight=1)
        self.main_frame.grid_columnconfigure(0, weight=1)

        # Barra de navegação e busca
        self.nav_frame = ctk.CTkFrame(self.main_frame, fg_color="transparent")
        self.nav_frame.grid(row=0, column=0, sticky="ew", pady=(0, 10))

        self.path_entry = ctk.CTkEntry(self.nav_frame, placeholder_text="Caminho do diretório...", height=38, font=("Consolas", 12), corner_radius=8, fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.path_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.path_entry.bind("<Return>", lambda e: self.navegar_entry())

        btn_go = ctk.CTkButton(self.nav_frame, text="Ir", width=56, height=38, corner_radius=8, command=self.navegar_entry, fg_color=CLR_ACCENT_BLUE, hover_color=CLR_ACCENT_HOVER, text_color="#06101B", font=("Segoe UI", 12, "bold"))
        btn_go.pack(side="left", padx=(0, 10))

        self.search_entry = ctk.CTkEntry(self.nav_frame, placeholder_text="Filtrar itens...", width=200, height=38, corner_radius=8, fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.search_entry.pack(side="right")
        self.search_entry.bind("<KeyRelease>", lambda e: self.filtrar_lista())

        # Cabeçalho da Lista
        self.header_frame = ctk.CTkFrame(self.main_frame, height=36, fg_color=CLR_CARD, corner_radius=6)
        self.header_frame.grid(row=1, column=0, sticky="ew", pady=(0, 5))

        ctk.CTkLabel(self.header_frame, text="Nome do Arquivo / Pasta", font=("Segoe UI", 12, "bold"), text_color=CLR_TEXT_MUTED).pack(side="left", padx=15)
        ctk.CTkLabel(self.header_frame, text="Ação", font=("Segoe UI", 12, "bold"), width=50, text_color=CLR_TEXT_MUTED).pack(side="right", padx=10)
        ctk.CTkButton(
            self.header_frame,
            text="Tamanho ↕",
            font=("Segoe UI", 12, "bold"),
            width=110,
            fg_color="transparent",
            text_color=CLR_ACCENT_BLUE,
            hover_color="#1E2638",
            command=self.alternar_ordenacao
        ).pack(side="right", padx=5)
        ctk.CTkLabel(self.header_frame, text="Tipo", font=("Segoe UI", 12, "bold"), width=80, text_color=CLR_TEXT_MUTED).pack(side="right", padx=10)

        # Lista com Scroll
        self.file_list = ctk.CTkScrollableFrame(self.main_frame, fg_color=CLR_SIDEBAR, corner_radius=6)
        self.file_list.grid(row=2, column=0, sticky="nsew")

        self.carregar_discos()
        sys_drive = SYSTEM_DRIVE + "\\"
        if os.path.exists(sys_drive):
            self.navegar(sys_drive)

    def safe_after(self, ms, fn):
        if self._closing:
            return
        def _wrapped():
            if not self._closing:
                try:
                    if self.winfo_exists():
                        fn()
                except Exception:
                    pass
        try:
            self.after(ms, _wrapped)
        except Exception:
            pass

    def on_close(self):
        self._closing = True
        self.nav_token += 1
        try:
            self.executor.shutdown(wait=False, cancel_futures=True)
        except Exception:
            pass
        self.destroy()

    def carregar_discos(self):
        for widget in self.scrollable_drives.winfo_children():
            widget.destroy()

        try:
            particoes = psutil.disk_partitions(all=False)
            for part in particoes:
                if 'cdrom' in part.opts or part.fstype == '':
                    continue
                try:
                    usage = psutil.disk_usage(part.mountpoint)
                    card = ctk.CTkFrame(self.scrollable_drives, fg_color=CLR_CARD, corner_radius=6, border_color=CLR_CARD_BORDER, border_width=1)
                    card.pack(fill="x", pady=6)

                    drive_title = f" Unidade {part.device}" if part.device == part.mountpoint else f" {part.device} ({part.mountpoint})"
                    btn = ctk.CTkButton(
                        card,
                        text=drive_title,
                        image=IconBank.get("harddrive", 15, CLR_ACCENT_BLUE),
                        compound="left",
                        command=lambda p=part.mountpoint: self.navegar(p),
                        anchor="w",
                        fg_color="transparent",
                        hover_color="#1E2638",
                        text_color=CLR_TEXT_PRIMARY,
                        font=ctk.CTkFont(family="Segoe UI", size=12, weight="bold")
                    )
                    btn.pack(fill="x", padx=8, pady=(8, 2))

                    progresso = ctk.CTkProgressBar(card, height=6, progress_color=CLR_ACCENT_BLUE)
                    progresso.pack(fill="x", padx=10, pady=4)
                    progresso.set(usage.percent / 100)

                    lbl = ctk.CTkLabel(
                        card,
                        text=f"{format_bytes(usage.free)} livres ({100 - usage.percent:.0f}%)",
                        font=("Segoe UI", 10),
                        text_color=CLR_TEXT_MUTED
                    )
                    lbl.pack(anchor="e", padx=10, pady=(0, 6))
                except PermissionError:
                    continue
        except Exception as e:
            ctk.CTkLabel(self.scrollable_drives, text=f"Erro: {e}", text_color=CLR_DANGER).pack()

    def navegar_entry(self):
        path = self.path_entry.get().strip()
        if len(path) == 2 and path[1] == ":":
            path += "\\"
        if os.path.exists(path) and os.path.isdir(path):
            self.navegar(os.path.normpath(path))
        else:
            messagebox.showwarning("Caminho Inválido", f"O diretório informado não foi encontrado:\n{path}", parent=self)

    def navegar(self, path):
        self.nav_token += 1
        current_token = self.nav_token
        self.caminho_atual = path

        self.path_entry.delete(0, "end")
        self.path_entry.insert(0, path)
        self.search_entry.delete(0, "end")

        for widget in self.file_list.winfo_children():
            widget.destroy()

        try:
            with os.scandir(path) as it:
                items = list(it)
        except Exception as e:
            ctk.CTkLabel(self.file_list, text=f"Acesso Negado ou Erro: {e}", text_color=CLR_DANGER).pack(pady=20)
            return

        pastas = []
        arquivos = []
        for i in items:
            try:
                if i.is_dir(follow_symlinks=False):
                    pastas.append(i)
                elif i.is_file(follow_symlinks=False):
                    arquivos.append(i)
            except Exception:
                continue

        pastas.sort(key=lambda x: x.name.lower())
        arquivos.sort(key=lambda x: x.name.lower())

        self.current_items_data = []
        self.max_size_in_folder = 1

        for a in arquivos:
            try:
                s = a.stat().st_size
            except Exception:
                s = 0
            if s > self.max_size_in_folder:
                self.max_size_in_folder = s
            self.current_items_data.append({'path': a.path, 'name': a.name, 'is_folder': False, 'size': s})

        for p in pastas:
            s = self.folder_size_cache.get(p.path, None)
            self.current_items_data.append({'path': p.path, 'name': p.name, 'is_folder': True, 'size': s})

        self.aplicar_ordenacao()

    def alternar_ordenacao(self):
        self.sort_desc = not self.sort_desc
        self.aplicar_ordenacao()

    def aplicar_ordenacao(self):
        self.current_items_data.sort(
            key=lambda x: (x.get('size') if x.get('size') is not None else -1),
            reverse=self.sort_desc
        )
        self.renderizar_lista(self.current_items_data)

    def filtrar_lista(self):
        query = self.search_entry.get().strip().lower()
        if not query:
            self.renderizar_lista(self.current_items_data)
        else:
            filtered = [item for item in self.current_items_data if query in item['name'].lower()]
            self.renderizar_lista(filtered)

    def renderizar_lista(self, items):
        for widget in self.file_list.winfo_children():
            widget.destroy()

        if self.caminho_atual:
            parent_dir = os.path.dirname(self.caminho_atual.rstrip("\\/"))
            if parent_dir and parent_dir != self.caminho_atual:
                btn_up = ctk.CTkButton(
                    self.file_list,
                    text="⬆ Voltar para Pasta Superior",
                    anchor="w",
                    fg_color="#162030",
                    hover_color="#1E2A40",
                    command=lambda: self.navegar(parent_dir),
                    height=32
                )
                btn_up.pack(fill="x", pady=2)

        for item in items:
            self.criar_linha(item['path'], item['name'], item['is_folder'], item.get('size'))

    def criar_linha(self, path, name, is_folder, size):
        row = ctk.CTkFrame(self.file_list, fg_color="transparent", height=32)
        row.pack(fill="x", pady=1)

        # Excluir
        btn_del = ctk.CTkButton(
            row,
            text="",
            image=IconBank.get("trash", 14, "#FCA5A5"),
            width=32,
            height=28,
            corner_radius=6,
            fg_color="#451A1A",
            hover_color=CLR_DANGER,
            command=lambda: self.excluir_item(path, is_folder)
        )
        btn_del.pack(side="right", padx=5)

        # Tamanho Label
        size_text = format_bytes(size) if size is not None else "Calculando..."
        lbl_size = ctk.CTkLabel(row, text=size_text, width=100, anchor="e", font=("Consolas", 11))
        lbl_size.pack(side="right", padx=5)

        # Tipo
        ext = "Pasta" if is_folder else (os.path.splitext(name)[1].lower() or "Arquivo")
        ctk.CTkLabel(row, text=ext, width=70, anchor="e", text_color=CLR_TEXT_MUTED, font=("Segoe UI", 10)).pack(side="right", padx=5)

        # Barra visual
        progress = ctk.CTkProgressBar(row, width=60, height=6, progress_color=CLR_ACCENT_BLUE)
        progress.pack(side="right", padx=5)
        ratio = 0
        if size and self.max_size_in_folder > 0:
            ratio = min(1.0, size / self.max_size_in_folder)
        progress.set(ratio)

        # Nome / Ação com ícone SVG
        if is_folder:
            btn_folder = ctk.CTkButton(
                row,
                text=f"  {name}",
                image=IconBank.get("folder", 15, CLR_WARNING),
                compound="left",
                anchor="w",
                fg_color="transparent",
                hover_color="#1E2638",
                text_color=CLR_TEXT_PRIMARY,
                command=lambda p=path: self.navegar(p)
            )
            btn_folder.pack(side="left", fill="x", expand=True)

            if size is None:
                token = self.nav_token
                self.executor.submit(self.async_calc_folder, path, lbl_size, progress, token)
        else:
            ctk.CTkLabel(
                row,
                text=f"  {name}",
                image=IconBank.get("file_pdf", 14, CLR_TEXT_MUTED),
                compound="left",
                anchor="w",
                padx=8,
                text_color=CLR_TEXT_PRIMARY
            ).pack(side="left", fill="x", expand=True)

    def async_calc_folder(self, path, lbl_widget, bar_widget, token):
        total = 0
        try:
            for root, dirs, files in os.walk(path):
                if self._closing or self.nav_token != token:
                    return
                for f in files:
                    try:
                        total += os.path.getsize(os.path.join(root, f))
                    except Exception:
                        pass
        except Exception:
            pass

        self.folder_size_cache[path] = total

        def _update():
            if not self._closing and self.nav_token == token and lbl_widget.winfo_exists():
                lbl_widget.configure(text=format_bytes(total))
                for item in self.current_items_data:
                    if item['path'] == path:
                        item['size'] = total
                        break
                if total > self.max_size_in_folder:
                    self.max_size_in_folder = total
                if self.max_size_in_folder > 0 and bar_widget.winfo_exists():
                    bar_widget.set(min(1.0, total / self.max_size_in_folder))

        self.safe_after(0, _update)

    def excluir_item(self, path, is_folder):
        norm = os.path.normcase(os.path.normpath(path))
        protected = {
            os.path.normcase(SYSTEM_DRIVE + "\\"),
            os.path.normcase(os.environ.get("SystemRoot", "C:\\Windows")),
            os.path.normcase(os.environ.get("ProgramFiles", "C:\\Program Files")),
        }
        if norm in protected or (len(norm) <= 3 and norm.endswith("\\")):
            messagebox.showerror(
                "Ação Bloqueada",
                f"Por segurança, não é permitido excluir uma unidade raiz ou diretório crítico do Windows:\n\n{path}",
                parent=self
            )
            return

        msg = f"Confirma a exclusão definitiva do item abaixo?\n\n{path}"
        if is_folder:
            msg += "\n\n(Atenção: Todos os arquivos e subpastas serão destruídos!)"
        if messagebox.askyesno("Excluir Item", msg, parent=self):
            if is_folder and not messagebox.askyesno(
                "Segunda Confirmação",
                f"Última confirmação: excluir PERMANENTEMENTE a pasta e todo o seu conteúdo?\n\n{path}",
                parent=self
            ):
                return
            try:
                if is_folder:
                    shutil.rmtree(path)
                    if path in self.folder_size_cache:
                        del self.folder_size_cache[path]
                else:
                    os.remove(path)
                self.navegar(self.caminho_atual)
            except Exception as e:
                messagebox.showerror("Erro ao Excluir", f"Não foi possível remover:\n{e}", parent=self)


# ==============================================================================
# 4. GERADOR DE COMANDOS SHUTDOWN & REBOOT PARA SERVIDORES
# ==============================================================================

class ShutdownCommandGeneratorWindow(ctk.CTkToplevel):
    """
    Calculadora e Geradora avançada de comandos de reinicialização e desligamento
    temporizados para servidores remotos e estações de trabalho (Windows CLI).
    """
    def __init__(self, parent):
        super().__init__(parent)

        self.title("Shorekeeper // Gerador de Comandos Shutdown / Reboot para Servidores")
        self.minsize(620, 500)
        self.configure(fg_color=CLR_BG_DARK)
        apply_window_icon(self)
        self.transient(parent)
        center_window_on_screen(self, 740, 640)
        self.lift()
        self.focus_force()

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self.main_scroll = ctk.CTkScrollableFrame(self, fg_color="transparent")
        self.main_scroll.grid(row=0, column=0, sticky="nsew", padx=20, pady=20)

        # Cabeçalho
        section_title(self.main_scroll, "server", "GERADOR SHUTDOWN / REBOOT", color=CLR_ACCENT_BLUE, font_size=15, pady=(0, 4))

        ctk.CTkLabel(
            self.main_scroll,
            text="Calcule segundos exatos (/t) para janelas de manutenção em servidores e estações.",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=CLR_TEXT_MUTED
        ).pack(anchor="w", pady=(0, 12))

        # Card Relógio Atual
        now_card = ctk.CTkFrame(self.main_scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        now_card.pack(fill="x", pady=(0, 10))
        head_now = ctk.CTkFrame(now_card, fg_color="transparent")
        head_now.pack(fill="x", padx=14, pady=10)
        ctk.CTkLabel(head_now, text=" Referência Atual:", image=IconBank.get("clock", 15, CLR_ACCENT_BLUE), compound="left", font=("Segoe UI", 11, "bold"), text_color=CLR_TEXT_MUTED).pack(side="left")
        self.lbl_clock_now = ctk.CTkLabel(head_now, text=datetime.now().strftime("%d/%m/%Y %H:%M:%S"), font=("Consolas", 14, "bold"), text_color=CLR_TEXT_PRIMARY)
        self.lbl_clock_now.pack(side="right")

        # Card de Parâmetros
        param_card = ctk.CTkFrame(self.main_scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        param_card.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(param_card, text=" DATA E HORA ALVO", image=IconBank.get("clock", 14, CLR_ACCENT_BLUE), compound="left", font=("Segoe UI", 11, "bold"), text_color=CLR_ACCENT_BLUE).pack(anchor="w", padx=14, pady=(12, 8))

        # Inputs de Data e Hora
        inputs_box = ctk.CTkFrame(param_card, fg_color="transparent")
        inputs_box.pack(fill="x", padx=15, pady=(0, 8))

        ctk.CTkLabel(inputs_box, text="Data:", font=("Segoe UI", 11)).pack(side="left", padx=(0, 4))
        default_dt = (datetime.now() + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)

        self.in_day = ctk.CTkEntry(inputs_box, width=44, font=("Consolas", 12), fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.in_day.pack(side="left", padx=2)
        self.in_day.insert(0, default_dt.strftime("%d"))

        ctk.CTkLabel(inputs_box, text="/").pack(side="left")
        self.in_month = ctk.CTkEntry(inputs_box, width=44, font=("Consolas", 12), fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.in_month.pack(side="left", padx=2)
        self.in_month.insert(0, default_dt.strftime("%m"))

        ctk.CTkLabel(inputs_box, text="/").pack(side="left")
        self.in_year = ctk.CTkEntry(inputs_box, width=64, font=("Consolas", 12), fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.in_year.pack(side="left", padx=2)
        self.in_year.insert(0, default_dt.strftime("%Y"))

        ctk.CTkLabel(inputs_box, text=" às ", font=("Segoe UI", 11)).pack(side="left", padx=8)

        self.in_hour = ctk.CTkEntry(inputs_box, width=44, font=("Consolas", 12), fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.in_hour.pack(side="left", padx=2)
        self.in_hour.insert(0, default_dt.strftime("%H"))

        ctk.CTkLabel(inputs_box, text=":").pack(side="left")
        self.in_min = ctk.CTkEntry(inputs_box, width=44, font=("Consolas", 12), fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.in_min.pack(side="left", padx=2)
        self.in_min.insert(0, default_dt.strftime("%M"))

        # Presets de Ajuste Rápido
        preset_frame = ctk.CTkFrame(param_card, fg_color="transparent")
        preset_frame.pack(fill="x", padx=15, pady=(0, 12))

        ctk.CTkLabel(preset_frame, text="Atalhos:", font=("Segoe UI", 10), text_color=CLR_TEXT_MUTED).pack(side="left", padx=(0, 6))

        presets = [
            ("Hoje", lambda: self.set_date_preset("today")),
            ("Amanhã", lambda: self.set_date_preset("tomorrow")),
            ("Madrugada 03:00", lambda: self.set_time_preset(3, 0)),
            ("Madrugada 04:00", lambda: self.set_time_preset(4, 0)),
            ("+30 min", lambda: self.add_minutes_preset(30)),
            ("+1 hora", lambda: self.add_minutes_preset(60)),
            ("+2 horas", lambda: self.add_minutes_preset(120)),
        ]
        for p_name, p_fn in presets:
            btn_p = ctk.CTkButton(preset_frame, text=p_name, width=60, height=22, fg_color="#182234", hover_color="#243450", font=("Segoe UI", 10), command=p_fn)
            btn_p.pack(side="left", padx=2)

        # Opções do Comando (Servidor Remoto, Motivo, Flags)
        opts_card = ctk.CTkFrame(self.main_scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        opts_card.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(opts_card, text=" OPÇÕES DO COMANDO", image=IconBank.get("sliders", 14, CLR_ACCENT_BLUE), compound="left", font=("Segoe UI", 11, "bold"), text_color=CLR_ACCENT_BLUE).pack(anchor="w", padx=14, pady=(12, 8))

        row_opts1 = ctk.CTkFrame(opts_card, fg_color="transparent")
        row_opts1.pack(fill="x", padx=15, pady=(0, 8))

        ctk.CTkLabel(row_opts1, text="Ação:", font=("Segoe UI", 11)).pack(side="left", padx=(0, 5))
        self.opt_action = ctk.CTkSegmentedButton(
            row_opts1,
            values=["Reiniciar (/r)", "Desligar (/s)", "Cancelar (/a)"],
            fg_color=CLR_SURFACE,
            unselected_color="#182234",
            unselected_hover_color="#243450",
            selected_color=CLR_ACCENT_BLUE,
            selected_hover_color=CLR_ACCENT_HOVER,
            text_color="#F1F5F9"
        )
        self.opt_action.pack(side="left", padx=(0, 15))
        self.opt_action.set("Reiniciar (/r)")
        self.opt_action.configure(command=lambda e: self.recalc())

        self.opt_force = ctk.CTkCheckBox(row_opts1, text="Forçar Fechamento de Apps (/f)", font=("Segoe UI", 11), command=self.recalc)
        self.opt_force.pack(side="left")
        self.opt_force.select()

        row_opts2 = ctk.CTkFrame(opts_card, fg_color="transparent")
        row_opts2.pack(fill="x", padx=15, pady=(0, 12))

        ctk.CTkLabel(row_opts2, text="Servidor Remoto (/m):", font=("Segoe UI", 11)).pack(side="left", padx=(0, 5))
        self.in_server = ctk.CTkEntry(row_opts2, placeholder_text="Opcional (ex: SRV-APP01 ou 192.168.1.10)", width=220)
        self.in_server.pack(side="left", padx=(0, 15))
        self.in_server.bind("<KeyRelease>", lambda e: self.recalc())

        ctk.CTkLabel(row_opts2, text="Motivo (/c):", font=("Segoe UI", 11)).pack(side="left", padx=(0, 5))
        self.in_reason = ctk.CTkEntry(row_opts2, placeholder_text="Comentário broadcast...", width=200)
        self.in_reason.pack(side="left", fill="x", expand=True)
        self.in_reason.insert(0, "Manutencao Programada")
        self.in_reason.bind("<KeyRelease>", lambda e: self.recalc())

        # Card de Resultado e Comando Gerado
        res_card = ctk.CTkFrame(self.main_scroll, fg_color=CLR_CARD, border_color=CLR_ACCENT_BLUE, border_width=1, corner_radius=12)
        res_card.pack(fill="x", pady=(0, 14))

        head_res = ctk.CTkFrame(res_card, fg_color="transparent")
        head_res.pack(fill="x", padx=14, pady=(12, 6))

        ctk.CTkLabel(head_res, text=" COMANDO GERADO", image=IconBank.get("terminal", 14, CLR_ACCENT_BLUE), compound="left", font=("Segoe UI", 12, "bold"), text_color=CLR_ACCENT_BLUE).pack(side="left")
        self.lbl_diff_summary = ctk.CTkLabel(head_res, text="Calculando...", font=("Segoe UI", 11, "bold"), text_color=CLR_WARNING)
        self.lbl_diff_summary.pack(side="right")

        self.cmd_output = ctk.CTkEntry(res_card, font=("Consolas", 13, "bold"), height=40, text_color="#A5F3FC", corner_radius=8)
        self.cmd_output.pack(fill="x", padx=14, pady=(0, 12))

        # Botões de Ação
        btn_box = ctk.CTkFrame(res_card, fg_color="transparent")
        btn_box.pack(fill="x", padx=14, pady=(0, 14))

        btn_copy = ctk.CTkButton(
            btn_box,
            text=" COPIAR COMANDO",
            image=IconBank.get("copy", 14, "#06101B"),
            compound="left",
            command=self.copy_command,
            fg_color=CLR_ACCENT_BLUE,
            hover_color=CLR_ACCENT_HOVER,
            text_color="#06101B",
            height=36,
            corner_radius=8,
            font=("Segoe UI", 11, "bold")
        )
        btn_copy.pack(side="left", fill="x", expand=True, padx=(0, 8))

        btn_copy_abort = ctk.CTkButton(
            btn_box,
            text=" Cancelar (/a)",
            image=IconBank.get("x_circle", 14, "#FCA5A5"),
            compound="left",
            command=self.copy_abort_command,
            fg_color="#3A1C1C",
            hover_color=CLR_DANGER,
            height=36,
            corner_radius=8,
            font=("Segoe UI", 11)
        )
        btn_copy_abort.pack(side="left", padx=(0, 8))

        btn_run_local = ctk.CTkButton(
            btn_box,
            text=" Executar Local",
            image=IconBank.get("rocket", 14, CLR_SUCCESS),
            compound="left",
            command=self.run_locally,
            fg_color="#183626",
            hover_color=CLR_SUCCESS,
            height=36,
            corner_radius=8,
            font=("Segoe UI", 11, "bold")
        )
        btn_run_local.pack(side="right")

        # Binds para recálculo automático
        for entry in [self.in_day, self.in_month, self.in_year, self.in_hour, self.in_min]:
            entry.bind("<KeyRelease>", lambda e: self.recalc())

        self.recalc()
        self.update_clock_loop()

    def update_clock_loop(self):
        if self.winfo_exists():
            now_str = datetime.now().strftime("%d/%m/%Y %H:%M:%S")
            self.lbl_clock_now.configure(text=now_str)
            self.after(1000, self.update_clock_loop)

    def set_date_preset(self, which):
        now = datetime.now()
        if which == "tomorrow":
            target = now + timedelta(days=1)
        else:
            target = now
        self.in_day.delete(0, "end"); self.in_day.insert(0, target.strftime("%d"))
        self.in_month.delete(0, "end"); self.in_month.insert(0, target.strftime("%m"))
        self.in_year.delete(0, "end"); self.in_year.insert(0, target.strftime("%Y"))
        self.recalc()

    def set_time_preset(self, h, m):
        self.in_hour.delete(0, "end"); self.in_hour.insert(0, f"{h:02d}")
        self.in_min.delete(0, "end"); self.in_min.insert(0, f"{m:02d}")
        self.recalc()

    def add_minutes_preset(self, mins):
        target = datetime.now() + timedelta(minutes=mins)
        self.in_day.delete(0, "end"); self.in_day.insert(0, target.strftime("%d"))
        self.in_month.delete(0, "end"); self.in_month.insert(0, target.strftime("%m"))
        self.in_year.delete(0, "end"); self.in_year.insert(0, target.strftime("%Y"))
        self.in_hour.delete(0, "end"); self.in_hour.insert(0, target.strftime("%H"))
        self.in_min.delete(0, "end"); self.in_min.insert(0, target.strftime("%M"))
        self.recalc()

    def recalc(self):
        try:
            d = int(self.in_day.get().strip())
            m = int(self.in_month.get().strip())
            y = int(self.in_year.get().strip())
            h = int(self.in_hour.get().strip())
            mn = int(self.in_min.get().strip())

            target_dt = datetime(y, m, d, h, mn, 0)
            cmd, _, status_text, status_color = build_shutdown_command(
                self.opt_action.get(),
                target_dt,
                server=self.in_server.get(),
                reason=self.in_reason.get(),
                force=(self.opt_force.get() == 1),
            )
            self.lbl_diff_summary.configure(text=status_text, text_color=status_color)
            self.cmd_output.delete(0, "end")
            self.cmd_output.insert(0, cmd)
        except Exception:
            self.lbl_diff_summary.configure(text="Preencha valores numéricos válidos", text_color=CLR_DANGER)

    def copy_command(self):
        cmd = self.cmd_output.get().strip()
        if cmd:
            self.clipboard_clear()
            self.clipboard_append(cmd)
            self.update()
            messagebox.showinfo("Comando Copiado", f"Comando copiado para a área de transferência:\n\n{cmd}", parent=self)

    def copy_abort_command(self):
        cmd = build_shutdown_abort_command(self.in_server.get())
        self.clipboard_clear()
        self.clipboard_append(cmd)
        self.update()
        messagebox.showinfo("Comando Copiado", f"Comando de cancelamento copiado:\n\n{cmd}", parent=self)

    def run_locally(self):
        cmd = self.cmd_output.get().strip()
        if not cmd:
            return
        if messagebox.askyesno("Executar Comando", f"Deseja executar este comando localmente nesta máquina?\n\n{cmd}", parent=self):
            res = silent_run(cmd)
            if res is None:
                messagebox.showerror("Erro", "Falha ao invocar o comando shutdown.", parent=self)
            elif res.returncode != 0:
                detail = (res.stderr or res.stdout or "").strip()
                messagebox.showwarning(
                    "Aviso do Sistema",
                    f"O comando retornou código {res.returncode}.\n{detail}",
                    parent=self
                )
            else:
                messagebox.showinfo("Comando Executado", "Comando enviado com sucesso ao sistema operacional.", parent=self)


# ==============================================================================
# 4. APLICAÇÃO PRINCIPAL: SHOREKEEPER ASSET & DEVICE CONTROLLER
# ==============================================================================

class ShorekeeperApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.title("Shorekeeper // Asset Telemetry & Device Control Center")
        self.minsize(880, 580)
        self.configure(fg_color=CLR_BG_DARK)
        apply_window_icon(self)
        center_window_on_screen(self, 1220, 780)
        self._closing = False
        self.protocol("WM_DELETE_WINDOW", self.on_app_close)

        # Variáveis de monitoramento contínuo
        self.last_net_io = psutil.net_io_counters()
        self.last_time = time.time()
        self.active_shutdown_time = None
        self.breath_phase = 0.0

        # Cache do inventário
        self.asset_data = AssetCollector.get_full_asset_data()

        # Layout Principal (2 colunas: Conteúdo Geral à esquerda, Shorekeeper à direita)
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0)  # Sidebar Shorekeeper
        self.grid_rowconfigure(0, weight=1)

        # 1. Configuração da Sidebar Shorekeeper
        self.setup_shorekeeper_sidebar()

        # 2. Configuração do Painel Principal e Abas
        self.setup_main_panel()

        # 3. Loops de Atualização e Animação
        self.last_gpu_telemetry = None
        self.update_telemetry_loop()
        self.animate_shorekeeper_loop()
        self.after(250, self.poll_gpu_telemetry_loop)

        # Atualização assíncrona da Tag apenas se ainda estiver pendente
        if self.asset_data.get("serial_number") in ("", "N/A", "Consultando via Admin..."):
            self.after(300, self.async_refresh_tag)

        # Saudação inicial contextual
        self.after(500, self.initial_greeting)

    def on_app_close(self):
        self._closing = True
        self.destroy()

    # --------------------------------------------------------------------------
    # SIDEBAR SHOREKEEPER (PERSONA & STATUS — VISUAL SVG + BAIXÍSSIMO CPU)
    # --------------------------------------------------------------------------
    def setup_shorekeeper_sidebar(self):
        self.sidebar = ctk.CTkFrame(self, corner_radius=0, fg_color=CLR_SIDEBAR, width=308)
        self.sidebar.grid(row=0, column=1, sticky="nsew")
        self.sidebar.grid_rowconfigure(0, weight=0)
        self.sidebar.grid_rowconfigure(1, weight=1)
        self.sidebar.grid_rowconfigure(2, weight=0)
        self.sidebar.grid_propagate(False)

        # Linha superior sutil em gradiente ciano
        ctk.CTkFrame(self.sidebar, height=3, fg_color=CLR_ACCENT_BLUE, corner_radius=0).grid(row=0, column=0, sticky="ew")

        # Imagem com moldura suave
        self.img_container = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        self.img_container.grid(row=1, column=0, sticky="nsew", padx=8, pady=(8, 0))

        self.img_label = ctk.CTkLabel(self.img_container, text="")
        self.img_label.pack(side="bottom", expand=True)
        self.load_shorekeeper_image()

        # Caixa de Diálogo Holográfica
        self.dialogue_box = ctk.CTkFrame(self.sidebar, fg_color=CLR_CARD, border_color="#243350", border_width=1, corner_radius=12)
        self.dialogue_box.grid(row=2, column=0, sticky="ew", padx=14, pady=(8, 14))

        header_dlg = ctk.CTkFrame(self.dialogue_box, fg_color="transparent")
        header_dlg.pack(fill="x", padx=12, pady=(10, 4))

        ico_core = IconBank.get("sparkles", size=14, color=CLR_ACCENT_BLUE)
        if ico_core:
            ctk.CTkLabel(header_dlg, text="", image=ico_core).pack(side="left", padx=(0, 5))
        ctk.CTkLabel(
            header_dlg,
            text="SHOREKEEPER",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=CLR_ACCENT_BLUE
        ).pack(side="left")

        self.status_badge = ctk.CTkLabel(
            header_dlg,
            text="● ONLINE",
            font=ctk.CTkFont(family="Consolas", size=10, weight="bold"),
            text_color=CLR_SUCCESS
        )
        self.status_badge.pack(side="right")

        self.dialogue_text = ctk.CTkLabel(
            self.dialogue_box,
            text="Inicializando sensores...",
            font=ctk.CTkFont(family="Segoe UI", size=12),
            text_color=CLR_TEXT_PRIMARY,
            wraplength=252,
            justify="left"
        )
        self.dialogue_text.pack(anchor="w", padx=12, pady=(2, 10))

        # Botões de Ação na Sidebar com ícones SVG nítidos
        actions_frame = ctk.CTkFrame(self.dialogue_box, fg_color="transparent")
        actions_frame.pack(fill="x", padx=10, pady=(0, 10))

        # Badge de privilégio + botão de elevação 1-clique
        priv_row = ctk.CTkFrame(actions_frame, fg_color=CLR_SURFACE, corner_radius=8, border_color=CLR_CARD_BORDER, border_width=1)
        priv_row.pack(fill="x", pady=(0, 7))
        if is_admin():
            ico_adm = IconBank.get("shield_check", size=14, color=CLR_SUCCESS)
            ctk.CTkLabel(priv_row, text=" ADMINISTRADOR", image=ico_adm, compound="left", font=("Consolas", 10, "bold"), text_color=CLR_SUCCESS).pack(pady=5)
        else:
            ico_usr = IconBank.get("shield_alert", size=14, color=CLR_WARNING)
            ctk.CTkLabel(priv_row, text=" PADRÃO", image=ico_usr, compound="left", font=("Consolas", 10, "bold"), text_color=CLR_WARNING).pack(side="left", padx=8, pady=5)
            ctk.CTkButton(
                priv_row,
                text="Elevar",
                image=IconBank.get("shield", size=13, color="#FDE68A"),
                compound="left",
                width=82,
                height=22,
                fg_color="#3B2610",
                hover_color="#B45309",
                font=("Segoe UI", 10, "bold"),
                command=self.action_elevate_admin
            ).pack(side="right", padx=5, pady=4)

        btn_specs = [
            ("Diagnóstico Rápido", "heartpulse", CLR_ACCENT_BLUE, "#182438", CLR_ACCENT_HOVER, self.run_quick_diagnostic),
            ("Análise Térmica", "thermometer", CLR_VIOLET, "#231A34", "#6D28D9", self.open_thermal_analysis),
            ("Reboot Servidores", "server", CLR_ACCENT_BLUE, "#16243A", CLR_ACCENT_HOVER, self.open_shutdown_calculator),
            ("Exportar Ficha PDF", "file_pdf", CLR_SUCCESS, "#142724", "#059669", self.export_asset_report),
        ]
        for label, ico_name, ico_clr, bg, hv, cmd in btn_specs:
            ctk.CTkButton(
                actions_frame,
                text=f"  {label}",
                image=IconBank.get(ico_name, size=15, color=ico_clr),
                compound="left",
                anchor="w",
                command=cmd,
                fg_color=bg,
                hover_color=hv,
                border_color="#25344E",
                border_width=1,
                corner_radius=8,
                height=31,
                font=("Segoe UI", 11, "bold")
            ).pack(fill="x", pady=2)

    def action_elevate_admin(self):
        if relaunch_as_admin():
            self.on_app_close()
        else:
            self.speak("Elevação UAC cancelada.")

    def open_thermal_analysis(self):
        self.select_tab("thermal")
        self.run_thermal_scan()

    def load_shorekeeper_image(self):
        if os.path.exists(SHOREKEEPER_IMG):
            try:
                pil_img = Image.open(SHOREKEEPER_IMG)
                orig_w, orig_h = pil_img.size
                ratio = min(286 / orig_w, 440 / orig_h)
                new_w, new_h = int(orig_w * ratio), int(orig_h * ratio)
                pil_img = pil_img.resize((new_w, new_h), Image.Resampling.LANCZOS)
                self.shorekeeper_photo = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(new_w, new_h))
                self.img_label.configure(image=self.shorekeeper_photo)
            except Exception as e:
                self.img_label.configure(text=f"[Falha Visual: {e}]")
        else:
            self.img_label.configure(text="[Avatar Shorekeeper]")

    def animate_shorekeeper_loop(self):
        """Efeito respiratório suave de baixíssimo consumo (<0.2% CPU; pausa minimizado)."""
        if self._closing or not self.winfo_exists():
            return
        try:
            if self.state() != "iconic":
                self.breath_phase += 0.16
                offset = int(3 * (0.5 * (1 + math.sin(self.breath_phase))))
                if getattr(self, "_last_breath_offset", -1) != offset:
                    self._last_breath_offset = offset
                    self.img_label.pack_configure(pady=(0, offset))
        except Exception:
            pass
        self.after(200, self.animate_shorekeeper_loop)

    def safe_after(self, ms, fn):
        """Agenda callback na thread principal do Tkinter com segurança (pode ser chamado de worker threads)."""
        if self._closing:
            return
        def _wrapped():
            if not self._closing:
                try:
                    if self.winfo_exists():
                        fn()
                except Exception:
                    pass
        try:
            self.after(ms, _wrapped)
        except Exception:
            pass

    def speak(self, message):
        """Atualiza a fala da Shorekeeper com segurança a partir de qualquer thread."""
        def _apply():
            if not self._closing and hasattr(self, "dialogue_text") and self.dialogue_text.winfo_exists():
                self.dialogue_text.configure(text=message)
        if threading.current_thread() is threading.main_thread():
            _apply()
        else:
            self.safe_after(0, _apply)

    def initial_greeting(self):
        hour = datetime.now().hour
        periodo = "Bom dia" if 5 <= hour < 12 else ("Boa tarde" if 12 <= hour < 18 else "Boa noite")
        user = self.asset_data.get("username", "Rover")
        host = self.asset_data.get("hostname", "dispositivo")
        tag = self.asset_data.get("serial_number", "")
        tag_str = f" • Tag {tag}" if tag and tag not in ["N/A", "Consultando via Admin...", "N/A (Sem Tag BIOS)"] else ""
        self.speak(f"{periodo}, {user}.\nAtivo '{host}'{tag_str}\nSensores e controles prontos.")

    # --------------------------------------------------------------------------
    # PAINEL PRINCIPAL: BARRA DE COMANDO + NAVEGAÇÃO SVG EM PÍLULAS
    # --------------------------------------------------------------------------
    def setup_main_panel(self):
        self.main_container = ctk.CTkFrame(self, fg_color="transparent")
        self.main_container.grid(row=0, column=0, sticky="nsew", padx=(14, 10), pady=12)
        self.main_container.grid_rowconfigure(0, weight=0)  # Top Command Bar
        self.main_container.grid_rowconfigure(1, weight=0)  # SVG Pill Navigation
        self.main_container.grid_rowconfigure(2, weight=1)  # Tab Content Surface
        self.main_container.grid_columnconfigure(0, weight=1)

        # 1. Top Command Header com telemetria permanente
        hdr = ctk.CTkFrame(self.main_container, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12, height=52)
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        hdr.pack_propagate(False)

        left_brand = ctk.CTkFrame(hdr, fg_color="transparent")
        left_brand.pack(side="left", padx=12)
        ico_brand = IconBank.get("sparkles", size=18, color=CLR_ACCENT_BLUE)
        if ico_brand:
            ctk.CTkLabel(left_brand, text="", image=ico_brand).pack(side="left", padx=(0, 6))
        ctk.CTkLabel(left_brand, text=self.asset_data.get("hostname", "SHOREKEEPER"), font=("Segoe UI", 14, "bold"), text_color=CLR_TEXT_PRIMARY).pack(side="left")
        ctk.CTkLabel(left_brand, text=" v4.0 ", font=("Consolas", 10, "bold"), text_color=CLR_ACCENT_BLUE, fg_color="#112238", corner_radius=6).pack(side="left", padx=(8, 0))

        # Mini-pílulas de telemetria sempre visíveis
        strip = ctk.CTkFrame(hdr, fg_color="transparent")
        strip.pack(side="left", padx=14)
        self.hdr_cpu_var = tk.StringVar(value="0%")
        self.hdr_ram_var = tk.StringVar(value="0%")
        self.hdr_gpu_var = tk.StringVar(value="-- °C")
        self.hdr_net_var = tk.StringVar(value="0 KB/s")
        for ico_n, var, clr in [
            ("cpu", self.hdr_cpu_var, CLR_ACCENT_BLUE),
            ("memory", self.hdr_ram_var, CLR_VIOLET),
            ("gpu", self.hdr_gpu_var, CLR_SUCCESS),
            ("download", self.hdr_net_var, CLR_WARNING),
        ]:
            pill = ctk.CTkFrame(strip, fg_color=CLR_SURFACE, corner_radius=8, border_color="#1C273D", border_width=1)
            pill.pack(side="left", padx=3)
            ico = IconBank.get(ico_n, size=13, color=clr)
            ctk.CTkLabel(pill, text="", image=ico).pack(side="left", padx=(7, 3), pady=4)
            ctk.CTkLabel(pill, textvariable=var, font=("Consolas", 11, "bold"), text_color=CLR_TEXT_PRIMARY).pack(side="left", padx=(0, 8), pady=4)

        # Ações rápidas no cabeçalho
        right_hdr = ctk.CTkFrame(hdr, fg_color="transparent")
        right_hdr.pack(side="right", padx=10)
        self.lbl_uptime_banner = ctk.CTkLabel(right_hdr, text="00:00:00", image=IconBank.get("clock", size=13, color=CLR_TEXT_MUTED), compound="left", font=("Consolas", 11), text_color=CLR_TEXT_MUTED)
        self.lbl_uptime_banner.pack(side="left", padx=(0, 10))
        ctk.CTkButton(
            right_hdr,
            text=" PDF",
            image=IconBank.get("file_pdf", size=14, color="#FFFFFF"),
            compound="left",
            width=78,
            height=30,
            corner_radius=8,
            fg_color=CLR_ACCENT_HOVER,
            hover_color=CLR_ACCENT_BLUE,
            font=("Segoe UI", 11, "bold"),
            command=self.export_asset_report
        ).pack(side="right")

        # 2. Barra de Navegação Moderna em Pílulas com Ícones SVG
        self.nav_bar = ctk.CTkFrame(self.main_container, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        self.nav_bar.grid(row=1, column=0, sticky="ew", pady=(0, 8))

        self.tabs_host = ctk.CTkFrame(self.main_container, fg_color=CLR_SIDEBAR, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        self.tabs_host.grid(row=2, column=0, sticky="nsew")
        self.tabs_host.grid_rowconfigure(0, weight=1)
        self.tabs_host.grid_columnconfigure(0, weight=1)

        nav_items = [
            ("asset", "Ativo", "dashboard"),
            ("thermal", "Térmica", "thermometer"),
            ("control", "Controle", "sliders"),
            ("maint", "Manutenção", "wrench"),
            ("net", "Rede", "globe"),
            ("power", "Energia", "clock"),
        ]
        self.nav_buttons = {}
        self.tab_frames = {}
        self.active_tab_key = None

        for col, (key, title, ico_name) in enumerate(nav_items):
            self.nav_bar.grid_columnconfigure(col, weight=1)
            btn = ctk.CTkButton(
                self.nav_bar,
                text=f" {title}",
                image=IconBank.get(ico_name, size=16, color=CLR_TEXT_MUTED),
                compound="left",
                height=36,
                corner_radius=9,
                fg_color="transparent",
                hover_color="#1A2438",
                text_color=CLR_TEXT_MUTED,
                border_width=1,
                border_color=CLR_CARD,
                font=("Segoe UI", 12, "bold"),
                command=lambda k=key: self.select_tab(k)
            )
            btn.grid(row=0, column=col, padx=4, pady=4, sticky="ew")
            self.nav_buttons[key] = (btn, ico_name)

            frame = ctk.CTkFrame(self.tabs_host, fg_color="transparent")
            frame.grid(row=0, column=0, sticky="nsew", padx=4, pady=4)
            self.tab_frames[key] = frame

        self.tab_asset = self.tab_frames["asset"]
        self.tab_thermal = self.tab_frames["thermal"]
        self.tab_control = self.tab_frames["control"]
        self.tab_maint = self.tab_frames["maint"]
        self.tab_net = self.tab_frames["net"]
        self.tab_power = self.tab_frames["power"]

        # Compatibilidade para chamadas externas `tabview.set(...)`
        self.tabview = self

        # Configurar cada aba
        self.build_asset_viewer_tab()
        self.build_thermal_tab()
        self.build_device_control_tab()
        self.build_maintenance_tab()
        self.build_network_tab()
        self.build_power_scheduler_tab()

        self.select_tab("asset")

        # Coleta de processos/térmica/SMART/gateway inicial em background após mainloop iniciar
        self.after(450, self.refresh_process_table)
        self.after(700, self.run_thermal_scan)
        self.after(900, self.refresh_network_meta)

    def select_tab(self, key):
        key_map = {
            "📊 ATIVO": "asset", "🌡️ TÉRMICA": "thermal", "⚡ CONTROLE": "control",
            "🛠 MANUTENÇÃO": "maint", "🌐 REDE": "net", "⏱ ENERGIA": "power",
        }
        key = key_map.get(key, key)
        if key not in self.tab_frames:
            return
        self.active_tab_key = key
        for k, (btn, ico_name) in self.nav_buttons.items():
            if k == key:
                btn.configure(
                    fg_color="#142640",
                    border_color=CLR_ACCENT_BLUE,
                    text_color=CLR_TEXT_PRIMARY,
                    image=IconBank.get(ico_name, size=16, color=CLR_ACCENT_BLUE),
                )
            else:
                btn.configure(
                    fg_color="transparent",
                    border_color=CLR_CARD,
                    text_color=CLR_TEXT_MUTED,
                    image=IconBank.get(ico_name, size=16, color=CLR_TEXT_MUTED),
                )
        self.tab_frames[key].tkraise()

    def set(self, key):
        """Alias compatível com CTkTabview.set()."""
        self.select_tab(key)

    # --------------------------------------------------------------------------
    # ABA 1: DASHBOARD VISUAL DO ATIVO (RADIAL GAUGES + SPARKLINES + MARCAS SVG)
    # --------------------------------------------------------------------------
    def build_asset_viewer_tab(self):
        scroll = ctk.CTkScrollableFrame(self.tab_asset, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=4, pady=4)

        d = self.asset_data
        cpu_brand_ico, cpu_brand_clr = detect_cpu_brand(d.get("cpu_name", ""))
        gpu_brand_ico, gpu_brand_clr = detect_gpu_brand(d.get("gpus", []))
        chassis_ico = "laptop" if "Laptop" in d.get("chassis_type", "") else "monitor"

        # 1. Hero Strip: 3 Medidores Radiais Neon (CPU, RAM, GPU/Energia)
        gauges_grid = ctk.CTkFrame(scroll, fg_color="transparent")
        gauges_grid.pack(fill="x", pady=(2, 10))
        for col in range(3):
            gauges_grid.grid_columnconfigure(col, weight=1)

        self.gauge_cpu = RadialGauge(gauges_grid, "CPU", icon_name=cpu_brand_ico, accent=CLR_ACCENT_BLUE, size=108)
        self.gauge_cpu.grid(row=0, column=0, padx=5, sticky="nsew")

        self.gauge_ram = RadialGauge(gauges_grid, "MEMÓRIA RAM", icon_name="memory", accent=CLR_VIOLET, size=108)
        self.gauge_ram.grid(row=0, column=1, padx=5, sticky="nsew")

        self.gauge_power = RadialGauge(gauges_grid, "GPU / ENERGIA", icon_name=gpu_brand_ico, accent=CLR_SUCCESS, size=108)
        self.gauge_power.grid(row=0, column=2, padx=5, sticky="nsew")

        # 2. Gráficos Sparkline em Tempo Real (CPU + RAM)
        spark_grid = ctk.CTkFrame(scroll, fg_color="transparent")
        spark_grid.pack(fill="x", pady=(0, 10))
        spark_grid.grid_columnconfigure(0, weight=1)
        spark_grid.grid_columnconfigure(1, weight=1)

        self.spark_cpu = LiveSparkline(spark_grid, "HISTÓRICO CPU (%)", icon_name="activity", color=CLR_ACCENT_BLUE, height=62)
        self.spark_cpu.grid(row=0, column=0, padx=5, sticky="nsew")

        self.spark_ram = LiveSparkline(spark_grid, "HISTÓRICO RAM (%)", icon_name="memory", color=CLR_VIOLET, height=62)
        self.spark_ram.grid(row=0, column=1, padx=5, sticky="nsew")

        # 3. Cartões de Identificação com Ícones de Marca (Windows, AMD/Intel, NVIDIA)
        info_grid = ctk.CTkFrame(scroll, fg_color="transparent")
        info_grid.pack(fill="x", pady=(0, 10))
        info_grid.grid_columnconfigure(0, weight=1)
        info_grid.grid_columnconfigure(1, weight=1)

        # Card Hardware & Service Tag
        card_hw = ctk.CTkFrame(info_grid, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        card_hw.grid(row=0, column=0, padx=5, pady=4, sticky="nsew")
        section_title(card_hw, chassis_ico, "HARDWARE & IDENTIFICAÇÃO", color=CLR_ACCENT_BLUE, font_size=12, pady=(10, 6))

        # Destaque Service Tag com botão copiar SVG
        tag_box = ctk.CTkFrame(card_hw, fg_color=CLR_SURFACE, corner_radius=8, border_color="#1D3350", border_width=1)
        tag_box.pack(fill="x", padx=12, pady=(0, 8))
        ico_tag = IconBank.get("tag", size=15, color=CLR_ACCENT_BLUE)
        if ico_tag:
            ctk.CTkLabel(tag_box, text="", image=ico_tag).pack(side="left", padx=(10, 6), pady=6)
        self.lbl_tag_display = ctk.CTkLabel(tag_box, text=d.get('serial_number', 'N/A'), font=("Consolas", 12, "bold"), text_color=CLR_ACCENT_BLUE, anchor="w")
        self.lbl_tag_display.pack(side="left", fill="x", expand=True, pady=6)
        ctk.CTkButton(
            tag_box,
            text="",
            image=IconBank.get("copy", size=14, color=CLR_TEXT_PRIMARY),
            width=32,
            height=26,
            corner_radius=6,
            fg_color="#1A2942",
            hover_color=CLR_ACCENT_HOVER,
            command=self.copy_service_tag
        ).pack(side="right", padx=6, pady=4)

        self.add_info_row(card_hw, "Fabricante", d['manufacturer'])
        self.add_info_row(card_hw, "Modelo", d['model'])
        self.add_info_row(card_hw, "Chassi", d['chassis_type'], icon_name=chassis_ico, icon_color=CLR_TEXT_MUTED)
        self.add_info_row(card_hw, "Placa-Mãe", f"{d['motherboard_mfg']} {d['motherboard_prod']}")
        self.add_info_row(card_hw, "BIOS", f"{d['bios_version']} ({d['bios_date']})")
        gpus_str = " | ".join(d.get('gpus', [])) if d.get('gpus') else "Adaptador Padrão"
        self.add_info_row(card_hw, "GPU", gpus_str, icon_name=gpu_brand_ico, icon_color=gpu_brand_clr, is_last=True)

        # Card Sistema & Processador com logos Windows & AMD/Intel
        card_os = ctk.CTkFrame(info_grid, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        card_os.grid(row=0, column=1, padx=5, pady=4, sticky="nsew")
        section_title(card_os, "brand_windows", "SISTEMA & PROCESSAMENTO", color=CLR_BRAND_WIN, font_size=12, pady=(10, 6))

        self.add_info_row(card_os, "Host", d['hostname'])
        self.add_info_row(card_os, "Usuário", f"{d['username']} @ {d['userdomain']}")
        self.add_info_row(card_os, "Sistema", d['os_display'], icon_name="brand_windows", icon_color=CLR_BRAND_WIN)
        self.add_info_row(card_os, "Build", f"{d['os_build']} • {d['os_arch']}")
        self.add_info_row(card_os, "CPU", d['cpu_name'], icon_name=cpu_brand_ico, icon_color=cpu_brand_clr)
        self.add_info_row(card_os, "Núcleos", f"{d['cpu_cores_phys']}F / {d['cpu_cores_log']}L • RAM {d['ram_total_str']}")
        self.add_info_row(card_os, "GUID", d['machine_guid'], is_last=True)

        # 4. Unidades de Armazenamento com Ícones SVG e Pills SMART
        card_storage = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        card_storage.pack(fill="x", padx=5, pady=(0, 8))

        head_st = ctk.CTkFrame(card_storage, fg_color="transparent")
        head_st.pack(fill="x", padx=14, pady=(10, 6))
        ico_hd = IconBank.get("harddrive", size=17, color=CLR_ACCENT_BLUE)
        if ico_hd:
            ctk.CTkLabel(head_st, text="", image=ico_hd).pack(side="left", padx=(0, 7))
        ctk.CTkLabel(head_st, text="ARMAZENAMENTO LOCAL", font=("Segoe UI", 12, "bold"), text_color=CLR_ACCENT_BLUE).pack(side="left")

        ctk.CTkButton(
            head_st,
            text=" Pastas",
            image=IconBank.get("folder", size=14, color=CLR_TEXT_PRIMARY),
            compound="left",
            command=lambda: StorageManager(self),
            fg_color="#1B2A44",
            hover_color=CLR_ACCENT_HOVER,
            width=88,
            height=26,
            corner_radius=7,
            font=("Segoe UI", 11, "bold")
        ).pack(side="right")

        ctk.CTkButton(
            head_st,
            text="",
            image=IconBank.get("refresh", size=14, color=CLR_TEXT_PRIMARY),
            command=self.refresh_storage_units,
            fg_color="#152033",
            hover_color=CLR_ACCENT_HOVER,
            width=30,
            height=26,
            corner_radius=7
        ).pack(side="right", padx=(0, 6))

        self.drives_container = ctk.CTkFrame(card_storage, fg_color="transparent")
        self.drives_container.pack(fill="x", padx=14, pady=(0, 10))
        self.render_storage_units()

    def add_info_row(self, parent, title, value, icon_name=None, icon_color=CLR_ACCENT_BLUE, is_last=False):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=14, pady=2)
        ctk.CTkLabel(row, text=title, font=("Segoe UI", 11), text_color=CLR_TEXT_MUTED, width=82, anchor="w").pack(side="left")
        if icon_name:
            ico = IconBank.get(icon_name, size=14, color=icon_color)
            if ico:
                ctk.CTkLabel(row, text="", image=ico).pack(side="left", padx=(0, 5))
        ctk.CTkLabel(row, text=str(value), font=("Consolas", 11, "bold"), text_color=CLR_TEXT_PRIMARY, anchor="w").pack(side="left", fill="x", expand=True)
        if is_last:
            ctk.CTkFrame(parent, height=8, fg_color="transparent").pack()

    def refresh_storage_units(self):
        self.asset_data["disks"] = AssetCollector.get_full_asset_data().get("disks", [])
        self.render_storage_units()
        self.speak("Unidades de armazenamento atualizadas.")

    def render_storage_units(self):
        for w in self.drives_container.winfo_children():
            w.destroy()

        for d in self.asset_data['disks']:
            row = ctk.CTkFrame(self.drives_container, fg_color=CLR_SURFACE, corner_radius=8, border_color="#1C263B", border_width=1)
            row.pack(fill="x", pady=3)

            top = ctk.CTkFrame(row, fg_color="transparent")
            top.pack(fill="x", padx=10, pady=(7, 3))
            disk_label = d.get('display_name', d['device'])
            bar_clr = CLR_DANGER if d['percent'] > 90 else (CLR_WARNING if d['percent'] > 75 else CLR_ACCENT_BLUE)
            ico = IconBank.get("harddrive", size=15, color=bar_clr)
            if ico:
                ctk.CTkLabel(top, text="", image=ico).pack(side="left", padx=(0, 6))
            ctk.CTkLabel(top, text=f"{disk_label}", font=("Segoe UI", 12, "bold"), text_color=CLR_TEXT_PRIMARY).pack(side="left")
            ctk.CTkLabel(top, text=f" {d['fstype']} ", font=("Consolas", 9, "bold"), text_color=CLR_ACCENT_BLUE, fg_color="#132238", corner_radius=5).pack(side="left", padx=8)
            ctk.CTkLabel(top, text=f"{format_bytes(d['free'])} livre / {format_bytes(d['total'])} ({d['percent']:.0f}%)", font=("Consolas", 11), text_color=CLR_TEXT_MUTED).pack(side="right")

            pb = ctk.CTkProgressBar(row, height=7, corner_radius=4, progress_color=bar_clr, fg_color="#1B2336")
            pb.pack(fill="x", padx=10, pady=(2, 8))
            pb.set(d['percent'] / 100)

    # --------------------------------------------------------------------------
    # ABA 2: ANÁLISE TÉRMICA, SAÚDE NVMe/SMART & CAÇADOR DE VILÕES (SVG VISUAL)
    # --------------------------------------------------------------------------
    def build_thermal_tab(self):
        scroll = ctk.CTkScrollableFrame(self.tab_thermal, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=4, pady=4)

        head = ctk.CTkFrame(scroll, fg_color="transparent")
        head.pack(fill="x", padx=5, pady=(2, 10))

        ico_h = IconBank.get("thermometer", size=20, color=CLR_ACCENT_BLUE)
        if ico_h:
            ctk.CTkLabel(head, text="", image=ico_h).pack(side="left", padx=(0, 8))
        ctk.CTkLabel(
            head,
            text="TÉRMICA & SAÚDE",
            font=ctk.CTkFont(family="Segoe UI", size=17, weight="bold"),
            text_color=CLR_TEXT_PRIMARY
        ).pack(side="left")

        self.btn_thermal_scan = ctk.CTkButton(
            head,
            text=" Escanear",
            image=IconBank.get("refresh", size=14, color="#FFFFFF"),
            compound="left",
            command=self.run_thermal_scan,
            fg_color=CLR_ACCENT_HOVER,
            hover_color=CLR_ACCENT_BLUE,
            width=118,
            height=30,
            corner_radius=8,
            font=("Segoe UI", 11, "bold")
        )
        self.btn_thermal_scan.pack(side="right")

        # 1. Grid de 4 KPIs Visuais com faixa superior colorida + ícone SVG
        kpi_grid = ctk.CTkFrame(scroll, fg_color="transparent")
        kpi_grid.pack(fill="x", pady=(0, 10))
        for col in range(4):
            kpi_grid.grid_columnconfigure(col, weight=1)

        cpu_b_ico, _ = detect_cpu_brand(self.asset_data.get("cpu_name", ""))
        gpu_b_ico, gpu_b_clr = detect_gpu_brand(self.asset_data.get("gpus", []))

        self.th_cpu_val = tk.StringVar(value="--")
        self.th_cpu_sub = tk.StringVar(value="Escaneando...")
        self.th_cpu_badge = tk.StringVar(value="CPU")
        self._create_thermal_kpi(kpi_grid, 0, "CPU / BOOST", cpu_b_ico, CLR_ACCENT_BLUE, self.th_cpu_val, self.th_cpu_sub, self.th_cpu_badge)

        self.th_gpu_val = tk.StringVar(value="--")
        self.th_gpu_sub = tk.StringVar(value="Escaneando...")
        self.th_gpu_badge = tk.StringVar(value="GPU")
        self._create_thermal_kpi(kpi_grid, 1, "GPU", gpu_b_ico, gpu_b_clr, self.th_gpu_val, self.th_gpu_sub, self.th_gpu_badge)

        self.th_pwr_val = tk.StringVar(value="--")
        self.th_pwr_sub = tk.StringVar(value="Mín --% • Máx --%")
        self.th_pwr_badge = tk.StringVar(value="ENERGIA")
        self._create_thermal_kpi(kpi_grid, 2, "ENERGIA", "zap", CLR_WARNING, self.th_pwr_val, self.th_pwr_sub, self.th_pwr_badge)

        self.th_whea_val = tk.StringVar(value="--")
        self.th_whea_sub = tk.StringVar(value="WHEA 0 • KP41 0")
        self.th_whea_badge = tk.StringVar(value="24H")
        self._create_thermal_kpi(kpi_grid, 3, "ESTABILIDADE", "shield_check", CLR_SUCCESS, self.th_whea_val, self.th_whea_sub, self.th_whea_badge)

        # Barra rápida de troca de Plano de Energia (ícones SVG)
        pwr_bar = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=10)
        pwr_bar.pack(fill="x", padx=5, pady=(0, 10))
        pwr_inner = ctk.CTkFrame(pwr_bar, fg_color="transparent")
        pwr_inner.pack(fill="x", padx=12, pady=8)
        ico_zp = IconBank.get("zap", size=15, color=CLR_WARNING)
        if ico_zp:
            ctk.CTkLabel(pwr_inner, text="", image=ico_zp).pack(side="left", padx=(0, 6))
        ctk.CTkLabel(pwr_inner, text="Plano:", font=("Segoe UI", 11, "bold"), text_color=CLR_TEXT_MUTED).pack(side="left", padx=(0, 8))

        self.pwr_plan_btns = {}
        for key, lbl, ico_n, clr in [
            ("balanced", "Equilibrado", "leaf", CLR_SUCCESS),
            ("high_perf", "Alto Desempenho", "flame", CLR_WARNING),
            ("power_saver", "Economia", "battery", CLR_ACCENT_BLUE),
        ]:
            b = ctk.CTkButton(
                pwr_inner,
                text=f" {lbl}",
                image=IconBank.get(ico_n, size=14, color=clr),
                compound="left",
                height=28,
                corner_radius=8,
                fg_color=CLR_SURFACE,
                hover_color="#1D2B42",
                border_color=CLR_CARD_BORDER,
                border_width=1,
                font=("Segoe UI", 11, "bold"),
                command=lambda k=key: self.switch_power_plan(k)
            )
            b.pack(side="left", padx=4)
            self.pwr_plan_btns[key] = b

        # 2. Caçador de Vilões Térmicos (com barra visual por thread)
        culprit_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        culprit_card.pack(fill="x", padx=5, pady=(0, 10))
        c_head = section_title(culprit_card, "flame", "VILÕES TÉRMICOS (USO POR THREAD)", color=CLR_DANGER, font_size=12, pady=(10, 4))
        ctk.CTkLabel(c_head, text="● ≥70% Crítico   ● ≥25% Atenção", font=("Consolas", 10), text_color=CLR_TEXT_MUTED).pack(side="right")

        self.culprits_container = ctk.CTkFrame(culprit_card, fg_color="transparent")
        self.culprits_container.pack(fill="x", padx=14, pady=(0, 10))
        ctk.CTkLabel(self.culprits_container, text="Aguardando varredura...", text_color=CLR_TEXT_MUTED, font=("Segoe UI", 11)).pack(anchor="w", pady=6)

        # 3. Saúde Física dos Discos (SMART / NVMe / SSD)
        smart_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        smart_card.pack(fill="x", padx=5, pady=(0, 10))
        section_title(smart_card, "harddrive", "SAÚDE FÍSICA SMART / NVMe", color=CLR_ACCENT_BLUE, font_size=12, pady=(10, 4))
        self.smart_container = ctk.CTkFrame(smart_card, fg_color="transparent")
        self.smart_container.pack(fill="x", padx=14, pady=(0, 10))
        ctk.CTkLabel(self.smart_container, text="Lendo sensores SMART...", text_color=CLR_TEXT_MUTED, font=("Segoe UI", 11)).pack(anchor="w", pady=6)

        # 4. Diagnóstico Inteligente
        rec_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        rec_card.pack(fill="x", padx=5, pady=(0, 8))
        section_title(rec_card, "sparkles", "DIAGNÓSTICO INTELIGENTE", color=CLR_VIOLET, font_size=12, pady=(10, 4))
        self.recs_container = ctk.CTkFrame(rec_card, fg_color="transparent")
        self.recs_container.pack(fill="x", padx=14, pady=(0, 10))

        self._thermal_scanning = False

    def _create_thermal_kpi(self, parent, col, title, icon_name, accent, var_val, var_sub, var_badge):
        card = ctk.CTkFrame(parent, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        card.grid(row=0, column=col, padx=5, pady=2, sticky="nsew")
        ctk.CTkFrame(card, height=3, fg_color=accent, corner_radius=2).pack(fill="x", padx=12, pady=(0, 4))
        top = ctk.CTkFrame(card, fg_color="transparent")
        top.pack(fill="x", padx=12, pady=(4, 2))
        ico = IconBank.get(icon_name, size=15, color=accent)
        if ico:
            ctk.CTkLabel(top, text="", image=ico).pack(side="left", padx=(0, 5))
        ctk.CTkLabel(top, text=title, font=("Segoe UI", 10, "bold"), text_color=CLR_TEXT_MUTED).pack(side="left")
        ctk.CTkLabel(top, textvariable=var_badge, font=("Consolas", 9, "bold"), text_color=accent).pack(side="right")
        ctk.CTkLabel(card, textvariable=var_val, font=("Segoe UI", 21, "bold"), text_color=CLR_TEXT_PRIMARY).pack(anchor="w", padx=12, pady=(2, 2))
        ctk.CTkLabel(card, textvariable=var_sub, font=("Consolas", 10), text_color=CLR_TEXT_MUTED, wraplength=180, justify="left").pack(anchor="w", padx=12, pady=(0, 10))

    def switch_power_plan(self, plan_key):
        ok, msg = ThermalAndHealthCollector.set_power_plan(plan_key)
        self.speak(msg)
        if ok:
            self.run_thermal_scan()

    def run_thermal_scan(self):
        if getattr(self, "_thermal_scanning", False):
            return
        self._thermal_scanning = True
        if hasattr(self, "btn_thermal_scan") and self.btn_thermal_scan.winfo_exists():
            self.btn_thermal_scan.configure(state="disabled", text=" Escaneando...")

        def _worker():
            try:
                cpu_t = ThermalAndHealthCollector.get_cpu_temperature()
                boost = ThermalAndHealthCollector.get_boost_and_idle_metrics()
                gpu = ThermalAndHealthCollector.get_gpu_telemetry()
                pwr = ThermalAndHealthCollector.get_power_plan_info()
                whea = ThermalAndHealthCollector.get_whea_and_stability()
                disks_smart = ThermalAndHealthCollector.get_nvme_smart_health()
                culprits = ThermalAndHealthCollector.scan_thermal_culprits(sample_sec=1.5)
                recs = ThermalAndHealthCollector.build_thermal_recommendations(
                    self.asset_data, cpu_t, gpu, pwr, whea, culprits, disks_smart
                )
                payload = {
                    "cpu_t": cpu_t, "boost": boost, "gpu": gpu, "pwr": pwr,
                    "whea": whea, "smart": disks_smart, "culprits": culprits, "recs": recs
                }
                self.last_thermal_data = payload
                self.safe_after(0, lambda p=payload: self._render_thermal_results(p))
            finally:
                self._thermal_scanning = False
                self.safe_after(0, lambda: self.btn_thermal_scan.configure(state="normal", text=" Escanear"))

        threading.Thread(target=_worker, daemon=True).start()

    def _render_thermal_results(self, data):
        if self._closing or not self.winfo_exists():
            return
        cpu_t = data["cpu_t"]
        boost = data["boost"]
        gpu = data["gpu"]
        pwr = data["pwr"]
        whea = data["whea"]

        # KPI 1: CPU / Boost
        mhz_str = f"{boost['real_mhz']} MHz" if boost.get("real_mhz") else "Auto"
        idle_str = f"Idle {boost['idle_pct']:.0f}%" if boost.get("idle_pct") is not None else "C-States OK"
        if cpu_t.get("temp_c") is not None:
            self.th_cpu_val.set(f"{cpu_t['temp_c']:.1f} °C")
            self.th_cpu_sub.set(f"{mhz_str} • {idle_str}")
            self.th_cpu_badge.set(cpu_t["source"].upper()[:12])
        else:
            self.th_cpu_val.set(mhz_str)
            self.th_cpu_sub.set(f"{idle_str}\nSensor via HWiNFO/LHM")
            self.th_cpu_badge.set("BOOST")

        # KPI 2: GPU + atualiza cabeçalho e gauge da aba Ativo
        if gpu and gpu.get("temp_c") is not None:
            gt = gpu["temp_c"]
            self.th_gpu_val.set(f"{gt:.0f} °C")
            fan_txt = f"Fan {gpu['fan_pct']:.0f}%" if gpu.get("fan_pct") is not None else "Fan Auto"
            pwr_txt = f"{gpu['power_w']:.0f} W" if gpu.get("power_w") is not None else ""
            util_txt = f"Uso {gpu['util_pct']:.0f}%" if gpu.get("util_pct") is not None else ""
            sub_gpu = " • ".join(x for x in (fan_txt, pwr_txt, util_txt) if x)
            self.th_gpu_sub.set(sub_gpu)
            self.th_gpu_badge.set(gpu["source"])
            if hasattr(self, "hdr_gpu_var"):
                self.hdr_gpu_var.set(f"{gt:.0f} °C")
            if hasattr(self, "gauge_power") and psutil.sensors_battery() is None:
                g_clr = CLR_DANGER if gt >= 82 else (CLR_WARNING if gt >= 68 else CLR_SUCCESS)
                self.gauge_power.set_value(min(1.0, gt / 95.0), f"{gt:.0f}°C", sub_gpu, color=g_clr, badge="GPU")
        else:
            self.th_gpu_val.set("N/A")
            self.th_gpu_sub.set("Sem sensor GPU")
            self.th_gpu_badge.set("GPU")

        # KPI 3: Energia + destaque do plano ativo
        self.th_pwr_val.set(pwr.get("name", "N/A")[:15])
        mn = f"{pwr['min_pct']}%" if pwr.get("min_pct") is not None else "--"
        mx = f"{pwr['max_pct']}%" if pwr.get("max_pct") is not None else "--"
        self.th_pwr_sub.set(f"Mín {mn} • Máx {mx}")
        self.th_pwr_badge.set("ATIVO")

        active_guid = (pwr.get("guid") or "").lower()
        for k, btn in getattr(self, "pwr_plan_btns", {}).items():
            guid = ThermalAndHealthCollector.POWER_PLANS[k][0].lower()
            if guid == active_guid:
                btn.configure(fg_color="#16304A", border_color=CLR_ACCENT_BLUE)
            else:
                btn.configure(fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER)

        # KPI 4: Estabilidade
        w_cnt = whea.get("whea_24h", 0)
        kp_cnt = whea.get("kp41_24h", 0)
        self.th_whea_val.set("ESTÁVEL" if (w_cnt == 0 and kp_cnt == 0) else f"{w_cnt + kp_cnt} ALERTA(S)")
        self.th_whea_sub.set(f"WHEA: {w_cnt} • KP41: {kp_cnt}")
        self.th_whea_badge.set("OK" if (w_cnt == 0 and kp_cnt == 0) else "ALERTA")

        # Lista de vilões térmicos com barra proporcional visual
        for w in self.culprits_container.winfo_children():
            w.destroy()
        culprits = data["culprits"]
        if not culprits:
            ctk.CTkLabel(
                self.culprits_container,
                text=" Nenhum processo impedindo repouso da CPU.",
                image=IconBank.get("check_circle", size=15, color=CLR_SUCCESS),
                compound="left",
                font=("Segoe UI", 11, "bold"),
                text_color=CLR_SUCCESS
            ).pack(anchor="w", pady=6)
        else:
            for c in culprits:
                sev_clr = CLR_DANGER if c["severity"] == "crit" else (CLR_WARNING if c["severity"] == "warn" else CLR_SUCCESS)
                sev_ico = "alert_triangle" if c["severity"] != "ok" else "check_circle"
                row = ctk.CTkFrame(self.culprits_container, fg_color=CLR_SURFACE, corner_radius=8, border_color="#1C263B", border_width=1)
                row.pack(fill="x", pady=3)

                left = ctk.CTkFrame(row, fg_color="transparent")
                left.pack(side="left", fill="x", expand=True, padx=10, pady=6)
                top_l = ctk.CTkFrame(left, fg_color="transparent")
                top_l.pack(fill="x")
                ctk.CTkLabel(top_l, text=f" {c['name']}", image=IconBank.get(sev_ico, size=14, color=sev_clr), compound="left", font=("Segoe UI", 11, "bold"), text_color=CLR_TEXT_PRIMARY).pack(side="left")
                ctk.CTkLabel(top_l, text=f"PID {c['pid']} • {c['ram_mb']:.0f} MB", font=("Consolas", 10), text_color=CLR_TEXT_MUTED).pack(side="left", padx=8)
                ctk.CTkLabel(top_l, text=f"{c['thread_pct']:.1f}% thread", font=("Consolas", 10, "bold"), text_color=sev_clr).pack(side="right")

                bar = ctk.CTkProgressBar(left, height=5, corner_radius=3, progress_color=sev_clr, fg_color="#1B2336")
                bar.pack(fill="x", pady=(4, 0))
                bar.set(min(1.0, c["thread_pct"] / 100.0))

                ctk.CTkButton(
                    row, text="", image=IconBank.get("x_circle", size=14, color="#FCA5A5"), width=30, height=28, corner_radius=6,
                    fg_color="#3A1C1C", hover_color=CLR_DANGER,
                    command=lambda pid=c["pid"], nm=c["name"]: self._kill_thermal_culprit(pid, nm)
                ).pack(side="right", padx=(3, 8), pady=6)
                if c.get("exe") and os.path.isfile(c["exe"]):
                    ctk.CTkButton(
                        row, text="", image=IconBank.get("folder", size=14, color=CLR_ACCENT_BLUE), width=30, height=28, corner_radius=6,
                        fg_color="#1A2942", hover_color=CLR_ACCENT_HOVER,
                        command=lambda path=c["exe"]: subprocess.Popen(["explorer.exe", f"/select,{path}"])
                    ).pack(side="right", padx=3, pady=6)

        # Saúde SMART dos discos com barra de desgaste
        for w in self.smart_container.winfo_children():
            w.destroy()
        smart_list = data["smart"]
        if not smart_list:
            ctk.CTkLabel(self.smart_container, text="Sensores SMART requerem modo Administrador em alguns controladores.", font=("Segoe UI", 11), text_color=CLR_TEXT_MUTED).pack(anchor="w", pady=6)
        else:
            for d in smart_list:
                healthy = str(d.get("health", "")).lower() == "healthy"
                clr = CLR_SUCCESS if healthy else CLR_DANGER
                temp_str = f"{d['temp_c']} °C" if d.get("temp_c") else "-- °C"
                wear_pct = d.get("wear_pct")
                wear_str = f"Desgaste {wear_pct}%" if wear_pct is not None else "Desgaste --"
                row = ctk.CTkFrame(self.smart_container, fg_color=CLR_SURFACE, corner_radius=8, border_color="#1C263B", border_width=1)
                row.pack(fill="x", pady=3)
                ctk.CTkLabel(row, text=f" {d['name']}", image=IconBank.get("harddrive", size=16, color=clr), compound="left", font=("Segoe UI", 11, "bold"), text_color=CLR_TEXT_PRIMARY).pack(side="left", padx=10, pady=8)
                ctk.CTkLabel(row, text=f" {d.get('media', 'SSD')} • {d.get('size_gb', 0)} GB ", font=("Consolas", 10), text_color=CLR_TEXT_MUTED, fg_color="#141C2E", corner_radius=5).pack(side="left", padx=4)
                ctk.CTkLabel(row, text=f" {d.get('health', 'N/A')} ", font=("Consolas", 10, "bold"), text_color=clr, fg_color=("#122B23" if healthy else "#3A1C1C"), corner_radius=6).pack(side="right", padx=(4, 10), pady=6)
                ctk.CTkLabel(row, text=f" {temp_str}", image=IconBank.get("thermometer", size=13, color=CLR_WARNING), compound="left", font=("Consolas", 10, "bold"), text_color=CLR_TEXT_PRIMARY).pack(side="right", padx=8)
                ctk.CTkLabel(row, text=wear_str, font=("Consolas", 10), text_color=CLR_TEXT_MUTED).pack(side="right", padx=8)

        # Recomendações visuais com ícones SVG
        for w in self.recs_container.winfo_children():
            w.destroy()
        ico_map = {"🔴": "alert_triangle", "🟡": "alert_triangle", "🟢": "check_circle", "⚡": "zap", "🍃": "leaf", "🛡️": "shield_check", "❄️": "thermometer", "💨": "check_circle", "🔥": "flame", "🚨": "shield_alert", "🌡️": "thermometer", "⚠️": "alert_triangle"}
        for emoji_key, color, text in data["recs"]:
            svg_name = ico_map.get(emoji_key, "sparkles")
            row = ctk.CTkFrame(self.recs_container, fg_color=CLR_SURFACE, corner_radius=8)
            row.pack(fill="x", pady=2)
            ctk.CTkLabel(row, text=f"  {text}", image=IconBank.get(svg_name, size=15, color=color), compound="left", font=("Segoe UI", 11), text_color=color, anchor="w", justify="left", wraplength=660).pack(fill="x", padx=10, pady=6)

    def _kill_thermal_culprit(self, pid, name):
        self.kill_process(pid, name)
        self.after(900, self.run_thermal_scan)

    # --------------------------------------------------------------------------
    # ABA 3: CONTROLE OPERACIONAL (ACTION DECK SVG + SERVIÇOS EM 2 COLUNAS)
    # --------------------------------------------------------------------------
    def build_device_control_tab(self):
        scroll = ctk.CTkScrollableFrame(self.tab_control, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=4, pady=4)

        # 1. Ações Rápidas estilo Stream Deck (Ícones SVG coloridos)
        action_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        action_card.pack(fill="x", padx=5, pady=(2, 10))
        section_title(action_card, "zap", "AÇÕES RÁPIDAS DO DISPOSITIVO", color=CLR_ACCENT_BLUE, font_size=12, pady=(10, 6))

        btn_grid = ctk.CTkFrame(action_card, fg_color="transparent")
        btn_grid.pack(fill="x", padx=12, pady=(0, 12))
        for col in range(5):
            btn_grid.grid_columnconfigure(col, weight=1)

        self.create_action_btn(btn_grid, 0, 0, "Bloquear", self.action_lock_workstation, "#18243A", "lock", CLR_ACCENT_BLUE)
        self.create_action_btn(btn_grid, 0, 1, "Explorer", self.action_restart_explorer, "#18243A", "refresh", CLR_ACCENT_BLUE)
        self.create_action_btn(btn_grid, 0, 2, "Otimizar RAM", self.action_purge_ram, "#18243A", "sparkles", CLR_VIOLET)
        self.create_action_btn(btn_grid, 0, 3, "Reiniciar", self.action_reboot_pc, "#332210", "refresh", CLR_WARNING)
        self.create_action_btn(btn_grid, 0, 4, "Desligar", self.action_shutdown_pc, "#3B181C", "power", CLR_DANGER)
        self.create_action_btn(btn_grid, 1, 0, "Servidores", self.open_shutdown_calculator, "#152338", "server", CLR_ACCENT_BLUE)
        self.create_action_btn(btn_grid, 1, 1, "Discos", lambda: StorageManager(self), "#152338", "harddrive", CLR_SUCCESS)
        self.create_action_btn(btn_grid, 1, 2, "Startup", lambda: StartupManagerWindow(self), "#152338", "rocket", CLR_WARNING)
        self.create_action_btn(btn_grid, 1, 3, "Térmica", self.open_thermal_analysis, "#231A34", "thermometer", CLR_VIOLET)
        self.create_action_btn(btn_grid, 1, 4, "Cancelar", self.cancel_scheduled_shutdown, "#351B1F", "x_circle", CLR_DANGER)

        # 2. Monitor de Processos
        proc_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        proc_card.pack(fill="x", padx=5, pady=(0, 10))

        proc_header = section_title(proc_card, "activity", "MONITOR DE PROCESSOS", color=CLR_ACCENT_BLUE, font_size=12, pady=(10, 6))
        self.proc_search = ctk.CTkEntry(proc_header, placeholder_text="Filtrar nome ou PID...", width=180, height=28, corner_radius=7, fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.proc_search.pack(side="right", padx=(8, 0))
        self.proc_search.bind("<KeyRelease>", lambda e: self.filter_process_table())

        ctk.CTkButton(proc_header, text="", image=IconBank.get("refresh", size=14, color=CLR_TEXT_PRIMARY), width=32, height=28, corner_radius=7, command=self.refresh_process_table, fg_color="#1A2942", hover_color=CLR_ACCENT_HOVER).pack(side="right")

        table_head = ctk.CTkFrame(proc_card, fg_color=CLR_SURFACE, height=26, corner_radius=6)
        table_head.pack(fill="x", padx=14, pady=(2, 2))
        ctk.CTkLabel(table_head, text="PID", font=("Consolas", 10, "bold"), width=65, anchor="w", text_color=CLR_TEXT_MUTED).pack(side="left", padx=8)
        ctk.CTkLabel(table_head, text="Processo", font=("Segoe UI", 10, "bold"), anchor="w", text_color=CLR_TEXT_MUTED).pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(table_head, text="CPU", font=("Consolas", 10, "bold"), width=60, anchor="e", text_color=CLR_TEXT_MUTED).pack(side="left", padx=5)
        ctk.CTkLabel(table_head, text="Memória", font=("Consolas", 10, "bold"), width=110, anchor="e", text_color=CLR_TEXT_MUTED).pack(side="left", padx=5)
        ctk.CTkLabel(table_head, text="", width=42).pack(side="left", padx=5)

        self.proc_container = ctk.CTkFrame(proc_card, fg_color="transparent")
        self.proc_container.pack(fill="x", padx=14, pady=(0, 10))
        self.cached_procs = []
        ctk.CTkLabel(self.proc_container, text="Amostrando uso real de CPU dos processos...", font=("Segoe UI", 11), text_color=CLR_TEXT_MUTED).pack(pady=10)

        # 3. Controle de 14 Serviços Essenciais (Grid Compacto em 2 Colunas)
        svc_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        svc_card.pack(fill="x", padx=5, pady=(0, 10))

        svc_head = section_title(svc_card, "sliders", "SERVIÇOS DO WINDOWS", color=CLR_ACCENT_BLUE, font_size=12, pady=(10, 6))
        self.lbl_svc_summary = ctk.CTkLabel(svc_head, text="", font=("Consolas", 10, "bold"), text_color=CLR_TEXT_MUTED)
        self.lbl_svc_summary.pack(side="left", padx=10)

        self.svc_search = ctk.CTkEntry(svc_head, placeholder_text="Filtrar serviço...", width=165, height=28, corner_radius=7, fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.svc_search.pack(side="right", padx=(8, 0))
        self.svc_search.bind("<KeyRelease>", lambda e: self.render_services())

        ctk.CTkButton(svc_head, text="", image=IconBank.get("refresh", size=14, color=CLR_TEXT_PRIMARY), width=32, height=28, corner_radius=7, command=self.render_services, fg_color="#1A2942", hover_color=CLR_ACCENT_HOVER).pack(side="right")

        self.svc_container = ctk.CTkFrame(svc_card, fg_color="transparent")
        self.svc_container.pack(fill="x", padx=12, pady=(0, 10))
        self.svc_container.grid_columnconfigure(0, weight=1)
        self.svc_container.grid_columnconfigure(1, weight=1)
        self.render_services()

        # 4. Atalhos Nativos do Windows
        tools_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        tools_card.pack(fill="x", padx=5, pady=(0, 8))
        section_title(tools_card, "brand_windows", "CONSOLES NATIVOS", color=CLR_BRAND_WIN, font_size=12, pady=(10, 6))

        tools_grid = ctk.CTkFrame(tools_card, fg_color="transparent")
        tools_grid.pack(fill="x", padx=12, pady=(0, 12))
        for col in range(4):
            tools_grid.grid_columnconfigure(col, weight=1)

        self.create_shortcut_btn(tools_grid, 0, 0, "Dispositivos", "devmgmt.msc", "cpu")
        self.create_shortcut_btn(tools_grid, 0, 1, "Tarefas", "taskmgr", "activity")
        self.create_shortcut_btn(tools_grid, 0, 2, "Rede (NCPA)", "control ncpa.cpl", "ethernet")
        self.create_shortcut_btn(tools_grid, 0, 3, "Discos", "diskmgmt.msc", "harddrive")
        self.create_shortcut_btn(tools_grid, 1, 0, "Eventos", "eventvwr.msc", "alert_triangle")
        self.create_shortcut_btn(tools_grid, 1, 1, "Serviços", "services.msc", "sliders")
        self.create_shortcut_btn(tools_grid, 1, 2, "Recursos", "resmon", "gauge")
        self.create_shortcut_btn(tools_grid, 1, 3, "Painel Controle", "control", "wrench")
        self.create_shortcut_btn(tools_grid, 2, 0, "Ninite (WPF)", self.launch_ninite_assistant, "download")
        self.create_shortcut_btn(tools_grid, 2, 1, "Regedit", "regedit", "terminal")
        self.create_shortcut_btn(tools_grid, 2, 2, "Msconfig", "msconfig", "sliders")
        self.create_shortcut_btn(tools_grid, 2, 3, "Sistema", "sysdm.cpl", "monitor")

    def launch_ninite_assistant(self):
        if not os.path.isfile(SHOREKEEPER_PS1):
            messagebox.showwarning(
                "Assistente não encontrado",
                f"O arquivo auxiliar Shorekeeper.ps1 não foi encontrado em:\n{SHOREKEEPER_PS1}",
                parent=self
            )
            return

        target_ps1 = SHOREKEEPER_PS1
        if getattr(sys, "frozen", False):
            try:
                base_cache = os.path.join(
                    os.environ.get("LOCALAPPDATA", tempfile.gettempdir()),
                    "ShorekeeperAssetControl",
                    "modules"
                )
                os.makedirs(base_cache, exist_ok=True)
                target_ps1 = os.path.join(base_cache, "Shorekeeper.ps1")
                shutil.copy2(SHOREKEEPER_PS1, target_ps1)
                if os.path.isfile(SHOREKEEPER_IMG):
                    shutil.copy2(SHOREKEEPER_IMG, os.path.join(base_cache, "Shorekeeper.png"))
            except Exception:
                target_ps1 = SHOREKEEPER_PS1

        ps_exe = shutil.which("powershell.exe") or "powershell"
        subprocess.Popen([ps_exe, "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", target_ps1])

    def create_action_btn(self, parent, r, c, text, cmd, bg_color, icon_name=None, icon_color=CLR_ACCENT_BLUE):
        ico = IconBank.get(icon_name, size=17, color=icon_color) if icon_name else None
        btn = ctk.CTkButton(
            parent,
            text=f" {text}" if ico else text,
            image=ico,
            compound="left",
            command=cmd,
            fg_color=bg_color,
            hover_color=CLR_ACCENT_HOVER,
            height=38,
            corner_radius=9,
            font=("Segoe UI", 11, "bold"),
            border_color="#263650",
            border_width=1
        )
        btn.grid(row=r, column=c, padx=4, pady=4, sticky="ew")

    def create_shortcut_btn(self, parent, r, c, text, cmd, icon_name="terminal"):
        handler = cmd if callable(cmd) else (lambda c_str=cmd: subprocess.Popen(c_str, shell=True))
        btn = ctk.CTkButton(
            parent,
            text=f" {text}",
            image=IconBank.get(icon_name, size=14, color=CLR_ACCENT_BLUE),
            compound="left",
            anchor="w",
            command=handler,
            fg_color=CLR_SURFACE,
            hover_color="#1D2A42",
            height=31,
            corner_radius=8,
            font=("Segoe UI", 11),
            border_color=CLR_CARD_BORDER,
            border_width=1
        )
        btn.grid(row=r, column=c, padx=4, pady=3, sticky="ew")

    # Ações de Controle
    def action_lock_workstation(self):
        self.speak("Bloqueando estação de trabalho...")
        ctypes.windll.user32.LockWorkStation()

    def action_restart_explorer(self):
        self.speak("Reiniciando processo Windows Explorer...")
        def _task():
            silent_run("taskkill /f /im explorer.exe")
            time.sleep(0.6)
            try:
                subprocess.Popen(["explorer.exe"])
            except Exception:
                silent_run("start explorer.exe")
            self.safe_after(1200, lambda: self.speak("Windows Explorer reiniciado com sucesso."))
        threading.Thread(target=_task, daemon=True).start()

    def action_purge_ram(self):
        self.speak("Executando otimização e limpeza de cache de memória RAM...")
        def _task():
            freed = 0
            # PROCESS_QUERY_INFORMATION (0x0400) | PROCESS_SET_QUOTA (0x0100)
            access_flags = 0x0500
            for proc in psutil.process_iter(['pid']):
                pid = proc.info.get('pid')
                if not pid or pid <= 4:
                    continue
                try:
                    handle = ctypes.windll.kernel32.OpenProcess(access_flags, False, pid)
                    if handle:
                        try:
                            if ctypes.windll.psapi.EmptyWorkingSet(handle):
                                freed += 1
                        finally:
                            ctypes.windll.kernel32.CloseHandle(handle)
                except Exception:
                    pass
            self.safe_after(300, lambda: self.speak(f"Memória otimizada. Conjuntos de trabalho de {freed} processos foram liberados."))
        threading.Thread(target=_task, daemon=True).start()

    def action_reboot_pc(self):
        if messagebox.askyesno("Confirmar Reinicialização", "Deseja realmente reiniciar o computador agora?", parent=self):
            self.speak("Comando de reinicialização emitido. Até logo, Rover.")
            silent_run("shutdown /r /t 5 /c \"Reiniciando via Shorekeeper Assistant\"")

    def action_shutdown_pc(self):
        if messagebox.askyesno("Confirmar Desligamento", "Deseja realmente desligar o computador agora?", parent=self):
            self.speak("Iniciando rotina de desligamento. Encerrando operações...")
            silent_run("shutdown /s /t 5 /c \"Desligando via Shorekeeper Assistant\"")

    # Processos (amostragem real assíncrona de CPU para nunca exibir 0.0% frio)
    def refresh_process_table(self):
        if getattr(self, "_proc_sampling", False):
            return
        self._proc_sampling = True

        def _worker():
            try:
                cores = max(1, psutil.cpu_count(logical=True) or 1)
                procs = []
                for p in psutil.process_iter(['pid', 'name', 'memory_percent', 'memory_info']):
                    try:
                        if p.info.get('pid') in (0, None):
                            continue
                        p.cpu_percent(interval=None)
                        procs.append(p)
                    except Exception:
                        pass
                time.sleep(0.35)
                rows = []
                for p in procs:
                    try:
                        cpu_val = p.cpu_percent(interval=None) or 0.0
                        mem_pct = p.memory_percent() or 0.0
                        mem_info = p.memory_info()
                        rows.append({
                            'pid': p.pid,
                            'name': p.name(),
                            'cpu_norm': min(100.0, cpu_val / cores),
                            'memory_percent': mem_pct,
                            'rss_bytes': mem_info.rss if mem_info else 0,
                        })
                    except Exception:
                        pass
                rows.sort(
                    key=lambda x: (round(x.get('cpu_norm') or 0.0, 1), x.get('memory_percent') or 0.0),
                    reverse=True
                )
                def _apply(data=rows):
                    self.cached_procs = data
                    self.filter_process_table()
                self.safe_after(0, _apply)
            finally:
                self._proc_sampling = False

        threading.Thread(target=_worker, daemon=True).start()

    def filter_process_table(self):
        for w in self.proc_container.winfo_children():
            w.destroy()

        query = self.proc_search.get().strip().lower()
        items = self.cached_procs
        if query:
            items = [p for p in items if query in (p.get('name') or '').lower() or query in str(p.get('pid'))]

        for p in items[:12]:
            pid = p.get('pid')
            name = p.get('name') or 'N/A'
            cpu = p.get('cpu_norm') or 0.0
            mem_pct = p.get('memory_percent') or 0.0
            mem_mb = (p.get('rss_bytes') or 0) / (1024 * 1024)

            row = ctk.CTkFrame(self.proc_container, fg_color="transparent", height=28)
            row.pack(fill="x", pady=1)

            ctk.CTkLabel(row, text=str(pid), font=("Consolas", 10), width=70, anchor="w", text_color=CLR_TEXT_MUTED).pack(side="left", padx=5)
            ctk.CTkLabel(row, text=name, font=("Segoe UI", 11), anchor="w", text_color=CLR_TEXT_PRIMARY).pack(side="left", fill="x", expand=True)
            cpu_clr = CLR_DANGER if cpu >= 25.0 else (CLR_WARNING if cpu >= 8.0 else CLR_ACCENT_BLUE)
            ctk.CTkLabel(row, text=f"{cpu:.1f}%", font=("Consolas", 10, "bold"), width=70, anchor="e", text_color=cpu_clr).pack(side="left", padx=5)
            ctk.CTkLabel(row, text=f"{mem_mb:.0f} MB ({mem_pct:.1f}%)", font=("Consolas", 10), width=110, anchor="e", text_color=CLR_TEXT_MUTED).pack(side="left", padx=5)

            btn_kill = ctk.CTkButton(
                row,
                text="",
                image=IconBank.get("x_circle", size=14, color="#FCA5A5"),
                width=32,
                height=24,
                corner_radius=6,
                fg_color="#3A1C1C",
                hover_color=CLR_DANGER,
                command=lambda p_id=pid, p_name=name: self.kill_process(p_id, p_name)
            )
            btn_kill.pack(side="left", padx=5)

    def kill_process(self, pid, name):
        if messagebox.askyesno("Finalizar Processo", f"Deseja encerrar forçadamente:\n\n{name} (PID: {pid})?", parent=self):
            try:
                proc = psutil.Process(pid)
                proc.terminate()
                self.speak(f"Processo {name} (PID {pid}) foi finalizado.")
                self.after(500, self.refresh_process_table)
            except Exception as e:
                messagebox.showerror("Erro ao Finalizar", f"Falha ao encerrar processo:\n{e}", parent=self)

    # Serviços Essenciais em grid compacto de 2 colunas com ícones SVG
    def render_services(self):
        for w in self.svc_container.winfo_children():
            w.destroy()

        essential_services = [
            ("Spooler", "Impressão", "file_pdf"),
            ("wuauserv", "Windows Update", "refresh"),
            ("BITS", "BITS Transfer", "download"),
            ("AudioSrv", "Áudio", "activity"),
            ("Dhcp", "Cliente DHCP", "ethernet"),
            ("Dnscache", "Cliente DNS", "globe"),
            ("WlanSvc", "Wi-Fi / WLAN", "wifi"),
            ("bthserv", "Bluetooth", "plug"),
            ("W32Time", "Horário NTP", "clock"),
            ("WSearch", "Windows Search", "search"),
            ("SysMain", "SysMain", "zap"),
            ("TermService", "Acesso RDP", "monitor"),
            ("WinRM", "WinRM Remoto", "server"),
            ("mpssvc", "Firewall Defender", "shield_check"),
        ]

        query = self.svc_search.get().strip().lower() if hasattr(self, "svc_search") else ""
        running_count = 0
        stopped_count = 0
        shown_idx = 0

        for svc_name, display, ico_name in essential_services:
            if query and query not in svc_name.lower() and query not in display.lower():
                continue

            start_type = ""
            is_running = False
            try:
                svc = psutil.win_service_get(svc_name)
                st = svc.status()
                is_running = (st == 'running')
                try:
                    st_map = {"automatic": "Auto", "manual": "Manual", "disabled": "Desat."}
                    start_type = st_map.get(svc.start_type(), svc.start_type())
                except Exception:
                    pass
            except Exception:
                pass

            if is_running:
                running_count += 1
            else:
                stopped_count += 1

            r_idx = shown_idx // 2
            c_idx = shown_idx % 2
            shown_idx += 1

            badge_color = CLR_SUCCESS if is_running else CLR_DANGER
            row = ctk.CTkFrame(self.svc_container, fg_color=CLR_SURFACE, corner_radius=8, border_color="#1C263B", border_width=1)
            row.grid(row=r_idx, column=c_idx, padx=3, pady=3, sticky="ew")

            col_info = ctk.CTkFrame(row, fg_color="transparent")
            col_info.pack(side="left", padx=8, pady=6, fill="x", expand=True)

            ctk.CTkLabel(col_info, text="●", text_color=badge_color, font=("Segoe UI", 11)).pack(side="left", padx=(0, 5))
            ico = IconBank.get(ico_name, size=14, color=(CLR_ACCENT_BLUE if is_running else CLR_TEXT_MUTED))
            if ico:
                ctk.CTkLabel(col_info, text="", image=ico).pack(side="left", padx=(0, 5))
            ctk.CTkLabel(col_info, text=display, font=("Segoe UI", 11, "bold"), text_color=CLR_TEXT_PRIMARY).pack(side="left")
            if start_type:
                ctk.CTkLabel(col_info, text=f" {start_type}", font=("Consolas", 9), text_color=CLR_TEXT_MUTED).pack(side="left", padx=4)

            btns = ctk.CTkFrame(row, fg_color="transparent")
            btns.pack(side="right", padx=6, pady=5)

            if is_running:
                ctk.CTkButton(
                    btns, text="", image=IconBank.get("refresh", size=13, color=CLR_ACCENT_BLUE), width=28, height=24, corner_radius=6,
                    fg_color="#1A2942", hover_color=CLR_ACCENT_HOVER,
                    command=lambda s=svc_name: self.control_service("restart", s)
                ).pack(side="left", padx=2)
                ctk.CTkButton(
                    btns, text="", image=IconBank.get("stop", size=12, color="#FCA5A5"), width=28, height=24, corner_radius=6,
                    fg_color="#3A1C1C", hover_color=CLR_DANGER,
                    command=lambda s=svc_name: self.control_service("stop", s)
                ).pack(side="left", padx=2)
            else:
                ctk.CTkButton(
                    btns, text="", image=IconBank.get("play", size=12, color=CLR_SUCCESS), width=32, height=24, corner_radius=6,
                    fg_color="#163026", hover_color="#059669",
                    command=lambda s=svc_name: self.control_service("start", s)
                ).pack(side="left", padx=2)

        if hasattr(self, "lbl_svc_summary"):
            self.lbl_svc_summary.configure(text=f"● {running_count} ativos  •  {stopped_count} parados")

    def control_service(self, action, svc_name):
        self.speak(f"Executando '{action}' no serviço {svc_name}...")
        cmd = ""
        if action == "restart":
            cmd = f"net stop {svc_name} & net start {svc_name}"
        elif action == "stop":
            cmd = f"net stop {svc_name}"
        elif action == "start":
            cmd = f"net start {svc_name}"

        run_cmd_async(cmd, as_admin=True, on_done=lambda code: self.after(1500, self.render_services))

    # --------------------------------------------------------------------------
    # ABA 4: MANUTENÇÃO & REPARO (CARDS COM BADGE SVG + CONSOLE AO VIVO)
    # --------------------------------------------------------------------------
    def build_maintenance_tab(self):
        scroll = ctk.CTkScrollableFrame(self.tab_maint, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=4, pady=4)

        # Grid de Ferramentas de Manutenção (2x4 com ícones SVG)
        grid_maint = ctk.CTkFrame(scroll, fg_color="transparent")
        grid_maint.pack(fill="x", pady=(2, 10))
        grid_maint.grid_columnconfigure(0, weight=1)
        grid_maint.grid_columnconfigure(1, weight=1)

        self.create_maintenance_card(grid_maint, 0, 0, "DISM RestoreHealth", "Repara imagem do Windows", "Executar", self.run_dism_tool, "wrench", CLR_ACCENT_BLUE)
        self.create_maintenance_card(grid_maint, 0, 1, "SFC Scannow", "Integridade de arquivos", "Iniciar", self.run_sfc_tool, "shield_check", CLR_SUCCESS)
        self.create_maintenance_card(grid_maint, 1, 0, "Limpeza Profunda", "Caches e temporários", "Limpar", self.run_deep_cleanup, "trash", CLR_WARNING)
        self.create_maintenance_card(grid_maint, 1, 1, "Winget Upgrade", "Atualiza todos os apps", "Atualizar", self.run_winget_upgrade, "download", CLR_VIOLET)
        self.create_maintenance_card(grid_maint, 2, 0, f"Chkdsk ({SYSTEM_DRIVE})", "Verificação no próximo boot", "Agendar", self.run_chkdsk_tool, "harddrive", CLR_ACCENT_BLUE)
        self.create_maintenance_card(grid_maint, 2, 1, "Ponto de Restauração", "Checkpoint de segurança", "Criar", self.create_system_restore_point, "clock", CLR_SUCCESS)
        self.create_maintenance_card(grid_maint, 3, 0, "Defender Quick Scan", "Análise rápida de malware", "Escanear", self.run_defender_quick_scan, "shield_alert", CLR_DANGER)
        self.create_maintenance_card(grid_maint, 3, 1, "Reparo de Rede", "DNS + ARP + Reset TCP/IP", "Reparar", self.run_full_network_reset, "globe", CLR_ACCENT_BLUE)

        # Terminal Integrado de Execução ao Vivo
        term_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        term_card.pack(fill="both", expand=True, padx=5, pady=(0, 8))

        head_term = section_title(term_card, "terminal", "CONSOLE AO VIVO", color=CLR_ACCENT_BLUE, font_size=12, pady=(10, 6))
        ctk.CTkButton(head_term, text="", image=IconBank.get("trash", size=14, color="#FCA5A5"), width=32, height=26, corner_radius=6, command=self.clear_console, fg_color="#2D1B20", hover_color=CLR_DANGER).pack(side="right", padx=(5, 0))
        ctk.CTkButton(head_term, text=" Copiar", image=IconBank.get("copy", size=13, color=CLR_TEXT_PRIMARY), compound="left", width=80, height=26, corner_radius=6, command=self.copy_console, fg_color="#1A2942", hover_color=CLR_ACCENT_HOVER, font=("Segoe UI", 10, "bold")).pack(side="right")

        self.console_box = ctk.CTkTextbox(term_card, font=("Consolas", 11), height=200, fg_color="#080B12", text_color="#A5F3FC", corner_radius=8)
        self.console_box.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        self.console_box.insert("end", "[Shorekeeper] Console inicializado. Pronto para operações.\n")

    def create_maintenance_card(self, parent, r, c, title, desc, btn_text, cmd, icon_name="wrench", icon_color=CLR_ACCENT_BLUE):
        card = ctk.CTkFrame(parent, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        card.grid(row=r, column=c, padx=5, pady=4, sticky="nsew")

        ico_box = ctk.CTkFrame(card, width=38, height=38, corner_radius=10, fg_color=CLR_SURFACE, border_color="#1F2C45", border_width=1)
        ico_box.pack(side="left", padx=(12, 0), pady=12)
        ico_box.pack_propagate(False)
        ico = IconBank.get(icon_name, size=19, color=icon_color)
        if ico:
            ctk.CTkLabel(ico_box, text="", image=ico).place(relx=0.5, rely=0.5, anchor="center")

        info = ctk.CTkFrame(card, fg_color="transparent")
        info.pack(side="left", padx=10, pady=10, fill="x", expand=True)
        ctk.CTkLabel(info, text=title, font=("Segoe UI", 12, "bold"), text_color=CLR_TEXT_PRIMARY).pack(anchor="w")
        ctk.CTkLabel(info, text=desc, font=("Segoe UI", 10), text_color=CLR_TEXT_MUTED).pack(anchor="w")

        ctk.CTkButton(
            card,
            text=btn_text,
            command=cmd,
            fg_color="#1A2942",
            hover_color=CLR_ACCENT_HOVER,
            border_color="#2A3E60",
            border_width=1,
            width=86,
            height=30,
            corner_radius=8,
            font=("Segoe UI", 11, "bold")
        ).pack(side="right", padx=12)

    def log_to_console(self, text):
        def _write():
            if hasattr(self, "console_box") and self.console_box.winfo_exists():
                self.console_box.insert("end", text + "\n")
                self.console_box.see("end")
        self.safe_after(0, _write)

    def clear_console(self):
        self.console_box.delete("1.0", "end")

    def copy_console(self):
        self.clipboard_clear()
        self.clipboard_append(self.console_box.get("1.0", "end"))
        self.speak("Logs do console copiados para a área de transferência.")

    def run_dism_tool(self):
        self.speak("Iniciando varredura DISM RestoreHealth...")
        self.log_to_console("\n[OPERACAO]: dism /online /cleanup-image /restorehealth")
        run_cmd_async("dism /online /cleanup-image /restorehealth", on_line=self.log_to_console, on_done=lambda c: self.speak("DISM finalizado."), as_admin=True)

    def run_sfc_tool(self):
        self.speak("Iniciando verificação SFC Scannow...")
        self.log_to_console("\n[OPERACAO]: sfc /scannow")
        run_cmd_async("sfc /scannow", on_line=self.log_to_console, on_done=lambda c: self.speak("SFC Scannow finalizado."), as_admin=True)

    def run_deep_cleanup(self):
        self.speak("Iniciando protocolo de limpeza profunda do sistema...")
        self.log_to_console("\n[OPERACAO]: Limpeza de Arquivos Temporarios e Cache...")
        def _worker():
            count = 0
            temp_dirs = [
                tempfile.gettempdir(),
                os.path.join(os.environ.get("SystemRoot", f"{SYSTEM_DRIVE}\\Windows"), "Temp")
            ]
            seen = set()
            for temp_dir in temp_dirs:
                if not temp_dir:
                    continue
                norm_dir = os.path.normcase(os.path.normpath(temp_dir))
                if norm_dir in seen or not os.path.exists(temp_dir):
                    continue
                seen.add(norm_dir)
                try:
                    for entry in os.scandir(temp_dir):
                        try:
                            if entry.is_file(follow_symlinks=False):
                                os.remove(entry.path)
                                count += 1
                            elif entry.is_dir(follow_symlinks=False):
                                shutil.rmtree(entry.path, ignore_errors=True)
                                count += 1
                        except Exception:
                            pass
                except Exception:
                    pass
            self.log_to_console(f"[SUCESSO]: {count} itens temporários foram purgados.")
            self.after(500, lambda: self.speak(f"Limpeza de cache concluída. {count} artefatos removidos."))
            if shutil.which("cleanmgr"):
                subprocess.Popen("cleanmgr /sagerun:1", shell=True)
        threading.Thread(target=_worker, daemon=True).start()

    def run_winget_upgrade(self):
        if not shutil.which("winget"):
            self.log_to_console("[AVISO]: Winget não está instalado nesta máquina (instale 'Instalador de Aplicativo' na Microsoft Store).")
            self.speak("Winget não foi encontrado neste sistema.")
            return
        self.speak("Iniciando atualização de pacotes de software com Winget...")
        self.log_to_console("\n[OPERACAO]: winget upgrade --all")
        run_cmd_async(
            "winget upgrade --all --include-unknown --accept-source-agreements --accept-package-agreements",
            on_line=self.log_to_console,
            on_done=lambda c: self.speak("Atualização via Winget finalizada."),
            as_admin=True
        )

    def run_chkdsk_tool(self):
        drive_letter = SYSTEM_DRIVE[0]
        self.speak(f"Agendando verificação de integridade de disco ({SYSTEM_DRIVE}) para o próximo boot...")
        self.log_to_console(f"\n[OPERACAO]: Agendando verificação offline no volume {SYSTEM_DRIVE}")
        # Independente de idioma (funciona em PT-BR, EN-US, ES, etc.)
        cmd = (
            f'powershell -NoProfile -ExecutionPolicy Bypass -Command '
            f'"try {{ Repair-Volume -DriveLetter {drive_letter} -OfflineScanAndFix -ErrorAction Stop }} '
            f'catch {{ fsutil dirty set {SYSTEM_DRIVE} }}"'
        )
        run_cmd_async(cmd, on_line=self.log_to_console, on_done=lambda c: self.speak("Verificação de disco agendada para o próximo boot."), as_admin=True)

    def create_system_restore_point(self):
        self.speak(f"Criando ponto de restauração do sistema ({SYSTEM_DRIVE})...")
        ps_cmd = (
            f"powershell -NoProfile -ExecutionPolicy Bypass -Command "
            f"\"Enable-ComputerRestore -Drive '{SYSTEM_DRIVE}\\'; "
            f"Checkpoint-Computer -Description 'Shorekeeper_Checkpoint' -RestorePointType 'MODIFY_SETTINGS'\""
        )
        self.log_to_console("\n[OPERACAO]: Criando Ponto de Restauracao...")
        run_cmd_async(ps_cmd, on_line=self.log_to_console, on_done=lambda c: self.speak("Ponto de restauração criado."), as_admin=True)

    def run_defender_quick_scan(self):
        mp_exe = os.path.join(os.environ.get("ProgramFiles", f"{SYSTEM_DRIVE}\\Program Files"), "Windows Defender", "MpCmdRun.exe")
        if not os.path.isfile(mp_exe):
            self.log_to_console("[AVISO]: Windows Defender CLI (MpCmdRun.exe) não encontrado nesta máquina.")
            self.speak("MpCmdRun.exe não encontrado.")
            return
        self.speak("Executando varredura rápida do Windows Defender...")
        self.log_to_console("\n[OPERACAO]: Windows Defender Quick Scan (-ScanType 1)")
        run_cmd_async(f'"{mp_exe}" -Scan -ScanType 1', on_line=self.log_to_console, on_done=lambda c: self.speak("Varredura rápida do Defender concluída."), as_admin=False)

    def run_full_network_reset(self):
        self.speak("Executando limpeza de DNS, ARP e reset TCP/IP...")
        self.log_to_console("\n[OPERACAO]: ipconfig /flushdns & arp -d * & netsh int ip reset")
        run_cmd_async("ipconfig /flushdns & arp -d * & netsh int ip reset", on_line=self.log_to_console, on_done=lambda c: self.speak("Reparo de rede finalizado."), as_admin=True)

    # --------------------------------------------------------------------------
    # ABA 5: REDE & CONECTIVIDADE (SPARKLINES AO VIVO + ÍCONES SVG)
    # --------------------------------------------------------------------------
    def build_network_tab(self):
        scroll = ctk.CTkScrollableFrame(self.tab_net, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=4, pady=4)

        # 1. Sparklines ao vivo Download / Upload
        sp_net = ctk.CTkFrame(scroll, fg_color="transparent")
        sp_net.pack(fill="x", pady=(2, 8))
        sp_net.grid_columnconfigure(0, weight=1)
        sp_net.grid_columnconfigure(1, weight=1)

        self.spark_dl = LiveSparkline(sp_net, "DOWNLOAD AO VIVO", icon_name="download", color=CLR_SUCCESS, height=58, auto_scale=True)
        self.spark_dl.grid(row=0, column=0, padx=5, sticky="nsew")

        self.spark_ul = LiveSparkline(sp_net, "UPLOAD AO VIVO", icon_name="upload", color=CLR_ACCENT_BLUE, height=58, auto_scale=True)
        self.spark_ul.grid(row=0, column=1, padx=5, sticky="nsew")

        # Barra compacta de Gateway / DNS / IP Público
        meta_bar = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=10)
        meta_bar.pack(fill="x", padx=5, pady=(0, 10))
        mb_in = ctk.CTkFrame(meta_bar, fg_color="transparent")
        mb_in.pack(fill="x", padx=12, pady=8)

        self.net_dl_var = tk.StringVar(value="0 KB/s")
        self.net_ul_var = tk.StringVar(value="0 KB/s")
        self.net_gw_var = tk.StringVar(value=" GW: -- | DNS: --")
        self.net_pub_var = tk.StringVar(value="IP Público: --")

        ctk.CTkLabel(mb_in, textvariable=self.net_gw_var, image=IconBank.get("globe", size=14, color=CLR_ACCENT_BLUE), compound="left", font=("Consolas", 11, "bold"), text_color=CLR_TEXT_PRIMARY).pack(side="left", padx=(0, 14))
        ctk.CTkLabel(mb_in, textvariable=self.net_pub_var, font=("Consolas", 11, "bold"), text_color=CLR_WARNING).pack(side="left")

        ctk.CTkButton(mb_in, text=" IP Público", image=IconBank.get("globe", size=13, color=CLR_WARNING), compound="left", width=110, height=26, corner_radius=7, fg_color="#1A2942", hover_color=CLR_ACCENT_HOVER, font=("Segoe UI", 10, "bold"), command=self.lookup_public_ip).pack(side="right")
        ctk.CTkButton(mb_in, text="", image=IconBank.get("refresh", size=13, color=CLR_TEXT_PRIMARY), width=30, height=26, corner_radius=7, fg_color="#152033", hover_color=CLR_ACCENT_HOVER, command=self.refresh_network_meta).pack(side="right", padx=5)

        # 2. Adaptadores Físicos (Ethernet & Wi-Fi)
        net_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        net_card.pack(fill="x", padx=5, pady=(0, 10))
        net_head = section_title(net_card, "ethernet", "ADAPTADORES FÍSICOS (ETHERNET & WI-FI)", color=CLR_ACCENT_BLUE, font_size=12, pady=(10, 4))
        ctk.CTkButton(net_head, text="", image=IconBank.get("refresh", size=14, color=CLR_TEXT_PRIMARY), width=32, height=26, corner_radius=7, command=self.refresh_network_interfaces, fg_color="#1A2942", hover_color=CLR_ACCENT_HOVER).pack(side="right")

        self.net_ifaces_container = ctk.CTkFrame(net_card, fg_color="transparent")
        self.net_ifaces_container.pack(fill="x", padx=14, pady=(0, 10))
        self.render_network_interfaces()

        # 3. Ping + Teste de Porta TCP
        ping_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        ping_card.pack(fill="x", padx=5, pady=(0, 10))
        section_title(ping_card, "activity", "PING & LATÊNCIA", color=CLR_ACCENT_BLUE, font_size=12, pady=(10, 4))

        in_frame = ctk.CTkFrame(ping_card, fg_color="transparent")
        in_frame.pack(fill="x", padx=14, pady=(0, 8))
        self.ping_entry = ctk.CTkEntry(in_frame, placeholder_text="8.8.8.8, 1.1.1.1 ou domínio", height=32, corner_radius=7, fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.ping_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.ping_entry.insert(0, "8.8.8.8")
        ctk.CTkButton(in_frame, text=" Ping", image=IconBank.get("play", size=13, color="#FFFFFF"), compound="left", width=96, height=32, corner_radius=7, command=self.start_ping_test, fg_color=CLR_ACCENT_HOVER, hover_color=CLR_ACCENT_BLUE, font=("Segoe UI", 11, "bold")).pack(side="right")

        self.ping_output = ctk.CTkTextbox(ping_card, height=115, font=("Consolas", 11), fg_color="#080B12", text_color="#A5F3FC", corner_radius=8)
        self.ping_output.pack(fill="x", padx=14, pady=(0, 10))
        self.ping_output.insert("end", "Pronto para teste ICMP.\n")

        # Teste Rápido de Porta TCP
        tcp_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        tcp_card.pack(fill="x", padx=5, pady=(0, 10))
        section_title(tcp_card, "plug", "TESTE DE PORTA TCP", color=CLR_VIOLET, font_size=12, pady=(10, 4))
        tcp_row = ctk.CTkFrame(tcp_card, fg_color="transparent")
        tcp_row.pack(fill="x", padx=14, pady=(0, 10))

        self.tcp_host_entry = ctk.CTkEntry(tcp_row, placeholder_text="Host ou IP", height=32, corner_radius=7, fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.tcp_host_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.tcp_host_entry.insert(0, "google.com")

        self.tcp_port_entry = ctk.CTkEntry(tcp_row, placeholder_text="Porta", width=76, height=32, corner_radius=7, font=("Consolas", 12), fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.tcp_port_entry.pack(side="left", padx=(0, 8))
        self.tcp_port_entry.insert(0, "443")

        ctk.CTkButton(tcp_row, text=" Testar", image=IconBank.get("zap", size=13, color="#FFFFFF"), compound="left", width=98, height=32, corner_radius=7, fg_color="#4C1D95", hover_color="#6D28D9", font=("Segoe UI", 11, "bold"), command=self.run_tcp_port_test).pack(side="left", padx=(0, 10))
        self.lbl_tcp_result = ctk.CTkLabel(tcp_row, text="Pronto", font=("Consolas", 11, "bold"), text_color=CLR_TEXT_MUTED)
        self.lbl_tcp_result.pack(side="right")

        # 4. Reparos Rápidos de Rede
        tools_net = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        tools_net.pack(fill="x", padx=5, pady=(0, 8))
        section_title(tools_net, "wrench", "REPAROS RÁPIDOS", color=CLR_ACCENT_BLUE, font_size=12, pady=(10, 4))

        net_actions = ctk.CTkFrame(tools_net, fg_color="transparent")
        net_actions.pack(fill="x", padx=12, pady=(0, 12))
        for col in range(4):
            net_actions.grid_columnconfigure(col, weight=1)

        self.create_action_btn(net_actions, 0, 0, "Flush DNS", lambda: run_cmd_async("ipconfig /flushdns", on_line=self.log_to_console, as_admin=True), "#18243A", "refresh", CLR_ACCENT_BLUE)
        self.create_action_btn(net_actions, 0, 1, "Renovar IP", lambda: run_cmd_async("ipconfig /release & ipconfig /renew", on_line=self.log_to_console, as_admin=True), "#18243A", "globe", CLR_SUCCESS)
        self.create_action_btn(net_actions, 0, 2, "Reset Winsock", lambda: run_cmd_async("netsh winsock reset", on_line=self.log_to_console, as_admin=True), "#18243A", "wrench", CLR_WARNING)
        self.create_action_btn(net_actions, 0, 3, "Conexões", lambda: subprocess.Popen("control ncpa.cpl", shell=True), "#18243A", "ethernet", CLR_ACCENT_BLUE)

    def render_network_interfaces(self):
        for w in self.net_ifaces_container.winfo_children():
            w.destroy()

        if not self.asset_data['net_interfaces']:
            ctk.CTkLabel(self.net_ifaces_container, text="Nenhum adaptador físico detectado.", font=("Segoe UI", 11), text_color=CLR_TEXT_MUTED).pack(anchor="w", padx=5, pady=10)
            return

        for iface in self.asset_data['net_interfaces']:
            is_up = iface['is_up']
            is_wifi = iface.get('type') == 'Wi-Fi'
            accent = CLR_SUCCESS if is_up else CLR_TEXT_MUTED
            row = ctk.CTkFrame(self.net_ifaces_container, fg_color=CLR_SURFACE, corner_radius=8, border_color="#1C263B", border_width=1)
            row.pack(fill="x", pady=4)

            ico_box = ctk.CTkFrame(row, width=38, height=38, corner_radius=10, fg_color="#131B2E", border_color="#22304C", border_width=1)
            ico_box.pack(side="left", padx=(10, 0), pady=8)
            ico_box.pack_propagate(False)
            ico = IconBank.get("wifi" if is_wifi else "ethernet", size=20, color=accent)
            if ico:
                ctk.CTkLabel(ico_box, text="", image=ico).place(relx=0.5, rely=0.5, anchor="center")

            body = ctk.CTkFrame(row, fg_color="transparent")
            body.pack(side="left", fill="x", expand=True, padx=10, pady=6)

            top = ctk.CTkFrame(body, fg_color="transparent")
            top.pack(fill="x")
            category_title = iface.get('category', iface['name'])
            ctk.CTkLabel(top, text=f"{category_title} — {iface['name']}", font=("Segoe UI", 12, "bold"), text_color=CLR_TEXT_PRIMARY).pack(side="left")
            pill_txt = f" {'CONECTADO' if is_up else 'OFFLINE'} • {iface['speed']} "
            ctk.CTkLabel(top, text=pill_txt, font=("Consolas", 9, "bold"), text_color=accent, fg_color=("#122B23" if is_up else "#1C2230"), corner_radius=5).pack(side="right")

            sub = ctk.CTkFrame(body, fg_color="transparent")
            sub.pack(fill="x", pady=(2, 0))
            ctk.CTkLabel(sub, text=f"IPv4: {iface['ipv4']}", font=("Consolas", 11, "bold"), text_color=CLR_ACCENT_BLUE).pack(side="left")
            ctk.CTkLabel(sub, text=f"MAC: {iface['mac']}", font=("Consolas", 10), text_color=CLR_TEXT_MUTED).pack(side="right")

    def refresh_network_meta(self):
        def _worker():
            meta = ThermalAndHealthCollector.get_network_gateway_dns()
            txt = f" GW: {meta.get('gateway', 'N/A')} | DNS: {meta.get('dns', 'N/A')}"
            self.safe_after(0, lambda t=txt: self.net_gw_var.set(t))
        threading.Thread(target=_worker, daemon=True).start()

    def lookup_public_ip(self):
        self.net_pub_var.set("IP Público: ...")
        def _worker():
            ip = ThermalAndHealthCollector.get_public_ip()
            self.safe_after(0, lambda v=ip: self.net_pub_var.set(f"IP Público: {v}"))
        threading.Thread(target=_worker, daemon=True).start()

    def run_tcp_port_test(self):
        host = self.tcp_host_entry.get().strip()
        port_raw = self.tcp_port_entry.get().strip()
        if not host or not port_raw.isdigit() or not (1 <= int(port_raw) <= 65535):
            self.lbl_tcp_result.configure(text="Host/Porta inválidos", text_color=CLR_WARNING)
            return
        port = int(port_raw)
        self.lbl_tcp_result.configure(text="Testando...", text_color=CLR_TEXT_MUTED)

        def _worker():
            t0 = time.perf_counter()
            try:
                with socket.create_connection((host, port), timeout=3.0):
                    ms = int((time.perf_counter() - t0) * 1000)
                    msg, clr = f"● ABERTA ({ms} ms)", CLR_SUCCESS
            except Exception:
                msg, clr = "● FECHADA / TIMEOUT", CLR_DANGER
            self.safe_after(0, lambda m=msg, c=clr: self.lbl_tcp_result.configure(text=m, text_color=c))
        threading.Thread(target=_worker, daemon=True).start()

    def refresh_network_interfaces(self):
        self.speak("Re-escaneando adaptadores de rede físicos...")
        def _worker():
            ifaces = AssetCollector.get_filtered_network_interfaces()
            def _apply():
                self.asset_data["net_interfaces"] = ifaces
                self.render_network_interfaces()
                self.speak("Adaptadores de rede atualizados.")
            self.safe_after(0, _apply)
        threading.Thread(target=_worker, daemon=True).start()

    def _append_ping_line(self, text):
        def _write():
            if hasattr(self, "ping_output") and self.ping_output.winfo_exists():
                self.ping_output.insert("end", text)
                self.ping_output.see("end")
        self.safe_after(0, _write)

    def start_ping_test(self):
        target = self.ping_entry.get().strip()
        if not target or target.startswith("-"):
            messagebox.showwarning("Destino Inválido", "Informe um IP ou hostname válido (ex: 8.8.8.8 ou google.com).", parent=self)
            return
        self.ping_output.delete("1.0", "end")
        self.ping_output.insert("end", f"Disparando pacotes ICMP contra {target}...\n\n")

        def _worker():
            try:
                proc = subprocess.Popen(
                    ["ping", "-n", "4", target],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT,
                    text=True,
                    encoding=get_console_encoding(),
                    errors="replace",
                    creationflags=NO_WINDOW_FLAGS
                )
                for line in proc.stdout:
                    self._append_ping_line(line)
                proc.wait()
            except Exception as e:
                self._append_ping_line(f"Erro: {e}\n")

        threading.Thread(target=_worker, daemon=True).start()

    # --------------------------------------------------------------------------
    # ABA 6: ENERGIA & GERADOR DE COMANDOS SHUTDOWN / REBOOT
    # --------------------------------------------------------------------------
    def build_power_scheduler_tab(self):
        scroll = ctk.CTkScrollableFrame(self.tab_power, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=4, pady=4)

        head_power = ctk.CTkFrame(scroll, fg_color="transparent")
        head_power.pack(fill="x", pady=(2, 10))

        ctk.CTkLabel(
            head_power,
            text=" ENERGIA & SHUTDOWN DE SERVIDORES",
            image=IconBank.get("clock", 18, CLR_ACCENT_BLUE),
            compound="left",
            font=ctk.CTkFont(family="Segoe UI", size=14, weight="bold"),
            text_color=CLR_TEXT_PRIMARY
        ).pack(side="left")

        ctk.CTkButton(
            head_power,
            text=" Calculadora Flutuante",
            image=IconBank.get("server", 14, CLR_ACCENT_BLUE),
            compound="left",
            command=self.open_shutdown_calculator,
            fg_color="#1A2942",
            hover_color=CLR_ACCENT_HOVER,
            border_color="#2A3E60",
            border_width=1,
            height=30,
            corner_radius=8,
            font=("Segoe UI", 11, "bold")
        ).pack(side="right")

        # Status do Agendamento Atual do Ativo
        status_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        status_card.pack(fill="x", pady=(0, 10))
        st_row = ctk.CTkFrame(status_card, fg_color="transparent")
        st_row.pack(fill="x", padx=14, pady=12)
        st_ico = ctk.CTkFrame(st_row, width=38, height=38, corner_radius=10, fg_color="#112923")
        st_ico.pack(side="left", padx=(0, 12))
        st_ico.pack_propagate(False)
        ctk.CTkLabel(st_ico, text="", image=IconBank.get("power", 18, CLR_SUCCESS)).place(relx=0.5, rely=0.5, anchor="center")
        st_txt = ctk.CTkFrame(st_row, fg_color="transparent")
        st_txt.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(st_txt, text="AGENDAMENTO ATIVO LOCAL", font=("Segoe UI", 9, "bold"), text_color=CLR_TEXT_MUTED).pack(anchor="w")
        self.lbl_shutdown_status = ctk.CTkLabel(st_txt, text="Nenhum desligamento programado no momento.", font=("Segoe UI", 13, "bold"), text_color=CLR_SUCCESS)
        self.lbl_shutdown_status.pack(anchor="w")

        # CARD PRINCIPAL: GERADOR DE COMANDO DE TEMPO PARA SERVIDORES (CLI)
        cmd_gen_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color="#264060", border_width=1, corner_radius=12)
        cmd_gen_card.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(
            cmd_gen_card,
            text=" GERADOR DE COMANDOS SHUTDOWN / REBOOT (CLI)",
            image=IconBank.get("terminal", 15, CLR_ACCENT_BLUE),
            compound="left",
            font=("Segoe UI", 12, "bold"),
            text_color=CLR_ACCENT_BLUE
        ).pack(anchor="w", padx=14, pady=(12, 8))

        # Inputs de Data e Hora
        row_dt = ctk.CTkFrame(cmd_gen_card, fg_color="transparent")
        row_dt.pack(fill="x", padx=14, pady=(0, 8))

        ctk.CTkLabel(row_dt, text="Data:", font=("Segoe UI", 11, "bold"), text_color=CLR_TEXT_MUTED).pack(side="left", padx=(0, 4))
        default_dt = (datetime.now() + timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)

        self.tab_in_day = ctk.CTkEntry(row_dt, width=42, font=("Consolas", 12), corner_radius=7, fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.tab_in_day.pack(side="left", padx=2)
        self.tab_in_day.insert(0, default_dt.strftime("%d"))

        ctk.CTkLabel(row_dt, text="/", text_color=CLR_TEXT_MUTED).pack(side="left")
        self.tab_in_month = ctk.CTkEntry(row_dt, width=42, font=("Consolas", 12), corner_radius=7, fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.tab_in_month.pack(side="left", padx=2)
        self.tab_in_month.insert(0, default_dt.strftime("%m"))

        ctk.CTkLabel(row_dt, text="/", text_color=CLR_TEXT_MUTED).pack(side="left")
        self.tab_in_year = ctk.CTkEntry(row_dt, width=60, font=("Consolas", 12), corner_radius=7, fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.tab_in_year.pack(side="left", padx=2)
        self.tab_in_year.insert(0, default_dt.strftime("%Y"))

        ctk.CTkLabel(row_dt, text="  Hora:", font=("Segoe UI", 11, "bold"), text_color=CLR_TEXT_MUTED).pack(side="left", padx=(8, 4))

        self.tab_in_hour = ctk.CTkEntry(row_dt, width=42, font=("Consolas", 12), corner_radius=7, fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.tab_in_hour.pack(side="left", padx=2)
        self.tab_in_hour.insert(0, default_dt.strftime("%H"))

        ctk.CTkLabel(row_dt, text=":", text_color=CLR_TEXT_MUTED).pack(side="left")
        self.tab_in_min = ctk.CTkEntry(row_dt, width=42, font=("Consolas", 12), corner_radius=7, fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.tab_in_min.pack(side="left", padx=2)
        self.tab_in_min.insert(0, default_dt.strftime("%M"))

        # Botões de atalho de horário
        row_presets = ctk.CTkFrame(cmd_gen_card, fg_color="transparent")
        row_presets.pack(fill="x", padx=14, pady=(0, 8))
        ctk.CTkLabel(row_presets, text="Atalhos:", font=("Segoe UI", 10), text_color=CLR_TEXT_MUTED).pack(side="left", padx=(0, 6))

        p_list = [
            ("Hoje", lambda: self.set_tab_date_preset("today")),
            ("Amanhã", lambda: self.set_tab_date_preset("tomorrow")),
            ("03:00", lambda: self.set_tab_time_preset(3, 0)),
            ("+30m", lambda: self.add_tab_minutes_preset(30)),
            ("+1h", lambda: self.add_tab_minutes_preset(60)),
            ("+2h", lambda: self.add_tab_minutes_preset(120)),
            ("+4h", lambda: self.add_tab_minutes_preset(240)),
        ]
        for p_name, p_fn in p_list:
            ctk.CTkButton(row_presets, text=p_name, width=54, height=24, corner_radius=6, fg_color="#182234", hover_color="#243450", font=("Segoe UI", 10, "bold"), command=p_fn).pack(side="left", padx=2)

        # Opções do Comando (Ação, Forçar, Servidor Remoto, Motivo)
        row_cmd_opts = ctk.CTkFrame(cmd_gen_card, fg_color="transparent")
        row_cmd_opts.pack(fill="x", padx=14, pady=(0, 8))

        self.tab_opt_action = ctk.CTkSegmentedButton(
            row_cmd_opts,
            values=["Reiniciar (/r)", "Desligar (/s)", "Cancelar (/a)"],
            fg_color=CLR_SURFACE,
            unselected_color="#182234",
            unselected_hover_color="#243450",
            selected_color=CLR_ACCENT_BLUE,
            selected_hover_color=CLR_ACCENT_HOVER,
            text_color="#F1F5F9"
        )
        self.tab_opt_action.pack(side="left", padx=(0, 14))
        self.tab_opt_action.set("Reiniciar (/r)")
        self.tab_opt_action.configure(command=lambda e: self.recalc_tab_command())

        self.tab_opt_force = ctk.CTkCheckBox(row_cmd_opts, text="Forçar Apps (/f)", font=("Segoe UI", 11), command=self.recalc_tab_command)
        self.tab_opt_force.pack(side="left")
        self.tab_opt_force.select()

        row_server = ctk.CTkFrame(cmd_gen_card, fg_color="transparent")
        row_server.pack(fill="x", padx=14, pady=(0, 10))

        ctk.CTkLabel(row_server, text="Remoto (/m):", font=("Segoe UI", 11), text_color=CLR_TEXT_MUTED).pack(side="left", padx=(0, 5))
        self.tab_in_server = ctk.CTkEntry(row_server, placeholder_text="Opcional (SRV-DC01 / IP)", width=190, corner_radius=7, fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.tab_in_server.pack(side="left", padx=(0, 12))
        self.tab_in_server.bind("<KeyRelease>", lambda e: self.recalc_tab_command())

        ctk.CTkLabel(row_server, text="Motivo (/c):", font=("Segoe UI", 11), text_color=CLR_TEXT_MUTED).pack(side="left", padx=(0, 5))
        self.tab_in_reason = ctk.CTkEntry(row_server, placeholder_text="Broadcast...", width=180, corner_radius=7, fg_color=CLR_SURFACE, border_color=CLR_CARD_BORDER, border_width=1)
        self.tab_in_reason.pack(side="left", fill="x", expand=True)
        self.tab_in_reason.insert(0, "Janela de Manutencao")
        self.tab_in_reason.bind("<KeyRelease>", lambda e: self.recalc_tab_command())

        # Campo do Comando Gerado
        head_out = ctk.CTkFrame(cmd_gen_card, fg_color="transparent")
        head_out.pack(fill="x", padx=14, pady=(2, 4))
        ctk.CTkLabel(head_out, text="Comando Pronto:", font=("Segoe UI", 10, "bold"), text_color=CLR_TEXT_MUTED).pack(side="left")
        self.tab_lbl_diff = ctk.CTkLabel(head_out, text="Calculando...", font=("Consolas", 11, "bold"), text_color=CLR_SUCCESS)
        self.tab_lbl_diff.pack(side="right")

        self.tab_cmd_output = ctk.CTkEntry(cmd_gen_card, font=("Consolas", 12, "bold"), height=38, text_color="#A5F3FC", corner_radius=8, fg_color="#080B12", border_color="#264060", border_width=1)
        self.tab_cmd_output.pack(fill="x", padx=14, pady=(0, 10))

        # Botões de Ação do Comando Gerado
        row_btns = ctk.CTkFrame(cmd_gen_card, fg_color="transparent")
        row_btns.pack(fill="x", padx=14, pady=(0, 14))

        ctk.CTkButton(
            row_btns,
            text=" Copiar Comando",
            image=IconBank.get("copy", 14, "#06101B"),
            compound="left",
            command=self.copy_tab_command,
            fg_color=CLR_ACCENT_BLUE,
            hover_color=CLR_ACCENT_HOVER,
            text_color="#06101B",
            height=34,
            corner_radius=8,
            font=("Segoe UI", 11, "bold")
        ).pack(side="left", fill="x", expand=True, padx=(0, 6))

        ctk.CTkButton(
            row_btns,
            text=" Cancelar (/a)",
            image=IconBank.get("x_circle", 14, "#FCA5A5"),
            compound="left",
            command=self.copy_tab_abort_command,
            fg_color="#3A1C1C",
            hover_color=CLR_DANGER,
            height=34,
            corner_radius=8,
            font=("Segoe UI", 11)
        ).pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            row_btns,
            text=" Executar Local",
            image=IconBank.get("rocket", 14, CLR_SUCCESS),
            compound="left",
            command=self.run_tab_command_locally,
            fg_color="#163526",
            hover_color=CLR_SUCCESS,
            height=34,
            corner_radius=8,
            font=("Segoe UI", 11, "bold")
        ).pack(side="right")

        # Binds de recálculo
        for entry in [self.tab_in_day, self.tab_in_month, self.tab_in_year, self.tab_in_hour, self.tab_in_min]:
            entry.bind("<KeyRelease>", lambda e: self.recalc_tab_command())

        self.recalc_tab_command()

        # Ações Rápidas por Minutos no Ativo Local
        quick_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=12)
        quick_card.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(
            quick_card,
            text=" TEMPORIZADORES RÁPIDOS LOCAIS",
            image=IconBank.get("zap", 14, CLR_WARNING),
            compound="left",
            font=("Segoe UI", 11, "bold"),
            text_color=CLR_TEXT_MUTED
        ).pack(anchor="w", padx=14, pady=(12, 8))

        q_grid = ctk.CTkFrame(quick_card, fg_color="transparent")
        q_grid.pack(fill="x", padx=12, pady=(0, 14))
        for col in range(5):
            q_grid.grid_columnconfigure(col, weight=1)

        quick_specs = [
            (0, "15 min", "clock", "#1A2942", CLR_ACCENT_BLUE, lambda: self.schedule_shutdown_seconds(15 * 60, "15 minutos")),
            (1, "30 min", "clock", "#1A2942", CLR_ACCENT_BLUE, lambda: self.schedule_shutdown_seconds(30 * 60, "30 minutos")),
            (2, "1 hora", "clock", "#1A2942", CLR_ACCENT_BLUE, lambda: self.schedule_shutdown_seconds(60 * 60, "1 hora")),
            (3, "2 horas", "clock", "#1A2942", CLR_ACCENT_BLUE, lambda: self.schedule_shutdown_seconds(120 * 60, "2 horas")),
            (4, "Cancelar", "x_circle", "#3A1C1C", "#FCA5A5", self.cancel_scheduled_shutdown),
        ]
        for col, lbl, ico_n, bg, iclr, fn in quick_specs:
            ctk.CTkButton(
                q_grid,
                text=f" {lbl}",
                image=IconBank.get(ico_n, 14, iclr),
                compound="left",
                command=fn,
                fg_color=bg,
                hover_color=(CLR_DANGER if col == 4 else CLR_ACCENT_HOVER),
                border_color=CLR_CARD_BORDER,
                border_width=1,
                height=34,
                corner_radius=8,
                font=("Segoe UI", 11, "bold")
            ).grid(row=0, column=col, sticky="ew", padx=4)

    def open_shutdown_calculator(self):
        self.speak("Abrindo Gerador de Comandos Shutdown / Reboot para Servidores...")
        ShutdownCommandGeneratorWindow(self)

    def set_tab_date_preset(self, which):
        now = datetime.now()
        target = now if which == "today" else (now + timedelta(days=1))
        self.tab_in_day.delete(0, "end"); self.tab_in_day.insert(0, target.strftime("%d"))
        self.tab_in_month.delete(0, "end"); self.tab_in_month.insert(0, target.strftime("%m"))
        self.tab_in_year.delete(0, "end"); self.tab_in_year.insert(0, target.strftime("%Y"))
        self.recalc_tab_command()

    def set_tab_time_preset(self, h, m):
        self.tab_in_hour.delete(0, "end"); self.tab_in_hour.insert(0, f"{h:02d}")
        self.tab_in_min.delete(0, "end"); self.tab_in_min.insert(0, f"{m:02d}")
        self.recalc_tab_command()

    def add_tab_minutes_preset(self, mins):
        target = datetime.now() + timedelta(minutes=mins)
        self.tab_in_day.delete(0, "end"); self.tab_in_day.insert(0, target.strftime("%d"))
        self.tab_in_month.delete(0, "end"); self.tab_in_month.insert(0, target.strftime("%m"))
        self.tab_in_year.delete(0, "end"); self.tab_in_year.insert(0, target.strftime("%Y"))
        self.tab_in_hour.delete(0, "end"); self.tab_in_hour.insert(0, target.strftime("%H"))
        self.tab_in_min.delete(0, "end"); self.tab_in_min.insert(0, target.strftime("%M"))
        self.recalc_tab_command()

    def recalc_tab_command(self):
        try:
            d = int(self.tab_in_day.get().strip())
            m = int(self.tab_in_month.get().strip())
            y = int(self.tab_in_year.get().strip())
            h = int(self.tab_in_hour.get().strip())
            mn = int(self.tab_in_min.get().strip())

            target_dt = datetime(y, m, d, h, mn, 0)
            cmd, _, status_text, status_color = build_shutdown_command(
                self.tab_opt_action.get(),
                target_dt,
                server=self.tab_in_server.get(),
                reason=self.tab_in_reason.get(),
                force=(self.tab_opt_force.get() == 1),
            )
            self.tab_lbl_diff.configure(text=status_text, text_color=status_color)
            self.tab_cmd_output.delete(0, "end")
            self.tab_cmd_output.insert(0, cmd)
        except Exception:
            self.tab_lbl_diff.configure(text="Preencha data e hora válidas", text_color=CLR_DANGER)

    def copy_tab_command(self):
        cmd = self.tab_cmd_output.get().strip()
        if cmd:
            self.clipboard_clear()
            self.clipboard_append(cmd)
            self.update()
            self.speak("Comando copiado para a área de transferência!")
            messagebox.showinfo("Comando Copiado", f"Comando pronto copiado:\n\n{cmd}", parent=self)

    def copy_tab_abort_command(self):
        cmd = build_shutdown_abort_command(self.tab_in_server.get())
        self.clipboard_clear()
        self.clipboard_append(cmd)
        self.update()
        self.speak("Comando de cancelamento copiado!")
        messagebox.showinfo("Comando Copiado", f"Comando de cancelamento copiado:\n\n{cmd}", parent=self)

    def run_tab_command_locally(self):
        cmd = self.tab_cmd_output.get().strip()
        if not cmd:
            return
        if messagebox.askyesno("Executar Localmente", f"Deseja executar este comando localmente neste ativo?\n\n{cmd}", parent=self):
            res = silent_run(cmd)
            if res is None:
                messagebox.showerror("Erro", "Falha ao invocar o comando shutdown.", parent=self)
            elif res.returncode != 0:
                detail = (res.stderr or res.stdout or "").strip()
                messagebox.showwarning(
                    "Aviso do Sistema",
                    f"O comando retornou código {res.returncode}.\n{detail}",
                    parent=self
                )
            else:
                self.speak("Comando executado localmente.")
                messagebox.showinfo("Executado", "Comando enviado ao sistema operacional.", parent=self)

    def schedule_shutdown_seconds(self, secs, label):
        silent_run("shutdown /a")
        res = silent_run(f"shutdown /s /t {int(secs)} /c \"Desligamento agendado via Shorekeeper\"")
        if res and res.returncode == 0:
            self.active_shutdown_time = time.time() + secs
            self.lbl_shutdown_status.configure(text=f"Ativo programado para desligar em {label}.", text_color=CLR_WARNING)
            self.speak(f"Protocolo de desligamento iniciado para daqui a {label}.")
        else:
            detail = (res.stderr or res.stdout or "").strip() if res else "Falha ao executar shutdown."
            messagebox.showwarning("Agendamento não aplicado", f"Não foi possível agendar o desligamento:\n{detail}", parent=self)

    def cancel_scheduled_shutdown(self):
        silent_run("shutdown /a")
        self.active_shutdown_time = None
        self.lbl_shutdown_status.configure(text="Nenhum desligamento programado no momento.", text_color=CLR_SUCCESS)
        self.speak("O agendamento de energia foi cancelado. Operação nominal mantida.")

    # --------------------------------------------------------------------------
    # TELEMETRIA EM TEMPO REAL (RADIAL GAUGES, SPARKLINES & HEADER PILLS)
    # --------------------------------------------------------------------------
    def update_telemetry_loop(self):
        if self._closing or not self.winfo_exists():
            return
        try:
            # 1. CPU
            cpu = psutil.cpu_percent(interval=None)
            cpu_clr = CLR_DANGER if cpu >= 85 else (CLR_WARNING if cpu >= 65 else CLR_ACCENT_BLUE)
            if hasattr(self, "gauge_cpu"):
                cpu_short = (self.asset_data.get("cpu_name") or "CPU")[:26]
                self.gauge_cpu.set_value(cpu / 100.0, f"{cpu:.0f}%", cpu_short, color=cpu_clr, badge=f"{self.asset_data.get('cpu_cores_log', 1)}T")
            if hasattr(self, "spark_cpu"):
                self.spark_cpu.push(cpu, f"{cpu:.1f}%")
            if hasattr(self, "hdr_cpu_var"):
                self.hdr_cpu_var.set(f"{cpu:.0f}%")

            # 2. RAM
            mem = psutil.virtual_memory()
            ram_clr = CLR_DANGER if mem.percent >= 88 else (CLR_WARNING if mem.percent >= 72 else CLR_VIOLET)
            if hasattr(self, "gauge_ram"):
                self.gauge_ram.set_value(mem.percent / 100.0, f"{mem.percent:.0f}%", f"{format_bytes(mem.used)} / {format_bytes(mem.total)}", color=ram_clr, badge="RAM")
            if hasattr(self, "spark_ram"):
                self.spark_ram.push(mem.percent, f"{mem.percent:.1f}%")
            if hasattr(self, "hdr_ram_var"):
                self.hdr_ram_var.set(f"{mem.percent:.0f}%")

            # 3. Bateria / Energia (Desktop mostra GPU no gauge em tempo real se disponível)
            batt = psutil.sensors_battery()
            gpu_t = getattr(self, "last_gpu_telemetry", None)
            if batt and hasattr(self, "gauge_power"):
                b_clr = CLR_DANGER if (not batt.power_plugged and batt.percent < 20) else (CLR_SUCCESS if batt.power_plugged else CLR_ACCENT_BLUE)
                plugged_str = "Tomada (AC)" if batt.power_plugged else "Na Bateria"
                self.gauge_power.set_value(batt.percent / 100.0, f"{batt.percent}%", plugged_str, color=b_clr, badge="BATT")
            elif gpu_t and gpu_t.get("temp_c") is not None and hasattr(self, "gauge_power"):
                gt = gpu_t["temp_c"]
                g_clr = CLR_DANGER if gt >= 82 else (CLR_WARNING if gt >= 70 else CLR_SUCCESS)
                g_sub = f"Fan {gpu_t.get('fan_pct', '--')}% • {gpu_t.get('power_w', '--')} W"
                self.gauge_power.set_value(min(1.0, gt / 95.0), f"{gt:.0f}°C", g_sub, color=g_clr, badge="GPU")
                if hasattr(self, "hdr_gpu_var"):
                    self.hdr_gpu_var.set(f"{gt:.0f} °C")
            elif not getattr(self, "last_thermal_data", None) and hasattr(self, "gauge_power"):
                self.gauge_power.set_value(1.0, "AC", "Desktop • Estável", color=CLR_SUCCESS, badge="AC")

            # 4. Uptime
            boot = psutil.boot_time()
            uptime_delta = datetime.now() - datetime.fromtimestamp(boot)
            uptime_str = str(uptime_delta).split('.')[0]
            self.lbl_uptime_banner.configure(text=f" {uptime_str}")

            # 4.5. Tráfego de Rede ao Vivo (Download / Upload + Sparklines)
            now_t = time.time()
            cur_net = psutil.net_io_counters()
            dt = max(0.2, now_t - self.last_time)
            if cur_net and self.last_net_io:
                dl_bps = max(0, (cur_net.bytes_recv - self.last_net_io.bytes_recv) / dt)
                ul_bps = max(0, (cur_net.bytes_sent - self.last_net_io.bytes_sent) / dt)
                dl_str = f"{format_bytes(dl_bps)}/s"
                ul_str = f"{format_bytes(ul_bps)}/s"
                if hasattr(self, "net_dl_var"):
                    self.net_dl_var.set(dl_str)
                    self.net_ul_var.set(ul_str)
                if hasattr(self, "hdr_net_var"):
                    self.hdr_net_var.set(dl_str)
                if hasattr(self, "spark_dl"):
                    self.spark_dl.push(dl_bps / 1024.0, dl_str)
                    self.spark_ul.push(ul_bps / 1024.0, ul_str)
            self.last_net_io = cur_net
            self.last_time = now_t

            # 5. Contagem regressiva ao vivo de desligamento agendado
            if self.active_shutdown_time is not None:
                rem = int(self.active_shutdown_time - time.time())
                if rem > 0:
                    rh = rem // 3600
                    rm = (rem % 3600) // 60
                    rs = rem % 60
                    self.lbl_shutdown_status.configure(
                        text=f"Desligamento agendado em andamento — Restam {rh:02d}:{rm:02d}:{rs:02d}",
                        text_color=CLR_WARNING
                    )
                else:
                    self.active_shutdown_time = None
                    self.lbl_shutdown_status.configure(text="Executando desligamento agendado...", text_color=CLR_DANGER)

            # 6. Monitor de Alerta Proativo Shorekeeper
            if cpu > 90:
                self.status_badge.configure(text="● ALERTA CPU", text_color=CLR_DANGER)
            elif mem.percent > 90:
                self.status_badge.configure(text="● ALERTA RAM", text_color=CLR_WARNING)
            else:
                self.status_badge.configure(text="● ONLINE", text_color=CLR_SUCCESS)

        except Exception:
            pass

        self.after(1000, self.update_telemetry_loop)

    def poll_gpu_telemetry_loop(self):
        """Atualiza temperatura/fan/potência da GPU em background a cada 5s (pausa quando minimizado)."""
        if self._closing:
            return
        def _worker():
            try:
                gpu = ThermalAndHealthCollector.get_gpu_telemetry()
                if gpu and gpu.get("temp_c") is not None:
                    self.last_gpu_telemetry = gpu
            except Exception:
                pass
            self.safe_after(5000, self.poll_gpu_telemetry_loop)
        try:
            if self.state() == "iconic":
                self.safe_after(5000, self.poll_gpu_telemetry_loop)
                return
        except Exception:
            pass
        threading.Thread(target=_worker, daemon=True).start()

    # --------------------------------------------------------------------------
    # DIAGNÓSTICO RÁPIDO & EXPORTAÇÃO DE RELATÓRIO
    # --------------------------------------------------------------------------
    def run_quick_diagnostic(self):
        self.speak("🩺 Executando diagnóstico completo (CPU, RAM, GPU, SMART e WHEA)...")

        def _worker():
            cpu = psutil.cpu_percent(interval=0.4)
            mem = psutil.virtual_memory()
            gpu = ThermalAndHealthCollector.get_gpu_telemetry()
            whea = ThermalAndHealthCollector.get_whea_and_stability()
            drives_alerts = [f"{d['device']} ({d['percent']}%)" for d in self.asset_data['disks'] if d['percent'] > 90]

            lines = ["🩺 Diagnóstico do Ativo:"]
            lines.append(f"• ⚡ CPU: {cpu:.1f}%  |  💾 RAM: {mem.percent:.1f}% ({format_bytes(mem.available)} livres)")
            if gpu and gpu.get("temp_c") is not None:
                lines.append(f"• 🎮 GPU: {gpu['temp_c']:.0f} °C (Fan {gpu.get('fan_pct', '--')}% • {gpu.get('power_w', '--')} W)")
            w_cnt = whea.get("whea_24h", 0)
            lines.append(f"• 🛡️ Estabilidade 24h: {'OK (0 WHEA)' if w_cnt == 0 else f'ALERTA ({w_cnt} WHEA)'}")
            if drives_alerts:
                lines.append(f"• ⚠️ Discos cheios: {', '.join(drives_alerts)}")
            else:
                lines.append("• 🟢 Armazenamento em níveis seguros.")

            batt = psutil.sensors_battery()
            if batt and not batt.power_plugged and batt.percent < 20:
                lines.append("• 🔋 Atenção: Bateria crítica!")

            msg = "\n".join(lines)
            self.safe_after(0, lambda m=msg: self.speak(m))

        threading.Thread(target=_worker, daemon=True).start()

    def export_asset_report(self):
        """Exporta a ficha técnica completa do ativo em PDF (estilizado Shorekeeper), HTML ou TXT."""
        host = self.asset_data.get("hostname", "dispositivo")
        now_ts = datetime.now().strftime("%Y%m%d_%H%M")
        default_file = f"Ficha_Tecnica_Ativo_{host}_{now_ts}.pdf"

        save_path = filedialog.asksaveasfilename(
            parent=self,
            title="Exportar Ficha Técnica do Ativo",
            initialfile=default_file,
            defaultextension=".pdf",
            filetypes=[
                ("Documento PDF (*.pdf)", "*.pdf"),
                ("Página Web Estilizada (*.html)", "*.html"),
                ("Arquivo de Texto Simples (*.txt)", "*.txt"),
                ("Todos os Arquivos (*.*)", "*.*")
            ]
        )
        if not save_path:
            return

        try:
            ext = os.path.splitext(save_path)[1].lower()
            if ext == ".txt":
                report_text = AssetCollector.generate_text_report()
                with open(save_path, "w", encoding="utf-8") as f:
                    f.write(report_text)
                self.speak(f"Ficha técnica exportada em texto:\n{os.path.basename(save_path)}")
                if messagebox.askyesno("Exportação Concluída", f"Ficha técnica em texto salva com sucesso em:\n{save_path}\n\nDeseja abrir o arquivo agora?", parent=self):
                    try:
                        os.startfile(save_path)
                    except Exception:
                        pass

            elif ext == ".html":
                html_content = AssetCollector.generate_html_report()
                with open(save_path, "w", encoding="utf-8") as f:
                    f.write(html_content)
                self.speak(f"Ficha técnica exportada em HTML:\n{os.path.basename(save_path)}")
                if messagebox.askyesno("Exportação Concluída", f"Ficha técnica estilizada salva com sucesso em:\n{save_path}\n\nDeseja visualizar no navegador agora?", parent=self):
                    try:
                        os.startfile(save_path)
                    except Exception:
                        pass

            else:
                # Padrão: Geração em PDF de alta qualidade visual em background para não travar a interface
                self.speak("Gerando ficha técnica em PDF... Aguarde alguns instantes.")

                def _pdf_worker():
                    success, msg, final_path = AssetCollector.generate_pdf_report(save_path)

                    def _on_pdf_done():
                        if self._closing or not self.winfo_exists():
                            return
                        if success:
                            self.speak(f"Ficha técnica do ativo exportada em PDF:\n{os.path.basename(final_path)}")
                            if messagebox.askyesno("PDF Gerado com Sucesso", f"Ficha técnica do ativo em PDF gerada com sucesso!\n\nArquivo:\n{final_path}\n\nDeseja abrir o documento PDF agora?", parent=self):
                                try:
                                    os.startfile(final_path)
                                except Exception:
                                    pass
                        else:
                            self.speak("Exportação concluída em formato HTML alternativo.")
                            messagebox.showinfo("Exportação Concluída", msg, parent=self)
                            if messagebox.askyesno("Visualizar Arquivo", "Deseja abrir o documento gerado agora?", parent=self):
                                try:
                                    os.startfile(final_path)
                                except Exception:
                                    pass

                    self.safe_after(0, _on_pdf_done)

                threading.Thread(target=_pdf_worker, daemon=True).start()

        except Exception as e:
            messagebox.showerror("Erro de Exportação", f"Falha ao exportar ficha do ativo:\n{e}", parent=self)

    def copy_service_tag(self):
        tag = self.asset_data.get('serial_number', '')
        if tag and tag != "N/A" and "Consultando" not in tag:
            self.clipboard_clear()
            self.clipboard_append(tag)
            self.update()
            self.speak(f"Tag do equipamento copiada: {tag}")
            messagebox.showinfo("Tag Copiada", f"Tag do equipamento copiada para a área de transferência:\n\n{tag}", parent=self)
        else:
            messagebox.showwarning("Tag Indisponível", "A Tag do equipamento está sendo consultada ou requer execução como Administrador.", parent=self)

    def async_refresh_tag(self):
        def _worker():
            tag = AssetCollector.get_serial_number()
            if tag and tag != "Consultando via Admin...":
                self.asset_data["serial_number"] = tag
                def _update():
                    if hasattr(self, 'lbl_tag_display') and self.lbl_tag_display.winfo_exists():
                        self.lbl_tag_display.configure(text=tag)
                self.safe_after(0, _update)
        threading.Thread(target=_worker, daemon=True).start()


# ==============================================================================
# 5. PONTO DE ENTRADA DA APLICAÇÃO & LOG DE FALHAS PORTÁTIL
# ==============================================================================

def _write_crash_log(exc_text):
    log_dir = os.path.join(os.environ.get("LOCALAPPDATA", tempfile.gettempdir()), "ShorekeeperAssetControl")
    try:
        os.makedirs(log_dir, exist_ok=True)
        log_file = os.path.join(log_dir, "crash.log")
    except Exception:
        log_file = os.path.join(tempfile.gettempdir(), "shorekeeper_crash.log")
    try:
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(f"\n[{datetime.now().isoformat()}]\n{exc_text}\n")
        return log_file
    except Exception:
        return None


def main():
    try:
        app = ShorekeeperApp()
        app.mainloop()
    except Exception:
        err_tb = traceback.format_exc()
        log_path = _write_crash_log(err_tb)
        msg = f"Ocorreu um erro inesperado ao iniciar o Shorekeeper Asset Control.\n\n{err_tb.splitlines()[-1]}"
        if log_path:
            msg += f"\n\nDetalhes salvos em:\n{log_path}"
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("Shorekeeper — Erro de Inicialização", msg)
            root.destroy()
        except Exception:
            print(msg, file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
