"""Explicit, one-time download of the CTranslate2 model outside Git history."""

from pathlib import Path

from huggingface_hub import snapshot_download

REVISION = "edaa852ec7e145841d8ffdb056a99866b5f0a478"
FILES = [
    "config.json",
    "model.bin",
    "preprocessor_config.json",
    "tokenizer.json",
    "vocabulary.json",
]

if __name__ == "__main__":
    folder = Path(__file__).resolve().parent / "models" / "large-v3"
    snapshot_download(
        repo_id="Systran/faster-whisper-large-v3",
        revision=REVISION,
        local_dir=folder,
        allow_patterns=FILES,
    )
    if not all((folder / name).is_file() for name in FILES):
        raise SystemExit("Download incomplete. Run this command again.")
    print(f"Model ready in {folder}")
