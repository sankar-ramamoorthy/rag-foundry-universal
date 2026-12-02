# Coverage and listing cost for #462

On December 2, 2026 the [read-only diagnostic](/scripts/source_length_assessment_462.py) sampled the first ten single-owner, completed repositories ordered by UUID on the configured Foundry development database. Each row below is one currently retained generation. Three had no matching file identities. Older-format rows are represented; superseded generations are outside the reader's contract. This ordered convenience sample cannot estimate fleet-wide prevalence.

| Repository | Generation | Readable | Verified nonempty | Empty | Unknown | Unavailable | Baseline / projected ms |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 15f342ab-984c-5727-952c-513b25320d92 | c142f7d1-f473-4731-a33e-b0e7431e7b8d | 392 | 0 | 79 | 313 | 119 | 12.71 / 13.33 |
| 2dd9827e-3682-5d60-bbb1-973c235b6294 | 85085698-8251-4471-9bd2-4101f8af471e | 66 | 0 | 3 | 63 | 249 | 6.75 / 7.66 |
| 3dc7d205-cb30-4d30-ae01-a45bdd4b4df0 | 3dc7d205-cb30-4d30-ae01-a45bdd4b4df0 | 0 | 0 | 0 | 0 | 0 | 3.38 / 3.74 |
| 4a0af55f-b7d2-5206-9881-f164e29f324c | a11910a7-88d9-4e0a-85ac-e1b4df68c74f | 2013 | 0 | 5 | 2008 | 392 | 49.66 / 48.72 |
| 4f76a36f-caf8-5532-9ee2-977ec412ed6c | 128c494e-0aae-4e1d-81d0-b7e52f2006b1 | 1050 | 0 | 48 | 1002 | 246 | 29.19 / 29.49 |
| 520a1d74-1784-561c-a37e-effc32c8fc95 | 046c6d19-baff-4f1e-912c-2734e9797914 | 143 | 0 | 6 | 137 | 135 | 17.61 / 10.29 |
| 540f2ca8-8695-5f24-97a4-60095e65d45f | 18390736-551d-4750-9bf7-1c0a6ab70794 | 1846 | 1846 | 0 | 0 | 907 | 40.00 / 40.37 |
| 58117cdb-ba7f-4e23-8554-e96f16f7cad1 | 58117cdb-ba7f-4e23-8554-e96f16f7cad1 | 0 | 0 | 0 | 0 | 0 | 2.87 / 3.22 |
| 74d5e027-0345-4f22-8671-8756c7352fd0 | 74d5e027-0345-4f22-8671-8756c7352fd0 | 0 | 0 | 0 | 0 | 0 | 4.85 / 4.62 |
| 7da95a1b-11dc-5f74-8d3b-fabe24489ad7 | eb171cd9-2c25-4d86-a7f9-96664435c740 | 1045 | 1015 | 30 | 0 | 682 | 20.19 / 19.06 |

Independent SQL LF counts matched all 40 checked verified nonempty files (up to 20 per generation, at most 64 KiB each). Empty source was identified via zero stored bytes. Timings are client-side medians of five alternating pairs fetching up to 51 metadata rows in one read-only repeatable-read snapshot. They include network time and do not establish cold-cache or concurrent-load performance.

**Decision.** Project the stored whole-module range and existing byte-length expression in the fenced listing. Both range-bearing generations had known counts for every readable file. The five remaining file-bearing generations lacked ranges on every nonempty readable file. Adding a second ingestion-time count would duplicate known counts on future writes and still require a backfill or rebuild for existing unknowns. This release keeps legacy unknowns nullable, uses the existing range on normal ingestion and reuse, and introduces no migration, separate metadata write, or full-text scan on the listing path. No backfill was performed.
