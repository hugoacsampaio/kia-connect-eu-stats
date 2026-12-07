import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "check_private.py"


def run(repo, *args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], cwd=repo, capture_output=True, text=True)


def set_author(repo, name, email):
    subprocess.run(["git", "config", "user.name", name], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.email", email], cwd=repo, check=True)


def make_repo(tmp_path, files):
    repo = tmp_path / "repo"
    repo.mkdir(parents=True)
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    set_author(repo, "Test Author", "test@example.invalid")
    for name, text in files.items():
        p = repo / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
    subprocess.run(["git", "add", "-A", "-f"], cwd=repo, check=True)
    return repo


def test_clean_repo_passes(tmp_path):
    repo = make_repo(tmp_path, {"a.py": "print('hello')\n", "README.md": "mail you@example.com\n"})
    assert run(repo).returncode == 0


def test_catches_patterns(tmp_path):
    # Built at runtime so this file itself passes the check.
    bad = {
        "a.txt": "contact real.person" + "@" + "mailhost.test\n",
        "b.txt": 'ref = "op' + '://Secret Vault/Item/password"\n',
        "c.txt": "token ops" + "_abcdefghijklmnopqrstuvwxyz0123\n",
        "d.txt": "home 12." + "345678, -1." + "234567\n",
        "e.txt": "vin KNAB" + "1234567890123\n",
    }
    for name, text in bad.items():
        repo = make_repo(tmp_path / name, {name: text})
        assert run(repo).returncode == 1, name


def test_catches_private_files(tmp_path):
    for name in (".env", "config.env", "history/daily.json", "logs/kia-stats.log", "state.json"):
        repo = make_repo(tmp_path / name.replace("/", "_"), {name: "x\n"})
        assert run(repo).returncode == 1, name


def test_private_words(tmp_path):
    words = tmp_path / "private-words.txt"
    words.write_text("# my words\nSecretStreet 12\n")
    repo = make_repo(tmp_path, {"notes.md": "I live at secretstreet 12\n"})
    result = run(repo, "--words", str(words))
    assert result.returncode == 1
    assert "secretstreet" not in result.stderr.lower()   # never echoes the word


def test_author_email_must_be_noreply(tmp_path):
    repo = make_repo(tmp_path, {"a.py": "x = 1\n"})
    set_author(repo, "someone", "someone" + "@" + "mailhost.test")
    result = run(repo)
    assert result.returncode == 1 and "no-reply" in result.stderr
    set_author(repo, "someone", "123+someone" + "@" + "users.noreply.github.com")
    assert run(repo).returncode == 0


def test_author_name_checked_against_private_words(tmp_path):
    words = tmp_path / "private-words.txt"
    words.write_text("Familyname\n")
    repo = make_repo(tmp_path, {"a.py": "x = 1\n"})
    set_author(repo, "Given Familyname", "123+someone" + "@" + "users.noreply.github.com")
    result = run(repo, "--words", str(words))
    assert result.returncode == 1 and "commit author name" in result.stderr
    assert run(repo, "--all", "--words", str(words)).returncode == 0  # CI mode skips identity
