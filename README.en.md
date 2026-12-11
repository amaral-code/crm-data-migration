# Data migration and quality for Salesforce · NovaTech

[![CI](https://github.com/amaral-code/crm-data-migration/actions/workflows/ci.yml/badge.svg)](https://github.com/amaral-code/crm-data-migration/actions/workflows/ci.yml) [![Release](https://github.com/amaral-code/crm-data-migration/actions/workflows/release.yml/badge.svg)](https://github.com/amaral-code/crm-data-migration/actions/workflows/release.yml) [![Versão](https://img.shields.io/github/v/release/amaral-code/crm-data-migration)](https://github.com/amaral-code/crm-data-migration/releases)

[Português](README.md)

**NovaTech's record migration into Salesforce, from the dirty export to a reconciled org.** Clean, deduplicate and transform in Python, load 14,320 records through the Bulk API in relationship order, and prove by counting records and summing money that the org matches the source. Source: the [data generator](https://github.com/amaral-code/novatech-data-generator) (project 01); target: the [sales CRM](https://github.com/amaral-code/crm-sales-cloud-b2b) (project 02).

## Explain it in 1 minute

1. **Problem:** 639 re-entered records with new ids, phones in 4 formats, broken e-mails. Loading as is duplicates customers; deduplicating wrongly is worse, because a real company disappears.
2. **Decision:** deduplicate with business rules that fit in one sentence, not Salesforce duplicate rules or a model; link parent and child by **external id** so the load can be repeated without duplicating; load under a **migration mode** permission that does not switch off any rule for other users.
3. **Engineering:** cleaning that only fixes what is certain, 7 batches parent-before-child, Bulk API 2.0 upserts through the Salesforce CLI, migration mode removed in a `finally`, 95 org-free tests, and a command that **reconciles the org with the source**.
4. **Proof:** 639 duplicates with 100% precision and recall; 14,320 of 14,320 records; **R$ 929,329 of MRR** and the whole funnel matching to the cent, on load day and 8 days later.
5. **What went wrong:** "requested demo" and "attended webinar" loaded as false for all 6,347 leads with no error (pandas 3 does not match 0/1 to `True`/`False` keys). And the robustness test showed the 100% did not hold for mistyped company names: **54% recall**, fixed to 100% without changing anything already in the org.

**Robustness** ([`resultados/robustez_dedup.csv`](resultados/robustez_dedup.csv)): with half of the duplicate accounts given a one-letter typo in the name, the exact key's recall falls to 54.2%; the rule now accepts a name within 1 edit (Damerau-Levenshtein) when state, industry, size and employees match, and recall is back to 100% with no extra wrong pair over 11 seeds. Precision stayed at 100% in every stress test. Still missed: a re-entered account whose employee count was updated (51% recall at 50%). On seed 8, two different companies identical in all five fields merge (97.5% precision); separating them needs a tax id the source lacks.

**Reconciliation:** `python -m migracao conferir --org novatech` is read-only and exits 1 on any difference. On 2026-12-10, 8 days after the load, with other projects writing to the same org: 5 of 5 objects and 7 of 7 business numbers equal.

**Other findings, each with a test:** a NaN key that merged every contact with an invalid e-mail (87.6% precision); a US phone turned Brazilian; a CRM Content licence limit on new users; 5 leads flagged by Salesforce's fuzzy duplicate rule that the answer key proves are different people (re-sent via REST with `allowSave`); demo/webinar fixed by a bulk update by Id (600 and 795 leads, matching project 14's model).

## Limits

synthetic source (a real migration measures precision on a hand-reviewed sample); updated employee counts are missed; identical companies merge; reconciliation is valid for load day; converted leads are not migrated as leads.

Decisions and rejected alternatives: [`docs/decisoes.md`](docs/decisoes.md). Runbook: [`docs/runbook.md`](docs/runbook.md) (both in Portuguese).

## License

MIT
