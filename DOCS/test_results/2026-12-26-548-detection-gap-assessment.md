---
title: "Secret screening: remaining detection gaps against spec 026 (#548)"
type: evaluation
status: proposed
date: 2026-12-26
tags: [evaluation, security, screening, issue-548]
related:
  - "[Spec 026, secret screening](/specs/026-secret-screening/spec.md)"
  - "[Judgements and known misses](/specs/026-secret-screening/research.md)"
  - "[What screening detects and misses](/DOCS/deployment/secret-screening.md)"
---

# Remaining detection gaps against spec 026

Policy version 3, `main` at `c634d20`. Each form below was run through the
decision functions with a made-up value; no value is recorded here. Nothing was
changed in the detector.

A gap is a **release blocker** when a requirement that says MUST is not met for a
form that ordinary repositories or documents use. That classification is a
recommendation; the owner decides.

## Blockers

| | Missed | Requirement |
| --- | --- | --- |
| B1 | An unquoted value in a comment or docstring: `# DB_PASSWORD=…`, `// password: …`. A quoted one is detected. | FR-004 (assignments), User Story 1 ("stored nowhere"), FR-025 (unsettled means credential) |
| B2 | Ordinary code forms: a numeric password; a value in parentheses on the next line, as formatters wrap it; Java `setPassword(…)`, `put("password", …)`, `setProperty("db.password", …)`, `Map.of("password", …)`; Rust `.password(…)`; a pair in Python `dict([...])`. | FR-004 (assignments, arguments, dictionary entries) |
| B3 | Names that mean a secret and are not recognised: `encryption_key`, `signing_key`, `account_key`, a bare `pass`. | FR-004 (a name meaning password, secret, token or API key) |
| B4 | A token as the user name of a URL; an `AccountKey=` connection string in Markdown or a document (it is detected inside a code string). | FR-004 (URLs and connection strings) |
| B5 | Uploaded files are all judged as prose. A YAML name/value pair, or a value on the line after its name, is detected in a repository `.yaml` file and missed in the same file uploaded. A file that a repository withholds by name is judged by its content only. | FR-005 (one file judged the same way on every path) |
| B6 | Credentials in commands and headers: `curl -u user:…`, `mysql -p…`, `sshpass -p …`, `Authorization: Bearer …` (in Markdown and in code). | FR-004 (command-line arguments) |

B6 can be read either way: these values have no *name* meaning password. It is
listed as a blocker because such commands are common in READMEs.

B1 and part of B2 were recorded as known misses during implementation
(research R10) and are listed in the deployment guide. No owner ruling accepted
them.

## Not blockers (recommended limitations)

| Missed | Why not |
| --- | --- |
| "The password is …" in running text | Not a form FR-004 names |
| Table cells: several words; a token or key that is short or has no digit; headings such as `PIN`, `Passcode` or `Login / Password` | Judged to keep ordinary documentation tables; FR-025's table amendment |
| Tables in a PDF read by the fallback reader; text in images | Converter limits |
| A positional pair such as `auth=("admin", …)`; a name such as `auth` | The line does not name a credential |
| Unlisted token formats and bare high-entropy strings | A stated non-goal |
| The same Markdown-fence form as B5, in repository Markdown (`password:` with the value on the next line) | A fence is not parsed as configuration; fixing B1 to B5 may cover it |

## Not about detection

- **Speed on very large single lines** grows faster than size: 0.3 s for
  200 KB, 2.9 s for 800 KB. A repository file is capped at 5 MB (about a minute,
  extrapolated); an uploaded document has no cap. It delays ingestion and
  discloses nothing. Spec 026 sets no time limit. Worth a follow-up.
- **The database column** that the ingestion service reads needs its migration
  before release ([#191](https://github.com/sankar-ramamoorthy/rag-foundry-universal/issues/191)).
- **After release**, SC-002 and SC-006 are still to be checked on the deployed
  version before screening counts as verified (spec 026, Success Criteria).

## Closing the blockers

All are bounded changes to the rules and to how uploads are dispatched; none
needs parsing beyond the matched line, except B5, which reuses spec 025's
configuration rules. They will change what is withheld, so the pinned
repositories need one more development-informed run, and the 7% figure the owner
accepted may rise.
