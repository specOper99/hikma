#!/bin/bash
# The clean-machine test: install Hikma the way the README says, on a machine that has none of the services it
# manages, start it with the starter settings, and check that the dashboard and its API answer.
#
#   scripts/install-test.sh pipx|checkout             as a new user would: `hikma install` starts the user service
#   scripts/install-test.sh pipx|checkout --by-hand   where a user service cannot be started: runs `hikma serve` itself
#
# It installs into $HOME and uses port 8090, so it refuses to run where Hikma is already set up. CI runs it on a
# fresh machine. To try it on your own, give it an empty home and a network of its own:
#   unshare -rn sh -c 'ip link set lo up; HOME=$(mktemp -d) XDG_RUNTIME_DIR=$(mktemp -d) scripts/install-test.sh pipx --by-hand'
set -euo pipefail

way="${1:-}"
by_hand="${2:-}"
case "$way" in pipx | checkout) ;; *) echo "usage: scripts/install-test.sh pipx|checkout [--by-hand]" >&2; exit 2 ;; esac
top="$(cd "$(dirname "$0")/.." && pwd)"
url="http://127.0.0.1:8090"
log="$(mktemp)"
served=""

step() { printf '\n== %s\n' "$*"; }
show_log() {
  if [ -n "$by_hand" ]; then tail -n 40 "$log" >&2; else journalctl --user -u hikma.service --no-pager -n 40 >&2 || true; fi
}
fail() { echo "FAILED: $*" >&2; show_log; exit 1; }
finish() { if [ -n "$served" ]; then kill "$served" 2>/dev/null || true; fi; }
trap finish EXIT

if [ -e "$HOME/.config/hikma" ] || [ -e "$HOME/.local/share/hikma" ]; then
  echo "This is not a clean machine: Hikma is set up for $HOME. Nothing was changed." >&2; exit 2
fi
if curl -s -o /dev/null -m 2 "$url/"; then echo "Something already answers on $url. Nothing was changed." >&2; exit 2; fi

step "Install ($way)"
export PATH="$HOME/.local/bin:$PATH"
if [ "$way" = pipx ]; then
  pipx install "$top"   # the README's `pipx install git+https://…`, from this checkout so that it tests this commit
  hikma install ${by_hand:+--no-start}
else
  "$top/scripts/install.sh" ${by_hand:+--no-start}
fi
command -v hikma >/dev/null || fail "there is no hikma command on the PATH after the install"
test -f "$HOME/.config/hikma/config.toml" || fail "the install wrote no starter settings"
test -f "$HOME/.config/systemd/user/hikma.service" || fail "the install wrote no user service"

step "Start"
if [ -n "$by_hand" ]; then
  hikma serve >"$log" 2>&1 &
  served=$!
else
  systemctl --user is-enabled --quiet hikma.service || fail "the service is not enabled"
fi
for _ in $(seq 1 60); do curl -sf -o /dev/null -m 2 "$url/api/status" && break; sleep 0.5; done
curl -sf -o /dev/null -m 5 "$url/api/status" || fail "the dashboard does not answer on $url"
[ -n "$by_hand" ] || systemctl --user is-active --quiet hikma.service || fail "the service is not active"

step "The page and what it loads"
curl -sf -m 5 "$url/" | grep -q '/static/js/app.js' || fail "the page does not load the app"
for file in js/app.js js/preact.js css/app.css icons.svg js/i18n/ar.js; do
  curl -sf -o /dev/null -m 5 "$url/static/$file" || fail "/static/$file is missing from the install"
done

step "Every page's data, on a machine with nothing to manage"
python3 - "$url" <<'EOF' || fail "a route did not answer"
import json, sys, urllib.request

base, bad = sys.argv[1], []
routes = ["status", "help", "checks", "doctor", "now", "events", "history", "fit", "planner", "library", "gpu", "ledger", "tools",
          "held", "schedule", "templates", "gallery", "stats", "hardware", "system", "inventory", "tasks", "uptime", "crashes",
          "power-calendar", "model-updates", "side-by-side", "tokens", "chat-keys", "webhooks", "processes", "ports", "sessions",
          "containers", "alert-rules", "mute", "backups", "speedtests", "mode-plan"]
for name in routes:
    try:
        with urllib.request.urlopen(f"{base}/api/{name}", timeout=30) as r:
            json.load(r)
    except Exception as e:  # an error page, a closed connection or an answer that is not JSON
        bad.append(f"/api/{name}: {e}")
print(f"{len(routes) - len(bad)} of {len(routes)} routes answer")
print("\n".join(bad))
status = json.load(urllib.request.urlopen(base + "/api/status", timeout=10))
print("services:", ", ".join(f"{s['name']} {s.get('state') or s.get('active')}" for s in status.get("services", [])))
sys.exit(1 if bad else 0)
EOF

step "Who may ask"
expect() {   # expect <status> <what it would mean otherwise> <curl arguments…>
  local want="$1" what="$2" got
  shift 2
  got="$(curl -s -o /dev/null -m 5 -w '%{http_code}' "$@")" || true
  [[ "$got" =~ ^($want)$ ]] || fail "$what (answered $got, expected $want)"
}
# 503 is the same refusal with a hint: Tailscale is in the settings but this machine has no name on a tailnet yet
expect '403|503' "a request under another host name was answered" -H 'Host: evil.example' "$url/api/status"
expect 403 "an action without the X-Hikma header was accepted" -d '{"price": 0.2}' "$url/api/energy-price"
expect 401 "the chat API answered without a key" "$url/v1/models"

step "An action, and the data folder"
curl -sf -m 10 -H 'X-Hikma: 1' -d '{"price": 0.2}' "$url/api/energy-price" | grep -q '"ok": true' || fail "an action failed"
curl -sf -m 10 "$url/api/stats" | grep -q '"energy_price": 0.2' || fail "the action's change was not kept"
test -d "$HOME/.local/share/hikma" || fail "there is no data folder"

step "The command"
hikma status >/dev/null || fail "hikma status failed"
hikma doctor || true   # it lists what a bare machine lacks; that is its job, not a failure
hikma events >/dev/null || fail "hikma events failed"

if [ -z "$by_hand" ]; then
  step "A restart"
  systemctl --user restart hikma.service
  for _ in $(seq 1 60); do curl -sf -o /dev/null -m 2 "$url/api/status" && break; sleep 0.5; done
  curl -sf -m 10 "$url/api/stats" | grep -q '"energy_price": 0.2' || fail "the dashboard did not come back with its settings after a restart"
  journalctl --user -u hikma.service --no-pager >"$log" 2>&1 || true
fi

step "Its own log"
if grep -q 'Traceback' "$log"; then fail "the dashboard's log has an error in it"; fi
echo
echo "Hikma installs and runs on a clean machine ($way${by_hand:+, started by hand})."
