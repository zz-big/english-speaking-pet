import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from pet.config import Model
from pet.core.clock import FixedClock
from pet.core.ports import ModelError
from pet.core.rules import Backend, ModelKind
from pet.llm.hardware import Device, Hardware, devices
from pet.llm.models import ServerModels


class Acceleration(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.clock = FixedClock(dt.datetime(2026, 12, 22, tzinfo=dt.timezone.utc))
        self.path = self.root / "hardware.json"
        self.cuda = self.root / "cuda.exe"
        self.hw = Hardware(self.path, self.cuda, self.clock)
        self.models = self.enterContext(ServerModels({ModelKind.LLM: Model(file=self.root / "m")}, self.root,
                                                     hardware=self.hw))
        self.enterContext(patch("pet.llm.hardware.shutil.which", return_value="server"))
        self.gpu = Device(Backend.VULKAN, "server", "Vulkan1", "NVIDIA", 8192)
        self.probe = self.enterContext(patch("pet.llm.hardware.devices", return_value=[self.gpu]))

    def test_devices_and_integrated_graphics(self):
        output = ("Available devices:\n  Vulkan0: Intel (16384 MiB, 8200 MiB free)\n"
                  "  Vulkan1: NVIDIA (8192 MiB, 5000 MiB free)\n  MTL0: Apple M1 (8192 MiB, 4000 MiB free)\n"
                  "  BLAS: Accelerate (0 MiB, 0 MiB free)")
        with patch("pet.llm.hardware.subprocess.run", return_value=Mock(returncode=0, stdout=output)):
            self.probe.return_value = list(devices("server"))
        self.hw.scan(self.models.specs)
        self.assertEqual(self.hw.available[Backend.VULKAN], self.gpu)
        self.assertEqual(self.hw.available[Backend.METAL], Device(Backend.METAL, "server", "MTL0", "Apple M1", 8192))

    def test_retest_keeps_manual_choice_and_auto_reuses_measurement(self):
        list(self.models.configure(Backend.CPU))
        with patch.object(self.models, "_measure", side_effect=[0.5, 1.2]):
            self.assertEqual(list(self.models.configure()), [Backend.VULKAN, Backend.CPU])
        self.assertEqual(next(self.hw.candidates()).backend, Backend.CPU)
        restored = Hardware(self.path, self.cuda, self.clock)
        restored.scan(self.models.specs)
        self.assertEqual(restored.mode, Backend.CPU)
        self.assertEqual(restored.recommended, Backend.VULKAN)
        list(self.models.configure(Backend.AUTO))
        self.assertEqual(next(self.hw.candidates()), self.gpu)
        self.probe.return_value = []
        changed = Hardware(self.path, self.cuda, self.clock)
        changed.scan(self.models.specs)
        self.assertIsNone(changed.recommended)
        self.assertEqual(next(changed.candidates()).backend, Backend.CPU)

    def test_missing_gpu_and_broken_settings(self):
        self.path.write_text("{", encoding="utf-8")
        hw = Hardware(self.path, self.cuda, self.clock)
        self.probe.return_value = []
        hw.scan(self.models.specs)
        self.assertEqual(hw.mode, Backend.AUTO)
        self.assertEqual(next(hw.candidates()).id, "none")

    def test_failed_device_falls_back_to_cpu(self):
        with patch.object(self.models, "_launch", side_effect=[ModelError("failed"), object()]) as launch:
            self.models.ensure()
        self.assertEqual(launch.call_count, 2)
        self.assertEqual(self.hw.selected[ModelKind.LLM].backend, Backend.CPU)

    def test_a_model_changed_while_it_loads_is_not_tried_on_the_next_device(self):
        started = []

        class Slow:
            def __init__(self, *args, **server):
                started.append(args[1])

            def ready(self):
                models._stop(ModelKind.LLM)  # as `use` does first, from the settings page's thread
                raise ModelError("stopped")

            def running(self):
                return True

            def stop(self):
                pass
        models = self.models
        with patch("pet.llm.models.LlamaServer", Slow), self.assertRaises(ModelError):
            models.ensure()
        self.assertEqual(started, [self.root / "m"])

    def test_retest_cannot_interrupt_a_stream(self):
        with patch.object(self.models, "_launch", return_value=Mock(base="http://local")), \
                patch("pet.llm.models.stream", return_value="ab"):
            stream = self.models.chat([], 2)
            self.assertEqual(next(stream), "a")
            with self.assertRaises(ModelError):
                list(self.models.configure())
            self.assertEqual(list(stream), ["b"])

    def test_explicit_device_and_url_are_untouched(self):
        with patch.object(self.models, "_launch", return_value=Mock()) as launch:
            self.models.use(ModelKind.LLM, Model(file=self.root / "file", device="none"))
            self.models.ensure()
            self.models.use(ModelKind.LLM, Model(url="http://localhost/v1"))
            self.models.ensure()
            self.assertEqual(launch.call_count, 1)
            self.probe.assert_not_called()
