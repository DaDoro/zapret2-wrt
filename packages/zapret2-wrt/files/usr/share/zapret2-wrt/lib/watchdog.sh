# Cron watchdog manager and health monitor for zapret2-wrt (POSIX sh / BusyBox ash)

Z2_CRONTAB_FILE="${Z2_CRONTAB_FILE:-/etc/crontabs/root}"
Z2_CRON_INIT="${Z2_CRON_INIT:-/etc/init.d/cron}"
Z2_UPTIME_MIN="${Z2_UPTIME_MIN:-90}"
Z2_PROC_UPTIME="${Z2_PROC_UPTIME:-/proc/uptime}"
Z2_WATCHDOG_SLEEP="${Z2_WATCHDOG_SLEEP:-2}"

_Z2_WD_TAG="# zapret2-wrt-watchdog"

_z2_wd_interval() {
	_zw_raw="$(z2_uci_get hooks watchdog_interval 5)"
	if z2_is_uint "$_zw_raw" && [ "$_zw_raw" -ge 1 ] && [ "$_zw_raw" -le 60 ]; then
		printf '%s\n' "$_zw_raw"
	else
		printf '5\n'
	fi
}

_z2_wd_emit() {
	_zw_ev="$1"
	_zw_ev_reason="${2:-}"
	if command -v z2_emit_event >/dev/null 2>&1; then
		z2_emit_event "$_zw_ev" "$_zw_ev_reason"
	else
		z2_record_event "$_zw_ev" "$_zw_ev_reason"
	fi
}

_z2_wd_save_state() {
	_zw_s_state="$1"
	_zw_s_issues="${2:-}"
	_zw_s_drops="${3:-0}"
	z2_is_uint "$_zw_s_drops" || _zw_s_drops=0
	_zw_s_ts="$(date +%s 2>/dev/null || echo 0)"
	z2_is_uint "$_zw_s_ts" || _zw_s_ts=0

	mkdir -p "$Z2_RUN_DIR" || return 1
	_zw_s_tmp="$Z2_RUN_DIR/watchdog.state.tmp.$$"
	{
		printf 'WD_STATE=%s\n' "$(z2_sh_quote "$_zw_s_state")"
		printf 'WD_TS=%s\n' "$(z2_sh_quote "$_zw_s_ts")"
		printf 'WD_ISSUES=%s\n' "$(z2_sh_quote "$_zw_s_issues")"
		printf 'WD_DROPS=%s\n' "$(z2_sh_quote "$_zw_s_drops")"
	} > "$_zw_s_tmp" && mv -f "$_zw_s_tmp" "$Z2_RUN_DIR/watchdog.state"
}

_z2_wd_load_state() {
	WD_STATE="unknown"
	WD_TS=0
	WD_ISSUES=""
	WD_DROPS=0
	if [ -r "$Z2_RUN_DIR/watchdog.state" ]; then
		# shellcheck disable=SC1090
		. "$Z2_RUN_DIR/watchdog.state" >/dev/null 2>&1 || true
	fi
	[ -n "$WD_STATE" ] || WD_STATE="unknown"
	z2_is_uint "$WD_TS" || WD_TS=0
	z2_is_uint "$WD_DROPS" || WD_DROPS=0
}

_z2_wd_check_runtime() {
	_ZW_DETAIL=""
	_ZW_CUR_DROPS=0

	_zw_c_pid="$(z2_nfqws2_pid 2>/dev/null || true)"
	if [ -z "$_zw_c_pid" ] || ! z2_is_uint "$_zw_c_pid" || ! kill -0 "$_zw_c_pid" 2>/dev/null; then
		_ZW_DETAIL="nfqws2_not_running"
		return 1
	fi

	if [ -r "$Z2_NFQUEUE_PROC" ]; then
		_zw_c_q="$(Z2_Q="$Z2_QNUM" awk '$1 == ENVIRON["Z2_Q"] { print $6; found = 1; exit } END { if (!found) exit 1 }' "$Z2_NFQUEUE_PROC" 2>/dev/null)" || {
			_ZW_DETAIL="nfqueue_missing"
			return 1
		}
		if z2_is_uint "$_zw_c_q"; then
			_ZW_CUR_DROPS="$_zw_c_q"
		fi
	fi

	if command -v z2_nft_table_exists >/dev/null 2>&1; then
		if ! z2_nft_table_exists 2>/dev/null; then
			_ZW_DETAIL="nft_table_missing"
			return 1
		fi
	elif command -v nft >/dev/null 2>&1; then
		if ! nft list table inet "$Z2_NFT_TABLE" >/dev/null 2>&1; then
			_ZW_DETAIL="nft_table_missing"
			return 1
		fi
	fi

	return 0
}

_z2_wd_status_has_issue() {
	_zw_si_file="$1"
	_zw_si_name="$2"
	[ -r "$_zw_si_file" ] || return 1
	Z2_NEED="$_zw_si_name" awk '
	BEGIN { need = ENVIRON["Z2_NEED"]; in_issues = 0; found = 0 }
	{
		line = $0
		sub(/\r$/, "", line)
		if (!in_issues && line ~ /^[ \t]*"issues"[ \t]*:/) {
			pos = index(line, "[")
			if (pos > 0) {
				in_issues = 1
				line = substr(line, pos + 1)
			}
		}
		if (in_issues) {
			if (index(line, "\"" need "\"") > 0) {
				found = 1
				exit
			}
			if (index(line, "]") > 0) {
				in_issues = 0
			}
		}
	}
	END { exit (found ? 0 : 1) }
	' "$_zw_si_file" 2>/dev/null
}

_z2_wd_files_equal() {
	_zw_fe_a="$1"
	_zw_fe_b="$2"
	if command -v cmp >/dev/null 2>&1; then
		cmp -s "$_zw_fe_a" "$_zw_fe_b"
		return $?
	fi
	if [ "$(wc -c < "$_zw_fe_a" 2>/dev/null)" != "$(wc -c < "$_zw_fe_b" 2>/dev/null)" ]; then
		return 1
	fi
	awk '
	{
		lines_a[++na] = $0
	}
	END {
		nb = 0
		while ((getline line < bfile) > 0) {
			lines_b[++nb] = line
		}
		close(bfile)
		if (na != nb) exit 1
		for (i = 1; i <= na; i++) {
			if (lines_a[i] != lines_b[i]) exit 1
		}
		exit 0
	}' bfile="$_zw_fe_b" "$_zw_fe_a" 2>/dev/null
}

z2_watchdog_sync() {
	_zw_en="$(z2_uci_get hooks watchdog 0)"
	_zw_interval="$(_z2_wd_interval)"

	_zw_dir="${Z2_CRONTAB_FILE%/*}"
	if [ "$_zw_dir" = "$Z2_CRONTAB_FILE" ] || [ -z "$_zw_dir" ]; then
		_zw_dir="."
	fi

	if [ "$_zw_en" != "1" ] && [ ! -f "$Z2_CRONTAB_FILE" ]; then
		return 0
	fi

	_zw_tmp_base="${Z2_RUN_DIR:-/tmp}"
	if [ ! -d "$_zw_tmp_base" ]; then
		mkdir -p "$_zw_tmp_base" 2>/dev/null || _zw_tmp_base="/tmp"
	fi
	_zw_tmp="$_zw_tmp_base/crontab.z2.tmp.$$"

	if [ -r "$Z2_CRONTAB_FILE" ]; then
		Z2_WD_TAG="$_Z2_WD_TAG" awk '
			index($0, ENVIRON["Z2_WD_TAG"]) == 0 { print }
		' "$Z2_CRONTAB_FILE" > "$_zw_tmp" || { rm -f "$_zw_tmp"; return 1; }
	else
		: > "$_zw_tmp" || { rm -f "$_zw_tmp"; return 1; }
	fi

	if [ "$_zw_en" = "1" ]; then
		if [ "$_zw_interval" -eq 1 ]; then
			_zw_sched="* * * * *"
		else
			_zw_sched="*/${_zw_interval} * * * *"
		fi
		printf '%s /usr/bin/zapret2-ctl watchdog run >/dev/null 2>&1 %s\n' \
			"$_zw_sched" "$_Z2_WD_TAG" >> "$_zw_tmp" || { rm -f "$_zw_tmp"; return 1; }
	fi

	if [ -f "$Z2_CRONTAB_FILE" ] && _z2_wd_files_equal "$Z2_CRONTAB_FILE" "$_zw_tmp"; then
		rm -f "$_zw_tmp"
		return 0
	fi

	mkdir -p "$_zw_dir" || { rm -f "$_zw_tmp"; return 1; }
	_zw_dest_tmp="${Z2_CRONTAB_FILE}.tmp.$$"
	cat "$_zw_tmp" > "$_zw_dest_tmp" && mv -f "$_zw_dest_tmp" "$Z2_CRONTAB_FILE" || {
		rm -f "$_zw_tmp" "$_zw_dest_tmp"
		return 1
	}
	rm -f "$_zw_tmp"

	if [ -x "$Z2_CRON_INIT" ]; then
		"$Z2_CRON_INIT" restart >/dev/null 2>&1 || true
	fi
	return 0
}

z2_watchdog_status() {
	_zw_st_json=0
	if [ "${1:-}" = "--json" ]; then
		_zw_st_json=1
	fi

	_zw_st_en="$(z2_uci_get hooks watchdog 0)"
	if [ "$_zw_st_en" = "1" ]; then
		_zw_st_en_bool="true"
	else
		_zw_st_en_bool="false"
	fi
	_zw_st_interval="$(_z2_wd_interval)"

	_zw_st_cron="false"
	if [ -r "$Z2_CRONTAB_FILE" ]; then
		if Z2_WD_TAG="$_Z2_WD_TAG" awk '
			index($0, ENVIRON["Z2_WD_TAG"]) > 0 { found = 1; exit }
			END { exit (found ? 0 : 1) }
		' "$Z2_CRONTAB_FILE" 2>/dev/null; then
			_zw_st_cron="true"
		fi
	fi

	_z2_wd_load_state

	if [ "$_zw_st_json" -eq 1 ]; then
		_zw_st_jstate="$(z2_json_escape "$WD_STATE")"
		_zw_st_jissues="$(z2_json_escape "$WD_ISSUES")"
		printf '{"enabled":%s,"interval":%s,"cron_installed":%s,"last_state":"%s","last_check":%s,"last_issues":"%s"}\n' \
			"$_zw_st_en_bool" "$_zw_st_interval" "$_zw_st_cron" \
			"$_zw_st_jstate" "$WD_TS" "$_zw_st_jissues"
		return 0
	fi

	printf 'watchdog: enabled=%s interval=%sm cron_installed=%s state=%s last_check=%s' \
		"$_zw_st_en_bool" "$_zw_st_interval" "$_zw_st_cron" "$WD_STATE" "$WD_TS"
	if [ -n "$WD_ISSUES" ]; then
		printf ' issues=%s' "$WD_ISSUES"
	fi
	printf '\n'
}

z2_watchdog_run() {
	_zw_r_en="$(z2_uci_get main enabled 0)"
	if [ "$_zw_r_en" != "1" ]; then
		return 0
	fi

	if [ -r "$Z2_PROC_UPTIME" ]; then
		_zw_r_up="$(awk 'NR == 1 { split($1, a, "."); print a[1]; exit }' "$Z2_PROC_UPTIME" 2>/dev/null || true)"
		if z2_is_uint "$_zw_r_up" && z2_is_uint "$Z2_UPTIME_MIN" && [ "$_zw_r_up" -lt "$Z2_UPTIME_MIN" ]; then
			return 0
		fi
	fi

	_z2_wd_load_state

	if ! _z2_wd_check_runtime; then
		_z2_wd_emit crashed "watchdog detected down: $_ZW_DETAIL"
		Z2_SUPPRESS_INIT_EVENT=1 "$Z2_INIT_SCRIPT" restart >/dev/null 2>&1 || true
		sleep "$Z2_WATCHDOG_SLEEP"
		if _z2_wd_check_runtime; then
			_z2_wd_save_state ok "" "$_ZW_CUR_DROPS"
			_z2_wd_emit recovered "watchdog restarted service"
			return 0
		fi
		_z2_wd_save_state down "$_ZW_DETAIL" "$_ZW_CUR_DROPS"
		z2_log err "watchdog failed to recover service"
		return 1
	fi

	if command -v z2_status_json >/dev/null 2>&1; then
		z2_status_json >/dev/null 2>&1 || true
	fi

	_zw_issues=""
	_zw_fw4=0
	if command -v uci >/dev/null 2>&1; then
		_zw_fw4_val="$(uci -q get firewall.@defaults[0].flow_offloading 2>/dev/null || true)"
		if [ "$_zw_fw4_val" = "1" ]; then
			_zw_fw4=1
		fi
	fi
	if [ "$_zw_fw4" -eq 0 ] && _z2_wd_status_has_issue "$Z2_RUN_DIR/status.json" "fw4_offload_conflict"; then
		_zw_fw4=1
	fi
	if [ "$_zw_fw4" -eq 1 ]; then
		_zw_issues="fw4_offload_conflict"
	fi

	_zw_drops_inc=0
	if z2_is_uint "$WD_DROPS" && [ "$_ZW_CUR_DROPS" -gt "$WD_DROPS" ]; then
		_zw_drops_inc=1
		if [ -n "$_zw_issues" ]; then
			_zw_issues="${_zw_issues},queue_dropped"
		else
			_zw_issues="queue_dropped"
		fi
	fi

	if [ -n "$_zw_issues" ]; then
		if [ "$WD_STATE" != "degraded" ] || [ "$_zw_issues" != "$WD_ISSUES" ] || [ "$_zw_drops_inc" -eq 1 ]; then
			_z2_wd_emit health_degraded "$_zw_issues"
		fi
		_z2_wd_save_state degraded "$_zw_issues" "$_ZW_CUR_DROPS"
	else
		if [ "$WD_STATE" = "down" ]; then
			_z2_wd_emit recovered "service healthy again"
		fi
		_z2_wd_save_state ok "" "$_ZW_CUR_DROPS"
	fi

	return 0
}
