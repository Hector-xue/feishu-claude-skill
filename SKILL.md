---
name: feishu-claude-setup
description: Set up a Feishu (Lark) bot that forwards messages to Claude CLI as a persistent relay service. Use when the user wants to connect Claude to Feishu, set up a Feishu Claude bot, install feishu-claude-relay, or configure a Feishu bot to chat with Claude.
tools: Bash, Write, Read
---

# Feishu Claude Relay Setup

This skill installs **feishu-claude-relay** — a background service that connects a Feishu bot to Claude via WebSocket. Once installed, any message sent to the bot in the configured chat triggers Claude to respond.

## What You Need From the User

Ask the user for exactly **3 values** before doing anything:

1. **Feishu App ID** — format `cli_xxxxxxxxxxxxxxxxx` (from Feishu Open Platform → Credentials)
2. **Feishu App Secret** — the corresponding secret string
3. **Chat ID** — the Feishu chat/conversation ID where the bot should respond (format `oc_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx`)

If any are missing, stop and ask. Do not proceed with placeholders.

Also ask (optional, can skip with defaults):
- **Admin sender IDs** (`ou_xxx`, comma-separated) — users who can ask Claude to run Bash commands. Leave empty to disable Bash tool entirely.
- **Install path** — where to install the relay (default: `/root/feishu-claude-relay`)

---

## Installation Steps

### Step 1 — Resolve prerequisites automatically

Run this script in full. It finds (or installs) `lark_oapi` and locates the `claude` CLI — both values are needed for the service file.

```bash
# ── 1a. Find Python interpreter that has lark_oapi ──────────────────────────
VENV_PYTHON=""
for candidate in \
    "/root/.hermes/hermes-agent/venv/bin/python" \
    "/root/.hermes/venv/bin/python" \
    "$(which python3 2>/dev/null)" \
    "$(which python 2>/dev/null)"; do
    [ -z "$candidate" ] && continue
    if "$candidate" -c "import lark_oapi" 2>/dev/null; then
        VENV_PYTHON="$candidate"
        echo "✅ lark_oapi found: $VENV_PYTHON"
        break
    fi
done

# ── 1b. If not found, install lark-oapi into the best available Python ───────
if [ -z "$VENV_PYTHON" ]; then
    echo "lark_oapi not found — installing..."
    # Prefer python3, fall back to python
    PY="$(which python3 2>/dev/null || which python 2>/dev/null)"
    if [ -z "$PY" ]; then
        echo "❌ No Python interpreter found. Please install Python 3 first."
        exit 1
    fi
    "$PY" -m pip install --quiet lark-oapi
    if "$PY" -c "import lark_oapi" 2>/dev/null; then
        VENV_PYTHON="$PY"
        echo "✅ lark_oapi installed: $VENV_PYTHON"
    else
        echo "❌ Installation failed. Try manually: pip3 install lark-oapi"
        exit 1
    fi
fi

# ── 1c. Find claude CLI ──────────────────────────────────────────────────────
CLAUDE_BIN=""
for candidate in \
    "$(which claude 2>/dev/null)" \
    "/root/.hermes/node/bin/claude" \
    "/usr/local/bin/claude" \
    "/usr/bin/claude"; do
    [ -z "$candidate" ] && continue
    if [ -x "$candidate" ]; then
        CLAUDE_BIN="$candidate"
        echo "✅ claude CLI found: $CLAUDE_BIN ($($CLAUDE_BIN --version 2>/dev/null))"
        break
    fi
done

# Also try find as last resort
if [ -z "$CLAUDE_BIN" ]; then
    CLAUDE_BIN="$(find /root /usr/local /usr -name "claude" -type f -perm /111 2>/dev/null | head -1)"
    [ -n "$CLAUDE_BIN" ] && echo "✅ claude CLI found via find: $CLAUDE_BIN"
fi

if [ -z "$CLAUDE_BIN" ]; then
    echo "❌ claude CLI not found. Is Claude Code installed?"
    exit 1
fi

echo ""
echo "Summary:"
echo "  VENV_PYTHON = $VENV_PYTHON"
echo "  CLAUDE_BIN  = $CLAUDE_BIN"
```

**Record the two output values** (`VENV_PYTHON` and `CLAUDE_BIN`) — they go into the service file in Step 3.

### Step 2 — Create relay directory and write files

Create `<install_path>/` and write the four Python files from this skill's `scripts/` directory.

The skill's scripts are located at the same directory as this SKILL.md, under `scripts/`. Copy them:

```bash
INSTALL_DIR="/root/feishu-claude-relay"  # adjust if user specified different path
SKILL_DIR="$(dirname "$(realpath "$0")")"  # auto-resolved at runtime by Claude

mkdir -p "$INSTALL_DIR/.state"
```

Write each file by reading from `scripts/` relative to this skill:
- `scripts/config.py` → `$INSTALL_DIR/config.py`
- `scripts/runner.py` → `$INSTALL_DIR/runner.py`
- `scripts/formatter.py` → `$INSTALL_DIR/formatter.py`
- `scripts/relay.py` → `$INSTALL_DIR/relay.py`

**To do this**: Read each script file from the skill's `scripts/` directory and Write it to the install directory. The skill scripts directory is at the same path as this SKILL.md but under `scripts/`.

### Step 3 — Write and install the systemd service

Write this file to `/etc/systemd/system/feishu-claude-relay.service`, substituting the user's values:

```ini
[Unit]
Description=Feishu Claude Relay
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=root
WorkingDirectory=<INSTALL_DIR>
ExecStart=<VENV_PYTHON> relay.py
Restart=on-failure
RestartSec=10

Environment=FEISHU_APP_ID=<APP_ID>
Environment=FEISHU_APP_SECRET=<APP_SECRET>
Environment=FEISHU_DOMAIN=feishu
Environment=ALLOWED_CHAT_IDS=<CHAT_ID>
Environment=ALLOWED_SENDER_IDS=
Environment=ADMIN_SENDER_IDS=<ADMIN_IDS>
Environment=CLAUDE_BIN=<CLAUDE_BIN_PATH>

StandardOutput=journal
StandardError=journal
SyslogIdentifier=feishu-claude-relay

[Install]
WantedBy=multi-user.target
```

Substitute:
- `<INSTALL_DIR>` → actual install path
- `<VENV_PYTHON>` → Python interpreter path found in Step 1
- `<APP_ID>`, `<APP_SECRET>`, `<CHAT_ID>` → user-provided values
- `<ADMIN_IDS>` → user-provided admin sender IDs (or empty)
- `<CLAUDE_BIN_PATH>` → output of `which claude` or the path found in Step 1

### Step 4 — Start and verify

```bash
systemctl daemon-reload
systemctl start feishu-claude-relay
systemctl enable feishu-claude-relay
sleep 3
systemctl status feishu-claude-relay --no-pager
journalctl -u feishu-claude-relay -n 15 --no-pager
```

Look for `connected to wss://` in the logs — this confirms the WebSocket connection to Feishu is live.

---

## Post-Install Checklist

Tell the user to verify the following in the **Feishu Open Platform** (open.feishu.cn) for their app:

| Item | Where to Check |
|------|----------------|
| Bot capability enabled | App Features → Bot |
| `im.message.receive_v1` event subscribed | Event Subscriptions → Add Event |
| Connection mode = **Long connection** (WebSocket) | Event Subscriptions (no callback URL needed) |
| `im:message` permission granted | Permissions & Scopes |
| `im:message.react:write` permission granted | Permissions & Scopes |

---

## User Commands (once running)

Tell the user these commands work inside Feishu chat:

| Message | Effect |
|---------|--------|
| Any text | Claude replies with conversation context preserved |
| `/reset` | Clears conversation history, starts fresh |
| `/help` | Shows available commands |

---

## Useful Management Commands

Show the user these after installation:

```bash
# Watch live logs
journalctl -u feishu-claude-relay -f

# Restart after config changes
systemctl restart feishu-claude-relay

# Check status
systemctl status feishu-claude-relay

# Stop
systemctl stop feishu-claude-relay
```

---

## Troubleshooting

| Symptom | Likely Cause | Fix |
|---------|-------------|-----|
| No `connected to wss://` in logs | Wrong App ID/Secret, or bot not enabled | Check credentials and bot capability |
| Messages received but no reply | `--dangerously-skip-permissions` error (root) | Already handled — uses `--allowedTools` instead |
| `230001 invalid message content` | Wrong Feishu post format | Ensure formatter.py is the latest version from this skill |
| `lark_oapi` import error | Step 1 used wrong Python, or install failed | Re-run Step 1 script; check `ExecStart` in service file points to same Python |
| `claude: command not found` in service | Claude CLI not in PATH at service startup | Step 1 resolves full path automatically; verify `CLAUDE_BIN=` line in service file |
| No messages received at all | Event not subscribed in platform | Subscribe `im.message.receive_v1` in Feishu Open Platform |
