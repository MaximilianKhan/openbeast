# Four-Spark operator check · December 30, 2026

The 1214 DERISKED FP8 deployment advertised 16 streams. Each completed
arm reached eight concurrent worker leases and verified all 16 regression
witnesses on the first turn, without repairs. Both schedulers used the same
[deterministic checks](../../scripts/operator_bench.py). Task fingerprint
`b32a0c74e660a87074a1574de666c2498a9309cd5d8f45887e456288dcd4f1d5`.

| Order | Seed | Scheduling | Seconds | Worker completion tokens |
|---|---:|---|---:|---:|
| 1 | 1001 | rolling | 21.92 | 4,247 |
| 2 | 1001 | fixed | 23.81 | 4,237 |
| 3 | 1002 | fixed | 25.51 | 4,206 |
| 4 | 1002 | rolling | 22.22 | 4,591 |

One additional fixed attempt stopped at the quiet-capacity guard and is
excluded. On rerun the controller waited for an idle sample between groups,
up to 12 seconds. Reported times include any wait inside the trial. The
rolling mean was 22.07 s and fixed was 24.66 s. Keep the eight-worker
rolling default. These two pairs do not establish a general speedup.

The controller's reference answers passed 16/16 on the same fingerprint.
They were prepared with access to the implementation and had no independent
timer or token accounting. A blinded solo comparison including review time
remains open. This exercise measures operator scheduling. The full v5 board
requires a separate 71-unit run and a dedicated four-node configuration.
