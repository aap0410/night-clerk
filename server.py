"""Night Clerk: a voice-first NPC mystery over a live Twilio call.

Twilio ConversationRelay handles speech recognition, TTS and turn-taking. This server:
  POST /twiml      -> TwiML that connects the call to our WebSocket
  WS   /relay      -> receives caller utterances, streams the clerk's reply back token by token
Case state (clues found, accusation) is tracked per call; at the end the caller can get an SMS case report.
"""
import asyncio, json, os, re, time
import httpx
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import Response, JSONResponse
from case_file import CASE, CLERK_PROMPT

# Provider chain: first one that answers 200 wins. Groq is fastest; OpenRouter DeepSeek is the backstop.
PROVIDERS = [
    ("https://api.groq.com/openai/v1/chat/completions", "GROQ_API_KEY", "openai/gpt-oss-20b", {"reasoning_effort": "low", "include_reasoning": False}),
    ("https://openrouter.ai/api/v1/chat/completions", "OPENROUTER_API_KEY", "deepseek/deepseek-v3.2", {}),
]
PUBLIC_HOST = os.environ.get("PUBLIC_HOST", "localhost:8000")  # e.g. nightclerk.example.ts.net
VOICE = os.environ.get("TTS_VOICE", "en-US-Journey-D")
TAG = re.compile(r"\[\[([a-z_:]+)\]\]")
SENT_END = re.compile(r"([.!?])\s")
PAREN = re.compile(r"\([^)]{0,40}\)\s*|\*[^*]{0,40}\*\s*")  # stage directions never reach TTS
ACCUSE = re.compile(r"(accuse|arrest|it was|did it|the thief is|took it)", re.I)
NAMES = {"desmond": r"desmond|hale|overcoat|214", "rosa": r"rosa|bellhop|niece", "theo": r"theo|brandt|manager"}


CLUE_PATTERNS = {
    "key_log": r"11:54|eleven[- ]fifty[- ]four|key (card )?log",
    "elevator": r"11:52|eleven[- ]fifty[- ]two|quarter to (midnight|twelve)|lobby monitor|(rode|ride|riding|went|go|going) (the elevator )?up with|man in (a|the) gr[ae]y overcoat",
    "overcoat": r"asked (about it |me )?twice|interested in (our|the) linen|antiques",
    "linen": r"heavier|6 ?a\.?m|six o.clock",
    "bar": r"lou|bartender|12:35|half past twelve|never left (his|the)",
    "argument": r"insurance|argu|a row",
}


GUARDED = {"elevator"}  # Walter hides this one, so a bare tag is not proof he revealed it


def clean(t: str) -> str:
    return PAREN.sub("", TAG.sub("", t))


def detect(state: dict, text: str):
    """Deterministic backstop so the game logic never depends on the model remembering a tag."""
    if ACCUSE.search(text):
        for who, pat in NAMES.items():
            if re.search(pat, text, re.I):
                state["accused"] = who
                break
    if re.search(r"laundry|linen", text, re.I) and re.search(r"cart", text, re.I):
        state["found"] = True

app = FastAPI()
CALLS: dict[str, dict] = {}

GREETING = "Hotel Larkspur, front desk, this is Walter. Oh. You must be the detective. Thank you for coming out in this rain. Where would you like to start?"


@app.post("/twiml")
async def twiml(request: Request):
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Connect>
    <ConversationRelay url="wss://{PUBLIC_HOST}/relay" welcomeGreeting="{GREETING}" ttsProvider="Google" voice="{VOICE}" interruptible="any" dtmfDetection="true" />
  </Connect>
</Response>"""
    return Response(content=xml, media_type="text/xml")


@app.get("/health")
async def health():
    return JSONResponse({"ok": True, "active_calls": len(CALLS)})


def score(state: dict) -> str:
    found = sorted(state["clues"])
    acc = state.get("accused")
    right = acc == CASE["solution"]
    lines = [f"Case report: {CASE['title']}", f"Clues uncovered: {len(found)} of {len(CASE['clues'])} ({', '.join(found) or 'none'})"]
    if acc:
        lines.append(f"You accused {acc.title()}: {'correct' if right else 'wrong'}.")
    if state.get("found"):
        lines.append("You located the violin before the 6 AM linen pickup.")
    stars = len(found) + (3 if right else 0) + (2 if state.get("found") else 0)
    lines.append(f"Detective rating: {stars} of {len(CASE['clues']) + 5}")
    return " ".join(lines)


async def stream_reply(state: dict, ws: WebSocket, user_text: str):
    state["history"].append({"role": "user", "content": user_text})
    detect(state, user_text)
    msgs = [{"role": "system", "content": CLERK_PROMPT}] + state["history"][-20:]
    full, buf = "", ""
    async with httpx.AsyncClient(timeout=30) as client:
        for url, keyname, model, extra in PROVIDERS:
            key = os.environ.get(keyname)
            if not key:
                continue
            body = {"model": model, "messages": msgs, "stream": True, "temperature": 0.6, "max_tokens": 900, **extra}
            async with client.stream("POST", url, headers={"Authorization": f"Bearer {key}"}, json=body) as r:
                if r.status_code != 200:
                    print(f"provider {model} -> {r.status_code}, falling through")
                    continue
                async for line in r.aiter_lines():
                    if not line.startswith("data: ") or line.endswith("[DONE]"):
                        continue
                    if state.get("interrupted"):
                        break
                    ch = json.loads(line[6:]).get("choices") or [{}]
                    delta = ch[0].get("delta", {}).get("content") or ""
                    full += delta; buf += delta
                    # flush whole sentences so TTS sounds natural, keep any half-open tag in the buffer
                    while (m := SENT_END.search(buf)) and "[[" not in buf[: m.end()]:
                        out, buf = buf[: m.end()], buf[m.end():]
                        await ws.send_json({"type": "text", "token": clean(out), "last": False})
            break
        else:
            buf = "Sorry detective, the line is crackling. Could you say that again?"
    speak = clean(buf).strip()
    await ws.send_json({"type": "text", "token": speak, "last": True})
    for clue, pat in CLUE_PATTERNS.items():
        if re.search(pat, full, re.I):
            state["clues"].add(clue)
    for t in TAG.findall(full):
        if t.startswith("accuse:"):
            state["accused"] = t.split(":", 1)[1]
        elif t == "found":
            state["found"] = True
        elif t in CASE["clues"]:
            state["clues"].add(t)
    state["history"].append({"role": "assistant", "content": clean(full).strip()})
    if state.get("accused"):
        await asyncio.sleep(0.2)
        await ws.send_json({"type": "text", "token": "Right then. I will ring the precinct. Stay on the line a moment, detective. " + verdict(state), "last": True})


def verdict(state: dict) -> str:
    if state["accused"] == CASE["solution"]:
        tail = " And Rosa says the laundry cart on three was awful heavy." if not state.get("found") else ""
        return "They found Mister Hale at the loading dock with a laundry cart. The violin was inside it. Well done." + tail
    return f"Hmm. The officers just spoke with {state['accused'].title()}, and the story holds up. Whoever did it is still in the building. You can keep asking me questions."


@app.websocket("/relay")
async def relay(ws: WebSocket):
    await ws.accept()
    state = {"history": [{"role": "assistant", "content": GREETING}], "clues": set(), "t0": time.time()}
    sid = None
    task = None
    try:
        while True:
            msg = json.loads(await ws.receive_text())
            kind = msg.get("type")
            if kind == "setup":
                sid = msg.get("callSid"); state["from"] = msg.get("from"); CALLS[sid] = state
            elif kind == "prompt" and msg.get("last", True):
                state["interrupted"] = False
                if task and not task.done():
                    task.cancel()
                task = asyncio.create_task(stream_reply(state, ws, msg.get("voicePrompt", "")))
            elif kind == "interrupt":
                state["interrupted"] = True
                spoken = msg.get("utteranceUntilInterrupt", "")
                if state["history"] and state["history"][-1]["role"] == "assistant" and spoken:
                    state["history"][-1]["content"] = spoken + " (interrupted)"
            elif kind == "dtmf" and msg.get("digit") == "0":
                await ws.send_json({"type": "text", "token": score(state), "last": True})
    except WebSocketDisconnect:
        pass
    finally:
        if sid:
            state["report"] = score(state)
            print(json.dumps({"call": sid, "secs": round(time.time() - state["t0"]), "report": state["report"]}))
            CALLS.pop(sid, None)


# ---- Night Clerk XR (PICO headset) uses the same clerk over plain HTTP ----
XR_NOTE = "\nThe detective is now standing at your front desk in person, not on the phone. Same rules otherwise."


# Public demo endpoint: cap spend. 12 turns/min per caller, 400 turns/hour overall.
_HITS: dict[str, list[float]] = {}
_ALL: list[float] = []


def _allow(ip: str) -> bool:
    now = time.time()
    _ALL[:] = [t for t in _ALL if now - t < 3600]
    mine = [t for t in _HITS.get(ip, []) if now - t < 60]
    if len(mine) >= 12 or len(_ALL) >= 400:
        return False
    mine.append(now); _HITS[ip] = mine; _ALL.append(now)
    return True


@app.post("/chat")
async def chat(request: Request):
    """Stateless turn: the headset sends {text, history}; we return {reply, clues, accused, found}."""
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "?")).split(",")[0].strip()
    if not _allow(ip):
        return JSONResponse({"error": "slow down, detective"}, status_code=429)
    data = await request.json()
    text = str(data.get("text", ""))[:500]
    history = [{"role": m["role"], "content": str(m.get("content", ""))[:1200]} for m in data.get("history", []) if isinstance(m, dict) and m.get("role") in ("user", "assistant")][-20:]
    msgs = [{"role": "system", "content": CLERK_PROMPT + XR_NOTE}] + history + [{"role": "user", "content": text}]
    full = ""
    async with httpx.AsyncClient(timeout=30) as client:
        for url, keyname, model, extra in PROVIDERS:
            key = os.environ.get(keyname)
            if not key:
                continue
            body = {"model": model, "messages": msgs, "temperature": 0.6, "max_tokens": 900, **extra}
            r = await client.post(url, headers={"Authorization": f"Bearer {key}"}, json=body)
            if r.status_code != 200:
                continue
            full = r.json()["choices"][0]["message"].get("content") or ""
            if full.strip():
                break
    if not full.strip():
        return JSONResponse({"error": "no provider"}, status_code=503)
    state = {"clues": set(), "accused": None, "found": False}
    detect(state, text)
    for clue, pat in CLUE_PATTERNS.items():
        if re.search(pat, full, re.I):
            state["clues"].add(clue)
    for t in TAG.findall(full):
        if t.startswith("accuse:"):
            state["accused"] = t.split(":", 1)[1]
        elif t == "found":
            state["found"] = True
        elif t in CASE["clues"] and t not in GUARDED:
            state["clues"].add(t)
    return {"reply": clean(full).strip(), "clues": sorted(state["clues"]), "accused": state["accused"] or "", "found": state["found"]}
