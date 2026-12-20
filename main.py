"""
================================================================================
  SHOREKEEPER ASSET CONTROL // IT ASSET VIEWER & DEVICE CONTROL CENTER
  Versão: 3.0
  Descrição: Central avançada de visualização de ativos de TI, telemetria em
             tempo real, auditoria em PDF executivo, controle operacional do
             dispositivo e manutenção do Windows.
================================================================================
"""

import os
import sys
import html
import uuid
import ctypes
import shutil
import subprocess
import threading
import time
import math
import socket
import traceback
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

# Paleta Shorekeeper Sci-Fi
CLR_BG_DARK = "#090B10"
CLR_SIDEBAR = "#0D111A"
CLR_CARD = "#131824"
CLR_CARD_BORDER = "#1E2638"
CLR_CARD_HOVER = "#1A2234"
CLR_ACCENT_BLUE = "#38BDF8"       # Ciano Celeste
CLR_ACCENT_HOVER = "#0284C7"
CLR_TEXT_PRIMARY = "#F1F5F9"
CLR_TEXT_MUTED = "#94A3B8"
CLR_SUCCESS = "#34D399"
CLR_WARNING = "#FBBF24"
CLR_DANGER = "#F87171"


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
  }}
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
      <div class="doc-title">FICHA TÉCNICA E AUDITORIA DO ATIVO</div>
      <div class="doc-sub">Shorekeeper IT Asset Management & Control System</div>
    </div>
    <div class="masthead-meta">
      <div><span class="tag-badge">TAG: {esc(d.get('serial_number', 'N/A'))}</span></div>
      <div><strong>Documento:</strong> SHK-DOC-{report_sig}</div>
      <div><strong>Data de Emissão:</strong> {esc(now_str)}</div>
      <div><strong>Tempo de Atividade (Uptime):</strong> {esc(uptime_str)}</div>
    </div>
  </div>

  <!-- 1. Identificação Geral & Sistema -->
  <div class="section-header">1. IDENTIFICAÇÃO DO DISPOSITIVO & SISTEMA OPERACIONAL</div>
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
  <div class="section-header">2. ESPECIFICAÇÕES DE HARDWARE & PROCESSAMENTO</div>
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
  <div class="section-header">3. UNIDADES DE ARMAZENAMENTO LOCAL</div>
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
  <div class="section-header">4. CONECTIVIDADE & ADAPTADORES DE REDE DO DISPOSITIVO</div>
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
                for headless_flag in ("--headless", "--headless=new"):
                    edge_args = [
                        browser_exe,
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
            text="DISCOS DO ATIVO",
            font=ctk.CTkFont(family="Segoe UI", size=18, weight="bold"),
            text_color=CLR_ACCENT_BLUE
        ).grid(row=0, column=0, padx=20, pady=(20, 10))

        self.refresh_btn = ctk.CTkButton(
            self.sidebar_frame,
            text="↻ Atualizar Unidades",
            command=self.carregar_discos,
            fg_color="#1E2638",
            hover_color=CLR_ACCENT_HOVER,
            border_color="#304060",
            border_width=1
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

        self.path_entry = ctk.CTkEntry(self.nav_frame, placeholder_text="Caminho do diretório...", height=38, font=("Consolas", 12))
        self.path_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.path_entry.bind("<Return>", lambda e: self.navegar_entry())

        btn_go = ctk.CTkButton(self.nav_frame, text="Ir", width=60, height=38, command=self.navegar_entry, fg_color=CLR_ACCENT_BLUE, hover_color=CLR_ACCENT_HOVER)
        btn_go.pack(side="left", padx=(0, 10))

        self.search_entry = ctk.CTkEntry(self.nav_frame, placeholder_text="🔍 Filtrar itens...", width=200, height=38)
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

                    drive_title = f"🖴 Unidade {part.device}" if part.device == part.mountpoint else f"🖴 {part.device} ({part.mountpoint})"
                    btn = ctk.CTkButton(
                        card,
                        text=drive_title,
                        command=lambda p=part.mountpoint: self.navegar(p),
                        anchor="w",
                        fg_color="transparent",
                        hover_color="#1E2638",
                        text_color=CLR_TEXT_PRIMARY,
                        font=ctk.CTkFont(family="Segoe UI", size=13, weight="bold")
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
            text="🗑",
            width=32,
            height=28,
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

        # Nome / Ação
        icon = "📁" if is_folder else "📄"
        if is_folder:
            btn_folder = ctk.CTkButton(
                row,
                text=f"{icon}  {name}",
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
                text=f"{icon}  {name}",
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

        try:
            if not self._closing and self.winfo_exists():
                self.after(0, _update)
        except Exception:
            pass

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
        ctk.CTkLabel(
            self.main_scroll,
            text="GERADOR DE COMANDOS SHUTDOWN / REBOOT",
            font=ctk.CTkFont(family="Segoe UI", size=18, weight="bold"),
            text_color=CLR_ACCENT_BLUE
        ).pack(anchor="w", pady=(0, 4))

        ctk.CTkLabel(
            self.main_scroll,
            text="Gere comandos exatos de temporização em segundos para janelas de manutenção de servidores.",
            font=ctk.CTkFont(family="Segoe UI", size=11),
            text_color=CLR_TEXT_MUTED
        ).pack(anchor="w", pady=(0, 15))

        # Card Relógio Atual
        now_card = ctk.CTkFrame(self.main_scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=8)
        now_card.pack(fill="x", pady=(0, 12))
        head_now = ctk.CTkFrame(now_card, fg_color="transparent")
        head_now.pack(fill="x", padx=15, pady=10)
        ctk.CTkLabel(head_now, text="Data / Hora Atual de Referência:", font=("Segoe UI", 11, "bold"), text_color=CLR_TEXT_MUTED).pack(side="left")
        self.lbl_clock_now = ctk.CTkLabel(head_now, text=datetime.now().strftime("%d/%m/%Y %H:%M:%S"), font=("Consolas", 14, "bold"), text_color=CLR_TEXT_PRIMARY)
        self.lbl_clock_now.pack(side="right")

        # Card de Parâmetros
        param_card = ctk.CTkFrame(self.main_scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=8)
        param_card.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(param_card, text="📅 DATA E HORA ALVO DA MANUTENÇÃO", font=("Segoe UI", 12, "bold"), text_color=CLR_ACCENT_BLUE).pack(anchor="w", padx=15, pady=(12, 8))

        # Inputs de Data e Hora
        inputs_box = ctk.CTkFrame(param_card, fg_color="transparent")
        inputs_box.pack(fill="x", padx=15, pady=(0, 8))

        ctk.CTkLabel(inputs_box, text="Data:", font=("Segoe UI", 11)).pack(side="left", padx=(0, 4))
        now = datetime.now()

        self.in_day = ctk.CTkEntry(inputs_box, width=44, font=("Consolas", 12))
        self.in_day.pack(side="left", padx=2)
        self.in_day.insert(0, now.strftime("%d"))

        ctk.CTkLabel(inputs_box, text="/").pack(side="left")
        self.in_month = ctk.CTkEntry(inputs_box, width=44, font=("Consolas", 12))
        self.in_month.pack(side="left", padx=2)
        self.in_month.insert(0, now.strftime("%m"))

        ctk.CTkLabel(inputs_box, text="/").pack(side="left")
        self.in_year = ctk.CTkEntry(inputs_box, width=64, font=("Consolas", 12))
        self.in_year.pack(side="left", padx=2)
        self.in_year.insert(0, now.strftime("%Y"))

        ctk.CTkLabel(inputs_box, text=" às ", font=("Segoe UI", 11)).pack(side="left", padx=8)

        self.in_hour = ctk.CTkEntry(inputs_box, width=44, font=("Consolas", 12))
        self.in_hour.pack(side="left", padx=2)
        next_hour = (now.hour + 1) % 24
        self.in_hour.insert(0, f"{next_hour:02d}")

        ctk.CTkLabel(inputs_box, text=":").pack(side="left")
        self.in_min = ctk.CTkEntry(inputs_box, width=44, font=("Consolas", 12))
        self.in_min.pack(side="left", padx=2)
        self.in_min.insert(0, "00")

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
        opts_card = ctk.CTkFrame(self.main_scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=8)
        opts_card.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(opts_card, text="⚙️ OPÇÕES DO COMANDO", font=("Segoe UI", 12, "bold"), text_color=CLR_ACCENT_BLUE).pack(anchor="w", padx=15, pady=(12, 8))

        row_opts1 = ctk.CTkFrame(opts_card, fg_color="transparent")
        row_opts1.pack(fill="x", padx=15, pady=(0, 8))

        ctk.CTkLabel(row_opts1, text="Ação:", font=("Segoe UI", 11)).pack(side="left", padx=(0, 5))
        self.opt_action = ctk.CTkSegmentedButton(
            row_opts1,
            values=["Reiniciar (/r)", "Desligar (/s)", "Cancelar (/a)"],
            selected_color=CLR_ACCENT_BLUE,
            selected_hover_color=CLR_ACCENT_HOVER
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
        res_card = ctk.CTkFrame(self.main_scroll, fg_color=CLR_CARD, border_color=CLR_ACCENT_BLUE, border_width=1, corner_radius=8)
        res_card.pack(fill="x", pady=(0, 15))

        head_res = ctk.CTkFrame(res_card, fg_color="transparent")
        head_res.pack(fill="x", padx=15, pady=(12, 6))

        ctk.CTkLabel(head_res, text="💻 COMANDO GERADO", font=("Segoe UI", 13, "bold"), text_color=CLR_ACCENT_BLUE).pack(side="left")
        self.lbl_diff_summary = ctk.CTkLabel(head_res, text="Calculando...", font=("Segoe UI", 11, "bold"), text_color=CLR_WARNING)
        self.lbl_diff_summary.pack(side="right")

        self.cmd_output = ctk.CTkEntry(res_card, font=("Consolas", 13, "bold"), height=42, text_color="#A5F3FC")
        self.cmd_output.pack(fill="x", padx=15, pady=(0, 12))

        # Botões de Ação
        btn_box = ctk.CTkFrame(res_card, fg_color="transparent")
        btn_box.pack(fill="x", padx=15, pady=(0, 15))

        btn_copy = ctk.CTkButton(
            btn_box,
            text="📋 COPIAR COMANDO",
            command=self.copy_command,
            fg_color=CLR_ACCENT_BLUE,
            hover_color=CLR_ACCENT_HOVER,
            height=36,
            font=("Segoe UI", 12, "bold")
        )
        btn_copy.pack(side="left", fill="x", expand=True, padx=(0, 8))

        btn_copy_abort = ctk.CTkButton(
            btn_box,
            text="❌ COPIAR COMANDO CANCELAR",
            command=self.copy_abort_command,
            fg_color="#3A1C1C",
            hover_color=CLR_DANGER,
            height=36,
            font=("Segoe UI", 11)
        )
        btn_copy_abort.pack(side="left", padx=(0, 8))

        btn_run_local = ctk.CTkButton(
            btn_box,
            text="🚀 EXECUTAR NESTE ATIVO",
            command=self.run_locally,
            fg_color="#183626",
            hover_color=CLR_SUCCESS,
            height=36,
            font=("Segoe UI", 11)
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
        self.update_telemetry_loop()
        self.animate_shorekeeper_loop()

        # Atualização assíncrona da Tag apenas se ainda estiver pendente
        if self.asset_data.get("serial_number") in ("", "N/A", "Consultando via Admin..."):
            self.after(300, self.async_refresh_tag)

        # Saudação inicial contextual
        self.after(500, self.initial_greeting)

    def on_app_close(self):
        self._closing = True
        self.destroy()

    # --------------------------------------------------------------------------
    # SIDEBAR SHOREKEEPER (PERSONA & STATUS)
    # --------------------------------------------------------------------------
    def setup_shorekeeper_sidebar(self):
        self.sidebar = ctk.CTkFrame(self, corner_radius=0, fg_color=CLR_SIDEBAR, width=320)
        self.sidebar.grid(row=0, column=1, sticky="nsew")
        self.sidebar.grid_rowconfigure(0, weight=1) # Espaço imagem
        self.sidebar.grid_rowconfigure(1, weight=0) # Balão e ações
        self.sidebar.grid_propagate(False)

        # Imagem com moldura suave
        self.img_container = ctk.CTkFrame(self.sidebar, fg_color="transparent")
        self.img_container.grid(row=0, column=0, sticky="nsew", padx=10, pady=(10, 0))

        self.img_label = ctk.CTkLabel(self.img_container, text="")
        self.img_label.pack(side="bottom", expand=True)
        self.load_shorekeeper_image()

        # Caixa de Diálogo Holográfica
        self.dialogue_box = ctk.CTkFrame(self.sidebar, fg_color=CLR_CARD, border_color="#243048", border_width=1, corner_radius=10)
        self.dialogue_box.grid(row=1, column=0, sticky="ew", padx=15, pady=(10, 15))

        header_dlg = ctk.CTkFrame(self.dialogue_box, fg_color="transparent")
        header_dlg.pack(fill="x", padx=12, pady=(10, 4))

        ctk.CTkLabel(
            header_dlg,
            text="SHOREKEEPER // CORE AI",
            font=ctk.CTkFont(family="Segoe UI", size=11, weight="bold"),
            text_color=CLR_ACCENT_BLUE
        ).pack(side="left")

        self.status_badge = ctk.CTkLabel(
            header_dlg,
            text="ONLINE",
            font=ctk.CTkFont(family="Consolas", size=10, weight="bold"),
            text_color=CLR_SUCCESS
        )
        self.status_badge.pack(side="right")

        self.dialogue_text = ctk.CTkLabel(
            self.dialogue_box,
            text="Carregando matriz de telemetria...",
            font=ctk.CTkFont(family="Segoe UI", size=13),
            text_color=CLR_TEXT_PRIMARY,
            wraplength=260,
            justify="left"
        )
        self.dialogue_text.pack(anchor="w", padx=12, pady=(0, 12))

        # Botões de Ação na Sidebar
        actions_frame = ctk.CTkFrame(self.dialogue_box, fg_color="transparent")
        actions_frame.pack(fill="x", padx=10, pady=(0, 10))

        btn_diag = ctk.CTkButton(
            actions_frame,
            text="🩺 Diagnóstico do Ativo",
            command=self.run_quick_diagnostic,
            fg_color="#1E2A40",
            hover_color=CLR_ACCENT_HOVER,
            height=30,
            font=("Segoe UI", 11, "bold")
        )
        btn_diag.pack(fill="x", pady=2)

        btn_cmd_gen = ctk.CTkButton(
            actions_frame,
            text="📋 Gerador Shutdown Servidores",
            command=self.open_shutdown_calculator,
            fg_color="#1A2B44",
            hover_color=CLR_ACCENT_HOVER,
            border_color="#304870",
            border_width=1,
            height=30,
            font=("Segoe UI", 11, "bold")
        )
        btn_cmd_gen.pack(fill="x", pady=2)

        btn_report = ctk.CTkButton(
            actions_frame,
            text="📄 Exportar Ficha (PDF)",
            command=self.export_asset_report,
            fg_color="#162232",
            hover_color="#243448",
            height=30,
            font=("Segoe UI", 11)
        )
        btn_report.pack(fill="x", pady=2)

    def load_shorekeeper_image(self):
        if os.path.exists(SHOREKEEPER_IMG):
            try:
                pil_img = Image.open(SHOREKEEPER_IMG)
                # Mantém proporção elegante (largura máxima 300)
                orig_w, orig_h = pil_img.size
                ratio = min(300 / orig_w, 480 / orig_h)
                new_w, new_h = int(orig_w * ratio), int(orig_h * ratio)
                pil_img = pil_img.resize((new_w, new_h), Image.Resampling.LANCZOS)
                self.shorekeeper_photo = ctk.CTkImage(light_image=pil_img, dark_image=pil_img, size=(new_w, new_h))
                self.img_label.configure(image=self.shorekeeper_photo)
            except Exception as e:
                self.img_label.configure(text=f"[Falha Visual: {e}]")
        else:
            self.img_label.configure(text="[Avatar Shorekeeper]")

    def animate_shorekeeper_loop(self):
        """Efeito respiratório sutil e otimizado para economizar CPU."""
        if self._closing or not self.winfo_exists():
            return
        self.breath_phase += 0.08
        offset = int(4 * (0.5 * (1 + math.sin(self.breath_phase))))
        try:
            self.img_label.pack_configure(pady=(0, offset))
        except Exception:
            pass
        self.after(60, self.animate_shorekeeper_loop)

    def speak(self, message):
        """Atualiza a fala da Shorekeeper com segurança."""
        if not self._closing and hasattr(self, "dialogue_text") and self.dialogue_text.winfo_exists():
            self.dialogue_text.configure(text=message)

    def initial_greeting(self):
        hour = datetime.now().hour
        periodo = "Bom dia" if 5 <= hour < 12 else ("Boa tarde" if 12 <= hour < 18 else "Boa noite")
        user = self.asset_data.get("username", "Rover")
        host = self.asset_data.get("hostname", "dispositivo")
        tag = self.asset_data.get("serial_number", "")
        tag_str = f" [Tag: {tag}]" if tag and tag not in ["N/A", "Consultando via Admin..."] else ""
        priv_str = "Modo Administrador" if is_admin() else "Modo Usuário Padrão"
        self.speak(f"{periodo}, {user}.\nEstou monitorando o ativo '{host}'{tag_str}.\n({priv_str}) — Sensores e controles ativos.")

    # --------------------------------------------------------------------------
    # PAINEL PRINCIPAL & ABAS
    # --------------------------------------------------------------------------
    def setup_main_panel(self):
        self.main_container = ctk.CTkFrame(self, fg_color="transparent")
        self.main_container.grid(row=0, column=0, sticky="nsew", padx=15, pady=15)
        self.main_container.grid_rowconfigure(0, weight=1)
        self.main_container.grid_columnconfigure(0, weight=1)

        self.tabview = ctk.CTkTabview(
            self.main_container,
            fg_color=CLR_SIDEBAR,
            segmented_button_selected_color=CLR_ACCENT_BLUE,
            segmented_button_selected_hover_color=CLR_ACCENT_HOVER,
            segmented_button_unselected_color="#141824",
            segmented_button_unselected_hover_color="#1E2638",
            text_color="#FFFFFF"
        )
        self.tabview.grid(row=0, column=0, sticky="nsew")

        # Definição das Abas de Controle e Noção do Dispositivo
        self.tab_asset = self.tabview.add("📊 FICHA DO ATIVO")
        self.tab_control = self.tabview.add("⚡ CONTROLE DO DISPOSITIVO")
        self.tab_maint = self.tabview.add("🛠 MANUTENÇÃO & REPARO")
        self.tab_net = self.tabview.add("🌐 REDE & CONECTIVIDADE")
        self.tab_power = self.tabview.add("⏱ AGENDADOR & ENERGIA")

        # Configurar cada aba
        self.build_asset_viewer_tab()
        self.build_device_control_tab()
        self.build_maintenance_tab()
        self.build_network_tab()
        self.build_power_scheduler_tab()

    # --------------------------------------------------------------------------
    # ABA 1: FICHA TÉCNICA DO ATIVO (ASSET VIEWER & TELEMETRIA)
    # --------------------------------------------------------------------------
    def build_asset_viewer_tab(self):
        scroll = ctk.CTkScrollableFrame(self.tab_asset, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=5, pady=5)

        # Cabeçalho da Ficha
        head = ctk.CTkFrame(scroll, fg_color="transparent")
        head.pack(fill="x", pady=(0, 15))

        ctk.CTkLabel(
            head,
            text="INVENTÁRIO E TELEMETRIA DO ATIVO",
            font=ctk.CTkFont(family="Segoe UI", size=20, weight="bold"),
            text_color=CLR_ACCENT_BLUE
        ).pack(side="left")

        btn_export_head = ctk.CTkButton(
            head,
            text="📄 Exportar Ficha (PDF)",
            command=self.export_asset_report,
            fg_color="#1E2A40",
            hover_color=CLR_ACCENT_HOVER,
            border_color="#304870",
            border_width=1,
            width=150,
            height=28,
            font=("Segoe UI", 11, "bold")
        )
        btn_export_head.pack(side="right", padx=(10, 0))

        self.lbl_uptime_banner = ctk.CTkLabel(
            head,
            text="Uptime: Calculando...",
            font=ctk.CTkFont(family="Consolas", size=12),
            text_color=CLR_TEXT_MUTED
        )
        self.lbl_uptime_banner.pack(side="right")

        d = self.asset_data

        # 1. Cartões de Identificação do Dispositivo (Grid 2 colunas)
        info_grid = ctk.CTkFrame(scroll, fg_color="transparent")
        info_grid.pack(fill="x", pady=(0, 15))
        info_grid.grid_columnconfigure(0, weight=1)
        info_grid.grid_columnconfigure(1, weight=1)

        # Card Dispositivo / Hardware (com Tag e Controlador de Vídeo integrados)
        card_hw = ctk.CTkFrame(info_grid, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=8)
        card_hw.grid(row=0, column=0, padx=6, pady=6, sticky="nsew")
        ctk.CTkLabel(card_hw, text="🏷️ EQUIPAMENTO & ESPECIFICAÇÕES", font=("Segoe UI", 13, "bold"), text_color=CLR_ACCENT_BLUE).pack(anchor="w", padx=15, pady=(12, 6))

        # Linha integrada da Tag do Equipamento com botão de cópia
        row_tag = ctk.CTkFrame(card_hw, fg_color="transparent")
        row_tag.pack(fill="x", padx=15, pady=3)
        ctk.CTkLabel(row_tag, text="Tag (Service Tag)", font=("Segoe UI", 11), text_color=CLR_TEXT_MUTED, width=135, anchor="w").pack(side="left")
        self.lbl_tag_display = ctk.CTkLabel(row_tag, text=d.get('serial_number', 'N/A'), font=("Consolas", 11, "bold"), text_color="#38BDF8", anchor="w")
        self.lbl_tag_display.pack(side="left", fill="x", expand=True)
        btn_copy_tag = ctk.CTkButton(
            row_tag,
            text="📋 Copiar",
            width=65,
            height=22,
            fg_color="#1E2A40",
            hover_color=CLR_ACCENT_HOVER,
            font=("Segoe UI", 10),
            command=self.copy_service_tag
        )
        btn_copy_tag.pack(side="right")

        self.add_info_row(card_hw, "Fabricante", d['manufacturer'])
        self.add_info_row(card_hw, "Modelo", d['model'])
        self.add_info_row(card_hw, "Tipo de Chassi", d['chassis_type'])
        self.add_info_row(card_hw, "Placa-Mãe", f"{d['motherboard_mfg']} {d['motherboard_prod']}")
        self.add_info_row(card_hw, "Versão BIOS", f"{d['bios_version']} ({d['bios_date']})")
        gpus_str = " | ".join(d.get('gpus', [])) if d.get('gpus') else "Adaptador Padrão"
        self.add_info_row(card_hw, "Controlador de Vídeo", gpus_str, is_last=True)

        # Card Sistema & Identificação
        card_os = ctk.CTkFrame(info_grid, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=8)
        card_os.grid(row=0, column=1, padx=6, pady=6, sticky="nsew")
        ctk.CTkLabel(card_os, text="💻 SISTEMA OPERACIONAL & PROCESSAMENTO", font=("Segoe UI", 13, "bold"), text_color=CLR_ACCENT_BLUE).pack(anchor="w", padx=15, pady=(12, 6))

        self.add_info_row(card_os, "Nome do Host", d['hostname'])
        self.add_info_row(card_os, "Usuário / Domínio", f"{d['username']} @ {d['userdomain']}")
        self.add_info_row(card_os, "Sistema Operacional", d['os_display'])
        self.add_info_row(card_os, "Build / Arquitetura", f"Build {d['os_build']} ({d['os_arch']})")
        self.add_info_row(card_os, "Processador (CPU)", d['cpu_name'])
        self.add_info_row(card_os, "Machine GUID", d['machine_guid'], is_last=True)

        # 2. Métricas Dinâmicas em Tempo Real (CPU, RAM, DISCO, REDE, BATERIA)
        ctk.CTkLabel(scroll, text="RECURSOS DO ATIVO EM TEMPO REAL", font=("Segoe UI", 14, "bold"), text_color=CLR_TEXT_PRIMARY).pack(anchor="w", pady=(10, 8))

        stats_grid = ctk.CTkFrame(scroll, fg_color="transparent")
        stats_grid.pack(fill="x", pady=(0, 15))
        stats_grid.grid_columnconfigure(0, weight=1)
        stats_grid.grid_columnconfigure(1, weight=1)
        stats_grid.grid_columnconfigure(2, weight=1)

        # CPU Card
        self.card_cpu_var = tk.DoubleVar(value=0.0)
        self.card_cpu_text = tk.StringVar(value="0%")
        self.card_cpu_sub = tk.StringVar(value=d['cpu_name'])
        self.create_resource_card(stats_grid, 0, 0, "PROCESSADOR (CPU)", "⚡", self.card_cpu_var, self.card_cpu_text, self.card_cpu_sub)

        # RAM Card
        self.card_ram_var = tk.DoubleVar(value=0.0)
        self.card_ram_text = tk.StringVar(value="0%")
        self.card_ram_sub = tk.StringVar(value=f"0 / {d['ram_total_str']}")
        self.create_resource_card(stats_grid, 0, 1, "MEMÓRIA RAM", "💾", self.card_ram_var, self.card_ram_text, self.card_ram_sub)

        # Bateria / Energia Card
        self.card_batt_var = tk.DoubleVar(value=1.0)
        self.card_batt_text = tk.StringVar(value="100%")
        self.card_batt_sub = tk.StringVar(value="Energia AC")
        self.create_resource_card(stats_grid, 0, 2, "ENERGIA / BATERIA", "🔋", self.card_batt_var, self.card_batt_text, self.card_batt_sub)

        # 3. Todas as Unidades de Armazenamento
        card_storage = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=8)
        card_storage.pack(fill="x", pady=(0, 10))

        head_st = ctk.CTkFrame(card_storage, fg_color="transparent")
        head_st.pack(fill="x", padx=15, pady=(12, 6))
        ctk.CTkLabel(head_st, text="🖴 UNIDADES DE ARMAZENAMENTO DO ATIVO", font=("Segoe UI", 13, "bold"), text_color=CLR_ACCENT_BLUE).pack(side="left")

        btn_open_storage = ctk.CTkButton(
            head_st,
            text="Abrir Analisador de Pastas",
            command=lambda: StorageManager(self),
            fg_color="#1E2A40",
            hover_color=CLR_ACCENT_HOVER,
            height=26,
            font=("Segoe UI", 11)
        )
        btn_open_storage.pack(side="right")

        btn_refresh_disks = ctk.CTkButton(
            head_st,
            text="↻ Atualizar",
            command=self.refresh_storage_units,
            fg_color="#162030",
            hover_color=CLR_ACCENT_HOVER,
            width=90,
            height=26,
            font=("Segoe UI", 11)
        )
        btn_refresh_disks.pack(side="right", padx=(0, 6))

        self.drives_container = ctk.CTkFrame(card_storage, fg_color="transparent")
        self.drives_container.pack(fill="x", padx=15, pady=(0, 12))
        self.render_storage_units()

    def add_info_row(self, parent, title, value, is_last=False):
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=15, pady=3)
        ctk.CTkLabel(row, text=title, font=("Segoe UI", 11), text_color=CLR_TEXT_MUTED, width=130, anchor="w").pack(side="left")
        ctk.CTkLabel(row, text=str(value), font=("Consolas", 11, "bold"), text_color=CLR_TEXT_PRIMARY, anchor="w").pack(side="left", fill="x", expand=True)
        if is_last:
            ctk.CTkFrame(parent, height=8, fg_color="transparent").pack()

    def create_resource_card(self, parent, r, c, title, icon, var_float, var_str, var_sub):
        card = ctk.CTkFrame(parent, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=8)
        card.grid(row=r, column=c, padx=6, pady=6, sticky="nsew")

        ctk.CTkLabel(card, text=f"{icon} {title}", font=("Segoe UI", 12, "bold"), text_color=CLR_TEXT_MUTED).pack(anchor="w", padx=15, pady=(12, 4))
        ctk.CTkLabel(card, textvariable=var_str, font=("Segoe UI", 26, "bold"), text_color=CLR_ACCENT_BLUE).pack(anchor="w", padx=15, pady=2)
        
        prog = ctk.CTkProgressBar(card, variable=var_float, height=8, progress_color=CLR_ACCENT_BLUE, border_color=CLR_CARD_BORDER)
        prog.pack(fill="x", padx=15, pady=6)

        ctk.CTkLabel(card, textvariable=var_sub, font=("Segoe UI", 10), text_color=CLR_TEXT_MUTED, wraplength=200, justify="left").pack(anchor="w", padx=15, pady=(0, 10))

    def refresh_storage_units(self):
        self.asset_data["disks"] = AssetCollector.get_full_asset_data().get("disks", [])
        self.render_storage_units()
        self.speak("Unidades de armazenamento atualizadas.")

    def render_storage_units(self):
        for w in self.drives_container.winfo_children():
            w.destroy()

        for d in self.asset_data['disks']:
            row = ctk.CTkFrame(self.drives_container, fg_color="#0F131D", corner_radius=6, border_color="#1A2030", border_width=1)
            row.pack(fill="x", pady=4)

            top = ctk.CTkFrame(row, fg_color="transparent")
            top.pack(fill="x", padx=10, pady=(6, 2))
            disk_label = d.get('display_name', d['device'])
            ctk.CTkLabel(top, text=f"Disco {disk_label} [{d['fstype']}]", font=("Segoe UI", 12, "bold"), text_color=CLR_TEXT_PRIMARY).pack(side="left")
            ctk.CTkLabel(top, text=f"{format_bytes(d['free'])} livres de {format_bytes(d['total'])} ({d['percent']}%)", font=("Consolas", 11), text_color=CLR_TEXT_MUTED).pack(side="right")

            pb = ctk.CTkProgressBar(row, height=6)
            pb.pack(fill="x", padx=10, pady=(2, 8))
            pb.set(d['percent'] / 100)
            if d['percent'] > 90:
                pb.configure(progress_color=CLR_DANGER)
            elif d['percent'] > 75:
                pb.configure(progress_color=CLR_WARNING)
            else:
                pb.configure(progress_color=CLR_ACCENT_BLUE)

    # --------------------------------------------------------------------------
    # ABA 2: CONTROLE DO DISPOSITIVO (PROCESSOS, SERVIÇOS, ENERGIA & ATALHOS)
    # --------------------------------------------------------------------------
    def build_device_control_tab(self):
        scroll = ctk.CTkScrollableFrame(self.tab_control, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=5, pady=5)

        ctk.CTkLabel(
            scroll,
            text="CENTRAL DE CONTROLE OPERACIONAL DO DISPOSITIVO",
            font=ctk.CTkFont(family="Segoe UI", size=20, weight="bold"),
            text_color=CLR_ACCENT_BLUE
        ).pack(anchor="w", pady=(0, 15))

        # 1. Ações Rápidas de Energia e Sistema
        action_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=8)
        action_card.pack(fill="x", pady=(0, 15))

        ctk.CTkLabel(action_card, text="⚡ AÇÕES DE ENERGIA & RECUPERAÇÃO DO SISTEMA", font=("Segoe UI", 13, "bold"), text_color=CLR_ACCENT_BLUE).pack(anchor="w", padx=15, pady=(12, 8))

        btn_grid = ctk.CTkFrame(action_card, fg_color="transparent")
        btn_grid.pack(fill="x", padx=15, pady=(0, 15))
        for col in range(5):
            btn_grid.grid_columnconfigure(col, weight=1)

        self.create_action_btn(btn_grid, 0, 0, "🔒 Bloquear Tela", self.action_lock_workstation, "#1E2A40")
        self.create_action_btn(btn_grid, 0, 1, "🔄 Reiniciar Explorer", self.action_restart_explorer, "#1E2A40")
        self.create_action_btn(btn_grid, 0, 2, "🧹 Otimizar RAM", self.action_purge_ram, "#1E2A40")
        self.create_action_btn(btn_grid, 0, 3, "🔁 Reiniciar Ativo", self.action_reboot_pc, "#3B2610")
        self.create_action_btn(btn_grid, 0, 4, "🛑 Desligar Ativo", self.action_shutdown_pc, "#451A1A")
        self.create_action_btn(btn_grid, 1, 0, "📋 Gerador Reboot Servidores", self.open_shutdown_calculator, "#1A2B44")
        self.create_action_btn(btn_grid, 1, 1, "🖴 Analisador de Disco", lambda: StorageManager(self), "#1A2B44")
        self.create_action_btn(btn_grid, 1, 2, "🩺 Diagnóstico Completo", self.run_quick_diagnostic, "#1A2B44")
        self.create_action_btn(btn_grid, 1, 3, "📄 Exportar Ficha (PDF)", self.export_asset_report, "#1A2B44")
        self.create_action_btn(btn_grid, 1, 4, "❌ Cancelar Agendamentos", self.cancel_scheduled_shutdown, "#402020")

        # 2. Gerenciador de Processos Ativos (Top Processos & Matar Processo)
        proc_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=8)
        proc_card.pack(fill="x", pady=(0, 15))

        proc_header = ctk.CTkFrame(proc_card, fg_color="transparent")
        proc_header.pack(fill="x", padx=15, pady=(12, 6))

        ctk.CTkLabel(proc_header, text="📊 MONITOR DE PROCESSOS DO ATIVO", font=("Segoe UI", 13, "bold"), text_color=CLR_ACCENT_BLUE).pack(side="left")

        self.proc_search = ctk.CTkEntry(proc_header, placeholder_text="Filtrar processo...", width=180, height=28)
        self.proc_search.pack(side="right", padx=(10, 0))
        self.proc_search.bind("<KeyRelease>", lambda e: self.filter_process_table())

        btn_refresh_proc = ctk.CTkButton(proc_header, text="↻ Atualizar", width=80, height=28, command=self.refresh_process_table, fg_color="#1E2A40")
        btn_refresh_proc.pack(side="right")

        # Tabela de Processos
        table_head = ctk.CTkFrame(proc_card, fg_color="#0F131D", height=28, corner_radius=4)
        table_head.pack(fill="x", padx=15, pady=(6, 2))
        ctk.CTkLabel(table_head, text="PID", font=("Consolas", 10, "bold"), width=70, anchor="w", text_color=CLR_TEXT_MUTED).pack(side="left", padx=5)
        ctk.CTkLabel(table_head, text="Nome do Processo", font=("Segoe UI", 11, "bold"), anchor="w", text_color=CLR_TEXT_MUTED).pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(table_head, text="CPU %", font=("Consolas", 10, "bold"), width=70, anchor="e", text_color=CLR_TEXT_MUTED).pack(side="left", padx=5)
        ctk.CTkLabel(table_head, text="Memória", font=("Consolas", 10, "bold"), width=90, anchor="e", text_color=CLR_TEXT_MUTED).pack(side="left", padx=5)
        ctk.CTkLabel(table_head, text="Ação", font=("Segoe UI", 11, "bold"), width=90, anchor="center", text_color=CLR_TEXT_MUTED).pack(side="left", padx=5)

        self.proc_container = ctk.CTkFrame(proc_card, fg_color="transparent")
        self.proc_container.pack(fill="x", padx=15, pady=(0, 12))
        self.refresh_process_table()

        # 3. Controle de Serviços Essenciais do Windows
        svc_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=8)
        svc_card.pack(fill="x", pady=(0, 15))

        svc_head = ctk.CTkFrame(svc_card, fg_color="transparent")
        svc_head.pack(fill="x", padx=15, pady=(12, 6))
        ctk.CTkLabel(svc_head, text="⚙️ SERVIÇOS ESSENCIAIS DO WINDOWS", font=("Segoe UI", 13, "bold"), text_color=CLR_ACCENT_BLUE).pack(side="left")

        btn_refresh_svc = ctk.CTkButton(svc_head, text="↻ Atualizar Status", width=120, height=28, command=self.render_services, fg_color="#1E2A40")
        btn_refresh_svc.pack(side="right")

        self.svc_container = ctk.CTkFrame(svc_card, fg_color="transparent")
        self.svc_container.pack(fill="x", padx=15, pady=(0, 12))
        self.render_services()

        # 4. Atalhos Rápidos para Consoles do Windows
        tools_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=8)
        tools_card.pack(fill="x", pady=(0, 10))
        ctk.CTkLabel(tools_card, text="🛠 CONSOLES DE GERENCIAMENTO NATIVOS DO WINDOWS", font=("Segoe UI", 13, "bold"), text_color=CLR_ACCENT_BLUE).pack(anchor="w", padx=15, pady=(12, 8))

        tools_grid = ctk.CTkFrame(tools_card, fg_color="transparent")
        tools_grid.pack(fill="x", padx=15, pady=(0, 15))
        for col in range(4):
            tools_grid.grid_columnconfigure(col, weight=1)

        self.create_shortcut_btn(tools_grid, 0, 0, "Gerenciador de Dispositivos", "devmgmt.msc")
        self.create_shortcut_btn(tools_grid, 0, 1, "Gerenciador de Tarefas", "taskmgr")
        self.create_shortcut_btn(tools_grid, 0, 2, "Conexões de Rede", "control ncpa.cpl")
        self.create_shortcut_btn(tools_grid, 0, 3, "Gerenciamento de Disco", "diskmgmt.msc")
        self.create_shortcut_btn(tools_grid, 1, 0, "Visualizador de Eventos", "eventvwr.msc")
        self.create_shortcut_btn(tools_grid, 1, 1, "Serviços do Windows", "services.msc")
        self.create_shortcut_btn(tools_grid, 1, 2, "Monitor de Recursos", "resmon")
        self.create_shortcut_btn(tools_grid, 1, 3, "Painel de Controle", "control")
        self.create_shortcut_btn(tools_grid, 2, 0, "Repositório Ninite (WPF)", self.launch_ninite_assistant)
        self.create_shortcut_btn(tools_grid, 2, 1, "Editor do Registro", "regedit")
        self.create_shortcut_btn(tools_grid, 2, 2, "Configuração do Sistema", "msconfig")
        self.create_shortcut_btn(tools_grid, 2, 3, "Propriedades do Sistema", "sysdm.cpl")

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
            # Em modo executável único (--onefile), extrai para pasta estável para suportar UAC
            # e continuar funcionando mesmo se a janela principal for fechada.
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

    def create_action_btn(self, parent, r, c, text, cmd, bg_color):
        btn = ctk.CTkButton(
            parent,
            text=text,
            command=cmd,
            fg_color=bg_color,
            hover_color=CLR_ACCENT_HOVER,
            height=34,
            font=("Segoe UI", 11, "bold"),
            border_color="#304060",
            border_width=1
        )
        btn.grid(row=r, column=c, padx=4, pady=4, sticky="ew")

    def create_shortcut_btn(self, parent, r, c, text, cmd):
        handler = cmd if callable(cmd) else (lambda c_str=cmd: subprocess.Popen(c_str, shell=True))
        btn = ctk.CTkButton(
            parent,
            text=text,
            command=handler,
            fg_color="#121724",
            hover_color="#1E2A40",
            height=30,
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
            self.after(1200, lambda: self.speak("Windows Explorer reiniciado com sucesso."))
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
            self.after(300, lambda: self.speak(f"Memória otimizada. Conjuntos de trabalho de {freed} processos foram liberados."))
        threading.Thread(target=_task, daemon=True).start()

    def action_reboot_pc(self):
        if messagebox.askyesno("Confirmar Reinicialização", "Deseja realmente reiniciar o computador agora?", parent=self):
            self.speak("Comando de reinicialização emitido. Até logo, Rover.")
            silent_run("shutdown /r /t 5 /c \"Reiniciando via Shorekeeper Assistant\"")

    def action_shutdown_pc(self):
        if messagebox.askyesno("Confirmar Desligamento", "Deseja realmente desligar o computador agora?", parent=self):
            self.speak("Iniciando rotina de desligamento. Encerrando operações...")
            silent_run("shutdown /s /t 5 /c \"Desligando via Shorekeeper Assistant\"")

    # Processos
    def refresh_process_table(self):
        self.cached_procs = []
        cores = max(1, psutil.cpu_count(logical=True) or 1)
        for p in psutil.process_iter(['pid', 'name', 'cpu_percent', 'memory_percent', 'memory_info']):
            try:
                info = p.info
                pid = info.get('pid')
                if pid in (0, None):
                    continue
                info['cpu_norm'] = min(100.0, (info.get('cpu_percent') or 0.0) / cores)
                mem_info = info.get('memory_info')
                info['rss_bytes'] = mem_info.rss if mem_info else 0
                self.cached_procs.append(info)
            except Exception:
                pass
        self.cached_procs.sort(
            key=lambda x: (x.get('cpu_norm') or 0.0, x.get('memory_percent') or 0.0),
            reverse=True
        )
        self.filter_process_table()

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
            ctk.CTkLabel(row, text=f"{cpu:.1f}%", font=("Consolas", 10), width=70, anchor="e", text_color=CLR_ACCENT_BLUE).pack(side="left", padx=5)
            ctk.CTkLabel(row, text=f"{mem_mb:.0f} MB ({mem_pct:.1f}%)", font=("Consolas", 10), width=110, anchor="e", text_color=CLR_TEXT_MUTED).pack(side="left", padx=5)

            btn_kill = ctk.CTkButton(
                row,
                text="Finalizar",
                width=80,
                height=22,
                fg_color="#3A1C1C",
                hover_color=CLR_DANGER,
                font=("Segoe UI", 10),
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

    # Serviços Essenciais
    def render_services(self):
        for w in self.svc_container.winfo_children():
            w.destroy()

        essential_services = [
            ("Spooler", "Spooler de Impressão"),
            ("wuauserv", "Windows Update"),
            ("AudioSrv", "Áudio do Windows"),
            ("Dhcp", "Cliente DHCP (Rede)"),
            ("WSearch", "Windows Search (Indexação)"),
            ("SysMain", "SysMain / Superfetch")
        ]

        for svc_name, display in essential_services:
            status_text = "Desconhecido"
            is_running = False
            try:
                svc = psutil.win_service_get(svc_name)
                st = svc.status()
                is_running = (st == 'running')
                status_text = "Em Execução" if is_running else ("Parado" if st == 'stopped' else st)
            except Exception:
                status_text = "Não instalado / Acesso Restrito"

            row = ctk.CTkFrame(self.svc_container, fg_color="#0F131D", corner_radius=6, border_color="#1E2638", border_width=1)
            row.pack(fill="x", pady=3)

            col_info = ctk.CTkFrame(row, fg_color="transparent")
            col_info.pack(side="left", padx=10, pady=8)

            badge_color = CLR_SUCCESS if is_running else CLR_DANGER
            ctk.CTkLabel(col_info, text="●", text_color=badge_color, font=("Segoe UI", 14)).pack(side="left", padx=(0, 6))
            ctk.CTkLabel(col_info, text=f"{display} ({svc_name})", font=("Segoe UI", 12, "bold"), text_color=CLR_TEXT_PRIMARY).pack(side="left")
            ctk.CTkLabel(col_info, text=f"[{status_text}]", font=("Consolas", 10), text_color=CLR_TEXT_MUTED).pack(side="left", padx=10)

            btns = ctk.CTkFrame(row, fg_color="transparent")
            btns.pack(side="right", padx=10, pady=6)

            if is_running:
                ctk.CTkButton(
                    btns, text="Reiniciar", width=70, height=24, fg_color="#1E2A40", hover_color=CLR_ACCENT_HOVER, font=("Segoe UI", 10),
                    command=lambda s=svc_name: self.control_service("restart", s)
                ).pack(side="left", padx=3)
                ctk.CTkButton(
                    btns, text="Parar", width=60, height=24, fg_color="#3A1C1C", hover_color=CLR_DANGER, font=("Segoe UI", 10),
                    command=lambda s=svc_name: self.control_service("stop", s)
                ).pack(side="left", padx=3)
            else:
                ctk.CTkButton(
                    btns, text="Iniciar", width=70, height=24, fg_color="#1C3A24", hover_color=CLR_SUCCESS, font=("Segoe UI", 10),
                    command=lambda s=svc_name: self.control_service("start", s)
                ).pack(side="left", padx=3)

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
    # ABA 3: MANUTENÇÃO & REPARO DO SISTEMA (COM TERMINAL EMBUTIDO)
    # --------------------------------------------------------------------------
    def build_maintenance_tab(self):
        scroll = ctk.CTkScrollableFrame(self.tab_maint, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=5, pady=5)

        ctk.CTkLabel(
            scroll,
            text="PROTOCOLOS DE MANUTENÇÃO, INTEGRIDADE E REPARO",
            font=ctk.CTkFont(family="Segoe UI", size=20, weight="bold"),
            text_color=CLR_ACCENT_BLUE
        ).pack(anchor="w", pady=(0, 15))

        # Grid de Ferramentas de Manutenção
        grid_maint = ctk.CTkFrame(scroll, fg_color="transparent")
        grid_maint.pack(fill="x", pady=(0, 15))
        grid_maint.grid_columnconfigure(0, weight=1)
        grid_maint.grid_columnconfigure(1, weight=1)

        self.create_maintenance_card(grid_maint, 0, 0, "Reparação de Imagem (DISM)", "Restaura arquivos corrompidos da imagem do Windows.", "Executar DISM", self.run_dism_tool)
        self.create_maintenance_card(grid_maint, 0, 1, "Verificador de Arquivos (SFC)", "Varre e recupera a integridade de arquivos protegidos.", "Iniciar SFC", self.run_sfc_tool)
        self.create_maintenance_card(grid_maint, 1, 0, "Limpeza Profunda do Sistema", "Remove cache de atualizações, relatórios e arquivos temporários.", "Limpar Disco", self.run_deep_cleanup)
        self.create_maintenance_card(grid_maint, 1, 1, "Atualizar Programas (Winget)", "Verifica e atualiza todos os aplicativos instalados no ativo.", "Winget Upgrade", self.run_winget_upgrade)
        self.create_maintenance_card(grid_maint, 2, 0, "Agendar Verificação de Disco", "Executa Chkdsk C: /f no próximo boot da máquina.", "Agendar Chkdsk", self.run_chkdsk_tool)
        self.create_maintenance_card(grid_maint, 2, 1, "Pontos de Restauração", "Cria checkpoints de restauração para reversão segura.", "Criar Ponto", self.create_system_restore_point)

        # Terminal Integrado de Execução ao Vivo
        term_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=8)
        term_card.pack(fill="both", expand=True, pady=(0, 10))

        head_term = ctk.CTkFrame(term_card, fg_color="transparent")
        head_term.pack(fill="x", padx=15, pady=(10, 6))
        ctk.CTkLabel(head_term, text="📟 CONSOLE DE OPERAÇÕES EM TEMPO REAL", font=("Segoe UI", 12, "bold"), text_color=CLR_ACCENT_BLUE).pack(side="left")

        btn_clear_log = ctk.CTkButton(head_term, text="Limpar Console", width=100, height=24, command=self.clear_console, fg_color="#1E2A40")
        btn_clear_log.pack(side="right", padx=5)

        btn_copy_log = ctk.CTkButton(head_term, text="Copiar Log", width=90, height=24, command=self.copy_console, fg_color="#162030")
        btn_copy_log.pack(side="right")

        self.console_box = ctk.CTkTextbox(term_card, font=("Consolas", 12), height=220, fg_color="#090B10", text_color="#A5F3FC")
        self.console_box.pack(fill="both", expand=True, padx=15, pady=(0, 12))
        self.console_box.insert("end", "[Shorekeeper] Console de operações inicializado. Aguardando diretivas.\n")

    def create_maintenance_card(self, parent, r, c, title, desc, btn_text, cmd):
        card = ctk.CTkFrame(parent, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=8)
        card.grid(row=r, column=c, padx=6, pady=6, sticky="nsew")

        info = ctk.CTkFrame(card, fg_color="transparent")
        info.pack(side="left", padx=15, pady=12, fill="x", expand=True)

        ctk.CTkLabel(info, text=title, font=("Segoe UI", 13, "bold"), text_color=CLR_TEXT_PRIMARY).pack(anchor="w")
        ctk.CTkLabel(info, text=desc, font=("Segoe UI", 11), text_color=CLR_TEXT_MUTED, wraplength=250, justify="left").pack(anchor="w", pady=(2, 0))

        btn = ctk.CTkButton(
            card,
            text=btn_text,
            command=cmd,
            fg_color="#1E2A40",
            hover_color=CLR_ACCENT_HOVER,
            border_color="#304060",
            border_width=1,
            width=120,
            height=32,
            font=("Segoe UI", 11, "bold")
        )
        btn.pack(side="right", padx=15)

    def log_to_console(self, text):
        def _write():
            if not self._closing and hasattr(self, "console_box") and self.console_box.winfo_exists():
                self.console_box.insert("end", text + "\n")
                self.console_box.see("end")
        try:
            if not self._closing and self.winfo_exists():
                self.after(0, _write)
        except Exception:
            pass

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

    # --------------------------------------------------------------------------
    # ABA 4: REDE & CONECTIVIDADE DO ATIVO
    # --------------------------------------------------------------------------
    def build_network_tab(self):
        scroll = ctk.CTkScrollableFrame(self.tab_net, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=5, pady=5)

        ctk.CTkLabel(
            scroll,
            text="DIAGNÓSTICO E CONECTIVIDADE DE REDE DO ATIVO",
            font=ctk.CTkFont(family="Segoe UI", size=20, weight="bold"),
            text_color=CLR_ACCENT_BLUE
        ).pack(anchor="w", pady=(0, 15))

        # Adaptadores de Rede Físicos e Lógicos
        net_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=8)
        net_card.pack(fill="x", pady=(0, 15))

        net_head = ctk.CTkFrame(net_card, fg_color="transparent")
        net_head.pack(fill="x", padx=15, pady=(12, 6))
        ctk.CTkLabel(net_head, text="🌐 ADAPTADORES DE REDE DO DISPOSITIVO (ETHERNET & WI-FI)", font=("Segoe UI", 13, "bold"), text_color=CLR_ACCENT_BLUE).pack(side="left")

        btn_refresh_net = ctk.CTkButton(
            net_head,
            text="↻ Atualizar",
            width=95,
            height=26,
            command=self.refresh_network_interfaces,
            fg_color="#1E2A40",
            hover_color=CLR_ACCENT_HOVER,
            font=("Segoe UI", 11)
        )
        btn_refresh_net.pack(side="right")

        self.net_ifaces_container = ctk.CTkFrame(net_card, fg_color="transparent")
        self.net_ifaces_container.pack(fill="x", padx=15, pady=(0, 10))
        self.render_network_interfaces()

        # Ferramenta de Teste de Ping Interativa
        ping_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=8)
        ping_card.pack(fill="x", pady=(0, 15))

        ctk.CTkLabel(ping_card, text="📡 TESTE DE LATÊNCIA (PING)", font=("Segoe UI", 13, "bold"), text_color=CLR_ACCENT_BLUE).pack(anchor="w", padx=15, pady=(12, 6))

        in_frame = ctk.CTkFrame(ping_card, fg_color="transparent")
        in_frame.pack(fill="x", padx=15, pady=(0, 8))

        self.ping_entry = ctk.CTkEntry(in_frame, placeholder_text="Destino (ex: 8.8.8.8, 1.1.1.1 ou google.com)", height=34)
        self.ping_entry.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.ping_entry.insert(0, "8.8.8.8")

        btn_ping = ctk.CTkButton(in_frame, text="Disparar Ping", width=120, height=34, command=self.start_ping_test, fg_color=CLR_ACCENT_BLUE, hover_color=CLR_ACCENT_HOVER)
        btn_ping.pack(side="right")

        self.ping_output = ctk.CTkTextbox(ping_card, height=130, font=("Consolas", 11), fg_color="#090B10", text_color="#A5F3FC")
        self.ping_output.pack(fill="x", padx=15, pady=(0, 12))
        self.ping_output.insert("end", "Pronto para teste de conexão.\n")

        # Ações Rápidas de Rede
        tools_net = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=8)
        tools_net.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(tools_net, text="🔧 AÇÕES E REPAROS DE REDE", font=("Segoe UI", 13, "bold"), text_color=CLR_ACCENT_BLUE).pack(anchor="w", padx=15, pady=(12, 8))

        net_actions = ctk.CTkFrame(tools_net, fg_color="transparent")
        net_actions.pack(fill="x", padx=15, pady=(0, 15))
        for col in range(4):
            net_actions.grid_columnconfigure(col, weight=1)

        self.create_action_btn(net_actions, 0, 0, "Flush DNS", lambda: run_cmd_async("ipconfig /flushdns", on_line=self.log_to_console, as_admin=True), "#1E2A40")
        self.create_action_btn(net_actions, 0, 1, "Renovar IP", lambda: run_cmd_async("ipconfig /release & ipconfig /renew", on_line=self.log_to_console, as_admin=True), "#1E2A40")
        self.create_action_btn(net_actions, 0, 2, "Reset Winsock", lambda: run_cmd_async("netsh winsock reset", on_line=self.log_to_console, as_admin=True), "#1E2A40")
        self.create_action_btn(net_actions, 0, 3, "Conexões (NCPA)", lambda: subprocess.Popen("control ncpa.cpl", shell=True), "#1E2A40")

    def render_network_interfaces(self):
        for w in self.net_ifaces_container.winfo_children():
            w.destroy()

        if not self.asset_data['net_interfaces']:
            ctk.CTkLabel(self.net_ifaces_container, text="Nenhum adaptador de rede essencial detectado.", font=("Segoe UI", 11), text_color=CLR_TEXT_MUTED).pack(anchor="w", padx=5, pady=10)
            return

        for iface in self.asset_data['net_interfaces']:
            row = ctk.CTkFrame(self.net_ifaces_container, fg_color="#0F131D", corner_radius=6, border_color="#1E2638", border_width=1)
            row.pack(fill="x", pady=4)

            top = ctk.CTkFrame(row, fg_color="transparent")
            top.pack(fill="x", padx=10, pady=(6, 2))

            status_icon = "🟢" if iface['is_up'] else "⚪"
            category_title = iface.get('category', iface['name'])
            ctk.CTkLabel(top, text=f"{status_icon} {category_title} — {iface['name']}", font=("Segoe UI", 12, "bold"), text_color=CLR_TEXT_PRIMARY).pack(side="left")
            conn_status = "Conectado" if iface['is_up'] else "Desconectado"
            ctk.CTkLabel(top, text=f"Velocidade: {iface['speed']} • {conn_status}", font=("Consolas", 10), text_color=CLR_TEXT_MUTED).pack(side="right")

            sub = ctk.CTkFrame(row, fg_color="transparent")
            sub.pack(fill="x", padx=10, pady=(0, 6))
            ctk.CTkLabel(sub, text=f"IPv4: {iface['ipv4']}", font=("Consolas", 11, "bold"), text_color=CLR_ACCENT_BLUE).pack(side="left")
            ctk.CTkLabel(sub, text=f"MAC: {iface['mac']}", font=("Consolas", 11), text_color=CLR_TEXT_MUTED).pack(side="right")

    def refresh_network_interfaces(self):
        self.speak("Re-escaneando adaptadores de rede físicos...")
        def _worker():
            ifaces = AssetCollector.get_filtered_network_interfaces()
            def _apply():
                if not self._closing and self.winfo_exists():
                    self.asset_data["net_interfaces"] = ifaces
                    self.render_network_interfaces()
                    self.speak("Adaptadores de rede atualizados.")
            try:
                self.after(0, _apply)
            except Exception:
                pass
        threading.Thread(target=_worker, daemon=True).start()

    def _append_ping_line(self, text):
        def _write():
            if not self._closing and hasattr(self, "ping_output") and self.ping_output.winfo_exists():
                self.ping_output.insert("end", text)
                self.ping_output.see("end")
        try:
            if not self._closing and self.winfo_exists():
                self.after(0, _write)
        except Exception:
            pass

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
    # ABA 5: AGENDADOR DE DESLIGAMENTO & GERADOR DE COMANDOS PARA SERVIDORES
    # --------------------------------------------------------------------------
    def build_power_scheduler_tab(self):
        scroll = ctk.CTkScrollableFrame(self.tab_power, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=5, pady=5)

        head_power = ctk.CTkFrame(scroll, fg_color="transparent")
        head_power.pack(fill="x", pady=(0, 15))

        ctk.CTkLabel(
            head_power,
            text="GERENCIAMENTO DE ENERGIA & REBOOT DE SERVIDORES",
            font=ctk.CTkFont(family="Segoe UI", size=20, weight="bold"),
            text_color=CLR_ACCENT_BLUE
        ).pack(side="left")

        btn_open_win = ctk.CTkButton(
            head_power,
            text="📋 Abrir Calculadora em Janela Separada",
            command=self.open_shutdown_calculator,
            fg_color="#1E2A40",
            hover_color=CLR_ACCENT_HOVER,
            border_color="#304870",
            border_width=1,
            height=30,
            font=("Segoe UI", 11, "bold")
        )
        btn_open_win.pack(side="right")

        # Status do Agendamento Atual do Ativo
        status_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=8)
        status_card.pack(fill="x", pady=(0, 15))

        ctk.CTkLabel(status_card, text="ESTADO DE AGENDAMENTO DESTE ATIVO LOCAL", font=("Segoe UI", 11, "bold"), text_color=CLR_TEXT_MUTED).pack(anchor="w", padx=15, pady=(12, 4))
        self.lbl_shutdown_status = ctk.CTkLabel(status_card, text="Nenhum desligamento programado no momento.", font=("Segoe UI", 15, "bold"), text_color=CLR_SUCCESS)
        self.lbl_shutdown_status.pack(anchor="w", padx=15, pady=(0, 12))

        # CARD PRINCIPAL: GERADOR DE COMANDO DE TEMPO PARA SERVIDORES (CLI)
        cmd_gen_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_ACCENT_BLUE, border_width=1, corner_radius=8)
        cmd_gen_card.pack(fill="x", pady=(0, 15))

        ctk.CTkLabel(
            cmd_gen_card,
            text="🖥️ GERADOR DE COMANDOS DE TEMPO PARA SERVIDORES (REINICIALIZAÇÃO / SHUTDOWN)",
            font=("Segoe UI", 13, "bold"),
            text_color=CLR_ACCENT_BLUE
        ).pack(anchor="w", padx=15, pady=(12, 4))

        ctk.CTkLabel(
            cmd_gen_card,
            text="Calcule a diferença de tempo exata em segundos (/t) para programar janelas de manutenção em servidores e copie a linha de comando pronta para colar no PowerShell, CMD ou SSH.",
            font=("Segoe UI", 11),
            text_color=CLR_TEXT_MUTED,
            wraplength=650,
            justify="left"
        ).pack(anchor="w", padx=15, pady=(0, 10))

        # Inputs de Data e Hora
        row_dt = ctk.CTkFrame(cmd_gen_card, fg_color="transparent")
        row_dt.pack(fill="x", padx=15, pady=(0, 8))

        ctk.CTkLabel(row_dt, text="Data Alvo:", font=("Segoe UI", 11, "bold")).pack(side="left", padx=(0, 4))
        now = datetime.now()

        self.tab_in_day = ctk.CTkEntry(row_dt, width=44, font=("Consolas", 12))
        self.tab_in_day.pack(side="left", padx=2)
        self.tab_in_day.insert(0, now.strftime("%d"))

        ctk.CTkLabel(row_dt, text="/").pack(side="left")
        self.tab_in_month = ctk.CTkEntry(row_dt, width=44, font=("Consolas", 12))
        self.tab_in_month.pack(side="left", padx=2)
        self.tab_in_month.insert(0, now.strftime("%m"))

        ctk.CTkLabel(row_dt, text="/").pack(side="left")
        self.tab_in_year = ctk.CTkEntry(row_dt, width=64, font=("Consolas", 12))
        self.tab_in_year.pack(side="left", padx=2)
        self.tab_in_year.insert(0, now.strftime("%Y"))

        ctk.CTkLabel(row_dt, text="  Horário:", font=("Segoe UI", 11, "bold")).pack(side="left", padx=(8, 4))

        self.tab_in_hour = ctk.CTkEntry(row_dt, width=44, font=("Consolas", 12))
        self.tab_in_hour.pack(side="left", padx=2)
        next_h = (now.hour + 1) % 24
        self.tab_in_hour.insert(0, f"{next_h:02d}")

        ctk.CTkLabel(row_dt, text=":").pack(side="left")
        self.tab_in_min = ctk.CTkEntry(row_dt, width=44, font=("Consolas", 12))
        self.tab_in_min.pack(side="left", padx=2)
        self.tab_in_min.insert(0, "00")

        # Botões de atalho de horário
        row_presets = ctk.CTkFrame(cmd_gen_card, fg_color="transparent")
        row_presets.pack(fill="x", padx=15, pady=(0, 10))
        ctk.CTkLabel(row_presets, text="Atalhos:", font=("Segoe UI", 10), text_color=CLR_TEXT_MUTED).pack(side="left", padx=(0, 6))

        p_list = [
            ("Hoje", lambda: self.set_tab_date_preset("today")),
            ("Amanhã", lambda: self.set_tab_date_preset("tomorrow")),
            ("Madrugada 03:00", lambda: self.set_tab_time_preset(3, 0)),
            ("+30 min", lambda: self.add_tab_minutes_preset(30)),
            ("+1 hora", lambda: self.add_tab_minutes_preset(60)),
            ("+2 horas", lambda: self.add_tab_minutes_preset(120)),
            ("+4 horas", lambda: self.add_tab_minutes_preset(240)),
        ]
        for p_name, p_fn in p_list:
            btn_p = ctk.CTkButton(row_presets, text=p_name, width=64, height=22, fg_color="#182234", hover_color="#243450", font=("Segoe UI", 10), command=p_fn)
            btn_p.pack(side="left", padx=2)

        # Opções do Comando (Ação, Forçar, Servidor Remoto, Motivo)
        row_cmd_opts = ctk.CTkFrame(cmd_gen_card, fg_color="transparent")
        row_cmd_opts.pack(fill="x", padx=15, pady=(0, 8))

        ctk.CTkLabel(row_cmd_opts, text="Ação:", font=("Segoe UI", 11)).pack(side="left", padx=(0, 5))
        self.tab_opt_action = ctk.CTkSegmentedButton(
            row_cmd_opts,
            values=["Reiniciar (/r)", "Desligar (/s)", "Cancelar (/a)"],
            selected_color=CLR_ACCENT_BLUE,
            selected_hover_color=CLR_ACCENT_HOVER
        )
        self.tab_opt_action.pack(side="left", padx=(0, 15))
        self.tab_opt_action.set("Reiniciar (/r)")
        self.tab_opt_action.configure(command=lambda e: self.recalc_tab_command())

        self.tab_opt_force = ctk.CTkCheckBox(row_cmd_opts, text="Forçar Apps (/f)", font=("Segoe UI", 11), command=self.recalc_tab_command)
        self.tab_opt_force.pack(side="left")
        self.tab_opt_force.select()

        row_server = ctk.CTkFrame(cmd_gen_card, fg_color="transparent")
        row_server.pack(fill="x", padx=15, pady=(0, 10))

        ctk.CTkLabel(row_server, text="Servidor Remoto (/m):", font=("Segoe UI", 11)).pack(side="left", padx=(0, 5))
        self.tab_in_server = ctk.CTkEntry(row_server, placeholder_text="Opcional (ex: SRV-DC01 ou 192.168.0.10)", width=210)
        self.tab_in_server.pack(side="left", padx=(0, 15))
        self.tab_in_server.bind("<KeyRelease>", lambda e: self.recalc_tab_command())

        ctk.CTkLabel(row_server, text="Motivo (/c):", font=("Segoe UI", 11)).pack(side="left", padx=(0, 5))
        self.tab_in_reason = ctk.CTkEntry(row_server, placeholder_text="Mensagem broadcast...", width=200)
        self.tab_in_reason.pack(side="left", fill="x", expand=True)
        self.tab_in_reason.insert(0, "Janela de Manutencao")
        self.tab_in_reason.bind("<KeyRelease>", lambda e: self.recalc_tab_command())

        # Campo do Comando Gerado
        head_out = ctk.CTkFrame(cmd_gen_card, fg_color="transparent")
        head_out.pack(fill="x", padx=15, pady=(2, 4))
        ctk.CTkLabel(head_out, text="Linha de Comando Gerada:", font=("Segoe UI", 11, "bold"), text_color=CLR_TEXT_PRIMARY).pack(side="left")
        self.tab_lbl_diff = ctk.CTkLabel(head_out, text="Calculando...", font=("Segoe UI", 11, "bold"), text_color=CLR_SUCCESS)
        self.tab_lbl_diff.pack(side="right")

        self.tab_cmd_output = ctk.CTkEntry(cmd_gen_card, font=("Consolas", 13, "bold"), height=40, text_color="#A5F3FC")
        self.tab_cmd_output.pack(fill="x", padx=15, pady=(0, 10))

        # Botões de Ação do Comando Gerado
        row_btns = ctk.CTkFrame(cmd_gen_card, fg_color="transparent")
        row_btns.pack(fill="x", padx=15, pady=(0, 15))

        btn_copy = ctk.CTkButton(
            row_btns,
            text="📋 COPIAR COMANDO",
            command=self.copy_tab_command,
            fg_color=CLR_ACCENT_BLUE,
            hover_color=CLR_ACCENT_HOVER,
            height=34,
            font=("Segoe UI", 11, "bold")
        )
        btn_copy.pack(side="left", fill="x", expand=True, padx=(0, 6))

        btn_copy_abort = ctk.CTkButton(
            row_btns,
            text="❌ Copiar Cancelar (/a)",
            command=self.copy_tab_abort_command,
            fg_color="#3A1C1C",
            hover_color=CLR_DANGER,
            height=34,
            font=("Segoe UI", 11)
        )
        btn_copy_abort.pack(side="left", padx=(0, 6))

        btn_exec_local = ctk.CTkButton(
            row_btns,
            text="🚀 Executar Neste Ativo",
            command=self.run_tab_command_locally,
            fg_color="#183626",
            hover_color=CLR_SUCCESS,
            height=34,
            font=("Segoe UI", 11)
        )
        btn_exec_local.pack(side="right")

        # Binds de recálculo
        for entry in [self.tab_in_day, self.tab_in_month, self.tab_in_year, self.tab_in_hour, self.tab_in_min]:
            entry.bind("<KeyRelease>", lambda e: self.recalc_tab_command())

        self.recalc_tab_command()

        # Ações Rápidas por Minutos no Ativo Local
        quick_card = ctk.CTkFrame(scroll, fg_color=CLR_CARD, border_color=CLR_CARD_BORDER, border_width=1, corner_radius=8)
        quick_card.pack(fill="x", pady=(0, 10))

        ctk.CTkLabel(quick_card, text="⏱ TEMPORIZADORES RÁPIDOS LOCAIS", font=("Segoe UI", 12, "bold"), text_color=CLR_TEXT_MUTED).pack(anchor="w", padx=15, pady=(12, 8))

        q_grid = ctk.CTkFrame(quick_card, fg_color="transparent")
        q_grid.pack(fill="x", padx=15, pady=(0, 15))
        for col in range(5):
            q_grid.grid_columnconfigure(col, weight=1)

        self.create_action_btn(q_grid, 0, 0, "Em 15 minutos", lambda: self.schedule_shutdown_seconds(15 * 60, "15 minutos"), "#1E2A40")
        self.create_action_btn(q_grid, 0, 1, "Em 30 minutos", lambda: self.schedule_shutdown_seconds(30 * 60, "30 minutos"), "#1E2A40")
        self.create_action_btn(q_grid, 0, 2, "Em 1 hora", lambda: self.schedule_shutdown_seconds(60 * 60, "1 hora"), "#1E2A40")
        self.create_action_btn(q_grid, 0, 3, "Em 2 horas", lambda: self.schedule_shutdown_seconds(120 * 60, "2 horas"), "#1E2A40")
        self.create_action_btn(q_grid, 0, 4, "❌ Cancelar Agendamento", self.cancel_scheduled_shutdown, "#502020")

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
    # TELEMETRIA EM TEMPO REAL & REAÇÕES DA SHOREKEEPER
    # --------------------------------------------------------------------------
    def update_telemetry_loop(self):
        if self._closing or not self.winfo_exists():
            return
        try:
            # 1. CPU
            cpu = psutil.cpu_percent(interval=None)
            self.card_cpu_var.set(cpu / 100)
            self.card_cpu_text.set(f"{cpu:.1f}%")

            # 2. RAM
            mem = psutil.virtual_memory()
            self.card_ram_var.set(mem.percent / 100)
            self.card_ram_text.set(f"{mem.percent:.1f}%")
            self.card_ram_sub.set(f"{format_bytes(mem.used)} / {format_bytes(mem.total)}")

            # 3. Bateria
            batt = psutil.sensors_battery()
            if batt:
                self.card_batt_var.set(batt.percent / 100)
                plugged_str = "Conectado à Tomada (AC)" if batt.power_plugged else "Na Bateria"
                self.card_batt_text.set(f"{batt.percent}%")
                self.card_batt_sub.set(plugged_str)
            else:
                self.card_batt_var.set(1.0)
                self.card_batt_text.set("AC Estável")
                self.card_batt_sub.set("Desktop / Sem Bateria")

            # 4. Uptime
            boot = psutil.boot_time()
            uptime_delta = datetime.now() - datetime.fromtimestamp(boot)
            uptime_str = str(uptime_delta).split('.')[0]
            self.lbl_uptime_banner.configure(text=f"Uptime do Ativo: {uptime_str}")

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
                self.status_badge.configure(text="ALERTA // CPU ALTA", text_color=CLR_DANGER)
            elif mem.percent > 90:
                self.status_badge.configure(text="ALERTA // RAM ALTA", text_color=CLR_WARNING)
            else:
                self.status_badge.configure(text="ONLINE // ESTÁVEL", text_color=CLR_SUCCESS)

        except Exception:
            pass

        self.after(1000, self.update_telemetry_loop)

    # --------------------------------------------------------------------------
    # DIAGNÓSTICO RÁPIDO & EXPORTAÇÃO DE RELATÓRIO
    # --------------------------------------------------------------------------
    def run_quick_diagnostic(self):
        self.speak("Iniciando varredura e diagnóstico geral do ativo...")
        cpu = psutil.cpu_percent(interval=None)
        mem = psutil.virtual_memory()
        drives_alerts = []
        for d in self.asset_data['disks']:
            if d['percent'] > 90:
                drives_alerts.append(f"Unidade {d['device']} ({d['percent']}% cheia)")

        diag_lines = [f"Status Geral do Ativo:"]
        diag_lines.append(f"• CPU em {cpu:.1f}%")
        diag_lines.append(f"• Memória RAM em {mem.percent:.1f}% ({format_bytes(mem.available)} livres)")
        if drives_alerts:
            diag_lines.append(f"• Alerta de Armazenamento: {', '.join(drives_alerts)}")
        else:
            diag_lines.append("• Armazenamento: Volumes dentro de níveis seguros.")

        batt = psutil.sensors_battery()
        if batt and not batt.power_plugged and batt.percent < 20:
            diag_lines.append("• Atenção: Nível de bateria crítico!")

        self.speak("\n".join(diag_lines))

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

                    try:
                        self.after(0, _on_pdf_done)
                    except Exception:
                        pass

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
                    if not self._closing and hasattr(self, 'lbl_tag_display') and self.lbl_tag_display.winfo_exists():
                        self.lbl_tag_display.configure(text=tag)
                try:
                    if not self._closing and self.winfo_exists():
                        self.after(0, _update)
                except Exception:
                    pass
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
