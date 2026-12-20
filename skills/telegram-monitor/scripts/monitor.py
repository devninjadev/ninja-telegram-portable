"""Read-only preview of the first Bot API page. No message text in output."""
import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

if "identity" not in sys.modules:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "telegram-probe" / "scripts"))
from identity import GROUP_TYPES, SafeError, active, checked_room, first_page, verified_secret

KST = timezone(timedelta(hours=9))
MEDIA = ("photo", "document", "video", "audio", "voice", "animation", "sticker", "video_note")


def preview(updates, rooms, keywords, *, room_types):
    rows = {room: dict(type=room_types[room], messages=0, questions=0, attachments=0,
                       last_kst=None, matches=dict.fromkeys(keywords, 0))
            for room in rooms if type(room) is int and room_types.get(room) in GROUP_TYPES}
    seen = set()
    for update in updates:
        msg = update.get("message") or {}
        chat = msg.get("chat", {})
        room = chat.get("id")
        if type(room) is not int or room not in rows or chat.get("type") != rows[room]["type"]:
            continue
        if msg.get("is_automatic_forward") or (msg.get("sender_chat") or {}).get("type") == "channel":
            continue
        key = (room, msg["message_id"])
        if key in seen or msg.get("from", {}).get("is_bot"):
            continue
        seen.add(key)
        body = (msg.get("text") or msg.get("caption") or "").casefold()
        media = any(field in msg for field in MEDIA)
        if not (body or media or "poll" in msg):
            continue
        row = rows[room]
        row["messages"] += 1
        row["questions"] += int("?" in body or "？" in body)
        row["attachments"] += int(media)
        for term in row["matches"]:
            row["matches"][term] += int(term.casefold() in body)
        when = datetime.fromtimestamp(msg["date"], KST).isoformat()
        row["last_kst"] = max(when, row["last_kst"] or "")
    return dict(scope="first_unconfirmed_page", possibly_truncated=len(updates) >= 100,
                rooms=list(rows.values()))


def discovery_rooms(updates, bot_id):
    rooms = {}
    for update in sorted(updates, key=lambda item: item.get("update_id", -1)
                         if type(item.get("update_id")) is int else -1):
        event = update.get("my_chat_member")
        if not isinstance(event, dict):
            msg = update.get("message") or {}
            chat = msg.get("chat") or {}
            if (type(chat.get("id")) is int and chat["id"] < 0
                    and chat.get("type") in GROUP_TYPES and isinstance(chat.get("title"), str)):
                rooms[chat["id"]] = {k: chat[k] for k in ("id", "type", "title")}
            continue
        chat = event.get("chat")
        old = event.get("old_chat_member")
        new = event.get("new_chat_member")
        if not all(isinstance(item, dict) for item in (chat, old, new)):
            continue
        user = new.get("user")
        old_user = old.get("user")
        if (not isinstance(user, dict) or not isinstance(old_user, dict)
                or user.get("is_bot") is not True or old_user.get("is_bot") is not True
                or type(user.get("id")) is not int or user["id"] != bot_id
                or type(old_user.get("id")) is not int or old_user["id"] != bot_id
                or type(chat.get("id")) is not int or chat["id"] >= 0
                or chat.get("type") not in GROUP_TYPES
                or not isinstance(chat.get("title"), str)):
            continue
        room_id = chat["id"]
        if not active(new):
            rooms.pop(room_id, None)
        elif old.get("status") in ("left", "kicked", "member", "administrator", "creator", "restricted"):
            rooms[room_id] = {"id": room_id, "title": chat["title"], "type": chat["type"]}
    return list(rooms.values())


def discover(bot_id):
    try:
        secret = verified_secret(bot_id)
        updates = first_page(secret)
        rooms = []
        unverified = 0
        for candidate in discovery_rooms(updates, bot_id):
            try:
                chat = checked_room(secret, bot_id, candidate["id"])
            except SafeError as exc:
                if exc.result["error"] != "not_a_member":
                    unverified += 1
                if exc.result.get("http") == 429:
                    raise
                continue
            rooms.append(chat)
        return {"rooms": rooms, "possibly_truncated": len(updates) == 100,
                "unverified": unverified, "scope": "recent_candidates"}
    except SafeError as exc:
        return exc.result


def live(bot_id, rooms, keywords, *, check_only=False):
    if not rooms or any(type(room) is not int or room >= 0 for room in rooms):
        return {"error": "invalid_room"}
    try:
        secret = verified_secret(bot_id)
        chats = [checked_room(secret, bot_id, room) for room in dict.fromkeys(rooms)]
        if check_only:
            return {"rooms": chats}
        types = {chat["id"]: chat["type"] for chat in chats}
        return preview(first_page(secret), types, keywords, room_types=types)
    except SafeError as exc:
        return exc.result
    except Exception:
        return {"error": "request_or_response_failed"}


def demo():
    updates = []
    demo_types = {-1: "group", -2: "supergroup"}
    for i, (room, text) in enumerate([(-1, "일정 변경 공지"), (-1, "마감은 언제인가요?"),
                                       (-2, "오늘은 정상 운영합니다"), (-3, "마감?")]):
        updates.append({"message": {"chat": {"type": demo_types.get(room, "supergroup"), "id": room},
                        "message_id": i + 1, "text": text, "date": 1767225600 + i * 60}})
    return dict(demo=True, **preview(updates, demo_types, ["일정","마감"], room_types=demo_types))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--demo", action="store_true")
    modes.add_argument("--discover", action="store_true")
    modes.add_argument("--live", action="store_true")
    modes.add_argument("--check", action="store_true")
    parser.add_argument("--bot-id", type=int)
    parser.add_argument("--room", type=int, action="append", default=[])
    parser.add_argument("--keyword", action="append", default=[])
    args = parser.parse_args()
    if args.demo:
        result = demo()
    elif args.discover:
        result = discover(args.bot_id)
    else:
        result = live(args.bot_id, args.room, args.keyword, check_only=args.check)
    print(json.dumps(result, ensure_ascii=False, indent=2))
