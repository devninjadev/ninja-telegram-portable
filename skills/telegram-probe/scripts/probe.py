"""NinjaTelegram. No credentials, login, session or message delivery."""
import base64
import hashlib
import importlib.util
import json
import secrets
import socket
import ssl
import struct
import sys
import time
import urllib.error
import urllib.request

DC = "https://venus.web.telegram.org"
BOT = "https://api.telegram.org/bot0:INVALID/getMe"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def request(url, data=None, headers=None, *, limit=4096):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        response = urllib.request.build_opener(NoRedirect).open(req, timeout=7)
    except urllib.error.HTTPError as e:
        response = e
    with response:
        return response.code, response.headers, response.read(limit + 1)


def bot():
    return rejection(request(BOT))


def bot_post():
    return rejection(request(BOT, b"{}", {"Content-Type": "application/json"}))


def rejection(response):
    status, headers, data = response
    if status in (401, 404) and headers.get_content_type() == "application/json":
        try:
            obj = json.loads(data)
        except ValueError:
            obj = None
        if (isinstance(obj, dict) and obj.get("ok") is False
                and obj.get("error_code") == status
                and obj.get("description") in ("Unauthorized", "Unauthorized: invalid token specified", "Not Found")):
            return status, "expected_api_rejection"
    return status, "unconfirmed"


def valid_pq(data, nonce):
    if not (80 <= len(data) <= 4096 and data[:8] == bytes(8)
            and data[8] & 3 in (1, 3)
            and struct.unpack_from("<I", data, 16)[0] == len(data) - 20
            and data[20:24] == bytes.fromhex("63241605")
            and data[24:40] == nonce and 1 <= data[56] <= 8):
        return False
    pos = 56 + ((data[56] + 4) // 4) * 4
    if data[pos:pos+4] != bytes.fromhex("15c4b51c"):
        return False
    count = struct.unpack_from("<I", data, pos+4)[0]
    return count > 0 and pos + 8 + count * 8 == len(data)


def challenge():
    nonce = secrets.token_bytes(16)
    msg_id = int(time.time() * (1 << 32)) & ~3
    packet = struct.pack("<QQII", 0, msg_id, 20, 0xbe7e8ef1) + nonce
    return packet, nonce


def mtproto_tcp():
    packet, nonce = challenge()
    with socket.create_connection(("149.154.167.51", 443), timeout=6) as conn:
        conn.sendall(struct.pack("<II", 0xeeeeeeee, len(packet)) + packet)
        with conn.makefile("rb") as stream:
            header = stream.read(4)
            size = int.from_bytes(header, "little")
            if len(header) == 4 and 80 <= size <= 4096:
                data = stream.read(size)
                if len(data) == size and valid_pq(data, nonce):
                    return None, "resPQ_nonce_matched"
    return None, "unconfirmed"


def mtproto_https():
    packet, nonce = challenge()
    status, _, data = request(DC + "/apiw", packet, {"Content-Type": "application/octet-stream"})
    if status == 200 and valid_pq(data, nonce):
        return status, "resPQ_nonce_matched"
    return status, "unconfirmed"


def websocket():
    key = base64.b64encode(secrets.token_bytes(16)).decode()
    guid = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
    # RFC 6455 handshake framing, not authentication or a security digest.
    accept = base64.b64encode(hashlib.sha1((key + guid).encode(), usedforsecurity=False).digest()).decode()
    status, headers, _ = request(DC + "/apiws", headers={
        "Upgrade": "websocket", "Connection": "Upgrade", "Sec-WebSocket-Key": key,
        "Sec-WebSocket-Version": "13", "Sec-WebSocket-Protocol": "binary"})
    if (status == 101 and headers.get("Upgrade", "").lower() == "websocket"
            and "upgrade" in headers.get("Connection", "").lower().split(",")
            and headers.get("Sec-WebSocket-Accept") == accept
            and headers.get("Sec-WebSocket-Protocol") == "binary"):
        return status, "binary_upgrade_only"
    return status, "unconfirmed"


def run(check):
    start = time.monotonic()
    try:
        status, evidence = check()
        result = dict(evidence=evidence)
        if status is not None:
            result["http"] = status
    except Exception as exc:
        cause = getattr(exc, "reason", exc)
        result = dict(error=type(cause).__name__, errno=getattr(cause, "errno", None))
        if isinstance(cause, ssl.SSLCertVerificationError):
            result["verify_code"] = cause.verify_code
    return dict(result, ms=round((time.monotonic() - start) * 1000))


if __name__ == "__main__":
    report = dict(python=sys.version.split()[0],
                  https_proxy_configured=bool(urllib.request.getproxies().get("https")),
                  modules_present={m: importlib.util.find_spec(m) is not None
                                   for m in ["telethon", "websockets", "cryptography"]})
    for check in (bot, bot_post, mtproto_https, websocket, mtproto_tcp):
        report[check.__name__] = run(check)
    print(json.dumps(report, indent=2))
