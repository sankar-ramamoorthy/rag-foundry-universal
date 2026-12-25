# T070: operator deployment (2026-12-25)

The owner deployed. The read-only checks below were run on the deployment host on
2026-12-25 at 16:16 UTC, at the owner's request.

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

`--stage integrated`: **passed, 23 of 23, exit 0**, `repository list: none`.

`--stage infrastructure`: **did not pass, exit 1**. 17 checks passed; `membership`
failed, because the stage requires that no runtime is attached and the runtime was
left running. Detaching it changes the deployment, so it was not done. The network
was inspected instead: it holds the gate and PeriAgent only. No passing
infrastructure run after the removal is on record. The plan asks for a preflight
pass; the runbook asks for both stages, so this is a gap against the runbook.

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
