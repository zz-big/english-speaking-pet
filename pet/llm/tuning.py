import math
import statistics
import time
from array import array
from itertools import product, zip_longest

from ..core.ports import SAMPLE_RATE, ModelError
from ..core.process import calibration_lock
from ..core.rules import Backend, ModelKind
from .hardware import CalibrationBusy, device_keys, profile
from .llama import post

TIME_LIMIT = 240
RETRY_SECONDS = 24 * 60 * 60


def allocation_groups(specs, devices):
    local = {k: specs[k] for k in ModelKind if k in specs and specs[k].file}
    if not any(not spec.device for spec in local.values()):
        return {}
    options = {k: (None,) if spec.device else devices for k, spec in local.items()}
    groups = {profile((k,)): [{k: d} for d in options[k]] for k in local}
    if len(local) > 1:
        left, right = options.values()
        cpu_left = next((d for d in left if d and d.backend == Backend.CPU), left[0])
        cpu_right = next((d for d in right if d and d.backend == Backend.CPU), right[0])
        pairs = [(left[0], right[0]), (left[0], cpu_right)]
        if len(right) > 2:
            pairs.append((left[0], right[1]))
        if len(left) > 2:
            pairs.append((left[1], right[0]))
        pairs.extend([(cpu_left, right[0]), (cpu_left, cpu_right), *product(left, right)])
        groups[profile(local)] = [dict(zip(local, pair, strict=True)) for pair in dict.fromkeys(pairs)]
    return groups


def calibrate(hw, specs, measure, audio, progress, cancel, *, force):
    try:
        hw.path.parent.mkdir(parents=True, exist_ok=True)
        with calibration_lock(hw.path.with_suffix(".lock"), cancel.is_set, TIME_LIMIT + 30) as locked:
            if not locked:
                if force:
                    raise ModelError("calibration busy")
                return
            hw.scan(specs, force=force, refresh=True)
            if cancel.is_set() or (not force and hw.mode != Backend.AUTO):
                return
            if not hw.cacheable:
                if force:
                    raise ModelError("cannot verify inference runtime fingerprint")
                return
            groups = allocation_groups(specs, hw.pool)
            if not force:
                if hw.retry_after > hw.clock.now().timestamp():
                    return
                if not hw.partial and all(hw.plans.get(n) in plans for n, plans in groups.items()):
                    if hw.upgrade_pending:
                        hw.save()
                    return
            baseline = hw.free_memory()

            def settled(plan, samples, deadline):
                hw.settle(baseline, cancel, deadline)
                return measure(plan, samples, deadline)

            try:
                winners, report = yield from benchmark(
                    groups, settled, audio, progress, cancel.is_set,
                    previous=() if force else hw.trials, checkpoint=None if force else hw.record)
                if cancel.is_set():
                    return
                if winners.keys() != groups.keys():
                    raise CalibrationBusy("no successful allocation for every workload")
            except CalibrationBusy:
                if force:
                    raise
                if not cancel.is_set():
                    hw.defer_retry(RETRY_SECONDS)
                return
            hw.record(winners, report, partial=False)
    except OSError as error:
        raise ModelError(str(error)) from error


def benchmark(groups, measure, audio, progress, cancelled, previous=(), checkpoint=None):
    winners = {name: plans[0] for name, plans in groups.items() if len(plans) == 1}
    batches = [[(name, plan) for plan in plans] for name, plans in groups.items() if len(plans) > 1]
    ordered = (item for row in zip_longest(*batches) for item in row if item is not None)
    trials, best = [], {}
    tasks = []

    def record(name, plan, report):
        trials.append(report)
        if "seconds" in report:
            score = sum(report["seconds"].values())
            if score < best.get(name, math.inf):
                winners[name], best[name] = plan, score

    for name, plan in ordered:
        keys = device_keys(plan)
        saved = next((r for r in previous if isinstance(r, dict) and r.get("profile") == name
                      and r.get("plan") == keys and isinstance(r.get("seconds"), dict)), None)
        if saved and set(saved["seconds"]) == set(plan) and all(
                isinstance(t, (int, float)) and 0 < t < math.inf for t in saved["seconds"].values()):
            record(name, plan, saved)
        else:
            tasks.append((name, plan))
    if not tasks or cancelled():
        return winners, trials
    resumed = len(trials)
    start = time.monotonic()
    deadline = start + TIME_LIMIT
    total = len(tasks)
    progress(0, total, TIME_LIMIT)
    try:
        samples = audio() if any(ModelKind.ASR in plan for _, plan in tasks) else ()
        for done, (name, plan) in enumerate(tasks):
            now = time.monotonic()
            if cancelled() or now >= deadline:
                break
            if done:
                eta = min(deadline - now, (now - start) / done * (total - done))
                progress(done, total, math.ceil(eta))
            yield next((d.backend for d in plan.values() if d), Backend.CPU)
            report = {"profile": name, "plan": device_keys(plan)}
            try:
                seconds = measure(plan, samples, deadline)
                if set(seconds) != set(plan) or not all(math.isfinite(v) and v > 0 for v in seconds.values()):
                    raise ModelError("incomplete calibration result")
                report["seconds"] = seconds
            except CalibrationBusy:
                raise
            except ModelError as error:
                report["error"] = str(error)
            if cancelled():
                break
            record(name, plan, report)
            if checkpoint and "seconds" in report:
                checkpoint(winners, trials)
    finally:
        progress(len(trials) - resumed, total, None)
    return winners, trials


def measure(chat, transcribe, audio, remaining):
    """Median seconds for each model that runs: `chat` is its address, `transcribe` hears one sample, None if not run.
    `remaining` caps a request's time by what the whole calibration has left."""
    text, speech = [], []
    if chat:
        _measure_text(chat, 2, remaining(30))
    real_audio = len(audio) >= 4
    if transcribe:
        if not real_audio:
            audio = tuple(array("h", [0]) * (SAMPLE_RATE * n) for n in (2, 3, 4, 5))
        transcribe(audio[0], timeout=remaining(30))
    for index in (1, 2, 3):
        if chat:
            text.append(_measure_text(chat, 32, remaining(30)))
        if transcribe:
            start = time.perf_counter()
            answer = transcribe(audio[index], timeout=remaining(30))
            if real_audio and not answer:
                raise ModelError("calibration speech was not recognized")
            speech.append(time.perf_counter() - start)
    return {kind: statistics.median(times) for kind, times in
            ((ModelKind.LLM, text), (ModelKind.ASR, speech)) if times}


def _measure_text(chat, tokens, timeout):
    start = time.perf_counter()
    response = post(chat.removesuffix("/v1") + "/completion", {
        "prompt": "The learner takes the bus to work every day. The conversation is about daily life. " * 12,
        "n_predict": tokens, "ignore_eos": True, "temperature": 0, "cache_prompt": False,
    }, timeout=timeout)
    if not isinstance(response, dict) or not isinstance(response.get("tokens_predicted"), int) \
            or response["tokens_predicted"] < tokens:
        raise ModelError("incomplete calibration generation")
    return time.perf_counter() - start
