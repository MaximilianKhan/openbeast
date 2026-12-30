# beast-refresh

The nightly observer checks OpenBeast main and two upstream sources at midnight
in Los Angeles. The first week is an observation period. Review the reports
after seven nights. Observation continues until an administrator stops it.
There is no automatic promotion, publication, installation, model call,
credential requirement or GPU reservation.

## First run

Use a trusted, stable installation on macOS or Linux with Python 3.11 or newer,
the IANA time zone database and Git 2.30 or newer. Use a single scheduler.
The observer needs the following two files from the same reviewed version.

- [scripts/beast-refresh.sh](../scripts/beast-refresh.sh)
- [agents/refresh.py](../agents/refresh.py)

Keep their directory layout. Run the commands from the installation root.
The optional `OPENBEAST_PYTHON` setting selects an interpreter.

```sh
scripts/beast-refresh.sh tick
scripts/beast-refresh.sh status
```

The first successful tick establishes a baseline. Later ticks on the same
Pacific date skip work. Concurrent ticks return `busy`. Status reads local
files only. A failed scan exits with code 1 and keeps the last good report.
Run the tick again after fixing the issue, or let the next nightly tick retry.

State lives under `~/.local/state/beast-refresh`. Use the same absolute
`--state /private/path` after every subcommand to override it. Use local
disk with 21 GiB free before fetching and a private service-owned directory
(mode 0700). The observer creates it if needed. Store this outside any checkout.

## Cron on Linux

The standard schedule is **00:00 America/Los_Angeles** every day, following
both PST and PDT. On cron implementations with CRON_TZ support use

```cron
CRON_TZ=America/Los_Angeles
0 0 * * * /opt/openbeast/scripts/beast-refresh.sh tick
```

Replace the installation path as needed. On other cron implementations use
a host set to Los Angeles time or a timezone-aware scheduler. A plain cron
job can miss a run during downtime. Run one catch-up tick after restarting.

## launchd on macOS

Use a Mac with its system time zone set to Los Angeles. The LaunchAgent
uses the system calendar and the logged-in user's session. Login also
triggers a catch-up tick. The generated plist records absolute paths to
the current interpreter, observer and state directory.

```sh
mkdir -p "$HOME/Library/LaunchAgents"
job="$HOME/Library/LaunchAgents/ai.openbeast.refresh.plist"
scripts/beast-refresh.sh launchd > "$job"
plutil -lint "$job"
launchctl bootstrap "gui/$(id -u)" "$job"
launchctl print "gui/$(id -u)/ai.openbeast.refresh"
scripts/beast-refresh.sh status
```

To disable scheduling, run `launchctl bootout "gui/$(id -u)/ai.openbeast.refresh"`
and move the plist out of LaunchAgents. To upgrade, disable the old job, install
the reviewed pair of files and regenerate the plist. Keep the state directory.

## Reading the report

A shallow, bare Git mirror tracks the public OpenBeast main branch. The
observer reads committed data without checking out or running fetched code.
It fingerprints Ark's catalog and keys, docs sources, language claims,
diagnostic inputs, harness pins, skills provenance, engine recipes and
dependencies. The two online probes check the latest ripgrep release tag
and the ETag of the llama.cpp server README after checking robots policy.
The HTTPS phase has a 60-second deadline. Robots rules appearing where
none were recorded, an unexpected redirect, a change to the approved source
policy or release metadata over 512 KiB stop the scan. No archive or
documentation mirror is downloaded. These signals flag
changes for review. They cannot establish compatibility or verify a release.

`current.json` points to the last successful snapshot and `attempt.json`
records the latest attempt. Each successful day also has a
`day-YYYY-MM-DD.json` summary for the weekly review. The report named `<digest>.json` contains
the observed upstream values, ripgrep pin, trust counts, sources requiring
acknowledgement and fingerprints. A different commit with identical monitored
inputs reuses the same report. An upstream-only change may show `changed`
with an empty `changed_groups` list. Inspect the upstream values in that case.

Review nightly availability, the disk used by the mirror, unexpected changes
and failure recovery before expanding coverage. Signing, private staging,
drafts and automatic releases are future work.
