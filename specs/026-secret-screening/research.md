# Research and decisions: secret screening (#548)

Findings are from reading the code on `main` at `a3ca9bf`.

## R1. Where screening happens

- **Finding**: repository files are read independently by the graph builder
  (twice per file), the structural inventory, the Compose snapshot, service
  topology and crate discovery.
- **Decision**: one screening pass that builds a private screened copy; all
  consumers read the copy.
- **Rationale**: withheld content cannot reach a consumer, including one added
  later; one read gives the content identity (FR-020); a local source directory
  is never modified (FR-018).
- **Rejected**: screening inside each reader (easy to miss one, and SC-008 then
  holds by discipline only); deleting withheld files from the clone (cannot be
  done for a local source directory); an in-memory virtual filesystem (every
  reader would have to change).

## R2. Detection method

- **Finding**: spec 025 has bounded-repetition patterns for private keys, token
  formats, URL passwords and named values. Its value rule treats any non-empty
  right-hand side as a value, which in source code includes `get_password()`.
- **Decision**: one rule set with two profiles chosen by file type, not by
  ingestion path (FR-005). Configuration and prose keep spec 025's behaviour.
  Source code treats a named value as a credential only when it is a string
  literal, including a literal default passed to an environment lookup.
- **Rejected**: parsing with tree-sitter to find literals (FR-008 forbids parsing
  a withheld file, and parser errors can quote content); an external scanner
  (new dependency and a second rule set); entropy alone (a non-goal).

## R9. Context of a match (FR-025, owner ruling of 2026-12-25)

The first rule in this note treated any string literal given to a credential name
as a credential. The owner ruled out fixing its false positives with blanket
exemptions. Context is the matched line only: name, operator and value. Nothing
is parsed (FR-008).

Order of judgement:

1. **Credential-bearing patterns** are credentials in every context: private
   keys, recognised key and token formats (including secret webhook addresses),
   passwords in URL user information, credential-named query parameters with a
   value.
2. Otherwise a named value is **not** a credential only when one of these holds:
   - **generic placeholder**: the whole value is template syntax (`<...>`,
     `{...}`, `{{...}}`, `%s`) or a mask (`****`, `xxxx`, `...`). A default
     inside a variable reference is still judged as a value.
   - **ordinary URL component**: the value is a path or address with no user
     information and no credential-named query parameter, every path segment is
     a plain word or a route parameter, and the name does not mean password or
     secret. A segment that is long and mixes letters and digits is not plain.
   - **name of a thing**: the name carries a qualifier saying it names a field,
     column, header, parameter, cookie or key (`PK_TOKEN`, `PASSWORD_FIELD`)
     and the value is a plain identifier. `DEFAULT_PASSWORD = "password"` has no
     such qualifier and stays a credential.
3. **Everything else is a credential.**

What this can miss: a real secret written as a route-like path under a token or
key name, or as a plain word under a name that reads as a field name. The planted
corpus holds these look-alikes in pairs (SC-012), and the report states them.

**Isolation**: the categories above were prompted by matches seen in the two
pinned repositories during planning, so their results for those cases are not
independent evidence that the rules generalise. The rules are developed only
against the planted corpus, which is written without copying from the pinned
repositories. Their withheld lists are not consulted until the rules are frozen.
A rule change made after seeing screened results is reported as a separate run.

## R3. Versions

- **Decision**: `POLICY_VERSION` for the rules and `IMPLEMENTATION_VERSION` for
  the code, both constants. A test holds a digest of the rule and decision
  sources and fails when they change without a version change (FR-019).

## R4. Reuse

- **Finding**: reuse requires a prior generation and matching chunking and
  embedding identity (`_resolve_reuse_eligibility`).
- **Decision**: add "the prior generation has a completed screening record".
  Passing files are unchanged bytes, so no re-embedding is needed after a
  version change (FR-021).

## R5. Stale vectors

- **Finding**: superseded vectors are removed after completion, and a failure is
  logged and ignored.
- **Decision**: with any withheld file, remove them before completion and fail
  the run if that fails. Uses the existing delete-by-ingestion call.
- **Verified in stage 3**: a failed run leaves the screened graph in place and
  no current generation, so repository queries are refused. It does not remove
  vectors an earlier unscreened generation stored: where their removal is what
  failed, flat search can still return that text, as it could before the run.
  Re-run the ingestion, or delete the repository.

## R6. Documents

- **Finding**: conversion is Docling and OCR is Tesseract, both local; the only
  registered OCR engine is `tesseract`. Exception text from conversion is logged
  and stored.
- **Decision**: screen extracted text before any chunking; fixed reason codes
  for extraction failures.
- **Verified in stage 4** (Docling 2.77.0): `enable_remote_services`,
  `allow_external_plugins`, `do_picture_description` and every backend's remote
  and local fetch flags default to off. The converter now states the first
  three, and a test asserts them. Docling still downloads its model weights on
  first use; no document content is sent.

## R7. Workspaces

- **Finding**: clones use `tempfile.mkdtemp()`; uploads spool to the default
  temporary directory; a failed removal is logged and left to the system.
- **Decision**: a dedicated root set as the process's temporary directory, with
  an ownership-aware sweep.
- **Rejected**: a memory filesystem (large repositories would exhaust memory on
  the 16 GB host).

## R8. Where the record lives

- **Decision**: a new nullable column. Absent means not screened.
- **Rejected**: `ingestion_metadata`, which holds client-supplied metadata for
  documents, so a caller could claim to be screened; `structural_summary`, which
  documents do not have.

## R10. Settled during implementation (stage 1)

R9 names three cases that are not credentials. The planted corpus needed these
further judgements. Each reads only the matched line, and each is open to the
owner's review.

- **Read from somewhere else** (FR-004), in prose: a value shaped as a call or a
  lookup (`get_token()`, `settings.API_KEY`), or a name passed on under itself
  (`api_key=api_key`).
- **Ordinary documentation**, in prose only, unquoted values only: a first word
  that opens a sentence (`Token: see below`) when more words follow, and a type
  name (`password: str`). `password: changeme` stays a credential.
- **Usage lines**: `--token TOKEN`, and `--token` followed by a sentence word.
- **Placeholder forms**: a leading `Bearer`, `Basic` or `Token` is set aside
  before the value is judged; bind markers (`?`, `:name`, `$1`); a short prefix
  and mask (`sk-...`).
- **Added detection**: `DB_PASS`, `SMTP_PASS` and similar, in code and prose.

Known misses, to be stated in the stage 5 documentation:

- in code, an unquoted value in a comment or docstring;
- a value on the line after its name;
- positional arguments, such as `set_password("...")`;
- a credential in a table cell or a CSV column, named only by the column
  header or the neighbouring cell (found in stage 4; matters most for
  spreadsheets);
- a password that reads as a variable reference (`$Word`), a type name, or a
  sentence opener followed by more words;
- a real secret written as a route-like path under a token or key name, or as a
  plain word under a name that reads as a field name.

Known false positive: a label under a credential name in code, such as
`password: "Password"`.

## R11. Owner rulings on detection (2026-12-26)

**Developed after the first screened run** of the two pinned repositories, so
any later result on them is development-informed regression evidence, not
independent evidence. Policy version 2. Configuration files are unchanged.

- **Route paths (D1).** Under a password or secret name, a path is not a
  credential when it starts with `/` (or follows a host), has two or more
  segments, every segment is lower-case words, a version or a route parameter,
  and one segment names the subject (password, secret, token, credential, auth,
  login). This replaces the earlier pair that counted
  `password = "/api/auth/refresh"` as a credential.
- **Ordinary prose (D1).** A sentence (five or more words with a sentence
  opener) under a name that does not mean a password; in prose, a type
  expression (`Optional[str`), and, after a colon under such a name, a plain
  word followed by two more words or a word that is itself the next label.
  Passwords are excluded because a passphrase is a sentence.
- **Illustrative addresses (D1).** User information made of the words for
  themselves (`user` or `username`, and `password`, `pass`, `secret` or the
  like), either both in capitals or with a placeholder host (`host`, an
  `example.com` address). `user:pw@127.0.0.1` would work as written and is
  still a credential.
- **Mechanism identifiers (D2).** `LDAP`, `OIDC`, `SAML`, `SSO`, `OAuth`,
  `OAuth2`, `OpenID`, `Kerberos`, `NTLM` and `REVERSE_PROXY`, in their usual
  capitals. `ldap` stays a value: it can be a password.
- **Found while testing:** in code, a quoted value inside a string that is
  itself assigned was never detected. It is listed with the known misses.

## R12. Tables and the three remaining false positives (2026-12-26)

Also developed after seeing results on the two pinned repositories
(development-informed). Policy version 3.

- **Tables (#629).** The converter turns CSV, XLSX, DOCX and HTML tables into
  Markdown pipe tables (checked with docling 2.77.0 on made-up files, including
  a semicolon-separated CSV), so one rule over pipe tables in the prose profile
  covers them. The first row with more than a title in it names the columns. A
  label is at most three plain words. Passwords take any one-word value; tokens
  and keys also need eight characters with letters and digits, because tables of
  tokens hold ordinary words. Types, yes and no, and descriptions of several
  words are not values.
- **Enumeration member.** `PASSWORD: "password"` only when at least two
  adjacent members for other things are also named after their own values.
  Alone, or beside one such member, it is a working default.
- **Interpolated query value.** `?token={data['name']}` is an expression.
- **Built value.** `"bad-" + NAME` under a token or key name, where the literal
  is letters and separators. Never under a password name.

**The lost Mealie question (M4)** is not a detector error. It needs
`db_providers.py` and `settings.py`, each withheld for one line that sets a
working default password (`"mealie"` for Postgres, `"MyPassword"` for the first
administrator). The specification withholds both.

## R13. The six assessed gaps (2026-12-26)

Policy version 4. The owner asked for gaps B1 to B6 of the
[assessment](/DOCS/test_results/2026-12-26-548-detection-gap-assessment.md) to be
closed, for literals to be told from variable references and illustrative
placeholders, and for the work to stay bounded: practical protection, not a data
loss prevention system. Only the forms listed there were added.

- **Stand-ins.** In the new contexts (comments, commands, headers, address user
  names), `your-…`, `…-here` and capitalised names such as `YOUR_TOKEN` or
  `DB_PASSWORD` say what to put there. Elsewhere FR-025's forms are unchanged.
- **Comments.** An unquoted value counts when assigned with `=` and ending the
  line, when it looks generated, or under a password name when it ends the line
  or holds a digit or symbol. Names such as `db_password` or
  `settings.api_key` are references.
- **Bare `pass`.** Only the whole name, never a digit value, never its own status
  word, and in prose after a colon only a value with a digit or symbol that ends
  the line. The first run of this policy withheld two reports for the words
  "pass: …" in a sentence.
- **Uploads.** Judged by file name; a secret-looking name is refused with
  `credential_detected` (FR-009's one reason).
- **Lines.** A line ending in `(` or `\` is read with what follows, up to eight
  lines.

