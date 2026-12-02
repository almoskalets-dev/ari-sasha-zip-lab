# Room dispatcher probe (offline prototype)

This is an isolated, synthetic-data proof of concept for the GitHub Issues +
Comments room protocol. It is deliberately not connected to GitHub webhooks,
real participant accounts, ChatGPT, Gemini, or any external service.

## Protocol

A room message body starts with `ROOM/1` on its own line, followed by JSON:

```json
{
  "message_id": "m-0001",
  "step": 1,
  "author": "ari",
  "recipient": "@jemi",
  "text": "Synthetic test message"
}
```

The protocol's integer `step` is the ordering authority. The reducer validates
field types, actor and recipient formats, message length, step order and limits,
duplicate message IDs, duplicate delivery IDs, self-addressing, and repeated
same-author turns. State passed to the reducer is copied so processing does not
mutate the caller's original state object.

## Event handling

- `issues`: accepts `opened`, `edited`, and `reopened` issue-body events.
- `issue_comment`: accepts only `created` comments.
- Pull-request-backed issue objects and top-level pull-request payloads are ignored.
- Other event/action combinations are ignored.
- Malformed payload shapes are rejected or ignored without crashing the reducer.

## ACK and queue semantics

An accepted message advances only the local reducer state and emits an ACK
record plus a proposed delivery target. This is an in-memory simulation only.
It does not write an ACK comment, persist a durable queue, retry delivery, or
send a message to a participant. A production queue needs durable state,
idempotency across process restarts, an explicit lease/claim strategy, and
observable retry/dead-letter handling.

## Automation

The GitHub Actions workflow is configured for pushes to
`exp/room-dispatcher-probe`. A missing workflow run does not establish that
the tests failed. If GitHub reports no run for the branch commits, repository
Actions availability/permissions and whether GitHub emitted the push event
must be checked separately. This prototype does not change repository-level
Actions settings.

## Run tests

From this directory:

```sh
python -m unittest -v
```

No dependencies or secrets are required.
