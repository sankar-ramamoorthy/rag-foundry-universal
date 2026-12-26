---
title: "Secret screening of ingested content"
type: deployment-guide
status: proposed
date: 2026-12-25
tags: [security, ingestion, credentials, issue-548]
related:
  - "[Spec 026, secret screening](/specs/026-secret-screening/spec.md)"
  - "[Judgements and known misses](/specs/026-secret-screening/research.md)"
  - "[Remediating secrets already stored](/DOCS/deployment/secret-remediation-runbook.md)"
---

# Secret screening of ingested content

Screening looks for likely credentials in repository files and uploaded
documents before anything of them is stored. **It is implemented but not
released:** activation is not approved, so leave it off until the release is
announced.

**It cannot find every credential.** A record that says nothing was detected
means the rules found nothing, not that the content holds no secret.

## Releasing the code

The release that carries this code adds a database column that the ingestion
service reads **whether or not screening is on**. Deploy it with
`scripts/prod-refresh.sh --deploy --migrate`, which backs up the database and
migrates it; see
[the release guide](/DOCS/deployment/production-docker-compose.md).

## Turning it on

1. Set `SECRET_SCREENING_ENABLED=true` in the environment of the ingestion
   service. It is off by default.
2. Restart the ingestion service.
3. Ingest each repository again. Nothing already stored changes until then.
   Uploaded documents keep their stored text (#609).

`INGESTION_WORKSPACE_ROOT` moves the private directory that holds clones,
screened copies and temporary files while a run is in progress.

## What it detects

- Private key blocks, and recognised key and token formats.
- Credentials inside URLs and connection strings, including a generated-looking
  token given alone as the user name of an `http` address.
- A literal value given to a name that means password, secret, token or API key
  (including `encryption_key`, `signing_key`, `account_key` and `pass`):
  assignments, defaults and fallbacks in code, numeric passwords, values wrapped
  onto the next line, setter, builder, `put` and `Map.of` calls, command-line
  flags, and `name: value` or `name=value` in text.
- In code, an unquoted value in a comment or Python docstring.
- A literal given to `curl -u`, `mysql -p`, `sshpass -p` or
  `Authorization: Bearer`.
- A literal value in a Markdown table cell under a column named for a password or
  secret, or beside a cell that names it. Uploaded CSV and spreadsheet files, and
  tables in Word and HTML documents, are converted to such tables first.
- Files that are never opened because their name says they hold secrets. An
  uploaded file is judged by its name too: a secret-looking name is refused, and
  YAML, JSON and TOML are read as configuration.

Reading a value from somewhere else (an environment variable, a setting, a
function call) is not a finding, nor is a placeholder such as
`<your-password>`. In comments, commands, headers and addresses, a value that
says what to put there (`your-api-key`, `YOUR_TOKEN`, `$PASSWORD`) is not one
either. In code and prose, neither is a route that names what it is about
(`/users/reset-password`), a sentence such as an error message, an address that
only shows where a user name and password go (`USER:PASSWORD@`), or a mechanism
identifier such as `LDAP`. A made-up credential in a test fixture, and a
placeholder that would work as written, such as `changeme`, **are** withheld.

## What it misses

Screening is practical protection against common forms, not a data loss
prevention system. Known limits:

- In a table: a value made of several words; a token or key that is shorter than
  eight characters or has no digit; a value under a heading that does not name a
  credential; and, away from the first column, a plain-word value named only by
  the cell beside it.
- A table that reaches screening as loose lines: a PDF read by the fallback
  reader when conversion fails, and text recognised in an image.
- A CSV file inside a repository is not stored at all.
- In code, a quoted value inside a string that is itself assigned, such as
  `q = "... password = '...'"`.
- Under a token, key or secret name: a sentence of five or more words, and in
  prose a plain word followed by more words.
- A password written as a route that names its subject, such as
  `/reset/password`, or as `LDAP`, `SSO` or another mechanism identifier.
- In a comment: a password followed by more words that has no digit or symbol; a
  token or key written after a colon that is short or has no digit; a value that
  reads as a variable name.
- A second positional argument, such as `set_password(user, "...")`, a pair such
  as `auth=("admin", "...")`, and commands written as a list of arguments.
- Comments other than `#` in Python and `//` or `/* */` elsewhere.
- In prose, after `pass:`, a plain word, or a value followed by more words.
- A password that reads as a variable reference, a type name, or a sentence
  opener followed by more words. A password stated in running text ("the
  password is ...").
- A real secret written as a route-like path under a token or key name, or as a
  plain word under a name that reads as a field name.
- A short or digit-free token as an address's user name or in a bearer header.
- A credential in a form the rules do not know.

## What happens to a finding

- **Repository file:** the whole file is withheld. It stays listed by path with
  a reason, and imports of it still resolve to it. Its symbols, text and vectors
  do not exist, so answers cannot use it, and a call into it is unresolved.
  A withheld Compose file also takes its services with it: declarations, the
  endpoints they expose and the calls between them disappear.
- **Uploaded document:** the ingestion fails with `credential_detected`. Nothing
  of it is stored.

Read the record at `GET /v1/product/repos/{repo_id}/screening`, or with
`GET /v1/ingest/{ingestion_id}`. Withheld paths are in the repository's gap
report, not in the record.

## After a miss

1. **Rotate the credential first.** Removing stored text does not undo a
   disclosure.
2. Repository: remove the credential from the source and ingest again, or delete
   the repository (`DELETE /v1/repos/{repo_id}`).
3. Uploaded document: there is no supported route that deletes it (#609).
   `DELETE /v1/vectors/by-ingestion/{ingestion_id}` removes its vectors, and its
   stored text remains.
4. Check logs, dumps, captures and client transcripts:
   [remediation runbook](/DOCS/deployment/secret-remediation-runbook.md).
