"""
feishu-claude-relay
-------------------
Connects to Feishu via WebSocket (lark_oapi) and forwards P2P messages to Claude CLI.

Trigger: any P2P message from an allowed sender.

Special commands (case-insensitive):
  /reset — clear conversation history for this chat
  /help  — show help
"""

import asyncio
import json
import logging
import os
import re
import sys
import threading
from collections import deque
from typing import Any, Optional

import lark_oapi as lark
from lark_oapi.api.im.v1 import (
    CreateMessageRequest,
    CreateMessageRequestBody,
    CreateMessageReactionRequest,
    CreateMessageReactionRequestBody,
    DeleteMessageReactionRequest,
    ReplyMessageRequest,
    ReplyMessageRequestBody,
)
from lark_oapi.event.dispatcher_handler import EventDispatcherHandler
from lark_oapi.ws import Client as FeishuWSClient

from config import (
    FEISHU_APP_ID, FEISHU_APP_SECRET, FEISHU_DOMAIN,
    ALLOWED_SENDER_IDS, ALLOWED_CHAT_IDS, SEEN_IDS_FILE, SEEN_IDS_MAX, STATE_DIR,
)
from formatter import build_reply_messages
from runner import run_claude, reset_session

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    stream=sys.stdout,
)
log = logging.getLogger("relay")

# ── Feishu client (singleton) ──────────────────────────────────────────────────

_client: Optional[lark.Client] = None


def get_client() -> lark.Client:
    global _client
    if _client is None:
        domain = lark.FEISHU_DOMAIN if FEISHU_DOMAIN == "feishu" else lark.LARK_DOMAIN
        _client = (
            lark.Client.builder()
            .app_id(FEISHU_APP_ID)
            .app_secret(FEISHU_APP_SECRET)
            .domain(domain)
            .build()
        )
    return _client


# ── Message dedup ──────────────────────────────────────────────────────────────

_seen_ids: deque[str] = deque(maxlen=SEEN_IDS_MAX)
_seen_lock = threading.Lock()


def _load_seen() -> None:
    try:
        with open(SEEN_IDS_FILE) as f:
            ids = json.load(f)
            _seen_ids.extend(ids[-SEEN_IDS_MAX:])
    except (FileNotFoundError, json.JSONDecodeError):
        pass


def _save_seen() -> None:
    os.makedirs(STATE_DIR, exist_ok=True)
    with open(SEEN_IDS_FILE, "w") as f:
        json.dump(list(_seen_ids), f)


def _is_seen(mid: str) -> bool:
    with _seen_lock:
        if mid in _seen_ids:
            return True
        _seen_ids.append(mid)
        _save_seen()
        return False


# ── Per-chat asyncio locks ─────────────────────────────────────────────────────

_chat_locks: dict[str, asyncio.Lock] = {}
_lock_registry_lock = threading.Lock()


def _get_chat_lock(chat_id: str) -> asyncio.Lock:
    with _lock_registry_lock:
        if chat_id not in _chat_locks:
            _chat_locks[chat_id] = asyncio.Lock()
        return _chat_locks[chat_id]


# ── Feishu API helpers ─────────────────────────────────────────────────────────

async def _add_reaction(message_id: str, emoji: str = "ZapEmpty") -> Optional[str]:
    body = (
        CreateMessageReactionRequestBody.builder()
        .reaction_type({"emoji_type": emoji})
        .build()
    )
    req = (
        CreateMessageReactionRequest.builder()
        .message_id(message_id)
        .request_body(body)
        .build()
    )
    try:
        resp = await asyncio.to_thread(get_client().im.v1.message_reaction.create, req)
        if resp and resp.success():
            return getattr(resp.data, "reaction_id", None)
        log.debug("add_reaction rejected: %s %s", getattr(resp, "code", "?"), getattr(resp, "msg", "?"))
    except Exception as e:
        log.warning("add_reaction error: %s", e)
    return None


async def _remove_reaction(message_id: str, reaction_id: str) -> None:
    req = (
        DeleteMessageReactionRequest.builder()
        .message_id(message_id)
        .reaction_id(reaction_id)
        .build()
    )
    try:
        await asyncio.to_thread(get_client().im.v1.message_reaction.delete, req)
    except Exception as e:
        log.warning("remove_reaction error: %s", e)


async def _reply(message_id: str, msg: dict) -> None:
    content_str = json.dumps(msg["content"], ensure_ascii=False)
    req = (
        ReplyMessageRequest.builder()
        .message_id(message_id)
        .request_body(
            ReplyMessageRequestBody.builder()
            .content(content_str)
            .msg_type(msg["msg_type"])
            .build()
        )
        .build()
    )
    try:
        resp = await asyncio.to_thread(get_client().im.v1.message.reply, req)
        if not resp.success():
            log.error("reply failed: %s %s", resp.code, resp.msg)
    except Exception as e:
        log.exception("reply error: %s", e)


async def _send(chat_id: str, msg: dict) -> None:
    content_str = json.dumps(msg["content"], ensure_ascii=False)
    req = (
        CreateMessageRequest.builder()
        .receive_id_type("chat_id")
        .request_body(
            CreateMessageRequestBody.builder()
            .receive_id(chat_id)
            .content(content_str)
            .msg_type(msg["msg_type"])
            .build()
        )
        .build()
    )
    try:
        resp = await asyncio.to_thread(get_client().im.v1.message.create, req)
        if not resp.success():
            log.error("send failed: %s %s", resp.code, resp.msg)
    except Exception as e:
        log.exception("send error: %s", e)


# ── Text extraction ────────────────────────────────────────────────────────────

def _extract_text(message: Any) -> Optional[str]:
    msg_type = getattr(message, "message_type", "") or ""
    if msg_type != "text":
        return None
    raw = getattr(message, "content", "{}") or "{}"
    try:
        content = json.loads(raw)
    except Exception:
        return None
    text = content.get("text", "").strip()
    # Strip @mentions added by Feishu
    text = re.sub(r"@\S+", "", text).strip()
    return text or None


# ── Core handler ───────────────────────────────────────────────────────────────

async def handle_message(data: Any) -> None:
    event = getattr(data, "event", None)
    if event is None:
        return

    message = getattr(event, "message", None)
    sender = getattr(event, "sender", None)
    if not message or not sender:
        return

    message_id: str = getattr(message, "message_id", "") or ""
    chat_id: str = getattr(message, "chat_id", "") or ""
    chat_type: str = getattr(message, "chat_type", "") or ""
    sender_obj = getattr(sender, "sender_id", None)
    sender_id: str = getattr(sender_obj, "open_id", "") or ""

    if not message_id or not chat_id:
        return

    # Dedup
    if _is_seen(message_id):
        log.debug("Duplicate: %s", message_id)
        return

    # Chat whitelist (takes precedence over chat_type filter)
    if ALLOWED_CHAT_IDS:
        if chat_id not in ALLOWED_CHAT_IDS:
            log.debug("Ignoring chat not in whitelist: %s", chat_id)
            return
    else:
        # No whitelist: only respond to P2P chats
        if chat_type != "p2p":
            return

    # Sender whitelist
    if ALLOWED_SENDER_IDS and sender_id not in ALLOWED_SENDER_IDS:
        log.info("Ignoring sender not in whitelist: %s", sender_id)
        return

    text = _extract_text(message)
    if text is None:
        return

    log.info("P2P message from %s [chat=%s]: %s", sender_id, chat_id, text[:80])

    # Special commands
    cmd_lower = text.strip().lower()
    if cmd_lower == "/reset":
        existed = reset_session(chat_id)
        reply_text = "✅ 对话已重置，开始新会话。" if existed else "ℹ️ 没有历史记录。"
        await _send(chat_id, {"msg_type": "text", "content": {"text": reply_text}})
        return
    if cmd_lower in ("/help", "help", "帮助"):
        help_text = (
            "🤖 Claude 飞书助手\n\n"
            "直接发送消息即可，我会保留本次对话的上下文。\n\n"
            "命令：\n"
            "• /reset — 清除对话历史，重新开始\n"
            "• /help  — 显示本帮助"
        )
        await _send(chat_id, {"msg_type": "text", "content": {"text": help_text}})
        return

    # Serialize per chat to avoid concurrent requests on same session
    async with _get_chat_lock(chat_id):
        reaction_id = await _add_reaction(message_id, "ZapEmpty")
        try:
            response = await run_claude(chat_id, sender_id, text)
        except Exception as e:
            log.exception("run_claude error")
            response = f"❌ 内部错误：{e}"
        finally:
            if reaction_id:
                await _remove_reaction(message_id, reaction_id)

        messages = build_reply_messages(response)
        for i, msg in enumerate(messages):
            if i == 0:
                await _reply(message_id, msg)
            else:
                await _send(chat_id, msg)


# ── Event callback (called on SDK thread) ─────────────────────────────────────

_loop: Optional[asyncio.AbstractEventLoop] = None


def _on_message_receive(data: Any) -> None:
    global _loop
    if _loop is None:
        log.warning("Event loop not ready, dropping event")
        return
    asyncio.run_coroutine_threadsafe(handle_message(data), _loop)


# ── Main ───────────────────────────────────────────────────────────────────────

def main() -> None:
    global _loop

    _load_seen()
    log.info("Starting feishu-claude-relay (app_id=%s)", FEISHU_APP_ID)

    _loop = asyncio.new_event_loop()
    asyncio.set_event_loop(_loop)

    event_handler = (
        EventDispatcherHandler.builder("", "")
        .register_p2_im_message_receive_v1(_on_message_receive)
        .build()
    )

    ws_client = FeishuWSClient(
        FEISHU_APP_ID,
        FEISHU_APP_SECRET,
        event_handler=event_handler,
        log_level=lark.LogLevel.INFO,
    )

    # Run WebSocket in a daemon thread; keep main thread on the event loop
    t = threading.Thread(target=ws_client.start, daemon=True, name="feishu-ws")
    t.start()

    log.info("WebSocket thread started, event loop running")
    try:
        _loop.run_forever()
    except KeyboardInterrupt:
        log.info("Shutting down")


if __name__ == "__main__":
    main()
