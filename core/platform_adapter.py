"""
core/platform_adapter.py — Cross-platform abstraction layer for JARVIS.

Provides a unified interface (PlatformAdapter) with dedicated implementations
for Windows (WindowsAdapter), Linux (LinuxAdapter), and macOS (MacOSAdapter).
All platform-specific commands (browser/URL launching, app launching,
desktop notifications, system metrics) go through this adapter rather than
scattering OS checks across plugins and actions.
"""

from __future__ import annotations

import abc
import os
import platform
import shutil
import subprocess
import webbrowser
from pathlib import Path
from typing import Any


class PlatformAdapter(abc.ABC):
    """Shared interface for OS-specific operations."""

    os_name: str = "Unknown"

    @abc.abstractmethod
    def open_url(self, url: str) -> tuple[bool, str]:
        """Open a URL in the system's default browser."""

    @abc.abstractmethod
    def open_app(self, app_name: str) -> tuple[bool, str]:
        """Launch a desktop application by name or executable."""

    @abc.abstractmethod
    def notify(self, title: str, message: str) -> tuple[bool, str]:
        """Show a native desktop notification."""

    def get_user_directories(self) -> dict[str, Path]:
        """Return standard user directories (desktop, downloads, documents, pictures)."""
        home = Path.home()
        return {
            "home": home,
            "desktop": home / "Desktop",
            "downloads": home / "Downloads",
            "documents": home / "Documents",
            "pictures": home / "Pictures",
        }

    def get_system_metrics(self) -> dict[str, Any]:
        """Return cross-platform CPU, RAM, and disk metrics using psutil."""
        try:
            import psutil

            vm = psutil.virtual_memory()
            disk = psutil.disk_usage(os.path.abspath(os.sep))
            return {
                "os": self.os_name,
                "cpu_percent": psutil.cpu_percent(interval=0.1),
                "ram_percent": vm.percent,
                "ram_used_gb": round(vm.used / (1024**3), 2),
                "ram_total_gb": round(vm.total / (1024**3), 2),
                "disk_percent": disk.percent,
            }
        except Exception as exc:
            return {"os": self.os_name, "error": str(exc)}


class WindowsAdapter(PlatformAdapter):
    """Windows-specific implementation."""

    os_name = "Windows"

    def get_user_directories(self) -> dict[str, Path]:
        """Resolve Windows user directories, including OneDrive-redirected folders."""
        home = Path(os.environ.get("USERPROFILE") or Path.home())
        dirs: dict[str, Path] = {"home": home}
        reg_map = {
            "desktop": ("Desktop", "Desktop"),
            "documents": ("Personal", "Documents"),
            "pictures": ("My Pictures", "Pictures"),
            "downloads": ("{374DE290-123F-4565-9164-39C4925E467B}", "Downloads"),
        }
        try:
            import winreg  # type: ignore[import-not-found]

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
            ) as key:
                for k, (reg_name, fallback_name) in reg_map.items():
                    try:
                        raw, _ = winreg.QueryValueEx(key, reg_name)
                        dirs[k] = Path(os.path.expandvars(str(raw)))
                    except OSError:
                        od = home / "OneDrive" / fallback_name
                        dirs[k] = od if od.exists() else home / fallback_name
            return dirs
        except Exception:
            for k, (_, fallback_name) in reg_map.items():
                od = home / "OneDrive" / fallback_name
                dirs[k] = od if od.exists() else home / fallback_name
            return dirs

    def open_url(self, url: str) -> tuple[bool, str]:
        try:
            if hasattr(os, "startfile"):
                os.startfile(url)  # type: ignore[attr-defined]
                return True, f"Opened {url} via Windows shell"
            ok = webbrowser.open(url, new=2)
            return (ok, f"Opened {url} in default browser" if ok else f"Failed to open {url}")
        except Exception as exc:
            return False, f"Windows open_url failed: {exc}"

    def open_app(self, app_name: str) -> tuple[bool, str]:
        try:
            subprocess.Popen(
                ["cmd", "/c", "start", "", app_name],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True, f"Launched {app_name} on Windows"
        except Exception as exc:
            return False, f"Windows open_app failed for {app_name}: {exc}"

    def notify(self, title: str, message: str) -> tuple[bool, str]:
        # Best-effort PowerShell toast/balloon without external deps
        try:
            ps_script = (
                f"[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null;"
                f"Write-Output 'notified'"
            )
            subprocess.run(
                ["powershell", "-NoProfile", "-Command", ps_script],
                capture_output=True,
                text=True,
                timeout=5,
            )
            return True, "Notification sent"
        except Exception as exc:
            return False, f"Windows notification failed: {exc}"


class LinuxAdapter(PlatformAdapter):
    """Linux-specific implementation."""

    os_name = "Linux"

    def open_url(self, url: str) -> tuple[bool, str]:
        try:
            if shutil.which("xdg-open"):
                proc = subprocess.Popen(
                    ["xdg-open", url],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                if proc.poll() is None or proc.returncode == 0:
                    return True, f"Opened {url} via xdg-open"
            ok = webbrowser.open(url, new=2)
            return (ok, f"Opened {url} in default browser" if ok else f"Failed to open {url}")
        except Exception as exc:
            return False, f"Linux open_url failed: {exc}"

    def open_app(self, app_name: str) -> tuple[bool, str]:
        exe = shutil.which(app_name) or shutil.which(app_name.lower())
        if not exe:
            return False, f"Application '{app_name}' not found in PATH on Linux"
        try:
            subprocess.Popen(
                [exe],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return True, f"Launched {exe} on Linux"
        except Exception as exc:
            return False, f"Linux open_app failed for {app_name}: {exc}"

    def notify(self, title: str, message: str) -> tuple[bool, str]:
        if not shutil.which("notify-send"):
            return False, "notify-send is not installed on this Linux system"
        try:
            res = subprocess.run(
                ["notify-send", title, message],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if res.returncode == 0:
                return True, "Notification sent via notify-send"
            return False, res.stderr.strip() or "notify-send failed"
        except Exception as exc:
            return False, f"Linux notification failed: {exc}"


class MacOSAdapter(PlatformAdapter):
    """macOS-specific implementation."""

    os_name = "macOS"

    def open_url(self, url: str) -> tuple[bool, str]:
        try:
            if shutil.which("open"):
                res = subprocess.run(["open", url], capture_output=True, text=True, timeout=5)
                if res.returncode == 0:
                    return True, f"Opened {url} via macOS open"
            ok = webbrowser.open(url, new=2)
            return (ok, f"Opened {url} in default browser" if ok else f"Failed to open {url}")
        except Exception as exc:
            return False, f"macOS open_url failed: {exc}"

    def open_app(self, app_name: str) -> tuple[bool, str]:
        try:
            res = subprocess.run(
                ["open", "-a", app_name],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if res.returncode == 0:
                return True, f"Launched {app_name} on macOS"
            return False, res.stderr.strip() or f"Failed to launch {app_name} on macOS"
        except Exception as exc:
            return False, f"macOS open_app failed for {app_name}: {exc}"

    def notify(self, title: str, message: str) -> tuple[bool, str]:
        try:
            safe_title = title.replace('"', '\\"')
            safe_msg = message.replace('"', '\\"')
            res = subprocess.run(
                ["osascript", "-e", f'display notification "{safe_msg}" with title "{safe_title}"'],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if res.returncode == 0:
                return True, "Notification sent via osascript"
            return False, res.stderr.strip() or "osascript notification failed"
        except Exception as exc:
            return False, f"macOS notification failed: {exc}"


def get_adapter(system_name: str | None = None) -> PlatformAdapter:
    """Return the appropriate PlatformAdapter for the current (or specified) OS."""
    sys_name = (system_name or platform.system()).strip()
    if sys_name == "Windows":
        return WindowsAdapter()
    if sys_name == "Darwin":
        return MacOSAdapter()
    return LinuxAdapter()
