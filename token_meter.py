"""Claude Code token meter.

Reads the session logs Claude Code writes under ~/.claude/projects and shows
the token usage of every prompt on a local page. Standard library only; it
never writes to the logs and never sends anything off this computer.

    python token_meter.py [--port 8787] [--no-browser]
"""
import argparse
import json
import os
import re
import threading
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOGS = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"

# USD per million tokens: (input, output, cache-read multiplier of input).
# Cache writes are 1.25x input (5 minutes) or 2x input (1 hour).
# Source: https://platform.claude.com/docs/en/about-claude/pricing (2026-12-24)
PRICES = {
    "claude-fable-5-2": (8, 40, 0.025),
    "claude-mythos-5-2": (8, 40, 0.025),
    "claude-fable-5-1": (10, 50, 0.025),
    "claude-mythos-5-1": (10, 50, 0.025),
    "claude-fable-5": (10, 50, 0.1),
    "claude-mythos-5": (10, 50, 0.1),
    "claude-opus-5-6": (4, 20, 0.05),
    "claude-opus-5-5": (4, 20, 0.05),
    "claude-opus-5": (5, 25, 0.1),
    "claude-opus-4-8": (5, 25, 0.1),
    "claude-opus-4-7": (5, 25, 0.1),
    "claude-opus-4-6": (5, 25, 0.1),
    "claude-opus-4-5": (5, 25, 0.1),
    "claude-opus-4-1": (15, 75, 0.1),
    "claude-opus-4": (15, 75, 0.1),
    "claude-sonnet-5-6": (2, 10, 0.05),
    "claude-sonnet-5-5": (2, 10, 0.05),
    "claude-sonnet-5": (2, 10, 0.1),
    "claude-sonnet-4-6": (3, 15, 0.1),
    "claude-sonnet-4-5": (3, 15, 0.1),
    "claude-sonnet-4": (3, 15, 0.1),
    "claude-haiku-5-5": (0.10, 0.50, 0.1),
    "claude-haiku-4-5": (1, 5, 0.1),
}
HAIKU_55_LONG = (0.50, 2.50, 0.1)  # prompts over 100,000 tokens
WEB_SEARCH = 0.01  # per search

FIELDS = ("input", "write5m", "write1h", "read", "output", "thinking", "searches")


def clean_model(name):
    name = re.sub(r"\[.*?\]$", "", name or "")
    return re.sub(r"-\d{8}$", "", name)


def cost_parts(model, t, speed=None, geo=None):
    """USD cost split into input / write / read / output, or None if the model is unknown."""
    price = PRICES.get(model)
    if price is None:
        return None
    if model == "claude-haiku-5-5" and t["input"] + t["write5m"] + t["write1h"] + t["read"] > 100_000:
        price = HAIKU_55_LONG
    pin, pout, read_mult = price
    k = (2 if speed == "fast" else 1) * (1.1 if geo == "us" else 1) / 1e6
    return {
        "input": t["input"] * pin * k,
        "write": (t["write5m"] * 1.25 + t["write1h"] * 2) * pin * k,
        "read": t["read"] * pin * read_mult * k,
        "output": t["output"] * pout * k + t["searches"] * WEB_SEARCH,
    }


def read_usage(u):
    n = lambda d, k: (d or {}).get(k) or 0
    writes, split = n(u, "cache_creation_input_tokens"), u.get("cache_creation")
    w1h = min(n(split, "ephemeral_1h_input_tokens"), writes)
    return {
        "input": n(u, "input_tokens"),
        "write5m": writes - w1h,
        "write1h": w1h,
        "read": n(u, "cache_read_input_tokens"),
        "output": n(u, "output_tokens"),
        "thinking": n(u.get("output_tokens_details"), "thinking_tokens"),
        "searches": n(u.get("server_tool_use"), "web_search_requests"),
    }


# Text Claude Code puts in "user" records that nobody typed.
AUTO_TAGS = ("<task-notification", "<side-sessions-event", "<ci-monitor-event", "<teammate-message")
SKIP_TAGS = ("<local-command-", "<bash-stdout", "<bash-stderr", "[Request interrupted")


def prompt_text(rec):
    """(text, is_auto) if this user record starts a prompt, else None."""
    if rec.get("isMeta") or rec.get("isCompactSummary") or rec.get("isSidechain") or "toolUseResult" in rec:
        return None
    content = (rec.get("message") or {}).get("content")
    images = 0
    if isinstance(content, list):
        if any(b.get("type") == "tool_result" for b in content):
            return None
        images = sum(b.get("type") == "image" for b in content)
        content = "\n".join(b.get("text", "") for b in content if b.get("type") == "text")
    text = re.sub(r"<system-reminder>.*?</system-reminder>", "", content or "", flags=re.S).strip()
    if text.startswith(SKIP_TAGS):
        return None
    kind = (rec.get("origin") or {}).get("kind")
    auto = text.startswith(AUTO_TAGS) or kind not in (None, "human")
    command = re.search(r"<command-name>(.*?)</command-name>", text, re.S)
    if command:
        args = re.search(r"<command-args>(.*?)</command-args>", text, re.S)
        text = (command[1].strip() + " " + (args[1].strip() if args else "")).strip()
    if images:
        text = (text + f"\n[{images} \U0001F5BC]").strip()
    return (text, auto) if text else None


def parse_file(path):
    """Everything the meter needs from one log file."""
    out = {"prompts": [], "calls": {}, "recorded": None, "session": None, "title": None, "cwd": None}
    owner, by_pid, current = {}, {}, None
    is_agent = "subagents" in path.parts
    out["agent"] = is_agent
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                rec = json.loads(line)
            except ValueError:
                continue  # a line still being written
            if not isinstance(rec, dict):
                continue
            kind = rec.get("type")
            out["session"] = out["session"] or rec.get("sessionId")
            out["cwd"] = out["cwd"] or rec.get("cwd")
            if kind in ("custom-title", "ai-title"):
                out["title"] = rec.get("customTitle") or rec.get("aiTitle") or out["title"]
            elif kind == "cost-state":
                out["recorded"] = rec
            uid, pid = rec.get("uuid"), rec.get("promptId")
            if not uid:
                continue
            key = owner.get(rec.get("parentUuid"))
            if kind == "user":
                started = None if is_agent else prompt_text(rec)
                if started:
                    key = uid
                    out["prompts"].append({"id": uid, "pid": pid, "ts": rec.get("timestamp"),
                                           "text": started[0], "auto": started[1]})
                    if pid:
                        by_pid[pid] = uid
                elif is_agent and pid:
                    key = pid  # matched to the prompt in the parent session later
                else:
                    key = key or by_pid.get(pid)
            elif kind == "attachment" and not is_agent:
                # A message typed while Claude was working is logged as an attachment inside the running turn.
                att = rec.get("attachment") or {}
                if att.get("type") == "queued_command" and (att.get("origin") or {}).get("kind") == "human":
                    started = prompt_text({"message": {"content": att.get("prompt")}})
                    if started:
                        key = uid
                        out["prompts"].append({"id": uid, "pid": None, "ts": rec.get("timestamp"),
                                               "text": started[0], "auto": started[1]})
            key = key or current
            current = key
            owner[uid] = key
            if kind != "assistant":
                continue
            msg = rec.get("message") or {}
            usage, mid = msg.get("usage"), msg.get("id")
            if not usage or not mid or msg.get("model") == "<synthetic>":
                continue
            # One reply is logged once per content block with the same usage: count it once.
            call = out["calls"].setdefault(mid, {
                "id": mid, "key": key, "ts": rec.get("timestamp"), "model": clean_model(msg.get("model")),
                "agent": is_agent or bool(rec.get("isSidechain")), "tools": []})
            # Early copies can carry a provisional count: the latest finished one is the real one.
            final = bool(msg.get("stop_reason"))
            if final or not call.get("final"):
                call["t"], call["final"] = read_usage(usage), final
                call["speed"], call["geo"] = usage.get("speed"), usage.get("inference_geo")
            for b in msg.get("content") or []:
                if isinstance(b, dict) and b.get("type") == "tool_use":
                    call["tools"].append(b.get("name"))
    for call in out["calls"].values():
        call["cost"] = cost_parts(call["model"], call["t"], call["speed"], call["geo"])
    return out


def background(files, visible):
    """Usage Claude Code recorded for a session beyond its logged replies (titles, retries...)."""
    recorded = next((f["recorded"] for f in files if f["recorded"]), None)
    if not recorded:
        return []
    out = []
    for raw, r in (recorded.get("modelUsage") or {}).items():
        model = clean_model(raw)
        mine = [c for c in visible if c["model"] == model]
        extra = {
            "input": r.get("inputTokens", 0) - sum(c["t"]["input"] for c in mine),
            "write": r.get("cacheCreationInputTokens", 0) - sum(c["t"]["write5m"] + c["t"]["write1h"] for c in mine),
            "read": r.get("cacheReadInputTokens", 0) - sum(c["t"]["read"] for c in mine),
            "output": r.get("outputTokens", 0) - sum(c["t"]["output"] for c in mine),
        }
        # A negative difference means the record is older than the latest replies.
        if min(extra.values()) < 0 or not any(extra.values()):
            continue
        cost = r.get("costUSD", 0) - sum(sum((c["cost"] or {}).values()) for c in mine)
        out.append({"model": model, "tokens": sum(extra.values()), "cost": max(cost, 0)})
    return out


class Store:
    def __init__(self, root):
        self.root, self.cache, self.lock = Path(root), {}, threading.Lock()
        self.version, self.data = None, None

    def snapshot(self):
        with self.lock:
            stats = {}
            for p in self.root.rglob("*.jsonl"):
                try:
                    s = p.stat()
                except OSError:
                    continue
                stats[p] = (s.st_mtime_ns, s.st_size, getattr(s, "st_birthtime", s.st_mtime))
            version = str(hash(tuple(sorted((str(p), s[0], s[1]) for p, s in stats.items()))))
            if version == self.version:
                return self.version, self.data
            for p, s in stats.items():
                if self.cache.get(p, (None,))[0] != s[:2]:
                    try:
                        self.cache[p] = (s[:2], parse_file(p))
                    except OSError:
                        continue
            for p in set(self.cache) - set(stats):
                del self.cache[p]
            order = sorted(self.cache, key=lambda p: stats[p][2])
            self.data = build([self.cache[p][1] for p in order])
            self.version = version
            return version, self.data


def build(files):
    """Merge parsed files (oldest first) into the list of prompts."""
    prompts, sessions, seen_calls = {}, {}, set()
    for f in files:
        sessions.setdefault(f["session"], []).append(f)

    # A forked session starts with a copy of the original's records: the oldest file keeps them.
    for f in files:
        for p in f["prompts"]:
            prompts.setdefault(p["id"], {
                **p, "session": f["session"], "title": f["title"],
                "project": f["cwd"] or "?", "calls": []})

    bg = []
    for f in sorted(files, key=lambda f: f["agent"]):
        siblings = sessions[f["session"]]
        mains = [p for s in siblings for p in s["prompts"]]
        by_pid = {p["pid"]: p["id"] for p in mains if p["pid"]}
        copied = False
        for c in f["calls"].values():
            if c["id"] in seen_calls:
                copied = True
                continue
            seen_calls.add(c["id"])
            key = c["key"]
            if f["agent"]:
                before = [p for p in mains if (p["ts"] or "") <= (c["ts"] or "")]
                key = by_pid.get(key) or (max(before, key=lambda p: p["ts"] or "")["id"] if before else None)
            if key not in prompts:
                key = f"other:{f['session']}"
                prompts.setdefault(key, {
                    "id": key, "ts": c["ts"], "text": "", "auto": True, "session": f["session"],
                    "title": f["title"], "project": f["cwd"] or "?", "calls": []})
            prompts[key]["calls"].append({k: v for k, v in c.items() if k != "key"})
        if not f["agent"] and not copied:
            visible = [c for s in siblings for c in s["calls"].values()]
            last = max((c["ts"] or "" for c in visible), default="")
            for b in background([f], visible):
                bg.append({**b, "ts": last, "project": f["cwd"] or "?"})

    rows = []
    for p in prompts.values():
        if not p["calls"]:
            continue  # nothing was billed: failed request, or a local command
        p["calls"].sort(key=lambda c: c["ts"] or "")
        p["text"] = p["text"][:4000]
        rows.append(p)
    rows.sort(key=lambda p: p["ts"] or "", reverse=True)
    return {"prompts": rows, "background": bg, "generated": datetime.now().isoformat()}


def make_handler(store, port):
    hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, code, body, ctype):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            # Prompts are private: refuse other sites that resolve to this address.
            if self.headers.get("Host") not in hosts:
                return self.reply(403, b"forbidden", "text/plain")
            path, _, query = self.path.partition("?")
            if path == "/":
                return self.reply(200, (HERE / "page.html").read_bytes(), "text/html; charset=utf-8")
            if path == "/api/data":
                version, data = store.snapshot()
                body = {"version": version}
                if query != "v=" + version:
                    body["data"] = data
                return self.reply(200, json.dumps(body, ensure_ascii=False).encode("utf-8", "replace"),
                                  "application/json; charset=utf-8")
            self.reply(404, b"not found", "text/plain")

        def do_POST(self):
            # The custom header keeps other web pages from stopping the meter.
            if (self.headers.get("Host") not in hosts or self.path != "/api/stop"
                    or self.headers.get("X-Token-Meter") != "stop"):
                return self.reply(403, b"forbidden", "text/plain")
            self.reply(200, b"stopping", "text/plain")
            threading.Thread(target=self.server.shutdown).start()

    return Handler


class Server(ThreadingHTTPServer):
    allow_reuse_address = os.name != "nt"  # on Windows, reuse would let two copies share the port
    daemon_threads = True


def main():
    ap = argparse.ArgumentParser(description="Claude Code token meter")
    ap.add_argument("--port", type=int, default=8787)
    ap.add_argument("--no-browser", action="store_true")
    args = ap.parse_args()
    url = f"http://127.0.0.1:{args.port}/"
    if not LOGS.is_dir():
        print(f"No Claude Code logs yet in {LOGS}. They will appear after the first prompt.")
    try:
        server = Server(("127.0.0.1", args.port), make_handler(Store(LOGS), args.port))
    except OSError:
        print(f"Port {args.port} is in use (already running?). Opening {url}")
        if not args.no_browser:
            webbrowser.open(url)
        return
    print(f"Token meter: {url}\nReading: {LOGS}\nClose this window to stop.", flush=True)
    if not args.no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
