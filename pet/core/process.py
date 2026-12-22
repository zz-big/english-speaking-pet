import subprocess
import sys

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
