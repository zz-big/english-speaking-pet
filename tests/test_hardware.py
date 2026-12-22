import datetime as dt
import json
import os
import tempfile
import threading
import unittest
from array import array
from pathlib import Path
from unittest.mock import Mock, patch

from pet.config import Model
from pet.core.clock import FixedClock
from pet.core.ports import ModelError
from pet.core.rules import Backend, ModelKind
from pet.llm.hardware import CalibrationBusy, Device, Hardware, devices
from pet.llm.models import ServerModels
from pet.llm.tuning import allocation_groups, benchmark, calibrate


class RuntimeFingerprint(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = self.root / "hardware.json"
        self.clock = FixedClock(dt.datetime(2026, 12, 22, tzinfo=dt.timezone.utc))
        runtime = self.root / "llama"
        runtime.mkdir()
        self.server = runtime / "llama-server.exe"
        self.library = runtime / "llama-server-impl.dll"
        self.server.write_bytes(b"server")
        self.library.write_bytes(b"library")
        self.specs = {ModelKind.LLM: Model(file=self.root / "model")}
        self.gpu = Device(Backend.VULKAN, str(self.server), "Vulkan0", "GPU", 8192)
        self.enterContext(patch("pet.llm.hardware.shutil.which", return_value=str(self.server)))
        self.enterContext(patch("pet.llm.hardware.devices", return_value=[self.gpu]))
        self.version = self.enterContext(patch("pet.llm.hardware.server_version", return_value="version 1"))
        self.hw = self.scan()
        self.plan = {"llm": {ModelKind.LLM: self.gpu}}
        self.hw.record(self.plan, [{"seconds": {"llm": 1.0}}], partial=False)

    def scan(self):
        hw = Hardware(self.path, None, self.clock)
        hw.scan(self.specs)
        return hw

    def test_repack_preserves_cache(self):
        for file in (self.server, self.library):
            stamp = file.stat()
            os.utime(file, ns=(stamp.st_atime_ns, stamp.st_mtime_ns + 10_000_000_000))
        restored = self.scan()
        self.assertEqual(restored.signature, self.hw.signature)
        self.assertEqual(restored.plans, self.plan)
        self.assertEqual(restored.trials, self.hw.trials)

    def test_changes_in_runtime_content_invalidate_cache(self):
        for file in (self.server, self.library):
            with self.subTest(file=file.name):
                original = file.read_bytes()
                stamp = file.stat()
                file.write_bytes(original.upper())
                os.utime(file, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
                self.assertFalse(self.scan().plans)
                file.write_bytes(original)

    def test_version_change_invalidates_cache(self):
        self.version.return_value = "version 2"
        self.assertFalse(self.scan().plans)

    def test_matching_legacy_cache_is_upgraded_without_measuring(self):
        data = json.loads(self.path.read_text(encoding="utf-8"))
        data["signature"] = self.hw.legacy_signature
        self.path.write_text(json.dumps(data), encoding="utf-8")
        hw = self.scan()
        measure, progress = Mock(), Mock()
        self.assertTrue(hw.upgrade_pending)
        list(calibrate(hw, self.specs, measure, lambda: (), progress, threading.Event(), force=False))
        measure.assert_not_called()
        progress.assert_not_called()
        restored = self.scan()
        self.assertFalse(restored.upgrade_pending)
        self.assertEqual(restored.plans, self.plan)
        self.assertEqual(restored.trials, self.hw.trials)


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
        self.enterContext(patch("pet.llm.hardware.runtime_hashes", return_value=[["server", "fingerprint"]]))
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
        self.assertEqual(self.hw.available[Backend.VULKAN].free, 5000)
        self.assertEqual(self.hw.available[Backend.METAL], Device(Backend.METAL, "server", "MTL0", "Apple M1", 8192))

    def test_retest_keeps_manual_choice_and_auto_reuses_measurement(self):
        list(self.models.configure(Backend.CPU))
        with patch.object(self.models, "_measure_plan", side_effect=[{ModelKind.LLM: 0.5}, {ModelKind.LLM: 1.2}]):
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

    def test_failed_mode_save_keeps_the_current_mode(self):
        with patch.object(self.hw, "save", side_effect=ModelError("disk full")), self.assertRaises(ModelError):
            list(self.models.configure(Backend.CPU))
        self.assertEqual(self.hw.mode, Backend.AUTO)
        self.assertFalse(self.models.busy)

    def test_failed_checkpoint_keeps_the_last_saved_plan(self):
        k = ModelKind.LLM
        self.hw.scan(self.models.specs)
        self.hw.record({"llm": {k: self.gpu}}, [], partial=False)
        with patch.object(Path, "replace", side_effect=OSError("disk full")), self.assertRaises(ModelError):
            self.hw.record({"llm": {k: self.hw.available[Backend.CPU]}}, [])
        self.assertEqual(self.hw.preferred(k, [k]), self.gpu)
        self.assertFalse(self.hw.partial)
        self.assertEqual(self.hw.recommended, Backend.VULKAN)

    def test_invalid_joint_plan_cannot_hide_a_valid_text_plan(self):
        k = ModelKind.LLM
        self.hw.scan(self.models.specs)
        self.hw.record({"llm": {k: self.gpu}}, [], partial=False)
        data = json.loads(self.path.read_text(encoding="utf-8"))
        data["plans"]["asr+llm"] = {"llm": self.gpu.key}
        data["trials"] = None
        self.path.write_text(json.dumps(data), encoding="utf-8")
        self.hw.scan(self.models.specs, refresh=True)
        self.assertEqual(self.hw.plans, {"llm": {k: self.gpu}})
        self.assertEqual(self.hw.trials, [])

    def test_metal_warms_both_models_and_folding_releases_them(self):
        specs = {k: Model(file=self.root / k) for k in ModelKind}
        metal = Device(Backend.METAL, "server", "MTL0", "Apple")
        self.probe.return_value = [metal]
        self.hw.scan(specs)
        self.hw.plans = {"asr+llm": dict.fromkeys(ModelKind, metal)}
        started = threading.Barrier(3, timeout=5)
        stopped = {k: threading.Event() for k in specs}

        def ready():
            started.wait()
            return "http://local"

        def launch(*args, log_path, **kwargs):
            server = Mock()
            server.ready.side_effect = ready
            server.stop.side_effect = stopped[ModelKind(log_path.stem)].set
            return server

        with ServerModels(specs, self.root, hardware=self.hw, folded=True) as models, \
                patch("pet.llm.models.LlamaServer", side_effect=launch), patch("pet.llm.models.FOLDED_SECONDS", 0.05):
            models.start()
            models.demand(True, True, True)
            started.wait()
            models.ensure()
            with patch("pet.llm.models.post", return_value={"choices": [{"message": {"content": "Hi"}}]}):
                self.assertEqual(models.transcribe(array("h", [0]) * 1600), "Hi")
            self.assertEqual(self.hw.selected, dict.fromkeys(ModelKind, metal))
            models.demand(False, False, False)
            for event in stopped.values():
                self.assertTrue(event.wait(2))
            self.assertFalse(models._servers)

    def test_failed_rescan_does_not_restore_a_removed_gpu(self):
        k = ModelKind.LLM
        self.hw.scan(self.models.specs)
        self.hw.record({"llm": {k: self.gpu}}, [], partial=False)
        self.probe.return_value = [Device(Backend.VULKAN, "server", "Vulkan0", "replacement")]
        with patch.object(self.models, "_measure_plan", side_effect=ModelError("busy")), self.assertRaises(ModelError):
            list(self.models.configure())
        self.assertFalse(self.hw.plans)
        self.assertNotIn(self.gpu, list(self.hw.candidates()))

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

    def run_at_home(self, models):
        with patch("pet.llm.models.HOME_DELAY", 0):
            models.start()
            models.demand(True, False, False, home=True)
            with models._lifecycle:
                timer = models._home_timer
            if timer:
                timer.join(5)
            self.assertTrue(models._auto_done.wait(10))

    def test_foreground_use_and_folding_interrupt_automatic_trials(self):
        for request in (False, True):
            entered, release = threading.Event(), threading.Event()

            def measure(*_, entered=entered, release=release):
                entered.set()
                release.wait(5)
                return {ModelKind.LLM: 1.0}

            with ServerModels(self.models.specs, self.root, hardware=self.hw, auto_tune=True, folded=True) as models, \
                    patch.object(models, "_measure_plan", side_effect=measure), \
                    patch.object(models, "_launch", return_value=Mock()), patch("pet.llm.models.HOME_DELAY", 0):
                models.start()
                self.assertIsNone(models._home_timer)
                self.assertFalse(entered.is_set())
                models.demand(True, False, False, home=True)
                self.assertTrue(entered.wait(5))
                try:
                    if request:
                        models.ensure()
                        self.assertTrue(models._endpoints[ModelKind.LLM])
                    else:
                        models.demand(False, False, False)
                    self.assertTrue(models._cancel.is_set())
                    self.assertFalse(models._auto_done.is_set())
                finally:
                    release.set()
                self.assertTrue(models._auto_done.wait(5))
                self.assertFalse(self.hw.plans)

    def test_busy_gpu_keeps_successes_and_retries_only_missing_plans_after_a_day(self):
        specs = self.models.specs
        k = ModelKind.LLM
        for attempt in range(3):
            hw = Hardware(self.path, self.cuda, self.clock)
            results = [[{k: 0.5}, CalibrationBusy("busy")], [], [{k: 2.0}]][attempt]
            with ServerModels(specs, self.root, folded=True, hardware=hw, auto_tune=True) as models, \
                    patch.object(models, "_measure_plan", side_effect=results) as measure:
                self.run_at_home(models)
                self.assertEqual(measure.call_count, len(results))
                self.assertEqual(hw.plans["llm"][k], self.gpu)
                self.assertEqual(hw.partial, attempt < 2)
                if attempt == 2:
                    self.assertEqual(measure.call_args.args[0][k].backend, Backend.CPU)
            if attempt == 1:
                self.clock.advance(days=1)

    def test_manual_check_bypasses_retry_delay_after_no_device_succeeds(self):
        k = ModelKind.LLM
        with ServerModels(self.models.specs, self.root, folded=True, hardware=self.hw, auto_tune=True) as models, \
                patch.object(models, "_measure_plan", side_effect=ModelError("unavailable")) as measure:
            self.run_at_home(models)
            self.assertGreater(self.hw.retry_after, self.clock.now().timestamp())
            measure.side_effect = [{k: 1.0}, {k: 2.0}]
            self.assertEqual(list(models.configure()), [Backend.VULKAN, Backend.CPU])
            self.assertEqual(self.hw.retry_after, 0)
            self.assertEqual(self.hw.plans["llm"][k], self.gpu)

    def test_the_desktop_measures_only_when_asked_unless_told_to_do_it_itself(self):
        k = ModelKind.LLM
        with ServerModels(self.models.specs, self.root, folded=True, hardware=self.hw) as models, \
                patch.object(models, "_measure_plan", side_effect=[{k: 1.0}, {k: 2.0}]) as measure, \
                patch("pet.llm.models.HOME_DELAY", 0):
            models.start()
            list(models.configure(Backend.AUTO))
            models.use(k, Model(file=self.root / "other"))
            models.demand(True, False, False, home=True)
            self.assertIsNone(models._home_timer)
            measure.assert_not_called()
            list(models.configure())
            self.assertEqual(measure.call_count, 2)

    def test_the_terminal_loads_at_once_and_measures_nothing(self):
        progress, loaded = Mock(), threading.Event()
        with ServerModels(self.models.specs, self.root, hardware=self.hw, progress=progress) as models, \
                patch.object(models, "_launch", side_effect=lambda *_: loaded.set() or Mock()), \
                patch.object(models, "_measure_plan") as measure:
            models.start()
            self.assertTrue(loaded.wait(5))
            models.ensure()
            self.assertEqual(self.hw.selected[ModelKind.LLM], self.gpu)
            measure.assert_not_called()
            progress.assert_not_called()

    def test_leaving_home_before_delay_does_not_start_a_trial(self):
        with ServerModels(self.models.specs, self.root, folded=True, hardware=self.hw, auto_tune=True) as models, \
                patch.object(models, "_measure_plan") as measure:
            models.start()
            models.demand(True, False, False, home=True)
            timer = models._home_timer
            models.demand(True, False, False)
            timer.join(1)
            self.assertFalse(timer.is_alive())
            self.assertIsNone(models._home_timer)
            measure.assert_not_called()

    def test_combined_workload_can_pick_a_different_device_than_solo_speech(self):
        llm, asr = ModelKind.LLM, ModelKind.ASR
        specs = {llm: Model(file=self.root / "llm"), asr: Model(file=self.root / "asr", projector=self.root / "p")}
        hw = self.hw
        hw.scan(specs)
        cpu = hw.available[Backend.CPU]
        groups = allocation_groups(specs, hw.pool)
        progress = Mock()

        def measure(plan, *_):
            if len(plan) == 1:
                return {k: 1 if d == self.gpu else 4 for k, d in plan.items()}
            return {llm: (8 if plan[asr] == self.gpu else 1) if plan[llm] == self.gpu else 4,
                    asr: 1 if plan[asr] == self.gpu else 2}

        with ServerModels(specs, self.root, folded=True, hardware=hw, auto_tune=True, progress=progress) as models, \
                patch.object(models, "_measure_plan", side_effect=measure) as measured:
            self.run_at_home(models)
            self.assertEqual(measured.call_count, sum(map(len, groups.values())))
            self.assertFalse(models._servers)  # background calibration does not retain loaded servers
            self.assertEqual(hw.plans["llm"], {llm: self.gpu})
            self.assertEqual(hw.plans["asr"], {asr: self.gpu})
            self.assertEqual(hw.plans["asr+llm"], {llm: self.gpu, asr: cpu})
            self.assertEqual(progress.call_args.args[-1], None)

        restored = Hardware(self.path, self.cuda, self.clock)
        with ServerModels(specs, self.root, folded=True, hardware=restored, auto_tune=True) as models, \
                patch.object(models, "_measure_plan") as measured:
            self.run_at_home(models)
            measured.assert_not_called()
            self.assertEqual(restored.plans, hw.plans)
        specs[asr].projector.write_bytes(b"changed projector")
        invalid = Hardware(self.path, self.cuda, self.clock)
        invalid.scan(specs)
        self.assertFalse(invalid.plans)

    def test_fast_dual_gpu_and_cpu_only_are_possible_choices(self):
        llm, asr = ModelKind.LLM, ModelKind.ASR
        specs = {llm: Model(file=self.root / "l"), asr: Model(file=self.root / "a")}
        other = Device(Backend.VULKAN, "server", "Vulkan2", "AMD", 16384)
        cpu = Device(Backend.CPU, "server", "none", "CPU")
        groups = allocation_groups(specs, (self.gpu, other, cpu))
        self.assertIn({llm: self.gpu, asr: other}, groups["asr+llm"])
        self.assertIn({llm: other, asr: self.gpu}, groups["asr+llm"])
        self.assertEqual(len(groups["asr+llm"]), 9)
        with ServerModels(specs, self.root, hardware=self.hw, auto_tune=True, folded=True) as models, \
                patch.object(models, "_measure_plan") as measured:
            self.probe.return_value = []
            self.run_at_home(models)
            measured.assert_not_called()
            self.assertEqual(self.hw.plans["asr+llm"], {llm: cpu, asr: cpu})

    def test_failed_candidate_cannot_win_and_progress_clears(self):
        llm, asr = ModelKind.LLM, ModelKind.ASR
        specs = {llm: Model(file=self.root / "l"), asr: Model(file=self.root / "a", device="none")}
        cpu = Device(Backend.CPU, "server", "none", "CPU")
        groups = allocation_groups(specs, (self.gpu, cpu))
        self.assertIn({llm: self.gpu, asr: None}, groups["asr+llm"])
        progress = Mock()

        def measure(plan, *_):
            if plan.get(llm) == self.gpu:
                raise ModelError("out of memory")
            return dict.fromkeys(plan, 2.0)

        ran = benchmark(groups, measure, lambda: (), progress, lambda: False)
        while True:
            try:
                next(ran)
            except StopIteration as done:
                winners, trials = done.value
                break
        self.assertEqual(winners["asr+llm"], {llm: cpu, asr: None})
        self.assertTrue(any("error" in trial for trial in trials))
        self.assertIsNone(progress.call_args.args[-1])

    def test_switch_to_joint_allocation_does_not_interrupt_active_chat(self):
        llm, asr = ModelKind.LLM, ModelKind.ASR
        specs = {llm: Model(file=self.root / "l"), asr: Model(file=self.root / "a")}
        self.hw.scan(specs)
        cpu = self.hw.available[Backend.CPU]
        self.hw.plans = {"llm": {llm: self.gpu}, "asr": {asr: self.gpu},
                         "asr+llm": {llm: cpu, asr: self.gpu}}
        with ServerModels(specs, self.root, folded=True, hardware=self.hw) as models, \
                patch.object(models, "_launch", return_value=Mock(base="http://local")), \
                patch("pet.llm.models.stream", return_value="ab"):
            models.demand(True, True, False)
            models.ensure()
            reply = models.chat([], 2)
            self.assertEqual(next(reply), "a")
            models.demand(True, True, True)
            self.assertEqual(self.hw.selected[llm], self.gpu)
            self.assertEqual(list(reply), ["b"])
            self.assertIsNone(models._endpoints[llm])
            models.ensure()
            self.assertEqual(self.hw.selected[llm], cpu)

    def test_different_hardware_can_choose_shared_gpu_or_two_separate_gpus(self):
        llm, asr = ModelKind.LLM, ModelKind.ASR
        specs = {llm: Model(file=self.root / "l"), asr: Model(file=self.root / "a")}
        second = Device(Backend.VULKAN, "server", "Vulkan2", "GPU B", 16384)
        cpu = Device(Backend.CPU, "server", "none", "CPU")
        groups = allocation_groups(specs, (self.gpu, second, cpu))
        for shared in (True, False):
            with self.subTest(shared=shared):
                def measure(plan, *_, shared=shared):
                    result = {k: 4.0 if d == cpu else 1.0 if d == self.gpu else 1.2 for k, d in plan.items()}
                    if len(plan) == 2 and plan[llm] == plan[asr] and not shared:
                        result[llm] += 5
                    return result

                run = benchmark(groups, measure, lambda: (), Mock(), lambda: False)
                while True:
                    try:
                        next(run)
                    except StopIteration as done:
                        winners, _ = done.value
                        break
                expected = {llm: self.gpu, asr: self.gpu if shared else second}
                self.assertEqual(winners["asr+llm"], expected)

    def test_busy_gpu_aborts_instead_of_caching_a_misleading_winner(self):
        groups = allocation_groups(self.models.specs, (self.gpu, Device(Backend.CPU, "server", "none", "CPU")))
        progress = Mock()
        measure = Mock(side_effect=CalibrationBusy("memory pressure"))
        with self.assertRaises(CalibrationBusy):
            list(benchmark(groups, measure, lambda: (), progress, lambda: False))
        self.assertEqual(progress.call_args.args, (0, 2, None))
