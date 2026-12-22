from . import macos
from .shell import Shell
from .tray import Tray


class MacShell(Shell):
    can_hide = can_dock = True
    tray = None  # a model may be told of before the window is begun

    def begin(self, chosen):
        macos.take_first_click()
        self.tray = Tray(self.page, self.send, chosen.pet_hidden, chosen.in_dock)
        self.hidden = self.tray.hidden

    def settle(self, terminated):
        self.tray.on_main(self._settle, terminated)

    def _settle(self, terminated):
        self.tray.start(self.window)
        macos.before_terminating(terminated)
        macos.watch_front(self.window.native, lambda front: self.send({"front": front}))
        self._mouse = macos.watch_mouse(self.window.native, lambda over: self.send({"over": over}))  # kept alive

    def hear(self, message):
        if self.tray:
            self.tray.hear(message)

    def room(self):
        return macos.dock_room()

    def hide(self):
        self.tray.on_main(self.tray.hide, True)

    def dock(self, on):
        self.tray.on_main(self.tray.dock, on)
