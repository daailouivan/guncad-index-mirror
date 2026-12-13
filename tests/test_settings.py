from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from guncadmirror.settings import ConfigurationError, Settings


class SettingsTests(unittest.TestCase):
    def test_defaults_and_derived_paths(self):
        settings = Settings.from_env({})

        self.assertEqual(settings.data_dir, Path("/data"))
        self.assertIsNone(settings.max_releases_per_run)
        self.assertFalse(settings.enable_webui)
        self.assertTrue(settings.odysee_fallback)
        self.assertEqual(settings.lbry_concurrency, 4)
        self.assertEqual(settings.odysee_concurrency, 2)
        self.assertEqual(settings.finalize_concurrency, 2)
        self.assertEqual(
            settings.odysee_proxy_url,
            "https://api.na-backend.odysee.com/api/v1/proxy",
        )
        self.assertEqual(settings.state_path, Path("/data/mirror-state.sqlite3"))
        self.assertEqual(settings.outbox_dir, Path("/data/outbox"))
        self.assertEqual(settings.releases_dir, Path("/data/releases"))
        self.assertFalse(settings.publish_enabled)
        self.assertEqual(settings.publish_url, "")
        self.assertEqual(settings.publish_token, "")
        self.assertEqual(settings.publish_concurrency, 2)
        self.assertEqual(settings.publish_timeout, 60)
        self.assertEqual(settings.tracker_policy_url, "")
        self.assertEqual(settings.effective_tracker_policy_url, "")
        self.assertEqual(settings.tracker_policy_timeout, 15)
        self.assertFalse(settings.qbittorrent_enabled)
        self.assertEqual(settings.qbittorrent_url, "http://qbittorrent:8080")
        self.assertEqual(settings.qbittorrent_data_dir, Path("/downloads"))
        self.assertFalse(settings.enable_catalog_details)
        self.assertFalse(settings.enable_archive_inspector)

    def test_reads_every_supported_environment_shape(self):
        settings = Settings.from_env(
            {
                "MIRROR_API_ENDPOINT": "https://example.test/api/",
                "MIRROR_DATA_DIR": "/archive",
                "MIRROR_LBRY_URL": "http://lbry:5279",
                "MIRROR_ODYSEE_FALLBACK": "disabled",
                "MIRROR_ODYSEE_PROXY_URL": "https://fallback.example/proxy",
                "MIRROR_LBRY_CONCURRENCY": "10",
                "MIRROR_ODYSEE_CONCURRENCY": "3",
                "MIRROR_FINALIZE_CONCURRENCY": "4",
                "MIRROR_API_MAX_PAGES": "2",
                "MIRROR_MAX_RELEASES_PER_RUN": "3",
                "MIRROR_RELEASE_MAX_SIZE": "4",
                "MIRROR_MIN_FREE_SPACE": "5",
                "MIRROR_LOOP_INTERVAL": "6.5",
                "MIRROR_CYCLE_ERROR_INTERVAL": "6.75",
                "MIRROR_LBRY_STARTUP_TIMEOUT": "7",
                "MIRROR_DOWNLOAD_TIMEOUT": "8",
                "MIRROR_DOWNLOAD_POLL_INTERVAL": ".5",
                "MIRROR_RETRY_ATTEMPTS": "9",
                "MIRROR_RETRY_BACKOFF": "0",
                "MIRROR_ENABLE_WEBUI": "enabled",
                "MIRROR_BLACKLISTED_HANDLES": "bad, worse\nworst",
                "MIRROR_TORRENT_PIECE_LENGTH": "16384",
                "MIRROR_TORRENT_TRACKERS": (
                    "udp://tracker.test:80,http://tracker2.test/announce"
                ),
                "MIRROR_TRACKER_POLICY_URL": (
                    "https://policy.example/api/v2/torrents/tracker-policy/"
                ),
                "MIRROR_TRACKER_POLICY_TIMEOUT": "12.5",
                "MIRROR_QBITTORRENT_ENABLED": "true",
                "MIRROR_QBITTORRENT_URL": "https://qbit.example/api",
                "MIRROR_QBITTORRENT_API_KEY": "qbt_" + "a" * 28,
                "MIRROR_QBITTORRENT_DATA_DIR": "/archive-in-qbit",
                "MIRROR_QBITTORRENT_TIMEOUT": "11",
                "MIRROR_QBITTORRENT_READY_TIMEOUT": "22",
                "MIRROR_QBITTORRENT_POLL_INTERVAL": ".25",
                "MIRROR_QBITTORRENT_RECHECK_INTERVAL": "33",
                "MIRROR_QBITTORRENT_CATEGORY": "archive",
                "MIRROR_QBITTORRENT_TAG": "winter",
                "MIRROR_PUBLISH_ENABLED": "true",
                "MIRROR_PUBLISH_URL": "https://index.example/api/v2/torrents/publish/",
                "MIRROR_PUBLISH_TOKEN": "secret-token",
                "MIRROR_PUBLISH_CONCURRENCY": "3",
                "MIRROR_PUBLISH_TIMEOUT": "17.5",
                "MIRROR_ENABLE_CATALOG_DETAILS": "true",
                "MIRROR_ENABLE_ARCHIVE_INSPECTOR": "1",
            }
        )

        self.assertEqual(settings.data_dir, Path("/archive"))
        self.assertEqual(settings.api_max_pages, 2)
        self.assertFalse(settings.odysee_fallback)
        self.assertEqual(settings.odysee_proxy_url, "https://fallback.example/proxy")
        self.assertEqual(settings.lbry_concurrency, 10)
        self.assertEqual(settings.odysee_concurrency, 3)
        self.assertEqual(settings.finalize_concurrency, 4)
        self.assertEqual(settings.max_releases_per_run, 3)
        self.assertEqual(settings.max_release_size, 4)
        self.assertEqual(settings.min_free_space, 5)
        self.assertEqual(settings.loop_interval, 6.5)
        self.assertEqual(settings.cycle_error_interval, 6.75)
        self.assertEqual(settings.lbry_startup_timeout, 7)
        self.assertEqual(settings.download_timeout, 8)
        self.assertEqual(settings.download_poll_interval, 0.5)
        self.assertEqual(settings.retry_attempts, 9)
        self.assertEqual(settings.retry_backoff, 0)
        self.assertTrue(settings.enable_webui)
        self.assertEqual(settings.blacklisted_handles, ("bad", "worse", "worst"))
        self.assertEqual(len(settings.torrent_trackers), 2)
        self.assertEqual(
            settings.effective_tracker_policy_url,
            "https://policy.example/api/v2/torrents/tracker-policy/",
        )
        self.assertEqual(settings.tracker_policy_timeout, 12.5)
        self.assertTrue(settings.qbittorrent_enabled)
        self.assertEqual(settings.qbittorrent_url, "https://qbit.example/api")
        self.assertEqual(settings.qbittorrent_api_key, "qbt_" + "a" * 28)
        self.assertEqual(settings.qbittorrent_data_dir, Path("/archive-in-qbit"))
        self.assertEqual(settings.qbittorrent_timeout, 11)
        self.assertEqual(settings.qbittorrent_ready_timeout, 22)
        self.assertEqual(settings.qbittorrent_poll_interval, 0.25)
        self.assertEqual(settings.qbittorrent_recheck_interval, 33)
        self.assertEqual(settings.qbittorrent_category, "archive")
        self.assertEqual(settings.qbittorrent_tag, "winter")
        self.assertTrue(settings.publish_enabled)
        self.assertEqual(
            settings.publish_url,
            "https://index.example/api/v2/torrents/publish/",
        )
        self.assertEqual(settings.publish_token, "secret-token")
        self.assertEqual(settings.publish_concurrency, 3)
        self.assertEqual(settings.publish_timeout, 17.5)
        self.assertTrue(settings.enable_catalog_details)
        self.assertTrue(settings.enable_archive_inspector)

    def test_derives_tracker_policy_as_publish_endpoint_sibling(self):
        settings = Settings.from_env(
            {
                "MIRROR_PUBLISH_URL": (
                    "https://index.example/prefix/api/v2/torrents/publish?ignored=1"
                )
            }
        )

        self.assertEqual(
            settings.effective_tracker_policy_url,
            "https://index.example/prefix/api/v2/torrents/tracker-policy/",
        )

    def test_uses_process_environment_when_not_injected(self):
        with patch.dict("os.environ", {"MIRROR_ENABLE_WEBUI": "true"}, clear=True):
            self.assertTrue(Settings.from_env().enable_webui)

    def test_rejects_invalid_configuration(self):
        cases = [
            ({"MIRROR_ENABLE_WEBUI": "perhaps"}, "boolean"),
            ({"MIRROR_API_MAX_PAGES": "wat"}, "integer"),
            ({"MIRROR_API_MAX_PAGES": "0"}, "at least"),
            ({"MIRROR_LBRY_CONCURRENCY": "0"}, "at least"),
            ({"MIRROR_LOOP_INTERVAL": "wat"}, "numeric"),
            ({"MIRROR_LOOP_INTERVAL": "nan"}, "finite"),
            ({"MIRROR_PUBLISH_TIMEOUT": "inf"}, "finite"),
            ({"MIRROR_LOOP_INTERVAL": "0"}, "at least"),
            ({"MIRROR_CYCLE_ERROR_INTERVAL": "0"}, "at least"),
            ({"MIRROR_API_ENDPOINT": "ftp://bad"}, "absolute HTTP"),
            ({"MIRROR_LBRY_URL": "http://user:pass@host"}, "credentials"),
            ({"MIRROR_ODYSEE_PROXY_URL": "not-a-url"}, "absolute HTTP"),
            ({"MIRROR_TORRENT_PIECE_LENGTH": "20000"}, "power of two"),
            ({"MIRROR_TORRENT_TRACKERS": "wat://tracker"}, "tracker URL"),
            (
                {"MIRROR_TORRENT_TRACKERS": "https://user:pass@tracker.example"},
                "tracker URL",
            ),
            ({"MIRROR_TRACKER_POLICY_URL": "ftp://policy"}, "absolute HTTP"),
            ({"MIRROR_TRACKER_POLICY_TIMEOUT": "0"}, "at least"),
            ({"MIRROR_QBITTORRENT_URL": "ftp://bad"}, "absolute HTTP"),
            (
                {"MIRROR_QBITTORRENT_ENABLED": "true"},
                "username and password",
            ),
            (
                {
                    "MIRROR_QBITTORRENT_ENABLED": "true",
                    "MIRROR_QBITTORRENT_API_KEY": "bad",
                },
                "qbt_ API key",
            ),
            (
                {
                    "MIRROR_QBITTORRENT_ENABLED": "true",
                    "MIRROR_QBITTORRENT_API_KEY": "qbt_" + "a" * 28,
                    "MIRROR_QBITTORRENT_USERNAME": "mirror",
                },
                "not both",
            ),
            ({"MIRROR_QBITTORRENT_DATA_DIR": "relative"}, "absolute path"),
            ({"MIRROR_QBITTORRENT_TAG": "bad,tag"}, "without commas"),
            (
                {"MIRROR_PUBLISH_ENABLED": "true"},
                "MIRROR_QBITTORRENT_ENABLED",
            ),
            (
                {
                    "MIRROR_PUBLISH_ENABLED": "true",
                    "MIRROR_QBITTORRENT_ENABLED": "true",
                    "MIRROR_QBITTORRENT_USERNAME": "mirror",
                    "MIRROR_QBITTORRENT_PASSWORD": "secret",
                },
                "MIRROR_PUBLISH_URL",
            ),
            (
                {
                    "MIRROR_PUBLISH_ENABLED": "true",
                    "MIRROR_PUBLISH_URL": "https://index.example/publish/",
                    "MIRROR_QBITTORRENT_ENABLED": "true",
                    "MIRROR_QBITTORRENT_USERNAME": "mirror",
                    "MIRROR_QBITTORRENT_PASSWORD": "secret",
                },
                "MIRROR_PUBLISH_TOKEN",
            ),
            ({"MIRROR_PUBLISH_TOKEN": "bad token"}, "non-whitespace"),
            ({"MIRROR_PUBLISH_CONCURRENCY": "0"}, "at least"),
            ({"MIRROR_PUBLISH_TIMEOUT": "0"}, "at least"),
        ]
        for env, message in cases:
            with (
                self.subTest(env=env),
                self.assertRaisesRegex(ConfigurationError, message),
            ):
                Settings.from_env(env)

    def test_qbittorrent_seed_defaults_true_and_follows_env(self):
        self.assertTrue(Settings.from_env({}).qbittorrent_seed)
        self.assertFalse(Settings.from_env({}).seeding_active)
        enabled = {
            "MIRROR_QBITTORRENT_ENABLED": "true",
            "MIRROR_QBITTORRENT_USERNAME": "mirror",
            "MIRROR_QBITTORRENT_PASSWORD": "secret",
        }
        self.assertTrue(Settings.from_env(enabled).seeding_active)
        download_only = Settings.from_env(
            enabled | {"MIRROR_QBITTORRENT_SEED": "false"}
        )
        self.assertFalse(download_only.qbittorrent_seed)
        self.assertFalse(download_only.seeding_active)
        with self.assertRaisesRegex(ConfigurationError, "boolean"):
            Settings.from_env({"MIRROR_QBITTORRENT_SEED": "maybe"})

    def test_lbry_network_defaults_preserve_current_behavior(self):
        settings = Settings.from_env({})
        self.assertTrue(settings.lbry_upnp)
        self.assertEqual(settings.lbry_tcp_port, 4444)
        self.assertEqual(settings.lbry_udp_port, 4444)
        self.assertTrue(settings.lbry_save_blobs)
        self.assertEqual(settings.lbry_announcers, 10)
        self.assertTrue(settings.lbry_reflect_streams)

    def test_lbry_network_follows_env(self):
        settings = Settings.from_env(
            {
                "MIRROR_LBRY_UPNP": "false",
                "MIRROR_LBRY_TCP_PORT": "5000",
                "MIRROR_LBRY_UDP_PORT": "5001",
                "MIRROR_LBRY_SAVE_BLOBS": "no",
                "MIRROR_LBRY_ANNOUNCERS": "0",
                "MIRROR_LBRY_REFLECT_STREAMS": "off",
            }
        )
        self.assertFalse(settings.lbry_upnp)
        self.assertEqual(settings.lbry_tcp_port, 5000)
        self.assertEqual(settings.lbry_udp_port, 5001)
        self.assertFalse(settings.lbry_save_blobs)
        self.assertEqual(settings.lbry_announcers, 0)
        self.assertFalse(settings.lbry_reflect_streams)

    def test_lbry_network_rejects_invalid_values(self):
        for env, message in (
            ({"MIRROR_LBRY_UPNP": "maybe"}, "boolean"),
            ({"MIRROR_LBRY_SAVE_BLOBS": "2"}, "boolean"),
            ({"MIRROR_LBRY_REFLECT_STREAMS": "x"}, "boolean"),
            ({"MIRROR_LBRY_TCP_PORT": "abc"}, "integer"),
            ({"MIRROR_LBRY_TCP_PORT": "0"}, "at least 1"),
            ({"MIRROR_LBRY_UDP_PORT": "65536"}, "between 1 and 65535"),
            ({"MIRROR_LBRY_TCP_PORT": "70000"}, "MIRROR_LBRY_TCP_PORT"),
            ({"MIRROR_LBRY_ANNOUNCERS": "-1"}, "at least 0"),
            ({"MIRROR_LBRY_ANNOUNCERS": "257"}, "between 0 and 256"),
        ):
            with (
                self.subTest(env=env),
                self.assertRaisesRegex(ConfigurationError, message),
            ):
                Settings.from_env(env)

    def test_publication_requires_seeding(self):
        with self.assertRaisesRegex(ConfigurationError, "MIRROR_QBITTORRENT_SEED"):
            Settings.from_env(
                {
                    "MIRROR_PUBLISH_ENABLED": "true",
                    "MIRROR_PUBLISH_URL": "https://index.example/publish/",
                    "MIRROR_PUBLISH_TOKEN": "secret",
                    "MIRROR_QBITTORRENT_ENABLED": "true",
                    "MIRROR_QBITTORRENT_SEED": "false",
                    "MIRROR_QBITTORRENT_USERNAME": "mirror",
                    "MIRROR_QBITTORRENT_PASSWORD": "secret",
                }
            )

    def test_index_base_url_derivation(self):
        default_settings = Settings.from_env({})
        self.assertEqual(default_settings.index_base_url, "https://guncadindex.com")

        custom_settings = Settings.from_env(
            {"MIRROR_API_ENDPOINT": "http://custom-index.internal:8000/api/v2/releases/"}
        )
        self.assertEqual(custom_settings.index_base_url, "http://custom-index.internal:8000")

        fallback_settings = Settings(endpoint="invalid-url-without-scheme")
        self.assertEqual(fallback_settings.index_base_url, "https://guncadindex.com")

