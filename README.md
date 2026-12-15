# NetPulse

A small network programming project for watching several TCP clients from one browser. Each client reports CPU and memory usage. The collector acknowledges each message and flags missing reports.

## Quick start

Use Python 3.10+ and a modern browser. Open a terminal in the folder containing server.py. On Windows, use `py` in place of `python3` if needed.

```sh
python3 server.py --demo
```

Open [the dashboard](http://127.0.0.1:8080) and watch for 30 seconds. No packages, accounts or internet connection are needed for this demo. Stop with Ctrl+C. If a port is busy, close the previous instance or the application using 8080 or 9100.

Three client threads open separate TCP connections. Their readings are simulated. The same scenario repeats every 30 seconds.

| Approximate time | What to watch |
| --- | --- |
| 0 s | Three agents appear. Each has its own CPU history. |
| 4 s | db-02 crosses the 85% warning threshold. |
| 10 s | worker-03 stops reporting. Its last report gets older. |
| 14 s | db-02 recovers. |
| 15–17 s | worker-03 is marked offline after six seconds of silence. |
| 23–24 s | worker-03 reconnects. Its status returns to online. |

## Separate processes and real readings

Stop the demo. Run each line in a separate terminal in the project folder.

```sh
python3 server.py
python3 agent.py alpha
python3 agent.py beta
```

Stop alpha with Ctrl+C. After six seconds, check that beta continues updating. Restart alpha using the same name to show recovery. Use distinct names for concurrent clients because the collector identifies a node by name.

For actual system-wide CPU and RAM readings, run these commands in an additional terminal, preferably in a virtual environment.

```sh
python3 -m pip install -r requirements.txt
python3 agent.py laptop --real
```

Multiple real agents on one computer measure the same machine. The dashboard labels each data source. To inspect the raw JSON, open [the status endpoint](http://127.0.0.1:8080/api/status).

## Design

```mermaid
sequenceDiagram
    participant A as Agent
    participant S as Collector
    participant B as Browser
    A->>S: Connect to TCP port 9100
    loop About once per second
        A->>S: One JSON line
        S->>S: Validate and update shared state
        S-->>A: OK followed by newline
    end
    B->>S: GET /api/status on port 8080
    S->>S: Check last report times
    S-->>B: JSON snapshot and recent changes
```

- **agent.py** opens a persistent socket, uses sendall and waits for an acknowledgment. It retries connection failures after two seconds.
- **server.py** uses a thread per TCP connection. A lock protects shared state while agents update it and HTTP requests read it. Network reads happen outside the lock.
- **dashboard.html** polls once per second and draws CPU history using SVG. No frontend build step is needed.
- **test_netpulse.py** checks validation, timeout, recovery, history, stream framing and concurrent clients. Run `python3 -m unittest -v`.

### Wire protocol

Each report is UTF-8 JSON followed by a newline, at most 1,024 bytes including the newline. A sample payload is shown below.

```json
{"name":"alpha","cpu":37.5,"ram":62,"real":false}
```

Names accept 1–32 ASCII letters, digits, hyphens or underscores. CPU and RAM are percentages from 0 through 100. The optional real flag identifies host readings. Valid reports receive `OK\n`. Invalid reports receive `ERROR\n` and the connection closes.

A report doubles as a heartbeat. On each report or dashboard query the collector compares a monotonic clock with the last valid report. Offline means the collector has no fresh data. The cause could be a stopped process or a connection problem. Warning means at least one metric reached 85%. Only status changes create events.

### Scope

This classroom version binds both ports to 127.0.0.1. It has no authentication or encryption. Keep it local. State lives in memory with 30 CPU samples per agent and 40 events overall. The dashboard shows eight recent events. Restarting the server clears history.

See [DEMO.md](DEMO.md) for presentation notes and GitHub setup.

## How to read the dashboard

**TCP round trip** measures the time from sending a report to receiving the server's OK. The agent uses a high-resolution clock and sends that duration in the next report as `rtt_ms`. A dash means the first measurement is pending or the agent is offline. Even in demo mode, this timing is real. It includes server processing and operating system scheduling, so it differs from an ICMP ping. Expect small values because all connections stay on your laptop.

**Export CSV** downloads up to 40 recent status changes with the local date, time, agent name and status, newest first. Download before stopping the server to keep the history. To estimate how long an agent was marked offline, subtract its Offline timestamp from the following Online timestamp. The six seconds before detection are excluded.
