#!/usr/bin/env python3
"""Apply Mirror's private qBittorrent control-plane configuration."""

from __future__ import annotations

import base64
import configparser
import hashlib
import os
from pathlib import Path

CONFIG_PATH = Path("/config/qBittorrent/config/qBittorrent.conf")
PASSWORD_ITERATIONS = 100_000


def configured_torrenting_port() -> int:
    raw_port = os.environ.get("QBT_TORRENTING_PORT", "6881")
    port_file = os.environ.get("QBT_TORRENTING_PORT_FILE", "").strip()
    if port_file:
        try:
            forwarded_port = Path(port_file).read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            forwarded_port = ""
        if forwarded_port:
            raw_port = forwarded_port
    try:
        port = int(raw_port)
    except ValueError as error:
        raise SystemExit("qBittorrent ports must be integers") from error
    if not 1 <= port <= 65535:
        raise SystemExit("qBittorrent ports must be between 1 and 65535")
    return port


def required_environment(name: str) -> str:
    value = os.environ.get(name, "")
    if not value:
        raise SystemExit(f"{name} must be set")
    if "\n" in value or "\r" in value:
        raise SystemExit(f"{name} must not contain newlines")
    return value


def password_hash(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac(
        "sha512",
        password.encode(),
        salt,
        PASSWORD_ITERATIONS,
    )
    encoded_salt = base64.b64encode(salt).decode()
    encoded_digest = base64.b64encode(digest).decode()
    return f'"@ByteArray({encoded_salt}:{encoded_digest})"'


def environment_boolean(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "on"}:
        return True
    if value in {"0", "false", "no", "off"}:
        return False
    raise SystemExit(f"{name} must be a boolean value")


def configure() -> None:
    username = required_environment("QBITTORRENT_USERNAME")
    password = required_environment("QBITTORRENT_PASSWORD")
    host_header_validation = environment_boolean(
        "QBITTORRENT_HOST_HEADER_VALIDATION", True
    )
    localhost_auth = environment_boolean("QBITTORRENT_LOCALHOST_AUTH", True)
    queueing = environment_boolean("QBITTORRENT_QUEUEING", False)
    try:
        webui_port = int(os.environ.get("QBT_WEBUI_PORT", "8080"))
    except ValueError as error:
        raise SystemExit("qBittorrent Web UI port must be an integer") from error
    if not 1 <= webui_port <= 65535:
        raise SystemExit("qBittorrent ports must be between 1 and 65535")
    torrenting_port = configured_torrenting_port()
    # The upstream entrypoint turns QBT_TORRENTING_PORT into a command-line
    # argument after this wrapper exits. Keep that argument aligned with the
    # persisted Gluetun lease instead of letting it override the config file.
    os.environ["QBT_TORRENTING_PORT"] = str(torrenting_port)

    config = configparser.RawConfigParser(interpolation=None, strict=False)
    config.optionxform = str
    if CONFIG_PATH.exists():
        config.read(CONFIG_PATH)
    for section in ("BitTorrent", "LegalNotice", "Meta", "Preferences"):
        if not config.has_section(section):
            config.add_section(section)

    config["BitTorrent"].update(
        {
            r"Session\DefaultSavePath": "/downloads",
            r"Session\Port": str(torrenting_port),
            r"Session\QueueingSystemEnabled": str(queueing).lower(),
        }
    )
    config["LegalNotice"]["Accepted"] = "true"
    config["Meta"]["MigrationVersion"] = "9999"
    config["Preferences"].update(
        {
            r"WebUI\Address": "*",
            r"WebUI\AuthSubnetWhitelistEnabled": "false",
            r"WebUI\CSRFProtection": "true",
            r"WebUI\ClickjackingProtection": "true",
            r"WebUI\HostHeaderValidation": str(host_header_validation).lower(),
            r"WebUI\LocalHostAuth": str(localhost_auth).lower(),
            r"WebUI\Password_PBKDF2": password_hash(password),
            r"WebUI\Port": str(webui_port),
            r"WebUI\SecureCookie": "false",
            r"WebUI\ServerDomains": "qbittorrent",
            r"WebUI\UseUPnP": "false",
            r"WebUI\Username": username,
        }
    )

    CONFIG_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = CONFIG_PATH.with_suffix(".tmp")
    with temporary.open("w", encoding="utf-8") as output:
        config.write(output, space_around_delimiters=False)
    temporary.chmod(0o600)
    temporary.replace(CONFIG_PATH)


if __name__ == "__main__":
    configure()
    os.execv("/entrypoint.sh", ["/entrypoint.sh", *os.sys.argv[1:]])
