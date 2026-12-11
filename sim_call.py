"""Simulated ConversationRelay call: drives /relay exactly like Twilio would, prints what the clerk says."""
import asyncio, json, sys, websockets
LINES = ["Walter, what happened tonight?", "Who had access to room 312?", "Does the key card log show anything?",
         "Did anyone go up in the elevator with Rosa? Any cameras?", "What do you know about the man in the grey overcoat?",
         "What about the manager, Theo?", "When does the linen service come?", "I accuse Desmond Hale. The violin is in the laundry cart on floor 3."]
async def main():
    async with websockets.connect("ws://127.0.0.1:8765/relay") as ws:
        await ws.send(json.dumps({"type": "setup", "callSid": "CA_sim", "from": "+15550000000"}))
        for line in LINES:
            print("\nDETECTIVE:", line)
            await ws.send(json.dumps({"type": "prompt", "voicePrompt": line, "last": True}))
            said = ""
            while True:
                m = json.loads(await asyncio.wait_for(ws.recv(), 60))
                said += m.get("token", "")
                if m.get("last"):
                    break
            print("WALTER:", said)
            if "accuse" in line.lower():
                m = json.loads(await asyncio.wait_for(ws.recv(), 60)); print("WALTER:", m["token"])
        await ws.send(json.dumps({"type": "dtmf", "digit": "0"}))
        print("\nREPORT:", json.loads(await ws.recv())["token"])
asyncio.run(main())
