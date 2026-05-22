"""Format Claude's markdown response for Feishu post/text messages."""

import re
from config import MAX_CHUNK


def _md_to_feishu_post_content(text: str) -> list[list[dict]]:
    """
    Convert markdown text to Feishu post content (list of paragraph lists).
    Handles: bold, inline code, code blocks, headers, plain text.
    Long text is kept as plain text to avoid rendering issues.
    """
    paragraphs: list[list[dict]] = []
    lines = text.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i]

        # Code block
        if line.startswith("```"):
            lang = line[3:].strip()
            code_lines = []
            i += 1
            while i < len(lines) and not lines[i].startswith("```"):
                code_lines.append(lines[i])
                i += 1
            code = "\n".join(code_lines)
            paragraphs.append([{"tag": "text", "text": f"```{lang}\n{code}\n```"}])
            i += 1
            continue

        # Header → bold text
        header_m = re.match(r"^(#{1,3})\s+(.*)", line)
        if header_m:
            paragraphs.append([{"tag": "text", "text": header_m.group(2), "style": ["bold"]}])
            i += 1
            continue

        # Blank line → empty paragraph (visual spacing)
        if line.strip() == "":
            paragraphs.append([{"tag": "text", "text": ""}])
            i += 1
            continue

        # Regular line: parse inline bold / inline code
        spans = _parse_inline(line)
        paragraphs.append(spans)
        i += 1

    return paragraphs


def _parse_inline(line: str) -> list[dict]:
    spans: list[dict] = []
    # Split on **bold** and `code`
    pattern = re.compile(r"(\*\*(.+?)\*\*|`(.+?)`)")
    pos = 0
    for m in pattern.finditer(line):
        if m.start() > pos:
            spans.append({"tag": "text", "text": line[pos:m.start()]})
        if m.group().startswith("**"):
            spans.append({"tag": "text", "text": m.group(2), "style": ["bold"]})
        else:
            spans.append({"tag": "text", "text": m.group(3), "style": ["inline_code"]})
        pos = m.end()
    if pos < len(line):
        spans.append({"tag": "text", "text": line[pos:]})
    return spans if spans else [{"tag": "text", "text": line}]


def build_reply_messages(text: str) -> list[dict]:
    """
    Split a long response into multiple Feishu messages if needed.
    Each message is a dict with 'msg_type' and 'content'.
    Short plain text → text type; otherwise → post type.
    """
    text = text.strip()
    if not text:
        text = "（无输出）"

    # If short and no special formatting → plain text
    if len(text) <= MAX_CHUNK and "\n" not in text and "```" not in text:
        return [{"msg_type": "text", "content": {"text": text}}]

    # Chunk if too long
    chunks = []
    if len(text) > MAX_CHUNK * 3:
        # Plain-text chunking for very long outputs
        for i in range(0, len(text), MAX_CHUNK):
            chunk = text[i:i + MAX_CHUNK]
            suffix = f"\n\n…（{i // MAX_CHUNK + 1}/{(len(text) - 1) // MAX_CHUNK + 1}）" if len(text) > MAX_CHUNK else ""
            chunks.append({"msg_type": "text", "content": {"text": chunk + suffix}})
        return chunks

    # Use post format for markdown
    post_content = _md_to_feishu_post_content(text)
    return [{
        "msg_type": "post",
        "content": {
            "zh_cn": {
                "content": post_content,
            }
        },
    }]
