# Security

This tool handles a login to a car account. Treat it that way.

- The Kia password is read from 1Password, the system keychain or the environment. It is never written to a file.
- The Kia login token is cached in the system keychain with the password removed. Anyone with the token can use the account until it expires. `kia-stats auth logout` deletes it.
- The tool is read-only. It sends no commands to the car.
- `kia-stats serve` binds to 127.0.0.1. Exposing it on a network needs `--allow-remote` and a bearer token. Any local app can still read the data, including the car's location.
- The data dir holds location history. Keep it on an encrypted disk.

## Reporting a problem

Open a GitHub issue without personal data, or use GitHub's private vulnerability reporting on this repository.
Never paste tokens, passwords, VINs, email addresses or locations into an issue.
