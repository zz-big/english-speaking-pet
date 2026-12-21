from . import ui
from ..core.ports import BackupError
from ..sessions.backups import Keeping
from ..texts import Uninstall


def run(keeping: Keeping, installed, forget):
    if installed is None:
        return ui.show(Uninstall.from_source)
    ui.show(Uninstall.ask, *([Uninstall.forget] if forget else []),
            Uninstall.forgotten if forget else Uninstall.kept.format(folder=keeping.folder))
    if ui.line(Uninstall.confirm).strip().lower() != "y":
        return None
    try:
        if not forget:
            keeping.make()
        installed.remove(forget)
    except (BackupError, OSError) as e:
        return ui.bad(Uninstall.failed.format(error=e))
    return ui.show(Uninstall.done)
