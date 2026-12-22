import math
import time
from itertools import product, zip_longest

from ..core.ports import ModelError
from ..core.rules import Backend, ModelKind
from .hardware import CalibrationBusy, profile


TIME_LIMIT = 240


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


def benchmark(groups, measure, audio, progress, cancelled):
    winners = {name: plans[0] for name, plans in groups.items() if len(plans) == 1}
    pending = [[(name, plan) for plan in plans] for name, plans in groups.items() if len(plans) > 1]
    tasks = [item for row in zip_longest(*pending) for item in row if item is not None]
    trials, best = [], {}
    if not tasks:
        return winners, trials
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
            yield plan
            report = {"profile": name, "plan": {k: d.key if d else None for k, d in plan.items()}}
            try:
                seconds = measure(plan, samples, deadline)
                score = sum(seconds.values())
                if set(seconds) != set(plan) or not all(math.isfinite(v) and v > 0 for v in seconds.values()):
                    raise ModelError("incomplete calibration result")
                report["seconds"] = seconds
                if score < best.get(name, float("inf")):
                    winners[name], best[name] = plan, score
            except CalibrationBusy:
                raise
            except ModelError as error:
                report["error"] = str(error)
            trials.append(report)
    finally:
        progress(len(trials), total, None)
    return winners, trials
