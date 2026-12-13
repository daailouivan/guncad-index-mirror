from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock, patch

from guncadmirror.lbry_network import LbryNetwork, write_applied
from guncadmirror.models import JobState, PublicationState, Release, TorrentArtifact
from guncadmirror.settings import Settings
from guncadmirror.state import JobStore
from guncadmirror.webui import create_app, start

from .helpers import release_payload


class WebUiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name) / "data"
        self.settings = Settings(
            endpoint="https://index.example/api/v2/releases/",
            data_dir=self.root,
        )
        self.store = JobStore(self.settings.state_path)
        disk = SimpleNamespace(percent=25, free=10 * 1024**3)
        network = SimpleNamespace(
            bytes_sent=1,
            bytes_recv=2,
            errout=0,
            errin=0,
            dropout=0,
            dropin=0,
        )
        self.collector = Mock()
        self.collector.settings = self.settings
        self.collector.store = self.store
        self.collector.events = []

        def fake_is_feature_enabled(name: str) -> bool:
            stored = self.store.get_setting(f"feature_{name}")
            if stored:
                return stored.strip().lower() in {
                    "1",
                    "true",
                    "t",
                    "yes",
                    "on",
                    "enabled",
                }
            return bool(getattr(self.settings, f"enable_{name}", False))

        def fake_set_feature_enabled(name: str, val: bool) -> None:
            self.store.set_setting(f"feature_{name}", "true" if val else "false")
            if (
                isinstance(self.collector.snapshot.return_value, dict)
                and "features" in self.collector.snapshot.return_value
            ):
                self.collector.snapshot.return_value["features"][name] = val
                self.collector.snapshot.return_value[f"mirror_enable_{name}"] = val

        self.collector.is_feature_enabled.side_effect = fake_is_feature_enabled
        self.collector.set_feature_enabled.side_effect = fake_set_feature_enabled

        def fake_get_setting_override(name: str) -> str:
            return self.store.get_setting(f"config_{name}")

        def fake_set_setting_override(name: str, val: str) -> None:
            self.store.set_setting(f"config_{name}", val)

        def fake_get_effective_setting(name: str, typ: type = int) -> Any:
            override = self.store.get_setting(f"config_{name}")
            if override != "":
                try:
                    if typ is int:
                        return int(override)
                    elif typ is float:
                        return float(override)
                    elif typ is bool:
                        return override.strip().lower() in {
                            "1",
                            "true",
                            "t",
                            "yes",
                            "on",
                            "enabled",
                        }
                    return override
                except (ValueError, TypeError):
                    pass
            return getattr(self.settings, name)

        self.collector.get_setting_override.side_effect = fake_get_setting_override
        self.collector.set_setting_override.side_effect = fake_set_setting_override
        self.collector.get_effective_setting.side_effect = fake_get_effective_setting

        self.collector.snapshot.return_value = {
            "version": "test-ref",
            "mirror_state": "Sleeping",
            "mirror_api_endpoint": "https://index.example/api/v2/releases/",
            "mirror_api_max_pages": 2,
            "mirror_max_releases_per_run": None,
            "mirror_lbry_url": "http://127.0.0.1:5279",
            "mirror_lbry_concurrency": 4,
            "mirror_odysee_concurrency": 2,
            "mirror_printables_concurrency": 2,
            "mirror_github_concurrency": 2,
            "mirror_http_concurrency": 2,
            "mirror_torrent_concurrency": 2,
            "mirror_torrent_intake_category": "guncad-intake",
            "mirror_torrent_intake_tag": "guncad-intake",
            "mirror_torrent_download_timeout": 3600,
            "mirror_finalize_concurrency": 2,
            "mirror_qbittorrent_enabled": True,
            "mirror_qbittorrent_url": "http://qbittorrent:8080",
            "mirror_qbittorrent_data_dir": "/downloads",
            "mirror_qbittorrent_timeout": 15,
            "mirror_qbittorrent_ready_timeout": 120,
            "mirror_qbittorrent_recheck_interval": 300,
            "mirror_qbittorrent_category": "guncad-mirror",
            "mirror_qbittorrent_tag": "guncad-mirror",
            "mirror_publish_enabled": False,
            "mirror_publish_url": "",
            "mirror_publish_concurrency": 2,
            "mirror_publish_timeout": 60,
            "mirror_enable_webui": True,
            "mirror_enable_catalog_details": False,
            "mirror_enable_archive_inspector": False,
            "features": {
                "catalog_details": False,
                "archive_inspector": False,
            },
            "mirror_blacklisted_handles": (),
            "mirror_release_max_size": 1024,
            "mirror_min_free_space": 512,
            "mirror_loop_interval": 3600,
            "mirror_cycle_error_interval": 60,
            "mirror_download_timeout": 600,
            "mirror_torrent_piece_length": 1024**2,
            "mirror_torrent_trackers": (),
            "mirror_tracker_policy_url": (
                "https://index.example/api/v2/torrents/tracker-policy/"
            ),
            "mirror_tracker_policy_timeout": 15,
            "mirror_data_dir": "/data",
            "mirror_releases_dir": "/data/releases",
            "mirror_outbox_dir": "/data/outbox",
            "disk_space_used": 123,
            "job_counts": {"awaiting_index": 2, "excluded": 1},
            "seeding_counts": {"pending": 1, "green": 1},
            "publication_counts": {"pending": 2},
            "platform_breakdown": {
                "lbry": {
                    "platform": "lbry",
                    "display_name": "LBRY / Odysee",
                    "total": 2,
                    "pending": 0,
                    "acquiring": 0,
                    "verified": 0,
                    "awaiting_index": 2,
                    "seeding_green": 1,
                    "published": 2,
                    "failed": 0,
                    "excluded": 0,
                    "staged_bytes": 2048,
                    "total_bytes": 2048,
                },
                "printables": {
                    "platform": "printables",
                    "display_name": "Printables",
                    "total": 1,
                    "pending": 0,
                    "acquiring": 0,
                    "verified": 0,
                    "awaiting_index": 0,
                    "seeding_green": 0,
                    "published": 0,
                    "failed": 0,
                    "excluded": 1,
                    "staged_bytes": 0,
                    "total_bytes": 500,
                },
            },
            "platform_totals": {
                "platform": "all",
                "display_name": "All Sources",
                "total": 3,
                "pending": 0,
                "acquiring": 0,
                "verified": 0,
                "awaiting_index": 2,
                "seeding_green": 1,
                "published": 2,
                "failed": 0,
                "excluded": 1,
                "staged_bytes": 2048,
                "total_bytes": 2548,
            },
            "source_file_counts": {"lbry": 2, "printables": 1},
            "source_staged_counts": {"lbry": 2, "printables": 0},
            "known_jobs": 3,
            "activity": None,
            "activities": [],
            "tracker_policy": {
                "enabled": True,
                "endpoint": "https://index.example/api/v2/torrents/tracker-policy/",
                "source": "remote",
                "removals_authoritative": True,
                "desired_trackers": ("udp://tracker.example:80/announce",),
                "enabled_index_trackers": 1,
                "blacklisted_trackers": 0,
                "etag": '"v1"',
                "cached_at": 1,
                "last_checked_at": 2,
                "last_success_at": 2,
                "error_code": None,
                "error": None,
            },
            "psutil_cpu": 1,
            "psutil_mem": 2,
            "psutil_disk": disk,
            "psutil_net": network,
            "github_token_configured": False,
            "github_token_masked": "",
            "extralog": ["event"],
        }

    def _complete_release(
        self,
        *,
        release_id: str = "a" * 40,
        sd_hash: str = "b" * 96,
        name: str = "Release Name",
        channel: str = "@channel:c",
        slug: str = "release:r",
        platform: str = "lbry",
        payload_path: Path | None = None,
        torrent_path: Path | None = None,
    ) -> tuple[Release, bytes, bytes]:
        payload_bytes = f"payload for {name}".encode()
        torrent_bytes = f"torrent for {name}".encode()
        raw = release_payload(
            payload_bytes,
            release_id=release_id,
            sd_hash=sd_hash,
            channel=channel,
            name=name,
        )
        raw["origin"]["slug"] = slug
        raw["origin"]["platform"] = platform
        if platform != "lbry":
            raw["origin"]["external_id"] = release_id
        release = Release.from_api(raw)
        payload_path = payload_path or (
            self.settings.releases_dir / channel / f"{name}.zip"
        )
        payload_path.parent.mkdir(parents=True, exist_ok=True)
        if not payload_path.exists():
            payload_path.write_bytes(payload_bytes)
        torrent_path = torrent_path or (
            self.settings.outbox_dir / release.id / release.sd_hash / f"{name}.torrent"
        )
        torrent_path.parent.mkdir(parents=True, exist_ok=True)
        torrent_path.write_bytes(torrent_bytes)
        self.store.register(release)
        self.store.start_attempt(release)
        self.store.mark_verified(
            release,
            file_path=payload_path,
            sha384="c" * 96,
            sha256="d" * 64,
        )
        self.store.mark_awaiting_index(
            release,
            TorrentArtifact(
                file_path=payload_path,
                torrent_path=torrent_path,
                piece_length=1024**2,
                piece_count=1,
                info_hash="e" * 40,
                torrent_sha256="f" * 64,
                magnet_uri="magnet:?xt=urn:btih:" + "e" * 40,
                trackers=(),
            ),
        )
        return release, payload_bytes, torrent_bytes

    def test_stats_page_and_humanizers_render(self) -> None:
        app = create_app(self.collector)
        response = app.test_client().get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"GunCAD Mirror test-ref", response.data)
        self.assertIn(b"A well regulated Militia", response.data)
        self.assertIn(b"shall not be infringed", response.data)
        self.assertIn(b"Sleeping", response.data)
        self.assertIn(b"Torrents staged", response.data)
        self.assertIn(b"qB seeders green", response.data)
        self.assertIn(b"qBittorrent seeding", response.data)
        self.assertIn(b"1</span> green", response.data)
        self.assertIn(b"http://qbittorrent:8080", response.data)
        self.assertIn(b"excluded by policy", response.data)
        self.assertIn(b"Publication stops at the local outbox", response.data)
        self.assertIn(b"Index publication", response.data)
        self.assertIn(b"2</span> pending", response.data)
        self.assertIn(b"Browse verified files", response.data)
        self.assertIn(b'data-testid="tracker-policy-status"', response.data)
        self.assertNotIn(b'data-testid="tracker-policy-error"', response.data)
        self.assertNotIn(b"LBRY-only mode", response.data)
        self.assertNotIn(b"Assemble Files", response.data)
        self.assertIn(b'data-testid="sources-breakdown"', response.data)
        self.assertIn(b"Ingestion sources", response.data)
        self.assertIn(b"LBRY / Odysee", response.data)
        self.assertIn(b"Printables", response.data)
        self.assertIn(b"source-summary-grid", response.data)
        self.assertIn(b"source-card", response.data)
        self.assertIn(b"metric-storage", response.data)
        self.assertIn(b"Data volume", response.data)
        self.assertIn(b"Printables acquisition workers", response.data)
        self.assertIn(b"GitHub acquisition workers", response.data)
        self.assertIn(b"Direct HTTP acquisition workers", response.data)
        self.assertIn(b"BitTorrent intake workers", response.data)
        self.assertIn(b"Filter archive", response.data)

        self.collector.snapshot.return_value["tracker_policy"].update(
            {
                "source": "empty",
                "removals_authoritative": False,
                "error_code": "network_error",
                "error": "offline",
            }
        )
        degraded = app.test_client().get("/")
        self.assertIn(b'data-testid="tracker-policy-error"', degraded.data)

        with app.app_context():
            humanize_bytes = app.jinja_env.filters["humanize_bytes"]
            humanize_seconds = app.jinja_env.filters["humanize_seconds"]
            self.assertEqual(humanize_bytes(1024), "1.0 KiB")
            self.assertEqual(humanize_bytes(1024**9), "1024.0 YiB")
            self.assertEqual(humanize_bytes(None), "0.0 B")
            self.assertEqual(humanize_seconds(60), "1.0 minutes")
            self.assertEqual(humanize_seconds(60 * 60 * 24 * 7 * 52), "1.0 years")
            self.assertEqual(humanize_seconds(None), "0.0 seconds")

    def test_active_release_progress_and_lbry_blob_states_render(self) -> None:
        activity = {
            "release_name": "GATALOG",
            "channel_handle": "@Prints.and.the.Revolution:c",
            "release_id": "a" * 40,
            "sd_hash": "b" * 96,
            "phase": "Acquiring from Odysee CDN",
            "transport": "odysee-cdn",
            "completed_bytes": 512,
            "total_bytes": 1024,
            "bytes_per_second": 128,
            "blobs_remaining": None,
        }
        self.collector.snapshot.return_value["activity"] = activity
        self.collector.snapshot.return_value["activities"] = [activity]
        app = create_app(self.collector)

        response = app.test_client().get("/")
        self.assertIn(b"GATALOG", response.data)
        self.assertIn(b"Acquiring from Odysee CDN", response.data)
        self.assertIn(b"50.0%", response.data)
        self.assertIn(b"128.0 B/s", response.data)
        self.assertIn(b"4.0 seconds remaining", response.data)
        self.assertIn(b"1 active job", response.data)

        activity.update(
            {
                "phase": "Acquiring from LBRY",
                "completed_bytes": None,
                "bytes_per_second": None,
                "blobs_remaining": 13,
            }
        )
        response = app.test_client().get("/")
        self.assertIn(b"13 LBRY blobs remaining", response.data)

        activity["blobs_remaining"] = None
        response = app.test_client().get("/")
        self.assertIn(b"Advertised size: 1.0 KiB", response.data)

        second = dict(activity, release_name="Second release", release_id="c" * 40)
        self.collector.snapshot.return_value["activities"] = [activity, second]
        response = app.test_client().get("/")
        self.assertIn(b"2 active jobs", response.data)
        self.assertIn(b"Second release", response.data)

    def test_archive_search_pagination_and_downloads(self) -> None:
        first, first_payload, first_torrent = self._complete_release(
            name="Alpha Jig",
            channel="@Maker:a",
            slug="alpha-jig:a",
        )
        second, _, _ = self._complete_release(
            release_id="c" * 40,
            sd_hash="d" * 96,
            name="Beta Fixture",
            channel="@Other:b",
            slug="beta-fixture:b",
        )
        app = create_app(self.collector)
        client = app.test_client()

        response = client.get("/archive")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Alpha Jig", response.data)
        self.assertIn(b"Beta Fixture", response.data)
        self.assertIn(b"@Maker:a", response.data)
        self.assertIn(b"alpha-jig:a", response.data)
        self.assertIn(b"Downloads are unauthenticated", response.data)
        self.assertIn(b"Download file", response.data)
        self.assertIn(b"Download torrent", response.data)
        self.assertIn(b"magnet:?xt=urn:btih:", response.data)
        self.assertIn(b"Sources &amp; Swarm", response.data)
        self.assertIn(b"Open on GunCAD Index", response.data)
        self.assertIn(
            f"{self.settings.index_base_url}/detail/{first.id}".encode("utf-8"),
            response.data,
        )

        response = client.get("/archive?q=maker+alpha-jig")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Alpha Jig", response.data)
        self.assertNotIn(b"Beta Fixture", response.data)

        with patch("guncadmirror.webui.ARCHIVE_PAGE_SIZE", 1):
            response = client.get("/archive?page=2")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn(b"Alpha Jig", response.data)
        self.assertIn(b"Beta Fixture", response.data)
        self.assertIn(b"Page 2 of 2", response.data)

        payload = client.get(
            f"/archive/{first.id}/{first.sd_hash}/payload",
        )
        self.assertEqual(payload.status_code, 200)
        self.assertEqual(payload.data, first_payload)
        self.assertIn("attachment", payload.headers["Content-Disposition"])
        self.assertEqual(payload.headers["X-Content-Type-Options"], "nosniff")
        payload.close()

        partial = client.get(
            f"/archive/{first.id}/{first.sd_hash}/payload",
            headers={"Range": "bytes=0-6"},
        )
        self.assertEqual(partial.status_code, 206)
        self.assertEqual(partial.data, first_payload[:7])
        partial.close()

        torrent = client.get(
            f"/archive/{first.id}/{first.sd_hash}/torrent",
        )
        self.assertEqual(torrent.status_code, 200)
        self.assertEqual(torrent.data, first_torrent)
        self.assertEqual(torrent.mimetype, "application/x-bittorrent")
        torrent.close()

        self.assertEqual(
            client.get(f"/archive/{second.id}/bad/payload").status_code,
            404,
        )

        self.store.finish_publication(
            ((first.id, first.sd_hash),),
            state=PublicationState.DUPLICATE,
            outcome="artifact_duplicate",
            canonical=False,
            canonical_sha384="c" * 96,
            canonical_btih="f" * 40,
            canonical_torrent_url="https://index.example/torrents/f/",
            canonical_magnet_uri="magnet:?xt=urn:btih:" + "f" * 40,
            winning_release_id=second.id,
        )
        response = client.get("/archive?q=Alpha")
        self.assertIn(b"Index publication: duplicate", response.data)
        self.assertIn(b"Index torrent", response.data)
        self.assertIn(b"Canonical magnet", response.data)

    def test_archive_multi_source_filtering_and_downloads(self) -> None:
        lbry_rel, _, _ = self._complete_release(
            name="LBRY Part",
            channel="@DefCad:1",
            platform="lbry",
        )
        print_rel, print_payload, print_torrent = self._complete_release(
            release_id="printables-12345",
            name="Printables Frame",
            channel="@Ivan:2",
            platform="printables",
        )
        gh_rel, _, _ = self._complete_release(
            release_id="github-org-repo-v1",
            name="GitHub Receiver",
            channel="@AWCY:3",
            platform="github",
        )
        app = create_app(self.collector)
        client = app.test_client()

        # Filtering by platform=printables
        response = client.get("/archive?platform=printables")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"Printables Frame", response.data)
        self.assertNotIn(b"LBRY Part", response.data)
        self.assertNotIn(b"GitHub Receiver", response.data)
        self.assertRegex(
            response.data.decode("utf-8"),
            r'<option value="printables"\s+selected>Printables</option>',
        )

        # Non-LBRY artifact downloads (Printables)
        payload = client.get(f"/archive/{print_rel.id}/{print_rel.sd_hash}/payload")
        self.assertEqual(payload.status_code, 200)
        self.assertEqual(payload.data, print_payload)
        self.assertIn("attachment", payload.headers["Content-Disposition"])
        payload.close()

        torrent = client.get(f"/archive/{print_rel.id}/{print_rel.sd_hash}/torrent")
        self.assertEqual(torrent.status_code, 200)
        self.assertEqual(torrent.data, print_torrent)
        self.assertEqual(torrent.mimetype, "application/x-bittorrent")
        torrent.close()

    def test_enabled_publication_and_terminal_counts_render_without_a_token(
        self,
    ) -> None:
        snapshot = self.collector.snapshot.return_value
        snapshot.update(
            {
                "mirror_publish_enabled": True,
                "mirror_publish_url": "https://index.example/api/v2/torrents/publish/",
                "mirror_publish_concurrency": 3,
                "mirror_publish_timeout": 20,
                "publication_counts": {
                    "published": 4,
                    "duplicate": 2,
                    "rejected": 1,
                    "conflict": 1,
                },
            }
        )

        response = create_app(self.collector).test_client().get("/")

        self.assertIn(b"Index publication is enabled", response.data)
        self.assertIn(b"6</span>", response.data)
        self.assertIn(b"operator attention", response.data)
        self.assertIn(b"Publication workers", response.data)
        self.assertNotIn(b"secret", response.data)

    def test_archive_downloads_reject_unfinished_missing_and_escaped_paths(
        self,
    ) -> None:
        pending_raw = release_payload(release_id="1" * 40, sd_hash="1" * 96)
        pending = Release.from_api(pending_raw)
        self.store.register(pending)

        outside = Path(self.temporary.name) / "outside.zip"
        escaped, _, _ = self._complete_release(
            release_id="2" * 40,
            sd_hash="2" * 96,
            name="Escaped",
            payload_path=outside,
        )
        missing, _, _ = self._complete_release(
            release_id="3" * 40,
            sd_hash="3" * 96,
            name="Missing",
        )
        missing_job = self.store.get(missing.id, missing.sd_hash)
        self.assertIsNotNone(missing_job.file_path)
        missing_job.file_path.unlink()

        outside_torrent = Path(self.temporary.name) / "outside.torrent"
        escaped_torrent, _, _ = self._complete_release(
            release_id="4" * 40,
            sd_hash="4" * 96,
            name="Escaped Torrent",
            torrent_path=outside_torrent,
        )
        app = create_app(self.collector)
        client = app.test_client()

        self.assertEqual(
            client.get(f"/archive/{pending.id}/{pending.sd_hash}/payload").status_code,
            404,
        )
        self.assertEqual(
            client.get(f"/archive/{escaped.id}/{escaped.sd_hash}/payload").status_code,
            404,
        )
        self.assertEqual(
            client.get(f"/archive/{missing.id}/{missing.sd_hash}/payload").status_code,
            404,
        )
        self.assertEqual(
            client.get(
                f"/archive/{escaped_torrent.id}/{escaped_torrent.sd_hash}/torrent"
            ).status_code,
            404,
        )

    def test_archive_rejects_overlong_queries(self) -> None:
        app = create_app(self.collector)
        response = app.test_client().get("/archive?q=" + "x" * 201)
        self.assertEqual(response.status_code, 400)

    @patch("guncadmirror.webui.Thread")
    @patch("guncadmirror.webui.serve")
    def test_start_launches_waitress_daemon_thread(
        self, serve: Mock, thread_class: Mock
    ) -> None:
        thread = thread_class.return_value
        self.assertIs(start(self.collector), thread)
        kwargs = thread_class.call_args.kwargs
        self.assertEqual(kwargs["name"], "mirror-webui")
        self.assertTrue(kwargs["daemon"])
        self.assertIs(kwargs["target"], serve)
        self.assertEqual(kwargs["kwargs"]["port"], 5000)
        self.assertEqual(kwargs["kwargs"]["threads"], 8)
        thread.start.assert_called_once_with()

    def test_update_github_token_endpoint(self) -> None:
        app = create_app(self.collector)
        client = app.test_client()

        # Insert a failed github job into the real store to test retry on token update
        gh_raw = release_payload(b"github", release_id="github-123", sd_hash="a" * 96)
        gh_raw["origin"]["platform"] = "github"
        gh_rel = Release.from_api(gh_raw)
        self.store.register(gh_rel)
        self.store.start_attempt(gh_rel)
        self.store.mark_failed(
            gh_rel, RuntimeError("Rate limit hit"), retry_backoff=2.0
        )

        # Post token update
        response = client.post(
            "/settings/github-token",
            data={"github_token": "ghp_mocktoken12345678"},
        )
        self.assertEqual(response.status_code, 302)
        self.assertIn("/?token_saved=1", response.headers["Location"])

        # Check real store updated and failed job was reset to pending
        self.assertEqual(
            self.store.get_setting("github_token"), "ghp_mocktoken12345678"
        )
        job = self.store.get("github-123", "a" * 96)
        self.assertEqual(job.state, JobState.PENDING)

        # Test index page rendering with saved token banner and configured status
        self.collector.snapshot.return_value["github_token_configured"] = True
        self.collector.snapshot.return_value["github_token_masked"] = "ghp_...5678"

        index_resp = client.get("/?token_saved=1")
        self.assertEqual(index_resp.status_code, 200)
        self.assertIn(b"GitHub Token updated successfully", index_resp.data)
        self.assertIn(b"Authenticated (5,000 req/hr)", index_resp.data)
        self.assertIn(b"ghp_...5678", index_resp.data)

    def test_api_entries_and_jobs_retry_endpoints(self) -> None:
        app = create_app(self.collector)
        client = app.test_client()

        # Check index renders modal dialog and trigger attributes
        index_resp = client.get("/")
        self.assertEqual(index_resp.status_code, 200)
        self.assertIn(b'id="category-modal"', index_resp.data)
        self.assertIn(b"data-modal-trigger", index_resp.data)

        # Register and fail a job
        rel_id = "c" * 40
        sd_hash = "f" * 96
        rel = Release.from_api(
            release_payload(
                b"model data", release_id=rel_id, sd_hash=sd_hash, name="Test Print"
            )
        )
        self.store.register(rel)
        self.store.start_attempt(rel)
        self.store.mark_failed(rel, RuntimeError("Server 500 error"), retry_backoff=2.0)

        # Query api entries
        resp = client.get("/api/entries?section=pipeline&category=failed")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["section"], "pipeline")
        self.assertEqual(data["category"], "failed")
        self.assertEqual(len(data["entries"]), 1)
        self.assertEqual(data["entries"][0]["release_id"], rel_id)
        self.assertIn("Server 500 error", data["entries"][0]["last_error"])

        # Retry single job via POST /api/jobs/retry
        retry_resp = client.post(
            "/api/jobs/retry",
            json={"release_id": rel_id, "sd_hash": sd_hash},
        )
        self.assertEqual(retry_resp.status_code, 200)
        retry_data = retry_resp.get_json()
        self.assertTrue(retry_data["ok"])
        self.assertEqual(retry_data["retried"], 1)

        # Check job is now pending
        job = self.store.get(rel_id, sd_hash)
        self.assertEqual(job.state, JobState.PENDING)

        # Mark failed again to test bulk retry
        self.store.start_attempt(rel)
        self.store.mark_failed(rel, RuntimeError("Second error"), retry_backoff=2.0)

        bulk_retry_resp = client.post("/api/jobs/retry", json={})
        self.assertEqual(bulk_retry_resp.status_code, 200)
        bulk_data = bulk_retry_resp.get_json()
        self.assertTrue(bulk_data["ok"])
        self.assertEqual(bulk_data["retried"], 1)

        # Test live activity details attached to pending/active entries
        self.collector.get_activities.return_value = {
            (rel_id, sd_hash): {
                "release_id": rel_id,
                "sd_hash": sd_hash,
                "release_name": "Test Print",
                "channel_handle": "channel",
                "phase": "download",
                "transport": "github",
                "completed_bytes": 500,
                "total_bytes": 1000,
                "bytes_per_second": 100.0,
                "blobs_remaining": None,
            }
        }
        active_resp = client.get("/api/entries?section=pipeline&category=pending")
        self.assertEqual(active_resp.status_code, 200)
        active_data = active_resp.get_json()
        self.assertEqual(len(active_data["entries"]), 1)
        act = active_data["entries"][0]["activity"]
        self.assertIsNotNone(act)
        self.assertEqual(act["phase"], "download")
        self.assertEqual(act["progress_pct"], 50.0)
        self.assertEqual(act["completed_human"], "500.0 B")
        self.assertEqual(act["total_human"], "1000.0 B")
        self.assertEqual(act["speed_human"], "100.0 B/s")
        self.assertEqual(act["eta_human"], "5.0 seconds")

    def test_api_exclude_and_reinclude_job(self) -> None:
        app = create_app(self.collector)
        client = app.test_client()

        payload = release_payload(
            b"test",
            release_id="gh-tool",
            sd_hash="a" * 96,
            name="Utility Software",
        )
        payload["origin"]["platform"] = "github"
        rel = Release.from_api(payload)
        self.store.register(rel)
        rel_id = rel.id
        sd_hash = rel.sd_hash

        # Exclude job via API
        resp = client.post(
            "/api/jobs/exclude",
            json={
                "release_id": rel_id,
                "sd_hash": sd_hash,
                "reason": "Non-model utility software",
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["excluded"], 1)

        # Check job in database
        job = self.store.get(rel_id, sd_hash)
        self.assertEqual(job.state, JobState.EXCLUDED)
        self.assertEqual(job.exclusion_reason, "Non-model utility software")

        # Verify it shows up in category entries for pipeline and source
        pipe_resp = client.get("/api/entries?section=pipeline&category=excluded")
        self.assertEqual(pipe_resp.status_code, 200)
        pipe_data = pipe_resp.get_json()
        self.assertEqual(pipe_data["total"], 1)
        self.assertEqual(pipe_data["entries"][0]["release_id"], rel_id)

        source_resp = client.get(
            "/api/entries?section=source&category=excluded&platform=github"
        )
        self.assertEqual(source_resp.status_code, 200)
        source_data = source_resp.get_json()
        self.assertEqual(source_data["total"], 1)
        self.assertEqual(source_data["entries"][0]["release_id"], rel_id)

        # Re-include / retry job
        retry_resp = client.post(
            "/api/jobs/retry",
            json={"release_id": rel_id, "sd_hash": sd_hash},
        )
        self.assertEqual(retry_resp.status_code, 200)
        self.assertTrue(retry_resp.get_json()["ok"])

        # Check job is back to pending and exclusion_reason is cleared
        job_after = self.store.get(rel_id, sd_hash)
        self.assertEqual(job_after.state, JobState.PENDING)
        self.assertIsNone(job_after.exclusion_reason)

        # Test error handling on missing parameters
        bad_resp = client.post("/api/jobs/exclude", json={})
        self.assertEqual(bad_resp.status_code, 400)

    def test_api_entry_location_and_caution_warning(self) -> None:
        release, _, _ = self._complete_release(
            name="Lower Receiver",
            channel="@defense-distributed#1",
        )
        app = create_app(self.collector)
        client = app.test_client()

        # Check /api/entries exposes file_path, folder_path, and location_url
        entries_resp = client.get("/api/entries?section=pipeline&category=all")
        self.assertEqual(entries_resp.status_code, 200)
        entry_item = entries_resp.get_json()["entries"][0]
        self.assertIsNotNone(entry_item["file_path"])
        self.assertIsNotNone(entry_item["folder_path"])
        self.assertIn("/api/entries/", entry_item["location_url"])
        self.assertEqual(
            entry_item["guncad_index_url"],
            f"{self.settings.index_base_url}/detail/{release.id}",
        )

        # Check /api/entries/<id>/<sd>/location
        resp = client.get(f"/api/entries/{release.id}/{release.sd_hash}/location")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["ok"])
        self.assertEqual(data["release_id"], release.id)
        self.assertEqual(data["sd_hash"], release.sd_hash)
        self.assertEqual(data["file_name"], "Lower Receiver.zip")
        self.assertTrue(data["exists"])
        self.assertTrue(data["folder_exists"])
        self.assertIn("Lower Receiver.zip", data["file_path"])
        self.assertIn("@defense-distributed#1", data["folder_path"])
        self.assertIn("Active BitTorrent Seeding Directory", data["caution_warning"])
        self.assertIn("Download an additional copy", data["preferred_workflow"])
        self.assertIn("/archive/", data["payload_url"])
        self.assertIn("/archive/", data["torrent_url"])

    def test_api_entry_location_errors_and_traversal(self) -> None:
        app = create_app(self.collector)
        client = app.test_client()

        # Malformed ID or SD hash
        self.assertEqual(
            client.get("/api/entries/bad!id/123/location").status_code, 404
        )
        self.assertEqual(
            client.get(f"/api/entries/{'a' * 40}/bad_hash/location").status_code, 404
        )

        # Nonexistent release
        self.assertEqual(
            client.get(f"/api/entries/{'a' * 40}/{'b' * 96}/location").status_code, 404
        )

        # Registered release without a local payload file
        raw = release_payload(b"empty", release_id="c" * 40, sd_hash="d" * 96)
        rel = Release.from_api(raw)
        self.store.register(rel)
        self.assertEqual(
            client.get(f"/api/entries/{rel.id}/{rel.sd_hash}/location").status_code, 404
        )

    def test_api_entry_open_location(self) -> None:
        release, _, _ = self._complete_release(name="Glock Frame")
        app = create_app(self.collector)
        client = app.test_client()

        # Test POST /api/entries/<id>/<sd>/open-location with mocked subprocess
        with (
            patch("shutil.which", return_value="/usr/bin/xdg-open"),
            patch("subprocess.Popen") as mock_popen,
        ):
            resp = client.post(
                f"/api/entries/{release.id}/{release.sd_hash}/open-location"
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertTrue(data["ok"])
            self.assertTrue(data["opened"])
            self.assertEqual(data["message"], "File manager opened")
            mock_popen.assert_called_once()

        # Test when no opener exists on system (e.g. headless container)
        with patch("shutil.which", return_value=None):
            resp = client.post(
                f"/api/entries/{release.id}/{release.sd_hash}/open-location"
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertTrue(data["ok"])
            self.assertFalse(data["opened"])
            self.assertIn("No desktop file manager opener", data["message"])

    def test_api_entry_location_with_host_mapping(self) -> None:
        self.collector.settings = Settings(
            endpoint="https://index.example/api/v2/releases/",
            data_dir=self.root,
            host_data_dir="/mnt/user/storage/guncad",
        )
        release, _, _ = self._complete_release(name="Host Test")
        app = create_app(self.collector)
        client = app.test_client()

        resp = client.get(f"/api/entries/{release.id}/{release.sd_hash}/location")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["host_folder_path"].startswith("/mnt/user/storage/guncad"))
        self.assertTrue(data["host_file_path"].startswith("/mnt/user/storage/guncad"))

    def test_archive_page_renders_location_button(self) -> None:
        self._complete_release(name="Pistol Slide")
        app = create_app(self.collector)
        client = app.test_client()

        resp = client.get("/archive")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Local Location", resp.data)
        self.assertIn(b"open-location-btn", resp.data)
        self.assertIn(b"location-modal", resp.data)
        self.assertIn(b"Seeding Integrity Warning", resp.data)

    def test_api_entry_open_location_openers_and_errors(self) -> None:
        release, _, _ = self._complete_release(name="Opener Test")
        app = create_app(self.collector)
        client = app.test_client()

        # Nonexistent / escaped / malformed paths
        self.assertEqual(
            client.post("/api/entries/bad!id/123/open-location").status_code, 404
        )
        self.assertEqual(
            client.post(
                f"/api/entries/{'9' * 40}/{'9' * 96}/open-location"
            ).status_code,
            404,
        )

        # Job without file_path
        raw = release_payload(b"empty", release_id="e" * 40, sd_hash="f" * 96)
        rel = Release.from_api(raw)
        self.store.register(rel)
        self.assertEqual(
            client.post(
                f"/api/entries/{rel.id}/{rel.sd_hash}/open-location"
            ).status_code,
            404,
        )

        # Test gio opener
        def fake_which(cmd: str) -> str | None:
            return "/usr/bin/gio" if cmd == "gio" else None

        with (
            patch("shutil.which", side_effect=fake_which),
            patch("subprocess.Popen") as mock_popen,
        ):
            resp = client.post(
                f"/api/entries/{release.id}/{release.sd_hash}/open-location"
            )
            self.assertEqual(resp.status_code, 200)
            self.assertTrue(resp.get_json()["opened"])
            mock_popen.assert_called_once()

        # Test open (macOS) opener
        def fake_mac_which(cmd: str) -> str | None:
            return "/usr/bin/open" if cmd == "open" else None

        with (
            patch("shutil.which", side_effect=fake_mac_which),
            patch("subprocess.Popen") as mock_popen,
        ):
            resp = client.post(
                f"/api/entries/{release.id}/{release.sd_hash}/open-location"
            )
            self.assertEqual(resp.status_code, 200)
            self.assertTrue(resp.get_json()["opened"])
            mock_popen.assert_called_once()

        # Test explorer.exe (Windows) opener
        def fake_win_which(cmd: str) -> str | None:
            return "/mnt/c/Windows/explorer.exe" if cmd == "explorer.exe" else None

        with (
            patch("shutil.which", side_effect=fake_win_which),
            patch("subprocess.Popen") as mock_popen,
        ):
            resp = client.post(
                f"/api/entries/{release.id}/{release.sd_hash}/open-location"
            )
            self.assertEqual(resp.status_code, 200)
            self.assertTrue(resp.get_json()["opened"])
            mock_popen.assert_called_once()

        # Test Popen exception handling
        with (
            patch("shutil.which", return_value="/usr/bin/xdg-open"),
            patch("subprocess.Popen", side_effect=OSError("permission denied")),
        ):
            resp = client.post(
                f"/api/entries/{release.id}/{release.sd_hash}/open-location"
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertFalse(data["opened"])
            self.assertIn("Failed to launch file manager", data["message"])

        # Test missing folder on disk
        with patch.object(Path, "exists", return_value=False):
            resp = client.post(
                f"/api/entries/{release.id}/{release.sd_hash}/open-location"
            )
            self.assertEqual(resp.status_code, 200)
            data = resp.get_json()
            self.assertFalse(data["opened"])
            self.assertIn("Directory does not exist", data["message"])

    def test_api_features_endpoints(self) -> None:
        app = create_app(self.collector)
        client = app.test_client()

        # GET /api/features
        resp = client.get("/api/features")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["ok"])
        self.assertFalse(data["features"]["catalog_details"])
        self.assertFalse(data["features"]["archive_inspector"])

        # POST /api/features invalid payload
        resp = client.post("/api/features", data="not json", content_type="text/plain")
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(resp.get_json()["ok"])

        # POST /api/features unknown feature
        resp = client.post(
            "/api/features", json={"feature": "teleportation", "enabled": True}
        )
        self.assertEqual(resp.status_code, 400)
        self.assertIn("Unknown feature", resp.get_json()["error"])

        # POST /api/features empty/no valid features
        resp = client.post("/api/features", json={"other": 123})
        self.assertEqual(resp.status_code, 400)

        # POST /api/features single feature toggle
        resp = client.post(
            "/api/features", json={"feature": "catalog_details", "enabled": True}
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["ok"])
        self.assertTrue(data["features"]["catalog_details"])
        self.assertTrue(self.collector.is_feature_enabled("catalog_details"))

        # POST /api/features multiple features dict
        resp = client.post(
            "/api/features",
            json={"features": {"catalog_details": False, "archive_inspector": True}},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["ok"])
        self.assertFalse(data["features"]["catalog_details"])
        self.assertTrue(data["features"]["archive_inspector"])
        self.assertFalse(self.collector.is_feature_enabled("catalog_details"))
        self.assertTrue(self.collector.is_feature_enabled("archive_inspector"))

        # Check rendered index.html and archive.html contain feature elements
        resp = client.get("/")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Resource Profile &amp; Optional Features", resp.data)
        self.assertIn(b"toggle-feature-btn", resp.data)

        resp = client.get("/archive")
        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"Lightweight Mode", resp.data)

    def test_api_entry_details_endpoint(self) -> None:
        app = create_app(self.collector)
        client = app.test_client()

        release, _, _ = self._complete_release(
            name="Detailed CAD Release",
            channel="@dev:1",
        )

        # 1. Feature disabled (default)
        self.assertFalse(self.collector.is_feature_enabled("catalog_details"))
        resp = client.get(f"/api/entries/{release.id}/{release.sd_hash}/details")
        self.assertEqual(resp.status_code, 403)
        data = resp.get_json()
        self.assertFalse(data["ok"])
        self.assertTrue(data.get("feature_disabled"))

        # Verify archive page omits Details button when disabled
        archive_resp = client.get("/archive")
        self.assertNotIn("📖 Details</button>".encode(), archive_resp.data)

        # 2. Enable feature
        self.collector.set_feature_enabled("catalog_details", True)
        self.assertTrue(self.collector.is_feature_enabled("catalog_details"))

        # Invalid parameters
        self.assertEqual(
            client.get("/api/entries/bad-id/not-a-hash/details").status_code, 404
        )
        self.assertEqual(
            client.get(f"/api/entries/{'f' * 40}/{'0' * 96}/details").status_code, 404
        )

        # Valid release details
        resp = client.get(f"/api/entries/{release.id}/{release.sd_hash}/details")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["ok"])
        detail = data["detail"]
        self.assertEqual(detail["release_id"], release.id)
        self.assertEqual(detail["sd_hash"], release.sd_hash)
        self.assertEqual(detail["name"], "Detailed CAD Release")
        self.assertEqual(detail["channel_handle"], "@dev:1")
        self.assertIsNotNone(detail["payload_url"])
        self.assertIsNotNone(detail["torrent_url"])
        self.assertIn("host_file_path", detail)
        self.assertIn("host_folder_path", detail)
        self.assertEqual(
            detail["guncad_index_url"],
            f"{self.settings.index_base_url}/detail/{release.id}",
        )

        # Verify archive page renders Details button when enabled
        self.collector.snapshot.return_value["features"]["catalog_details"] = True
        archive_resp = client.get("/archive")
        self.assertIn("📖 Details</button>".encode(), archive_resp.data)
        self.assertIn(b'id="details-modal"', archive_resp.data)

        # Host data directory mapping
        self.collector.settings = Settings(
            endpoint="https://index.example/api/v2/releases/",
            data_dir=self.root,
            host_data_dir="/mnt/user/storage/guncad",
        )
        resp = client.get(f"/api/entries/{release.id}/{release.sd_hash}/details")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(
            data["detail"]["host_file_path"].startswith("/mnt/user/storage/guncad")
        )

    def test_api_archive_files_and_download_endpoints(self) -> None:
        app = create_app(self.collector)
        client = app.test_client()

        # Create a release with a valid zip file payload
        zip_path = self.root / "cad_package.zip"
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("frame.stl", b"STL FRAME CONTENT")
            zf.writestr("docs/guide.pdf", b"%PDF-1.4 TEST PDF")

        release, _, _ = self._complete_release(
            name="Inspectable Zip Release",
            channel="@cad:1",
            payload_path=zip_path,
        )

        # 1. Feature disabled (default)
        self.assertFalse(self.collector.is_feature_enabled("archive_inspector"))
        resp = client.get(f"/api/entries/{release.id}/{release.sd_hash}/archive-files")
        self.assertEqual(resp.status_code, 403)
        data = resp.get_json()
        self.assertFalse(data["ok"])
        self.assertTrue(data.get("feature_disabled"))

        dl_resp = client.get(
            f"/archive/{release.id}/{release.sd_hash}/file?path=frame.stl"
        )
        self.assertEqual(dl_resp.status_code, 403)

        # Archive page omits "📦 Files" button when disabled
        archive_resp = client.get("/archive")
        self.assertNotIn("📦 Files</button>".encode(), archive_resp.data)

        # 2. Enable feature
        self.collector.set_feature_enabled("archive_inspector", True)
        self.assertTrue(self.collector.is_feature_enabled("archive_inspector"))

        # Invalid release id or hash
        self.assertEqual(
            client.get("/api/entries/bad-id/not-a-hash/archive-files").status_code, 404
        )
        self.assertEqual(
            client.get(f"/api/entries/{'f' * 40}/{'0' * 96}/archive-files").status_code,
            404,
        )

        # Archive files inspection success
        resp = client.get(f"/api/entries/{release.id}/{release.sd_hash}/archive-files")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["ok"])
        self.assertTrue(data["is_zip"])
        self.assertEqual(data["file_count"], 2)
        self.assertEqual(data["archive_name"], "cad_package.zip")
        self.assertGreater(data["total_uncompressed_bytes"], 0)
        file_paths = [f["path"] for f in data["files"]]
        self.assertIn("frame.stl", file_paths)
        self.assertIn("docs/guide.pdf", file_paths)

        # Archive page renders "📦 Files" button when enabled
        self.collector.snapshot.return_value["features"]["archive_inspector"] = True
        archive_resp = client.get("/archive")
        self.assertIn("📦 Files</button>".encode(), archive_resp.data)
        self.assertIn(b'id="files-modal"', archive_resp.data)

        # Download file: missing path param
        self.assertEqual(
            client.get(f"/archive/{release.id}/{release.sd_hash}/file").status_code,
            400,
        )

        # Download file: invalid / traversal path
        self.assertEqual(
            client.get(
                f"/archive/{release.id}/{release.sd_hash}/file?path=../secret.txt"
            ).status_code,
            400,
        )

        # Download file: missing file in zip
        self.assertEqual(
            client.get(
                f"/archive/{release.id}/{release.sd_hash}/file?path=nonexistent.stl"
            ).status_code,
            404,
        )

        # Download file: success
        dl_resp = client.get(
            f"/archive/{release.id}/{release.sd_hash}/file?path=frame.stl"
        )
        self.assertEqual(dl_resp.status_code, 200)
        self.assertEqual(dl_resp.data, b"STL FRAME CONTENT")
        self.assertEqual(dl_resp.headers.get("X-Content-Type-Options"), "nosniff")
        self.assertIn(
            "filename=frame.stl", dl_resp.headers.get("Content-Disposition", "")
        )
        dl_resp.close()

        # Standalone non-zip file payload
        txt_path = self.root / "standalone.txt"
        txt_path.write_text("not a zip", encoding="utf-8")
        plain_release, _, _ = self._complete_release(
            name="Plain Release",
            payload_path=txt_path,
        )
        resp_plain = client.get(
            f"/api/entries/{plain_release.id}/{plain_release.sd_hash}/archive-files"
        )
        self.assertEqual(resp_plain.status_code, 200)
        data_plain = resp_plain.get_json()
        self.assertTrue(data_plain["ok"])
        self.assertFalse(data_plain["is_zip"])
        self.assertEqual(data_plain["file_count"], 0)

        # Downloading archive file on non-zip payload returns 415
        dl_plain = client.get(
            f"/archive/{plain_release.id}/{plain_release.sd_hash}/file?path=anything.txt"
        )
        self.assertEqual(dl_plain.status_code, 415)

    def test_lbry_network_endpoints_and_settings_section(self) -> None:
        from guncadmirror.stats import StatsCollector

        applied_path = self.root / "applied.json"
        with patch.dict("os.environ", {"GUNCAD_LBRY_APPLIED_FILE": str(applied_path)}):
            collector = StatsCollector(self.settings, self.store)
            collector.collect()
            client = create_app(collector).test_client()

            data = client.get("/api/lbry-network").get_json()
            self.assertTrue(data["ok"])
            self.assertTrue(data["config"]["lbry_upnp"])
            self.assertEqual(data["config"]["lbry_tcp_port"], 4444)
            self.assertFalse(data["restart_required"])

            self.assertEqual(
                client.post(
                    "/api/lbry-network", data="nope", content_type="text/plain"
                ).status_code,
                400,
            )
            bad = client.post("/api/lbry-network", json={"lbry_udp_port": 70000})
            self.assertEqual(bad.status_code, 400)
            self.assertIn("lbry_udp_port", bad.get_json()["error"])
            self.assertEqual(self.store.get_setting("config_lbry_udp_port"), "")

            saved = client.post(
                "/api/lbry-network",
                json={"lbry_upnp": False, "lbry_announcers": 0, "lbry_save_blobs": True},
            )
            self.assertEqual(saved.status_code, 200)
            body = saved.get_json()
            self.assertEqual(
                body["updated"],
                {"lbry_upnp": False, "lbry_announcers": 0, "lbry_save_blobs": True},
            )
            self.assertIn("Restart", body["message"])
            self.assertFalse(body["config"]["lbry_upnp"])
            self.assertEqual(self.store.get_setting("config_lbry_upnp"), "false")
            self.assertTrue(
                any("apply the next time lbrynet starts" in e for e in collector.events)
            )

            # Nothing to update: still ok, no event.
            events = len(collector.events)
            self.assertEqual(client.post("/api/lbry-network", json={}).status_code, 200)
            self.assertEqual(len(collector.events), events)

            write_applied(applied_path, LbryNetwork())
            html = client.get("/").get_data(as_text=True)
            self.assertIn("LBRY Network (lbrynet peers", html)
            self.assertIn("Restart pending", html)
            self.assertIn("Restart the container to apply them", html)
            self.assertIn("(announcing off)", html)
            self.assertIn("Peer port status", html)
            self.assertIn("lbry-modal", html)

            client.post("/api/lbry-network", json={"lbry_save_blobs": False})
            html = client.get("/").get_data(as_text=True)
            self.assertIn("LBRY acquisitions are expected to fail", html)

            cleared = client.post(
                "/api/lbry-network",
                json={"lbry_upnp": None, "lbry_announcers": "", "lbry_save_blobs": None},
            )
            self.assertEqual(cleared.status_code, 200)
            self.assertTrue(cleared.get_json()["config"]["lbry_upnp"])
            self.assertFalse(cleared.get_json()["restart_required"])
            html = client.get("/").get_data(as_text=True)
            self.assertIn("In sync", html)

    def test_config_endpoints(self) -> None:
        app = create_app(self.collector)
        client = app.test_client()

        # GET /api/config
        resp = client.get("/api/config")
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertTrue(data["ok"])
        self.assertIn("loop_interval", data["config"])
        self.assertIn("lbry_concurrency", data["config"])

        # POST /api/config - invalid JSON
        bad_json = client.post(
            "/api/config", data="not json", content_type="text/plain"
        )
        self.assertEqual(bad_json.status_code, 400)

        # POST /api/config - out of range
        out_of_range = client.post(
            "/api/config",
            json={"loop_interval": -5},
        )
        self.assertEqual(out_of_range.status_code, 400)

        # POST /api/config - invalid type
        invalid_val = client.post(
            "/api/config",
            json={"loop_interval": "abc"},
        )
        self.assertEqual(invalid_val.status_code, 400)

        # POST /api/config - success
        success = client.post(
            "/api/config",
            json={
                "loop_interval": 3600,
                "max_releases_per_run": 50,
                "lbry_concurrency": 8,
            },
        )
        self.assertEqual(success.status_code, 200)
        sdata = success.get_json()
        self.assertTrue(sdata["ok"])
        self.assertEqual(sdata["updated"]["loop_interval"], 3600.0)
        self.assertEqual(sdata["updated"]["lbry_concurrency"], 8)

        # POST /api/config - empty max_releases_per_run
        zero_cap = client.post(
            "/api/config",
            json={"max_releases_per_run": ""},
        )
        self.assertEqual(zero_cap.status_code, 200)

        # POST /settings/config - form submit
        form_resp = client.post(
            "/settings/config",
            data={
                "loop_interval": "7200",
                "cycle_error_interval": "30",
                "api_max_pages": "500",
                "max_releases_per_run": "",
                "download_timeout": "1800",
                "min_free_space": "1000000000",
                "max_release_size": "2000000000",
                "lbry_concurrency": "6",
                "odysee_concurrency": "3",
                "printables_concurrency": "3",
                "github_concurrency": "3",
                "http_concurrency": "3",
                "torrent_concurrency": "3",
                "finalize_concurrency": "3",
                "publish_concurrency": "3",
            },
        )
        self.assertEqual(form_resp.status_code, 302)
        self.assertIn("config_saved=1", form_resp.headers["Location"])


if __name__ == "__main__":
    unittest.main()
