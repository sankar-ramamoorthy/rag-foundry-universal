# Research

## Detection: project-owned rules

**Decision**: a small rule module in `ingestion_service`, no new dependency.

**Rationale**: FR-008 is specific about what is and is not a credential (variable
references, `max_tokens`, dependency names). The rules need tests per case and
must never emit the matched value.

**Alternatives**: a scanning library (for example `detect-secrets`) adds a
dependency and its keyword and entropy heuristics would need overriding to meet
those cases. A Go scanner such as gitleaks would add a binary to the image. #548
may revisit this for code and documents.

## Rules

1. Variable references are resolved first: `${X}`, `$X`, `$(X)`, `{{ x }}`
   become a reference mark; `${X:-default}` becomes `default`.
2. Private key blocks; known token formats; URL passwords; a literal value under
   a credential name in `key: value`, `key=value`, XML elements, `ENV`/`ARG`, and
   command-line flags.
3. YAML, JSON and TOML are also parsed, to catch values on a following line and
   `name`/`value` pairs. A parse failure leaves the line rules.
4. A Kubernetes `Secret` is withheld by its `kind`.
5. An error inside screening withholds the file.

A credential name is one whose last part is a password, secret, token or key
word. Version specifiers, booleans, nulls and references are not values; numbers
count under password names only.

**Limits**: unknown token formats, credentials under unrelated names, short
flags such as `-pSECRET`, and encoded values are not detected.

All patterns use bounded repetition so a hostile file cannot stall ingestion.

## Secret file names

The spec's list, plus one addition on the same principle: YAML inside a directory
named `secrets` or `credentials` is not opened. Manifests in such directories are
still screened, because packages are often named that way.

## Node type

**Decision**: stored files get doc type `configuration`.

**Rationale**: existing `file` and `manifest` rows hold empty strings. A new type
keeps "not stored" distinct from "stored and empty" without a migration.
No consumer selects on `manifest` as a node type; the repository summary lists
manifests itself.

## Reasons for unstored files

**Decision**: gap records with category `file_not_stored` and a reason code.

**Rationale**: gaps are already generation-scoped, committed with the generation
and shown by ORIENT. No new field or column.

## Existing summary of compose services

A service's `command` is stored as its entry point. When screening finds a
credential in it, the entry point is dropped. Compose parse errors no longer
quote file content. Files with secret names are not parsed at all.
