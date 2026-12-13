"""lbrynet network settings: precedence, command-line flags, peer-port status.

Precedence for every setting, highest first:

1. A value saved from the web UI (SQLite `mirror_settings` key `config_<name>`).
   Values saved in the web UI override the compose/env values.
2. the `MIRROR_LBRY_*` environment variable (set in compose or the env file),
3. the built-in default (which preserves the historical hard-coded behaviour).

`start.sh` runs `python3 -m guncadmirror.lbry_network flags` every time it
(re)launches lbrynet, so the flags always reflect the saved values. lbrynet reads
its network settings only at startup, so a change made in the web UI is applied
by a container restart (which starts lbrynet again). The values lbrynet was last started with are recorded in
a small JSON file so the web UI can tell when a restart is still pending.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

from .settings import (
    FALSY,
    LBRY_ANNOUNCERS_MAX,
    LBRY_PORT_MAX,
    LBRY_PORT_MIN,
    TRUTHY,
    ConfigurationError,
    lbry_network_env,
)

OVERRIDE_PREFIX = "config_"
DEFAULT_APPLIED_FILE = "/tmp/guncad-mirror-lbrynet-applied.json"

# name -> kind. The names match Settings attributes and the `config_<name>`
# keys that StatsCollector.get_effective_setting already uses.
FIELD_KINDS: dict[str, str] = {
    "lbry_upnp": "bool",
    "lbry_tcp_port": "port",
    "lbry_udp_port": "port",
    "lbry_save_blobs": "bool",
    "lbry_announcers": "announcers",
    "lbry_reflect_streams": "bool",
}


@dataclass(frozen=True, slots=True)
class LbryNetwork:
    lbry_upnp: bool = True
    lbry_tcp_port: int = 4444
    lbry_udp_port: int = 4444
    lbry_save_blobs: bool = True
    lbry_announcers: int = 10
    lbry_reflect_streams: bool = True

    @classmethod
    def from_mapping(cls, values: Mapping[str, Any]) -> LbryNetwork:
        return cls(**{f.name: values[f.name] for f in fields(cls) if f.name in values})

    def as_dict(self) -> dict[str, bool | int]:
        return asdict(self)

    def flags(self) -> list[str]:
        """lbrynet `start` arguments. Command-line flags beat every YAML/env layer."""
        return [
            "--use-upnp" if self.lbry_upnp else "--no-use-upnp",
            f"--tcp-port={self.lbry_tcp_port}",
            f"--udp-port={self.lbry_udp_port}",
            "--save-blobs" if self.lbry_save_blobs else "--no-save-blobs",
            f"--concurrent-blob-announcers={self.lbry_announcers}",
            "--reflect-streams" if self.lbry_reflect_streams else "--no-reflect-streams",
        ]


def parse_value(name: str, raw: Any) -> bool | int | None:
    """Return a validated value, or None when `raw` is empty or invalid."""
    kind = FIELD_KINDS.get(name)
    if kind is None:
        return None
    if kind == "bool":
        if isinstance(raw, bool):
            return raw
        text = str(raw).strip().lower()
        if text in TRUTHY:
            return True
        if text in FALSY and text != "":
            return False
        return None
    if isinstance(raw, bool):
        return None
    try:
        text = str(raw).strip()
        number = int(text)
    except (TypeError, ValueError):
        return None
    if kind == "port":
        return number if LBRY_PORT_MIN <= number <= LBRY_PORT_MAX else None
    return number if 0 <= number <= LBRY_ANNOUNCERS_MAX else None


def resolve(base: LbryNetwork, overrides: Mapping[str, Any]) -> LbryNetwork:
    """Apply saved UI overrides on top of the env/default layer.

    Empty or invalid overrides are ignored, like StatsCollector.get_effective_setting.
    """
    values = base.as_dict()
    for name in FIELD_KINDS:
        parsed = parse_value(name, overrides.get(name, ""))
        if parsed is not None:
            values[name] = parsed
    return LbryNetwork.from_mapping(values)


def read_overrides(db_path: Path) -> dict[str, str]:
    """Read saved UI overrides without writing to the state database."""
    if not db_path.exists():
        return {}
    uri = f"{db_path.resolve().as_uri()}?mode=ro"
    connection = sqlite3.connect(uri, uri=True, timeout=10)
    try:
        rows = connection.execute("SELECT key, value FROM mirror_settings").fetchall()
    finally:
        connection.close()
    result: dict[str, str] = {}
    for key, value in rows:
        name = str(key)[len(OVERRIDE_PREFIX) :]
        if str(key).startswith(OVERRIDE_PREFIX) and name in FIELD_KINDS:
            result[name] = str(value)
    return result


def write_applied(path: Path, network: LbryNetwork) -> None:
    """Atomically record the values lbrynet is being started with."""
    path.parent.mkdir(parents=True, exist_ok=True)
    handle, temp_name = tempfile.mkstemp(dir=path.parent, prefix=".lbry-applied-")
    try:
        with os.fdopen(handle, "w") as stream:
            json.dump(network.as_dict(), stream, sort_keys=True)
        os.replace(temp_name, path)
    except BaseException:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise


def read_applied(path: Path) -> LbryNetwork | None:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    values: dict[str, Any] = {}
    for name in FIELD_KINDS:
        parsed = parse_value(name, data.get(name, ""))
        if parsed is None:
            return None
        values[name] = parsed
    return LbryNetwork.from_mapping(values)


def peer_port_status(
    network: LbryNetwork, status: Mapping[str, Any] | None
) -> dict[str, Any]:
    """Describe the peer (TCP) port from lbrynet `status` without guessing.

    lbrynet cannot test inbound reachability from outside the container, so the
    only positive signal available is an active UPnP mapping. Everything else is
    reported as unknown (or "unmapped" when UPnP is on but created no mapping).
    `network` should be the values lbrynet was started with.
    """
    result: dict[str, Any] = {
        "state": "unknown",
        "label": "Unknown",
        "detail": "lbrynet status is unavailable.",
        "tcp_port": network.lbry_tcp_port,
        "external_ip": None,
        "external_tcp_port": None,
        "dht_peers": None,
    }
    if not isinstance(status, Mapping):
        return result
    upnp = status.get("upnp")
    dht = status.get("dht")
    if isinstance(dht, Mapping) and isinstance(dht.get("peers_in_routing_table"), int):
        result["dht_peers"] = dht["peers_in_routing_table"]
    if isinstance(upnp, Mapping):
        external_ip = upnp.get("external_ip")
        if isinstance(external_ip, str) and external_ip:
            result["external_ip"] = external_ip
        redirects = upnp.get("redirects")
        if isinstance(redirects, Mapping) and isinstance(redirects.get("TCP"), int):
            result["external_tcp_port"] = redirects["TCP"]
    if not network.lbry_upnp:
        result["detail"] = (
            f"UPnP is off. Whether TCP {network.lbry_tcp_port} is reachable depends "
            "on a manual port forward or a published container port, which Mirror "
            "cannot test from inside the container."
        )
        return result
    if not isinstance(upnp, Mapping) or not isinstance(
        upnp.get("peer_redirect_set"), bool
    ):
        result["detail"] = "lbrynet did not report UPnP state."
        return result
    if upnp["peer_redirect_set"]:
        result.update(
            state="mapped",
            label="UPnP mapping active",
            detail=(
                f"UPnP created a mapping for TCP {network.lbry_tcp_port}. This is "
                "not an external reachability test."
            ),
        )
    else:
        result.update(
            state="unmapped",
            label="UPnP on, no mapping",
            detail=(
                "UPnP is on but lbrynet has not created a TCP mapping (no gateway "
                "found or mapping refused). A manual forward may still work."
            ),
        )
    return result


def state_db_path(env: Mapping[str, str]) -> Path:
    return Path(env.get("MIRROR_DATA_DIR", "/data")) / "mirror-state.sqlite3"


def applied_file_path(env: Mapping[str, str]) -> Path:
    return Path(env.get("GUNCAD_LBRY_APPLIED_FILE", DEFAULT_APPLIED_FILE))


def effective_flags(env: Mapping[str, str]) -> tuple[LbryNetwork, list[str]]:
    """Resolve env + saved UI values; returns the network and any warnings."""
    base = LbryNetwork.from_mapping(lbry_network_env(env))
    warnings: list[str] = []
    try:
        overrides = read_overrides(state_db_path(env))
    except sqlite3.Error as error:
        overrides = {}
        warnings.append(f"could not read saved web UI values ({error}); using env")
    return resolve(base, overrides), warnings


def main(argv: list[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    environment = os.environ if env is None else env
    if args != ["flags"]:
        print("usage: python3 -m guncadmirror.lbry_network flags", file=sys.stderr)
        return 2
    try:
        network, warnings = effective_flags(environment)
    except ConfigurationError as error:
        print(f"lbrynet network settings: {error}", file=sys.stderr)
        return 1
    for warning in warnings:
        print(f"lbrynet network settings: {warning}", file=sys.stderr)
    try:
        write_applied(applied_file_path(environment), network)
    except OSError as error:
        print(
            f"lbrynet network settings: cannot record applied values: {error}",
            file=sys.stderr,
        )
    print(f"lbrynet network settings: {network.as_dict()}", file=sys.stderr)
    for flag in network.flags():
        print(flag)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
