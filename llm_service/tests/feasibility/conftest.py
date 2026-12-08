"""Keep the feasibility tests offline.

The connection guard is installed here, before anything imports the library.

The litellm 1.112.2 Windows build ships its cl100k_base tokenizer file with
CRLF line endings. tiktoken then finds a wrong hash, DELETES the shipped file
and downloads a replacement. The Linux build is correct. Point the tokenizer at
a corrected copy instead of changing the installed package.
"""

import atexit
import importlib.util
import os
import shutil
import tempfile
from pathlib import Path

import offline_guard

offline_guard.install()
os.environ["LITELLM_MODE"] = "PRODUCTION"  # do not read a local .env
os.environ["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"  # do not fetch prices
os.environ["HF_HUB_OFFLINE"] = "1"


def _corrected_tokenizer_cache() -> None:
    spec = importlib.util.find_spec("litellm")
    if spec is None or spec.origin is None:
        return
    bundled = Path(spec.origin).parent / "litellm_core_utils" / "tokenizers"
    files = [p for p in bundled.iterdir() if p.is_file() and len(p.name) == 40]
    if not any(b"\r\n" in p.read_bytes() for p in files):
        return
    cache = Path(tempfile.mkdtemp(prefix="tokenizers-"))
    atexit.register(shutil.rmtree, cache, ignore_errors=True)
    for path in files:
        (cache / path.name).write_bytes(path.read_bytes().replace(b"\r\n", b"\n"))
    os.environ["CUSTOM_TIKTOKEN_CACHE_DIR"] = str(cache)


_corrected_tokenizer_cache()
