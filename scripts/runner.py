"""Run claude CLI, manage session continuity per chat."""

import asyncio
import json
import logging
import os
import subprocess
from config import CLAUDE_BIN, ADMIN_SENDER_IDS, SESSIONS_FILE, STATE_DIR

log = logging.getLogger(__name__)

_sessions: dict[str, str] = {}  # feishu chat_id → claude session_id
_sessions_dirty = False


def _load_sessions() -> None:
    global _sessions
    try:
        with open(SESSIONS_FILE) as f:
            _sessions = json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        _sessions = {}


def _save_sessions() -> None:
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(SESSIONS_FILE, "w") as f:
        json.dump(_sessions, f, indent=2)


_load_sessions()


async def run_claude(chat_id: str, sender_id: str, user_message: str) -> str:
    session_id = _sessions.get(chat_id)
    allow_bash = sender_id in ADMIN_SENDER_IDS

    cmd = [CLAUDE_BIN, "--output-format", "json"]
    if allow_bash:
        cmd += ["--allowedTools", "Bash,Read,Write,Edit,Glob,Grep"]
    else:
        cmd += ["--allowedTools", ""]  # text-only, no tools
    if session_id:
        cmd += ["--resume", session_id]
    cmd += ["-p", user_message]

    log.info("Running claude for chat=%s session=%s bash=%s", chat_id, session_id, allow_bash)

    try:
        proc = await asyncio.get_event_loop().run_in_executor(
            None,
            lambda: subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=300,
                env={**os.environ, "COLUMNS": "120"},
            ),
        )
    except subprocess.TimeoutExpired:
        return "⏱ 执行超时（5分钟限制），请重试或简化请求。"
    except Exception as e:
        log.exception("claude subprocess error")
        return f"❌ 执行错误：{e}"

    stdout = proc.stdout.strip()
    if not stdout:
        stderr = proc.stderr.strip()
        log.warning("claude empty stdout, stderr: %s", stderr[:200])
        return f"❌ Claude 无响应：{stderr[:300]}" if stderr else "❌ Claude 无响应。"

    try:
        data = json.loads(stdout)
    except json.JSONDecodeError:
        # Fallback: return raw output
        return stdout[:3800]

    if data.get("is_error") or data.get("subtype") == "error":
        return f"❌ {data.get('result', '未知错误')}"

    new_session_id = data.get("session_id")
    if new_session_id:
        _sessions[chat_id] = new_session_id
        _save_sessions()

    return data.get("result", "（无输出）")


def reset_session(chat_id: str) -> bool:
    """Clear conversation history for a chat. Returns True if session existed."""
    existed = chat_id in _sessions
    _sessions.pop(chat_id, None)
    _save_sessions()
    return existed
