import json
import socket
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from server import Collector, AgentHandler, Monitor, decode


class MonitorTests(unittest.TestCase):
    def test_bad_frames(self):
        for line in [b'{}\n', b'x'*1025, b'xyz\n',
                     b'{"name":"<script>","cpu":1,"ram":2}\n',
                     b'{"name":"a","cpu":-1,"ram":1}\n',
                     b'{"name":"a","cpu":true,"ram":0}\n',
                     b'{"name":"a","cpu":1,"ram":101}\n']:
            with self.assertRaises((ValueError, KeyError)):
                decode(line)

    @patch("server.time.monotonic")
    def test_timeout_and_recovery(self, clock):
        monitor = Monitor()
        clock.return_value = 10
        monitor.record("a", 12, 10)
        clock.return_value = 15
        self.assertEqual(monitor.snapshot()["nodes"][0]["status"], "Online")
        clock.return_value = 16
        self.assertEqual(monitor.snapshot()["nodes"][0]["status"], "Offline")
        monitor.snapshot()
        monitor.record("a", 10, 20)
        self.assertEqual([e["status"] for e in monitor.snapshot()["events"]],
                         ["Online", "Offline", "Online"])

    def test_warning_and_history_limit(self):
        monitor = Monitor()
        for i in range(35):
            monitor.record("a", i, 85)
        data = monitor.snapshot()
        self.assertEqual(data["nodes"][0]["history"], list(range(5, 35)))
        self.assertEqual(len(data["events"]), 1)
        self.assertEqual(data["events"][0]["status"], "Warning")


class SocketTests(unittest.TestCase):
    def setUp(self):
        self.server = Collector(("127.0.0.1", 0), AgentHandler)
        self.server.monitor = Monitor()
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def connect(self):
        return socket.create_connection(self.server.server_address, timeout=3)

    def test_split_and_combined_frames(self):
        line = b'{"name":"node","cpu":20,"ram":30}\n'
        with self.connect() as client, client.makefile("rb") as reader:
            client.sendall(line[:8])
            client.sendall(line[8:] + line)
            self.assertEqual(reader.read(6), b"OK\nOK\n")
            client.sendall(b"bad\n")
            self.assertEqual(reader.readline(), b"ERROR\n")

    def test_concurrent_clients(self):
        def send(i):
            with self.connect() as client, client.makefile("rb") as reader:
                data = dict(name=f"node-{i}", cpu=10, ram=60)
                client.sendall(json.dumps(data).encode() + b"\n")
                self.assertEqual(reader.readline(), b"OK\n")
        with ThreadPoolExecutor(max_workers=5) as pool:
            list(pool.map(send, range(5)))
        self.assertEqual(len(self.server.monitor.snapshot()["nodes"]), 5)


class ReportingTests(unittest.TestCase):
    def test_timing(self):
        monitor = Monitor()
        frame = b'{"name":"demo","cpu":5,"ram":6,"rtt_ms":0.175}\n'
        monitor.record(*decode(frame))
        self.assertEqual(monitor.snapshot()["nodes"][0]["rtt_ms"], 0.175)
        with self.assertRaises(ValueError):
            decode(frame.replace(b"0.175", b"-2"))

    def test_csv(self):
        from server import export_events
        monitor = Monitor()
        monitor.record("demo", 5, 6)
        monitor.record("demo", 95, 6)
        rows = export_events(monitor.snapshot()["events"]).decode().splitlines()
        self.assertEqual(len(rows), 3)
        self.assertTrue(rows[1].endswith(",demo,Warning"))
