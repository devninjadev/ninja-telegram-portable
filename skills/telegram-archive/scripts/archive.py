"""Build a verified Telegram batch and reconcile it with Notion paragraphs."""
from bisect import bisect_right
import hashlib
import os
import uuid
import re
import time
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

if "identity" not in sys.modules:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "telegram-probe" / "scripts"))
from identity import configured_bot_id, configured_username, GROUP_TYPES, SafeError, checked_room, first_page, verified_secret

KST = timezone(timedelta(hours=9))
def notion_id(field):
    try:
        return str(uuid.UUID(os.environ.get("NINJATELEGRAM_NOTION_" + field, "")))
    except ValueError:
        raise SafeError("notion_destination_configuration_required") from None


def prefix():
    return "https://t.me/" + configured_username().lower() + "#nt7-"

MEDIA = "document audio video animation voice video_note photo sticker".split()


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()[:32]


def parse_start(value):
    if value is None or value == "":
        raise SafeError("start_at_required")
    pattern = r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:Z|[+-](?:[01][0-9]|2[0-3]):[0-5][0-9])"
    if not isinstance(value, str) or not re.fullmatch(pattern, value) or value.endswith("-00:00"):
        raise SafeError("invalid_start_at")
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
    except (ValueError, OverflowError):
        raise SafeError("invalid_start_at") from None


def configured_rooms():
    raw = os.environ.get("NINJATELEGRAM_ARCHIVE_ROOM_IDS", "")
    if not re.fullmatch(r"-[1-9][0-9]{0,18}(?:,-[1-9][0-9]{0,18}){0,99}", raw):
        raise SafeError("archive_room_allowlist_required")
    return frozenset(map(int, raw.split(",")))


def collect(*, start_at=None):
    start = parse_start(start_at)
    configured_rooms()
    secret = verified_secret(configured_bot_id())
    return _batch(secret, first_page(secret), start)


def _batch(secret, updates, start):
    allowed = configured_rooms()
    start_epoch = int(start.timestamp())
    before_start = 0
    rooms, rows = {}, {}
    for update in updates:
        msg = update.get("message") or {}
        chat = msg.get("chat") or {}
        rid = chat.get("id")
        user = msg.get("from") or {}
        if (chat.get("type") not in GROUP_TYPES or type(rid) is not int or rid not in allowed
                or user.get("is_bot") or msg.get("is_automatic_forward") or msg.get("sender_chat")):
            continue
        sent = msg.get("date")
        if type(sent) is not int or sent <= 0:
            raise SafeError("invalid_message_date")
        if sent < start_epoch:
            before_start += 1
            continue
        media = [k for k in MEDIA if msg.get(k)]
        text = msg.get("text") or msg.get("caption") or (msg.get("poll") or {}).get("question", "")
        if not text and not media:
            continue
        if rid not in rooms:
            try:
                rooms[rid] = checked_room(secret, configured_bot_id(), rid)
            except SafeError as exc:
                if exc.result["error"] != "not_a_member":
                    raise
                rooms[rid] = None
        current = rooms[rid]
        if not current or current["type"] != chat["type"]:
            continue
        mid = msg.get("message_id")
        name = " ".join(user[k] for k in ("first_name", "last_name") if user.get(k))
        if type(mid) is not int or mid <= 0 or not name:
            raise SafeError("incomplete_message")
        file = next((msg[k]["file_name"] for k in media
                     if isinstance(msg[k], dict) and msg[k].get("file_name")), "")
        try:
            when = datetime.fromtimestamp(sent, KST)
        except (ValueError, OverflowError, OSError):
            raise SafeError("invalid_message_date") from None
        room = digest(f"{configured_bot_id()}/{rid}")
        link = prefix() + room + "-" + digest(f"{configured_bot_id()}/{rid}/{mid}")
        row = dict(room=room, title=current["title"], month=when.strftime("%Y-%m-01"),
                   link=link, stamp=when.strftime("%Y-%m-%d %H:%M:%S KST"),
                   body=f" {name} | {text}" + (" | " + file if file else ""))
        if link in rows and rows[link] != row:
            raise SafeError("conflicting_update")
        rows[link] = row
    return dict(rows=list(rows.values()), received=len(updates), full=len(updates) == 100,
                start_at=start.isoformat(), before_start=before_start,
                ids=[u.get("update_id") for u in updates], rooms=allowed, collected_at=time.monotonic())


def line(row):
    return "[" + row["stamp"] + "]" + row["body"]


def markdown(row):
    parts = re.split(r"(https?://[^\s`<>]+)", row["body"], flags=re.I)
    for i, part in enumerate(parts):
        if i % 2:
            parts[i] = "`" + part + "`"
        else:
            parts[i] = re.sub(r'([\\`*_~<>\[\](){}|$^])', r'\\\1', part).replace("\n", "<br>")
    escaped = "".join(parts)
    return r"\[[" + row["stamp"] + "](" + row["link"] + r")\]" + escaped


def missing(rows, stored):
    """stored is a complete list of (timestamp href or '', visible paragraph)."""
    keyed, legacy = {}, []
    for href, visible in stored:
        if href.startswith(prefix()):
            if href in keyed:
                raise SafeError("duplicate_marker")
            keyed[href] = visible
        elif visible:
            legacy.append(visible)
    todo = []
    for row in rows:
        text = line(row)
        if row["link"] in keyed:
            if keyed[row["link"]] != text:
                raise SafeError("content_mismatch")
        elif text in legacy:
            if legacy.count(text) != 1 or sum(line(r) == text for r in rows) != 1:
                raise SafeError("ambiguous_legacy_row")
            legacy.remove(text)
        else:
            todo.append(row)
    return todo


def groups(batch):
    grouped = {}
    for row in batch["rows"]:
        grouped.setdefault((row["room"], row["month"]), []).append(row)
    return [sorted(rows, key=lambda row: row['stamp']) for rows in grouped.values()]


def summary(batch):
    return {key: batch[key] for key in ("start_at", "before_start", "received", "full")}


STAMP = re.compile(r"^\[([0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2} KST)\]")


def _entries(stored):
    entries = []
    for pair in stored:
        href, visible = pair
        match = STAMP.match(visible)
        if match:
            entries.append((match[1], (href, visible)))
        elif href.startswith(prefix()):
            raise SafeError("invalid_stored_timestamp")
    times = [stamp for stamp, _ in entries]
    if times != sorted(times):
        raise SafeError("stored_rows_out_of_order")
    return entries


def plan_ordered(rows, stored):
    """Plan one position per chunk, using the whole current ordered page."""
    entries = _entries(stored)
    times = [stamp for stamp, _ in entries]
    buckets = {}
    for row in sorted(missing(rows, stored), key=lambda item: item["stamp"]):
        offset = bisect_right(times, row["stamp"])
        buckets.setdefault(offset, []).append(row)
    plans = []
    for offset, needed in buckets.items():
        before = entries[offset][1] if offset < len(entries) else None
        if before is not None and sum(tuple(pair) == before for pair in stored) != 1:
            raise SafeError("ambiguous_insert_anchor")
        for i in range(0, len(needed), 10):
            plans.append((before, needed[i:i+10]))
    return plans


def verify_order(rows, stored):
    _entries(stored)
    return not missing(rows, stored)


def sync(batch, store):
    report = summary(batch)
    added = 0
    names = {}
    for row in batch["rows"]:
        alias = (row["title"], row["month"])
        if names.setdefault(alias, row["room"]) != row["room"]:
            raise SafeError("ambiguous_room_name")
    for rows in groups(batch):
        page = store.resolve(rows[0])
        stored = store.read(page)
        plan = plan_ordered(rows, stored)
        for before, chunk in plan:
            # Verify the page still matches our last observation before each write.
            if store.read(page) != stored:
                raise SafeError("notion_page_changed")
            other_failed = False
            try:
                if before is None:
                    store.append(page, chunk)
                else:
                    store.insert_before(page, before, chunk)
            except Exception:
                other_failed = True
            saved = store.read(page)
            if not verify_order(chunk, saved):
                raise SafeError("write_uncertain" if other_failed else "readback_incomplete")
            new = {(row["link"], line(row)) for row in chunk}
            if [pair for pair in saved if tuple(pair) not in new] != stored:
                raise SafeError("notion_page_changed")
            stored = saved
            added += len(chunk)
        if not verify_order(rows, stored):
            raise SafeError("verification_failed")
    return dict(report, verified=len(batch["rows"]), added=added, skipped=len(batch["rows"])-added)

def advance_full(batch, readback, *, confirm_bot_wide=False):
    """Only after explicit permission to consume the entire verified page, including ignored events."""
    start = parse_start(batch.get("start_at"))
    ids = batch["ids"]
    if (configured_rooms() != batch.get("rooms") or confirm_bot_wide is not True or not batch["full"] or len(ids) != 100
            or any(type(i) is not int or i < 0 for i in ids) or ids != sorted(set(ids))
            or not 0 <= time.monotonic() - batch["collected_at"] < 3600):
        raise SafeError("cannot_advance")
    for rows in groups(batch):
        stored = readback(rows[0])
        if not verify_order(rows, stored):
            raise SafeError("verification_failed")
    secret = verified_secret(configured_bot_id())
    current = first_page(secret)
    if [u.get("update_id") for u in current] != ids:
        raise SafeError("queue_changed")
    return _batch(secret, first_page(secret, offset=ids[-1]+1), start)


def bridge(batch):
    """Connector-only transfer. No raw update, user ID, chat ID or file bytes."""
    return dict(summary(batch),
                pages=[dict(room=rs[0]["room"], title=rs[0]["title"], month=rs[0]["month"],
                            paragraphs=[markdown(row) for row in rs],
                            entries=[dict(stamp=row["stamp"], link=row["link"], body=row["body"],
                                          visible=line(row), markdown=markdown(row)) for row in rs]) for rs in groups(batch)])
