import json
import os
import subprocess
import sys
import threading
import time

env = dict(os.environ, PYTHONPATH=r"E:\QualiQuery\src")
p = subprocess.Popen(
    [sys.executable, "-m", "qualiquery.main", "mcp"],
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    stderr=subprocess.PIPE,
    env=env,
    text=True,
    encoding="utf-8",
    bufsize=1,
)

lines = []


def reader():
    for line in p.stdout:
        lines.append(line.strip())


threading.Thread(target=reader, daemon=True).start()

p.stdin.write(json.dumps({
    "jsonrpc": "2.0", "id": 1, "method": "initialize",
    "params": {"protocolVersion": "2024-11-05", "capabilities": {},
               "clientInfo": {"name": "smoke", "version": "0"}},
}) + "\n")
p.stdin.flush()
time.sleep(2)
p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}) + "\n")
p.stdin.flush()
time.sleep(1)
p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}) + "\n")
p.stdin.flush()

deadline = time.time() + 12
tools = []
while time.time() < deadline:
    for raw in list(lines):
        try:
            msg = json.loads(raw)
        except Exception:
            continue
        if msg.get("id") == 2:
            tools = msg.get("result", {}).get("tools", [])
            break
    if tools:
        break
    time.sleep(0.3)

p.terminate()
p.wait(timeout=10)

print("frames:", len(lines))
print("tools:", [t["name"] for t in tools])
print("annotations:", {t["name"]: (t.get("annotations") or {}).get("readOnlyHint") for t in tools})
