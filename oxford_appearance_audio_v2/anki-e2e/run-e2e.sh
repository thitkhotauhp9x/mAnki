#!/usr/bin/env bash
set -Eeuo pipefail

cd /opt/anki

# Anki bundles Node.js under out/extracted; upstream Just recipes invoke yarn via /usr/bin/env node.
export PATH="/opt/anki/out/extracted/node/bin:${PATH}"
mkdir -p /artifacts

echo "==> Building upstream Anki (pinned release 26.11)"
just build

echo "==> Installing Chromium system dependencies"
./ninja node_modules
NODE_BIN="./out/extracted/node/bin/node"
PLAYWRIGHT_CLI="./out/node_modules/playwright/cli.js"
test -x "$NODE_BIN"
test -f "$PLAYWRIGHT_CLI"
"$NODE_BIN" "$PLAYWRIGHT_CLI" install-deps chromium

echo "==> Preparing writable Anki source, build cache, and runtime directories"
mkdir -p /home/anki/.cache /tmp/runtime-anki
chown -R anki:anki /opt/anki /opt/uv /home/anki /tmp/runtime-anki
chmod 0700 /tmp/runtime-anki

echo "==> Running official Anki Playwright E2E suite as non-root user"
set +e
runuser -u anki -- env \
  HOME=/home/anki \
  XDG_RUNTIME_DIR=/tmp/runtime-anki \
  UV_PYTHON_INSTALL_DIR=/opt/uv/python \
  UV_CACHE_DIR=/opt/uv/cache \
  CARGO_HOME=/opt/cargo \
  RUSTUP_HOME=/opt/rustup \
  PATH="/opt/cargo/bin:/opt/anki/out/extracted/node/bin:/usr/local/bin:/usr/bin:/bin" \
  PLAYWRIGHT_BROWSERS_PATH=/opt/anki/out/playwright-browsers \
  just test-e2e
test_status=$?
set -e

mkdir -p /artifacts
for report in out/e2e-report out/e2e-results; do
  if [ -d "$report" ]; then
    cp -a "$report" /artifacts/
  fi
done

if [ "$test_status" -eq 0 ]; then
  echo "PASS: official Anki E2E suite"
else
  echo "FAIL: official Anki E2E suite (exit $test_status)"
fi

exit "$test_status"
