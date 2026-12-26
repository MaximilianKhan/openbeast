# beast-den's host software, offline

beast-den needs tmux 3.2 or newer on every host that holds terminals, and
the console's terminal pane needs xterm.js. Neither may come from the
network on a Spark: both are pinned in the ark ([BEAST_ARK.md](BEAST_ARK.md))
and installed from it with one command, `scripts/den/install-deps.sh`
(decision D10 of [BEAST_DEN.md](BEAST_DEN.md)).

| File | What |
|---|---|
| `scripts/den/install-deps.sh` | the entry point (bash 3.2; picks a python >= 3.9) |
| `scripts/den/install_deps.py` | verification, safe extraction, the build, the xterm check. Stdlib only, no network library |
| `scripts/den/deps.lock.json` | the five pinned tarballs: name, version, file, sha256 |
| `tests/test_den_install_deps.py` | the tests |

## 1. What is pinned

| Package | Version | Tarball | Pin from |
|---|---|---|---|
| libevent | 2.1.13 | `libevent-2.1.13-stable.tar.gz` | the ark catalog (GitHub release-asset digest) |
| ncurses | 6.6 | `ncurses-6.6.tar.gz` | Homebrew's formula pin. The catalog's entry is trust-on-first-use (GNU signs with gpg only) and names this hash as its cross-check |
| tmux | 3.8 | `tmux-3.8.tar.gz` | the ark catalog (GitHub release-asset digest) |
| @xterm/xterm | 6.0.0 | `xterm-6.0.0.tgz` | the ark catalog and `agents/chat_ui/vendor/xterm/VENDOR.lock` |
| @xterm/addon-fit | 0.11.0 | `addon-fit-0.11.0.tgz` | the same |

The tests keep `deps.lock.json`, `agents/ark/catalog.toml` and `VENDOR.lock`
in step: a pin that drifts from either fails `tests/test_den_install_deps.py`.

## 2. Fill the drive (online, once)

```bash
./scripts/ark.sh fetch --to /Volumes/ARK --only tmux,libevent,ncurses,xterm-js,xterm-addon-fit --allow-unverified
```

`--allow-unverified` is for ncurses only (its catalog sha256 is empty). The
install step below refuses an ncurses tarball whose hash is not the pin, so a
bad first fetch is caught offline.

## 3. Install (offline)

```bash
./scripts/den/install-deps.sh verify --from /Volumes/ARK      # hashes only
./scripts/den/install-deps.sh plan   --from /Volumes/ARK      # prints the build, runs nothing
./scripts/den/install-deps.sh tmux   --from /Volumes/ARK      # builds and links ~/.local/bin/tmux
./scripts/den/install-deps.sh xterm  --from /Volumes/ARK      # compares the vendored files
```

`--from` takes an ark drive (tarballs under `files/<entry>/<version>/any/`)
or any folder that holds the tarballs.

What `tmux` does:

1. Finds each tarball and checks its sha256 against `deps.lock.json`. On an
   ark drive, the drive's `ark.lock` must record the same hash: a drive filled
   from another catalog, or edited, is refused. A tarball the drive's
   `ark.lock` does not list at all (copied in by hand) prints a `not listed
   in ark.lock` note and is trusted on the pin alone. Nothing is opened
   before this passes.
2. Extracts each into a temporary build folder. Absolute paths, `..`, a
   member outside the package's top folder (a leading `./` is read as
   nothing, so `./x` must still sit under it), a link leaving the tree, and
   device files are refused before anything is written.
3. Builds, with proxies and stray `CPPFLAGS`/`LDFLAGS`/`PKG_CONFIG_PATH`
   removed from the environment:
   - libevent: static, `--disable-openssl`, into `~/.local/opt/libevent-2.1.13`;
   - ncurses: static, wide-character, with its terminfo database (which has
     `tmux-256color`) into `~/.local/opt/ncurses-6.6`;
   - tmux, handed both libraries explicitly, into `~/.local/opt/tmux-3.8`.
     The binary links neither at run time.
4. Checks `tmux -V` says `tmux 3.8`, then starts a throwaway server on a
   private 0700 socket, lists it and ends it. A binary that cannot run its
   event loop fails here, not later in the den.
5. Writes `~/.local/opt/tmux-3.8/.openbeast-den-deps.json` (what it was built
   from) and links `~/.local/bin/tmux`. The den finds that link with no
   setting. A regular file already at `~/.local/bin/tmux` is left alone
   unless `--force`.

A failure removes every prefix this run created and keeps the build folder
and its logs for inspection. A second run with tmux already built only
relinks. `--force` rebuilds. `--prefix`, `--bindir` and `--jobs` change the
defaults. No sudo is needed and nothing is installed system-wide.

Build tools: `cc` and `make` (Ubuntu / DGX OS: `build-essential`; macOS:
the Command Line Tools). `pkg-config` is not needed.

What `xterm` does: checks both npm tarballs against their pins, reads each
file `VENDOR.lock` lists from inside the tarball, checks its sha256 against
`VENDOR.lock`, and compares it with `agents/chat_ui/vendor/xterm/`. A missing
or different file is reported (exit 1); `--write` restores it from the
tarball. The vendored files are committed, so on a normal checkout this is
an audit, not an install.

## 4. Hosts

| Host | Use |
|---|---|
| Spark (Linux aarch64), the rig (Linux x86_64) | `install-deps.sh tmux`. Not yet run on either (needs the owner: D3/D10) |
| MacBook (macOS arm64) | Homebrew's tmux is the better choice when present (`/opt/homebrew/bin/tmux`, built with utf8proc). The ark build works offline: it was run on macOS 26 arm64, and the den's holder conformance suite passed against it (19/19) |

On macOS the build passes `--disable-utf8proc` and `--disable-jemalloc`
(neither is in the ark; tmux's configure insists on the choice), and tells
libevent not to use `pipe2`/`dup3`. A newer SDK declares those for a later
macOS than the running one; the link succeeds with a weak import and tmux
crashes at its first event loop. That was found on macOS 26 with the 27 SDK,
and the smoke test in step 4 is what catches it.

## 5. Tests

```bash
python3 -m pytest tests/test_den_install_deps.py -q
OB_DEN_DEPS_SRC=/path/to/tarballs python3 -m pytest tests/test_den_install_deps.py -q -k real_xterm
OB_DEN_DEPS_SRC=/path/to/tarballs OB_DEN_DEPS_BUILD=1 python3 -m pytest tests/test_den_install_deps.py -q -k real_build
OPENBEAST_DEN_TMUX=~/.local/opt/tmux-3.8/bin/tmux python3 -m pytest tests/test_den_holder_conformance.py -q
```

The default run uses synthetic tarballs and synthetic pins for the
verification and extraction logic, and the real pins for the
catalog/VENDOR.lock agreement. The real build is opt-in (about 80 seconds on
an M-series Mac).

## 6. Not covered

- The `tmux-256color` terminfo entry of the PROGRAMS inside a den terminal:
  they read the system's terminfo, not the ark build's. If a host's system
  lacks it, `TERMINFO_DIRS=$HOME/.local/opt/ncurses-6.6/share/terminfo` in the
  den's environment, or `infocmp`/`tic` of the entry, fixes it. Unchecked on
  the Sparks.
- No auto-update: a new tmux is a new pin in the catalog and in
  `deps.lock.json`, reviewed like any other change.
