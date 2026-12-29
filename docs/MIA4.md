# DeepSeek Flash 1214 DERISKED FP8 on four Sparks

This opt-in profile uses [Mia's switchless recipe](https://github.com/MiaAI-Lab/DeepSeek-V4.1-Flash-1214-4x-DGX-Sparks/tree/42bba0ee57a47bd974f962eb9af20098bd58645b)
on a prepared four-node ring. It leaves the two-node evaluation default intact.
Use a separate OpenBeast checkout on rank zero. Keep the two-node services
and their watchdog paused throughout. Never start both configurations together.

## Profile

Run `scripts/backends/mia4.sh` with one of the roles below. Set `MIA4_DIR`
to the pinned checkout containing the operator's private `scripts/local.sh`
with worker aliases in ring order, fleet file, vision interpreter and checkpoint.
Provision `~/.config/mia4/api-key` (mode 0600), the converted local ranks and
the encoder first. Install Pillow in the gate's Python environment.
Use an existing enrolled gate registry at `.run/clients.json` in the separate
checkout. A symlink to the authoritative registry keeps revocations live.

1. Run `start` under a supervisor that keeps the service processes alive
   after the launcher exits (systemd oneshot with RemainAfterExit). Wait for
   smoke tests. Inference listens on loopback port 18080.
2. Run `gate` and `slot` as separate foreground services. Publish only the
   device-authenticated gate and discovery via the existing tailnet routes.
   The frontend reports TensorFold gauges but returns plain text for health.
3. Run `openbeast-client refresh-config` and `openbeast-client rigs`.
   Select the serving rig with `openbeast-client use <rig>` if needed.
   The model ID is `DeepSeek-V4.1-Flash-1214-DERISKED-FP8`.
4. To roll back, drain requests, stop the gate and slot services, run
   `stop` with the same recipe environment, then stop the launcher unit.
   Verify all four ranks have exited before resuming the pair and refreshing clients.

The tested configuration gives each of four slots a 1,048,576-token window,
reserves 8 GiB of headroom, uses a 512 MiB image cache and leaves disk sessions
off. Thinking is on for all three profiles. Earlier warm short samples with thinking off measured median 91.1 tokens/s chat
and 159.8 tokens/s code, with about 245 tokens/s aggregate for four coding
requests. These measurements do not establish sustained performance at full context.

## High-detail images

Attach one PNG or JPEG and start the user text with `[tiles] Read the labels`.
The gate splits the inline image into four overlapping regions in reading order.
Use one tiled image per conversation. Ordinary images pass through unchanged.
The original and expanded requests must each fit the gate's 8 MiB default.
The decoder accepts still images up to 12 MP and 8192 pixels per side.
Crop the source if over budget. No external image fetches are needed.

On three synthetic 4K pages with tiny codes, 2×2 tiles recovered 12/12
versus 8/12 whole, using about 3,900 versus 1,000 prompt tokens per page.
Prefer a manual crop when the region is known. Retain the stock encoder
limit of 1,024 image tokens because the frontend caps rows at 1,100 per image.

## Serving profiles

[Measurements and commands](SPARK_PROFILES.md) cover the four-Spark ring only.
Use a separate checkout and the serving account on the coordinator. This
requires the existing user systemd units `mia4-serving`, `mia4-gate` and
`mia4-slot`, the local discovery endpoint on 3002, and an existing pause marker
maintained by the two-node supervisor. The marker must disappear when the pair
is released. Supply absolute paths and keep the serving checkout separate.

```sh
scripts/install-spark-profile.sh coordinator "$CHECKOUT" "$MIA4_DIR" "$PAIR_PAUSE_MARKER"
~/.local/bin/beast-spark-profile status
~/.local/bin/beast-spark-profile interactive
```

On a trusted client use `scripts/install-spark-profile.sh client "$SSH_ALIAS"`
with an existing SSH configuration. Use `scripts/install-spark-profile.sh guide`
for local help without a control route. Place [the agent instructions](SPARK_PROFILE_AGENT.md)
in a local skills directory as `beast-spark-profile/SKILL.md` for discovery.
No additional network service, credential or delegation permission is required.
Reinstall after updating the helper scripts. The controller uses the same pinned
recipe for all three profiles. Preview validates launch arguments. Only apply
during a coordinated outage. A request can arrive between the last idle check
and shutdown. Jobs running elsewhere cannot be reliably detected locally.
