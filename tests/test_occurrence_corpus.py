"""The pinned C2 corpus manifest and its export filter (#471); no network."""

import json
from pathlib import Path

from scripts import build_occurrence_corpus as corpus

MANIFEST = json.loads(corpus.MANIFEST.read_text(encoding="utf-8"))


def test_manifest_pins_every_repository_by_full_commit_with_a_licence():
    assert corpus.validate_manifest(MANIFEST) == []
    assert {r["language"] for r in MANIFEST["repositories"]} == {
        "typescript",
        "java",
        "rust",
    }
    assert MANIFEST["rationale"] and MANIFEST["selected"]


def test_validation_rejects_branch_names_and_missing_licences():
    broken = {
        "include_suffixes": {"rust": [".rs"]},
        "repositories": [
            {"name": "a", "commit": "main", "license": "MIT", "language": "rust"},
            {"name": "b", "commit": "0" * 40, "license": "", "language": "rust"},
        ],
    }
    problems = corpus.validate_manifest(broken)
    assert any("a: commit" in p for p in problems)
    assert any("b: licence" in p for p in problems)


def test_export_filter_keeps_selected_sources_only():
    suffixes, excluded = [".ts", ".tsx"], MANIFEST["exclude_path_fragments"]
    assert corpus.wanted("src/a.ts", suffixes, excluded)
    assert corpus.wanted("pkg\\b.tsx", suffixes, excluded)
    assert not corpus.wanted("src/types.d.ts", suffixes, excluded)
    assert not corpus.wanted("node_modules/x/a.ts", suffixes, excluded)
    assert not corpus.wanted("src/a.js", suffixes, excluded)


def test_dense_source_declares_the_requested_number_of_members(tmp_path: Path):
    detail = corpus.build_dense(tmp_path, 250)
    assert detail == {"declarations": 251}
    assert (tmp_path / "Dense.java").read_text().count("void m") == 250
