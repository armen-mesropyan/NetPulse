"""Collect newline-delimited JSON on TCP and serve a local, read-only dashboard."""
import csv
import io
import json
import re
import socketserver
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOST = "127.0.0.1"
TCP_PORT, WEB_PORT = 9100, 8080
TIMEOUT, WARNING = 6, 85
PAGE = Path(__file__).with_name("dashboard.html").read_bytes()


def decode(line):
    if len(line) > 1024 or not line.endswith(b"\n"):
        raise ValueError("Invalid frame")
    data = json.loads(line.decode("utf8"))
    name = data["name"]
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", name):
        raise ValueError("Invalid name")
    for value in (data["cpu"], data["ram"]):
        if type(value) not in (int, float) or not 0 <= value <= 100:
            raise ValueError("Invalid percentage")
    rtt = data.get("rtt_ms")
    if rtt is not None and (type(rtt) not in (float, int) or not 0 <= rtt <= 60000):
        raise ValueError("Invalid round-trip time")
    return name, data["cpu"], data["ram"], data.get("real") is True, rtt


class Monitor:
    def __init__(self):
        self.lock = threading.Lock()
        self.nodes = {}
        self.events = deque(maxlen=40)

    def transition(self, node, status):
        if node.get("status") != status:
            node["status"] = status
            self.events.appendleft(dict(time=time.strftime("%Y-%m-%d %H:%M:%S"),
                                        name=node["name"], status=status))

    def expire(self, now):
        for node in self.nodes.values():
            if now - node["seen"] >= TIMEOUT:
                self.transition(node, "Offline")

    def record(self, name, cpu, ram, real=False, rtt=None):
        with self.lock:
            now = time.monotonic()
            self.expire(now)
            node = self.nodes.setdefault(name, dict(name=name, history=[]))
            if node.get("status") == "Offline":
                node["history"].clear()
            node.update(rtt_ms=rtt, real=real, cpu=cpu, ram=ram, seen=now)
            node["history"].append(cpu)
            node["history"] = node["history"][-30:]
            self.transition(node, "Warning" if max(cpu, ram) >= WARNING else "Online")

    def snapshot(self):
        with self.lock:
            now = time.monotonic()
            self.expire(now)
            rows = [dict(rtt_ms=n["rtt_ms"], real=n["real"], name=n["name"], cpu=n["cpu"], ram=n["ram"],
                         history=n["history"][:], status=n["status"],
                         age=int(now - n["seen"])) for n in self.nodes.values()]
            return dict(nodes=sorted(rows, key=lambda n: n["name"]),
                        events=list(self.events), timeout=TIMEOUT, warning=WARNING)


def export_events(events):
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["Local time", "Agent", "Status"])
    for event in events:
        name = event["name"]
        writer.writerow([event["time"], "'" + name if name.startswith("-") else name, event["status"]])
    return output.getvalue().encode("utf8")


class AgentHandler(socketserver.StreamRequestHandler):
    timeout = TIMEOUT + 2

    def handle(self):
        try:
            while line := self.rfile.readline(1025):
                self.server.monitor.record(*decode(line))
                self.wfile.write(b"OK\n")
        except (ValueError, KeyError, TypeError, RecursionError):
            self.wfile.write(b"ERROR\n")
        except OSError:
            return  # Timeout or disconnected peer


class Collector(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


class Dashboard(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            body, kind = PAGE, "text/html"
        elif self.path == "/events.csv":
            body = export_events(self.server.monitor.snapshot()["events"])
            kind = "text/csv"
        elif self.path == "/api/status":
            body = json.dumps(self.server.monitor.snapshot()).encode()
            kind = "application/json"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        if kind == "text/csv":
            self.send_header("Content-Disposition", 'attachment; filename="netpulse-events.csv"')
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def serve(demo=False):
    with Collector((HOST, TCP_PORT), AgentHandler) as tcp, \
            ThreadingHTTPServer((HOST, WEB_PORT), Dashboard) as web:
        tcp.monitor = web.monitor = Monitor()
        threading.Thread(target=tcp.serve_forever, daemon=True).start()
        print(f"TCP {HOST}:{TCP_PORT} | Dashboard http://{HOST}:{WEB_PORT}")
        if demo:
            from agent import run
            for name in ("api-01", "db-02", "worker-03"):
                threading.Thread(target=run, args=(name, "demo"), daemon=True).start()
            print("Simulated readings. worker-03 pauses every 30 seconds.")
        try:
            web.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            tcp.shutdown()


if __name__ == "__main__":
    import sys
    serve("--demo" in sys.argv)
