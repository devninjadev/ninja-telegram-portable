"""One explicit Telegram delivery. Default mode only prepares a local preview."""
import argparse
import hashlib
import json
import os
import secrets
import stat
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, build_opener

if "identity" not in sys.modules:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "telegram-probe" / "scripts"))
from identity import configured_bot_id, NoRedirect, SafeError, checked_room, verified_secret

MAX_FILE = 50_000_000
MAX_REPLY = 262144


def attachment(name):
    if (not isinstance(name, str) or not name or name.startswith(".")
            or any(c in name for c in '/\\":') or not name.isprintable()
            or len(name.encode()) > 255):
        raise SafeError("invalid_filename")
    try:
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as stream:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_FILE:
                raise SafeError("invalid_file_or_size")
            data = stream.read(MAX_FILE + 1)
            if len(data) != info.st_size:
                raise SafeError("file_changed")
            return data
    except OSError:
        raise SafeError("file_unavailable") from None


def prepare(room, text, filename, thread):
    if type(room) is not int or room >= 0:
        raise SafeError("invalid_room")
    if thread is not None and (type(thread) is not int or thread <= 0):
        raise SafeError("invalid_thread")
    document = filename is not None
    if (not isinstance(text, str) or "\x00" in text or len(text) > (1024 if document else 4096)
            or (not document and not text.strip())):
        raise SafeError("invalid_caption" if document else "invalid_text")
    fields = {"chat_id": room}
    if thread is not None:
        fields["message_thread_id"] = thread
    if document:
        data = attachment(filename)
        if text:
            fields["caption"] = text
        draft = dict(method="sendDocument", filename=filename, size=len(data),
                     file_sha256=hashlib.sha256(data).hexdigest())
    else:
        data = None
        fields["text"] = text
        draft = dict(method="sendMessage")
    draft.update(bot_id=configured_bot_id(), **fields)
    canonical = json.dumps(draft, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    draft["digest"] = hashlib.sha256(canonical.encode()).hexdigest()
    return draft, fields, data


def multipart(fields, filename, data):
    boundary = secrets.token_hex(24)
    marker = ("--" + boundary).encode()
    parts = []
    for key, value in fields.items():
        parts.extend((marker, f'Content-Disposition: form-data; name="{key}"'.encode(),
                      b"", str(value).encode()))
    parts.extend((marker, f'Content-Disposition: form-data; name="document"; filename="{filename}"'.encode(),
                  b"Content-Type: application/octet-stream", b"", data, marker + b"--", b""))
    return b"\r\n".join(parts), "multipart/form-data; boundary=" + boundary


def deliver(draft, fields, data):
    document = data is not None
    if document:
        body, mime = multipart(fields, draft["filename"], data)
    else:
        body, mime = json.dumps(fields, ensure_ascii=False).encode(), "application/json"
    secret = verified_secret(configured_bot_id())
    permission = "can_send_documents" if document else "can_send_messages"
    chat = checked_room(secret, configured_bot_id(), fields["chat_id"], permission)
    if "message_thread_id" in fields and chat["type"] != "supergroup":
        raise SafeError("invalid_thread")
    if secret.encode() in body:
        raise SafeError("sensitive_payload")
    method = "sendDocument" if document else "sendMessage"
    url = "https://api.telegram.org/bot" + quote(secret, safe="") + "/" + method
    request = Request(url, data=body, headers={"Content-Type": mime})
    try:
        with build_opener(NoRedirect()).open(request, timeout=90 if document else 20) as response:
            if response.status != 200 or response.headers.get_content_type() != "application/json":
                raise SafeError("delivery_unknown")
            raw = response.read(MAX_REPLY + 1)
        if len(raw) > MAX_REPLY:
            raise SafeError("delivery_unknown")
        payload = json.loads(raw)
        msg = payload["result"]
        sent_chat = msg["chat"]
        mid = msg["message_id"]
        if (payload.get("ok") is not True or type(mid) is not int or mid <= 0
                or type(sent_chat["id"]) is not int or sent_chat["id"] != chat["id"]
                or sent_chat["type"] != chat["type"]
                or ("message_thread_id" in fields and msg.get("message_thread_id") != fields["message_thread_id"])):
            raise SafeError("delivery_unknown")
        return {"sent": True, "chat_id": chat["id"], "message_id": mid, "method": method}
    except HTTPError as exc:
        exc.close()
        raise SafeError("send_rejected" if 400 <= exc.code < 500 else "delivery_unknown", exc.code) from None
    except Exception:
        raise SafeError("delivery_unknown") from None


def run(room, text, filename=None, thread=None, *, send=False, confirm=None):
    try:
        draft, fields, data = prepare(room, text, filename, thread)
        if send is False and confirm is None:
            return {"preview": True, "sent": False, **draft}
        if (send is not True or not isinstance(confirm, str) or not confirm.isascii()
                or not secrets.compare_digest(confirm, draft["digest"])):
            raise SafeError("confirmation_mismatch")
        return deliver(draft, fields, data)
    except SafeError as exc:
        return exc.result
    except Exception:
        return {"error": "preparation_failed"}


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--room", type=int, required=True, action="append")
    parser.add_argument("--thread", type=int, action="append")
    parser.add_argument("--file", action="append")
    parser.add_argument("--send", action="store_true")
    parser.add_argument("--confirm")
    args = parser.parse_args()
    if any(items and len(items) != 1 for items in (args.room, args.thread, args.file)):
        parser.error("one destination, one optional topic, one optional document")
    filename = args.file[0] if args.file else None
    thread = args.thread[0] if args.thread else None
    try:
        text = sys.stdin.buffer.read(16385).decode("utf-8")
        result = run(args.room[0], text, filename, thread, send=args.send, confirm=args.confirm)
    except UnicodeError:
        result = {"error": "invalid_utf8"}
    print(json.dumps(result, ensure_ascii=False))
    return int("error" in result)


if __name__ == "__main__":
    sys.exit(main())
