"""House rules for what the learner sees: wording lives in texts.py, layout in screens.py, output in ui.py."""
import ast
import inspect
import re
import string
import unittest
from pathlib import Path

from pet import texts

ROOT = Path(__file__).resolve().parent.parent
PET = ROOT / "pet"
SCRIPTS = ROOT / "scripts"
PACKAGING = ROOT / "packaging"
CHINESE = re.compile(r"[　-〿一-鿿＀-￯]")
OUTPUT = {"ui.py"}  # the only module that writes to the terminal
LAYOUT = {"ui.py", "screens.py"}  # the only modules that style text or arrange screens
STYLES = {"bold", "dim", "green", "red", "blue", "focus", "typed"}


def sources():
    """The app, and the scripts that show screens through its terminal interface."""
    return [*PET.rglob("*.py"), *(p for p in SCRIPTS.rglob("*.py") if "from pet.cli import" in p.read_text())]


def strings(path):
    """String literals of a file, without docstrings and comments."""
    tree = ast.parse(path.read_text())
    docs = {id(n.body[0].value) for n in ast.walk(tree)
            if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body
            and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    return [(n.lineno, n.value) for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]


def fields(template):
    return {name.split(".")[0].split("[")[0] for _, name, _, _ in string.Formatter().parse(template) if name}


def text_aliases(tree):
    """Names a module uses for texts classes: `from .texts import Chat as T` gives {'T': 'Chat'}."""
    aliases = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and node.module.endswith("texts"):
            aliases |= {a.asname or a.name: a.name for a in node.names}
    return aliases


class Layout(unittest.TestCase):
    def test_wording_lives_in_texts(self):
        for path in sources():
            if path.name == "texts.py":
                continue
            for line, value in strings(path):
                where = f"{path.relative_to(ROOT)}:{line}"
                self.assertIsNone(CHINESE.search(value), f"{where} {value!r}; move it to texts.py")

    def test_chinese_only_where_the_learner_reads_it(self):
        """Code, comments, scripts and config are English. Chinese belongs to what the learner reads (texts.py,
        the setup scripts, README.zh-CN.md, the dictionary) and to test data. Docs may be either."""
        names = ("taotao", "taotao.cmd", "setup.cmd", "config.example.toml", "pyproject.toml", "AGENTS.md")
        web = PET / "desktop" / "web"
        page_sources = (path for path in web.rglob("*") if path.suffix in {".html", ".css", ".js"})
        files = [*PET.rglob("*.py"), *page_sources, *SCRIPTS.rglob("*.py"),
                 *PACKAGING.rglob("*.py"),
                 *(ROOT / f for f in names)]
        for path in files:
            if path.name == "texts.py":
                continue
            for n, line in enumerate(path.read_text().splitlines(), 1):
                self.assertIsNone(CHINESE.search(line), f"{path.relative_to(ROOT)}:{n} {line.strip()!r}")

    def test_only_ui_writes_to_the_terminal(self):
        for path in sources():
            if path.name in OUTPUT:
                continue
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) \
                        and node.func.id in ("print", "input"):
                    self.fail(f"{path.relative_to(ROOT)}:{node.lineno} calls {node.func.id}; use ui")
                if isinstance(node, ast.Attribute) and node.attr in ("stdout", "frame", "bar") \
                        and not {"llm", "voice", "desktop"} & set(path.parts):  # pipes and the window, not the terminal
                    self.fail(f"{path.relative_to(ROOT)}:{node.lineno} uses .{node.attr}; use ui.draw")

    def test_only_screens_style_and_arrange(self):
        for path in sources():
            if path.name in LAYOUT:
                continue
            tree = ast.parse(path.read_text())
            for node in ast.walk(tree):
                name = node.id if isinstance(node, ast.Name) else node.attr if isinstance(node, ast.Attribute) else None
                if name in STYLES and isinstance(node.ctx, ast.Load):
                    self.fail(f"{path.relative_to(ROOT)}:{node.lineno} styles text with {name}; build it in screens.py")

    def test_templates_get_exactly_their_fields(self):
        for path in sources():
            tree = ast.parse(path.read_text())
            aliases = text_aliases(tree) | ({c: c for c, _ in inspect.getmembers(texts, inspect.isclass)}
                                            if path.name == "texts.py" else {})
            for node in ast.walk(tree):
                if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "format" and isinstance(node.func.value, ast.Attribute)
                        and isinstance(node.func.value.value, ast.Name) and node.func.value.value.id in aliases):
                    continue
                cls = getattr(texts, aliases[node.func.value.value.id])
                template = getattr(cls, node.func.value.attr)
                where = f"{path.relative_to(ROOT)}:{node.lineno} {cls.__name__}.{node.func.value.attr}"
                self.assertFalse(node.args, f"{where}: pass fields by name")
                self.assertEqual({k.arg for k in node.keywords}, fields(template), where)

    def test_every_text_is_used(self):
        code = "\n".join(p.read_text() for p in [*sources(), *PACKAGING.rglob("*.py")] if p.name != "texts.py")
        for name, cls in inspect.getmembers(texts, inspect.isclass):
            for attr in vars(cls):
                if not attr.startswith("_"):
                    self.assertRegex(code, rf"\.{attr}\b", f"texts.{name}.{attr} is never used")

    def test_texts_have_no_stray_spaces_at_the_margin(self):
        """Indentation is the screen's job; a text that starts with spaces would be indented twice."""
        for name, cls in inspect.getmembers(texts, inspect.isclass):
            for attr, value in vars(cls).items():
                if isinstance(value, str) and not attr.startswith("_"):
                    self.assertFalse(value.startswith(" "), f"texts.{name}.{attr}")


if __name__ == "__main__":
    unittest.main()
