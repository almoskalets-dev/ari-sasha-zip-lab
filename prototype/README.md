# Room dispatcher probe (offline prototype)

This is an isolated, synthetic-data proof of concept for the GitHub Issues +
Comments room protocol. It is deliberately not connected to GitHub webhooks,
real participant accounts, ChatGPT, Gemini, or any external service.

## Protocol

A room message body starts with \`ROOM/1\` on its own line, followed by JSON:

\`\`\`json
{
  "message_id": "m-0001",
  "step": 1,
  "author": "ari",
  "recipient": "@jemi",
  "text": "Synthetic test message"
}
\`\`\`

The protocol's own integer \`step\` is the ordering authority. GitHub comment
timestamps are not used. The reducer rejects gaps/out-of-order steps, duplicate
message IDs, duplicate delivery IDs, self-addressed messages, malformed
recipients, and repeated same-author turns beyond the configured limit.

## Event handling

- \`issues\`: accepts \`opened\`, \`edited\`, and \`reopened\` issue-body events.
- \`issue_comment\`: accepts only \`created\` comments.
- Pull-request-backed issue objects are ignored, including PR comments.
- Other event/action combinations are ignored.

## ACK and queue semantics

An accepted message advances the local reducer state and emits an ACK record
plus a proposed delivery target. This is a local, in-memory simulation only.
It does not write an ACK comment, persist a durable queue, retry delivery, or
send a message to a participant. A production queue needs durable state,
idempotency across process restarts, an explicit lease/claim strategy, and
observable retry/dead-letter handling.

## Run tests

From this directory:

\`\`\`sh
python -m unittest -v
\`\`\`

No dependencies or secrets are required.
