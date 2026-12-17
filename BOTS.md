# Elsewire Bot API

A bot has its own local account. It can receive direct cloud text and reply only to accounts that have messaged it first. The instance operator and bot software can read that text. Sending a message allows further replies from that bot. There is no per-contact revocation in 0.9.0.

These 15 methods use Elsewire credentials and URLs. Telegram tokens and clients are incompatible. There are no webhooks, groups, channels, files, Secret Chats, calls or remote peers in this API.

## Try a round trip

[Start a disposable lab](README.md#start) with Mailpit. Install the Python 3 Protobuf runtime compatible with your `protoc` (on Ubuntu, `python3-protobuf`). From `standalone`, run the following in the same shell.

```sh
mkdir -p target/bot-check &&
  protoc -I ../protocol --python_out=target/bot-check ../protocol/awakening.proto &&
  PYTHONPATH="$PWD/target/bot-check" python3 -B check_bots.py
```

[check_bots.py](check_bots.py) registers two test accounts and two bots on loopback. It rotates a token, signs the owner out, exercises the profile methods and sends `/start` from the second account. It checks that an unconfirmed update reappears, a retried reply arrives once and an acknowledged update stays confirmed. It also checks rejected credentials and unsolicited sends. The test leaves these accounts and messages in the lab.

## Provision a bot

Use the same gateway as the clients. Use HTTPS outside loopback. Send one UTF-8 JSON object up to 128 KiB to `POST /bot/{method}` with `Content-Type: application/json` and one `Authorization: Bearer <credential>` header. Send `{}` for no arguments. Omit unused fields. Core rejects query strings, repeated headers, content encodings, unknown or duplicate fields and explicit nulls. Keep headers, bodies and credentials out of logs and URLs.

1. In a trusted provisioning client, obtain a normal [v1 session](https://github.com/elsewire/protocol/blob/v0.7.0/awakening.proto) through signup or sign-in at `POST /v1`. Encode the 32 bytes of `Session.token` as unpadded base64url. The [example](check_bots.py) uses `urlsafe_b64encode(session.token).decode("ascii").rstrip("=")`.
2. With this **owner credential**, call `createBot` with a body such as `{"username":"echo_lab","name":"Echo"}`. Keep the returned `result.bot.id` for management. Give the bot process only `result.token`, including the `ewbot_` prefix. The suffix encodes 32 random bytes as unpadded base64url.
3. Call `getMe` with the **bot token** to check the identity. From an ordinary account, look up the exact username and send cloud text. Profiles display a reserved `[Bot]` prefix.

| Owner method | JSON fields | Result |
| --- | --- | --- |
| `createBot` | `username`, `name` | Object with `bot` and `token` |
| `rotateBotToken` | `bot_id` | Object with `bot` and a replacement `token` |
| `revokeBotToken` | `bot_id` | `true` |

Creation and rotation reveal a token once. If a response is lost, use v1 `Lookup` by username to recover the account ID if needed, then rotate again. Revocation keeps the username, inbox and one of the owner's five slots. Rotation restores access. Owner logout leaves bots running. Completing account recovery revokes all owned tokens. Requests already authorized can finish.

## Receive and reply

Use the bot token for every method below. IDs are positive JSON integers up to 9,007,199,254,740,991. Send numeric fields as integers.

| Bot method | JSON fields | Result |
| --- | --- | --- |
| `getMe` | None | Bot object with `id`, `is_bot: true`, `first_name` (current name) and `username` |
| `getUpdates` | Optional `offset`, `limit`, `timeout`, `allowed_updates` | Ordered array of objects with `update_id` and `message` |
| `sendMessage` | `chat_id`, `text`, optional `request_id` | Accepted message |

Run one poller per bot. A body of `{"limit":10,"timeout":5}` waits up to five seconds for updates. The default limit is 100 (range 1–100) and the default timeout is 0 seconds (range 0–5). The only accepted filters are `[]` and `["message"]`. Both return incoming direct text only. An empty page is `[]`.

Each message has `message_id`, `date` (Unix seconds), `text`, `from` and `chat`. The sender has `id`, `is_bot`, `first_name` and `username`. The chat identifies the ordinary peer with `id`, `type: "private"`, `first_name` and `username`. Both `first_name` fields use usernames saved at acceptance, so a later rename leaves the response unchanged.

1. Omit `offset` or send zero to read without confirming. Process updates in order. Each `update_id` equals its message ID. Gaps are normal.
2. Before sending, persist a fresh random 16-byte `request_id` as 32 hex digits for each intended reply. Use the incoming `message.chat.id` as `chat_id`. Text must be nonblank, 1–4,096 UTF-8 bytes and free of NUL characters.
3. If the result is uncertain, repeat the same ID, chat and text to recover the original message. Changing the chat or text can return 409. Omitting the ID generates a fresh key on each attempt and risks duplicate replies.
4. Save the outcome before requesting `offset` equal to the last fully processed update ID plus one. For example, after completing all updates through 42, send `{"offset":43}`. A positive offset confirms existing updates strictly below it for the entire bot, even on an empty page. Confirmation persists across restarts and can commit before the page fetch fails. Retry a failed read with zero. Polling sends no delivery receipt.

If a read fails after you submit `{"offset":43}`, retry with `{"offset":0}`. You may see update 42 again if confirmation failed. If confirmation succeeded, the retry starts with the next unconfirmed update. Deduplicate by `update_id` and keep the original reply key. A large offset cannot pre-confirm messages that arrive later.

## Profile and commands

| Bot method | JSON fields | Result |
| --- | --- | --- |
| `getMyName` | None | Object with `name` |
| `setMyName` | `name` | `true` |
| `getMyDescription` | None | Object with `description` |
| `setMyDescription` | `description` | `true` |
| `getMyShortDescription` | None | Object with `short_description` |
| `setMyShortDescription` | `short_description` | `true` |
| `getMyCommands` | None | Array of command objects |
| `setMyCommands` | `commands` | `true` |
| `deleteMyCommands` | None | `true` |

- Usernames share the instance namespace. Start with an ASCII letter and use 3–32 ASCII letters, digits or underscores. Identity stores lowercase. Names allow 1–58 characters after trimming, with no control characters or leading `[Bot]` label.
- Descriptions allow up to 512 characters. Short descriptions appear as the public bio and allow up to 120. Both allow line feeds and reject other control characters. Send an empty string to clear either.
- Supply up to 100 unique commands, for example `{"commands":[{"command":"start","description":"Say hello"}]}`. Use 1–32 lowercase ASCII letters, digits or underscores per command and 1–256 nonblank description characters without controls. An empty list clears all commands. Metadata is global. The bot must interpret commands itself.

## Responses and errors

A successful call returns HTTP 200 with `{"ok":true,"result":...}`. A rejected call includes the HTTP status as `error_code`, for example `{"ok":false,"error_code":403,"description":"Forbidden"}`.

- Check the body (400), credential (401), ownership, quota or prior contact (403), method or target (404), HTTP verb (405), username or request ID conflict (409), body size (413) or content type (415) before retrying.
- For rate limits (429) and unavailable services (503), respect `parameters.retry_after` or the `Retry-After` header in seconds. Treat a timeout as an uncertain result. Follow the recovery rules above for token issuance and replies. See [Core limits](https://github.com/elsewire/server-core/tree/v0.9.0#bot-api) when tuning polling.

Core allows four seconds for a JSON body and 17 seconds for the request. Both public APIs share 96 simultaneous calls to Messaging. A busy gateway can return 429 with a one-second retry delay. If Messaging is unavailable, `getMe` can still succeed because it needs only Identity. Check delivery with a real message and reply.
