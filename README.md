# kia-connect-eu-stats

[![ci](https://github.com/hugoacsampaio/kia-connect-eu-stats/actions/workflows/ci.yml/badge.svg)](https://github.com/hugoacsampaio/kia-connect-eu-stats/actions/workflows/ci.yml)

Read key stats for Kia cars from the **Kia Connect Europe** cloud, and use them from a
script, from your own app, or over a local JSON API. Private data stays on your machine.

- **Read-only.** It never sends commands to the car (no unlock, no climate, no charging).
- **Library, CLI and local API.** `import kia_connect_eu_stats`, the `kia-stats` command, or `kia-stats serve`.
- **Several login methods.** 1Password (with or without a service account), system keychain, environment variable, or prompt.
- **Private data stays local,** in a folder you choose. Secrets stay in 1Password or the keychain.
- **History.** The car keeps about 30 days of daily stats; `kia-stats log` keeps them for good.

## How it is built

I wanted something I could leave running every day without worrying about it.

Every time you wake the car for fresh data it uses a bit of the 12V battery, so the tool won't
wake it again within 30 minutes. It also keeps Kia's answers for 5 minutes, so my other apps can
ask as often as they like without hammering Kia's servers.

The local API only answers on my own machine. To reach it from another device you have to
switch that on and set a token.

None of my car's data goes into this repo. Settings, history and passwords live elsewhere, and a
check runs on every commit, and again on GitHub, to catch anything that slips through: an email
address, a token, a GPS position or the car's VIN. The tests only use made-up data.

Status: early (0.1). Built and used on macOS. The code is cross-platform Python, but only
macOS is tested; the daily job installer is macOS-only.

Not affiliated with Kia. It uses the unofficial, community-maintained
[`hyundai_kia_connect_api`](https://github.com/Hyundai-Kia-Connect/hyundai_kia_connect_api)
library, the same one behind the Home Assistant `kia_uvo` integration. Kia can change its
servers at any time and break it.

## Install

Needs Python 3.13+ and a Kia Connect account in Europe.

```bash
git clone https://github.com/hugoacsampaio/kia-connect-eu-stats.git
cd kia-connect-eu-stats
python3 -m venv .venv
.venv/bin/python -m pip install --upgrade pip
.venv/bin/pip install -e .
.venv/bin/kia-stats init        # asks for email, region and password source
.venv/bin/kia-stats status      # first login; Kia may send a one-time code
```

Run it from any folder: link the command into a folder on your `PATH`.

```bash
mkdir -p ~/.local/bin && ln -sf "$PWD/.venv/bin/kia-stats" ~/.local/bin/kia-stats
```

If `~/.local/bin` is not on your `PATH`, add `export PATH="$HOME/.local/bin:$PATH"` to `~/.zshrc`.

## Commands

| Command | What it does |
|---|---|
| `kia-stats status` | key stats from Kia's cloud cache. Does not wake the car. |
| `kia-stats all` | every value the car reports (VIN and internal ids left out) |
| `kia-stats summary` | energy in kWh: battery now, last 30 days of driving, home-socket charging hours |
| `kia-stats <status\|all\|summary> --force` | wake the car first. Drains the 12V battery. Blocked if the last wake-up was less than `KIA_FORCE_MIN_MINUTES` (30) ago; `--yes` overrides. |
| `kia-stats log` | append a snapshot and merge the car's daily stats into local history. No wake-up. |
| `kia-stats history [--days N] [--snapshots N]` | print local history as JSON |
| `kia-stats serve [--port 8766]` | local JSON API, see below |
| `kia-stats where` | show the data dir, and which secrets are stored where |
| `kia-stats init` | write `config.env` in the data dir |
| `kia-stats import OLD_FOLDER` | copy an older `.env`, `history/` and `logs/` into the data dir |
| `kia-stats auth set-password\|set-op-token\|check\|logout` | manage secrets |

Every command takes `--data-dir PATH`, `--json`, `-v` (more logging; `-vv` includes the Kia library) and `-q`.

Example output (invented values):

```
$ kia-stats status
MyCar (MyModel)
  battery_pct                   62
  range_km                      310.0
  charging                      False
  plugged_in                    True
  aux_12v_pct                   90
  locked                        True
  ...
```

## Use it from your own code

```python
from kia_connect_eu_stats import KiaStats

kia = KiaStats()                       # reads config.env from the data dir
for car in kia.status(max_age=300):    # reuse a read younger than 300 s
    print(car["name"], car["battery_pct"], car["range_km"])

kia.summary()          # energy view
kia.log_snapshot()     # append to local history
kia.daily_history(90)  # dict of date -> daily stats
```

`KiaStats(data_dir="/some/folder")` uses another data dir. Errors: `KiaError`,
`OtpRequired` (Kia wants a one-time code; run `kia-stats status` in a terminal once),
`ForceTooSoon`.

## Local JSON API

```bash
kia-stats serve                          # http://127.0.0.1:8766
curl http://127.0.0.1:8766/v1/status
```

| Method | Path | Returns |
|---|---|---|
| GET | `/healthz` | `{"ok": true}` |
| GET | `/v1/status` | key stats per car |
| GET | `/v1/all` | every value per car |
| GET | `/v1/summary` | energy summary per car |
| GET | `/v1/history/daily?days=N` | local daily history |
| GET | `/v1/history/snapshots?limit=N` | local snapshots |
| POST | `/v1/refresh` | read Kia's cache now; `?force=1` wakes the car (429 if too soon) |

- Binds to **127.0.0.1 only**. Another address needs `--allow-remote` **and** `KIA_API_TOKEN`,
  sent as `Authorization: Bearer <token>`.
- Cloud reads are cached for `KIA_CACHE_SECONDS` (300), so apps cannot flood Kia's servers.

## Where data lives

| What | Where |
|---|---|
| Code | this repo. Holds **no** private data. |
| Settings (`config.env`), history, logs, state | the **data dir**: `--data-dir`, else `$KIA_DATA_DIR`, else `~/Library/Application Support/kia-connect-eu-stats` (macOS), `~/.local/share/kia-connect-eu-stats` (Linux), `%APPDATA%\kia-connect-eu-stats` (Windows). Folder mode 700, files 600. |
| Kia password | 1Password, the system keychain, or the `KIA_PASSWORD` environment variable. Never a file. |
| Kia login token | system keychain (service `kia-connect-eu-stats`), with the password removed. Memory only if no keychain exists. |
| 1Password service account token | system keychain |

`kia-stats where` shows all of it. `kia-stats auth logout` removes every keychain entry.
The data dir can be anywhere, for example an encrypted volume.

## Settings

In `<data dir>/config.env` or as environment variables (environment wins). None are secret.

| Name | Default | Meaning |
|---|---|---|
| `KIA_USERNAME` | | Kia Connect email |
| `KIA_REGION` | `1` | `1` Europe; `9` Europe CCI/GSPA (newer cars; try if `1` fails) |
| `KIA_AUTH` | `auto` | `op`, `keychain`, `env`, `prompt`, or `auto` (op if `KIA_OP_REF`, else keychain, else env, else prompt) |
| `KIA_OP_REF` | | 1Password secret reference, e.g. `op://vault/item/password` |
| `KIA_DATA_DIR` | platform default | the data dir (environment only) |
| `KIA_CACHE_SECONDS` | `300` | API cache for cloud reads |
| `KIA_FORCE_MIN_MINUTES` | `30` | minimum time between car wake-ups |
| `KIA_LOG_LEVEL` | `INFO` | log level for the console |
| `KIA_API_TOKEN` | | bearer token for `serve`; required with `--allow-remote` |
| `KIA_PASSWORD` | | only with `KIA_AUTH=env`; set it in the environment, never in a file |
| `KIA_KEYCHAIN_LEGACY` | | older keychain service names to move entries from (environment only, comma-separated) |

## Login methods

| Method | Unattended | Notes |
|---|---|---|
| `op` + service account | yes | best for daily jobs. Put the Kia item in its own vault (service accounts cannot read Private vaults), create a read-only service account for that vault only, then `kia-stats auth set-op-token`. |
| `op` (desktop app) | no | Touch ID on each run |
| `keychain` | yes | `kia-stats auth set-password` |
| `env` | yes | for containers and CI. `KIA_PASSWORD` in the environment. |
| `prompt` | no | asks every login |

If Kia asks for a one-time code, unattended runs stop with `OtpRequired`. Run
`kia-stats status` in a terminal once to enter it.

## Daily logging (macOS)

```bash
./install-daily-job.sh                 # daily at 21:47
./install-daily-job.sh 7 30            # daily at 07:30
./install-daily-job.sh --run           # run now, show the log
./install-daily-job.sh --remove
KIA_DATA_DIR=/path/to/private ./install-daily-job.sh   # use another data dir
```

If the Mac sleeps at that time, launchd runs the job at the next wake.

## Keeping private data out of git

Three layers:

1. Private data lives in the data dir, outside the repo.
2. `.gitignore` blocks the usual private file names anyway.
3. `scripts/check_private.py` fails on email addresses, 1Password references, tokens,
   GPS coordinates, VINs and private file names. Add your own words (email, name,
   address, plate) one per line to `<data dir>/private-words.txt`; that file stays outside the repo.
   - `scripts/install-hooks.sh` runs it before every commit. The hook also checks the commit's
     author and committer: the email must be a GitHub no-reply address and the name must not
     contain a private word, because both are public in the repo history. Set them for this repo:
     `git config user.name <github-login>` and `git config user.email <id>+<github-login>@users.noreply.github.com`
     (your address is on github.com/settings/emails).
   - CI runs it on every push.

## Notes

- Battery energy comes from the car in kJ; values are converted to kWh.
- `summary` assumes 12% charging loss and a 2.3 kW home socket (`CHARGE_LOSS`, `SOCKET_KW` in `views.py`).
- After a forced wake, some cars first report range 0. The client re-reads up to 3 times, 15 s apart.

## Development

```bash
.venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest
python3 scripts/check_private.py --all
```

Tests use invented data only.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `bad interpreter` after moving or renaming the repo folder | `.venv` stores its absolute path | `rm -rf .venv`, then repeat the install steps. `.venv` holds no private data. |
| Pasted commands hang at a `quote>` prompt in zsh | zsh does not treat `#` as a comment in an interactive shell; an apostrophe in a comment opens a quote | Paste without the comments, or run `setopt interactive_comments` |
| `OtpRequired` in the daily log | Kia asked for a one-time code | Run `kia-stats status` in a terminal once |
| `range_km` is `null` | the car reported range 0 after a wake-up | Run `kia-stats status` again a few minutes later |

## License

MIT. See `LICENSE`.
