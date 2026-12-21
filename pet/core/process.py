import subprocess

# For a program the app starts and stops itself. Its own session or process group: Ctrl+C in the terminal must not
# reach it. On Windows it opens no console window of its own beside the app.
DETACHED = {"start_new_session": True, "creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)}
