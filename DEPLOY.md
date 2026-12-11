# Night Clerk deployment (2026-12-10)

Live and public. This is the artifact that the Twilio and Zyrelyx submissions need.

## What is running

| Piece | Value |
|---|---|
| Public base URL | `https://desktop-5i440sg.taile9a2ca.ts.net/` |
| Twilio voice webhook | `https://desktop-5i440sg.taile9a2ca.ts.net/twiml` (HTTP POST) |
| ConversationRelay socket | `wss://desktop-5i440sg.taile9a2ca.ts.net/relay` |
| Health | `https://desktop-5i440sg.taile9a2ca.ts.net/health` |
| Local listener | `127.0.0.1:8128` |
| Public path | Tailscale Funnel on **443**, proxying `127.0.0.1:8128` (the existing Funnel on `:10000` and the tailnet-only `:8443/:8444/:8445` are untouched) |
| Service task | `AaronNightClerkRelay`, at logon, restart every minute, no time limit |
| Source | `https://github.com/aap0410/night-clerk` (public, MIT) |
| Config | `.env` beside `run_relay.py` (gitignored): `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `PUBLIC_HOST`, `TTS_VOICE` |

## Verified, not assumed

1. `GET /health` from Oracle Node 1 over the public internet: `200 {"ok":true,"active_calls":0}` in 0.37 s.
2. `POST /twiml` from Oracle: returns `<Connect><ConversationRelay url="wss://desktop-5i440sg.taile9a2ca.ts.net/relay" ...>`
   with the correct public socket URL.
3. `probe_public.py` opens the public WSS, sends the ConversationRelay `setup` and three `prompt` frames, and got
   three in-character streamed replies plus the DTMF case report
   (`Clues uncovered: 1 of 6 (key_log)`, rating 1 of 11). Run twice, different phrasing each time, so the model is
   live rather than canned.
4. Task restart test: killed every python process on the port, `Start-ScheduledTask`, health came back in under 10 s.

## Undo (all reversible)

```powershell
tailscale funnel --https=443 off
Stop-ScheduledTask -TaskName AaronNightClerkRelay
Unregister-ScheduledTask -TaskName AaronNightClerkRelay
```

## What is still missing for a submission

1. **Twilio number with ConversationRelay.** No Twilio credentials exist on this machine, so the number has to be
   provisioned in Aaron's Twilio account. Then set its voice webhook to the `/twiml` URL above.
2. **Walkthrough video.** Record a real call end to end (clue discovery, an accusation, the report) and publish to
   YouTube. The `probe_public.py` transcript is the script for it.
3. **Devpost entry.** `:9222` is signed out of Devpost. Join the event, fill the story (already drafted in
   `VIDEO_AND_STORY` style content in `E:\Offloaded_From_C_Drive\Income_Lanes\avenues\twilio_voice`), link the repo,
   the video and the install instructions.

## Security note

Port 443 on this desktop is now a public Funnel to a single FastAPI app that exposes `/health`, `/twiml`, `/relay`
and `/chat`. `/chat` is rate limited per IP in process memory. There is no admin surface and no filesystem access
in the app. Turn it off with the undo commands above when the submissions are done.
