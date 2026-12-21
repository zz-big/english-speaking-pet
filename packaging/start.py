"""Where the packaged app begins: Taotao opens the window, taotao-cli is the terminal's taotao."""
import os
import subprocess
import sys
import traceback
from pathlib import Path

from pet.app import main
from pet.config import CODE, HOME, LOGS


def alert(text):
    if sys.platform == "win32":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "Taotao", 0x30)
    else:
        subprocess.run(["osascript", "-e", "on run a", "-e", 'display alert "Taotao" message (item 1 of a)',
                        "-e", "end run", text], capture_output=True)


os.environ["PATH"] = os.pathsep.join([str(CODE / "llama"), str(CODE / "bin"), os.environ.get("PATH", "")])
if Path(sys.executable).stem != "Taotao":
    main()
else:
    sys.argv[1:] = ["--app"]
    (HOME / LOGS).mkdir(parents=True, exist_ok=True)
    sys.stdout = sys.stderr = open(HOME / LOGS / "app.log", "w", encoding="utf-8", buffering=1)
    try:
        main()
    except SystemExit as e:
        if isinstance(e.code, str):  # why it cannot open, which a window's app has no terminal to say in
            print(e.code)
            alert(e.code)
        raise SystemExit(1 if isinstance(e.code, str) else e.code) from None
    except Exception as e:
        traceback.print_exc()
        alert(f"{type(e).__name__}: {e}\n\n{HOME / LOGS / 'app.log'}")
        raise SystemExit(1) from None
