# Research: spec 024

All statements were checked against code on 2026-12-21.

## Why Markdown is unreadable

`source_navigation.readable()` allows five code doc types. Repository ingestion
stores Markdown modules with their whole text and `canonical_id` equal to the
path, so no ingestion change is needed.

**Decision**: a second set, `READABLE_TYPES`, adds `markdown_module`.
`SOURCE_TYPES` keeps its meaning because declaration navigation uses it to say
whether a file type has declaration inventories.

## Uploaded documents

Uploads of PDF, Word and Markdown create `markdown_module` nodes through
`create_document_node`, which sets no text. `readable()` requires stored text,
so they stay unreadable. An integration test covers this.

## Source kind

**Decision**: classify by the indexed doc type; when none is present, by the
file suffix.

**Rationale**: each extractor is selected by suffix, so path and doc type agree
for repository files. Investigation evidence carries only a path, and a path
rule needs no lookup and still works after re-indexing (FR-007).

**Alternatives**: looking each evidence path up in `/source/files` adds one call
per citation and fails after re-indexing. Asking the investigation service for
the kind breaks FR-006.

A unit test fails if the classifier's suffixes and the extractor table diverge.

## Run summary (FR-009)

**Decision**: Foundry adds a note to the run's evidence envelope, and the UI
adds it to the outcome line. The service's `limitations` list stays the
service's own.

## Compatibility

All new fields have defaults. The investigation service reads through Foundry's
source read; whether it accepts an added field and a Markdown doc type is not
verified here and needs a live check.
