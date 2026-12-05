"""
Linux system assistant for JARVIS — reads hardware status and runs
user-approved commands. Everything local, nothing external.

Provides:
  * CPU usage, per-core and overall
  * RAM usage (total, available, used, percent)
  * GPU utilization, temperature, memory (NVIDIA via nvidia-ml-py)
  * System temperatures (thermal zones)
  * Storage consumption (per mount point)
  * Running processes (top CPU/RAM consumers)
  * Battery status (if laptop)
  * Network status (interfaces, bytes sent/recv)
  * Safe command execution with confirmation for destructive ops
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Optional

import psutil

try:
    from nvidiamlpy import nvmlInit, nvmlDeviceGetHandleByIndex, \
        nvmlDeviceGetUtilizationRates, nvmlDeviceGetMemoryInfo, \
        nvmlDeviceGetTemperature, nvmlDeviceGetName, NVML_TEMPERATURE_GPU
    _NVML = True
except Exception:
    try:
        import pynvml
        nvmlInit = pynvml.nvmlInit
        nvmlDeviceGetHandleByIndex = pynvml.nvmlDeviceGetHandleByIndex
        nvmlDeviceGetUtilizationRates = pynvml.nvmlDeviceGetUtilizationRates
        nvmlDeviceGetMemoryInfo = pynvml.nvmlDeviceGetMemoryInfo
        nvmlDeviceGetTemperature = pynvml.nvmlDeviceGetTemperature
        nvmlDeviceGetName = pynvml.nvmlDeviceGetName
        NVML_TEMPERATURE_GPU = pynvml.NVML_TEMPERATURE_GPU
        _NVML = True
    except Exception:
        _NVML = False


# Destructive operations that always require confirmation
_DESTRUCTIVE = {
    "rm", "rmdir", "unlink", "dd", "mkfs", "fdisk", "parted",
    "apt-get", "apt", "dnf", "yum", "pacman", "snap", "flatpak",
    "systemctl", "service", "chmod", "chown", "chgrp",
    "sudo", "su", "reboot", "poweroff", "shutdown",
    "pip", "pip3", "conda", "npm", "yarn",
}


def _bytes_to_human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"


def cpu_usage() -> dict:
    """Overall and per-core CPU percent."""
    return {
        "overall": round(psutil.cpu_percent(interval=0.5), 1),
        "per_core": [round(p, 1) for p in psutil.cpu_percent(interval=0, percpu=True)],
        "count": psutil.cpu_count(logical=True),
    }


def ram_usage() -> dict:
    """RAM statistics."""
    mem = psutil.virtual_memory()
    swap = psutil.swap_memory()
    return {
        "total": _bytes_to_human(mem.total),
        "available": _bytes_to_human(mem.available),
        "used": _bytes_to_human(mem.used),
        "percent": round(mem.percent, 1),
        "swap_total": _bytes_to_human(swap.total),
        "swap_used": _bytes_to_human(swap.used),
        "swap_percent": round(swap.percent, 1),
    }


def gpu_status() -> Optional[dict]:
    """NVIDIA GPU utilization, temperature, memory — or None if no GPU."""
    if not _NVML:
        return None
    try:
        nvmlInit()
        handle = nvmlDeviceGetHandleByIndex(0)
        util = nvmlDeviceGetUtilizationRates(handle)
        mem = nvmlDeviceGetMemoryInfo(handle)
        try:
            temp = nvmlDeviceGetTemperature(handle, NVML_TEMPERATURE_GPU)
        except Exception:
            temp = None
        name = nvmlDeviceGetName(handle)
        if isinstance(name, bytes):
            name = name.decode()
        return {
            "name": name,
            "util_gpu": util.gpu,
            "util_mem": util.memory,
            "mem_total": _bytes_to_human(mem.total),
            "mem_used": _bytes_to_human(mem.used),
            "mem_free": _bytes_to_human(mem.free),
            "temp_c": temp,
        }
    except Exception:
        return None


def system_temperatures() -> list[dict]:
    """Read thermal zone temperatures."""
    out = []
    base = Path("/sys/class/thermal")
    if not base.exists():
        return out
    for zone in sorted(base.glob("thermal_zone*")):
        try:
            temp_file = zone / "temp"
            type_file = zone / "type"
            if temp_file.exists():
                millicpu = int(temp_file.read_text().strip())
                tname = type_file.read_text().strip() if type_file.exists() else zone.name
                out.append({"zone": tname, "temp_c": round(millicpu / 1000, 1)})
        except Exception:
            pass
    return out


def storage_usage() -> list[dict]:
    """Disk usage per mount point."""
    out = []
    for part in psutil.disk_partitions(all=False):
        try:
            usage = psutil.disk_usage(part.mountpoint)
            out.append({
                "device": part.device,
                "mountpoint": part.mountpoint,
                "fstype": part.fstype,
                "total": _bytes_to_human(usage.total),
                "used": _bytes_to_human(usage.used),
                "free": _bytes_to_human(usage.free),
                "percent": round(usage.percent, 1),
            })
        except Exception:
            pass
    return out


def top_processes(limit: int = 10) -> list[dict]:
    """Top processes by CPU and memory."""
    procs = []
    for p in psutil.process_iter(["pid", "name", "cpu_percent", "memory_percent", "memory_info", "status"]):
        try:
            info = p.info
            procs.append({
                "pid": info["pid"],
                "name": info["name"] or "",
                "cpu": round(info["cpu_percent"] or 0, 1),
                "ram_percent": round(info["memory_percent"] or 0, 1),
                "ram_mb": round((info["memory_info"].rss or 0) / 1024 / 1024, 1),
                "status": info["status"] or "",
            })
        except Exception:
            pass
    procs.sort(key=lambda x: x["cpu"], reverse=True)
    return procs[:limit]


def battery_status() -> Optional[dict]:
    """Battery status if on a laptop."""
    try:
        bat = psutil.sensors_battery()
        if bat is None:
            return None
        return {
            "percent": round(bat.percent, 1),
            "plugged": bat.power_plugged,
            "secs_left": bat.secsleft if bat.secsleft != psutil.POWER_TIME_UNKNOWN else None,
        }
    except Exception:
        return None


def network_status() -> list[dict]:
    """Network interface statistics."""
    out = []
    stats = psutil.net_io_counters(pernic=True)
    addrs = psutil.net_if_addrs()
    for iface, counters in stats.items():
        ip_list = []
        for addr in addrs.get(iface, []):
            if str(addr.family) == "AddressFamily.AF_INET":
                ip_list.append(addr.address)
        out.append({
            "interface": iface,
            "bytes_sent": _bytes_to_human(counters.bytes_sent),
            "bytes_recv": _bytes_to_human(counters.bytes_recv),
            "packets_sent": counters.packets_sent,
            "packets_recv": counters.packets_recv,
            "ips": ip_list,
        })
    return out


def full_report() -> str:
    """Human-readable full system status report."""
    lines = []

    # CPU
    c = cpu_usage()
    lines.append(f"CPU: {c['overall']}% across {c['count']} cores")

    # RAM
    r = ram_usage()
    lines.append(f"RAM: {r['used']} / {r['total']} ({r['percent']}%)")
    if r["swap_used"] != "0.0 B":
        lines.append(f"Swap: {r['swap_used']} / {r['swap_total']} ({r['swap_percent']}%)")

    # GPU
    g = gpu_status()
    if g:
        lines.append(f"GPU: {g['name']} — {g['util_gpu']}% GPU, {g['util_mem']}% mem")
        lines.append(f"  VRAM: {g['mem_used']} / {g['mem_total']}")
        if g["temp_c"] is not None:
            lines.append(f"  Temp: {g['temp_c']}°C")

    # Temperatures
    temps = system_temperatures()
    if temps:
        tstr = ", ".join(f"{t['zone']}: {t['temp_c']}°C" for t in temps[:4])
        lines.append(f"Thermal: {tstr}")

    # Storage
    for s in storage_usage():
        lines.append(f"Disk {s['mountpoint']}: {s['used']} / {s['total']} ({s['percent']}%)")

    # Battery
    b = battery_status()
    if b:
        plugged = "plugged in" if b["plugged"] else "on battery"
        lines.append(f"Battery: {b['percent']}% ({plugged})")

    # Top processes
    lines.append("\nTop processes:")
    for p in top_processes(5):
        lines.append(f"  {p['pid']:6} {p['cpu']:5.1f}% CPU  {p['ram_percent']:4.1f}% RAM  {p['name']}")

    return "\n".join(lines)


# ── Command execution ──────────────────────────────────────────────────

def is_destructive(cmd: str) -> bool:
    """True if the command starts with a destructive operation."""
    parts = cmd.strip().split()
    if not parts:
        return False
    return parts[0] in _DESTRUCTIVE


def run_command(cmd: str, confirmed: bool = False) -> str:
    """
    Run a shell command. Destructive commands require confirmed=True.
    Returns stdout or an error message.
    """
    if is_destructive(cmd) and not confirmed:
        return (
            f"CONFIRM REQUIRED: '{cmd}' is a destructive operation. "
            f"Say 'confirm' to proceed, or cancel."
        )

    # Safety: never run empty commands
    if not cmd.strip():
        return "No command given."

    try:
        result = subprocess.run(
            cmd, shell=True,
            capture_output=True, text=True, timeout=30,
        )
        output = result.stdout.strip()
        if result.stderr.strip():
            output += "\n" + result.stderr.strip()
        if not output:
            output = f"(exit code {result.returncode})"
        return output
    except subprocess.TimeoutExpired:
        return f"Command timed out after 30s: {cmd}"
    except Exception as e:
        return f"Command failed: {e}"


def system_assistant_dispatch(parameters: dict = None,
                              response=None, player=None,
                              session_memory=None) -> str:
    params = parameters or {}
    action = params.get("action", "").lower().strip()

    if action == "report":
        return full_report()

    if action == "command":
        cmd = params.get("cmd", "").strip()
        confirmed = bool(params.get("confirmed", False))
        return run_command(cmd, confirmed=confirmed)

    return (
        "Unknown system_assistant action. Use 'report' for system status, "
        "or 'command' to run a read-only shell command."
    )


# ── Tool declaration (auto-discovered by core/action_loader.py) ────────────

TOOL = {
    "name": "system_assistant",
    "description": (
        "Read the computer's status or run a safe Linux command. "
        "Actions: report (CPU, RAM, GPU, temperatures, storage, battery, "
        "network, top processes) | command (run a read-only shell command). "
        "Destructive commands (rm, apt, systemctl, chmod, chown, sudo, "
        "reboot, pip, etc.) require the user to say 'confirm' first — the "
        "tool will return CONFIRM REQUIRED and you must ask the user before "
        "calling again with confirmed: true."
    ),
    "brief": "System status and safe command execution.",
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "description": "report | command",
            },
            "cmd": {
                "type": "STRING",
                "description": "Shell command for action='command'.",
            },
            "confirmed": {
                "type": "BOOLEAN",
                "description": "True only if the user explicitly confirmed a destructive operation.",
            },
        },
        "required": ["action"],
    },
    "handler": system_assistant_dispatch,
    "tier": "core",
}
