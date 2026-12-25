# Review checklist and resolution matrix: spec 031

| Review finding (2026-12-25) | Resolved in |
|---|---|
| OD1 interactive confirmation, limit stated, no OS authentication | FR-002, FR-004; ADR-063 decision 1 |
| OD2 no network exposure; SSH tunnel assessed separately | plan.md, Windows connectivity |
| OD3 legacy compatibility, doctor warns, strict store | FR-012, FR-053, FR-090 |
| OD4 client binding, not authentication | FR-044; ADR-063 decision 4 |
| No milestones; constitution retained | roadmap AG1-UX |
| `list_declarations` under content; file-scoped vs repository-wide | FR-031; spec 028 amendment |
| Alias restriction applies everywhere | FR-040 to FR-042, FR-052, SC-S7; FR-018 (alias never reused) |
| Audit record written, store update fails | FR-061 to FR-063, SC-S6 |
| In-flight revocation; delivered evidence not recallable | FR-025, FR-026, SC-U5 |
| Criteria: redeployment, upgrade, three repositories, client setup | SC-U8, SC-U9, SC-U3, SC-U7 |
| 0a, 0b, 0c preserved; one verified release | plan.md, Release gate |
| Exact tool counts; pilot evidence preserved | FR-033; specs 027 and 028 amendments; plan.md |
| Local store retry vs FR-027 | FR-017; spec 027 amendment |
| FR-029 allow-list preserved | FR-054; spec 027 amendment |
| Existing contracts, checks, cursors, provenance, limits, budgets | FR-093, FR-045 |
| ADR acceptance vs operational activation | spec 031 Activation; ADR-063 Activation |
| Authorization vs immutable snapshot; no silent advance | Terms, FR-024; ADR-063 decision 2 |
| Discovery within the registration's effective scope | FR-040; ADR-063 decision 4 |
| Human grant is not authenticated presence | FR-004; ADR-063 decision 1 |
| Revocation cannot recall evidence | FR-026; ADR-063 Consequences |
| T080 and investigation quality kept separate | roadmap AG1-UX |
| `--any-client` needs explicit confirmation when it expands an approval (acceptance condition) | FR-046, FR-044 (renewal keeps the binding), SC-S8 |

- [x] Owner accepts spec 031, plan and ADR-063 (2026-12-25)
