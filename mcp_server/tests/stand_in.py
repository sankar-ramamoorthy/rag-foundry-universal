"""A synthetic Foundry for the Windows walkthrough (spec 031, release gate).

Run it in its own terminal: ``uv run python tests/stand_in.py``. It serves two
made-up repositories on this machine only. Press Enter to "re-ingest" the first,
which gives it a new generation; Ctrl+C stops it.
"""

from __future__ import annotations

import uuid

from fake_foundry import FakeFoundry
from http_fake import serve_over_http


def main() -> None:
    fake = FakeFoundry()
    fake.add_repository(str(uuid.uuid4()), str(uuid.uuid4())).name = "second"
    with serve_over_http(fake) as origin:
        print(f"Stand-in Foundry: {origin}\nRepositories: httpx, second", flush=True)
        try:
            while True:
                input("Enter re-ingests httpx. ")
                fake.current_generation = str(uuid.uuid4())
                print("httpx has a new generation.", flush=True)
        except (KeyboardInterrupt, EOFError):
            pass


if __name__ == "__main__":
    main()
