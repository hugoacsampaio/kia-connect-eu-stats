"""kia-stats: command-line interface."""

from __future__ import annotations

import argparse
import getpass
import json
import logging
import logging.handlers
import os
import shutil
import sys
from pathlib import Path

from . import __version__, auth
from .auth import AuthError
from .client import ForceTooSoon, KiaError, KiaStats
from .config import AUTH_METHODS, ensure_private_dir, load_config, resolve_data_dir, write_config

log = logging.getLogger("kia_connect_eu_stats")

EPILOG = """\
Private data (config, history, logs, state) lives in the data dir, never in this repo:
  --data-dir PATH, else $KIA_DATA_DIR, else the platform default
  (macOS: ~/Library/Application Support/kia-connect-eu-stats).
Secrets (password, login token, 1Password token) live in 1Password or the system keychain.

Examples:
  kia-stats init                         create config.env in the data dir
  kia-stats status                       key stats (cloud cache; does not wake the car)
  kia-stats status --force               wake the car first (use rarely)
  kia-stats summary --json               energy in kWh, last 30 days, as JSON
  kia-stats log                          append to history (for a daily job)
  kia-stats history --days 90            daily history kept locally
  kia-stats serve                        local JSON API on http://127.0.0.1:8766
  kia-stats auth set-op-token            store a 1Password service account token
  kia-stats where                        show the data dir and what is stored where
"""


def setup_logging(cfg, verbosity: int, quiet: bool) -> None:
    level = logging.WARNING if quiet else logging.DEBUG if verbosity else getattr(logging, cfg.log_level, logging.INFO)
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    console = logging.StreamHandler(sys.stderr)
    console.setLevel(level if not quiet else logging.WARNING)
    console.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
    root.addHandler(console)
    if verbosity < 2:
        logging.getLogger("hyundai_kia_connect_api").setLevel(logging.WARNING)
    try:
        ensure_private_dir(cfg.log_dir)
        fh = logging.handlers.RotatingFileHandler(cfg.log_dir / "kia-stats.log", maxBytes=1_000_000, backupCount=5)
        fh.setLevel(logging.DEBUG if verbosity else logging.INFO)
        fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        root.addHandler(fh)
    except OSError as exc:
        log.warning("file logging disabled: %s", exc)


def otp_prompt(request) -> tuple[str, str]:
    channel = "EMAIL"
    if getattr(request, "has_sms", False) and input("Send code by SMS instead of email? [y/N] ").lower() == "y":
        channel = "SMS"
    print(f"Kia sends a one-time code by {channel.lower()}.", file=sys.stderr)
    return channel, input("Code: ").strip()


def emit(rows, as_json: bool) -> None:
    if as_json:
        print(json.dumps(rows, indent=2, default=str))
        return
    if isinstance(rows, dict):
        rows = [rows]
    for row in rows:
        title = f"{row.get('name')} ({row.get('model')})" if "name" in row else None
        if title:
            print(title)
        for key, value in row.items():
            if key in ("name", "model"):
                continue
            if isinstance(value, dict):
                value = ", ".join(f"{k}={v}" for k, v in value.items())
            print(f"  {key:<29} {value}")


def cmd_init(args, cfg) -> int:
    print(f"Data dir: {cfg.data_dir}")
    username = input(f"Kia Connect email [{cfg.username or ''}]: ").strip() or cfg.username
    region = input(f"Region, 1 = Europe, 9 = Europe CCI (newer cars) [{cfg.region}]: ").strip() or str(cfg.region)
    method = input(f"Password source {AUTH_METHODS[1:]} [{cfg.auth}]: ").strip().lower() or cfg.auth
    if method not in AUTH_METHODS:
        print(f"Unknown method {method!r}.", file=sys.stderr)
        return 2
    op_ref = cfg.op_ref
    if method in ("op", "auto"):
        op_ref = input(f"1Password secret reference (op://vault/item/password) [{op_ref or ''}]: ").strip() or op_ref
    path = write_config(cfg, {"KIA_USERNAME": username, "KIA_REGION": region, "KIA_AUTH": method, "KIA_OP_REF": op_ref})
    print(f"Wrote {path} (mode 600). It holds no secrets.")
    if method == "keychain":
        print("Next: kia-stats auth set-password")
    return 0


def cmd_import(args, cfg) -> int:
    """Copy settings and history from an older folder into the data dir."""
    src = Path(args.source).expanduser().resolve()
    ensure_private_dir(cfg.data_dir)
    moved = []
    old_env = src / ".env"
    if old_env.exists() and not cfg.config_file.exists():
        shutil.copy2(old_env, cfg.config_file)
        cfg.config_file.chmod(0o600)
        moved.append(".env -> config.env")
    for sub in ("history", "logs"):
        if (src / sub).is_dir():
            ensure_private_dir(cfg.data_dir / sub)
            for f in (src / sub).iterdir():
                target = cfg.data_dir / sub / f.name
                if target.exists() and sub == "logs":
                    # this run already started logs/kia-stats.log; keep the old log beside it
                    target = target.with_name(f"{f.stem}.imported{f.suffix}")
                if not target.exists():
                    shutil.copy2(f, target)
                    moved.append(f"{sub}/{f.name}" + ("" if target.name == f.name else f" -> {target.name}"))
    print("Copied into", cfg.data_dir, ":", ", ".join(moved) or "nothing new")
    print(f"Check it works, then delete the originals in {src}.")
    return 0


def cmd_where(args, cfg) -> int:
    method = auth.resolve_method(cfg)
    rows = {
        "data_dir": str(cfg.data_dir),
        "config_file": f"{cfg.config_file} ({'exists' if cfg.config_file.exists() else 'missing'})",
        "history_dir": str(cfg.history_dir),
        "log_file": str(cfg.log_dir / "kia-stats.log"),
        "username_set": bool(cfg.username),
        "region": cfg.region,
        "password_source": method,
        "keychain_available": auth.keychain_available(),
        "login_token_cached": bool(auth.kc_get(auth.TOKEN_KEY)),
        "op_service_account_token": bool(auth.kc_get(auth.OP_SA_KEY)),
    }
    emit(rows, args.json)
    return 0


def cmd_auth(args, cfg) -> int:
    if args.auth_cmd == "set-password":
        if not cfg.username:
            print("Set KIA_USERNAME first (kia-stats init).", file=sys.stderr)
            return 2
        pw = getpass.getpass(f"Kia Connect password for {cfg.username}: ")
        if not pw:
            print("Nothing stored.", file=sys.stderr)
            return 1
        auth.kc_set(cfg.username, pw)
        auth.forget_token()
        print("Password stored in the keychain.")
    elif args.auth_cmd == "set-op-token":
        token = getpass.getpass("1Password service account token (ops_...): ").strip()
        if not token.startswith("ops_"):
            print("That does not look like a service account token (starts with ops_). Nothing stored.", file=sys.stderr)
            return 1
        auth.kc_set(auth.OP_SA_KEY, token)
        print("Stored in the keychain. `op` will use it; no Touch ID needed.")
    elif args.auth_cmd == "check":
        auth.get_password(cfg, interactive=True)
        print(f"Password source {auth.resolve_method(cfg)!r} works.")
    elif args.auth_cmd == "logout":
        auth.logout(cfg.username)
        print("Removed login token, keychain password and 1Password service account token.")
    return 0


def _common(suppress: bool) -> argparse.ArgumentParser:
    # Subcommands get SUPPRESS defaults so a flag given before the subcommand is not reset.
    d = (lambda v: argparse.SUPPRESS) if suppress else (lambda v: v)
    c = argparse.ArgumentParser(add_help=False)
    c.add_argument("--data-dir", default=d(None), help="private data folder (default: $KIA_DATA_DIR or platform default)")
    c.add_argument("--json", action="store_true", default=d(False), help="print JSON")
    c.add_argument("-v", "--verbose", action="count", default=d(0), help="more logging (-vv includes the Kia library)")
    c.add_argument("-q", "--quiet", action="store_true", default=d(False), help="only warnings and errors")
    return c


def build_parser() -> argparse.ArgumentParser:
    top = _common(suppress=False)
    common = _common(suppress=True)

    p = argparse.ArgumentParser(prog="kia-stats", description="Read key stats for Kia cars from the Kia Connect Europe cloud.",
                                epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter, parents=[top])
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = p.add_subparsers(dest="cmd")

    for name, text in (("status", "key stats"), ("all", "every value the car reports"),
                       ("summary", "energy in kWh, last 30 days")):
        s = sub.add_parser(name, help=text, parents=[common])
        s.add_argument("--force", action="store_true", help="wake the car first (drains 12V; rate-limited)")
        s.add_argument("--yes", action="store_true", help="with --force: ignore the minimum interval")
    sub.add_parser("log", help="append a snapshot and daily stats to history (no wake-up)", parents=[common])
    h = sub.add_parser("history", help="show locally stored history", parents=[common])
    h.add_argument("--days", type=int, help="only the last N days")
    h.add_argument("--snapshots", type=int, metavar="N", help="show the last N snapshots instead")
    s = sub.add_parser("serve", help="local JSON API for other apps", parents=[common])
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8766)
    s.add_argument("--allow-remote", action="store_true", help="allow a non-localhost bind (needs KIA_API_TOKEN)")
    sub.add_parser("init", help="create config.env in the data dir", parents=[common])
    i = sub.add_parser("import", help="copy .env, history/ and logs/ from an older folder", parents=[common])
    i.add_argument("source")
    sub.add_parser("where", help="show where data and secrets are stored", parents=[common])
    a = sub.add_parser("auth", help="manage secrets", parents=[common])
    a.add_argument("auth_cmd", choices=["set-password", "set-op-token", "check", "logout"])
    return p


def main(argv=None) -> int:
    os.umask(0o077)  # every file this tool creates is readable by the owner only
    args = build_parser().parse_args(argv)
    cmd = args.cmd or "status"
    try:
        cfg = load_config(resolve_data_dir(args.data_dir))
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    setup_logging(cfg, args.verbose, args.quiet)

    try:
        if cmd == "init":
            return cmd_init(args, cfg)
        if cmd == "import":
            return cmd_import(args, cfg)
        if cmd == "where":
            return cmd_where(args, cfg)
        if cmd == "auth":
            return cmd_auth(args, cfg)

        kia = KiaStats(cfg, interactive=True, otp_prompt=otp_prompt if sys.stdin.isatty() else None)
        if cmd == "history":
            emit(kia.snapshots(args.snapshots) if args.snapshots else kia.daily_history(args.days), True)
            return 0
        if cmd == "log":
            result = kia.log_snapshot()
            log.info("logged %s car(s); %s days in history", result["cars"], result["days_in_history"])
            if args.json:
                emit(result, True)
            return 0
        if cmd == "serve":
            from .server import serve
            httpd = serve(kia, args.host, args.port, args.allow_remote)
            print(f"Serving on http://{args.host}:{args.port} (Ctrl+C to stop)", file=sys.stderr)
            try:
                httpd.serve_forever()
            except KeyboardInterrupt:
                pass
            return 0

        if getattr(args, "force", False):
            kia.force_refresh(override_interval=args.yes)
        view = {"status": kia.status, "all": kia.everything, "summary": kia.summary}[cmd]
        emit(view(), args.json)
        return 0
    except ForceTooSoon as exc:
        print(exc, "Use --yes to override.", file=sys.stderr)
        return 3
    except (KiaError, AuthError) as exc:
        log.error("%s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
