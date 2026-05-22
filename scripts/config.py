import os

FEISHU_APP_ID = os.environ["FEISHU_APP_ID"]
FEISHU_APP_SECRET = os.environ["FEISHU_APP_SECRET"]
FEISHU_DOMAIN = os.environ.get("FEISHU_DOMAIN", "feishu")

ADMIN_SENDER_IDS: set[str] = set(
    x.strip() for x in os.environ.get("ADMIN_SENDER_IDS", "").split(",") if x.strip()
)
ALLOWED_SENDER_IDS: set[str] = set(
    x.strip() for x in os.environ.get("ALLOWED_SENDER_IDS", "").split(",") if x.strip()
)
ALLOWED_CHAT_IDS: set[str] = set(
    x.strip() for x in os.environ.get("ALLOWED_CHAT_IDS", "").split(",") if x.strip()
)

CLAUDE_BIN = os.environ.get("CLAUDE_BIN", "claude")
MAX_CHUNK = 3800

STATE_DIR = os.path.join(os.path.dirname(__file__), ".state")
SESSIONS_FILE = os.path.join(STATE_DIR, "sessions.json")
SEEN_IDS_FILE = os.path.join(STATE_DIR, "seen_message_ids.json")
SEEN_IDS_MAX = 1000
