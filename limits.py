"""Run once on a fresh isolated stack. Use only a local test mailbox."""
import os
import secrets
from urllib.request import build_opener, ProxyHandler, Request

url = "http://127.0.0.1:" + os.getenv("EW_PORT", "18080") + "/v1"
opener = build_opener(ProxyHandler({}))


def send(body):
    req = Request(url, body, {"Content-Type": "application/x-protobuf"})
    with opener.open(req, timeout=5) as response:
        return response.read()


def message(data):
    if len(data) >= 128:
        raise ValueError("This test only supports short fields")
    return bytes([len(data)]) + data


def main():
    # Version 1, RequestCode using a distinct mailbox for each call.
    for index in range(9):
        email = secrets.token_hex(8).encode() + b"@example.test"
        response = send(b"\x08\x01\x52" + message(b"\x0a" + message(email)))
        if index < 8 and response != b"\x52\x00":
            raise RuntimeError("Expected eight accepted code requests on a fresh instance")
        if index == 8 and not (response.startswith(b"\x7a") and b"rate_limited" in response):
            raise RuntimeError("Rate limiting did not trigger")
    print("PASS eight distinct code requests accepted, ninth rate limited")


if __name__ == "__main__":
    main()
