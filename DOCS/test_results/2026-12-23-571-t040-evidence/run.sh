#!/bin/bash
set -eu
cd $WORK
env -i HOME="$PWD" PATH="$PATH" CODEX_HOME="$PWD/$1" PYTHONDONTWRITEBYTECODE=1 timeout 90 python3 inventory.py > "$1.jsonl" 2> "$1.stderr"
