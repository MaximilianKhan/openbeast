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
off. Thinking is off by default for interactive latency. Request it explicitly
for reasoning tasks. Warm short samples measured median 91.1 tokens/s chat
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
