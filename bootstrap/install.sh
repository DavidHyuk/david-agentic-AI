#!/usr/bin/env bash
# __author__ = 'David Choi (bestshoot21@gmail.com)'
#
# One-shot bootstrap for David's personalized Hermes agent.
# Installs the Hermes runtime (if missing), stages this repo's config into
# ~/.hermes, points the agent at the local DGX Spark vLLM endpoint, and prints
# the remaining interactive steps (paper timer, gateway link, cron).
#
# Safe to re-run: staging is idempotent and backs up anything it overwrites.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HERMES_HOME="${HERMES_HOME:-$HOME/.hermes}"

say() { printf '\n\033[1;36m== %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m[!] %s\033[0m\n' "$*"; }

say "1/6  Ensuring Python deps for the config tooling"
python3 -m pip install --quiet --user -r "$REPO_ROOT/requirements.txt" || \
  warn "Could not pip install deps; ensure PyYAML + pytest are available."

say "2/6  Installing the Hermes Agent runtime"
if command -v hermes >/dev/null 2>&1; then
  echo "hermes already installed: $(command -v hermes)"
else
  echo "Installing hermes-agent via pip..."
  if python3 -m pip install --quiet --user hermes-agent; then
    echo "Installed hermes-agent."
  else
    warn "pip install hermes-agent failed. Falling back to the official installer:"
    warn "  curl -fsSL https://raw.githubusercontent.com/NousResearch/hermes-agent/main/scripts/install.sh | bash"
    warn "Re-run this script after Hermes is on PATH."
  fi
fi

say "3/6  Staging skills, memory, SOUL, scripts, and config into $HERMES_HOME"
HERMES_HOME="$HERMES_HOME" python3 "$REPO_ROOT/bootstrap/stage.py" --home "$HERMES_HOME"

# Seed the local-endpoint API key into .env if not already present.
ENV_FILE="$HERMES_HOME/.env"
if [ ! -f "$ENV_FILE" ] || ! grep -q '^OPENAI_API_KEY=' "$ENV_FILE" 2>/dev/null; then
  echo "OPENAI_API_KEY=sk-local-no-key-required" >> "$ENV_FILE"
  chmod 600 "$ENV_FILE" 2>/dev/null || true
  echo "Seeded local endpoint key into $ENV_FILE"
fi

say "4/6  Installing the Hermes Built-in Browser runtime"
bash "$REPO_ROOT/browser/setup_browser.sh"

say "5/6  Verifying the staged local model provider configuration"
if command -v hermes >/dev/null 2>&1; then
  hermes config check 2>/dev/null || true
  echo "Confirm the served model name with: curl -s localhost:8003/v1/models"
else
  warn "hermes CLI not found; the model settings are already in config.yaml via stage.py."
fi

say "6/6  Next — service and interactive setup"
cat <<'STEPS'
  a) Start the default local model (Qwen4-35B-A3B FP8, qwen4-spark Docker vLLM):
       cd /home/david/workspace/qwen4-spark
       ./spark.sh config k3 && ./spark.sh start k3
       python3 switch_hermes.py install --context 262144
       bash /home/david/workspace/David-Agent/local-model/install_service.sh --no-start
       journalctl --user -u hermes-vllm.service -f

     Rollback: the previous Qwen3.8 Flash-Next GGUF/llama.cpp stack via
     local-model/run_flash_next.sh. Legacy model checkpoints are managed
     separately in /home/david/workspace/models.
     To add one: cd /home/david/workspace/models && python3 download_model.py OWNER/MODEL

  b) Verify a plain chat works:
       hermes -z "Say hi and tell me which model you are."

  c) Install the independent daily paper-ingestion timer:
       bash /home/david/workspace/David-Agent/bootstrap/install_papers_service.sh

  d) Connect Telegram (bot token + David's private chat, one-time):
       hermes gateway setup        # choose Telegram
       hermes gateway install      # run the gateway as a service (needed for cron)
       bash /home/david/workspace/David-Agent/bootstrap/install_cron_watchdog.sh

  e) Register the scheduled Telegram briefs (after the gateway is up):
       python3 /home/david/workspace/David-Agent/bootstrap/register_cron.py --dry-run
       python3 /home/david/workspace/David-Agent/bootstrap/register_cron.py

  f) Drop English lessons (audio + corrections) into ~/english-lessons/

  Google Calendar is intentionally deferred. Its read-only setup is retained in
  docs/google-calendar-mcp.md for a later reactivation.
STEPS
echo
echo "Done. Repo is the source of truth — edit, then re-run stage.py to re-sync."
