"""The dependency funnel: core needs nothing; services need core; sessions need services and core; the
interfaces need only sessions, core values and wording; only app.py picks adapters."""
import ast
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
    def check(self, files, allowed, outside_ok=True):
        for f in files:
            for m in imports(f):
                kind = layer(m)
                if kind == "outside":
                    if not outside_ok and m.split(".")[0] in ("fsrs", "numpy"):
                        self.fail(f"{f.name} imports {m}")
                    continue
                self.assertIn(kind, allowed, f"{f.relative_to(PET)} imports {m}")

    def test_core_needs_nothing_else(self):
        self.check(PET.glob("core/*.py"), {"core"}, outside_ok=False)

    def test_adapters_need_only_core(self):
        self.check(PET.glob("adapters/*.py"), {"core", "adapters"})

    def test_services_need_only_core(self):
        self.check(PET.glob("services/*.py"), {"core", "services"}, outside_ok=False)

    def test_sessions_know_no_interface(self):
        """The flow of each feature, written once for every interface: no wording, no screens, no adapters."""
        self.check(PET.rglob("sessions/**/*.py"), {"core", "services", "sessions"}, outside_ok=False)

    def test_interfaces_go_through_the_sessions(self):
        """An interface shows and reads input; it never picks an implementation or calls a service itself."""
        for ui in ("cli", "mac"):
            self.check(PET.rglob(f"{ui}/**/*.py"), {"core", "sessions", "texts", ui}, outside_ok=False)

    def test_interfaces_get_only_sessions(self):
        """app.py hands an interface the sessions (sessions/factory.py), never the records or models: otherwise
        each interface would read, log and ask through them, writing that flow again."""
        stores = {"Records", "Models", "Library", "Progress", "SettingsStore", "TalkLog", "Statistics"}
        for ui in ("cli", "mac"):
            for f in PET.rglob(f"{ui}/**/*.py"):
                for node in ast.walk(ast.parse(f.read_text())):
                    if isinstance(node, ast.ImportFrom) and (names := stores & {a.name for a in node.names}):
                        self.fail(f"{f.relative_to(PET)} imports {', '.join(sorted(names))}")

    def test_interfaces_leave_records_and_models_to_the_sessions(self):
        """Nor do they reach the records or models through anything else."""
        reached = {"records": {"library", "progress", "settings", "talk", "stats"},
                   "models": {"ask", "chat", "transcribe", "ensure"}}
        for ui in ("cli", "mac"):
            for f in PET.rglob(f"{ui}/**/*.py"):
                for node in ast.walk(ast.parse(f.read_text())):
                    if not isinstance(node, ast.Attribute):
                        continue
                    owner = node.value.attr if isinstance(node.value, ast.Attribute) else getattr(node.value, "id", "")
                    if node.attr in reached.get(owner, ()):
                        self.fail(f"{f.relative_to(PET)}:{node.lineno} uses {owner}.{node.attr}; ask a session")

    def test_wording_needs_nothing(self):
        self.check([PET / "texts.py"], set())

    def test_features_reach_data_only_through_the_store(self):
        """No feature runs SQL itself: it calls a named Store method."""
        features = [f for f in PET.rglob("*.py") if "adapters" not in f.parts]
        for f in features:
            for node in ast.walk(ast.parse(f.read_text())):
                if isinstance(node, ast.Attribute) and node.attr in ("db", "execute", "executescript"):
                    self.fail(f"{f.relative_to(PET)}:{node.lineno} uses .{node.attr}")


if __name__ == "__main__":
    unittest.main()


class Scripts(unittest.TestCase):
    """Scripts outside the package (scripts/) still find what they use in it."""

    def test_their_imports_from_pet_exist(self):
        import importlib.util
        root = PET.parent
        for path in (root / "scripts").rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] == "pet":
                    module = importlib.import_module(node.module)
                    for alias in node.names:
                        self.assertTrue(hasattr(module, alias.name) or importlib.util.find_spec(
                            f"{node.module}.{alias.name}"), f"{path.relative_to(root)}: {node.module}.{alias.name}")
