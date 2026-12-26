---
title: "Secret screening evaluation protocol (#548, stage 0)"
date: 2026-12-25
type: evaluation
status: accepted
tags: [evaluation, security, screening, issue-548, mealie]
related:
  - "[Secret screening specification](/specs/026-secret-screening/spec.md)"
  - "[Implementation plan](/specs/026-secret-screening/plan.md)"
  - "[ADR-054: evaluation dataset isolation](/DOCS/adr/ADR-054-evaluation-dataset-isolation-and-generalization.md)"
---

# Secret screening evaluation protocol

**Status: approved by the owner and frozen on 2026-12-25, before any screening
was implemented.** Nothing is screened yet.

**What this suite is: a targeted development regression evaluation.** The
questions were chosen knowing which files the prediction withheld, and FR-025's
cases were prompted by matches in these repositories. It is **not** independent
held-out validation evidence and must not be reported as such.

## Question

What evidence does withholding whole files remove from repository intelligence?

## Frozen inputs

- Questions and expected evidence: [questions.json](/DOCS/evaluations/548-screening/questions.json),
  nine for Mealie and eight for this repository.
- Pinned commits: Mealie `1624c22bf70988c7fe404ad586e2f9689f77748d`, this
  repository `643d9c183ff2a948b9e394a2f7bb2d1a16c9d8da`.
- Judge: [judge.py](/DOCS/evaluations/548-screening/judge.py).
- Graph loss: [degradation.py](/DOCS/evaluations/548-screening/degradation.py).

A change to any of these is a dated amendment made before the screened arm is
run. [FROZEN.sha256](/DOCS/evaluations/548-screening/FROZEN.sha256) records the
questions, expected evidence and both scripts; `tests/test_548_frozen_evaluation.py`
fails if they change.

## Questions

Full paths are in `questions.json`.

### Mealie

| ID | Question | Expected evidence (symbol, or call) |
| --- | --- | --- |
| M1 | How are password reset tokens created, looked up and used? | `PasswordResetService.reset_password` → `PasswordResetService._get_valid_token`; `PasswordResetService.generate_reset_token` → `PasswordResetService._delete_user_tokens`; `AllRepositories.tokens_pw_reset` |
| M2 | How is a user authenticated against LDAP? | `get_auth_provider` → `LDAPProvider`; `LDAPProvider.authenticate` → `LDAPProvider.get_user`; `LDAPProvider.get_user` → `LDAPProvider.search_user` |
| M3 | What happens when the OpenID Connect callback is received? | `oauth_callback` → `OpenIDProvider`; `OpenIDProvider.authenticate`; `oauth_callback` → `set_session_cookie` |
| M4 | How is the PostgreSQL connection address built? | `db_provider_factory` → `PostgresProvider`; `PostgresProvider.db_url`; `AppSettings.DB_URL` |
| M5 | What does registering a new user do? | `RegistrationController.register_new_user` → `RegistrationService`; `RegistrationService.register_user` → `RegistrationService._create_new_user`; `AllRepositories.users` |
| M6 | How is a long-lived API token created for a user? | `UserApiTokensController.create_api_token`; `create_access_token`; `AllRepositories.api_tokens` |
| M7 | How is a new recipe created and given its defaults? | `RecipeService.create_one` → `RecipeService._recipe_creation_factory`; `AllRepositories.recipes` |
| M8 | How are a recipe's ingredients added to a shopping list and merged? (control) | `ShoppingListService.add_recipe_ingredients_to_list` → `ShoppingListService.bulk_create_items`; `ShoppingListService.bulk_create_items` → `ShoppingListService.can_merge`; `ShoppingListService.bulk_create_items` → `ShoppingListService.merge_items` |
| M9 | How does username and password sign-in choose a provider and issue a session? | `get_token` → `get_auth_provider`; `get_token` → `set_session_cookie`; `CredentialsProvider.authenticate` |

### This repository

| ID | Question | Expected evidence (symbol, or call) |
| --- | --- | --- |
| F1 | How is a credential removed from a repository address, and how is that tested? | `strip_credentials` → `_strip_url`; `ingest_repo` → `build_repo_id`; `test_credential_is_removed` |
| F2 | How does the model service keep endpoint credentials out of its endpoint listing? | `ModelRegistry.describe_endpoints`; `ModelRegistry.endpoint_auth_headers`; `test_describe_endpoints_reports_configured_but_never_the_key` |
| F3 | What does the investigation preflight check before the gate is used? | `main` → `Preflight`; `main` → `run`; `Preflight.check_capture_off` |
| F4 | How is a per-run evidence pass created and verified, and is it kept out of logs? | `verify` → `_mac`; `create`; `test_a_refused_read_does_not_log_the_pass` |
| F5 | When may a repeated ingestion reuse stored vectors? (control) | `_resolve_reuse_eligibility` → `generation_config_versions`; `_resolve_reuse_eligibility` → `file_content_hashes` |
| F6 | How does configuration screening decide to withhold a file, and how is it tested? | `find_credential` → `_value_rule`; `collect_configuration` → `_read`; `test_a_screening_failure_withholds_the_file` |
| F7 | How does the OpenAI-compatible route treat credentials written into a provider address? | `_userinfo`; `test_a_key_beats_credentials_in_the_address` |
| F8 | How is a source range read from a stored repository? (control) | `read_source`; `read_source` |

## Judging rule

An evidence item is a symbol or a call relationship. It is reachable in an arm
when the graph built in that arm holds it; a withheld file contributes no
symbols and no relationships. A question is **reachable** (all items),
**partial** (some) or **lost** (none). No model answers are compared: that needs
separate authorisation.

Arm A is current ingestion. Arm B is the implemented screening, with the judge
given the files listed in the generation's gap report. There is no pass
threshold for questions: the owner judges the losses. The spec's own criteria
(planted credentials, SC-003, SC-004, SC-008) are unchanged.

## Baseline (arm A), measured

All 17 questions are reachable.

| | Mealie | This repository |
| --- | --- | --- |
| Code files | 1,287 | 728 |
| Call relationships | 23,438 | 33,543 |

The graph was built offline with the ingestion graph builder. No database,
embedding or model was used, so persistence and retrieval are not measured.

## Prediction for arm B, not a result

A rough stand-in for the planned source-code profile (literal values only) was
used to choose questions. It is not the implementation.

| | Mealie | This repository |
| --- | --- | --- |
| Code files withheld | 40 (3.1%) | 41 (5.6%) |
| Of those, not tests | 15 | 9 |
| Markdown files withheld | 5 of 50 | 12 of 575 |
| Call relationships lost | **14%** | 13% |
| Call relationships, net change | -9% | -13% |
| Questions reachable / partial / lost | 2 / 5 / 2 | 2 / 5 / 1 |

**Correction recorded 2026-12-25:** Mealie loses **14%** of its call
relationships. The 9% reported earlier is the net figure: calls retargeted to
placeholders offset part of the loss.

What this suggests, to be checked in stage 6:

- **This repository would pass the 5% owner-review trigger** of SC-004.
- **Some ordinary code is withheld.** In Mealie, `PK_TOKEN = "token"`, a column
  name, withholds `repository_factory.py`, the factory for every repository
  class. Some other matches are URL paths held in names such as `shareToken`.
  Others, including some in the login and PostgreSQL configuration files, look
  like default or marker passwords, which the spec treats as credentials by
  design.
- Most lost call relationships start inside withheld tests and test helpers.

The rules must not be tuned to these questions (ADR-054). The questions were
chosen knowing the predicted files, because the spec requires some whose evidence
lies in withheld files.

This prediction was made before the owner's ruling on context (spec 026 FR-025)
and does not apply it.

## Graph degradation

Withholding is measured twice: the files withheld, by class, and what the graph
loses. `degradation.py` reports, for each repository, entities and relationships
by type in both arms, relationships lost, those lost **by files that are still
stored**, those that appear only in the screened arm, and stored files left
without declarations. A net change in a relationship count is not enough on its
own, as the predicted list shows:

| Predicted list, not a result | Mealie | This repository |
| --- | --- | --- |
| Entities | 20,934 to 19,703 | 25,792 to 23,893 |
| Call relationships lost | 3,197 (14%) | 4,358 (13%) |
| Of those, made by files still stored | 1,031 | 64 |
| Net change in call relationships | -2,166 (9%) | -4,294 (13%) |

A call or import from a stored file into a withheld file is not dropped. It is
retargeted to an `EXTERNAL_SYMBOL` or `EXTERNAL_MODULE` placeholder, so the
graph then describes the repository's own code as external. Stage 3 must report
these as a consequence of withholding, and must not present a withheld internal
target as a positively established external dependency (spec 028 FR-050).

## Isolation

The frozen questions, lists of withheld files and results from the pinned
repositories are not used to develop the rules, which are developed against the
planted corpus (spec 026 research R9). The categories of FR-025 were prompted by
matches seen in these repositories during planning, so their results for those
cases are not independent evidence that the rules generalise.

## Owner rulings, 2026-12-25

- No blanket exemptions for words such as `token` or for URL paths; detection
  judges context (FR-025). A detected credential still withholds the whole file.
- An explicit placeholder such as `<your-password>` does not withhold on that
  basis alone. A generic literal such as `token` is assessed in context.
  `changeme` used as a password or credential is detected. Ordinary
  documentation and URL path components are not detected for their words alone.
  Configuration screening keeps its protections.
- The 17 questions, expected evidence, judging rule and pinned commits are
  approved as a targeted development regression suite, not held-out validation.
