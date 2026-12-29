# ntfy — push notifications for beast-chat and beast-den

An opt-in, compose-kind extension: a self-hosted [ntfy](https://ntfy.sh)
server, digest-pinned, bound to `127.0.0.1`, with its message cache and access
database in docker volumes. beast-chat posts to it when a session reaches a
state you care about, and beast-den (when `BEAST_DEN=true` and
`DEN_NOTIFY_TOPIC` are set) posts its terminal states to its own topic on the
same server ([docs/BEAST_DEN.md § 9](../../docs/BEAST_DEN.md#9-push)). The
phone's ntfy app subscribes to the topics over your tailnet.

What a notification carries: the session title (secret-scrubbed; a job whose
title is its own command sends `job <short id>` instead), its new state, and
a link to it in the console. It **never** carries transcript text:
notification services and lock screens leak. The rules, rate limits and
every key: [docs/BEAST_CHAT.md § Push notifications](../../docs/BEAST_CHAT.md#push-notifications).

## Setup

**Status:** the compose file is YAML-checked and its image digest matches
the registry, but the container has not yet been run under this hardening
(`read_only`, `cap_drop: ALL`) on the reference rig. Enable it at a quiet
moment and check `./scripts/doctor.sh` before relying on it.

```bash
./scripts/ext.sh enable ntfy
# openbeast.conf — pick a long topic name; with the default open access the
# topic name is what keeps other tailnet devices off your feed. The stack
# treats the URL as a secret: only beast-chat's process receives it.
#   CHAT_NOTIFY_URL=http://127.0.0.1:3005/openbeast-<long-random-topic>
#   CHAT_NOTIFY_ON=failed,lost,done          # the default
./stop.sh && ./start.sh -d
./scripts/setup-tailscale.sh --publish-ntfy   # :8447 (NTFY_TS_PORT) on the tailnet, never public
./scripts/doctor.sh                           # "notifications" rows
```

Then, in the ntfy app on the phone (Android, iOS or desktop), add a
subscription on the server `https://<rig>.<tailnet>.ts.net:8447` (or
`:<NTFY_TS_PORT>`, below) to the same topic.

### Port clash: spark-1 and the rig keep the dashboard on `:8447`

`:8447` is ntfy's default tailnet port, but on spark-1 and the RTX 5090 rig
[beast-watch](../../docs/BEAST_WATCH.md), the status dashboard, is mounted there by hand
([docs/BEAST_SLOT.md § The status dashboard](../../docs/BEAST_SLOT.md#the-status-dashboard-8447)).
On such a host `--publish-ntfy` (and `--unpublish-ntfy`) refuses with
"`:8447 serves the status dashboard`" and never touches that mount, and a
phone subscribed to `:8447` would reach the dashboard, not ntfy. Give ntfy
its own tailnet port instead:

```bash
# openbeast.conf (or env OPENBEAST_NTFY_TS_PORT for one run)
#   NTFY_TS_PORT=8448
./scripts/setup-tailscale.sh --publish-ntfy   # mounts :8448 → 127.0.0.1:NTFY_PORT
./scripts/setup-tailscale.sh --status         # :8447 dashboard, :8448 ntfy
```

The phone then subscribes on `https://<host>.<tailnet>.ts.net:8448`, and
`NTFY_BASE_URL` (iOS, below) uses the same port. The ports of the other
OpenBeast surfaces (`:443`, `:8443`–`:8446`, `:8889`) are refused. Without the
script, the same mount by hand is
`tailscale serve --bg --https=8448 http://127.0.0.1:3005` (3005 is
`NTFY_PORT`). A tailnet policy that lists ports
([docs/TAILNET_POLICY.md](../../docs/TAILNET_POLICY.md)) must allow the new one
for the phone.

## Closed networks (`OFFLINE=true`)

The ntfy image travels like the core images: `scripts/bundle.sh build` saves
every extension fragment's pinned image into the bundle, `bundle.sh install`
loads it and rewrites this `compose.yaml` to the loaded content ID (keeping a
`.pre-bundle` copy), and `update.sh --images` re-resolves its pinned tag's
digest on a connected box. Enabled extensions join the same
`docker compose up --pull never` as WebUI and SearXNG, so a missing ntfy
image would stop all three: `./scripts/doctor.sh` FAILs when `OFFLINE=true`,
the extension is enabled and the image line as written does not resolve
(a loaded `repo:tag` under a line that still pins `@sha256:` FAILs too:
compose would not find it). On a box
installed without a bundle, move the image by hand. `docker save`/`load`
drops the registry digest `compose.yaml` pins, so after the load the pinned
line can never resolve: point it at the loaded image's ID, the same rewrite
`bundle.sh install` makes.

```bash
# connected box
docker pull binwiederhier/ntfy:v2.38.0@sha256:771309aecfce18d8fe2bfb8069994ddd6be6ca6ccdd7badace3d791a0045ff0d
docker save -o ntfy.tar binwiederhier/ntfy:v2.38.0@sha256:771309aecfce18d8fe2bfb8069994ddd6be6ca6ccdd7badace3d791a0045ff0d
# closed box
docker load -i ntfy.tar          # prints "Loaded image: …" or "Loaded image ID: sha256:…"
docker image inspect -f '{{.Id}}' <what load printed>
cp extensions/ntfy/compose.yaml extensions/ntfy/compose.yaml.pre-bundle
# then, in extensions/ntfy/compose.yaml:  image: sha256:<that id>
```

A new ntfy *version* is a reviewed edit to the tag in `compose.yaml`;
`update.sh --images` only follows a respin of the same tag.

## Ports

`NTFY_PORT` (default 3005) moves the loopback port. `NTFY_TS_PORT` (default
8447) moves the tailnet port (§ Port clash, above). `setup-tailscale.sh
--unpublish-ntfy` takes the tailnet mount down, and `./scripts/setup-tailscale.sh
--status` lists it.

## Locking it down

The default access mode is `read-write` for anyone who can reach the port.
That means loopback, plus every device on your tailnet once it is published:
the same trust boundary as SearXNG. To require a token instead, create two
plain (`role=user`) accounts scoped to your one topic: a write-only one whose
token beast-chat publishes with, and a read-only one for the phone.
`<topic>` is the last path segment of `CHAT_NOTIFY_URL`.

```bash
docker exec -it ntfy ntfy user add chat           # prompts for a password
docker exec -it ntfy ntfy access chat '<topic>' write-only
docker exec -it ntfy ntfy token add chat          # prints tk_...
docker exec -it ntfy ntfy user add phone
docker exec -it ntfy ntfy access phone '<topic>' read-only
install -d -m 700 ~/.config/openbeast
install -m 600 /dev/null ~/.config/openbeast/ntfy.token
printf '%s' 'tk_...' > ~/.config/openbeast/ntfy.token
# openbeast.conf
#   NTFY_DEFAULT_ACCESS=deny-all
#   CHAT_NOTIFY_TOKEN_FILE=~/.config/openbeast/ntfy.token
./stop.sh && ./start.sh -d
```

**If beast-den pushes too** (`DEN_NOTIFY_TOPIC` is set), grant its topic to
the same two accounts, or `deny-all` refuses every den push and the phone
cannot subscribe to it. The den posts with the same token file
([docs/BEAST_DEN.md § 9](../../docs/BEAST_DEN.md#9-push)):

```bash
docker exec -it ntfy ntfy access chat '<den-topic>' write-only
docker exec -it ntfy ntfy access phone '<den-topic>' read-only
```

`<den-topic>` is the value of `DEN_NOTIFY_TOPIC`. Grant the two topics by
name, not a wildcard prefix such as `openbeast-*`: the topic names are
credentials, and a prefix grant would hand the phone login every topic that
matches, now and later.

The token lives in a 0600 file that beast-chat reads. It never goes in
`openbeast.conf`, in the environment or on a command line. Log the phone app
in as `phone`.

`CHAT_NOTIFY_URL` must be the topic's final URL. beast-chat (and the den's
push) never follows a redirect: a 301/302/303/307/308 answer fails the push,
with one stderr line, instead of re-sending the message and the token to the
`Location` host. Behind a proxy that redirects `http` to `https`, or adds a
trailing slash, write the URL the proxy redirects to.

**Do not use `--role=admin` for either account.** An ntfy admin can read and
write every topic and manage users and access through the API. A leaked
token file or phone login would then control the whole server, including
re-granting everyone access, which undoes `deny-all`. beast-chat only ever
POSTs to its topic (and the den to its own), and the phone only ever reads
them. To check the grants:
`docker exec ntfy ntfy access`.

## iOS caveat: instant delivery goes through ntfy.sh

Android (without Google services) and desktop clients hold a connection to
your server, so nothing leaves the tailnet. **iOS cannot do that.** Apple only
wakes an app through APNs, so the ntfy iOS app relies on the public ntfy.sh
server to relay a *poll request* for every message. For instant iOS delivery
you must set:

```bash
# openbeast.conf
NTFY_BASE_URL=https://<rig>.<tailnet>.ts.net:8447    # the URL the phone subscribes to (:<NTFY_TS_PORT>)
NTFY_UPSTREAM_BASE_URL=https://ntfy.sh
```

With these set, your server sends ntfy.sh a poll request for each
notification. The request names the message ID and a SHA-256 of your topic
URL, not the content. The phone then
fetches the content from your rig over the tailnet. The content does not
leave the tailnet, but the fact and timing of every notification do. That
breaks the closed-network (`OFFLINE=true`) posture, so both settings are
empty by default, and doctor warns when `OFFLINE=true` and an upstream is set.
Without them, iOS shows messages only when the app is opened. Android and
desktop work fully either way. beast-den has its own, narrower switch for
its topic alone, `DEN_PUSH_IOS=instant` (off by default; with the server's
`NTFY_UPSTREAM_BASE_URL` set the den sends nothing extra):
[docs/BEAST_DEN.md § 9](../../docs/BEAST_DEN.md#9-push).
