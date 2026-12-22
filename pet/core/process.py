import contextlib
import errno
import os
import platform
import subprocess
import sys
import time

# For a program the app starts and stops itself. Its own session or process group: Ctrl+C in the terminal must not
# reach it. On Windows it opens no console window of its own beside the app.
DETACHED = {"start_new_session": True, "creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)}

# The program's input is a pipe only the app holds: closed, by the app or by the app's end however it comes, killed
# too, it ends the program. The shell becomes the program, so the process is the program itself.
WITH_US = """exec 3<&0
(read -r _ <&3
case $(ps -o command= -p $$ || cat /proc/$$/cmdline) in *"$1"*) kill $$;; esac) >/dev/null 2>&1 &
exec "$@" </dev/null 3<&-"""


def ending_with_us(command):
    """`command`, to be started with a pipe as its input, ends when the app does. Windows has the job app.py sets up
    instead."""
    return command if sys.platform == "win32" else ["/bin/sh", "-c", WITH_US, "sh", *command]


def machine_info():
    cpu = platform.processor() or platform.machine()
    ram = None
    drivers = []
    try:
        if sys.platform == "win32":
            import ctypes
            import winreg

            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                cpu = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()

            class Memory(ctypes.Structure):
                _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32),
                            ("total", ctypes.c_uint64), ("remaining", ctypes.c_uint64 * 6)]

            memory = Memory()
            memory.length = ctypes.sizeof(memory)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
                ram = memory.total
            adapters = r"SYSTEM\CurrentControlSet\Control\Class\{4d36e968-e325-11ce-bfc1-08002be10318}"
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, adapters) as key:
                for index in range(winreg.QueryInfoKey(key)[0]):
                    with contextlib.suppress(OSError), winreg.OpenKey(key, winreg.EnumKey(key, index)) as adapter:
                        drivers.append([winreg.QueryValueEx(adapter, name)[0]
                                        for name in ("DriverDesc", "DriverVersion")])
        elif sys.platform == "darwin":
            cpu = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], timeout=3,
                                          text=True, **DETACHED).strip()
            ram = int(subprocess.check_output(["sysctl", "-n", "hw.memsize"], timeout=3, **DETACHED))
        else:
            with open("/proc/cpuinfo", encoding="utf-8") as file:
                cpu = next((line.split(":", 1)[1].strip() for line in file if line.startswith("model name")), cpu)
            ram = os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
    except (OSError, ValueError, AttributeError, subprocess.SubprocessError):
        pass
    return [platform.release(), platform.version(), cpu, os.cpu_count(), ram, sorted(drivers)]


@contextlib.contextmanager
def calibration_lock(path, cancelled, timeout):
    with path.open("a+b") as file:
        if not file.tell():
            file.write(b"\0")
            file.flush()
        if sys.platform == "win32":
            import msvcrt

            def acquire():
                file.seek(0)
                msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            def acquire():
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)

        end = time.monotonic() + timeout
        while not cancelled() and time.monotonic() < end:
            try:
                acquire()
            except OSError as error:
                if error.errno not in (errno.EAGAIN, errno.EACCES, errno.EDEADLK):
                    raise
                time.sleep(0.2)
            else:
                yield True
                return
        yield False
