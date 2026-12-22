"""The microphone, recognition and speech, without any of them."""
import io
import shutil
import struct
import threading
import time
import types
import unittest
from unittest import mock

import numpy as np

from pet.cli import console
from pet.core.ports import MicrophoneError, ModelError, Problem
from pet.core.rules import Language
from pet.voice import ear as voice_ear
from pet.voice import dshow
from pet.voice.audio import FfmpegMicrophone, quality
from pet.voice.sapi import SapiVoice, sapi_rate
from pet.voice.say import SayVoice, calibration_audio


class CalibrationAudio(unittest.TestCase):
    def test_mac_stops_between_synthesis_and_conversion(self):
        cancelled = threading.Event()
        with mock.patch("pet.voice.say.subprocess.run", side_effect=lambda *a, **kw: cancelled.set()) as say, \
                mock.patch("pet.voice.say.subprocess.check_output") as convert:
            self.assertEqual(calibration_audio(cancelled.is_set), ())
            say.assert_called_once()
            convert.assert_not_called()

    def test_mac_uses_a_fresh_output_for_every_sample(self):
        with mock.patch("pet.voice.say.subprocess.run") as say, \
                mock.patch("pet.voice.say.subprocess.check_output", return_value=b"\x01\x00") as convert:
            samples = calibration_audio()
        self.assertEqual(len(samples), 4)
        paths = [call.args[0][4] for call in say.call_args_list]
        self.assertEqual(len(set(paths)), len(samples))
        self.assertEqual(paths, [call.args[0][4] for call in convert.call_args_list])


class Quality(unittest.TestCase):
    def test_short_quiet_answer_over_background_noise(self):
        rng = np.random.default_rng(2)
        samples = rng.normal(0, 75, 16000 * 8)
        self.assertEqual(quality(samples.astype(np.int16))[0], 0)
        samples[500:520] = 12000
        self.assertEqual(quality(samples.astype(np.int16))[0], 0)
        for start in (32000, 34560):
            samples[start:start + 1920] += 200 * np.sin(np.arange(1920) / 5)
        self.assertGreaterEqual(quality(samples.astype(np.int16))[0], voice_ear.SHORTEST)

    def test_silence_and_speech(self):
        rng = np.random.default_rng(0)
        quiet = rng.normal(0, 30, 32000)
        self.assertEqual(quality(quiet.astype(np.int16))[0], 0)
        loud = quiet.copy()
        loud[10000:26000] += 5000 * np.sin(np.arange(16000) / 5)
        seconds, snr = quality(loud.astype(np.int16))
        self.assertAlmostEqual(seconds, 1.0, delta=0.1)
        self.assertGreater(snr, 30)


class Speech(unittest.TestCase):
    """The microphone, the recogniser and the voice each may fail; a failure costs one answer or one line, no more."""

    def ear(self, seconds=1.0, snr=40.0, heard="I agree.", ensure=None, start=None):
        asked = []

        def transcribe(samples, language=Language.ENGLISH):
            asked.append(language)
            if isinstance(heard, Exception):
                raise heard
            return heard

        def fail(error):
            def raising():
                raise error
            return raising
        models = types.SimpleNamespace(ensure=fail(ensure) if ensure else lambda: None, transcribe=transcribe)
        recording = types.SimpleNamespace(stop=lambda: np.zeros(16000, np.int16), cancel=lambda: None)
        mic = types.SimpleNamespace(start=fail(start) if start else lambda: recording,
                                    quality=lambda samples: (seconds, snr))
        return voice_ear.Ear(models, mic), asked

    def test_what_comes_of_a_recording(self):
        table = [  # how it went: (text, problem, detail, noisy, languages asked)
            ({}, ("I agree.", None, "", False, [Language.ENGLISH])),
            ({"seconds": 0.18}, (None, Problem.NOT_HEARD, "", False, [])),  # too short to send
            ({"heard": ""}, (None, Problem.NOT_HEARD, "", False, [Language.ENGLISH])),
            ({"heard": ModelError("down")}, (None, Problem.NO_MODEL, "", False, [Language.ENGLISH])),
            ({"snr": 10}, ("I agree.", None, "", True, [Language.ENGLISH])),
            ({"ensure": ModelError("down")}, (None, Problem.NO_MODEL, "", False, [])),
            ({"start": MicrophoneError("not allowed")}, (None, Problem.NO_MICROPHONE, "not allowed", False, [])),
        ]
        for how, expected in table:
            ear, asked = self.ear(**how)
            heard = ear.listen(lambda: None)
            self.assertEqual((heard.text, heard.problem, heard.detail, heard.noisy, asked), expected, how)

    def test_record_before_waiting_for_models_and_accept_a_short_word(self):
        ear, asked = self.ear(seconds=0.2, heard="Yes")
        events = []
        ear.models.ensure = lambda: events.append("ensure")
        answer = ear.listen(lambda: events.append("listening"))
        self.assertEqual(events, ["listening", "ensure"])
        self.assertEqual((answer.text, asked), ("Yes", [Language.ENGLISH]))

    def test_noise_is_told_once_and_chinese_is_asked_for(self):
        ear, asked = self.ear(snr=10)
        heard = [ear.listen(lambda: None, chinese=True) for _ in range(2)]
        self.assertEqual([h.noisy for h in heard], [True, False])
        self.assertEqual(asked, [Language.CHINESE, Language.CHINESE])
        self.assertIsInstance(heard[0].asr_ms, int)
        self.assertIsInstance(heard[0].released_at, float)

    def test_a_recording_given_up_is_dropped(self):
        ear, asked = self.ear()
        cancelled = []
        ear.mic.start = lambda: types.SimpleNamespace(cancel=lambda: cancelled.append(True))

        def interrupted():
            raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):
            ear.listen(interrupted)
        self.assertEqual((cancelled, asked), ([True], []))

    def speaker(self, fail_first=False):
        spoken, started = [], threading.Semaphore(0)

        class Say:
            def __init__(self, args, **kw):
                if fail_first and not spoken:
                    spoken.append(None)
                    raise OSError("say: resource temporarily unavailable")
                self.text, self.done = args[-1], threading.Event()
                spoken.append(self.text)
                started.release()

            def wait(self):
                self.done.wait(5)

            def poll(self):
                return 0 if self.done.is_set() else None

            def kill(self):
                self.done.set()
        patch = mock.patch("pet.voice.say.subprocess.Popen", Say)
        patch.start()
        self.addCleanup(patch.stop)
        voice = SayVoice()
        self.addCleanup(voice.stop)
        return voice, spoken, started

    def test_a_line_that_cannot_be_said_leaves_the_next_to_be_said(self):
        voice, spoken, started = self.speaker(fail_first=True)
        voice.say("lost")
        voice.say("Hello there.")
        self.assertTrue(started.acquire(timeout=5))
        self.assertEqual(spoken, [None, "Hello there."])

    def test_stop_cuts_the_line_and_drops_the_ones_waiting(self):
        voice, spoken, started = self.speaker()
        voice.say("One.")
        voice.say("Two.")
        self.assertTrue(started.acquire(timeout=5))
        voice.stop()
        voice.say("Three.")
        self.assertTrue(started.acquire(timeout=5))
        self.assertEqual(spoken, ["One.", "Three."])

    def test_speaking_until_the_line_is_said_or_cut(self):
        voice, spoken, started = self.speaker()
        self.assertFalse(voice.speaking())
        voice.say("One.")
        self.assertTrue(voice.speaking())
        self.assertTrue(started.acquire(timeout=5))
        voice.stop()
        for _ in range(100):
            if not voice.speaking():
                break
            time.sleep(0.01)
        self.assertFalse(voice.speaking())

    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is installed by ./setup")
    def test_a_recording_is_read_from_ffmpeg_into_memory(self):
        recording = FfmpegMicrophone("-re -f lavfi -i sine=frequency=440:sample_rate=16000").start()
        time.sleep(0.3)
        samples = recording.stop()
        self.assertEqual(samples.dtype, np.int16)
        self.assertGreater(len(samples), 16000 * 0.2)
        self.assertGreater(int(np.abs(samples).max()), 1000)
        with self.assertRaisesRegex(MicrophoneError, "nosuchsource"):
            FfmpegMicrophone("-f lavfi -i nosuchsource").start()


    @unittest.skipUnless(shutil.which("ffmpeg"), "ffmpeg is installed by ./setup")
    def test_each_press_starts_a_separate_recording(self):
        mic = FfmpegMicrophone("-re -f lavfi -i sine=frequency=440:sample_rate=16000")
        first = mic.start()
        self.assertGreater(len(first.stop()), 0)
        self.assertIsNotNone(first._proc.poll())
        second = mic.start()
        second.cancel()
        self.assertIsNot(first._proc, second._proc)
        self.assertIsNotNone(second._proc.poll())


    def test_out_of_sight_nothing_is_said(self):
        voice = SayVoice(mute=True)
        voice.prepare(False, False)
        with mock.patch.object(voice, "_queue") as queue:
            voice.say("Hello.")
            queue.put.assert_not_called()
            voice.prepare(True, True)
            voice.say("Hello.")
            queue.put.assert_called_once()

    def test_a_microphone_unplugged_is_looked_for_again(self):
        found = iter([["first"], ["second"]])

        def record(source):
            if source == ["first"] and gone:
                raise MicrophoneError("gone")
            return source
        gone = False
        mic = FfmpegMicrophone(find=lambda: next(found))
        with mock.patch("pet.voice.audio.Recording", record):
            self.assertEqual([mic.start(), mic.start()], [["first"], ["first"]])
            gone = True
            self.assertEqual([mic.start(), mic.start()], [["second"], ["second"]])


class Windows(unittest.TestCase):
    """What runs only on Windows, tested here on its parts that do not need it."""

    def test_the_microphones_ffmpeg_lists(self):
        now = """[in#0 @ 000001] "Integrated Webcam" (video)
[in#0 @ 000001]   Alternative name "@device_pnp_\\?\\usb#vid"
[in#0 @ 000001] "Microphone Array (Realtek(R) Audio)" (audio)
[in#0 @ 000001]   Alternative name "@device_cm_{33D9A762}\\wave_{6B2A}"
[in#0 @ 000001] "Headset (Jabra)" (audio)"""
        self.assertEqual(dshow.microphones(now), ["Microphone Array (Realtek(R) Audio)", "Headset (Jabra)"])
        before_5 = """[dshow @ 0000] DirectShow video devices (some may be both video and audio devices)
[dshow @ 0000]  "Integrated Webcam"
[dshow @ 0000]     Alternative name "@device_pnp_x"
[dshow @ 0000] DirectShow audio devices
[dshow @ 0000]  "Microphone (USB Audio)"
[dshow @ 0000]     Alternative name "@device_cm_y"
"""
        self.assertEqual(dshow.microphones(before_5), ["Microphone (USB Audio)"])
        self.assertEqual(dshow.microphones("dummy: Immediate exit requested"), [])

    def test_recording_starts_without_filling_the_devices_buffer(self):
        with mock.patch("pet.voice.dshow.first_microphone", return_value="Mic (USB)"), \
                mock.patch("pet.voice.audio.Recording") as recording:
            FfmpegMicrophone(find=dshow.microphone).start()
        source = recording.call_args.args[0]
        self.assertLess(source.index("-audio_buffer_size"), source.index("-i"))
        self.assertEqual(source[-1], "audio=Mic (USB)")

    def test_speech_rates_in_sapi_steps(self):
        self.assertEqual([sapi_rate(w) for w in (130, 165, 195, 20, 2000)], [-2, 0, 2, -10, 10])

    def test_console_text_joins_surrogate_pairs(self):
        self.assertEqual(console.utf8("a\ud83d\ude00你"), "a😀你".encode())
        self.assertEqual(console.utf8("\ud83d"), "\ufffd".encode())

    def test_windows_engine_queues_the_next_line_before_playback_finishes(self):
        pcm = np.array([100, 110, 120], dtype=np.int16).tobytes()
        proc = mock.Mock(stdin=io.BytesIO(), stdout=io.BytesIO((struct.pack("<I", len(pcm)) + pcm) * 2))
        proc.poll.return_value = None
        with mock.patch("pet.voice.sapi.subprocess.Popen", return_value=proc) as start, \
                mock.patch("pet.voice.sapi.WaveOut") as output:
            voice = SapiVoice(rate=195)
            self.addCleanup(voice.close)
            voice.say("Hello\tthere,\n friend.")
            voice.say("Next.")
            voice._queue.join()
            start.assert_called_once()
            self.assertEqual(proc.stdin.getvalue(), b"2\tHello there, friend.\n2\tNext.\n")
            self.assertEqual(output.return_value.write.call_args_list, [mock.call(pcm), mock.call(pcm)])
            self.assertTrue(voice.speaking())
            voice.stop()
            output.return_value.stop.assert_called_once()
            output.return_value.playing.return_value = False
            self.assertFalse(voice.speaking())
            voice.close()
            self.assertFalse(voice._worker.is_alive())

    def test_stop_discards_both_in_flight_and_waiting_speech(self):
        started, release = threading.Event(), threading.Event()

        def synthesize(rate, text):
            started.set()
            release.wait(3)
            return text.encode()

        with mock.patch.object(SapiVoice, "_engine"), \
                mock.patch.object(SapiVoice, "_synthesize", side_effect=synthesize) as synthesize_line, \
                mock.patch("pet.voice.sapi.WaveOut") as output:
            voice = SapiVoice()
            self.addCleanup(voice.close)
            voice.say("Old")
            voice.say("Queued")
            self.assertTrue(started.wait(2))
            voice.stop()
            self.assertFalse(voice.speaking())
            voice.say("New")
            release.set()
            voice._queue.join()
            self.assertEqual(synthesize_line.call_count, 2)
            output.return_value.write.assert_called_once_with(b"New")

    def test_engine_only_starts_on_demand_and_exits_when_idle_or_folded(self):
        with mock.patch("pet.voice.sapi.subprocess.Popen") as start, mock.patch("pet.voice.sapi.SPEECH_IDLE", 0.05):
            voice = SapiVoice()
            self.addCleanup(voice.close)
            start.assert_not_called()
            voice.prepare(True, True)
            voice._queue.join()
            start.assert_called_once()
            for _ in range(100):
                if voice._proc is None:
                    break
                time.sleep(0.01)
            self.assertIsNone(voice._proc)
            voice.prepare(True, True)
            voice.prepare(False, False)
            voice.say("Late reply")
            voice._queue.join()
            self.assertEqual(start.call_count, 2)
            self.assertIsNone(voice._proc)

    def test_silent_windows_does_not_start_an_engine(self):
        with mock.patch("pet.voice.sapi.subprocess.Popen") as start:
            voice = SapiVoice(mute=True)
            voice.say("Hello")
            self.assertFalse(voice.speaking())
            voice.close()
            start.assert_not_called()


if __name__ == "__main__":
    unittest.main()
