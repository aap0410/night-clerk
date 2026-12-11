# Architecture and setup

A single-process FastAPI service that turns a phone call into a stateful, streaming conversation with a
character who is keeping a secret.

## Components

| Layer | What it does | Where |
|---|---|---|
| Telephony | Twilio number receives the call and fetches TwiML | Twilio console, voice webhook -> `POST /twiml` |
| Transport | Twilio opens a WebSocket and streams caller audio transcription events | `WS /relay` |
| Agent | Builds the message history, calls the model chain, streams sentences back | `server.py: stream_reply` |
| Case engine | Suspects, six clues, ground truth, deterministic clue detection, accusation scoring | `case_file.py`, `server.py: detect`, `score`, `verdict` |
| Model chain | Groq `openai/gpt-oss-20b`, then OpenRouter `deepseek/deepseek-v3.2` | `server.py: PROVIDERS` |
| Headset path | Stateless `POST /chat` for non-Twilio clients | `server.py: chat` |
| Ops | `GET /health` for uptime checks, per-IP limiter on `/chat` | `server.py: health`, `_allow` |

## Request flow

1. Caller dials. Twilio `POST /twiml`. The response is `<Connect><ConversationRelay url="wss://host/relay">`.
2. Twilio transcodes speech to text and sends JSON events on `/relay`: `setup`, `prompt` (caller utterance),
   `interrupt`, `dtmf`, `error`.
3. On `prompt`, the server appends the caller turn to the in-memory session, calls the model chain with streaming on,
   and sends `text` messages at sentence boundaries so the first sentence plays immediately.
4. On `interrupt`, the server truncates the assistant turn to what the caller actually heard before the cut, so the
   transcript stays consistent with the audio.
5. Case logic runs as a side effect of each caller turn: `detect` matches clue phrases, `score` rates the
   performance, `verdict` resolves an accusation. The model never decides whether a clue was found, which removes
   the usual "the LLM forgot the state" failure mode.
6. Digits: `0` returns the case report and rating.

## Failure handling

* **Provider rate limit or timeout:** the loop moves to the next provider in `PROVIDERS`. Errors are caught per
  provider so one failure never ends the call.
* **All providers down:** Walter emits a short in-character "the line is crackling" line, so the caller gets audio
  instead of silence or a Twilio error tone.
* **Interrupt race:** the truncation path is keyed on the assistant turn currently being streamed, so a late
  sentence fragment cannot be appended after the cut.
* **Model output hygiene:** `clean` strips the bracketed case tags before anything reaches TTS, so internal markers
  are never read aloud.
* **Abuse:** `/chat` is limited per IP with a fixed window in process memory. `/relay` is protected by the fact that
  Twilio only connects from its own edge and the session id must exist.
* **Known limit:** all state is in process memory (`CALLS`). A restart or a second instance loses in-flight calls.
  Horizontal scaling would need a shared store keyed by call SID; single instance is the intended deployment.

## Setup

1. `pip install -r requirements.txt` (or build the image from the included `Dockerfile`).
2. `.env` keys: `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `PUBLIC_HOST`, optional `TTS_VOICE`.
3. Run `uvicorn server:app --host 0.0.0.0 --port 8000` behind TLS (the WSS URL must be `https`/`wss`).
4. In Twilio, set the number's voice webhook to `https://<PUBLIC_HOST>/twiml`, method POST.
5. Verify: `curl https://<PUBLIC_HOST>/health` returns ok, then `python sim_call.py` drives a full scripted call.

## Testing

* `python sim_call.py` speaks the ConversationRelay protocol against a running server: setup, three detective
  prompts, an accusation, and the report. It fails loudly if the server stops streaming.
* `curl -X POST /chat -d '{"session":"t1","text":"who is on duty tonight"}'` exercises the headset path without
  Twilio.

## Cost profile

Per minute the only metered costs are Twilio ConversationRelay and the model tokens. A 6 minute call is a few
thousand input tokens plus a few hundred output tokens, so a full playthrough costs cents, not dollars.
