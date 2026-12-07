# Changelog

## Unreleased

- Pin `hyundai_kia_connect_api` to an exact version. Dependabot opens a pull request for each
  new version, so CI tests it before an upgrade reaches the daily job.

## 0.1.0

- `kia-stats` CLI: `status`, `all`, `summary`, `log`, `history`, `serve`, `init`, `import`, `where`, `auth`.
- `KiaStats` library class for other apps.
- Local read-only JSON API, localhost by default, optional bearer token, cached cloud reads.
- Login methods: 1Password (`op`, with or without a service account), system keychain, environment, prompt.
- Data dir anywhere (`--data-dir`, `KIA_DATA_DIR`); owner-only files; rotating log.
- Rate limit on car wake-ups (`KIA_FORCE_MIN_MINUTES`).
- Private data check (`scripts/check_private.py`), pre-commit hook and CI job. The hook also
  checks the commit author and committer (GitHub no-reply email, no private words).
- macOS daily job installer.
