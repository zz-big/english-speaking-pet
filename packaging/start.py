"""Where the packaged app begins: Taotao opens the window, talk is the terminal's command."""
import os
import sys
from pathlib import Path

from pet.app import main
from pet.config import CODE, HOME

os.environ["PATH"] = os.pathsep.join([str(CODE / "llama"), str(CODE / "bin"), os.environ.get("PATH", "")])
if Path(sys.executable).stem == "Taotao":
    sys.argv[1:] = ["--app"]
    (HOME / "logs").mkdir(parents=True, exist_ok=True)
    sys.stdout = sys.stderr = open(HOME / "logs" / "app.log", "w", encoding="utf-8", buffering=1)
main()
