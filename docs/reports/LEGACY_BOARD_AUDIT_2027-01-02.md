# Frozen leaderboard audit · January 2, 2027

All 12 retained v4 and v3.5 leaderboard records matched an archived result
by exact model name and timestamp. Recounting the outcomes reproduced
every published pass count. Applying the legacy capability formula to those
outcomes reproduced all 12 published scores to two decimals. The available
evidence supports leaving those historical readings unchanged.

## Retained records

The last column describes evidence for the adaptive ODE task. A replay
used the submitted program recovered from a transcript and checked its
numerical method twice. A recorded pass without recoverable code remains
unverified for method compliance.

| Suite | Model as recorded | Passed | Failed | Capability | Adaptive ODE evidence |
| --- | --- | ---: | ---: | ---: | --- |
| v4 | Qwen 27B Q5_K_XL | 271 | 20 | 98.70 | Pass, source unavailable |
| v4 | Qwen3.8 27B Q5_K_XL | 258 | 33 | 97.68 | Pass, replayed |
| v4 | Qwen3.8 27B Uncensored Q5_K_M | 255 | 36 | 97.63 | Pass, replayed |
| v4 | Qwen 27B MTP Q5_K_XL | 273 | 18 | 97.54 | Timeout |
| v4 | Qwen 35B-A3B MTP MoE Q4_K_M | 254 | 37 | 97.51 | Pass, source unavailable |
| v4 | Qwopus 27B v2 MTP Q5_K_M | 260 | 31 | 96.41 | Pass, source unavailable |
| v4 | Qwen 35B-A3B NVFP4 MTP | 252 | 39 | 96.33 | Traceback |
| v4 | Qwen 27B NVFP4 MTP | 271 | 20 | 95.65 | Timeout |
| v4 | Qwen 35B-A3B MoE Q4_K_M | 251 | 40 | 95.01 | Traceback |
| v3.5 | Qwen 27B Uncensored Q5_K_P | 298 | 25 | 98.33 | Pass, source unavailable |
| v3.5 | Gemma 4 31B-it Q5_K_XL | 288 | 35 | 95.38 | Traceback |
| v3.5 | Qwen 35B-A3B Uncensored Q4_K_M | 271 | 52 | 95.24 | Traceback |

The nine v4 runs contain 2,345 passes and 274 failures across 2,619 outcomes.
The three v3.5 runs contain 857 passes and 112 failures across 969 outcomes.
These suites have different tasks and denominators. They stay separate
from the current rankings.

## How far the evidence reaches

All 12 retained records already passed the Rust matrix multiply task.
None contained the Pike regex task. Two of six recorded adaptive ODE
passes had recoverable programs. Both passed the method check twice.
The four other passes predate the available tool transcripts. Two timeouts
and four recorded tracebacks remain failures. A truncated traceback alone
cannot establish whether a program met the specification.

A search across all locally available Git history found 32 distinct
model and timestamp pairs including the 12 above. Of the 20 superseded
records, 15 matched archived results, including two 13-unit samples.
Their 2,940 outcomes reproduced 2,457 passes and 483 failures. The two
superseded Qwen3.8 runs with recoverable adaptive ODE submissions also
passed both method checks. The remaining five 50-unit runs have no matching
raw results in the archive searched, leaving 250 outcomes unreconciled.

In total, 27 matched records contain 6,528 outcomes, including 869 failures.
This is a count of recorded outcomes, including possible cache reuse.
The audit verifies arithmetic and screens for known validator defects.
Only the four recovered adaptive ODE programs received fresh execution
checks here. A full independent replay would require the remaining programs
and their original environments.
