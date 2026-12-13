# HANDOFF: guncad-index-mirror (daailouivan fork, `v2-multisource`)

Notes for the next agent/person working in this fork. Keep this current: update it in the same commit as any code change.

## Branch `lbry-network-settings` (local only, NOT pushed)

Off `origin/v2-multisource` at 27d3c45 (the `MIRROR_QBITTORRENT_SEED` download-only commit).

### Why
With qBittorrent seeding off, the LBRY daemon still uploaded ~1.9 GB by serving blobs to peers on port 4444.
`start.sh` hard-coded `lbrynet start --no-save-files --no-share-usage-data --save-blobs --track-bandwidth --use-upnp`;
command-line flags beat `configfiles/daemon_settings.yml` and `LBRY_*` env, so there was no supported way to turn
UPnP off, move the ports, or stop announcing without replacing the start script.
Interim on hed-nas (System Administrator): port 4444 mappings removed and a bind-mounted start-script override with
`--no-use-upnp` (blob saving kept on). This branch makes that a setting so the override can be dropped.

### What changed
- `guncadmirror/settings.py`: new fields `lbry_upnp`, `lbry_tcp_port`, `lbry_udp_port`, `lbry_save_blobs`,
  `lbry_announcers`, `lbry_reflect_streams` (env `MIRROR_LBRY_UPNP`, `_TCP_PORT`, `_UDP_PORT`, `_SAVE_BLOBS`,
  `_ANNOUNCERS`, `_REFLECT_STREAMS`). Defaults reproduce the old hard-coded behaviour. Ports 1-65535, announcers 0-256.
  Parsing lives in `lbry_network_env()` so `start.sh`'s helper shares it.
- `guncadmirror/lbry_network.py` (new): precedence (**UI-saved value > env > default**), flag builder, read-only SQLite
  reader of `config_lbry_*` rows, the "applied" file, peer-port status, and the CLI `python3 -m guncadmirror.lbry_network flags`.
- `start.sh`: the supervisor loop runs that CLI before every `lbrynet` (re)start and passes the flags; if the helper
  fails it falls back to `--use-upnp --save-blobs` (the old flags) and logs why. Config banner lists the new env vars.
- `stats.py` / `webui.py` / `runtime.py` / `templates/index.html` / `static/styles.css`: "LBRY Network" section in the
  Configuration table, an edit dialog (`/api/lbry-network` GET/POST), and a status provider that calls lbrynet `status`
  every 15 s on a background thread (only started when a provider is set).
- Docs/config: README (new "LBRY Network" section), CHANGELOG, `guncad-mirror.env`, `docker-compose.yml` comment,
  `configfiles/daemon_settings.yml` comment. Unraid XML untouched.
- Tests: `tests/test_lbry_network.py` (new) plus additions in test_settings/test_stats/test_webui/test_runtime.

### Design facts (verified against lbry-sdk v0.113.0 source, `lbry/conf.py` and `lbry/dht/blob_announcer.py`)
- Every Setting gets a CLI flag: Toggles get `--x` and `--no-x`; Integers get `--tcp-port=N`, `--udp-port=N`,
  `--concurrent-blob-announcers=N`. CLI args are the highest-precedence layer in lbrynet.
- `concurrent_blob_announcers=0` is supported: the announcer loop is `while batch_size:`, so it never runs.
- `reflect_streams` (default true) uploads finished streams to reflector servers; cheap to expose, so it is included.
- `lbrynet status` has `upnp.{peer_redirect_set,dht_redirect_set,redirects,external_ip,gateway}` and
  `dht.peers_in_routing_table`. There is no way to test inbound reachability from inside the container, so the UI only
  reports "UPnP mapping active" / "UPnP on, no mapping" / "Unknown" and says it is not an external test.
- Existing UI settings persist in SQLite `mirror_settings` (key `config_<name>`, via `StatsCollector.set_setting_override`);
  the Python app reads them live, but lbrynet only reads its settings at startup, so these need a restart.
  `start.sh` opens the DB read-only (`mode=ro`) and silently uses env if it does not exist yet.
- "Restart pending": the helper writes the values lbrynet is started with to `/tmp/guncad-mirror-lbrynet-applied.json`
  (override path with `GUNCAD_LBRY_APPLIED_FILE`); the UI compares it to the effective values. If the file is missing the UI says "Unknown".
- The published compose `ports:` mapping is outside Mirror's control; the UI only sets lbrynet's own ports and UPnP.

### Testing
Venv: `/workspace/guncad-upstream-check/.venv-lbry` (requirements.txt + coverage).
`python -W error::ResourceWarning -m coverage run -m unittest discover`: 379 tests pass (342 before), total coverage 95%.
`lbry_network.py` is covered except the `__main__` guard line. Three pre-existing "unclosed database" ResourceWarnings from the migration tests also
appear on unmodified `v2-multisource`.
Not tested here: a real image build, real lbrynet start, or the dialog in a browser (no Docker/browser on this box).

### Documentation pass (same feature commit, amended)
Made the precedence and restart behaviour explicit everywhere it is described: values saved in the web UI override the
compose/env values, and a container restart applies them. Touched: `README.md`, `start.sh` (supervisor comment and
startup banner), `guncad-mirror.env`, `configfiles/daemon_settings.yml`, the `lbry_network.py` module docstring,
the LBRY network dialog text in `templates/index.html`, and `CHANGELOG.md`.

### Pending
- Navi approved pushing **only** this branch (`lbry-network-settings`) to origin. Do not push `v2-multisource`, tags, or open a PR unless he says so.

## Version 0.5.0 (separate commit after the feature commit)
Scheme: upstream releases are "Cut X.Y.Z" commits that only add a `# X.Y.Z` heading to `CHANGELOG.md` (e.g. `Cut 0.4.1`,
2b19eeb) and a matching git tag. There is no version in `pyproject.toml` or `__version__`; the web UI shows
`GUNCAD_COMMIT_TAG`/`GUNCAD_COMMIT_SHA` from the image build. The last released version is 0.4.1. Minor bumps were used
for feature releases (0.2.0, 0.3.0, 0.4.0), patch bumps for fixes, so this new feature is 0.4.1 -> 0.5.0.
Change: `# 0.5.0` heading added under `# Unreleased` in `CHANGELOG.md`, covering everything listed under Unreleased
since 0.4.1. **No git tag was created or pushed** (tag pushes were not approved); create/push tag `0.5.0` only if Navi asks.
- Build the image and confirm `lbrynet` starts with the new flags, then drop the bind-mounted `start-guncad-mirror.noupnp` override on hed-nas.
- Possible follow-up: a UI "restart lbrynet" button (`lbrynet stop` over RPC; the supervisor relaunches it with fresh flags in ~3 s, but in-flight LBRY downloads would fail and retry).
- Possible follow-up: reflect Unraid XML variables / docker-compose.gluetun.yml comments.
- The `5567/tcp` compose mapping is untouched (not investigated what it serves).
