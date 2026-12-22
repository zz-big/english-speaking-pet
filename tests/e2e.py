"""Full run with the real models; the Mac voice plays the learner through a fake microphone.

Silent, uses a temporary database. Run: uv run python tests/e2e.py
"""
import subprocess
import sys
import tempfile
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pet.cli import ui  # noqa: E402
from pet.voice.audio import Recording, quality  # noqa: E402
from pet.voice.say import SayVoice  # noqa: E402
from pet.llm.models import ServerModels  # noqa: E402
from pet.storage.store import Database  # noqa: E402
from pet.cli.chat import Chat  # noqa: E402
from pet.config import Config  # noqa: E402
from pet.core.model import Answer, OwnEntry  # noqa: E402
from pet.core.rules import DONE, ModelKind, Skill, Step  # noqa: E402
from pet.cli.drill import Drill  # noqa: E402
from pet.cli.ear import Ear  # noqa: E402
from pet.voice import ear as voice_ear  # noqa: E402
from pet.sessions.factory import Sessions  # noqa: E402

config = Config.from_env()


class Played:
    """Plays a file as the microphone, and has no way to the real one."""
    path = None
    quality = staticmethod(quality)

    def start(self):
        return Recording(["-re", "-i", str(self.path)])


mic = Played()


def speak(text):
    return ("speak", text)


def script(tmp, steps):
    """Keys and typed lines in order; speak() presses Enter, plays a sentence, presses Enter."""
    steps, pending = iter(steps), []

    def fake(prompt="", timeout=None, echo=True, margin=True):
        if timeout is not None and not pending:  # nothing is being said: the time is up
            return None
        prompt = (ui.indent(prompt) + " " if margin else prompt) if prompt else ""
        if pending:
            seconds = pending.pop()
            time.sleep(seconds)
            print(f"{prompt}<{seconds:.1f}s of audio>")
            return "enter"
        step = next(steps)
        if isinstance(step, tuple):
            path = Path(tmp) / "mic.wav"
            subprocess.run(["say", "-v", "Samantha", "-o", path, "--data-format=LEI16@16000", step[1]], check=True)
            with wave.open(str(path)) as w:
                pending.append(w.getnframes() / w.getframerate() + 0.3)
            mic.path = path
            step = "enter"
        print(f"{prompt}<{step}>")
        return step
    ui.key = ui.line = fake


with tempfile.TemporaryDirectory() as tmp:
    db = Database(Path(tmp) / "user.db", config.content_db)
    records = db.records()
    records.settings.save(deck="daily", chat_level="beginner", silent=False, new_per_day=0)
    for entry in ("w:coffee", "w:think", "w:weekend"):
        records.progress.set_step(entry, DONE)
        records.progress.log(entry, Answer("fill", skill=Skill.RECALL_EN))
        records.progress.log(entry, Answer("choose", skill=Skill.RECALL_ZH))
    # Only sentences are said, and the dictionary has none: these are the learner's own, learned up to saying.
    own = (("Would you like more coffee?", "你还要咖啡吗？"), ("Don't you think so?", "你不这么认为吗？"),
           ("Have a good weekend!", "周末愉快！"))
    for en, zh in own:
        records.turns.log_correction(en, en, "useful", keep=OwnEntry(en, zh, "chat"))
    for (n,) in db.conn.execute("SELECT id FROM my_entry ORDER BY id"):
        records.progress.set_step(f"m:{n}", Step.SAY)
    with ServerModels({k: config.default(k).model for k in ModelKind}, config.logs) as models:
        ear, speaker = Ear(voice_ear.Ear(models, mic)), SayVoice(mute=True)
        script(tmp, [
            speak("A cup of tea."), "enter",  # wrong: it comes back after the next two
            speak("I believe."), "enter",
            speak("Have a good weekend!"),
            speak("Would you like more coffee?"), speak("Don't you think so?")])
        Drill(Sessions(records, models), ear, speaker).test()
        script(tmp, [
            speak("I am good. Yesterday I go to the park with my friends."), "r",
            speak("I don't know what you say. Please speak Chinese."),
            speak("He don't like spicy food, so we ordered noodles."), "a",
            speak("My friend enjoys to cook on weekends."),
            "e", "I have two brother.", speak("Please quit."), "enter",
            *["enter", "w", "q"],  # a vote for each correction explained, at most three
            *["esc"] * 3])  # what the chat learned about the learner waits for later
        Chat(Sessions(records, models), ear, speaker).run()
    print([tuple(r) for r in db.conn.execute("SELECT en, zh, gap, note, origin FROM my_entry")],
          [tuple(r) for r in db.conn.execute("SELECT entry_id, grade FROM review WHERE skill = 'say'")],
          records.stats.tech())
