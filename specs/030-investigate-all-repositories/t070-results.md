# T070: operator deployment (2026-12-25)

The owner deployed, and ran both preflight stages after removing the list.

## Deployed

| Part | Revision |
| --- | --- |
| Gate and orchestrator (release `prod-2026-12-25-0837am`) | `77ab11c` |
| Frontend | rebuilt in the same release; its image records no revision |
| PeriAgent | `b0a1c4a` (contract 0.13.0-draft), and the release env file names it |

## Order followed (plan, "Deployment")

| Step | Evidence |
| --- | --- |
| Foundry first, list kept | release record; integrated preflight passed with the list on the old runtime, then 23 of 23 on the new one |
| Runtime next, list kept, tag recorded | env file names `b0a1c4a`, the running image (the #597 mismatch is corrected for this deployment) |
| One Investigate run with the list | 14:58 UTC, a listed repository; evidence was read. It recorded no findings (tool limit) |
| List removed, gate and runtime recreated | list emptied 15:03 UTC; both containers created 15:05 UTC |

## Preflight after removal

The owner detached the runtime, ran the infrastructure stage, recreated the
runtime (2026-12-25 16:35 UTC) and ran the integrated stage.

| Stage | Result |
| --- | --- |
| `infrastructure`, no runtime attached | 18 of 18 checks passed, exit 3 (this stage's passing result) |
| `integrated`, runtime attached | **passed, 23 of 23, exit 0** |

Both reported `repository list: none`.

## Live use with no list

Runs on Mealie, a ready repository that was not on the removed list, read source
evidence from 15:08 UTC on. Two recorded findings with citations (6 and 9), with
two different hosted models.

## What this does not show

- Ingesting a repository **after** the removal and investigating it (AC-01) was
  shown in the isolated run ([T060](t060-results.md)), not on this deployment.
- Refusal of unlisted repositories, rollback and the other negative cases were not
  exercised here.
- Nothing about the quality of answers. Findings cite lines that were read; that
  does not show the lines support the statement.
