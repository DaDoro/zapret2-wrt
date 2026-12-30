# Status JSON (schema 1) and human-readable status generator for zapret2-wrt

_z2_read_manifest_version() {
	for mf in "$Z2_ETC_DIR/presets/manifest.json" "$Z2_SHARE_DIR/presets/manifest.json"; do
		if [ -r "$mf" ]; then
			ver="$(awk '
				BEGIN {
					depth = 0; bdepth = 0; expect_key = 0; want_colon = 0; want_val = 0
					in_str = 0; skip_esc = 0; reading_key = 0; reading_val = 0
					str_buf = ""; found = 0; result = ""
				}
				{
					line = $0
					len = length(line)
					for (i = 1; i <= len; i++) {
						c = substr(line, i, 1)
						if (in_str) {
							if (skip_esc) {
								if (reading_key || reading_val) {
									if (c == "\"" || c == "\\" || c == "/") str_buf = str_buf c
									else if (c == "b") str_buf = str_buf "\b"
									else if (c == "f") str_buf = str_buf "\f"
									else if (c == "n") str_buf = str_buf "\n"
									else if (c == "r") str_buf = str_buf "\r"
									else if (c == "t") str_buf = str_buf "\t"
									else str_buf = str_buf "\\" c
								}
								skip_esc = 0
							} else if (c == "\\") {
								skip_esc = 1
							} else if (c == "\"") {
								in_str = 0
								if (reading_key) {
									reading_key = 0
									if (str_buf == "version") want_colon = 1
								} else if (reading_val) {
									reading_val = 0
									result = str_buf
									found = 1
									exit 0
								}
							} else if (reading_key || reading_val) {
								str_buf = str_buf c
							}
							continue
						}
						if (c == " " || c == "\t" || c == "\r" || c == "\n") continue
						if (want_val) {
							want_val = 0
							if (c == "\"") {
								in_str = 1; skip_esc = 0; reading_val = 1; str_buf = ""
								continue
							}
						}
						if (want_colon) {
							want_colon = 0
							if (c == ":") {
								want_val = 1
								continue
							}
						}
						if (c == "\"") {
							in_str = 1; skip_esc = 0
							if (depth == 1 && bdepth == 0 && expect_key) {
								expect_key = 0; reading_key = 1; str_buf = ""
							}
						} else if (c == "{") {
							depth++
							if (depth == 1 && bdepth == 0) expect_key = 1
						} else if (c == "}") {
							depth--; expect_key = 0
						} else if (c == "[") {
							bdepth++
						} else if (c == "]") {
							bdepth--
						} else if (c == ",") {
							if (depth == 1 && bdepth == 0) expect_key = 1
						}
					}
				}
				END {
					if (found && result != "") printf "%s\n", result
				}
			' "$mf" 2>/dev/null || true)"
			if [ -n "$ver" ]; then
				printf '%s\n' "$ver"
				return 0
			fi
		fi
	done
	printf 'builtin\n'
}

_z2_read_pkg_version() {
	if [ -r "$Z2_SHARE_DIR/VERSION" ]; then
		ver="$(awk 'NR == 1 { sub(/\r$/, ""); print; exit }' "$Z2_SHARE_DIR/VERSION" 2>/dev/null || true)"
		if [ -n "$ver" ]; then
			printf '%s\n' "$ver"
			return 0
		fi
	fi
	if command -v apk >/dev/null 2>&1; then
		ver="$(apk info -v zapret2-wrt 2>/dev/null | awk 'NR == 1 { sub(/^zapret2-wrt-/, ""); print; exit }' || true)"
		if [ -n "$ver" ]; then
			printf '%s\n' "$ver"
			return 0
		fi
	fi
	if command -v opkg >/dev/null 2>&1; then
		ver="$(opkg list-installed zapret2-wrt 2>/dev/null | awk 'NR == 1 { print $3; exit }' || true)"
		if [ -n "$ver" ]; then
			printf '%s\n' "$ver"
			return 0
		fi
	fi
	printf '0.1.0\n'
}

_z2_read_nfqws2_version() {
	if [ -x "$Z2_NFQWS2" ] || command -v "$Z2_NFQWS2" >/dev/null 2>&1; then
		raw="$("$Z2_NFQWS2" --version 2>&1 | awk 'NR == 1 { sub(/\r$/, ""); print; exit }' || true)"
		ver="$(Z2_VER_RAW="$raw" awk 'BEGIN {
			s = ENVIRON["Z2_VER_RAW"]
			if (match(s, /[0-9]+\.[0-9]+(\.[0-9]+)?/)) {
				print substr(s, RSTART, RLENGTH)
			} else if (s != "") {
				print s
			} else {
				print "unknown"
			}
		}')"
		printf '%s\n' "$ver"
		return 0
	fi
	printf 'unknown\n'
}

# Shared by apply, watchdog, tester and status. A missing measurement (2)
# must never confirm a launch or trigger a blind restart in the watchdog.
z2_runtime_check() (
	_rt_pid="$(z2_nfqws2_pid 2>/dev/null)" || _rt_pid=
	if ! z2_is_uint "$_rt_pid" || [ "$_rt_pid" -le 0 ] || ! kill -0 "$_rt_pid" 2>/dev/null; then
		echo nfqws2_not_running
		return 1
	fi
	if [ ! -r "$Z2_NFQUEUE_PROC" ]; then
		echo nfqueue_unavailable
		return 2
	fi
	_rt_queue="$(awk -v q="$Z2_QNUM" '$1 == q { print "registered"; exit }' "$Z2_NFQUEUE_PROC" 2>/dev/null)" || {
		echo nfqueue_unavailable
		return 2
	}
	[ -n "$_rt_queue" ] || { echo nfqueue_missing; return 1; }
	command -v nft >/dev/null 2>&1 || { echo nft_unavailable; return 2; }
	_rt_table="$(nft list table inet "$Z2_NFT_TABLE" 2>/dev/null)" || { echo nft_table_missing; return 1; }
	PORTS_TCP=""
	PORTS_UDP=""
	if [ -r "$Z2_RUN_DIR/ports.env" ]; then
		. "$Z2_RUN_DIR/ports.env"
	fi
	# Match a queue statement for each active transport and this queue number.
	# nft prints both "queue flags bypass to 200" and "queue num 200 bypass".
	printf '%s\n' "$_rt_table" | awk -v tcp="$PORTS_TCP" -v udp="$PORTS_UDP" -v q="$Z2_QNUM" '
		/queue/ && $0 ~ ("queue[ \t]+([a-z]+[ \t]+)*" q "([^0-9]|$)") {
			if ($0 ~ /tcp (dport|sport)/) t = 1
			if ($0 ~ /udp (dport|sport)/) u = 1
		}
		END { exit ((tcp != "" && !t) || (udp != "" && !u)) }
	' || { echo nft_rules_missing; return 1; }
	return 0
)

_z2_collect_status_vars() {
	ST_NOW="$(date +%s 2>/dev/null || echo 0)"
	z2_is_uint "$ST_NOW" || ST_NOW=0

	ST_ENABLED_RAW="$(z2_uci_get main enabled 1)"
	if [ "$ST_ENABLED_RAW" = "1" ]; then
		ST_ENABLED="true"
	else
		ST_ENABLED="false"
	fi

	ST_SAVED_MODE="$(z2_uci_get main mode preset)"
	ST_SAVED_PRESET="$(z2_uci_get main preset general_ALT13)"
	[ "$ST_SAVED_MODE" != "expert" ] || ST_SAVED_PRESET="custom"
	ST_SAVED_UCI="$Z2_UCI_FILE"
	ST_PENDING=false
	ST_PID="$(z2_nfqws2_pid 2>/dev/null || true)"
	if [ -n "$ST_PID" ] && z2_is_uint "$ST_PID" && kill -0 "$ST_PID" 2>/dev/null; then
		ST_RUNNING="true"
		if [ -s "$Z2_RUN_DIR/active.uci" ]; then
			Z2_UCI_FILE="$Z2_RUN_DIR/active.uci"
			if command -v cmp >/dev/null 2>&1; then
				cmp -s "$Z2_UCI_FILE" "${ST_SAVED_UCI:-$Z2_CONFIG_FILE}" || ST_PENDING=true
			else
				_act_hash="$(sha256sum < "$Z2_UCI_FILE")"
				_cfg_hash="$(sha256sum < "${ST_SAVED_UCI:-$Z2_CONFIG_FILE}")"
				[ "$_act_hash" = "$_cfg_hash" ] || ST_PENDING=true
			fi
		fi
	else
		ST_RUNNING="false"
		ST_PID=0
	fi
	ST_MODE="$(z2_uci_get main mode preset)"
	ST_PRESET_UCI="$(z2_uci_get main preset general_ALT13)"
	ST_DEBUG_LOG="$(z2_uci_get main debug_log 0)"
	ST_AUTOHOST_RAW="$(z2_uci_get main autohostlist 0)"
	if [ "$ST_AUTOHOST_RAW" = "1" ]; then
		ST_AUTOHOST="true"
	else
		ST_AUTOHOST="false"
	fi

	ST_GAME_FILTER="$(z2_uci_get flowseal game_filter disabled)"
	ST_IPSET_MODE="$(z2_uci_get flowseal ipset_mode none)"
	ST_YOUTUBE_WS="$(z2_uci_get flowseal youtube_ws disabled)"
	ST_FLOWOFFLOAD="$(z2_uci_get network flowoffload hardware)"

	Z2_UCI_FILE="$ST_SAVED_UCI"
	if [ -r "$Z2_RUN_DIR/debug_until" ]; then
		read -r _debug_until < "$Z2_RUN_DIR/debug_until" || true
		if z2_is_uint "$_debug_until" && [ "$_debug_until" -gt "$ST_NOW" ]; then ST_DEBUG_LOG=1; fi
	fi

	ST_UPTIME=0
	ST_RSS_KB=0
	if [ "$ST_RUNNING" = "true" ]; then
		if [ -r "$Z2_RUN_DIR/start_ts" ]; then
			start_ts="$(awk 'NR == 1 { print $1; exit }' "$Z2_RUN_DIR/start_ts" 2>/dev/null || true)"
			if z2_is_uint "$start_ts" && [ "$ST_NOW" -ge "$start_ts" ]; then
				ST_UPTIME=$((ST_NOW - start_ts))
			fi
		elif [ -r "/proc/$ST_PID/stat" ] && [ -r /proc/uptime ]; then
			ST_UPTIME="$(awk '
				FILENAME == ARGV[1] { sys_up = int($1); next }
				{
					# Extract field 22 (starttime in jiffies) safely past comm (...)
					rp = index($0, ")")
					rest = (rp > 0 ? substr($0, rp + 2) : $0)
					split(rest, f, " ")
					start_j = f[20] + 0
					u = sys_up - int(start_j / 100)
					print (u > 0 ? u : 0)
				}
			' /proc/uptime "/proc/$ST_PID/stat" 2>/dev/null || echo 0)"
			z2_is_uint "$ST_UPTIME" || ST_UPTIME=0
		fi
		if [ -r "/proc/$ST_PID/status" ]; then
			ST_RSS_KB="$(awk '/^VmRSS:/ { print $2; exit }' "/proc/$ST_PID/status" 2>/dev/null || echo 0)"
			z2_is_uint "$ST_RSS_KB" || ST_RSS_KB=0
		fi
	fi

	ST_RESPAWN=null
	if [ -r "$Z2_RUN_DIR/respawn_count" ]; then
		rc_val="$(awk 'NR == 1 { print $1; exit }' "$Z2_RUN_DIR/respawn_count" 2>/dev/null || true)"
		z2_is_uint "$rc_val" && ST_RESPAWN="$rc_val"
	fi

	ST_VER_PKG="$(_z2_read_pkg_version)"
	ST_VER_NFQ="$(_z2_read_nfqws2_version)"
	ST_VER_PRESETS="$(_z2_read_manifest_version)"

	ST_PORTS_TCP=""
	ST_PORTS_UDP=""
	ST_PRESET_ID="$ST_PRESET_UCI"
	ST_PRESET_NAME="$ST_PRESET_UCI"
	if [ "$ST_MODE" = expert ]; then ST_PRESET_ID=custom; ST_PRESET_NAME=custom; fi
	ST_TCP_TS_RAW="0"

	if [ "$ST_RUNNING" = true ] && [ -r "$Z2_RUN_DIR/ports.env" ]; then
		PORTS_TCP=""
		PORTS_UDP=""
		PRESET_ID=""
		PRESET_NAME=""
		TCP_TS_REQUIRED="0"
		# shellcheck disable=SC1090
		. "$Z2_RUN_DIR/ports.env" >/dev/null 2>&1 || true
		ST_PORTS_TCP="$PORTS_TCP"
		ST_PORTS_UDP="$PORTS_UDP"
		[ -n "$PRESET_ID" ] && ST_PRESET_ID="$PRESET_ID"
		[ -n "$PRESET_NAME" ] && ST_PRESET_NAME="$PRESET_NAME"
		ST_TCP_TS_RAW="$TCP_TS_REQUIRED"
	fi
	if [ "$ST_TCP_TS_RAW" = "1" ]; then
		ST_TCP_TS="true"
	else
		ST_TCP_TS="false"
	fi

	ST_FW4_CONFLICT="false"
	if [ "$ST_FLOWOFFLOAD" != "donttouch" ] && command -v uci >/dev/null 2>&1; then
		fw4_offload="$(uci -q get firewall.@defaults[0].flow_offloading 2>/dev/null || true)"
		if [ "$fw4_offload" = "1" ]; then
			ST_FW4_CONFLICT="true"
		fi
	fi

	excl_ips="$(z2_uci_get_list devices excluded_ips | awk 'NF { c++ } END { print c + 0 }')"
	excl_macs="$(z2_uci_get_list devices excluded_macs | awk 'NF { c++ } END { print c + 0 }')"
	z2_is_uint "$excl_ips" || excl_ips=0
	z2_is_uint "$excl_macs" || excl_macs=0
	ST_EXCLUDED_DEVICES=$((excl_ips + excl_macs))

	ST_PKT_TCP=null
	ST_PKT_UDP=null
	if command -v z2_nft_packets_counters >/dev/null 2>&1; then
		cnts="$(z2_nft_packets_counters 2>/dev/null || true)"
		p_tcp="$(printf '%s\n' "$cnts" | awk '{ print $1; exit }')"
		p_udp="$(printf '%s\n' "$cnts" | awk '{ print $2; exit }')"
		z2_is_uint "$p_tcp" && ST_PKT_TCP="$p_tcp"
		z2_is_uint "$p_udp" && ST_PKT_UDP="$p_udp"
	fi

	ST_QUEUE_DROPPED=null
	ST_USER_DROPPED=null
	if [ -r "$Z2_NFQUEUE_PROC" ]; then
		# Linux nfnetlink_queue: qnum peer_pid queue_total copy_mode copy_range queue_dropped user_dropped id_seq refcnt
		qline="$(Z2_Q="$Z2_QNUM" awk '$1 == ENVIRON["Z2_Q"] { print $6, $7; exit }' "$Z2_NFQUEUE_PROC" 2>/dev/null || true)"
		qd="$(printf '%s\n' "$qline" | awk '{ print $1; exit }')"
		ud="$(printf '%s\n' "$qline" | awk '{ print $2; exit }')"
		z2_is_uint "$qd" && ST_QUEUE_DROPPED="$qd"
		z2_is_uint "$ud" && ST_USER_DROPPED="$ud"
	fi

	ST_RUNTIME_RC=0
	ST_RUNTIME_ISSUE="$(z2_runtime_check)" || ST_RUNTIME_RC=$?
	case "$ST_RUNTIME_ISSUE" in
		nft_*|nfqws2_not_running) ST_PKT_TCP=null; ST_PKT_UDP=null ;;
	esac

	ST_ISSUES_JSON=""
	ST_HAS_ISSUES=0
	_z2_add_issue() {
		iss="$1"
		ST_HAS_ISSUES=1
		if [ -n "$ST_ISSUES_JSON" ]; then
			ST_ISSUES_JSON="${ST_ISSUES_JSON}, \"${iss}\""
		else
			ST_ISSUES_JSON="\"${iss}\""
		fi
	}
	[ "$ST_FW4_CONFLICT" = "true" ] && _z2_add_issue "fw4_offload_conflict"
	[ "$ST_DEBUG_LOG" = "1" ] && _z2_add_issue "debug_log_enabled"
	if z2_is_uint "$ST_QUEUE_DROPPED" && [ "$ST_QUEUE_DROPPED" -gt 0 ]; then
		_z2_add_issue "queue_dropped"
	fi

	if [ "$ST_RUNNING" = "false" ] && { [ "$ST_ENABLED" = "false" ] || [ -f "$Z2_RUN_DIR/manual-stop" ]; }; then
		ST_HEALTH="stopped"
	elif [ "$ST_RUNTIME_RC" -ne 0 ]; then
		_z2_add_issue "$ST_RUNTIME_ISSUE"
		if [ "$ST_RUNTIME_RC" -eq 2 ]; then ST_HEALTH="unknown"; else ST_HEALTH="down"; fi
	elif [ "$ST_HAS_ISSUES" -eq 1 ]; then
		ST_HEALTH="degraded"
	else
		ST_HEALTH="ok"
	fi

	ST_EV_TYPE="unknown"
	ST_EV_TS=0
	ST_EV_REASON=""
	if [ -r "$Z2_RUN_DIR/last_event.env" ]; then
		EVENT_TYPE=""
		EVENT_TS=""
		EVENT_REASON=""
		# shellcheck disable=SC1090
		. "$Z2_RUN_DIR/last_event.env" >/dev/null 2>&1 || true
		[ -n "$EVENT_TYPE" ] && ST_EV_TYPE="$EVENT_TYPE"
		z2_is_uint "$EVENT_TS" && ST_EV_TS="$EVENT_TS"
		ST_EV_REASON="$EVENT_REASON"
	fi
}

z2_status_json() {
	_z2_collect_status_vars

	mkdir -p "$Z2_RUN_DIR" || return 1
	tmp_json="$Z2_RUN_DIR/status.json.tmp.$$"

	j_health="$(z2_json_escape "$ST_HEALTH")"
	j_ver_pkg="$(z2_json_escape "$ST_VER_PKG")"
	j_ver_nfq="$(z2_json_escape "$ST_VER_NFQ")"
	j_ver_pre="$(z2_json_escape "$ST_VER_PRESETS")"
	j_mode="$(z2_json_escape "$ST_MODE")"
	j_pname="$(z2_json_escape "$ST_PRESET_NAME")"
	j_pid="$(z2_json_escape "$ST_PRESET_ID")"
	j_gf="$(z2_json_escape "$ST_GAME_FILTER")"
	j_ipset="$(z2_json_escape "$ST_IPSET_MODE")"
	j_ytws="$(z2_json_escape "$ST_YOUTUBE_WS")"
	j_ptcp="$(z2_json_escape "$ST_PORTS_TCP")"
	j_pudp="$(z2_json_escape "$ST_PORTS_UDP")"
	j_fo="$(z2_json_escape "$ST_FLOWOFFLOAD")"
	j_evt="$(z2_json_escape "$ST_EV_TYPE")"
	j_evr="$(z2_json_escape "$ST_EV_REASON")"
	qnum_num="$Z2_QNUM"
	z2_is_uint "$qnum_num" || qnum_num=200

	cat > "$tmp_json" <<EOF
{
  "schema": 1,
  "timestamp": $ST_NOW,
  "health": "$j_health",
  "issues": [$ST_ISSUES_JSON],
  "service": {
    "enabled": $ST_ENABLED,
    "running": $ST_RUNNING,
    "pid": $ST_PID,
    "uptime_sec": $ST_UPTIME,
    "rss_kb": $ST_RSS_KB,
    "respawn_count": $ST_RESPAWN
  },
  "versions": {
    "package": "$j_ver_pkg",
    "nfqws2": "$j_ver_nfq",
    "presets": "$j_ver_pre"
  },
  "saved": {
    "pending": $ST_PENDING,
    "mode": "$(z2_json_escape "$ST_SAVED_MODE")",
    "id": "$(z2_json_escape "$ST_SAVED_PRESET")"
  },
  "strategy": {
    "mode": "$j_mode",
    "name": "$j_pname",
    "id": "$j_pid",
    "tcp_ts_required": $ST_TCP_TS,
    "toggles": {
      "game_filter": "$j_gf",
      "ipset_mode": "$j_ipset",
      "youtube_ws": "$j_ytws",
      "autohostlist": $ST_AUTOHOST
    }
  },
  "network": {
    "ports_tcp": "$j_ptcp",
    "ports_udp": "$j_pudp",
    "flowoffload": "$j_fo",
    "fw4_offload_conflict": $ST_FW4_CONFLICT,
    "excluded_devices": $ST_EXCLUDED_DEVICES
  },
  "nfqueue": {
    "qnum": $qnum_num,
    "packets_tcp": $ST_PKT_TCP,
    "packets_udp": $ST_PKT_UDP,
    "queue_dropped": $ST_QUEUE_DROPPED,
    "user_dropped": $ST_USER_DROPPED
  },
  "last_event": {
    "type": "$j_evt",
    "timestamp": $ST_EV_TS,
    "reason": "$j_evr"
  }
}
EOF

	mv -f "$tmp_json" "$Z2_RUN_DIR/status.json" || { rm -f "$tmp_json"; return 1; }
	cat "$Z2_RUN_DIR/status.json"
}

z2_status_human() {
	_z2_collect_status_vars

	printf 'zapret2-wrt status: %s\n' "$ST_HEALTH"
	printf '  service:  enabled=%s running=%s pid=%s uptime=%ss rss=%sKB\n' \
		"$ST_ENABLED" "$ST_RUNNING" "$ST_PID" "$ST_UPTIME" "$ST_RSS_KB"
	printf '  versions: pkg=%s nfqws2=%s presets=%s\n' \
		"$ST_VER_PKG" "$ST_VER_NFQ" "$ST_VER_PRESETS"
	printf '  strategy: %s (%s, mode=%s, tcp_ts=%s)\n' \
		"$ST_PRESET_NAME" "$ST_PRESET_ID" "$ST_MODE" "$ST_TCP_TS"
	if [ "$ST_PENDING" = "true" ]; then
		printf '  pending:  %s (%s)\n' "$ST_SAVED_PRESET" "$ST_SAVED_MODE"
	fi
	printf '  toggles:  game=%s ipset=%s youtube_ws=%s autohostlist=%s\n' \
		"$ST_GAME_FILTER" "$ST_IPSET_MODE" "$ST_YOUTUBE_WS" "$ST_AUTOHOST"
	printf '  network:  tcp=[%s] udp=[%s] offload=%s fw4_conflict=%s excluded=%s\n' \
		"$ST_PORTS_TCP" "$ST_PORTS_UDP" "$ST_FLOWOFFLOAD" "$ST_FW4_CONFLICT" "$ST_EXCLUDED_DEVICES"
	printf '  nfqueue:  qnum=%s tcp=%s udp=%s qdrop=%s udrop=%s\n' \
		"$Z2_QNUM" "$ST_PKT_TCP" "$ST_PKT_UDP" "$ST_QUEUE_DROPPED" "$ST_USER_DROPPED"
	if [ -n "$ST_ISSUES_JSON" ]; then
		printf '  issues:   %s\n' "$ST_ISSUES_JSON"
	fi
	printf '  event:    %s (%s) %s\n' "$ST_EV_TYPE" "$ST_EV_TS" "$ST_EV_REASON"
}
