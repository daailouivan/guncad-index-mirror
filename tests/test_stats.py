from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from guncadmirror.lbry_network import LbryNetwork, write_applied
from guncadmirror.models import AcquisitionTransport
from guncadmirror.progress import ActivityPhase, ActivityUpdate
from guncadmirror.settings import Settings
from guncadmirror.state import JobStore
from guncadmirror.stats import StatsCollector, directory_size
from guncadmirror.tracker_policy import TrackerPolicyStatus

from .helpers import make_release


class StatsCollectorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.settings = Settings(
            endpoint="https://index.example/api/v2/releases/",
            data_dir=self.root,
            enable_webui=True,
        )
        self.store = JobStore(self.settings.state_path)

    @patch("guncadmirror.stats.psutil.disk_usage", return_value="disk")
    @patch("guncadmirror.stats.psutil.net_io_counters", return_value="net")
    @patch("guncadmirror.stats.psutil.virtual_memory")
    @patch("guncadmirror.stats.psutil.cpu_percent", return_value=12.5)
    def test_collects_state_jobs_system_values_and_events(
        self,
        cpu: Mock,
        memory: Mock,
        network: Mock,
        disk: Mock,
    ) -> None:
        memory.return_value.percent = 42.0
        collector = StatsCollector(self.settings, self.store)
        collector.set_state("Working")
        with self.assertLogs("guncad-mirror", level="INFO"):
            collector.log("hello", stdout=True)
        collector.collect()
        collector.collect_disk()
        snapshot = collector.snapshot()

        self.assertEqual(snapshot["mirror_state"], "Working")
        self.assertEqual(snapshot["psutil_cpu"], 12.5)
        self.assertEqual(snapshot["psutil_mem"], 42.0)
        self.assertEqual(snapshot["psutil_net"], "net")
        self.assertEqual(snapshot["psutil_disk"], "disk")
        self.assertEqual(snapshot["known_jobs"], 0)
        self.assertEqual(snapshot["mirror_api_max_pages"], 1000)
        self.assertIsNone(snapshot["mirror_max_releases_per_run"])
        self.assertEqual(snapshot["mirror_lbry_url"], "http://127.0.0.1:5279")
        self.assertEqual(snapshot["mirror_lbry_concurrency"], 4)
        self.assertEqual(snapshot["mirror_odysee_concurrency"], 2)
        self.assertEqual(snapshot["mirror_printables_concurrency"], 2)
        self.assertEqual(snapshot["mirror_github_concurrency"], 2)
        self.assertEqual(snapshot["mirror_http_concurrency"], 2)
        self.assertEqual(snapshot["mirror_torrent_concurrency"], 2)
        self.assertEqual(snapshot["mirror_torrent_intake_category"], "guncad-intake")
        self.assertEqual(snapshot["mirror_torrent_intake_tag"], "guncad-intake")
        self.assertEqual(snapshot["mirror_torrent_download_timeout"], 3600)
        self.assertEqual(snapshot["mirror_finalize_concurrency"], 2)
        self.assertFalse(snapshot["mirror_qbittorrent_enabled"])
        self.assertEqual(snapshot["mirror_qbittorrent_url"], "http://qbittorrent:8080")
        self.assertEqual(snapshot["mirror_qbittorrent_data_dir"], "/downloads")
        self.assertEqual(snapshot["mirror_qbittorrent_ready_timeout"], 120)
        self.assertEqual(snapshot["mirror_qbittorrent_recheck_interval"], 300)
        self.assertEqual(snapshot["mirror_tracker_policy_url"], "")
        self.assertEqual(snapshot["mirror_tracker_policy_timeout"], 15)
        self.assertEqual(snapshot["tracker_policy"]["source"], "disabled")
        self.assertFalse(snapshot["mirror_publish_enabled"])
        self.assertEqual(snapshot["mirror_publish_url"], "")
        self.assertEqual(snapshot["mirror_publish_concurrency"], 2)
        self.assertEqual(snapshot["mirror_publish_timeout"], 60)
        self.assertEqual(snapshot["publication_counts"], {})
        self.assertEqual(snapshot["seeding_counts"], {})
        self.assertIn("lbry", snapshot["platform_breakdown"])
        self.assertIn("printables", snapshot["platform_breakdown"])
        self.assertEqual(snapshot["platform_totals"]["total"], 0)
        self.assertEqual(snapshot["source_file_counts"]["lbry"], 0)
        self.assertEqual(snapshot["source_staged_counts"]["lbry"], 0)
        self.assertEqual(snapshot["mirror_blacklisted_handles"], ())
        self.assertEqual(snapshot["mirror_cycle_error_interval"], 60)
        self.assertEqual(snapshot["mirror_releases_dir"], str(self.root / "releases"))
        self.assertEqual(snapshot["mirror_outbox_dir"], str(self.root / "outbox"))
        self.assertIn("hello", snapshot["extralog"][0])
        cpu.assert_called_once_with(interval=None)
        disk.assert_called_once_with(self.root)

        collector.update_tracker_policy(
            TrackerPolicyStatus(
                enabled=True,
                endpoint="https://index.example/tracker-policy/",
                source="cache",
                removals_authoritative=True,
                desired_trackers=("udp://tracker.example:80/announce",),
                enabled_index_trackers=1,
                blacklisted_trackers=2,
                etag='"v1"',
                cached_at=1,
                last_checked_at=2,
                last_success_at=2,
                error_code="network_error",
                error="offline",
            )
        )
        policy = collector.snapshot()["tracker_policy"]
        self.assertEqual(policy["source"], "cache")
        self.assertTrue(policy["removals_authoritative"])
        self.assertEqual(
            policy["desired_trackers"],
            ("udp://tracker.example:80/announce",),
        )
        self.assertEqual(policy["error_code"], "network_error")

    @patch("guncadmirror.stats.psutil.disk_usage", return_value=Mock())
    @patch("guncadmirror.stats.psutil.net_io_counters", return_value=Mock())
    @patch(
        "guncadmirror.stats.psutil.virtual_memory",
        return_value=Mock(percent=0),
    )
    @patch("guncadmirror.stats.psutil.cpu_percent", return_value=0)
    def test_start_and_stop_manage_daemon_collectors(
        self, _cpu: Mock, _memory: Mock, _network: Mock, _disk: Mock
    ) -> None:
        collector = StatsCollector(
            self.settings, self.store, cheap_interval=60, disk_interval=60
        )
        collector.start()
        self.assertEqual(
            [thread.name for thread in collector._threads],
            [
                "mirror-stats",
                "mirror-disk-stats",
            ],
        )
        self.assertTrue(all(thread.daemon for thread in collector._threads))
        collector.stop()
        self.assertTrue(collector._stop.is_set())

    def test_collector_loop_logs_and_survives_probe_failure(self) -> None:
        collector = StatsCollector(self.settings, self.store)
        collector._stop.wait = Mock(side_effect=[False, True])
        target = Mock(side_effect=RuntimeError("probe failed"))
        with self.assertLogs("guncad-mirror.stats", level="ERROR") as logs:
            collector._run_collector(target, 1)
        self.assertIn("Statistics collection failed", logs.output[0])
        target.assert_called_once_with()

    def test_activity_snapshot_reports_identity_rate_and_phase_changes(self) -> None:
        ticks = iter([10.0, 11.0, 13.0, 14.0])
        collector = StatsCollector(
            self.settings,
            self.store,
            monotonic=lambda: next(ticks),
        )
        release = make_release(b"x" * 1124)
        collector.update_activity(
            ActivityUpdate(
                release,
                ActivityPhase.ODYSEE,
                AcquisitionTransport.ODYSEE_CDN,
                total_bytes=1124,
            )
        )
        collector.update_activity(
            ActivityUpdate(
                release,
                ActivityPhase.ODYSEE,
                AcquisitionTransport.ODYSEE_CDN,
                completed_bytes=100,
                total_bytes=1124,
            )
        )
        collector.update_activity(
            ActivityUpdate(
                release,
                ActivityPhase.ODYSEE,
                AcquisitionTransport.ODYSEE_CDN,
                completed_bytes=1124,
                total_bytes=1124,
            )
        )
        activity = collector.snapshot()["activity"]
        self.assertEqual(activity["release_name"], release.name)
        self.assertEqual(activity["release_id"], release.id)
        self.assertEqual(activity["sd_hash"], release.sd_hash)
        self.assertEqual(activity["transport"], "odysee-cdn")
        self.assertEqual(activity["completed_bytes"], 1124)
        self.assertEqual(activity["bytes_per_second"], 512)

        collector.update_activity(
            ActivityUpdate(
                release,
                ActivityPhase.LBRY,
                AcquisitionTransport.LBRY,
                total_bytes=1124,
                blobs_remaining=3,
            )
        )
        activity = collector.snapshot()["activity"]
        self.assertEqual(activity["phase"], "Acquiring from LBRY")
        self.assertEqual(activity["blobs_remaining"], 3)
        self.assertIsNone(activity["bytes_per_second"])

        collector.clear_activity()
        self.assertIsNone(collector.snapshot()["activity"])

    def test_tracks_and_clears_multiple_release_activities_independently(self) -> None:
        collector = StatsCollector(self.settings, self.store, monotonic=lambda: 1)
        first = make_release(b"one")
        second = make_release(
            b"two",
            release_id="c" * 40,
            sd_hash="d" * 96,
        )

        collector.update_activity(ActivityUpdate(first, ActivityPhase.LBRY))
        collector.update_activity(ActivityUpdate(second, ActivityPhase.ODYSEE))
        snapshot = collector.snapshot()
        self.assertEqual(
            [activity["release_id"] for activity in snapshot["activities"]],
            [first.id, second.id],
        )

        collector.clear_activity(first)
        snapshot = collector.snapshot()
        self.assertEqual(len(snapshot["activities"]), 1)
        self.assertEqual(snapshot["activity"]["release_id"], second.id)

        collector.clear_activity(second)
        self.assertEqual(collector.snapshot()["activities"], [])

    def test_directory_size_ignores_files_that_disappear(self) -> None:
        (self.root / "one").write_bytes(b"123")
        (self.root / "two").write_bytes(b"4567")
        self.assertGreaterEqual(directory_size(self.root), 7)

        real_stat = Path.stat

        def flaky_stat(path: Path, *args: object, **kwargs: object) -> os.stat_result:
            if path.name == "two":
                raise FileNotFoundError(path)
            return real_stat(path, *args, **kwargs)

        with patch(
            "guncadmirror.stats.Path.stat", autospec=True, side_effect=flaky_stat
        ):
            self.assertGreaterEqual(directory_size(self.root), 3)

    def test_collects_platform_breakdown_and_source_file_counts(self) -> None:
        collector = StatsCollector(self.settings, self.store)
        release = make_release()
        self.store.register(release)
        collector.collect()
        snapshot = collector.snapshot()
        self.assertEqual(snapshot["source_file_counts"]["lbry"], 1)
        self.assertEqual(snapshot["source_staged_counts"]["lbry"], 0)
        self.assertEqual(snapshot["platform_breakdown"]["lbry"]["total"], 1)
        self.assertEqual(snapshot["platform_totals"]["total"], 1)

    def test_feature_flags_and_toggles(self) -> None:
        collector = StatsCollector(self.settings, self.store)
        # Defaults match settings
        self.assertFalse(collector.is_feature_enabled("catalog_details"))
        self.assertFalse(collector.is_feature_enabled("archive_inspector"))

        snapshot = collector.snapshot()
        self.assertIn("features", snapshot)
        self.assertFalse(snapshot["features"]["catalog_details"])
        self.assertFalse(snapshot["features"]["archive_inspector"])
        self.assertFalse(snapshot["mirror_enable_catalog_details"])
        self.assertFalse(snapshot["mirror_enable_archive_inspector"])

        # Enable via store
        collector.set_feature_enabled("catalog_details", True)
        self.assertTrue(collector.is_feature_enabled("catalog_details"))
        self.assertFalse(collector.is_feature_enabled("archive_inspector"))

        collector.collect()
        snapshot2 = collector.snapshot()
        self.assertTrue(snapshot2["features"]["catalog_details"])
        self.assertTrue(snapshot2["mirror_enable_catalog_details"])

        # Disable via store
        collector.set_feature_enabled("catalog_details", False)
        self.assertFalse(collector.is_feature_enabled("catalog_details"))

        # Fallback to settings when store key is empty
        collector.store.set_setting("feature_catalog_details", "")
        self.assertFalse(collector.is_feature_enabled("catalog_details"))
        collector.settings = Settings(
            endpoint="https://index.example/api/v2/releases/",
            data_dir=self.root,
            enable_catalog_details=True,
        )
        self.assertTrue(collector.is_feature_enabled("catalog_details"))

    def test_setting_overrides_and_effective_settings(self) -> None:
        collector = StatsCollector(self.settings, self.store)
        self.assertEqual(collector.get_setting_override("loop_interval"), "")
        self.assertEqual(
            collector.get_effective_setting("loop_interval", float),
            self.settings.loop_interval,
        )

        collector.set_setting_override("loop_interval", "7200")
        self.assertEqual(collector.get_setting_override("loop_interval"), "7200")
        self.assertEqual(collector.get_effective_setting("loop_interval", float), 7200.0)

        collector.set_setting_override("api_max_pages", "50")
        self.assertEqual(collector.get_effective_setting("api_max_pages", int), 50)

        # Invalid value falls back to settings default
        collector.set_setting_override("loop_interval", "not-a-number")
        self.assertEqual(
            collector.get_effective_setting("loop_interval", float),
            self.settings.loop_interval,
        )

        # Boolean override
        collector.set_setting_override("enable_webui", "true")
        self.assertTrue(collector.get_effective_setting("enable_webui", bool))
        collector.set_setting_override("enable_webui", "false")
        self.assertFalse(collector.get_effective_setting("enable_webui", bool))

        # String override
        collector.set_setting_override("endpoint", "https://custom.example/api")
        self.assertEqual(
            collector.get_effective_setting("endpoint", str),
            "https://custom.example/api",
        )

        # Collect includes overrides
        collector.set_setting_override("loop_interval", "3600")
        collector.collect()
        snapshot = collector.snapshot()
        self.assertEqual(snapshot["mirror_loop_interval"], 3600.0)
        self.assertTrue(snapshot["config_overrides"]["loop_interval"])

    def test_lbry_network_overrides_validate_and_clear(self) -> None:
        collector = StatsCollector(self.settings, self.store)
        self.assertEqual(collector.lbry_network_effective().as_dict(), {
            "lbry_upnp": True,
            "lbry_tcp_port": 4444,
            "lbry_udp_port": 4444,
            "lbry_save_blobs": True,
            "lbry_announcers": 10,
            "lbry_reflect_streams": True,
        })

        applied = collector.update_lbry_network(
            {
                "lbry_upnp": False,
                "lbry_tcp_port": "5000",
                "lbry_announcers": 0,
                "lbry_save_blobs": "true",
                "ignored": 1,
            }
        )
        self.assertEqual(
            applied,
            {
                "lbry_upnp": False,
                "lbry_tcp_port": 5000,
                "lbry_announcers": 0,
                "lbry_save_blobs": True,
            },
        )
        self.assertEqual(collector.get_setting_override("lbry_upnp"), "false")
        effective = collector.lbry_network_effective()
        self.assertFalse(effective.lbry_upnp)
        self.assertEqual(effective.lbry_tcp_port, 5000)
        self.assertEqual(effective.lbry_announcers, 0)

        # UI values beat the env/Settings layer; clearing restores it.
        collector.update_lbry_network({"lbry_upnp": None, "lbry_tcp_port": "  "})
        self.assertEqual(collector.get_setting_override("lbry_upnp"), "")
        effective = collector.lbry_network_effective()
        self.assertTrue(effective.lbry_upnp)
        self.assertEqual(effective.lbry_tcp_port, 4444)

    def test_invalid_lbry_network_update_saves_nothing(self) -> None:
        collector = StatsCollector(self.settings, self.store)
        with self.assertRaisesRegex(ValueError, "lbry_tcp_port"):
            collector.update_lbry_network({"lbry_upnp": False, "lbry_tcp_port": 0})
        self.assertEqual(collector.get_setting_override("lbry_upnp"), "")
        with self.assertRaisesRegex(ValueError, "lbry_save_blobs"):
            collector.update_lbry_network({"lbry_save_blobs": "perhaps"})

    def test_lbry_network_view_reports_restart_and_peer_port(self) -> None:
        collector = StatsCollector(self.settings, self.store)
        applied_path = self.root / "applied.json"
        with patch.dict(os.environ, {"GUNCAD_LBRY_APPLIED_FILE": str(applied_path)}):
            view = collector.lbry_network_view()
            self.assertIsNone(view["applied"])
            self.assertFalse(view["restart_required"])
            self.assertEqual(view["peer_port"]["state"], "unknown")
            self.assertEqual(view["env"]["lbry_announcers"], 10)

            write_applied(applied_path, LbryNetwork())
            self.assertFalse(collector.lbry_network_view()["restart_required"])

            collector.update_lbry_network({"lbry_upnp": False})
            view = collector.lbry_network_view()
            self.assertTrue(view["restart_required"])
            self.assertTrue(view["overrides"]["lbry_upnp"])
            self.assertFalse(view["config"]["lbry_upnp"])
            self.assertTrue(view["applied"]["lbry_upnp"])

            # Peer-port status describes what lbrynet is actually running with.
            collector.lbry_status_provider = lambda: {
                "upnp": {"peer_redirect_set": True, "redirects": {"TCP": 4444}}
            }
            collector.collect_lbry_status()
            self.assertEqual(collector.lbry_network_view()["peer_port"]["state"], "mapped")

    def test_collect_lbry_status_tolerates_failure_and_missing_provider(self) -> None:
        collector = StatsCollector(self.settings, self.store)
        collector.collect_lbry_status()
        self.assertIsNone(collector._lbry_status)
        collector.lbry_status_provider = Mock(side_effect=RuntimeError("down"))
        collector._lbry_status = {"stale": True}
        collector.collect_lbry_status()
        self.assertIsNone(collector._lbry_status)

    @patch("guncadmirror.stats.psutil.disk_usage", return_value="disk")
    @patch("guncadmirror.stats.psutil.net_io_counters", return_value="net")
    @patch("guncadmirror.stats.psutil.virtual_memory")
    @patch("guncadmirror.stats.psutil.cpu_percent", return_value=0)
    def test_start_adds_lbry_status_collector_only_with_a_provider(
        self, _cpu: Mock, _memory: Mock, _network: Mock, _disk: Mock
    ) -> None:
        collector = StatsCollector(
            self.settings, self.store, cheap_interval=60, disk_interval=60
        )
        collector.lbry_status_provider = Mock(return_value=None)
        collector.lbry_status_interval = 60
        collector.start()
        self.assertIn("mirror-lbry-status", [t.name for t in collector._threads])
        collector.stop()


if __name__ == "__main__":
    unittest.main()
