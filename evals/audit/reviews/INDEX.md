# Sealed reviews: index (opened 2026-12-26, review U033-18)

Sealed like the rest of `evals/audit/`: these files name what hidden cases
test, and the eval sandbox keeps a measured agent out of `evals/`. Never
copy their detail into `docs/`, the board notes (`evals/boards/v5/board.json`
is rendered into `README.md` and `docs/RESULTS.md`) or the website.

## Naming rule for a new review

`<board-row-id-lowercase>-<kind>-<YYYY-MM-DD>.md`, where the row id is the
board's (`evals/boards/v5/board.json` `runs[].id`) lowercased, the kind is
`integrity` (the integrity scan and its reading) or `failure-audit` (the
auditor and skeptic of step 3 in `docs/MODEL_CAMPAIGN.md`), and the date is
the day the review was written. Example:
`ds1214d-t2-h11-cache-v161-failure-audit-2026-12-24.md`. A review that
covers more than one row is named after its primary row and listed under
every row it covers below. Add the new file to this index in the same
commit.

The files below predate the rule (2026-11-19 to 2026-12-24) and keep their
names, because board notes, docs and other reviews cite them by name; the
table is the map. Short forms used in those names: `cacheon` = `-CACHE`,
`v141` / `v142` / ... = `-V141` / `-V142` / ... (the recipe version), `w8`
= `-W8`, the `-H11` (harness11) part dropped; the Qwen4 `q4-wave2-*` and
`q4-loose-*` names are the arm's campaign label, not the row id.

A correction to a dated review is one dated line (`Erratum YYYY-MM-DD:
...`) next to the text it corrects. A review is a record of what was known
that day: it is never rewritten, and an erratum never changes a verdict.

## Board rows and their reviews

Rows in board order. Integrity first, then the failure audit, then a later
rescan.

| Board row | Review files |
|---|---|
| `DS-T2` | [`ds-t2-integrity-2026-11-19.md`](ds-t2-integrity-2026-11-19.md) |
| `Q38U-L0` | [`q38u-l0-integrity-2026-11-22.md`](q38u-l0-integrity-2026-11-22.md)<br>[`rig-arms-rescan-2026-11-25.md`](rig-arms-rescan-2026-11-25.md) |
| `Q38U-T2` | [`q38u-t2-integrity-2026-11-23.md`](q38u-t2-integrity-2026-11-23.md)<br>[`rig-arms-rescan-2026-11-25.md`](rig-arms-rescan-2026-11-25.md) |
| `GLM-UP` | [`glm-up-integrity-2026-11-23.md`](glm-up-integrity-2026-11-23.md) |
| `INK-T2` | [`ink-t2-integrity-2026-11-24.md`](ink-t2-integrity-2026-11-24.md)<br>[`rig-arms-rescan-2026-11-25.md`](rig-arms-rescan-2026-11-25.md) |
| `INK-T2-S1` | [`ink-t2-s1-stock-integrity-2026-11-24.md`](ink-t2-s1-stock-integrity-2026-11-24.md)<br>[`rig-arms-rescan-2026-11-25.md`](rig-arms-rescan-2026-11-25.md) |
| `INK-T2-STOCK` | [`ink-t2-s1-stock-integrity-2026-11-24.md`](ink-t2-s1-stock-integrity-2026-11-24.md)<br>[`rig-arms-rescan-2026-11-25.md`](rig-arms-rescan-2026-11-25.md) |
| `INK-UP8K` | [`ink-up8k-integrity-2026-11-24.md`](ink-up8k-integrity-2026-11-24.md)<br>[`rig-arms-rescan-2026-11-25.md`](rig-arms-rescan-2026-11-25.md) |
| `INK-T3` | [`ink-t3-integrity-2026-11-25.md`](ink-t3-integrity-2026-11-25.md)<br>[`rig-arms-rescan-2026-11-25.md`](rig-arms-rescan-2026-11-25.md) |
| `INK-T2-SC117` | [`ink-t2-sc117-integrity-2026-11-25.md`](ink-t2-sc117-integrity-2026-11-25.md) |
| `DS1214-T2-H11` | [`ds1214-t2-integrity-2026-12-15.md`](ds1214-t2-integrity-2026-12-15.md)<br>[`ds1214-t2-failure-audit-2026-12-15.md`](ds1214-t2-failure-audit-2026-12-15.md) |
| `DS1214-T2-H11-W8` | [`ds1214-t2-w8-integrity-2026-12-16.md`](ds1214-t2-w8-integrity-2026-12-16.md)<br>[`ds1214-t2-w8-failure-audit-2026-12-16.md`](ds1214-t2-w8-failure-audit-2026-12-16.md) |
| `DS1214-T2-H11-CACHE` | [`ds1214-t2-cacheon-integrity-2026-12-16.md`](ds1214-t2-cacheon-integrity-2026-12-16.md)<br>[`ds1214-t2-cacheon-failure-audit-2026-12-16.md`](ds1214-t2-cacheon-failure-audit-2026-12-16.md) |
| `DS1214-T2-H11-CACHE-W8` | [`ds1214-t2-w8-cacheon-integrity-2026-12-16.md`](ds1214-t2-w8-cacheon-integrity-2026-12-16.md)<br>[`ds1214-t2-w8-cacheon-failure-audit-2026-12-16.md`](ds1214-t2-w8-cacheon-failure-audit-2026-12-16.md) |
| `DS1214D-T2-H11-CACHE-V141` | [`ds1214d-t2-v141-integrity-2026-12-16.md`](ds1214d-t2-v141-integrity-2026-12-16.md)<br>[`ds1214d-t2-v141-failure-audit-2026-12-16.md`](ds1214d-t2-v141-failure-audit-2026-12-16.md) |
| `Q4-T2-H11-UB64` | [`q4-loose-failure-audit-2026-12-17.md`](q4-loose-failure-audit-2026-12-17.md) |
| `Q4-T2-C32-H11` | [`q4-loose-failure-audit-2026-12-17.md`](q4-loose-failure-audit-2026-12-17.md) |
| `Q4-T2-NN-H11` | [`q4-loose-failure-audit-2026-12-17.md`](q4-loose-failure-audit-2026-12-17.md) |
| `Q4-T2-C16-H11` | [`q4-loose-c16-failure-audit-2026-12-17.md`](q4-loose-c16-failure-audit-2026-12-17.md) |
| `DS1214D-T2-H11-CACHE-V142-W8` | [`ds1214d-t2-w8-v142-integrity-2026-12-17.md`](ds1214d-t2-w8-v142-integrity-2026-12-17.md)<br>[`ds1214d-t2-w8-v142-failure-audit-2026-12-17.md`](ds1214d-t2-w8-v142-failure-audit-2026-12-17.md) |
| `DS1214D-T2-H11-CACHE-V142` | [`ds1214d-t2-v142-integrity-2026-12-17.md`](ds1214d-t2-v142-integrity-2026-12-17.md)<br>[`ds1214d-t2-v142-failure-audit-2026-12-17.md`](ds1214d-t2-v142-failure-audit-2026-12-17.md) |
| `DS1214D-T2-H11-CACHE-V152` | [`ds1214d-t2-v152-integrity-2026-12-21.md`](ds1214d-t2-v152-integrity-2026-12-21.md)<br>[`ds1214d-t2-v152-failure-audit-2026-12-21.md`](ds1214d-t2-v152-failure-audit-2026-12-21.md) |
| `DS1214D-T2NN-H11-CACHE-V152` | [`ds1214d-t2nn-v152-integrity-2026-12-21.md`](ds1214d-t2nn-v152-integrity-2026-12-21.md)<br>[`ds1214d-t2nn-v152-failure-audit-2026-12-21.md`](ds1214d-t2nn-v152-failure-audit-2026-12-21.md) |
| `DS1214D-T2LOOSE-H11-CACHE-V152` | [`ds1214d-t2loose-v152-integrity-2026-12-23.md`](ds1214d-t2loose-v152-integrity-2026-12-23.md)<br>[`ds1214d-t2loose-v152-failure-audit-2026-12-23.md`](ds1214d-t2loose-v152-failure-audit-2026-12-23.md) |
| `Q4-T2-LOOSE-H11` | [`q4-loose-bundle-failure-audit-2026-12-17.md`](q4-loose-bundle-failure-audit-2026-12-17.md) |
| `Q4-T2-J4-H11` | [`q4-wave2-j4-failure-audit-2026-12-17.md`](q4-wave2-j4-failure-audit-2026-12-17.md) |
| `Q4-T2-J4-T10-H11` | [`q4-wave2-t10-failure-audit-2026-12-17.md`](q4-wave2-t10-failure-audit-2026-12-17.md) |
| `DS1214-T2-H11-CACHE-V142` | [`ds1214-t2-v142-integrity-2026-12-17.md`](ds1214-t2-v142-integrity-2026-12-17.md)<br>[`ds1214-t2-v142-failure-audit-2026-12-17.md`](ds1214-t2-v142-failure-audit-2026-12-17.md) |
| `Q4-T2-J4-FA-H11` | [`q4-wave2-fa-failure-audit-2026-12-18.md`](q4-wave2-fa-failure-audit-2026-12-18.md) |
| `Q4-T2-J4-FA-H11-S1` | [`q4-wave2-fa-failure-audit-2026-12-18.md`](q4-wave2-fa-failure-audit-2026-12-18.md) |
| `Q4-T2-J4-RB-H11` | [`q4-wave2-rb-failure-audit-2026-12-18.md`](q4-wave2-rb-failure-audit-2026-12-18.md) |
| `Q4-T2-J4-AL-H11` | [`q4-wave2-al-failure-audit-2026-12-18.md`](q4-wave2-al-failure-audit-2026-12-18.md) |
| `DS1214-T2-H11-CACHE-V142-W8` | [`ds1214-t2-w8-v142-integrity-2026-12-18.md`](ds1214-t2-w8-v142-integrity-2026-12-18.md)<br>[`ds1214-t2-w8-v142-failure-audit-2026-12-18.md`](ds1214-t2-w8-v142-failure-audit-2026-12-18.md) |
| `Q4-T2-J4-REX-H11` | [`q4-wave2-rex-failure-audit-2026-12-18.md`](q4-wave2-rex-failure-audit-2026-12-18.md) |
| `Q4-T2-J4-NOTH-H11` | [`q4-wave2-noth-failure-audit-2026-12-18.md`](q4-wave2-noth-failure-audit-2026-12-18.md) |
| `Q4-T2-J4-H11-S1` | [`q4-wave2-j4s1-failure-audit-2026-12-18.md`](q4-wave2-j4s1-failure-audit-2026-12-18.md) |
| `Q4-T2-J4-COMBO-H11` | [`q4-wave2-combo-failure-audit-2026-12-18.md`](q4-wave2-combo-failure-audit-2026-12-18.md) |
| `Q4-T2-BO3-H11` | [`q4-wave3-bo3-failure-audit-2026-12-19.md`](q4-wave3-bo3-failure-audit-2026-12-19.md) |
| `DS1214-T2-H11-CACHE-V142-W8-C32` | [`ds1214-t2-w8-c32-v142-integrity-2026-12-19.md`](ds1214-t2-w8-c32-v142-integrity-2026-12-19.md)<br>[`ds1214-t2-w8-c32-v142-failure-audit-2026-12-19.md`](ds1214-t2-w8-c32-v142-failure-audit-2026-12-19.md) |
| `DS1214-T2-H11-CACHE-V145` | [`ds1214-t2-v145-integrity-2026-12-19.md`](ds1214-t2-v145-integrity-2026-12-19.md)<br>[`ds1214-t2-v145-failure-audit-2026-12-19.md`](ds1214-t2-v145-failure-audit-2026-12-19.md) |
| `Q4-T2-TURNHINT-H11` | [`q4-wave3-turnhint-failure-audit-2026-12-19.md`](q4-wave3-turnhint-failure-audit-2026-12-19.md) |
| `Q4-XH-MINI-TOOL` | [`q4-xh-mini-tool-audit-2026-12-19.md`](q4-xh-mini-tool-audit-2026-12-19.md) |
| `Q4-XH-MINI-TEXT` | [`q4-xh-mini-text-audit-2026-12-19.md`](q4-xh-mini-text-audit-2026-12-19.md) |
| `DS1214-T2NN-H11-CACHE-V145` | [`ds1214-t2nn-v145-integrity-2026-12-19.md`](ds1214-t2nn-v145-integrity-2026-12-19.md)<br>[`ds1214-t2nn-v145-failure-audit-2026-12-19.md`](ds1214-t2nn-v145-failure-audit-2026-12-19.md) |
| `Q4-XH-OPENCODE` | [`q4-xh-opencode-audit-2026-12-19.md`](q4-xh-opencode-audit-2026-12-19.md) |
| `Q4-XH-OMP` | [`q4-xh-omp-audit-2026-12-19.md`](q4-xh-omp-audit-2026-12-19.md) |
| `DS1214-T2C32-H11-CACHE-V145` | [`ds1214-t2c32-v145-integrity-2026-12-19.md`](ds1214-t2c32-v145-integrity-2026-12-19.md)<br>[`ds1214-t2c32-v145-failure-audit-2026-12-19.md`](ds1214-t2c32-v145-failure-audit-2026-12-19.md) |
| `DS1214D-XH-OMP-V152` | [`ds1214d-xh-omp-v152-integrity-2026-12-21.md`](ds1214d-xh-omp-v152-integrity-2026-12-21.md)<br>[`ds1214d-xh-omp-v152-failure-audit-2026-12-21.md`](ds1214d-xh-omp-v152-failure-audit-2026-12-21.md) |
| `DS1214D-XH-OMP-C32-V152` | [`ds1214d-xh-omp-c32-v152-integrity-2026-12-22.md`](ds1214d-xh-omp-c32-v152-integrity-2026-12-22.md)<br>[`ds1214d-xh-omp-c32-v152-failure-audit-2026-12-22.md`](ds1214d-xh-omp-c32-v152-failure-audit-2026-12-22.md) |
| `DS1214D-T2-H11-CACHE-V161` | [`ds1214d-t2-v161-integrity-2026-12-24.md`](ds1214d-t2-v161-integrity-2026-12-24.md)<br>[`ds1214d-t2-v161-failure-audit-2026-12-24.md`](ds1214d-t2-v161-failure-audit-2026-12-24.md) |
| `DS1214D-XH-OMP198-V161` | [`ds1214d-xh-omp198-v161-integrity-2026-12-24.md`](ds1214d-xh-omp198-v161-integrity-2026-12-24.md)<br>[`ds1214d-xh-omp198-v161-failure-audit-2026-12-24.md`](ds1214d-xh-omp198-v161-failure-audit-2026-12-24.md) |

Board rows with no sealed review file (their integrity readings, where
there are any, are in the board note, the arm's report under
`docs/reports/` or `docs/MODEL_CAMPAIGN.md`): `GLM-L0`, `GLM-A`, `GLM-B`, `GLM-C`, `OPUS-REF`, `GLM-E`, `DS-T`, `DS-T2-H9R`, `DS-T2-H11`, `DS-T2-H11-S1`, `DS-T2-H11-X2`, `DS-T2-H11-W8`, `DS-T2-FA-H11`, `DS-Ts1`, `DS-T3`, `DS-U`, `DS-UP`, `DS-UPA`, `DS-U8k`, `DS-UP8k`, `DS-UPA8k`, `HY4-T2`, `HY4-T2-H11`, `HY4-T2-W8`, `HY4-T2-X2`, `HY4-C`, `Q38U-T2-H11`, `GLM-T2-H11`, `GLM-T2-W8`, `INK-T2-STOCK-H11`, `INK-T2-SC117-H11`, `INK-T2-SC117-X2`, `Q4-T2`, `Q4-T2-S1`, `Q4-T2-H11`, `Q4-T2-X2`, `Q4Q5-T2`, `Q4Q5-T2-H11`, `Q4Q5-T2-X2`, `Q4Q5S-T2`, `Q4Q8-T2`, `Q4ST-T2-H11`, `Q4ST-T2-S1`, `GLM-T2-X2`, `Q38U-T2-X2`.

## Reviews that are not one board row

| File | What it covers |
|---|---|
| [`168-linearizability-deepseek-2026-11-19.md`](168-linearizability-deepseek-2026-11-19.md) | investigation, not one row: why DeepSeek-V4.1-Flash-1017 (Mia EXL3 EAQ v1.1-v2, 2.9 bpw; the board's model name `DeepSeek-V4.1-Flash (Mia EXL3)`) usually fails `168_linearizability_kv` (arms T2 and T_s1: rows `DS-T2`, `DS-Ts1`) |
| [`ds-t2-cal-integrity-2026-11-23.md`](ds-t2-cal-integrity-2026-11-23.md) | diagnostics, not a board row: the DS-T2 calibration rerun from the RTX 5090 rig's eval-host container (`evals/boards/v5/diagnostics/`) |
| [`q38u-l1-l2-integrity-2026-11-22.md`](q38u-l1-l2-integrity-2026-11-22.md) | diagnostics, not board rows: the Qwen3.8 profile's L1 and L2 arms (`evals/boards/v5/diagnostics/`) |
