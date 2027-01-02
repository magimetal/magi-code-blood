"""Offline CLI fixture adapted from the #59 lifetime fake. Never use with a real home."""
import http.client
import json
import os
from pathlib import Path
import re
import select
import stat
import subprocess
import sys
import time
import traceback
from urllib.parse import urlsplit


def flag(name):
    return sys.argv[sys.argv.index(name) + 1]


def emit(value):
    print(json.dumps(value, separators=(",", ":")), flush=True)


def marker(path, value):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value))
    tmp.replace(path)


root = Path(os.environ["M16_JOURNEY_ROOT"])
assert root.resolve(strict=True) == root and root.is_relative_to("/private/tmp")
assert Path.cwd() == root / "work" and Path(__file__).resolve() == root / "m16-fake-cli"
assert Path.home() == root / "home"
phase = root / "witness"
pid = os.getpid()
assert pid == os.getpgrp()
trace = phase / f"{pid}.log"
trace.touch(exist_ok=False)


def save_trace(kind, value, tb):
    # Do not print arguments, headers, environment or exception values.
    with trace.open("a") as out:
        traceback.print_tb(tb, file=out)
        print(kind.__name__, file=out)


sys.excepthook = save_trace
assert "ANTHROPIC_API_KEY" not in os.environ and "HTTPS_PROXY" not in os.environ
assert os.environ["NO_PROXY"] == os.environ["no_proxy"] == "127.0.0.1,localhost"
if sys.argv[1:] == ["auth", "status", "--json"]:
    assert "ANTHROPIC_BASE_URL" not in os.environ
    account = (root / "account").read_text(encoding="ascii")
    assert account in ("a", "b", "signed-out")
    marker(phase / f"{pid}.probe.json", {"account": account})
    hold = root / "hold-status"
    if hold.is_file():
        hold.rename(phase / f"{pid}.held-status")
        deadline = time.monotonic() + 6
        while not (root / "release-status").is_file():
            assert time.monotonic() < deadline, "status release deadline"
            time.sleep(.02)
    if account == "signed-out":
        emit({"loggedIn": False})
        raise SystemExit(1)
    emit({"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty",
          "email": f"m16-{account}@example.invalid"})
    raise SystemExit(0)
if sys.argv[1:3] != ["-p", "Continue the supplied conversation."]:
    raise SystemExit(125)
marker(phase / f"{pid}.generation.json", {"pgid": pid})
base = urlsplit(os.environ["ANTHROPIC_BASE_URL"])
assert base.scheme == "http" and base.hostname == "127.0.0.1"
assert base.port in {int(p) for p in os.environ["M16_RELAY_PORTS"].split(",")}
assert 49152 <= base.port <= 65535 and re.fullmatch(r"/admit/[0-9a-f]{32}", base.path)
assert not base.username and not base.password and not base.query and not base.fragment
assert flag("--tools") == flag("--setting-sources") == ""
assert flag("--permission-mode") == "dontAsk" and flag("--max-turns") == "1"
assert "--strict-mcp-config" in sys.argv and "--no-session-persistence" in sys.argv
assert os.environ["CLAUDE_CODE_MAX_RETRIES"] == "0"
mcp = json.loads(flag("--mcp-config"))["mcpServers"]["magi"]
assert Path(mcp["command"]) == root / "interactive"
assert len(mcp["args"]) == 2 and mcp["args"][0] == "--claude-inert-inventory"
files = [Path(mcp["args"][1]), Path(flag("--system-prompt-file")), Path(flag("--settings"))]
parent = files[0].parent
assert parent.parent == root / "state" / "claude-inputs-v1" and stat.S_IMODE(parent.stat().st_mode) == 0o700
for path in files:
    status = path.lstat()
    assert path.parent == parent and status.st_uid == os.getuid()
    assert stat.S_ISREG(status.st_mode) and status.st_nlink == 1 and stat.S_IMODE(status.st_mode) == 0o600

# Keep the inventory pipe open after CLI exit to verify group cleanup.
inventory_env = {"PATH": "/usr/bin:/bin", **mcp.get("env", {})}
assert mcp.get("env") == {"M16_JOURNEY_ROOT": str(root), "HOME": str(root / "home"),
                          "MAGI_CODE_BLOOD_HOME": str(root / "state")}
inventory = subprocess.Popen([mcp["command"], *mcp["args"]], env=inventory_env,
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)
assert inventory.stdin is not None and inventory.stdout is not None


def send_inventory(method, req_id=None, params=None):
    rpc = {"jsonrpc": "2.0", "method": method}
    if req_id is not None:
        rpc["id"] = req_id
    if params is not None:
        rpc["params"] = params
    inventory.stdin.write((json.dumps(rpc) + "\n").encode())
    inventory.stdin.flush()
    if req_id is None:
        return None
    assert select.select([inventory.stdout], [], [], 3)[0], "inventory reply deadline"
    record = json.loads(inventory.stdout.readline(1_048_577))
    assert record["id"] == req_id and "error" not in record
    return record["result"]


meta = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientCapabilities": {}}
discovered = send_inventory("server/discover", 1, {"_meta": {
    **meta, "io.modelcontextprotocol/clientInfo": {"name": "m16-journey-fixture", "version": "1"}}})
assert discovered["supportedVersions"] == ["2026-07-28"]
listed = send_inventory("tools/list", 2, {"_meta": meta})
assert listed["tools"] == json.loads(files[0].read_text())
denied = send_inventory("tools/call", 3, {"_meta": meta, "name": "code_mode",
                                        "arguments": {"code": "fixture; do not execute"}})
assert denied["isError"] and denied["content"] == [{"type": "text", "text": "Denied: only Magi executes tools."}]
holder = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(16)"],
                          stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          pass_fds=(inventory.stdin.fileno(),))
assert os.getpgid(inventory.pid) == pid == os.getpgid(holder.pid)
marker(phase / f"{pid}.ownership.json", {"pid": pid, "pgid": pid, "inventory": inventory.pid,
                                       "holder": holder.pid, "port": base.port, "mcp_version": discovered["supportedVersions"][0]})

settings = json.loads(files[2].read_text())
body = json.dumps({"model": flag("--model"), "stream": True, "system": [],
                   "messages": [{"role": "user", "content": "Continue the supplied conversation."}],
                   **json.loads(settings["env"]["CLAUDE_CODE_EXTRA_BODY"])}).encode()
conn = http.client.HTTPConnection("127.0.0.1", base.port, timeout=12)
try:
    conn.request("POST", base.path + "/v1/messages?beta=true", body,
                 {"Authorization": "m16-synthetic-authorization-canary", "Content-Type": "application/json"})
    response = conn.getresponse()
    assert response.status == 200
    wire = response.read(1_048_577)
    assert len(wire) <= 1_048_576
except (http.client.IncompleteRead, http.client.RemoteDisconnected):
    # The driver expects EOF only for deliberate Stop or budget refusals.
    if not ((phase / f"{pid}.expect-close").exists() or (phase / "expect-budget-close").exists()):
        raise
    raise SystemExit(2)
finally:
    conn.close()
records = [json.loads(line[6:]) for line in wire.splitlines() if line.startswith(b"data: ")]
assert records[0]["type"] == "message_start" and records[-1]["type"] == "message_stop"
tool = records[-2]["delta"]["stop_reason"] == "tool_use"
emit({"type": "stream_event", "event": {"type": "message_stop"}})
emit({"type": "assistant", "message": {"id": records[0]["message"]["id"]}})
emit({"type": "result", "subtype": "error_max_turns" if tool else "success", "is_error": tool})
marker(phase / f"{pid}.complete.json", {"tool": tool})
raise SystemExit(1 if tool else 0)
