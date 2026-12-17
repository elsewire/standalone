"""Exercise a disposable local lab through the same endpoints used by clients."""

from base64 import urlsafe_b64encode
from http.client import HTTPConnection
import json
import os
import re
import secrets
import time

import awakening_pb2 as wire


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def call(path, body=None, headers=None, *, mail=False):
    port = int(os.getenv("EW_MAIL_PORT", "18025") if mail else os.getenv("EW_PORT", "18080"))
    connection = HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        connection.request("GET" if mail else "POST", path, body, headers or {})
        response = connection.getresponse()
        return response.status, response.read()
    finally:
        connection.close()


def rpc(token=b"", *, wait_for_code=False, **action):
    data = wire.Request(version=1, token=token, **action).SerializeToString()
    status, payload = call("/v1", data, {"Content-Type": "application/x-protobuf"})
    require(status == 200, "Client RPC unavailable")
    result = wire.Response.FromString(payload)
    if result.HasField("error"):
        delay = result.error.retry_after_seconds
        if (wait_for_code and "request_code" in action
                and result.error.code == "rate_limited" and 1 <= delay <= 60):
            time.sleep(delay + 1)
            return rpc(token, **action)
        raise RuntimeError(f"{next(iter(action))} failed ({result.error.code})")
    return result


def code(email):
    for _ in range(40):
        _, page = call("/api/v1/messages?limit=100", mail=True)
        for msg in json.loads(page)["messages"]:
            if msg["To"][0]["Address"] == email:
                message_id = msg["ID"]
                require(re.fullmatch(r"[a-zA-Z0-9_-]+", message_id), "Invalid Mailpit ID")
                _, body = call("/api/v1/message/" + message_id, mail=True)
                match = re.search(r"\b(\d{6})\b", json.loads(body)["Text"])
                require(match, "Missing verification code")
                return match[1]
        time.sleep(0.15)
    raise RuntimeError("Local email timed out")


def signup():
    name = "lab" + secrets.token_hex(6)
    email = name + "@example.test"
    rpc(wait_for_code=True, request_code=wire.RequestCode(email=email))
    fields = wire.Signup(email=email, code=code(email), username=name,
                         display_name="Lab", password=secrets.token_urlsafe(24))
    return rpc(signup=fields).session


def bearer(session):
    return urlsafe_b64encode(session.token).decode("ascii").rstrip("=")


def bot(token, method, *, reject=False, **fields):
    status, data = call("/bot/" + method, json.dumps(fields, ensure_ascii=False).encode(), {
        "Content-Type": "application/json",
        "Authorization": "Bearer " + token,
    })
    response = json.loads(data)
    if reject:
        require(status in (400, 401, 403, 404, 409) and response.get("ok") is False,
                f"{method} failed the refusal check ({status})")
        return
    require(status == 200 and response.get("ok") is True, f"{method} failed ({status})")
    return response["result"]


def exercise(owner, sender):
    admin = bearer(owner)
    name = "echo" + secrets.token_hex(6) + "bot"
    created = bot(admin, "createBot", username=name, name="Echo")
    token = created["token"]
    me = bot(token, "getMe")
    require(me["is_bot"] and me["id"] == created["bot"]["id"], "Wrong bot identity")
    other = bot(admin, "createBot", username="test" + secrets.token_hex(6) + "bot", name="Other")
    bot(admin, "revokeBotToken", bot_id=other["bot"]["id"])
    bot(other["token"], "getMe", reject=True)
    bot(bearer(sender), "rotateBotToken", bot_id=me["id"], reject=True)
    bot(token, "getUpdates", limit=0, reject=True)
    bot(token, "getUpdates", unsupported=True, reject=True)
    chat = sender.profile.account.id
    bot(token, "sendMessage", chat_id=chat, text="Unsolicited", reject=True)
    target = rpc(sender.token, lookup=wire.Lookup(username=name)).profile
    require(target.account.id == me["id"], "Lookup resolved a different identity")
    rotated = bot(admin, "rotateBotToken", bot_id=me["id"])
    bot(token, "getMe", reject=True)
    token = rotated["token"]
    rpc(owner.token, logout=wire.Empty())
    for suffix, key, value in (
        ("Name", "name", "Echo Lab"),
        ("Description", "description", "A test bot"),
        ("ShortDescription", "short_description", "Local demo"),
    ):
        bot(token, "setMy" + suffix, **{key: value})
        require(bot(token, "getMy" + suffix)[key] == value, f"Wrong {key}")
    commands = [{"command": "start", "description": "Say hello"}]
    bot(token, "setMyCommands", commands=commands)
    require(bot(token, "getMyCommands") == commands, "Wrong command list")
    bot(token, "deleteMyCommands")
    require(bot(token, "getMyCommands") == [], "Commands remain after deletion")
    inbound = wire.Send(recipient=target.account, text="/start", request_id=secrets.token_bytes(16))
    accepted = rpc(sender.token, send=inbound).accepted
    updates = bot(token, "getUpdates", limit=1, timeout=1)
    require(len(updates) == 1, "Expected one new update")
    event = updates[0]
    message = event["message"]
    require(message["chat"]["id"] == chat and message["text"] == inbound.text
            and message["message_id"] == accepted.message_id, "Incorrect event")
    require(bot(token, "getUpdates") == updates, "Unconfirmed event changed")
    fields = dict(chat_id=chat, text="Hello from Echo", request_id=secrets.token_hex(16))
    reply = bot(token, "sendMessage", **fields)
    require(reply["from"]["id"] == me["id"] and reply["from"]["is_bot"], "Wrong sender")
    require(bot(token, "sendMessage", **fields) == reply, "Retry produced a second reply")
    bot(token, "sendMessage", **dict(fields, text="Changed"), reject=True)
    require(bot(token, "getUpdates", offset=event["update_id"] + 1) == [], "ACK failed")
    require(bot(token, "getUpdates") == [], "Confirmed event returned again")
    inbox = rpc(sender.token, catch_up=wire.CatchUp(limit=20)).batch.events
    messages = [e.message for e in inbox if e.message.sender == target.account]
    require(len(messages) == 1 and messages[0].text == fields["text"]
            and messages[0].message_id == reply["message_id"], "Wrong reply in sender inbox")


if __name__ == "__main__":
    exercise(signup(), signup())
    print("Bot identity, token rotation, event replay, reply and acknowledgement passed.")
