from __future__ import annotations

import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from guncadmirror import lbry_network
from guncadmirror.lbry_network import (
    LbryNetwork,
    effective_flags,
    parse_value,
    peer_port_status,
    read_applied,
    read_overrides,
    resolve,
    write_applied,
)
from guncadmirror.state import JobStore

REPO_ROOT = Path(__file__).resolve().parents[1]


class FlagTests(unittest.TestCase):
    def test_defaults_reproduce_the_historical_hard_coded_flags(self) -> None:
        self.assertEqual(
            LbryNetwork().flags(),
            [
                "--use-upnp",
                "--tcp-port=4444",
                "--udp-port=4444",
                "--save-blobs",
                "--concurrent-blob-announcers=10",
                "--reflect-streams",
            ],
        )

    def test_every_setting_can_be_changed(self) -> None:
        network = LbryNetwork(
            lbry_upnp=False,
            lbry_tcp_port=5000,
            lbry_udp_port=5001,
            lbry_save_blobs=False,
            lbry_announcers=0,
            lbry_reflect_streams=False,
        )
        self.assertEqual(
            network.flags(),
            [
                "--no-use-upnp",
                "--tcp-port=5000",
                "--udp-port=5001",
                "--no-save-blobs",
                "--concurrent-blob-announcers=0",
                "--no-reflect-streams",
            ],
        )
        self.assertEqual(LbryNetwork.from_mapping(network.as_dict()), network)


class ParseTests(unittest.TestCase):
    def test_booleans(self) -> None:
        self.assertIs(parse_value("lbry_upnp", True), True)
        self.assertIs(parse_value("lbry_upnp", False), False)
        self.assertIs(parse_value("lbry_upnp", " Yes "), True)
        self.assertIs(parse_value("lbry_save_blobs", "off"), False)
        self.assertIsNone(parse_value("lbry_upnp", ""))
        self.assertIsNone(parse_value("lbry_upnp", "maybe"))

    def test_ports_and_announcers_are_bounded_integers(self) -> None:
        self.assertEqual(parse_value("lbry_tcp_port", "4444"), 4444)
        self.assertEqual(parse_value("lbry_udp_port", 65535), 65535)
        self.assertIsNone(parse_value("lbry_tcp_port", 0))
        self.assertIsNone(parse_value("lbry_tcp_port", 65536))
        self.assertIsNone(parse_value("lbry_tcp_port", "abc"))
        self.assertIsNone(parse_value("lbry_tcp_port", True))
        self.assertIsNone(parse_value("lbry_tcp_port", None))
        self.assertEqual(parse_value("lbry_announcers", "0"), 0)
        self.assertEqual(parse_value("lbry_announcers", 256), 256)
        self.assertIsNone(parse_value("lbry_announcers", -1))
        self.assertIsNone(parse_value("lbry_announcers", 257))

    def test_unknown_setting_is_rejected(self) -> None:
        self.assertIsNone(parse_value("lbry_nope", "1"))


class ResolveTests(unittest.TestCase):
    def test_saved_ui_values_win_over_the_env_layer(self) -> None:
        base = LbryNetwork(lbry_upnp=True, lbry_tcp_port=4444)
        resolved = resolve(base, {"lbry_upnp": "false", "lbry_tcp_port": "5555"})
        self.assertFalse(resolved.lbry_upnp)
        self.assertEqual(resolved.lbry_tcp_port, 5555)
        self.assertEqual(resolved.lbry_udp_port, 4444)

    def test_empty_and_invalid_overrides_fall_back_to_env(self) -> None:
        base = LbryNetwork(lbry_announcers=3)
        resolved = resolve(
            base,
            {"lbry_announcers": "", "lbry_tcp_port": "nonsense", "lbry_upnp": "?"},
        )
        self.assertEqual(resolved, base)


class OverrideStorageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_missing_database_means_no_overrides_and_is_not_created(self) -> None:
        path = self.root / "mirror-state.sqlite3"
        self.assertEqual(read_overrides(path), {})
        self.assertFalse(path.exists())

    def test_reads_only_lbry_network_overrides(self) -> None:
        store = JobStore(self.root / "mirror-state.sqlite3")
        store.set_setting("config_lbry_upnp", "false")
        store.set_setting("config_lbry_announcers", "0")
        store.set_setting("config_loop_interval", "99")
        store.set_setting("lbry_upnp", "true")
        self.assertEqual(
            read_overrides(self.root / "mirror-state.sqlite3"),
            {"lbry_upnp": "false", "lbry_announcers": "0"},
        )

    def test_unreadable_database_raises_sqlite_error(self) -> None:
        path = self.root / "mirror-state.sqlite3"
        path.write_bytes(b"this is not a database" * 100)
        with self.assertRaises(sqlite3.Error):
            read_overrides(path)


class AppliedFileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "sub" / "applied.json"

    def test_round_trip(self) -> None:
        network = LbryNetwork(lbry_upnp=False, lbry_announcers=0)
        write_applied(self.path, network)
        self.assertEqual(read_applied(self.path), network)
        self.assertEqual(
            sorted(p.name for p in self.path.parent.iterdir()), ["applied.json"]
        )

    def test_missing_corrupt_and_invalid_files_read_as_unknown(self) -> None:
        self.assertIsNone(read_applied(self.path))
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{")
        self.assertIsNone(read_applied(self.path))
        self.path.write_text("[]")
        self.assertIsNone(read_applied(self.path))
        self.path.write_text(json.dumps({"lbry_upnp": True}))
        self.assertIsNone(read_applied(self.path))

    def test_failed_replace_leaves_no_temporary_file(self) -> None:
        with patch.object(lbry_network.os, "replace", side_effect=OSError("boom")):
            with self.assertRaises(OSError):
                write_applied(self.path, LbryNetwork())
        self.assertEqual(list(self.path.parent.iterdir()), [])

    def test_failed_replace_tolerates_vanished_temporary_file(self) -> None:
        with (
            patch.object(lbry_network.os, "replace", side_effect=OSError("boom")),
            patch.object(lbry_network.os, "unlink", side_effect=FileNotFoundError),
        ):
            with self.assertRaises(OSError):
                write_applied(self.path, LbryNetwork())


class PeerPortStatusTests(unittest.TestCase):
    def status(self, **upnp: object) -> dict[str, object]:
        return {
            "upnp": {"external_ip": "203.0.113.9", "redirects": {}, **upnp},
            "dht": {"peers_in_routing_table": 42},
        }

    def test_unavailable_status_is_unknown(self) -> None:
        for status in (None, [], "down"):
            result = peer_port_status(LbryNetwork(), status)  # type: ignore[arg-type]
            self.assertEqual(result["state"], "unknown")
            self.assertEqual(result["tcp_port"], 4444)

    def test_upnp_off_is_unknown_even_with_an_external_ip(self) -> None:
        result = peer_port_status(
            LbryNetwork(lbry_upnp=False), self.status(peer_redirect_set=False)
        )
        self.assertEqual(result["state"], "unknown")
        self.assertIn("UPnP is off", result["detail"])
        self.assertEqual(result["external_ip"], "203.0.113.9")
        self.assertEqual(result["dht_peers"], 42)

    def test_upnp_mapping_active(self) -> None:
        result = peer_port_status(
            LbryNetwork(),
            self.status(peer_redirect_set=True, redirects={"TCP": 4444, "UDP": 4444}),
        )
        self.assertEqual(result["state"], "mapped")
        self.assertEqual(result["external_tcp_port"], 4444)
        self.assertIn("not an external reachability test", result["detail"])

    def test_upnp_on_without_mapping(self) -> None:
        result = peer_port_status(LbryNetwork(), self.status(peer_redirect_set=False))
        self.assertEqual(result["state"], "unmapped")

    def test_upnp_on_but_state_not_reported_is_unknown(self) -> None:
        for status in ({}, {"upnp": "x"}, {"upnp": {"peer_redirect_set": "yes"}}):
            result = peer_port_status(LbryNetwork(), status)
            self.assertEqual(result["state"], "unknown")
            self.assertEqual(result["detail"], "lbrynet did not report UPnP state.")
            self.assertIsNone(result["external_ip"])
            self.assertIsNone(result["dht_peers"])


class CommandLineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.applied = self.root / "applied.json"
        self.env = {
            "MIRROR_DATA_DIR": str(self.root),
            "GUNCAD_LBRY_APPLIED_FILE": str(self.applied),
        }

    def run_main(self, args: list[str], env: dict[str, str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = lbry_network.main(args, env)
        return code, out.getvalue(), err.getvalue()

    def test_defaults_print_historical_flags_and_record_them(self) -> None:
        code, out, _err = self.run_main(["flags"], self.env)
        self.assertEqual(code, 0)
        self.assertEqual(out.split(), LbryNetwork().flags())
        self.assertEqual(read_applied(self.applied), LbryNetwork())

    def test_env_then_saved_ui_values(self) -> None:
        env = {
            **self.env,
            "MIRROR_LBRY_UPNP": "false",
            "MIRROR_LBRY_ANNOUNCERS": "3",
            "MIRROR_LBRY_TCP_PORT": "6000",
        }
        code, out, _err = self.run_main(["flags"], env)
        self.assertEqual(code, 0)
        self.assertIn("--no-use-upnp", out.split())
        self.assertIn("--tcp-port=6000", out.split())
        self.assertIn("--concurrent-blob-announcers=3", out.split())

        store = JobStore(self.root / "mirror-state.sqlite3")
        store.set_setting("config_lbry_upnp", "true")
        store.set_setting("config_lbry_announcers", "0")
        store.set_setting("config_lbry_tcp_port", "bogus")
        code, out, _err = self.run_main(["flags"], env)
        self.assertEqual(code, 0)
        self.assertIn("--use-upnp", out.split())
        self.assertIn("--concurrent-blob-announcers=0", out.split())
        self.assertIn("--tcp-port=6000", out.split())

    def test_invalid_env_fails_without_flags(self) -> None:
        code, out, err = self.run_main(
            ["flags"], {**self.env, "MIRROR_LBRY_TCP_PORT": "x"}
        )
        self.assertEqual(code, 1)
        self.assertEqual(out, "")
        self.assertIn("MIRROR_LBRY_TCP_PORT", err)

    def test_unreadable_saved_values_warn_and_use_env(self) -> None:
        (self.root / "mirror-state.sqlite3").write_bytes(b"junk" * 1000)
        code, out, err = self.run_main(["flags"], self.env)
        self.assertEqual(code, 0)
        self.assertEqual(out.split(), LbryNetwork().flags())
        self.assertIn("could not read saved web UI values", err)

    def test_applied_file_failure_is_only_a_warning(self) -> None:
        with patch.object(lbry_network, "write_applied", side_effect=OSError("ro")):
            code, out, err = self.run_main(["flags"], self.env)
        self.assertEqual(code, 0)
        self.assertEqual(out.split(), LbryNetwork().flags())
        self.assertIn("cannot record applied values", err)

    def test_usage_error(self) -> None:
        code, _out, err = self.run_main(["bogus"], self.env)
        self.assertEqual(code, 2)
        self.assertIn("usage", err)

    def test_main_reads_process_arguments_and_environment(self) -> None:
        with (
            patch.object(sys, "argv", ["prog", "flags"]),
            patch.dict(os.environ, self.env),
        ):
            for name in [n for n in os.environ if n.startswith("MIRROR_LBRY_")]:
                del os.environ[name]
            out = io.StringIO()
            with redirect_stdout(out), redirect_stderr(io.StringIO()):
                self.assertEqual(lbry_network.main(), 0)
        self.assertEqual(out.getvalue().split(), LbryNetwork().flags())

    def test_effective_flags_helper(self) -> None:
        network, warnings = effective_flags({**self.env, "MIRROR_LBRY_SAVE_BLOBS": "no"})
        self.assertFalse(network.lbry_save_blobs)
        self.assertEqual(warnings, [])

    def test_start_script_invocation_works_as_a_module(self) -> None:
        # start.sh runs exactly: python3 -m guncadmirror.lbry_network flags
        result = subprocess.run(
            [sys.executable, "-m", "guncadmirror.lbry_network", "flags"],
            cwd=REPO_ROOT,
            env={
                **{k: v for k, v in os.environ.items() if not k.startswith("MIRROR_")},
                **self.env,
                "MIRROR_LBRY_UPNP": "0",
            },
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.split()[0], "--no-use-upnp")


if __name__ == "__main__":
    unittest.main()
