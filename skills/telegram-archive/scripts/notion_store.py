"""Optional in-environment Notion CLI adapter. Never forwards a Telegram token."""
import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

if "archive" not in sys.modules:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from archive import notion_id, prefix, SafeError, advance_full, collect, parse_start, sync



def call(path, method="GET", data=None):
    args = ["ntn", "api", "v1/" + path, "-X", method]
    if data is not None:
        args.extend(["-d", "@-"])
    env = {k: v for k, v in os.environ.items() if not k.startswith("NINJATELEGRAM_")}
    raw = subprocess.run(args, input=json.dumps(data).encode() if data is not None else b"",
                         env=env, capture_output=True, check=True, timeout=45)
    value = json.loads(raw.stdout)
    if value.get("object") == "error":
        raise SafeError("notion_request_failed")
    return value


def pages(path, body=None):
    seen = set()
    cursor = None
    while True:
        if body is None:
            out = call(path + ("?start_cursor=" + cursor if cursor else ""))
        else:
            out = call(path, "POST", dict(body, **({"start_cursor": cursor} if cursor else {})))
        yield from out["results"]
        if out["has_more"] is False:
            return
        cursor = out.get("next_cursor")
        if not cursor or cursor in seen:
            raise SafeError("partial_read")
        seen.add(cursor)


def text(value, link=None):
    t = {"content": value}
    if link:
        t["link"] = {"url": link}
    return {"type": "text", "text": t}


def paragraph(row):
    body = row["body"]
    rich = [text("[" + row["stamp"] + "]", row["link"])]
    rich.extend(text(body[i:i+950]) for i in range(0, len(body), 950))
    return {"object": "block", "type": "paragraph", "paragraph": {"rich_text": rich}}


def check_location(item, kind, parent_type, parent_id):
    parent = item.get("parent") or {}
    if (item.get("object") != kind or not item.get("id")
            or item.get("public_url", "unknown") is not None
            or item.get("in_trash") is not False or item.get("archived")
            or parent.get("type") != parent_type or parent.get(parent_type) != parent_id):
        raise SafeError("notion_location_or_publication_unverified")
    return item["id"]


def check_month(page):
    if (page.get("parent") or {}).get("database_id") != notion_id("DATABASE_ID"):
        raise SafeError("unexpected_database")
    return check_location(page, "page", "data_source_id", notion_id("DATA_SOURCE_ID"))


def check_destination():
    notion_id("DATA_SOURCE_ID")
    notion_id("DATABASE_ID")
    root = call("pages/" + notion_id("ROOT_ID"))
    db = call("databases/" + notion_id("DATABASE_ID"))
    if (check_location(root, "page", "workspace", True) != notion_id("ROOT_ID")
            or check_location(db, "database", "page_id", notion_id("ROOT_ID")) != notion_id("DATABASE_ID")
            or notion_id("DATA_SOURCE_ID") not in {s["id"] for s in db["data_sources"]}):
        raise SafeError("unexpected_destination")


def check_publication():
    check_destination()
    count = 0
    for page in pages("data_sources/" + notion_id("DATA_SOURCE_ID") + "/query", {}):
        check_month(page)
        count += 1
    return dict(month_pages=count, public_urls=0, sharing_list_checked=False)


class Notion:
    def _paragraphs(self, page):
        result = []
        for block in pages("blocks/" + page + "/children"):
            if block["type"] != "paragraph":
                continue
            rich = block["paragraph"]["rich_text"]
            href = next((item["href"] for item in rich[:2] if item.get("href")
                         and item["href"].startswith(prefix())), "")
            result.append((block["id"], (href, "".join(item["plain_text"] for item in rich))))
        return result

    def read(self, page):
        return [pair for _, pair in self._paragraphs(page)]

    def resolve(self, row):
        month, title = row["month"], row["title"]
        keyed, legacy = [], []
        query = {"filter": {"property": "기록월", "date": {"equals": month}}}
        for page in pages("data_sources/" + notion_id("DATA_SOURCE_ID") + "/query", query):
            check_month(page)
            label = "".join(s["plain_text"] for s in page["properties"]["대화방"]["rich_text"])
            keys = {url[len(prefix()):].split("-")[0] for url, _ in self.read(page["id"]) if url}
            if row["room"] in keys:
                if len(keys) != 1:
                    raise SafeError("mixed_room_page")
                keyed.append(page["id"])
            elif not keys and label == title:
                legacy.append(page["id"])
        matches = keyed or legacy
        if len(matches) > 1:
            raise SafeError("ambiguous_page")
        if matches:
            return matches[0]
        props = {"이름": {"title": [text(title + " · " + month[:7])]},
                 "기록월": {"date": {"start": month}}, "대화방": {"rich_text": [text(title)]}}
        return check_month(call("pages", "POST", {
            "parent": {"type": "data_source_id", "data_source_id": notion_id("DATA_SOURCE_ID")}, "properties": props}))

    def append(self, page, rows):
        if check_month(call("pages/" + page)) != page:
            raise SafeError("unexpected_page")
        call("blocks/" + page + "/children", "PATCH", {"children": [paragraph(r) for r in rows]})

    def insert_before(self, page, anchor, rows):
        if check_month(call("pages/" + page)) != page:
            raise SafeError("unexpected_page")
        # Relative to the next existing log paragraph; use its preceding physical
        # sibling so an unrelated header or other native block is left intact.
        paragraphs = self._paragraphs(page)
        targets = [bid for bid, pair in paragraphs if pair == anchor]
        if len(targets) != 1:
            raise SafeError("ambiguous_insert_anchor")
        blocks = list(pages("blocks/" + page + "/children"))
        matches = [idx for idx, block in enumerate(blocks) if block["id"] == targets[0]]
        if len(matches) != 1:
            raise SafeError("ambiguous_insert_anchor")
        idx = matches[0]
        pos = ({"type": "after_block", "after_block": {"id": blocks[idx-1]["id"]}}
               if idx else {"type": "start"})
        call("blocks/" + page + "/children", "PATCH",
             {"position": pos, "children": [paragraph(r) for r in rows]})


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--save-once", action="store_true")
    action.add_argument("--check-publication", action="store_true")
    parser.add_argument("--start-at")
    parser.add_argument("--confirmed-private", action="store_true")
    parser.add_argument("--verify-replay", action="store_true")
    parser.add_argument("--advance-full", action="store_true")
    options = parser.parse_args()
    try:
        if options.check_publication:
            print(json.dumps(check_publication()))
            return
        parse_start(options.start_at)
        if not options.confirmed_private:
            raise SafeError("notion_sharing_confirmation_required")
        check_publication()
        ds = call("data_sources/" + notion_id("DATA_SOURCE_ID"))
        if (ds.get("id") != notion_id("DATA_SOURCE_ID")
                or (ds.get("parent") or {}).get("database_id") != notion_id("DATABASE_ID")
                or any(ds.get("properties", {}).get(n, {}).get("type") != k
                       for n, k in (("이름", "title"), ("대화방", "rich_text"), ("기록월", "date")))):
            raise SafeError("unexpected_notion_schema")
        batch = collect(start_at=options.start_at)
        store = Notion()
        reports = []
        for _ in range(10):
            result = sync(batch, store)
            if options.verify_replay:
                result["replay"] = sync(batch, store)
            reports.append(result)
            if not batch["full"] or not options.advance_full or len(reports) == 10:
                break
            batch = advance_full(batch, lambda r: store.read(store.resolve(r)), confirm_bot_wide=True)
        print(json.dumps(reports))
    except Exception as exc:
        print(json.dumps(exc.result if isinstance(exc, SafeError) else {"error": "sync_interrupted"}))
        sys.exit(1)


if __name__ == "__main__":
    main()
