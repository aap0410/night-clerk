"""Drive the deployed relay over the public funnel and print what the clerk says."""
import asyncio, json, sys, websockets

URL = sys.argv[1] if len(sys.argv) > 1 else "wss://desktop-5i440sg.taile9a2ca.ts.net/relay"
LINES = [
    "Walter, what happened tonight?",
    "Who had access to room 312?",
    "Does the key card log show anything?",
]


async def main() -> None:
    async with websockets.connect(URL, open_timeout=25) as ws:
        await ws.send(json.dumps({"type": "setup", "callSid": "CA_public_probe", "from": "+15550000001"}))
        for line in LINES:
            print("\nDETECTIVE:", line)
            await ws.send(json.dumps({"type": "prompt", "voicePrompt": line, "last": True}))
            said = ""
            while True:
                m = json.loads(await asyncio.wait_for(ws.recv(), 90))
                said += m.get("token", "")
                if m.get("last"):
                    break
            print("WALTER:", said.strip())
        await ws.send(json.dumps({"type": "dtmf", "digit": "0"}))
        print("\nREPORT:", json.loads(await asyncio.wait_for(ws.recv(), 30))["token"])


asyncio.run(main())
