# Tailnet policy

The Tailscale access policy OpenBeast expects, a template of it, and an
offline checker. This is gate 8 of beast-den's security bar
([BEAST_DEN.md](BEAST_DEN.md)): it must pass before the den is enabled on a
Spark. It is also good practice for any OpenBeast host on a tailnet, den or
not.

Until this page, the repo documented no policy. A tailnet with Tailscale's
default policy allows every device to reach every port of every other
device: a phone reaches Spark sshd, and a user someone shared a node with may
reach more than that node. The template replaces that with default deny.

| File | What |
|---|---|
| `scripts/tailnet/policy.example.hujson` | the template: tags, grants, postures, tests. Placeholders only |
| `scripts/tailnet/policy-check.py` | the checker. Offline, stdlib only, python >= 3.9 |
| `scripts/lib/tailnet_policy.sh` | the rows `doctor.sh` prints |
| `tests/test_tailnet_policy.py`, `tests/test_tailnet_policy.sh` | the tests |

## 1. The rules

| # | Rule | Why |
|---|---|---|
| TP02 | The servers carry tags: `tag:openbeast-rig` (the 5090), `tag:openbeast-spark` (every Spark: spark-1, spark-2 and each new one), `tag:openbeast-client` (a headless client such as an always-on Mac mini). Only the owner's group may apply them. | A tagged device has no user, so a server is never mistaken for one of the owner's devices. Whoever can apply `tag:openbeast-spark` receives Spark traffic, so `autogroup:member` must not own it |
| TP03 | Only the owner's devices (`group:openbeast-owner`) and the OpenBeast tags reach an OpenBeast host. Never `*`, `autogroup:shared`, `autogroup:danger-all`, a wide CIDR (`0.0.0.0/0`, `::/0`, `100.64.0.0/10`), or another user. | Users of another tailnet that a node was shared with land in `autogroup:shared`. A second member of the tailnet is not the owner. `autogroup:member` is accepted with a warning: it is right only on a one-person tailnet |
| TP04 | Only the ports a service really uses. beast-diffusion (`:3010`, `:8448`) only from the owner, never from a tagged server or the headless client. | The loopback ports (`:3000`–`:3005`, `:8000`, `:8080`, `:8090`, `:8888`) are never on the tailnet. A headless client publishes nothing. beast-diffusion has no accounts and no keys, and a Spark runs tool-using agents |
| TP05 | `:22` only from the owner's computers (a posture that excludes iOS and Android), or between the servers. Never from a phone, never from `tag:openbeast-client`. **A warning** for `tag:openbeast-spark` → `tag:openbeast-rig:22` | A phone holds a den key at most. ssh is the break-glass path and the den's `openbeast-client den attach`; it belongs on a laptop. A Spark runs den agents: ssh from it to the rig is the rig for a prompt-injected agent (a login on the rig is root-equivalent unless its key is restricted to one forced command). It is a warning, not a failure, because only the key's forced command on the rig, which the checker cannot see, makes it safe |
| TP06 | `:8445` (beast-chat and the den routes) only from the owner and the headless client. | A den write is a shell on the host. The key scopes (`den`, `den-read`) still gate every read and write; the policy decides who may connect at all |
| TP07 | No Tailscale SSH rule targets the Sparks. The rig: a warning. | With `tailscale up --ssh` a node hands `:22` to Tailscale SSH, which refuses every login the policy's `ssh` section does not allow. Plain sshd with keys is the documented path ([SPARK_HYDRA.md](SPARK_HYDRA.md), F1) |
| TP08 | Funnel is off: no `nodeAttrs` grants `funnel`. | Every OpenBeast service is tailnet-only. `setup-tailscale.sh` never funnels |
| TP09 | The policy carries tests, including a phone denied `:22`. A warning when absent. | The admin console runs the tests on every save and refuses a policy that fails one |

TP01 is "the file parses". A file that cannot be read or is not HuJSON exits
2. A grant or acl that does not parse (a named port such as `tcp:ssh`, an acl
destination with no port) is a TP01 FAIL that names the rule, for example
`acls[0]: bad port 'ssh'`, and exits 1, as a failure of TP02 to TP08 does.
A legacy acl's `proto` is read: `icmp` (or `1`, `ipv6-icmp`, `58`) opens no
port, the same as an `icmp:` entry in a grant, and `udp` (`17`) opens no TCP
service.

## 2. Ports

Everything below is published by `tailscale serve`, tailnet-only
([ARCHITECTURE.md](ARCHITECTURE.md) §3, [BEAST_SLOT.md](BEAST_SLOT.md)),
except `:3010` and `:22`, which listen on the tailnet address themselves.

| Port | Service | rig | Spark | Who (template) |
|---|---|---|---|---|
| `:443` | Open WebUI | yes | yes | the owner's devices |
| `:8443` | beast-gate (inference, per-device keys) | yes | yes | the owner's devices; the rig → every tagged Spark ([D9](BEAST_DEN.md#10-continue-with-a-summary): the rig's beast-chat running T2 against a head's gate, spark-1's today; a worker runs no gate, so its `:8443` is closed) |
| `:8444` | `/api/slot` | yes | yes | the owner's devices, the headless client |
| `:8445` | beast-chat, with the den routes | yes | yes | the owner's devices, the headless client |
| `:8446` | beast-artifact | yes | yes | the owner's devices |
| `:8447` | push (ntfy), or [beast-watch](BEAST_WATCH.md) by hand | yes | yes | the owner's devices, the headless client |
| `:8448` | beast-diffusion (opt-in), published by `scripts/video.sh publish` | yes | no | the owner's computers |
| `:3010` | beast-diffusion listening on the tailnet itself, only when `BEAST_VIDEO_BIND=tailnet` (not through `tailscale serve`) | yes | no | the owner's computers. It has no keys: without this row's grant, under Tailscale's default policy, every node reaches it. Drop the port the rig does not use |
| `:8889` | SearXNG for client mode | yes | yes | the owner's computers |
| `:22` | sshd | yes | yes | the owner's computers; spark ↔ spark. **Not spark → rig** (review 2026-12-15): the template no longer opens it and carries a test that denies it; if a pull really needs it, restrict that key on the rig first (`restrict,from=…,command="rrsync -ro <dir>"`, docs/TODO.md) and expect TP05's warning |

If you publish beast-watch, every device granted its port can read
telemetry, including the model inventory in ring mode. Review the
headless client grant before using 8447. The optional
[Ask panel](BEAST_WATCH.md#ask-beast-watch) also checks an operator login
on the private socket. It requires no additional tailnet port.

A worker Spark (spark-2 today, and every worker of a larger cluster) runs no
OpenBeast service ([ARCHITECTURE.md](ARCHITECTURE.md) §3); its service ports
are simply closed, and the policy may open them without harm. The fabric
between the Sparks (the ConnectX-7 cables, or a switch) is not on the tailnet
and is not governed by this policy; neither is a LAN-side rendezvous between
Sparks, which [spark-guard `--peer`](SPARK_HYDRA.md#b3-firewall-spark-guard)
limits to the other Sparks' LAN addresses and never accepts on `tailscale0`.

## 3. Device classes

| Device | Identity in the policy | Ports | Den key ([clients.sh](../scripts/clients.sh) `--class`) |
|---|---|---|---|
| MacBook | the owner's login, posture macOS | all service ports and `:22` | `laptop`: `den` |
| Personal phone | the owner's login, posture iOS / Android | `:443`, `:8443`–`:8447`; never `:22` | `phone`: `den`, expires in 90 days at most |
| Mac mini (always on, internet-facing) | `tag:openbeast-client` | `:8444`, `:8445`, `:8447` | `server`: `den-read` only |
| The rig | `tag:openbeast-rig` | `:8443` to the Sparks | none (an inference key `den-rig` for [D9](BEAST_DEN.md#10-continue-with-a-summary)) |
| every Spark (spark-1, spark-2, each new one) | `tag:openbeast-spark` | `:22` to each other | none |

Tagging the Mac mini means it is no longer "signed in as the owner". That is
the point: the host that faces the internet gets the least.

## 4. Apply it

1. Copy the template somewhere private, never into the repo:
   `cp scripts/tailnet/policy.example.hujson ~/.config/openbeast/tailnet-policy.hujson`.
2. Replace the placeholders. `owner@example.com` becomes your tailnet login;
   the tests' `guest@example.net` is any login that is not yours (remove that
   test if the console refuses an unknown user).
3. Check it offline:
   `python3 scripts/tailnet/policy-check.py ~/.config/openbeast/tailnet-policy.hujson`.
   Exit 0 = no failure. `--json` and `--tsv` give machine output; `--quiet`
   prints only problems; `--owner-group group:NAME` if you named the group
   differently.
4. Tag the servers. In the admin console (Machines → the machine → Edit ACL
   tags), or on each machine with `sudo tailscale up --advertise-tags=...`.
   Tagging a machine changes who owns it: do it from a session you can
   recover (the LAN, or the console).
5. Paste the policy into the admin console (Access controls) and save. The
   console runs the tests first.
6. On each Spark: `tailscale debug prefs` shows `"RunSSH": false`. If it is
   `true`: `sudo tailscale set --ssh=false`.
7. Point doctor at the file (below) and keep the copy in step with the
   console.

**A new Spark** (four arrive 2026-12-26): tag it `tag:openbeast-spark` in
step 4 before it joins any group, and check step 6 on it. The rules are by
tag, never by name, so a tagged Spark needs no new rule and no edit of the
policy: it gets `:22` to and from every other Spark and the owner's ports,
like spark-1 and spark-2. That includes a Spark of a second pair, which is
fine for the break-glass path. A second pair's head runs its own gate: the
grant from the rig to the Sparks' `:8443` already covers it, and its device
keys are its own ([SPARK_HYDRA.md, "More Sparks: day one"](SPARK_HYDRA.md#more-sparks-day-one)).

Steps 4 to 6 change a live tailnet. They are the owner's to run; nothing in
the repo runs them.

## 5. doctor

```ini
# openbeast.conf (or env OPENBEAST_TAILNET_POLICY_FILE)
TAILNET_POLICY_FILE=/home/you/.config/openbeast/tailnet-policy.hujson
```

A relative conf value is read against the checkout (as `WEIGHTS_DIR` is),
so doctor finds it from any directory; the env override stays relative to
the shell you type it in.

With the key set, `./scripts/doctor.sh` prints a "Tailnet policy" section:
one row per checker rule, a FAIL for a broken rule (doctor then exits 1).
A checker that produced no row at all (it crashed, or printed nothing) is a
warning naming its exit code and last line, never an empty section.
With `BEAST_DEN=true` the section also reports whether this node runs
Tailscale SSH (read from `tailscale debug prefs`), and says when no policy
file is set. With neither, doctor prints nothing about the policy. doctor
never changes Tailscale.

## 6. Offline

- The checker reads a file. It needs no network, no Tailscale, no account.
  It runs on a box with the WAN unplugged, and on the ark drive's python.
- An exported policy goes stale only when someone edits it in the console.
  Keep the private copy the source, and paste it.
- When the control plane is unreachable, each node keeps enforcing the last
  policy it received; it cannot be changed until the control plane is back.
  That is why the policy must be right before the den is enabled, not fixed
  afterwards. The LAN break-glass ([SPARK_HYDRA.md](SPARK_HYDRA.md), F1:
  `ssh -o HostName=<LAN address> spark-1`) does not go through Tailscale, so
  this policy cannot lock you out of it.

## 7. What the checker cannot know

- Whether the console's live policy equals your file. Export it again after
  any console edit.
- Which machines carry which tags. `tailscale status` lists them.
- `hosts` aliases and IP destinations: an IP that is a Spark is not
  recognised as one. Use tags.
- Whether a node runs Tailscale SSH: that is a node setting (step 6, and the
  doctor row on that node).
- Whether a device that should be a phone reports an OS posture: posture
  needs a Tailscale client that reports `node:os`, which every current one
  does.
