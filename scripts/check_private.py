#!/usr/bin/env python3
"""Fail if anything private is about to enter git.

Checks every file git would commit (staged files, or all tracked files with --all):
  1. forbidden file names: .env, config.env, history, logs, state/token files, *.json(l) data
  2. patterns: email addresses, 1Password secret references, service account tokens,
     GPS-style coordinates, VINs, private keys
  3. your own private words: one per line in <data dir>/private-words.txt
     (email, name, street, car values...). That file lives outside the repo.

Usage:
  python3 scripts/check_private.py            # staged files (pre-commit hook)
  python3 scripts/check_private.py --all      # every tracked file (CI)
  python3 scripts/check_private.py --all --words PATH
Exit code 1 on any finding. Never prints the matched private word itself.
"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

FORBIDDEN_NAMES = re.compile(
    r"(^|/)(\.env(\..*)?|config\.env|private-words\.txt|state\.json|token\.json|"
    r"snapshots\.jsonl|daily\.json|.*\.jsonl|history/.*|logs/.*|.*\.log|\.venv/.*)$"
)
ALLOWED_NAMES = {".env.example"}

PATTERNS = {
    "email address": re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    "1Password secret reference": re.compile(r"op://[^\s\"'<>`)\]]+"),
    "1Password service account token": re.compile(r"ops_[A-Za-z0-9_\-]{20,}"),
    "GPS coordinate pair": re.compile(r"-?\d{1,3}\.\d{4,}\s*[,;]\s*-?\d{1,3}\.\d{4,}"),
    "VIN": re.compile(r"\b(?=[A-HJ-NPR-Z0-9]{17}\b)(?=.*\d)(?=.*[A-Z])[A-HJ-NPR-Z0-9]{17}\b"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}
# Placeholders the docs and tests may show. Anything else matching a pattern fails.
ALLOWED_MATCHES = {
    "op://vault/item/password",
    "op://v/i/password",
}
RESERVED_EMAIL_DOMAINS = ("example.com", "example.org", "example.net", "example.invalid")


def allowed(label: str, text: str) -> bool:
    if text in ALLOWED_MATCHES:
        return True
    if label == "email address":
        return text.lower().rsplit("@", 1)[-1] in RESERVED_EMAIL_DOMAINS
    return False


SELF = "scripts/check_private.py"


def git_files(all_files: bool) -> list[str]:
    cmd = ["git", "ls-files"] if all_files else ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, check=True).stdout
    except FileNotFoundError:
        sys.exit("check_private: git is not installed.")
    except subprocess.CalledProcessError:
        print("check_private: not a git repository. Run it from the repo folder after `git init`.",
              file=sys.stderr)
        sys.exit(2)
    return [line for line in out.splitlines() if line]


def default_words_file() -> Path | None:
    raw = os.environ.get("KIA_DATA_DIR")
    if raw:
        return Path(raw).expanduser() / "private-words.txt"
    home = Path.home()
    for base in (home / "Library" / "Application Support", home / ".local" / "share"):
        candidate = base / "kia-connect-eu-stats" / "private-words.txt"
        if candidate.exists():
            return candidate
    return None


def load_words(path: Path | None) -> list[str]:
    if not path or not path.exists():
        return []
    words = []
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            words.append(line.lower())
    return words


def read_text(path: str, all_files: bool) -> str | None:
    try:
        if all_files:
            data = Path(path).read_bytes()
        else:  # the staged version, which is what will be committed
            data = subprocess.run(["git", "show", f":{path}"], capture_output=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return None
    if b"\0" in data[:4096]:
        return None
    return data.decode("utf-8", errors="replace")


def author_findings(words: list[str]) -> list[str]:
    """Commit metadata goes public too: the author and committer name and email."""
    out = []
    for role in ("GIT_AUTHOR_IDENT", "GIT_COMMITTER_IDENT"):
        r = subprocess.run(["git", "var", role], capture_output=True, text=True)
        if r.returncode != 0:
            out.append(f"commit {role.split('_')[1].lower()}: no name or email set")
            continue
        m = re.match(r"(.*) <([^>]*)>", r.stdout)
        name, email = (m.group(1), m.group(2)) if m else ("", "")
        who = f"commit {role.split('_')[1].lower()}"
        if not (email.endswith("@users.noreply.github.com")
                or email.rpartition("@")[2] in RESERVED_EMAIL_DOMAINS):
            out.append(f"{who}: email is not a GitHub no-reply address "
                       "(see github.com/settings/emails, then `git config user.email ...`)")
        for i, word in enumerate(words, 1):
            for part, value, fix in (("name", name, "user.name"), ("email", email, "user.email")):
                if word in value.lower():
                    out.append(f"{who} {part}: contains private word #{i} (`git config {fix} ...`)")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--all", action="store_true", help="check every tracked file, not just staged ones")
    ap.add_argument("--words", help="file with private words, one per line")
    args = ap.parse_args()

    words_path = Path(args.words).expanduser() if args.words else default_words_file()
    words = load_words(words_path)
    findings: list[str] = []

    for path in git_files(args.all):
        if FORBIDDEN_NAMES.search(path) and Path(path).name not in ALLOWED_NAMES:
            findings.append(f"{path}: private file must not be committed")
            continue
        if path == SELF:
            continue
        text = read_text(path, args.all)
        if text is None:
            continue
        low = text.lower()
        for n, line in enumerate(text.splitlines(), 1):
            for label, rx in PATTERNS.items():
                for m in rx.finditer(line):
                    if not allowed(label, m.group(0)):
                        findings.append(f"{path}:{n}: {label}")
        for i, word in enumerate(words, 1):
            if word in low:
                findings.append(f"{path}: contains private word #{i} from {words_path.name}")

    if not args.all:  # pre-commit: also check who the commit will be signed as
        findings += author_findings(words)

    if findings:
        print("PRIVATE DATA CHECK FAILED. Nothing was committed.", file=sys.stderr)
        for f in sorted(set(findings)):
            print("  " + f, file=sys.stderr)
        return 1
    note = f"{len(words)} private words checked" if words else "no private-words.txt found"
    print(f"Private data check passed ({note}).", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
