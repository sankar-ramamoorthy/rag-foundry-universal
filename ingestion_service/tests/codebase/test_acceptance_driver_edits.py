"""The occurrence acceptance driver's edit adds exactly one occurrence (#471).

The driver asserts that the edited stage holds one more occurrence than the
full stage. Java's snippet once held a class and a method (two occurrences),
which invalidated every Java trial; this pins each language's snippet to the
real extractors rather than to a reading of the snippet.
"""

import importlib.util
from pathlib import Path

import pytest

from src.core.extractors.treesitter.java import JavaExtractor
from src.core.extractors.treesitter.python import PythonTreeSitterExtractor
from src.core.extractors.treesitter.rust import RustExtractor
from src.core.extractors.treesitter.typescript import TypeScriptExtractor

pytestmark = pytest.mark.unit

SCRIPT = (
    Path(__file__).resolve().parents[3] / "scripts" / "run_occurrence_acceptance.py"
)
spec = importlib.util.spec_from_file_location("run_occurrence_acceptance", SCRIPT)
driver = importlib.util.module_from_spec(spec)
spec.loader.exec_module(driver)

# Shapes of the files the driver picks: a packaged, imported Java class (the
# Gson edit target) and one ordinary declaration for the other languages.
CASES = {
    ".java": (
        JavaExtractor,
        "com/google/gson/metrics/RawCollectionsExample.java",
        "package com.google.gson.metrics;\n\nimport java.util.List;\n\n"
        "public class RawCollectionsExample {\n"
        "  public static void main(String[] args) {}\n}\n",
    ),
    ".py": (PythonTreeSitterExtractor, "pkg/mod.py", "def a():\n    return 1\n"),
    ".ts": (
        TypeScriptExtractor,
        "src/mod.ts",
        "export function a(): number {\n  return 1;\n}\n",
    ),
    ".rs": (RustExtractor, "src/lib.rs", "pub fn a() -> u32 {\n    1\n}\n"),
}


def _count(extractor, path, data):
    return len(extractor(path).extract(data.decode()).occurrences)


@pytest.mark.parametrize("suffix", sorted(CASES))
def test_the_edit_adds_one_occurrence_and_the_restore_removes_it(suffix):
    extractor, path, source = CASES[suffix]
    original = source.encode()
    base = _count(extractor, path, original)
    added = _count(extractor, path, driver.edited_bytes(original, suffix, 1))
    restored = _count(extractor, path, driver.edited_bytes(original, suffix, 2))
    assert added - base == 1
    assert restored == base


def test_every_supported_suffix_is_covered():
    assert set(CASES) == set(driver.SNIPPETS) == set(driver.SUFFIXES)
