# feishu-claude-skill

A Claude Code skill that sets up a Feishu (Lark) bot connected to Claude CLI — install in seconds with just 3 IDs.

## What it does

Installs **feishu-claude-relay**, a background service that:
- Listens to a Feishu chat via WebSocket (no polling, real-time)
- Forwards messages to Claude CLI
- Maintains conversation history per chat session
- Replies back to Feishu with Claude's response

## Install the skill

Copy the skill to your Claude Code skills directory:

```bash
git clone https://github.com/Hector-xue/feishu-claude-skill ~/.claude/skills/feishu-claude-setup
```

## Usage

In Claude Code, run:

```
/feishu-claude-setup
```

Claude will ask for 3 values, then handle everything automatically:

| Input | Example |
|-------|---------|
| Feishu App ID | `cli_xxxxxxxxxxxxxxxxx` |
| Feishu App Secret | `xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx` |
| Chat ID | `oc_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx` |

## Feishu Open Platform setup

In your app at [open.feishu.cn](https://open.feishu.cn):

1. **App Features → Bot** — enable bot capability
2. **Event Subscriptions** — add event `im.message.receive_v1`, connection mode = **Long connection**
3. **Permissions** — grant `im:message` and `im:message.react:write`

## Chat commands

| Message | Effect |
|---------|--------|
| Any text | Claude replies, conversation context preserved |
| `/reset` | Clear history, start fresh |
| `/help` | Show commands |

## Requirements

- Linux with systemd
- Claude Code CLI installed
- Python 3 (skill auto-installs `lark-oapi` if missing)
