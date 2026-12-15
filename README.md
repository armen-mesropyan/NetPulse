# NetPulse

NetPulse is a local network monitor built with Python sockets. It shows how multiple clients share a server, how long each report takes to acknowledge, and how the server detects a client that stops responding.

## Run the demo

Use Python 3.10 or later and a modern browser. The demo uses only the Python standard library.

```sh
git clone https://github.com/armen-mesropyan/NetPulse.git
cd NetPulse
python3 server.py --demo
```

Open [the dashboard](http://127.0.0.1:8080). If you already have the project, run just the last command from the project folder. On Windows, you can substitute `py` for `python3`. Press Ctrl+C to stop the server.

Three agents open separate TCP connections on your computer. CPU and RAM readings are simulated. The connections and response times are real.

| Agent | What to watch during the 30-second cycle |
| --- | --- |
| `api-01` | Keeps reporting throughout the cycle. |
| `db-02` | Reports high CPU from about 4 to 14 seconds. Its status changes to Warning while reports continue arriving. |
| `worker-03` | Pauses at about 10 seconds. Watch the last report age increase until the agent goes Offline. It reconnects around 23 seconds. |

## Read the dashboard

- **Online** means a report arrived within the last six seconds and both CPU and RAM are below 85%.
- **Warning** means CPU or RAM reached 85% while the agent is still reporting.
- **Offline** means six seconds have passed without a valid report. The server cannot tell whether the process stopped or the connection failed.
- **TCP round trip** measures the time from sending a report to receiving the server's acknowledgment, including server processing. The agent sends this measurement with its next report. A dash appears before the first result or while the agent is offline.

The CPU chart holds 30 samples per agent. **Recent changes** shows the latest eight status changes. [Export CSV](http://127.0.0.1:8080/events.csv) downloads up to 40 events, newest first. Export before stopping the server because history is stored in memory.

## Run agents independently

Stop the demo and run each command in a separate terminal from the project directory.

| Terminal | Command |
| --- | --- |
| Server | `python3 server.py` |
| First agent | `python3 agent.py alpha` |
| Second agent | `python3 agent.py beta` |

Stop `alpha` with Ctrl+C and watch `beta` continue reporting. After six seconds, restart `alpha` with the same command to see it recover. Give each concurrent agent a unique name.

### Monitor your computer

With the server running, use a separate terminal to install the optional dependency and start a real agent.

```sh
python3 -m pip install "psutil>=5.9"
python3 agent.py laptop --real
```

The agent reads system-wide CPU and RAM usage. Multiple real agents on the same computer measure the same host.

## How communication works

```mermaid
sequenceDiagram
    participant A as Agent
    participant S as Server
    participant B as Browser
    A->>S: Open TCP connection on port 9100
    loop About once per second
        A->>S: Send one JSON line
        S->>S: Validate and update agent state
        S-->>A: Acknowledge with OK
        A->>A: Save elapsed time for next report
    end
    B->>S: GET /api/status on port 8080
    S-->>B: Return agent metrics and events
```

TCP delivers a byte stream. A single read can contain part of a report or several reports together. NetPulse uses a newline to mark the end of each UTF-8 JSON message. The limit is 1,024 bytes including the newline.

```json
{"name":"alpha","cpu":37.5,"ram":62,"real":false,"rtt_ms":0.355}
```

Valid reports receive `OK\n`. The server responds to malformed reports with `ERROR\n` and closes the connection. Every valid report doubles as a heartbeat.

| File | Role |
| --- | --- |
| [server.py](server.py) | Handles each TCP connection in a separate thread, protects shared state with a lock and serves the HTTP dashboard. |
| [agent.py](agent.py) | Sends reports, measures acknowledgment time and retries connection failures after two seconds. |
| [dashboard.html](dashboard.html) | Polls the [status endpoint](http://127.0.0.1:8080/api/status) about once per second and draws CPU charts. |
| [test_netpulse.py](test_netpulse.py) | Tests message validation, framing, concurrency, timeouts, recovery, history, timing and CSV output. |

Both services bind to `127.0.0.1`. This course project has no authentication or encryption. Keep it on the local machine.

## Run the tests

```sh
python3 -m unittest -v
```

The tests start their own temporary TCP servers. No running demo or third-party packages are required.
