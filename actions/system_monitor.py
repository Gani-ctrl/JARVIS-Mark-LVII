"""
System Monitor — background metric checks with real-telemetry alerts.
Zero subprocess calls on all platforms — uses ctypes/pynvml/psutil/wmi only.
Never fabricates telemetry values or closes applications automatically.
"""
import ctypes
import platform
import time

import psutil

_OS = platform.system()  # "Windows" | "Darwin" | "Linux"

DEFAULT_THRESHOLDS = {
    "cpu":  90.0,
    "ram":  90.0,
    "temp": 85.0,
    "gpu":  95.0,
}

_COOLDOWN   = 300
_CPU_STREAK = 3
_RAM_STREAK = 3

# ── NVML DLL cache (Windows: nvml.dll, Linux: libnvidia-ml.so.1) ─────────────
_nvml_lib: object = None
_nvml_ok:  object = None   # None=untested  True=works  False=unavailable


def _init_nvml():
    global _nvml_lib, _nvml_ok
    if _nvml_ok is False:
        return None
    if _nvml_lib is not None:
        return _nvml_lib
    try:
        if _OS == "Windows":
            candidates = ("nvml", r"C:\Windows\System32\nvml.dll")
            _load = ctypes.WinDLL
        else:
            candidates = ("libnvidia-ml.so.1", "libnvidia-ml.so", "libnvidia-ml.dylib")
            _load = ctypes.CDLL
        for name in candidates:
            try:
                lib = _load(name)
                lib.nvmlInit_v2()
                _nvml_lib = lib
                _nvml_ok = True
                return lib
            except Exception:
                continue
    except Exception:
        pass
    _nvml_ok = False
    return None


def _nvml_gpu() -> float:
    """GPU utilisation via NVML — zero subprocess on all platforms."""
    global _nvml_ok
    lib = _init_nvml()
    if lib is None:
        return -1.0
    try:
        class _Util(ctypes.Structure):
            _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]

        dev = ctypes.c_void_p()
        lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(dev))
        u = _Util()
        lib.nvmlDeviceGetUtilizationRates(dev, ctypes.byref(u))
        return float(u.gpu)
    except Exception:
        _nvml_ok = False
        return -1.0


def _nvml_gpu_temp() -> float:
    """GPU temperature in Celsius via NVML when supported."""
    lib = _init_nvml()
    if lib is None:
        return -1.0
    try:
        dev = ctypes.c_void_p()
        lib.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(dev))
        temp = ctypes.c_uint()
        lib.nvmlDeviceGetTemperature(dev, 0, ctypes.byref(temp))
        val = float(temp.value)
        return val if 0.0 < val < 130.0 else -1.0
    except Exception:
        return -1.0


def _wmi_windows_gpu() -> float:
    """Read real Windows GPU engine counter via WMI when NVML is unavailable (AMD/Intel/iGPU)."""
    if _OS != "Windows":
        return -1.0
    try:
        import wmi  # type: ignore
        c = wmi.WMI(namespace="root\\cimv2")
        engines = c.Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine()
        if not engines:
            return -1.0
        total = 0.0
        for row in engines:
            try:
                val = float(getattr(row, "UtilizationPercentage", 0) or 0)
                if val > total:
                    total = val
            except Exception:
                continue
        return min(100.0, total)
    except Exception:
        return -1.0


def _get_gpu_usage() -> float:
    try:
        import pynvml  # type: ignore
        pynvml.nvmlInit()
        h = pynvml.nvmlDeviceGetHandleByIndex(0)
        return float(pynvml.nvmlDeviceGetUtilizationRates(h).gpu)
    except Exception:
        pass

    nv = _nvml_gpu()
    if nv >= 0:
        return nv

    return _wmi_windows_gpu()


def _get_cpu_temp() -> float:
    try:
        temps = psutil.sensors_temperatures()
        for name in ["coretemp", "k10temp", "cpu_thermal", "acpitz",
                     "cpu-thermal", "zenpower", "it8688"]:
            if name in temps and temps[name]:
                return float(temps[name][0].current)
        for entries in temps.values():
            if entries:
                return float(entries[0].current)
    except Exception:
        pass

    if _OS == "Windows":
        try:
            import wmi  # type: ignore
            w = wmi.WMI(namespace="root/wmi")
            tz = w.MSAcpi_ThermalZoneTemperature()
            if tz:
                c_val = (tz[0].CurrentTemperature / 10.0) - 273.15
                if 5.0 < c_val < 125.0:
                    return float(c_val)
        except Exception:
            pass
        try:
            import wmi  # type: ignore
            c = wmi.WMI(namespace="root\\cimv2")
            tz2 = c.Win32_PerfFormattedData_Counters_ThermalZoneInformation()
            for row in tz2:
                k_val = getattr(row, "HighPrecisionTemperature", None) or getattr(row, "Temperature", None)
                if k_val:
                    v = float(k_val)
                    c_val = (v / 10.0 - 273.15) if v > 2000 else (v - 273.15)
                    if 5.0 < c_val < 125.0:
                        return float(c_val)
        except Exception:
            pass

    gtemp = _nvml_gpu_temp()
    if gtemp > 0:
        return gtemp

    return -1.0


def get_top_memory_processes(limit: int = 5) -> list[dict]:
    """Return actual top memory-consuming processes on this machine."""
    procs: list[dict] = []
    for p in psutil.process_iter(["pid", "name", "memory_info", "memory_percent"]):
        try:
            info = p.info
            mi = info.get("memory_info")
            rss_mb = round((mi.rss / (1024 ** 2)), 1) if mi else 0.0
            procs.append({
                "pid": info.get("pid"),
                "name": str(info.get("name") or "unknown"),
                "memory_mb": rss_mb,
                "memory_percent": round(float(info.get("memory_percent") or 0.0), 1),
            })
        except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
            continue
    procs.sort(key=lambda r: r["memory_mb"], reverse=True)
    return procs[: max(1, limit)]


def get_system_status() -> dict:
    """Real measured snapshot of current system metrics for the system_status tool."""
    cpu = psutil.cpu_percent(interval=0.25)
    ram = psutil.virtual_memory()
    temp = _get_cpu_temp()
    gpu = _get_gpu_usage()

    try:
        from pathlib import Path
        disk = psutil.disk_usage(str(Path.home().anchor or "/"))
        disk_pct = round(disk.percent, 1)
    except Exception:
        disk_pct = None

    net_io = psutil.net_io_counters()
    boot_time = psutil.boot_time()
    uptime_secs = max(0.0, time.time() - boot_time)
    uptime_h = int(uptime_secs // 3600)
    uptime_m = int((uptime_secs % 3600) // 60)

    return {
        "cpu_percent": round(cpu, 1),
        "ram_percent": round(ram.percent, 1),
        "ram_used_gb": round(ram.used / 1024 ** 3, 2),
        "ram_available_gb": round(ram.available / 1024 ** 3, 2),
        "ram_total_gb": round(ram.total / 1024 ** 3, 2),
        "disk_percent": disk_pct,
        "cpu_temp_c": round(temp, 1) if temp > 0 else None,
        "gpu_percent": round(gpu, 1) if gpu >= 0 else None,
        "net_bytes_sent": int(net_io.bytes_sent) if net_io else None,
        "net_bytes_recv": int(net_io.bytes_recv) if net_io else None,
        "uptime": f"{uptime_h}h {uptime_m}m",
        "process_count": len(psutil.pids()),
        "top_memory_processes": get_top_memory_processes(5),
    }


class SystemMonitor:
    """
    Stateful monitor — cooldown & sustained-streak state persists across reconnections.
    Call check() periodically; returns a verified [SYSTEM_ALERT] string or None.
    Never triggers on a single transient sample and never closes any app automatically.
    """

    def __init__(self, thresholds: dict | None = None):
        self.thresholds = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
        self._last_alert: dict[str, float] = {}
        self._cpu_streak = 0
        self._ram_streak = 0

    def _can_alert(self, key: str) -> bool:
        return (time.monotonic() - self._last_alert.get(key, 0)) > _COOLDOWN

    def _record(self, key: str):
        self._last_alert[key] = time.monotonic()

    def check(self) -> str | None:
        try:
            cpu = psutil.cpu_percent(interval=None)
            ram_info = psutil.virtual_memory()
            ram = float(ram_info.percent)
            temp = _get_cpu_temp()
            gpu = _get_gpu_usage()
        except Exception:
            return None

        alerts: list[str] = []

        if cpu >= self.thresholds["cpu"]:
            self._cpu_streak += 1
            if self._cpu_streak >= _CPU_STREAK and self._can_alert("cpu"):
                alerts.append(
                    f"[SYSTEM_ALERT] Measured CPU usage is {cpu:.1f}% across {_CPU_STREAK} consecutive checks. "
                    "Inform the user in their language with this exact percentage and offer to review heavy processes "
                    "before taking any action."
                )
                self._record("cpu")
                self._cpu_streak = 0
        else:
            self._cpu_streak = 0

        if ram >= self.thresholds["ram"]:
            self._ram_streak += 1
            if self._ram_streak >= _RAM_STREAK and self._can_alert("ram"):
                used_gb = ram_info.used / (1024 ** 3)
                tot_gb = ram_info.total / (1024 ** 3)
                avail_gb = ram_info.available / (1024 ** 3)
                top = get_top_memory_processes(3)
                top_str = ", ".join(f"{p['name']} ({p['memory_mb']:.0f} MB)" for p in top) if top else "unavailable"
                alerts.append(
                    f"[SYSTEM_ALERT] Verified RAM usage is {ram:.1f}% "
                    f"({used_gb:.1f} GB / {tot_gb:.1f} GB used, {avail_gb:.1f} GB free; "
                    f"top consumers: {top_str}). "
                    "State the exact measured RAM percentage and offer to review memory-heavy applications; "
                    "NEVER close any program without explicit user permission."
                )
                self._record("ram")
                self._ram_streak = 0
        else:
            self._ram_streak = 0

        if temp > 0 and temp >= self.thresholds["temp"] and self._can_alert("temp"):
            alerts.append(
                f"[SYSTEM_ALERT] Measured temperature is {temp:.1f}°C (above {self.thresholds['temp']:.0f}°C threshold). "
                "Warn the user in their language with the measured reading."
            )
            self._record("temp")

        if gpu >= 0 and gpu >= self.thresholds["gpu"] and self._can_alert("gpu"):
            alerts.append(
                f"[SYSTEM_ALERT] Measured GPU load is {gpu:.1f}%. "
                "Briefly inform the user in their language."
            )
            self._record("gpu")

        return " ".join(alerts) if alerts else None
