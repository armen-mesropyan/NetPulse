"""Send one measurement per second and wait for the server acknowledgment."""
import argparse
import json
import random
import re
import socket
import time


def run(name, mode="sim", port=9100):
    if mode == "real":
        import psutil
        psutil.cpu_percent()
        time.sleep(1)
    start = time.monotonic()
    while True:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=3) as sock, \
                    sock.makefile("rb") as replies:
                rtt = None  # The first report has no previous acknowledgment.
                print(f"{name} connected ({mode})")
                while True:
                    phase = (time.monotonic() - start) % 30
                    if mode == "demo" and name == "worker-03" and 10 <= phase < 23:
                        time.sleep(23 - phase)
                        break  # Reconnect after the planned outage
                    if mode == "real":
                        cpu, ram = psutil.cpu_percent(), psutil.virtual_memory().percent
                    else:
                        cpu, ram = random.randint(15, 63), random.randint(40, 70)
                        if mode == "demo" and name == "db-02" and 4 <= phase < 14:
                            cpu = random.randint(88, 98)
                    message = dict(real=mode == "real", name=name, cpu=cpu, ram=ram, rtt_ms=rtt)
                    frame = json.dumps(message).encode() + b"\n"
                    sent = time.perf_counter()
                    sock.sendall(frame)
                    reply = replies.readline(16)
                    if not reply:
                        raise ConnectionError("Server disconnected")
                    if reply != b"OK\n":
                        raise ValueError("Report rejected")
                    rtt = round((time.perf_counter() - sent) * 1000, 3)
                    time.sleep(1)
        except OSError as error:
            print(f"{name}: {error}. Retrying in 2 seconds.")
            time.sleep(2)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("name")
    parser.add_argument("--real", action="store_true", help="Read local CPU and RAM via psutil")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", args.name):
        parser.error("Use 1–32 letters, digits, underscores or hyphens")
    try:
        run(args.name, "real" if args.real else "sim")
    except ImportError:
        parser.error("Install psutil with python -m pip install psutil")
    except KeyboardInterrupt:
        pass
