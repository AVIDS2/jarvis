import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import launch


class DirectRelay(unittest.TestCase):
    host = "admin@203.0.113.8"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        state = Path(tmp.name)
        (state / "vps.token").write_bytes(b"test-secret")
        swap = patch.object(launch, "STATE", state)
        swap.start()
        self.addCleanup(swap.stop)

    @patch("launch.sp.run")
    def test_source_order_and_exclusions(self, run):
        run.return_value.stdout = json.dumps([
            {"Source": address, "Cost": cost} for address, cost in [
                ("198.18.0.1", 1), ("127.0.0.1", 2), ("169.254.1.2", 3),
                ("10.0.0.3", 50), ("10.0.0.2", 10), ("10.0.0.2", 12)]])
        self.assertEqual(launch.physical_sources(self.host), ["10.0.0.2", "10.0.0.3"])
        self.assertEqual(run.call_args.args[0][-1], "203.0.113.8")
        run.return_value.stdout = "[]"
        self.assertEqual(launch.physical_sources(self.host), [])

    @patch("launch.sp.Popen")
    def test_tunnel_and_witness_ports_match(self, popen):
        popen.return_value.stdin = io.BytesIO()
        launch.spawn_vps(self.host, "10.0.0.8", io.BytesIO())
        cmd = popen.call_args.args[0]
        self.assertEqual(cmd[cmd.index("-b") + 1], "10.0.0.8")
        for option in ("ProxyCommand=none", "ProxyJump=none", "StrictHostKeyChecking=yes",
                       "ControlPath=none", "BatchMode=yes", "ExitOnForwardFailure=yes"):
            self.assertIn(option, cmd)
        forward = cmd[cmd.index("-R") + 1]
        self.assertRegex(forward, r"^127\.0\.0\.1:\d+:127\.0\.0\.1:19443$")
        port = int(forward.split(":")[1])
        self.assertGreaterEqual(port, 49152)
        self.assertIn(f"vps --port {port} ", cmd[-1])
        self.assertNotIn("test-secret", " ".join(cmd))

    @patch("launch.spawn_vps")
    @patch("launch.install_vps")
    @patch("launch.physical_sources")
    def test_offline_install_failure_and_network_change(self, routes, install, spawn):
        stop = launch.threading.Event()
        delays = []
        stop.wait = delays.append
        routes.side_effect = [[], ["10.0.0.1"], ["10.0.0.1"], ["192.168.1.8"]]
        install.side_effect = [launch.sp.TimeoutExpired("ssh", 25), None]
        def connect(host, source, log):
            if source == "192.168.1.8":
                stop.set()
            proc = Mock(returncode=255)
            proc.poll.return_value = 255
            return proc
        spawn.side_effect = connect
        launch.maintain_vps(self.host, stop)
        self.assertEqual(delays, [2, 4, 8])
        self.assertEqual(install.call_count, 2)
        self.assertEqual([call.args[1] for call in spawn.call_args_list],
                         ["10.0.0.1", "192.168.1.8"])

    @patch("launch.socket.socket")
    @patch("launch.spawn_vps")
    @patch("launch.install_vps")
    @patch("launch.physical_sources", return_value=["10.0.0.8", "10.0.0.9"])
    def test_lost_address_closes_only_owned_tunnel_then_rotates(self, routes, install, spawn, sock):
        stop = launch.threading.Event()
        stop.wait = Mock(return_value=False)
        sock.return_value.__enter__.return_value.bind.side_effect = OSError("address gone")
        old = Mock()
        old.poll.return_value = None
        def connect(host, source, log):
            if source == "10.0.0.8":
                return old
            stop.set()
            raise ConnectionError()
        spawn.side_effect = connect
        launch.maintain_vps(self.host, stop)
        old.kill.assert_called_once()
        old.wait.assert_called_once()
        self.assertEqual(spawn.call_args.args[1], "10.0.0.9")
        self.assertEqual(routes.call_count, 2)
