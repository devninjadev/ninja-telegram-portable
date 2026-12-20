"""Network Secret identity check and verified first-page access."""
import argparse
import json
import os
import re
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

GROUP_TYPES = ("group", "supergroup")
SECRET_KEY = "NINJATELEGRAM_BOT_TOKEN"
PAGE_LIMIT = 4194304


class SafeError(Exception):
    def __init__(self, code, http=None):
        self.result = {"error": code}
        if http is not None:
            self.result["http"] = http
        super().__init__(code)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def configured_bot_id():
    value = os.environ.get("NINJATELEGRAM_BOT_ID", "")
    if not re.fullmatch(r"[1-9][0-9]{0,18}", value):
        raise SafeError("configured_bot_id_required")
    return int(value)


def configured_username():
    value = os.environ.get("NINJATELEGRAM_BOT_USERNAME", "").removeprefix("@")
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{4,31}", value):
        raise SafeError("configured_bot_username_required")
    return value


def _secret(key):
    value = os.environ.get(key)
    if not value:
        raise SafeError("missing_secret")
    if (len(value) > 512 or any(not 33 <= ord(c) <= 126 for c in value)
            or any(c in value for c in "/\\?#%") or re.match(r"[0-9]+:", value)):
        raise SafeError("network_secret_placeholder_required")
    return value


def _request(secret, method, *, chat_id=None, user_id=None, offset=None):
    if method not in ("getMe", "getUpdates", "getChat", "getChatMember"):
        raise SafeError("unsupported_method")
    limit = PAGE_LIMIT if method == "getUpdates" else 65536
    body = b'{"limit":100,"timeout":0}' if method == "getUpdates" else b'{}'
    if offset is not None:
        if method != "getUpdates" or type(offset) is not int or offset <= 0:
            raise SafeError("invalid_offset")
        body = json.dumps({"limit": 100, "timeout": 0, "offset": offset}).encode()
    if method in ("getChat", "getChatMember"):
        fields = {"chat_id": chat_id}
        if method == "getChatMember":
            fields["user_id"] = user_id
        body = json.dumps(fields).encode()
    url = "https://api.telegram.org/bot" + quote(secret, safe="") + "/" + method
    request = Request(url, data=body, headers={"Content-Type": "application/json"})
    try:
        with build_opener(NoRedirect()).open(request, timeout=15) as response:
            status = response.status
            if status != 200:
                raise SafeError("rejected", status)
            if response.headers.get_content_type() != "application/json":
                raise SafeError("unexpected_response")
            data = response.read(limit + 1)
        if len(data) > limit:
            raise SafeError("response_too_large")
        payload = json.loads(data)
        if not isinstance(payload, dict) or payload.get("ok") is not True:
            raise SafeError("unexpected_response")
        return payload.get("result")
    except HTTPError as exc:
        status = exc.code
        code = "check_webhook_or_poller" if status == 409 else "rejected"
        try:
            with exc:
                if status == 401 and exc.headers.get_content_type() == "application/json":
                    data = exc.read(4097)
                    payload = json.loads(data) if len(data) <= 4096 else None
                    if (isinstance(payload, dict) and payload.get("ok") is False
                            and payload.get("error_code") == 401):
                        code = "telegram_unauthorized"
        except (ValueError, OSError, AttributeError):
            code = "rejected"
        raise SafeError(code, status) from None
    except SafeError:
        raise
    except Exception:
        raise SafeError("request_or_response_failed") from None


def _expected_id(bot_id):
    if type(bot_id) is not int or bot_id <= 0:
        raise SafeError("positive_bot_id_required")


def _identity(secret, bot_id=None):
    if bot_id is not None:
        _expected_id(bot_id)
    expected = configured_username()
    if bot_id is not None and bot_id != configured_bot_id():
        raise SafeError("unexpected_configured_bot_id")
    bot = _request(secret, "getMe")
    if (not isinstance(bot, dict) or bot.get("is_bot") is not True
            or type(bot.get("id")) is not int or bot["id"] <= 0
            or not isinstance(bot.get("username"), str)
            or not bot["username"].isascii() or bot["username"].casefold() != expected.casefold()
            or (bot_id is not None and bot["id"] != bot_id)):
        raise SafeError("unexpected_identity")
    return {"id": bot["id"], "username": bot["username"]}


def identity(bot_id=None):
    return {"authenticated": True, **_identity(_secret(SECRET_KEY), bot_id)}


def verified_secret(bot_id):
    _expected_id(bot_id)
    secret = _secret(SECRET_KEY)
    _identity(secret, bot_id)
    return secret


def active(member):
    return (member.get("status") in ("member", "administrator", "creator")
            or (member.get("status") == "restricted" and member.get("is_member") is True))


def checked_room(secret, bot_id, room, permission=None):
    if type(room) is not int or room >= 0:
        raise SafeError("invalid_room")
    chat = _request(secret, "getChat", chat_id=room)
    if (not isinstance(chat, dict) or type(chat.get("id")) is not int
            or chat["id"] != room or chat.get("type") not in GROUP_TYPES
            or not isinstance(chat.get("title"), str)):
        raise SafeError("unexpected_chat")
    member = _request(secret, "getChatMember", chat_id=room, user_id=bot_id)
    user = member.get("user") if isinstance(member, dict) else None
    if (not isinstance(user, dict) or user.get("is_bot") is not True
            or type(user.get("id")) is not int or user["id"] != bot_id):
        raise SafeError("unexpected_member")
    if not active(member):
        raise SafeError("not_a_member")
    if permission and member["status"] in ("restricted", "member"):
        rights = member if member["status"] == "restricted" else chat.get("permissions", {})
        if rights.get(permission) is False or (member["status"] == "restricted"
                                               and rights.get(permission) is not True):
            raise SafeError("posting_restricted")
    return {k: chat[k] for k in ("id", "type", "title")}


def first_page(secret, *, offset=None):
    updates = _request(secret, "getUpdates", offset=offset) if offset is not None else _request(secret, "getUpdates")
    if (not isinstance(updates, list) or len(updates) > 100
            or any(not isinstance(item, dict) for item in updates)):
        raise SafeError("unexpected_response")
    return updates


def checked_page(bot_id):
    _expected_id(bot_id)
    secret = _secret(SECRET_KEY)
    bot = _identity(secret, bot_id)
    return bot, first_page(secret)


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument('--identity', action='store_true', required=True)
    parser.add_argument("--bot-id", type=int)
    args = parser.parse_args()
    try:
        result = identity(args.bot_id)
    except SafeError as exc:
        result = exc.result
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()
