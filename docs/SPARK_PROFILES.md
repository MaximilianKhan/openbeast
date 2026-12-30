# Four DGX Sparks · DeepSeek V4.1 Flash 1214 DERISKED FP8
[Set up the ring](MIA4.md) · [Change profiles](MIA4.md#serving-profiles) · [Interpret model scores](RESULTS.md)

These are serving measurements. The v5 results for four Sparks and recommended system configurations are coming soon.

29 December 2026 · Mia TP4 ring · Thinking and vision enabled

The first column is the actual server setting. The second is the number of requests launched together. All tests ran directly against the coordinator, excluding the network and client gateway. Each group began with a one-request warmup. The initial four-slot measurement used 26 fewer input tokens per request, so this comparison uses the repeat after restoration. The 16-slot sweep isolates changes in concurrency on one server.


| Slots | Concurrent | Task | Input tokens | Batch tok/s | Decode tok/s per stream | First token (s) | Worst first (s) | Digits |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 4 | 4 | code | 64 | 198.9 | 61.0 | 0.49 | 0.95 | — |
| 4 | 4 | chat | 62 | 173.7 | 50.1 | 0.36 | 0.65 | — |
| 4 | 4 | prefill | 4325 | 90.8 | 48.7 | 3.62 | 5.98 | — |
| 4 | 4 | vision | 428 | 107.7 | 56.6 | 1.28 | 1.77 | 4/4 |
| 8 | 8 | code | 64 | 219.9 | 35.7 | 1.11 | 2.25 | — |
| 8 | 8 | chat | 62 | 242.4 | 35.9 | 0.69 | 1.34 | — |
| 8 | 8 | prefill | 4325 | 91.0 | 37.7 | 8.2 | 14.13 | — |
| 8 | 8 | vision | 428 | 107.9 | 33.1 | 2.19 | 3.6 | 8/8 |
| 16 | 4 | code | 64 | 200.7 | 61.9 | 0.49 | 0.94 | — |
| 16 | 4 | chat | 62 | 174.9 | 51.4 | 0.36 | 0.64 | — |
| 16 | 4 | prefill | 4325 | 90.9 | 50.0 | 3.63 | 5.94 | — |
| 16 | 4 | vision | 428 | 106.2 | 52.7 | 1.27 | 1.77 | 4/4 |
| 16 | 6 | code | 64 | 218.7 | 47.2 | 0.8 | 1.6 | — |
| 16 | 6 | chat | 62 | 215.0 | 42.5 | 0.54 | 1.0 | — |
| 16 | 6 | prefill | 4325 | 92.1 | 41.6 | 5.85 | 9.92 | — |
| 16 | 6 | vision | 428 | 127.2 | 50.5 | 1.27 | 1.96 | 6/6 |
| 16 | 8 | code | 64 | 222.1 | 36.0 | 1.1 | 2.23 | — |
| 16 | 8 | chat | 62 | 238.9 | 35.4 | 0.69 | 1.34 | — |
| 16 | 8 | prefill | 4325 | 92.1 | 38.4 | 8.11 | 13.97 | — |
| 16 | 8 | vision | 428 | 133.8 | 31.7 | 1.54 | 2.54 | 8/8 |
| 16 | 12 | code | 64 | 246.3 | 26.8 | 1.72 | 3.55 | — |
| 16 | 12 | chat | 62 | 258.9 | 26.9 | 1.03 | 2.6 | — |
| 16 | 12 | prefill | 4325 | 93.2 | 34.7 | 12.56 | 22.02 | — |
| 16 | 12 | vision | 428 | 137.0 | 22.6 | 2.23 | 3.92 | 12/12 |
| 16 | 16 | code | 64 | 255.4 | 22.5 | 2.4 | 4.99 | — |
| 16 | 16 | chat | 62 | 282.7 | 22.3 | 1.48 | 3.88 | — |
| 16 | 16 | prefill | 4325 | 93.4 | 34.0 | 17.16 | 30.12 | — |
| 16 | 16 | vision | 428 | 135.3 | 18.1 | 2.8 | 5.18 | 16/16 |

Text rows show the median of three synchronized bursts capped at 192 generated tokens per request. Batch throughput includes prompt processing and counts reasoning tokens. Per-stream speed measures decoding after the first token. First-token time counts the first reasoning or answer delta. Worst first-token time is the maximum across all repetitions.

The prefill prompt repeats a short passage and may benefit from caching. Vision uses one burst of distinct 960 × 640 images, each with six printed digits, capped at 160 tokens. A hit means the expected digits appeared in the answer. Image responses vary in length. These are speed and basic image checks. They do not measure coding correctness, sustained stability, maximum image resolution, or simultaneous million-token sessions.

## Switching capacity

On a prepared four-Spark Mia deployment, run `beast-spark-profile status` on the coordinator or a configured SSH client. Use Interactive (4) for responsive editing, Balanced (8) for parallel tasks, and Swarm (16) for short independent batches. Plan for one personal slot on Interactive and two on the other profiles. The remaining 3, 6 or 14 are planning ceilings. Actual availability comes from live admission, reservations and traffic. The profile command does not enable delegation or enforce a quota.

```sh
beast-spark-profile balanced          # validate without restarting
beast-spark-profile balanced --apply  # restarts inference on all four nodes
beast-spark-profile status
beast-spark-profile interactive --apply
```

Only the owner or an explicitly authorized administrator should apply a switch. Schedule a quiet window. Check all clients and remote evaluations first. An idle check cannot detect a future request. Keep agent sessions off the control path. A failed switch attempts recovery to Interactive. Check the reported capacity and service health afterward. Boot remains at four.

For the pinned recipe and installation steps see [Mia four-node setup](MIA4.md).
