"""The dependency funnel: core needs nothing; storage, llm, voice and agent need only core; sessions need agent
and core; the interfaces need only sessions, core values and wording; only app.py picks implementations."""
import ast
import sys
import unittest
from pathlib import Path

PET = Path(__file__).resolve().parent.parent / "pet"


def imports(path):
    """Modules a file imports, with relative imports resolved inside the pet package."""
    package = path.relative_to(PET.parent).with_suffix("").parts[:-1]
    found = set()
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            found |= {a.name for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            base = list(package[:len(package) - node.level + 1]) if node.level else []
            module = ".".join(base + ([node.module] if node.module else []))
            found |= {module + "." + a.name for a in node.names} if not node.module else {module}
    return found


def layer(module):
    parts = module.split(".")
    if parts[0] != "pet":
        return "outside"
    return parts[1] if len(parts) > 1 else "pet"


class Layers(unittest.TestCase):
    def check(self, files, allowed, outside_ok=True, packages=()):
        """`packages`: from outside the standard library, all that may be imported unless `outside_ok`."""
        for f in files:
            for m in imports(f):
                kind = layer(m)
                if kind == "outside":
                    if not outside_ok and m.split(".")[0] not in {*sys.stdlib_module_names, *packages}:
                        self.fail(f"{f.name} imports {m}")
                    continue
                self.assertIn(kind, allowed, f"{f.relative_to(PET)} imports {m}")

    def test_core_needs_nothing_else(self):
        self.check(PET.glob("core/*.py"), {"core"}, outside_ok=False)

    def test_implementations_need_only_core(self):
        for layer in ("storage", "llm", "voice"):
            self.check(PET.glob(f"{layer}/*.py"), {"core", layer})

    def test_agent_needs_only_core(self):
        """Prompts and what a model is asked for, over the core's model ports: any backend can answer them."""
        self.check(PET.glob("agent/*.py"), {"core", "agent"}, outside_ok=False)

    def test_sessions_know_no_interface(self):
        """The flow of each feature, written once for every interface: no wording, no screens, no storage or models."""
        self.check(PET.rglob("sessions/**/*.py"), {"core", "agent", "sessions"}, outside_ok=False)

    def test_interfaces_go_through_the_sessions(self):
        """An interface shows and reads input; it never picks an implementation or calls a service itself."""
        window = ("webview", "objc", "AppKit", "Foundation", "PyObjCTools", "System", "Microsoft")
        for ui, packages in (("cli", ()), ("desktop", window)):
            self.check(PET.rglob(f"{ui}/**/*.py"), {"core", "sessions", "texts", "wording", ui},
                       outside_ok=False, packages=packages)

    def test_interfaces_get_only_sessions(self):
        """app.py hands an interface the sessions (sessions/factory.py), never the records or models: otherwise
        each interface would read, log and ask through them, writing that flow again."""
        stores = {"Records", "Models", "Library", "Progress", "SettingsStore", "TurnLog", "Statistics"}
        for ui in ("cli", "desktop"):
            for f in PET.rglob(f"{ui}/**/*.py"):
                for node in ast.walk(ast.parse(f.read_text())):
                    if isinstance(node, ast.ImportFrom) and (names := stores & {a.name for a in node.names}):
                        self.fail(f"{f.relative_to(PET)} imports {', '.join(sorted(names))}")

    def test_interfaces_leave_records_and_models_to_the_sessions(self):
        """Nor do they reach the records or models through anything else."""
        reached = {"records": {"library", "progress", "settings", "turns", "stats"},
                   "models": {"ask", "chat", "transcribe", "ensure"}}
        for ui in ("cli", "desktop"):
            for f in PET.rglob(f"{ui}/**/*.py"):
                for node in ast.walk(ast.parse(f.read_text())):
                    if not isinstance(node, ast.Attribute):
                        continue
                    owner = node.value.attr if isinstance(node.value, ast.Attribute) else getattr(node.value, "id", "")
                    if node.attr in reached.get(owner, ()):
                        self.fail(f"{f.relative_to(PET)}:{node.lineno} uses {owner}.{node.attr}; ask a session")

    def test_sessions_get_only_the_records_they_use(self):
        """The whole of Records is taken apart in one place: `of` and the factory; everything else names its parts."""
        for f in [*PET.rglob("sessions/**/*.py"), PET / "core/agenda.py"]:
            for node in ast.walk(ast.parse(f.read_text())):
                if not isinstance(node, ast.FunctionDef) or node.name == "of" or f.name == "factory.py":
                    continue
                for a in node.args.args:
                    named = a.arg == "records" or getattr(a.annotation, "id", "") == "Records"
                    self.assertFalse(named, f"{f.relative_to(PET)}:{node.lineno} {node.name} takes all the records")

    def test_the_chat_screen_asks_the_chat_only_through_its_methods(self):
        """Its state comes as a ChatView, the same for every interface."""
        from pet.sessions.chat import Chatting
        for name in ("cli/chat.py", "desktop/chat.py"):
            for node in ast.walk(ast.parse((PET / name).read_text())):
                if isinstance(node, ast.Attribute) and (getattr(node.value, "id", "") == "s" or (
                        isinstance(node.value, ast.Attribute) and node.value.attr == "session")):
                    self.assertTrue(callable(getattr(Chatting, node.attr, None)), f"{name}:{node.lineno} {node.attr}")

    def test_the_drill_screens_ask_a_round_only_through_its_methods(self):
        """What to show comes from Round.present and Round.view; an exercise is never reached past its round."""
        from pet.sessions.rounds import Round
        for name in ("cli/exercises.py", "cli/drill.py", "cli/practice.py", "desktop/drill.py"):
            tree = ast.parse((PET / name).read_text())
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    self.assertNotIn("exercises", (node.module or "").split(".")[1:], f"{name}:{node.lineno}")
                if isinstance(node, ast.Attribute) and (getattr(node.value, "id", "") == "r" or (
                        isinstance(node.value, ast.Attribute) and node.value.attr == "round")):
                    self.assertTrue(callable(getattr(Round, node.attr, None)), f"{name}:{node.lineno} {node.attr}")

    def test_each_part_of_progress_is_used_where_it_is_given(self):
        """Progress is three ports in one store: the agenda reads the queue, practice the answers, the stats page
        the memories. Calls on `progress` and `memories` stay within the part each file is given."""
        from pet.core import ports

        def methods(port):
            return {n for n in vars(port) if not n.startswith("_")}
        queue, answers, memories = methods(ports.Queue), methods(ports.Answers), methods(ports.Memories)
        self.assertEqual(queue | answers | memories, {n for n in dir(ports.Progress) if not n.startswith("_")})
        self.assertFalse(queue & answers or queue & memories or answers & memories)
        files = [PET / "core/agenda.py", *(p for p in (PET / "sessions").rglob("*.py") if p.name != "factory.py")]
        for path in files:
            allowed = {"progress": queue if path.name == "agenda.py" else answers, "memories": memories}
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Call) and isinstance(f := node.func, ast.Attribute):
                    receiver = f.value.attr if isinstance(f.value, ast.Attribute) else getattr(f.value, "id", "")
                    if receiver in allowed:
                        self.assertIn(f.attr, allowed[receiver], f"{path.relative_to(PET)}:{node.lineno}")

    def test_the_environment_and_the_time_have_one_home_each(self):
        homes = {"environ": "config.py", "getenv": "config.py", "now": "core/clock.py", "today": "core/clock.py"}
        for f in PET.rglob("*.py"):
            for node in ast.walk(ast.parse(f.read_text())):
                if not isinstance(node, ast.Attribute) or node.attr not in homes:
                    continue
                owner = node.value.attr if isinstance(node.value, ast.Attribute) else getattr(node.value, "id", "")
                if owner in ("os", "dt", "datetime", "date"):
                    self.assertEqual(str(f.relative_to(PET).as_posix()), homes[node.attr],
                                     f"{f.relative_to(PET)}:{node.lineno} uses {owner}.{node.attr}")

    def test_which_system_it_is_is_asked_in_few_places(self):
        """Each picks a whole implementation; everything else is handed the one picked and asks nothing."""
        asking = {"app.py", "installed.py", "core/process.py", "cli/console.py", "desktop/shell.py", "desktop/login.py"}
        found = {f.relative_to(PET).as_posix() for f in PET.rglob("*.py") for node in ast.walk(ast.parse(f.read_text()))
                 if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                 and (node.value.id, node.attr) in {("sys", "platform"), ("os", "name"), ("platform", "system")}}
        self.assertEqual(found, asking)

    def test_wording_needs_no_interface(self):
        self.check([PET / "texts.py"], set())
        self.check([PET / "wording.py"], {"core", "sessions", "texts"}, outside_ok=False)

    def test_features_reach_data_only_through_the_store(self):
        """No feature runs SQL itself: it calls a named Store method."""
        features = [f for f in PET.rglob("*.py") if "storage" not in f.parts]
        for f in features:
            for node in ast.walk(ast.parse(f.read_text())):
                if isinstance(node, ast.Attribute) and node.attr in ("db", "execute", "executescript"):
                    self.fail(f"{f.relative_to(PET)}:{node.lineno} uses .{node.attr}")


class Scripts(unittest.TestCase):
    """Scripts outside the package still find what they use in it."""

    def test_their_imports_from_pet_exist(self):
        import importlib.util
        root = PET.parent
        for path in [*(root / "scripts").rglob("*.py"), *(root / "packaging").rglob("*.py")]:
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] == "pet":
                    module = importlib.import_module(node.module)
                    for alias in node.names:
                        self.assertTrue(hasattr(module, alias.name) or importlib.util.find_spec(
                            f"{node.module}.{alias.name}"), f"{path.relative_to(root)}: {node.module}.{alias.name}")

if __name__ == "__main__":
    unittest.main()
