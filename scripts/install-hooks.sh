#!/bin/sh
# Install a git pre-commit hook that runs the private data check before every commit.
set -eu
ROOT="$(git rev-parse --show-toplevel)"
HOOK="$ROOT/.git/hooks/pre-commit"
cat > "$HOOK" <<'EOF'
#!/bin/sh
exec python3 "$(git rev-parse --show-toplevel)/scripts/check_private.py"
EOF
chmod +x "$HOOK"
echo "Installed $HOOK"
