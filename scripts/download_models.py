"""huggingface_hub does not compare LFS hashes by default, so check them here.

Run: uv run --group tools python scripts/download_models.py
"""
import hashlib
import sys
from pathlib import Path

from huggingface_hub import HfApi, hf_hub_download

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from pet.config import Config  # noqa: E402

MODELS = ROOT / "models"
FILES = [
    ("qwen3-asr-1.7b", "ggml-org/Qwen3-ASR-1.7B-GGUF", "3b2c29585c2180452ccb14d3b6b58127f352400d",
     ["Qwen3-ASR-1.7B-Q8_0.gguf", "mmproj-Qwen3-ASR-1.7B-Q8_0.gguf"]),
    ("qwen3.5-4b", "unsloth/Qwen3.5-4B-GGUF", "e87f176479d0855a907a41277aca2f8ee7a09523",
     ["Qwen3.5-4B-Q4_K_M.gguf"]),
]

config = Config.from_env(ROOT)
heard = () if sys.platform.startswith("linux") else (config.asr,)  # Linux is typed: no speech model
app = {p.relative_to(MODELS) for m in (*heard, config.llm) for p in (m.file, m.projector)
       if p and p.is_relative_to(MODELS)}

api = HfApi(token=False)
for folder, repo, rev, names in FILES:
    names = [n for n in names if Path(folder, n) in app and not (MODELS / folder / n).exists()]
    if not names:
        continue
    for info in api.get_paths_info(repo, names, revision=rev):
        path = Path(hf_hub_download(repo, info.path, revision=rev, local_dir=MODELS / folder, token=False))
        if info.lfs:
            with open(path, "rb") as f:
                digest = hashlib.file_digest(f, "sha256").hexdigest()
            if digest != info.lfs.sha256:
                raise SystemExit(f"sha256 mismatch: {path}")
        print("ok", folder, info.path, f"{path.stat().st_size / 1e9:.2f}GB", flush=True)
