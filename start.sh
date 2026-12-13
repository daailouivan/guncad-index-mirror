#! /bin/bash
# GunCAD Mirror Docker entrypoint
set -euo pipefail

# What user should we drop privs to if we're root?
targetuser="mirror"

#
# We set this envvar in the Dockerfile
# Please DO NOT override this so you can run it in your shell
#
if [ -z "${GUNCAD_IN_DOCKER:-}" ]; then
	echo "Don't run this in your shell -- see the test scripts in contrib"
	echo "This is an entrypoint for the Docker container"
	exit 1
fi

# If we get this far, we should be in Docker

# If we're root, take advantage before dropping privs
# When we drop privs we'll just reexec the script as the target user, specified above
if [ "$(id -u)" -eq "0" ]; then
	echo "Running as root -- doing some preambulatory configuration"
	echo "  Preparing writable data roots..."
	mkdir -p /data/lbry /data/log /data/outbox /data/releases /var/lib/logrotate
	# Every file created by Mirror already belongs to UID 1000. Recursively
	# walking a hundreds-of-GB archive on every restart is both unnecessary and
	# catastrophically slow, so only repair the directories we must write into.
	chown "$targetuser:$targetuser" \
		/data \
		/data/lbry \
		/data/log \
		/data/releases \
		/home/"$targetuser" \
		/var/lib/logrotate
	chown -R "$targetuser:$targetuser" /data/outbox
	chown -f "$targetuser:$targetuser" /data/mirror-state.sqlite3* 2>/dev/null || true
	ls -alh /data
	echo "Pivoting to $targetuser"
	printf "Current args:"
	printf " %q" "$@"
	printf "\n"
	exec runuser -u "$targetuser" -- "$(realpath "$0")" "$@"
fi

# If we're here, we're an unprivileged user and should start the app up
echo "Running as user: $(whoami) (UID $(id -u))"
if [ -n "$GUNCAD_COMMIT_TAG" ]; then
	export GUNCAD_COMMIT_REF="$GUNCAD_COMMIT_TAG"
elif [ -n "$GUNCAD_COMMIT_SHA" ]; then
	export GUNCAD_COMMIT_REF="$GUNCAD_COMMIT_SHA"
else
	export GUNCAD_COMMIT_REF="master"
fi
echo "Git ref of build:"
echo "  GUNCAD_COMMIT_REF:             ${GUNCAD_COMMIT_REF:-Unset}"
echo "Configuration variables:"
echo "  TZ:                            ${TZ:-Unset (you should fix this)}"
echo "  MIRROR_API_ENDPOINT:           ${MIRROR_API_ENDPOINT:-Default}"
echo "  MIRROR_API_MAX_PAGES:          ${MIRROR_API_MAX_PAGES:-Default}"
echo "  MIRROR_MAX_RELEASES_PER_RUN:   ${MIRROR_MAX_RELEASES_PER_RUN:-Unlimited}"
echo "  MIRROR_LBRY_URL:               ${MIRROR_LBRY_URL:-Default}"
echo "  MIRROR_LBRY_CONCURRENCY:       ${MIRROR_LBRY_CONCURRENCY:-Default}"
echo "  MIRROR_LBRY_UPNP:              ${MIRROR_LBRY_UPNP:-true}"
echo "  MIRROR_LBRY_TCP_PORT:          ${MIRROR_LBRY_TCP_PORT:-4444}"
echo "  MIRROR_LBRY_UDP_PORT:          ${MIRROR_LBRY_UDP_PORT:-4444}"
echo "  MIRROR_LBRY_SAVE_BLOBS:        ${MIRROR_LBRY_SAVE_BLOBS:-true}"
echo "  MIRROR_LBRY_ANNOUNCERS:        ${MIRROR_LBRY_ANNOUNCERS:-10}"
echo "  MIRROR_LBRY_REFLECT_STREAMS:   ${MIRROR_LBRY_REFLECT_STREAMS:-true}"
echo "  (values saved in the web UI override these compose/env values; a container restart applies them; see README)"
echo "  MIRROR_ODYSEE_FALLBACK:        ${MIRROR_ODYSEE_FALLBACK:-Default}"
echo "  MIRROR_ODYSEE_PROXY_URL:       ${MIRROR_ODYSEE_PROXY_URL:-Default}"
echo "  MIRROR_ODYSEE_CONCURRENCY:     ${MIRROR_ODYSEE_CONCURRENCY:-Default}"
echo "  MIRROR_FINALIZE_CONCURRENCY:   ${MIRROR_FINALIZE_CONCURRENCY:-Default}"
echo "  MIRROR_BLACKLISTED_HANDLES:    ${MIRROR_BLACKLISTED_HANDLES:-Unset}"
echo "  MIRROR_ENABLE_WEBUI:           ${MIRROR_ENABLE_WEBUI:-Unset}"
echo "  MIRROR_RELEASE_MAX_SIZE:       ${MIRROR_RELEASE_MAX_SIZE:-Default}"
echo "  MIRROR_MIN_FREE_SPACE:         ${MIRROR_MIN_FREE_SPACE:-Default}"
echo "  MIRROR_CYCLE_ERROR_INTERVAL:   ${MIRROR_CYCLE_ERROR_INTERVAL:-Default}"
echo "  MIRROR_DOWNLOAD_TIMEOUT:       ${MIRROR_DOWNLOAD_TIMEOUT:-Default}"
echo "  MIRROR_TORRENT_PIECE_LENGTH:   ${MIRROR_TORRENT_PIECE_LENGTH:-Default}"
echo "  MIRROR_TORRENT_TRACKERS:       ${MIRROR_TORRENT_TRACKERS:-Unset}"
echo "  MIRROR_QBITTORRENT_ENABLED:    ${MIRROR_QBITTORRENT_ENABLED:-false}"
echo "  MIRROR_QBITTORRENT_SEED:       ${MIRROR_QBITTORRENT_SEED:-true}"
echo "  MIRROR_QBITTORRENT_URL:        ${MIRROR_QBITTORRENT_URL:-Default}"
echo "  MIRROR_QBITTORRENT_DATA_DIR:   ${MIRROR_QBITTORRENT_DATA_DIR:-Default}"
echo "  MIRROR_QBITTORRENT_TIMEOUT:    ${MIRROR_QBITTORRENT_TIMEOUT:-Default}"
echo "  MIRROR_QBITTORRENT_READY_TIMEOUT: ${MIRROR_QBITTORRENT_READY_TIMEOUT:-Default}"
echo "  MIRROR_QBITTORRENT_RECHECK_INTERVAL: ${MIRROR_QBITTORRENT_RECHECK_INTERVAL:-Default}"
if [ -n "${MIRROR_QBITTORRENT_API_KEY:-}" ]; then
	echo "  qBittorrent authentication:   API key configured"
elif [ -n "${MIRROR_QBITTORRENT_USERNAME:-}" ] && [ -n "${MIRROR_QBITTORRENT_PASSWORD:-}" ]; then
	echo "  qBittorrent authentication:   username/password configured"
else
	echo "  qBittorrent authentication:   Unset or incomplete"
fi
echo "  MIRROR_PUBLISH_ENABLED:        ${MIRROR_PUBLISH_ENABLED:-false}"
echo "  MIRROR_PUBLISH_URL:            ${MIRROR_PUBLISH_URL:-Unset}"
echo "  MIRROR_PUBLISH_CONCURRENCY:    ${MIRROR_PUBLISH_CONCURRENCY:-Default}"
echo "  MIRROR_PUBLISH_TIMEOUT:        ${MIRROR_PUBLISH_TIMEOUT:-Default}"
if [ -n "${MIRROR_PUBLISH_TOKEN:-}" ]; then
	echo "  Index publication bearer:     Configured"
else
	echo "  Index publication bearer:     Unset"
fi
echo ""
echo "If you have any questions or concerns, reach out:"
echo "  Source (and docs):             https://gitlab.com/guncad-index/mirror"
echo "  Twitter:                       https://x.com/theshittinator"
echo "  Matrix:                        https://matrix.to/#/#guncad-index:matrix.org"
echo ""
echo "Support the project on ko-fi: https://ko-fi.com/theshittinator"
echo ""

# Spin up lbrynet
mkdir -p ~/.local/share
mkdir -p /data/lbry
mkdir -p /data/log
mkdir -p /data/outbox
mkdir -p /data/releases
if ! [ -e ~/.local/share/lbry ]; then
	ln -s /data/lbry ~/.local/share/lbry
fi
# Copy in configs
mkdir -p ~/.local/share/lbry/lbrynet
cp /app/configfiles/daemon_settings.yml ~/.local/share/lbry/lbrynet/daemon_settings.yml

lbrynet_pid_file="/tmp/guncad-mirror-lbrynet.pid"
lbrynet_supervisor_pid=""
logrotate_pid=""

rotate_logs() {
	set +e
	stop_requested=0
	sleep_pid=""

	# shellcheck disable=SC2329  # Called indirectly by the signal trap below.
	request_stop() {
		stop_requested=1
		if [ -n "$sleep_pid" ] && kill -0 "$sleep_pid" 2>/dev/null; then
			kill -TERM "$sleep_pid" 2>/dev/null
		fi
	}

	trap request_stop TERM INT HUP

	while [ "$stop_requested" -eq 0 ]; do
		if ! logrotate /etc/logrotate.d/lbrynet; then
			echo "logrotate failed; retrying in one hour" >&2
		fi
		if [ "$stop_requested" -ne 0 ]; then
			break
		fi

		sleep 3600 &
		sleep_pid=$!
		while true; do
			wait "$sleep_pid"
			# A trapped signal interrupts wait before sleep necessarily exits.
			if ! kill -0 "$sleep_pid" 2>/dev/null; then
				break
			fi
		done
		sleep_pid=""
	done
}

supervise_lbrynet() {
	set +e
	stop_requested=0
	child_pid=""

	# shellcheck disable=SC2329  # Called indirectly by the signal trap below.
	request_stop() {
		stop_requested=1
		if [ -n "$child_pid" ] && kill -0 "$child_pid" 2>/dev/null; then
			kill -TERM "$child_pid" 2>/dev/null
		fi
	}

	wait_for_child() {
		while true; do
			wait "$child_pid"
			child_status=$?
			# A trapped signal interrupts wait before the child necessarily exits.
			# Wait again so lbrynet can finish its database and header flushes.
			if ! kill -0 "$child_pid" 2>/dev/null; then
				break
			fi
		done
	}

	trap request_stop TERM INT HUP

	while [ "$stop_requested" -eq 0 ]; do
		# Network flags come from the MIRROR_LBRY_* env vars (set in compose/.env)
		# and any values saved in the web UI. Values saved in the web UI override
		# the compose/env values; precedence is web UI > env > default. lbrynet
		# reads them only at startup, so a web UI change is applied by a container
		# restart (the flags are resolved each time lbrynet is launched). If the
		# helper fails we fall back to the historical defaults so lbrynet still
		# starts.
		if lbry_flag_output=$(python3 -m guncadmirror.lbry_network flags 2>>/data/log/lbrynet.log); then
			mapfile -t lbry_network_flags <<< "$lbry_flag_output"
		else
			echo "could not resolve lbrynet network settings; using defaults" >&2
			lbry_network_flags=(--use-upnp --save-blobs)
		fi
		lbrynet start \
			--no-save-files \
			--no-share-usage-data \
			--track-bandwidth \
			"${lbry_network_flags[@]}" \
			>> /data/log/lbrynet.log 2>&1 &
		child_pid=$!
		printf '%s\n' "$child_pid" > "$lbrynet_pid_file"
		wait_for_child
		rm -f "$lbrynet_pid_file"

		if [ "$stop_requested" -ne 0 ]; then
			break
		fi

		echo "lbrynet exited with status $child_status; restarting in 3 seconds"
		sleep 3 &
		child_pid=$!
		wait_for_child
		child_pid=""
	done
}

stop_lbrynet() {
	app_status=$?
	trap - EXIT INT TERM HUP

	if [ -n "$logrotate_pid" ] && kill -0 "$logrotate_pid" 2>/dev/null; then
		kill -TERM "$logrotate_pid" 2>/dev/null || true
		wait "$logrotate_pid" 2>/dev/null || true
	fi

	if [ -n "$lbrynet_supervisor_pid" ] && kill -0 "$lbrynet_supervisor_pid" 2>/dev/null; then
		echo "Stopping lbrynet and flushing its persistent state"
		kill -TERM "$lbrynet_supervisor_pid" 2>/dev/null || true

		shutdown_deadline=$((SECONDS + 90))
		while kill -0 "$lbrynet_supervisor_pid" 2>/dev/null; do
			if [ "$SECONDS" -ge "$shutdown_deadline" ]; then
				echo "lbrynet did not stop within 90 seconds; forcing it down" >&2
				if [ -r "$lbrynet_pid_file" ]; then
					read -r child_pid < "$lbrynet_pid_file"
					kill -KILL "$child_pid" 2>/dev/null || true
				fi
				kill -KILL "$lbrynet_supervisor_pid" 2>/dev/null || true
				break
			fi
			sleep 1
		done
		wait "$lbrynet_supervisor_pid" 2>/dev/null || true
	fi

	rm -f "$lbrynet_pid_file"
	exit "$app_status"
}

trap stop_lbrynet EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

rotate_logs &
logrotate_pid=$!
supervise_lbrynet &
lbrynet_supervisor_pid=$!

# Now move on to Python
python3 -m guncadmirror "$@" 2>&1 | tee -a /data/log/guncadmirror.log
