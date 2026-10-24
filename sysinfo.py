"""Live Mac vitals (CPU, RAM, disk, network, uptime) for the dashboard. macOS tools, stdlib only.

A background thread samples every ~2 s and keeps the last values in `latest`; a failed sample keeps the old value.
"""
import ctypes
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

latest = {"cpu": None, "ram": None, "disk": None, "net_down": None, "net_up": None, "uptime": None, "load": None}


def sh(*cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout


libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
libc.mach_host_self.restype = ctypes.c_uint32
libc.host_statistics.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]


def cpu_ticks():
    """Cumulative (user, system, idle, nice) CPU ticks from the kernel (HOST_CPU_LOAD_INFO = 3)."""
    buf, n = (ctypes.c_uint32 * 4)(), ctypes.c_uint32(4)
    if libc.host_statistics(libc.mach_host_self(), 3, buf, ctypes.byref(n)):
        raise OSError("host_statistics failed")
    return list(buf)


def cpu_percent(prev, cur):
    d = [c - p for p, c in zip(prev, cur)]
    return round(100 * (d[0] + d[1] + d[3]) / sum(d), 1) if sum(d) else None


def parse_vm_stat(text, total_bytes):
    """Used RAM % like Activity Monitor: active + wired + compressed pages over physical memory."""
    page = int(re.search(r"page size of (\d+) bytes", text).group(1))
    pages = {k.strip(): int(v) for k, v in re.findall(r"^(Pages [\w ]+):\s+(\d+)\.", text, re.M)}
    used = pages["Pages active"] + pages["Pages wired down"] + pages.get("Pages occupied by compressor", 0)
    return round(min(100, used * page / total_bytes * 100), 1)


def parse_netstat(text):
    """Total (bytes in, bytes out) over the en* interfaces. Columns counted from the end: Ibytes is -5, Obytes is -2."""
    rx = tx = 0
    for line in text.splitlines():
        p = line.split()
        if len(p) >= 8 and p[0].startswith("en") and p[2].startswith("<Link#"):
            rx, tx = rx + int(p[-5]), tx + int(p[-2])
    return rx, tx


def parse_boottime(text):
    m = re.search(r"sec = (\d+)", text)
    return int(time.time() - int(m.group(1))) if m else None


def sample_loop():
    total = int(sh("sysctl", "-n", "hw.memsize"))
    prev, ticks = None, cpu_ticks()
    while True:
        try:
            time.sleep(2)  # loop pacing; CPU is the change in kernel ticks since the previous pass
            cur = cpu_ticks()
            latest["cpu"], ticks = cpu_percent(ticks, cur), cur
            latest["ram"] = parse_vm_stat(sh("vm_stat"), total)
            d = shutil.disk_usage(Path.home())
            latest["disk"] = round(d.used / d.total * 100, 1)
            latest["uptime"] = parse_boottime(sh("sysctl", "-n", "kern.boottime"))
            latest["load"] = round(os.getloadavg()[0], 2)
            rx, tx = parse_netstat(sh("netstat", "-inb"))
            now = time.monotonic()
            if prev:
                dt = now - prev[0]
                latest["net_down"], latest["net_up"] = max(0, int((rx - prev[1]) / dt)), max(0, int((tx - prev[2]) / dt))
            prev = (now, rx, tx)
        except Exception:  # a tool missing or odd output: keep the previous values
            pass
