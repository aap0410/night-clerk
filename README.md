# Night Clerk: call the front desk, solve the case

A voice-first mystery you play over a real phone call. Dial the number and Walter Pike, night clerk at the
Hotel Larkspur, picks up. A priceless violin has just vanished from room 312, and you are the detective. Ask
the right questions, catch what Walter is hiding to protect his niece, and name the thief before the 6 AM
linen pickup carries the evidence out the back door.

Night Clerk is a live conversational agent, not a prompt wrapper: a stateful case engine, deterministic clue
detection, streaming speech out, interruption handling, and a two-provider model fallback.

## How it works

```
Caller -> phone -> Twilio number -> TwiML -> <ConversationRelay>
                                    speech to text, TTS, turn taking, barge-in
                                            |
                              WebSocket /relay (this server, FastAPI)
                                            |  streams sentences back as they are generated
                     LLM chain: Groq gpt-oss-20b -> fallback -> OpenRouter DeepSeek
```

* **ConversationRelay** does speech recognition, text to speech and interruption handling. The server deals only
  in text, which keeps the agent logic testable without a phone.
* **Sentence streaming.** Tokens are buffered to sentence boundaries and sent as they complete, so Walter starts
  talking after the first sentence rather than after the whole reply.
* **Barge-in.** When the caller interrupts, Twilio sends `utteranceUntilInterrupt`. Walter's memory is trimmed to
  what was actually heard, so he never "remembers" saying lines the caller cut off.
* **Hidden case state.** The case file (suspects, six clues, the truth) lives only on the server. Clue discovery
  and the accusation are tracked by deterministic pattern checks, so game logic never depends on the model
  remembering a tag.
* **Ending.** Accuse someone out loud and the precinct calls back with the outcome. Press 0 at any time for your
  case report and detective rating.
* **Provider fallback.** If the primary model is rate limited, the next provider answers. If every provider
  fails, Walter says the line is crackling and asks you to repeat, so the caller never hears silence.
* **Abuse control.** A per-IP in-memory rate limiter caps `/chat`, and `/health` is cheap enough for an uptime
  pinger.

## Run it

```bash
pip install -r requirements.txt
cp .env.example .env   # add keys and your public host
uvicorn server:app --port 8000
```

Point your Twilio number's voice webhook (HTTP POST) at `https://<PUBLIC_HOST>/twiml`.

Test without a phone: `python sim_call.py` plays a scripted detective against the live server.

Container: `docker build -t nightclerk . && docker run -p 8000:8000 --env-file .env nightclerk`

## Files

* `server.py`: TwiML endpoint, ConversationRelay WebSocket, streaming, interruption handling, scoring, rate limit
* `case_file.py`: the mystery and Walter's character prompt
* `sim_call.py`: scripted end-to-end test that speaks the ConversationRelay protocol
* `ARCHITECTURE.md`: system design, integration points, failure handling, and how to test

## Third-party components (disclosure)

This project stands on the following third-party components and services. All are used under their own terms.

* **Twilio ConversationRelay** for speech to text, text to speech, turn taking and interruption events
* **FastAPI** and **Uvicorn** (BSD-3 / MIT) as the web framework and ASGI server
* **Groq** hosted inference, model `openai/gpt-oss-20b` (primary)
* **OpenRouter** hosted inference, model `deepseek/deepseek-v3.2` (fallback)
* **Python standard library and `requests`** for the scripted call simulator

No pre-trained model weights are redistributed here, and no code from another project is vendored. The case
file, prompts, server, and simulator were written for this project.

## Submissions

* Twilio Voice AI Hackathon, Track 2 (The Voice-First NPC), closes 2027-01-25 19:00 CST.
* Zyrelyx Global AI Hackathon, closes 2026-12-31 09:15 CST.

Both windows open 2026-12-01 and this build was written inside them, so no third party owns this work.

## License

MIT, see `LICENSE`.
