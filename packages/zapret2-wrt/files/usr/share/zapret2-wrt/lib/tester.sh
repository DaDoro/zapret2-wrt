# Safe strategy tester with baseline, auto-restore, locking, and reports (POSIX sh / BusyBox ash)

Z2_JOBS_DIR="${Z2_JOBS_DIR:-$Z2_RUN_DIR/jobs}"
Z2_TEST_PROBE_CMD="${Z2_TEST_PROBE_CMD:-}"
Z2_TEST_SETTLE_SEC="${Z2_TEST_SETTLE_SEC:-1}"
Z2_TEST_GGC_HOST="${Z2_TEST_GGC_HOST:-}"
Z2_TEST_GGC_DISCOVER="${Z2_TEST_GGC_DISCOVER:-auto}"
Z2_TEST_GGC_FETCH_CMD="${Z2_TEST_GGC_FETCH_CMD:-}"
Z2_TEST_DNS_CMD="${Z2_TEST_DNS_CMD:-}"

_zt_now_sec() {
	_zt_ns="$(date +%s 2>/dev/null || echo 0)"
	z2_is_uint "$_zt_ns" || _zt_ns=0
	printf '%s\n' "$_zt_ns"
}

_zt_now_ms() {
	if [ -r /proc/uptime ]; then
		_zt_nm_up=""
		if read -r _zt_nm_up _ < /proc/uptime 2>/dev/null && [ -n "$_zt_nm_up" ]; then
			Z2_ZT_UP="$_zt_nm_up" awk 'BEGIN { printf "%d\n", (ENVIRON["Z2_ZT_UP"] + 0) * 1000 }'
			return 0
		fi
	fi
	_zt_nm_s="$(_zt_now_sec)"
	printf '%s000\n' "$_zt_nm_s"
}

_zt_sleep_short() {
	if command -v usleep >/dev/null 2>&1; then
		usleep 100000 2>/dev/null || sleep 1
	else
		sleep 1
	fi
}

_zt_write_atomic() {
	_zt_wa_dst="$1"
	_zt_wa_dir="${_zt_wa_dst%/*}"
	if [ "$_zt_wa_dir" != "$_zt_wa_dst" ] && [ -n "$_zt_wa_dir" ]; then
		mkdir -p "$_zt_wa_dir" || return 1
	fi
	_zt_wa_seq="${_zt_tmp_seq:-0}"
	_zt_tmp_seq=$((_zt_wa_seq + 1))
	_zt_wa_tmp="${_zt_wa_dst}.tmp.$$.${_zt_wa_seq}"
	cat > "$_zt_wa_tmp" || {
		rm -f "$_zt_wa_tmp"
		return 1
	}
	mv -f "$_zt_wa_tmp" "$_zt_wa_dst" || {
		rm -f "$_zt_wa_tmp"
		return 1
	}
}

_zt_sanitize_tsv() {
	Z2_ZT_IN="${1:-}" awk 'BEGIN {
		s = ENVIRON["Z2_ZT_IN"]
		gsub(/[\t\r\n\037]/, " ", s)
		printf "%s", s
	}'
}

_zt_us() {
	printf '\037'
}

_zt_lock_dir() {
	printf '%s/test.lock\n' "$Z2_JOBS_DIR"
}

z2_test_is_running() {
	_zt_ldir="$(_zt_lock_dir)"
	[ -d "$_zt_ldir" ] || return 1
	if [ -f "$_zt_ldir/pid" ]; then
		_zt_lpid="$(awk 'NR == 1 { gsub(/\r/, ""); print $1; exit }' "$_zt_ldir/pid" 2>/dev/null || true)"
		if z2_is_uint "$_zt_lpid" && [ "$_zt_lpid" -gt 0 ]; then
			if kill -0 "$_zt_lpid" 2>/dev/null && ! grep -q '^State:[[:space:]]*Z' "/proc/$_zt_lpid/status" 2>/dev/null; then
				return 0
			fi
		fi
	fi
	return 1
}

_zt_lock_acquire() {
	_zt_la_pid="${1:-$$}"
	_zt_la_job="${2:-}"
	_zt_ldir="$(_zt_lock_dir)"
	mkdir -p "$Z2_JOBS_DIR" || return 1
	if z2_test_is_running; then
		return 1
	fi
	# Caller holds the common lock, so it is safe to remove a stale job.
	[ ! -d "$_zt_ldir" ] || _zt_lock_release force
	mkdir "$_zt_ldir" 2>/dev/null || return 1
	printf '%s\n' "$_zt_la_pid" > "$_zt_ldir/pid" || {
		rm -rf "$_zt_ldir"
		return 1
	}
	if [ -n "$_zt_la_job" ]; then
		printf '%s\n' "$_zt_la_job" > "$_zt_ldir/job" 2>/dev/null || true
	fi
	return 0
}

_zt_lock_release() {
	_zt_lr_arg="${1:-}"
	_zt_ldir="$(_zt_lock_dir)"
	[ -d "$_zt_ldir" ] || return 0
	if [ "$_zt_lr_arg" = "force" ]; then
		rm -rf "$_zt_ldir"
		return 0
	fi
	if [ -n "$_zt_lr_arg" ] && [ -f "$_zt_ldir/job" ]; then
		_zt_lr_job="$(awk 'NR == 1 { gsub(/\r/, ""); print; exit }' "$_zt_ldir/job" 2>/dev/null || true)"
		if [ "$_zt_lr_job" = "$_zt_lr_arg" ]; then
			rm -rf "$_zt_ldir"
		fi
		return 0
	fi
	if [ -f "$_zt_ldir/pid" ]; then
		_zt_lr_pid="$(awk 'NR == 1 { gsub(/\r/, ""); print $1; exit }' "$_zt_ldir/pid" 2>/dev/null || true)"
		if [ "$_zt_lr_pid" = "$$" ] || [ -z "$_zt_lr_pid" ]; then
			rm -rf "$_zt_ldir"
		fi
	else
		rm -rf "$_zt_ldir"
	fi
}

_zt_valid_mode() {
	case "${1:-}" in
		current|quick|all|youtube|custom) return 0 ;;
		*) return 1 ;;
	esac
}

_zt_valid_ws() {
	case "${1:-}" in
		disabled|ws-disorder|ws-disorder2|ws-fake) return 0 ;;
		*) return 1 ;;
	esac
}

_zt_preset_exists() {
	z2_find_preset "${1:-}" >/dev/null 2>&1
}

_zt_preset_name() {
	_zt_pn_id="${1:-}"
	_zt_pn_file="$(z2_find_preset "$_zt_pn_id" 2>/dev/null || true)"
	if [ -n "$_zt_pn_file" ] && [ -r "$_zt_pn_file" ]; then
		_zt_pn_val="$(awk '
			NR == 1 && substr($0, 1, 3) == "\357\273\277" { $0 = substr($0, 4) }
			{
				ln = $0
				sub(/\r$/, "", ln)
				sub(/^[ \t]+/, "", ln)
				if (substr(ln, 1, 1) == "[") exit
				if (substr(ln, 1, 1) == "#") {
					body = substr(ln, 2)
					sub(/^[ \t]+/, "", body)
					colon = index(body, ":")
					if (colon > 0) {
						k = tolower(substr(body, 1, colon - 1))
						sub(/[ \t]+$/, "", k)
						if (k == "name") {
							v = substr(body, colon + 1)
							sub(/^[ \t]+/, "", v)
							sub(/[ \t]+$/, "", v)
							if (v != "") { print v; exit }
						}
					}
				}
			}
		' "$_zt_pn_file" 2>/dev/null || true)"
		if [ -n "$_zt_pn_val" ]; then
			printf '%s\n' "$_zt_pn_val"
			return 0
		fi
	fi
	printf '%s\n' "$_zt_pn_id"
}

_zt_list_all_presets() {
	(
		for _zt_lap_dir in \
			"$Z2_ETC_DIR/imports" \
			"$Z2_ETC_DIR/presets" \
			"$Z2_ETC_DIR/presets/presets" \
			"$Z2_SHARE_DIR/presets"
		do
			[ -d "$_zt_lap_dir" ] || continue
			for _zt_lap_f in "$_zt_lap_dir"/*.preset; do
				[ -f "$_zt_lap_f" ] || continue
				_zt_lap_base="${_zt_lap_f##*/}"
				_zt_lap_stem="${_zt_lap_base%.preset}"
				[ -n "$_zt_lap_stem" ] && printf '%s\n' "$_zt_lap_stem"
			done
		done
	) | LC_ALL=C sort -u
	return 0
}

_zt_targets_file_path() {
	if [ -s "$Z2_ETC_DIR/targets.txt" ]; then
		printf '%s\n' "$Z2_ETC_DIR/targets.txt"
	else
		printf '%s\n' "$Z2_SHARE_DIR/targets.txt"
	fi
}

_zt_parse_default_targets() {
	_zt_pdt_file="$(_zt_targets_file_path)"
	[ -r "$_zt_pdt_file" ] || return 1
	awk '
	function trim(s) {
		sub(/^[ \t]+/, "", s)
		sub(/[ \t]+$/, "", s)
		return s
	}
	{
		ln = $0
		if (NR == 1 && substr(ln, 1, 3) == "\357\273\277") ln = substr(ln, 4)
		sub(/\r$/, "", ln)
		ln = trim(ln)
		if (ln == "" || substr(ln, 1, 1) == "#") next
		eq = index(ln, "=")
		if (eq == 0) next
		key = trim(substr(ln, 1, eq - 1))
		val = trim(substr(ln, eq + 1))
		if (toupper(substr(val, 1, 5)) == "PING:") next
		if (toupper(substr(key, 1, 5)) == "PING:") next
		if (length(val) >= 2) {
			q1 = substr(val, 1, 1)
			q2 = substr(val, length(val), 1)
			if ((q1 == "\"" && q2 == "\"") || (q1 == "\047" && q2 == "\047")) {
				val = trim(substr(val, 2, length(val) - 2))
			}
		}
		if (toupper(substr(val, 1, 5)) == "PING:") next
		if (val !~ /^https?:\/\//) next
		gsub(/\|/, "", key)
		gsub(/\|/, "", val)
		if (key != "" && val != "") {
			print key "|" val
		}
	}' "$_zt_pdt_file"
}

_zt_normalize_custom_targets_stream() {
	awk '
	function trim(s) {
		sub(/^[ \t]+/, "", s)
		sub(/[ \t]+$/, "", s)
		return s
	}
	function is_safe_url(s,    i, len, ch) {
		if (s == "") return 0
		len = length(s)
		for (i = 1; i <= len; i++) {
			ch = substr(s, i, 1)
			if (ch == " " || ch == "\t" || ch == "`" || ch == "$" || ch == ";" ||
			    ch == "|" || ch == "&" || ch == "<" || ch == ">" ||
			    ch == "\047" || ch == "\"" || ch == "\\") {
				return 0
			}
			# Reject ASCII control chars (0x01..0x1f, 0x7f)
			if (ord_bad(ch)) return 0
		}
		return 1
	}
	function ord_bad(ch) {
		return (ch ~ /[\001-\037\177]/)
	}
	function extract_host(url,    h, pos) {
		h = url
		sub(/^[Hh][Tt][Tt][Pp][Ss]?:\/\//, "", h)
		sub(/[\/?#].*$/, "", h)
		sub(/^[^@]*@/, "", h)
		if (substr(h, 1, 1) == "[") {
			pos = index(h, "]")
			if (pos > 0) h = substr(h, 1, pos)
		} else {
			sub(/:[0-9]+$/, "", h)
		}
		return h
	}
	BEGIN {
		cnt = 0
	}
	{
		ln = $0
		if (NR == 1 && substr(ln, 1, 3) == "\357\273\277") ln = substr(ln, 4)
		sub(/\r$/, "", ln)
		ln = trim(ln)
		if (ln == "" || substr(ln, 1, 1) == "#") next
		# Reject entire line if it contains shell metacharacters or quotes
		if (!is_safe_url(ln)) next

		# Split on commas or whitespace
		gsub(/[ \t,]+/, "\n", ln)
		n = split(ln, parts, "\n")
		for (i = 1; i <= n; i++) {
			tok = trim(parts[i])
			if (tok == "" || substr(tok, 1, 1) == "#") continue
			if (!is_safe_url(tok)) continue
			scheme_pos = index(tok, "://")
			if (scheme_pos > 0) {
				scheme = tolower(substr(tok, 1, scheme_pos - 1))
				if (scheme != "http" && scheme != "https") continue
				url = scheme substr(tok, scheme_pos)
			} else {
				# Reject non-HTTP URI schemes like javascript:, data:, file: (allow host:port)
				if (tok ~ /^[A-Za-z][A-Za-z0-9+.-]*:[^0-9]/) continue
				if (tok ~ /^[A-Za-z][A-Za-z0-9+.-]*:[0-9]+[^0-9\/]/) continue
				url = "https://" tok
			}
			host = extract_host(url)
			if (host == "" || substr(host, 1, 1) == "-") continue
			if (substr(host, 1, 1) == "[") {
				if (host !~ /^\[[0-9A-Fa-f:.]+\]$/) continue
			} else {
				if (index(host, ".") == 0) continue
				if (host !~ /^[A-Za-z0-9][A-Za-z0-9.-]*[A-Za-z0-9]$/) continue
				if (index(host, "..") > 0) continue
			}
			if (seen[url]++) continue
			cnt++
			print host "|" url
			if (cnt >= 30) exit 0
		}
	}'
}

_zt_ggc_encode_cluster() {
	Z2_ZT_CLUSTER="${1:-}" awk 'BEGIN {
		plain  = "0123456789abcdefghijklmnopqrstuvwxyz-"
		cipher = "7elsz6dkry5cjqx4bipw3ahov29gnu08fmt1-"
		s = tolower(ENVIRON["Z2_ZT_CLUSTER"])
		if (s == "") exit 1
		out = ""
		len = length(s)
		for (i = 1; i <= len; i++) {
			c = substr(s, i, 1)
			p = index(plain, c)
			if (p == 0) exit 1
			out = out substr(cipher, p, 1)
		}
		print out
	}'
}

_zt_parse_ggc_cluster() {
	awk '{
		ln = $0
		sub(/\r$/, "", ln)
		arrow = index(ln, "=>")
		if (arrow == 0) next
		rest = substr(ln, arrow + 2)
		sub(/^[ \t]+/, "", rest)
		sub(/[ \t(].*$/, "", rest)
		rest = tolower(rest)
		if (rest ~ /^[a-z0-9][a-z0-9-]*[a-z0-9]$/) {
			print rest
			exit 0
		}
	}'
}

_zt_dns_resolves() {
	_zt_dr_host="${1:-}"
	[ -n "$_zt_dr_host" ] || return 1
	if [ -n "$Z2_TEST_DNS_CMD" ]; then
		"$Z2_TEST_DNS_CMD" "$_zt_dr_host" >/dev/null 2>&1
		return $?
	fi
	if command -v nslookup >/dev/null 2>&1; then
		nslookup "$_zt_dr_host" >/dev/null 2>&1
		return $?
	fi
	if command -v getent >/dev/null 2>&1; then
		getent hosts "$_zt_dr_host" >/dev/null 2>&1
		return $?
	fi
	return 0
}

_zt_fetch_ggc_mapping() {
	_zt_fgm_url="https://redirector.googlevideo.com/report_mapping?di=no"
	if [ -n "$Z2_TEST_GGC_FETCH_CMD" ]; then
		"$Z2_TEST_GGC_FETCH_CMD" "$_zt_fgm_url" 2>/dev/null
		return $?
	fi
	if command -v curl >/dev/null 2>&1; then
		curl -fsS --connect-timeout 2 --max-time 4 "$_zt_fgm_url" 2>/dev/null
		return $?
	fi
	if command -v uclient-fetch >/dev/null 2>&1; then
		uclient-fetch --timeout=4 -O - "$_zt_fgm_url" 2>/dev/null
		return $?
	fi
	return 1
}

_zt_discover_ggc_host() {
	if [ -n "$Z2_TEST_GGC_HOST" ]; then
		if Z2_ZT_GH="$Z2_TEST_GGC_HOST" awk 'BEGIN {
			h = ENVIRON["Z2_ZT_GH"]
			if (index(h, ".") == 0) exit 1
			if (index(h, "..") > 0) exit 1
			if (h !~ /^[A-Za-z0-9][A-Za-z0-9.-]*[A-Za-z0-9]$/) exit 1
			exit 0
		}'; then
			printf '%s\n' "$Z2_TEST_GGC_HOST"
			return 0
		fi
		return 1
	fi

	if [ "$Z2_TEST_GGC_DISCOVER" = "0" ]; then
		return 1
	fi
	if [ "$Z2_TEST_GGC_DISCOVER" != "1" ] && [ -n "$Z2_TEST_PROBE_CMD" ]; then
		return 1
	fi

	_zt_dg_cluster="$(_zt_fetch_ggc_mapping 2>/dev/null | _zt_parse_ggc_cluster 2>/dev/null || true)"
	if [ -n "$_zt_dg_cluster" ]; then
		_zt_dg_enc="$(_zt_ggc_encode_cluster "$_zt_dg_cluster" 2>/dev/null || true)"
		if [ -n "$_zt_dg_enc" ]; then
			for _zt_dg_rr in rr1 rr2 rr3 rr4; do
				_zt_dg_cand="${_zt_dg_rr}---sn-${_zt_dg_enc}.googlevideo.com"
				if _zt_dns_resolves "$_zt_dg_cand"; then
					printf '%s\n' "$_zt_dg_cand"
					return 0
				fi
			done
		fi
	fi

	for _zt_dg_fb in \
		rr1---sn-4g5ednsz.googlevideo.com \
		rr1---sn-4g5e6nsz.googlevideo.com \
		rr1---sn-5hnekn7z.googlevideo.com
	do
		if _zt_dns_resolves "$_zt_dg_fb"; then
			printf '%s\n' "$_zt_dg_fb"
			return 0
		fi
	done
	return 1
}

_zt_preset_has_googlevideo() {
	_zt_pgv_file="$(z2_find_preset "${1:-}" 2>/dev/null || true)"
	[ -n "$_zt_pgv_file" ] && [ -r "$_zt_pgv_file" ] || return 1
	awk '
		NR == 1 && substr($0, 1, 3) == "\357\273\277" { $0 = substr($0, 4) }
		{
			ln = $0
			sub(/\r$/, "", ln)
			sub(/^[ \t]+/, "", ln)
			sub(/[ \t]+$/, "", ln)
			if (tolower(ln) ~ /^\[profile:[ \t]*googlevideo([ \t]*\|.*)?\]$/) {
				found = 1
				exit
			}
		}
		END { exit (found ? 0 : 1) }
	' "$_zt_pgv_file"
}

_zt_targets_include_youtube() {
	_zt_tiy_file="${1:-}"
	[ -n "$_zt_tiy_file" ] && [ -r "$_zt_tiy_file" ] || return 1
	awk '
		{
			low = tolower($0)
			if (index(low, "googlevideo.com") > 0 || index(low, "youtube.com") > 0) {
				found = 1
				exit
			}
		}
		END { exit (found ? 0 : 1) }
	' "$_zt_tiy_file"
}

_zt_build_targets() {
	_zt_bt_mode="$1"
	_zt_bt_custom_file="$2"
	_zt_bt_out="$3"
	case "$_zt_bt_mode" in
		youtube)
			cat > "$_zt_bt_out" <<'EOF'
YouTubeWeb|https://www.youtube.com
YouTubeShort|https://youtu.be
YouTubeImage|https://i.ytimg.com
YouTubeVideoRedirect|https://redirector.googlevideo.com
YouTubeManifest|https://manifest.googlevideo.com
EOF
			;;
		custom)
			if [ -n "$_zt_bt_custom_file" ] && [ -r "$_zt_bt_custom_file" ]; then
				cp "$_zt_bt_custom_file" "$_zt_bt_out"
			else
				: > "$_zt_bt_out"
			fi
			;;
		*)
			_zt_parse_default_targets > "$_zt_bt_out"
			;;
	esac

	if [ "$_zt_bt_mode" != "custom" ] && [ -s "$_zt_bt_out" ]; then
		if awk '
			{
				low = tolower($0)
				if (index(low, "googlevideo.com") > 0) has_gv = 1
				if (low ~ /https?:\/\/r+[0-9]*---sn-[a-z0-9-]+\.googlevideo\.com/) has_rr = 1
			}
			END { exit ((has_gv && !has_rr) ? 0 : 1) }
		' "$_zt_bt_out"; then
			_zt_ggc_host="$(_zt_discover_ggc_host 2>/dev/null || true)"
			if [ -n "$_zt_ggc_host" ]; then
				printf 'YouTubeVideoGGC|https://%s\n' "$_zt_ggc_host" >> "$_zt_bt_out"
			fi
		fi
	fi
}

_zt_emit_candidate() {
	_zt_ec_mode="$1"
	_zt_ec_id="$2"
	_zt_ec_ws="$3"
	_zt_ec_name="$4"
	_zt_ec_key="${_zt_ec_mode}|${_zt_ec_id}|${_zt_ec_ws}"
	case "$__zt_seen_cands" in
		*"
${_zt_ec_key}
"*) return 0 ;;
	esac
	__zt_seen_cands="${__zt_seen_cands}${_zt_ec_key}
"
	printf '%s|%s|%s|%s\n' "$_zt_ec_mode" "$_zt_ec_id" "$_zt_ec_ws" "$(_zt_sanitize_tsv "$_zt_ec_name")"
}

_zt_add_quick_presets() {
	_zt_aq_ws="$1"
	_zt_aq_orig_mode="$2"
	_zt_aq_orig_preset="$3"
	for _zt_aq_p in \
		general_ALT13 \
		general_ALT11 \
		general_ALT \
		general_FAKE_TLS_AUTO \
		general_SIMPLE_FAKE \
		general
	do
		if _zt_preset_exists "$_zt_aq_p"; then
			_zt_emit_candidate "preset" "$_zt_aq_p" "$_zt_aq_ws" "$(_zt_preset_name "$_zt_aq_p")"
		fi
	done
	if [ "$_zt_aq_orig_mode" = "preset" ] && [ -n "$_zt_aq_orig_preset" ] && _zt_preset_exists "$_zt_aq_orig_preset"; then
		_zt_emit_candidate "preset" "$_zt_aq_orig_preset" "$_zt_aq_ws" "$(_zt_preset_name "$_zt_aq_orig_preset")"
	fi
}

_zt_build_candidates() {
	_zt_bc_mode="$1"
	_zt_bc_scope="$2"
	_zt_bc_orig_mode="$3"
	_zt_bc_orig_preset="$4"
	_zt_bc_orig_ws="$5"
	_zt_bc_out="$6"

	__zt_seen_cands="
"
	{
		case "$_zt_bc_mode" in
			current)
				if [ "$_zt_bc_orig_mode" = "expert" ]; then
					_zt_emit_candidate "expert" "custom" "" "Custom (Expert)"
				elif _zt_preset_exists "$_zt_bc_orig_preset"; then
					_zt_emit_candidate "preset" "$_zt_bc_orig_preset" "$_zt_bc_orig_ws" "$(_zt_preset_name "$_zt_bc_orig_preset")"
				else
					_zt_emit_candidate "preset" "$_zt_bc_orig_preset" "$_zt_bc_orig_ws" "$_zt_bc_orig_preset"
				fi
				;;
			quick)
				_zt_add_quick_presets "$_zt_bc_orig_ws" "$_zt_bc_orig_mode" "$_zt_bc_orig_preset"
				;;
			all)
				_zt_list_all_presets | while IFS= read -r _zt_bc_p; do
					[ -n "$_zt_bc_p" ] || continue
					_zt_emit_candidate "preset" "$_zt_bc_p" "$_zt_bc_orig_ws" "$(_zt_preset_name "$_zt_bc_p")"
				done
				;;
			youtube)
				_zt_bc_primary=""
				if [ "$_zt_bc_orig_mode" = "preset" ] && _zt_preset_exists "$_zt_bc_orig_preset"; then
					_zt_bc_primary="$_zt_bc_orig_preset"
				elif _zt_preset_exists "general_ALT13"; then
					_zt_bc_primary="general_ALT13"
				else
					_zt_bc_primary="$(_zt_list_all_presets | awk 'NR == 1 { print; exit }')"
				fi
				if [ -n "$_zt_bc_primary" ]; then
					_zt_bc_pname="$(_zt_preset_name "$_zt_bc_primary")"
					for _zt_bc_ws in disabled ws-disorder ws-disorder2 ws-fake; do
						_zt_emit_candidate "preset" "$_zt_bc_primary" "$_zt_bc_ws" "${_zt_bc_pname} [${_zt_bc_ws}]"
					done
				fi
				for _zt_bc_p in \
					general \
					general_ALT \
					general_ALT5 \
					general_ALT9 \
					general_ALT10 \
					general_ALT11 \
					general_ALT13 \
					general_FAKE_TLS_AUTO \
					general_FAKE_TLS_AUTO_ALT3 \
					general_SIMPLE_FAKE \
					general_EXP
				do
					if _zt_preset_exists "$_zt_bc_p"; then
						_zt_emit_candidate "preset" "$_zt_bc_p" "ws-disorder2" "$(_zt_preset_name "$_zt_bc_p") [ws-disorder2]"
					fi
				done
				;;
			custom)
				if [ "$_zt_bc_scope" = "current" ]; then
					if [ "$_zt_bc_orig_mode" = "expert" ]; then
						_zt_emit_candidate "expert" "custom" "" "Custom (Expert)"
					else
						_zt_emit_candidate "preset" "$_zt_bc_orig_preset" "$_zt_bc_orig_ws" "$(_zt_preset_name "$_zt_bc_orig_preset")"
					fi
				else
					_zt_add_quick_presets "$_zt_bc_orig_ws" "$_zt_bc_orig_mode" "$_zt_bc_orig_preset"
				fi
				;;
		esac
	} > "$_zt_bc_out"
}

_zt_probe_url() {
	_zt_pu_url="$1"
	_zt_pu_timeout="$2"
	_zt_pu_cand_id="$3"
	_zt_pu_cand_ws="$4"

	if [ -n "$Z2_TEST_PROBE_CMD" ]; then
		_zt_pu_line="$("$Z2_TEST_PROBE_CMD" "$_zt_pu_url" "$_zt_pu_timeout" "$_zt_pu_cand_id" "$_zt_pu_cand_ws" 2>/dev/null | awk 'NR == 1 { sub(/\r$/, ""); print; exit }')"
		if [ -z "$_zt_pu_line" ]; then
			printf 'fail 0 0 probe_error\n'
			return 0
		fi
		Z2_ZT_PR="$_zt_pu_line" awk 'BEGIN {
			n = split(ENVIRON["Z2_ZT_PR"], a, /[ \t]+/)
			st = (n >= 1 ? a[1] : "fail")
			code = (n >= 2 ? a[2] : "0")
			ms = (n >= 3 ? a[3] : "0")
			reason = (n >= 4 ? a[4] : (st == "ok" ? "ok" : "probe_error"))
			if (st != "ok" && st != "fail") {
				st = "fail"
				reason = "probe_error"
			}
			if (code !~ /^[0-9]+$/) code = 0
			else code = code + 0
			if (ms !~ /^[0-9]+$/) ms = 0
			else ms = ms + 0
			if (reason == "") reason = (st == "ok" ? "ok" : "probe_error")
			printf "%s %d %d %s\n", st, code, ms, reason
		}'
		return 0
	fi

	_zt_pu_err="${Z2_JOBS_DIR}/.probe_err.$$.${_zt_tmp_seq:-0}"
	_zt_tmp_seq=$(( ${_zt_tmp_seq:-0} + 1 ))
	mkdir -p "$Z2_JOBS_DIR" 2>/dev/null || true

	if command -v curl >/dev/null 2>&1; then
		_zt_pu_conn="$_zt_pu_timeout"
		if [ "$_zt_pu_conn" -gt 3 ]; then
			_zt_pu_conn=3
		fi
		_zt_pu_rc=0
		_zt_pu_out="$(curl -sS -o /dev/null --connect-timeout "$_zt_pu_conn" --max-time "$_zt_pu_timeout" -w "%{http_code} %{time_total}" "$_zt_pu_url" 2>"$_zt_pu_err")" || _zt_pu_rc=$?
		_zt_pu_errmsg=""
		[ -r "$_zt_pu_err" ] && _zt_pu_errmsg="$(cat "$_zt_pu_err" 2>/dev/null || true)"
		rm -f "$_zt_pu_err"

		Z2_ZT_OUT="$_zt_pu_out" Z2_ZT_RC="$_zt_pu_rc" Z2_ZT_ERR="$_zt_pu_errmsg" awk 'BEGIN {
			out = ENVIRON["Z2_ZT_OUT"]
			rc = ENVIRON["Z2_ZT_RC"] + 0
			err = tolower(ENVIRON["Z2_ZT_ERR"])
			sub(/\r/, "", out)
			n = split(out, a, /[ \t]+/)
			code_s = (n >= 1 ? a[1] : "0")
			time_s = (n >= 2 ? a[2] : "0")
			code = (code_s ~ /^[0-9]+$/ ? code_s + 0 : 0)
			ms = (time_s ~ /^[0-9]+(\.[0-9]+)?$/ ? int((time_s + 0) * 1000) : 0)
			if (ms < 0) ms = 0
			if (rc == 0 && code >= 100 && code <= 599) {
				printf "ok %d %d ok\n", code, ms
			} else if (rc == 28) {
				printf "fail %d %d timeout\n", code, ms
			} else if (rc == 35 || rc == 56 || err ~ /reset|ssl|tls|handshake/) {
				printf "fail %d %d tls_reset\n", code, ms
			} else if (rc == 6) {
				printf "fail %d %d dns_error\n", code, ms
			} else if (rc == 7) {
				printf "fail %d %d connect_refused\n", code, ms
			} else {
				printf "fail %d %d error_%d\n", code, ms, rc
			}
		}'
		return 0
	fi

	if command -v uclient-fetch >/dev/null 2>&1; then
		_zt_pu_t0="$(_zt_now_ms)"
		_zt_pu_rc=0
		uclient-fetch --timeout="$_zt_pu_timeout" -O /dev/null "$_zt_pu_url" 2>"$_zt_pu_err" || _zt_pu_rc=$?
		_zt_pu_t1="$(_zt_now_ms)"
		_zt_pu_ms=$((_zt_pu_t1 - _zt_pu_t0))
		[ "$_zt_pu_ms" -ge 0 ] || _zt_pu_ms=0
		_zt_pu_errmsg=""
		[ -r "$_zt_pu_err" ] && _zt_pu_errmsg="$(cat "$_zt_pu_err" 2>/dev/null || true)"
		rm -f "$_zt_pu_err"

		if [ "$_zt_pu_rc" -eq 0 ]; then
			printf 'ok 0 %s fetched\n' "$_zt_pu_ms"
			return 0
		fi
		Z2_ZT_MS="$_zt_pu_ms" Z2_ZT_ERR="$_zt_pu_errmsg" awk 'BEGIN {
			ms = ENVIRON["Z2_ZT_MS"] + 0
			raw = ENVIRON["Z2_ZT_ERR"]
			low = tolower(raw)
			if (match(raw, /HTTP error [1-5][0-9][0-9]/)) {
				code = substr(raw, RSTART + 11, 3) + 0
				printf "ok %d %d ok\n", code, ms
			} else if (low ~ /timed? ?out|timeout/) {
				printf "fail 0 %d timeout\n", ms
			} else if (low ~ /reset|ssl|tls|handshake/) {
				printf "fail 0 %d tls_reset\n", ms
			} else if (low ~ /resolve|dns|unknown host|name or service/) {
				printf "fail 0 %d dns_error\n", ms
			} else {
				printf "fail 0 %d connect_error\n", ms
			}
		}'
		return 0
	fi

	rm -f "$_zt_pu_err"
	printf 'fail 0 0 no_probe_tool\n'
}

_zt_build_row_json() {
	_zt_br_id="$1"
	_zt_br_name="$2"
	_zt_br_mode="$3"
	_zt_br_ws="$4"
	_zt_br_is_base="$5"
	_zt_br_valid="$6"
	_zt_br_passed="$7"
	_zt_br_total="$8"
	_zt_br_pct="$9"
	_zt_br_delta="${10}"
	_zt_br_avg="${11}"
	_zt_br_err="${12}"
	_zt_br_targets_tsv="${13}"

	_zt_br_jid="$(z2_json_escape "$_zt_br_id")"
	_zt_br_jname="$(z2_json_escape "$_zt_br_name")"
	_zt_br_jmode="$(z2_json_escape "$_zt_br_mode")"
	_zt_br_jws="$(z2_json_escape "$_zt_br_ws")"
	_zt_br_jerr="$(z2_json_escape "$_zt_br_err")"

	_zt_br_bbase="false"
	[ "$_zt_br_is_base" = "1" ] && _zt_br_bbase="true"
	_zt_br_bvalid="false"
	[ "$_zt_br_valid" = "1" ] && _zt_br_bvalid="true"

	printf '{"id":"%s","name":"%s","mode":"%s","youtube_ws":"%s","is_baseline":%s,"valid":%s,"passed":%s,"total":%s,"pct":%s,"delta":%s,"avg_ms":%s,"error":"%s","targets":[' \
		"$_zt_br_jid" "$_zt_br_jname" "$_zt_br_jmode" "$_zt_br_jws" \
		"$_zt_br_bbase" "$_zt_br_bvalid" \
		"$_zt_br_passed" "$_zt_br_total" "$_zt_br_pct" "$_zt_br_delta" "$_zt_br_avg" \
		"$_zt_br_jerr"

	if [ -n "$_zt_br_targets_tsv" ] && [ -s "$_zt_br_targets_tsv" ]; then
		awk -F'\t' '
		function jesc(s,    out, i, c) {
			out = ""
			for (i = 1; i <= length(s); i++) {
				c = substr(s, i, 1)
				if (c == "\\") out = out "\\\\"
				else if (c == "\"") out = out "\\\""
				else if (c == "\b") out = out "\\b"
				else if (c == "\f") out = out "\\f"
				else if (c == "\n") out = out "\\n"
				else if (c == "\r") out = out "\\r"
				else if (c == "\t") out = out "\\t"
				else out = out c
			}
			return out
		}
		{
			if (NR > 1) printf ","
			ok_b = ($3 == "ok" ? "true" : "false")
			replied = ($4 >= 100 && $4 <= 599 || $3 == "ok" ? "true" : "false")
			complete = ($3 == "ok" || $6 == "http_status" ? "true" : "false")
			printf "{\"key\":\"%s\",\"url\":\"%s\",\"ok\":%s,\"responded\":%s,\"completed\":%s,\"code\":%d,\"ms\":%d,\"reason\":\"%s\"}",
				jesc($1), jesc($2), ok_b, replied, complete, ($4 + 0), ($5 + 0), jesc($6)
		}' "$_zt_br_targets_tsv"
	fi
	printf ']}'
}

_zt_write_state_json() {
	_zt_ws_state="$1"
	_zt_ws_running="$2"
	_zt_ws_finished="$3"
	_zt_ws_step="$4"
	_zt_ws_total_steps="$5"
	_zt_ws_cur_name="$6"
	_zt_ws_cur_id="$7"
	_zt_ws_cur_ws="$8"
	_zt_ws_base_score="$9"
	_zt_ws_total_targets="${10}"
	_zt_ws_best_id="${11}"
	_zt_ws_best_name="${12}"
	_zt_ws_best_ws="${13}"
	_zt_ws_best_score="${14}"
	_zt_ws_best_delta="${15}"
	_zt_ws_best_avg="${16}"
	_zt_ws_restored="${17}"
	_zt_ws_meta_tsv="${18}"

	{
		printf '{"schema":1,"job_id":"%s","state":"%s","is_running":%s,"mode":"%s","timeout":%s,"started_at":%s,"finished_at":%s,"step":%s,"total_steps":%s,"current_name":"%s","current_id":"%s","current_ws":"%s","baseline_score":%s,"total_targets":%s,"best_strategy":"%s","best_name":"%s","best_youtube_ws":"%s","best_score":%s,"best_delta":%s,"best_avg_ms":%s,"restored":%s,"error":"%s","restore_error":"%s","initial_score":%s,"results":[' \
			"$(z2_json_escape "$_zt_job_id")" \
			"$(z2_json_escape "$_zt_ws_state")" \
			"$_zt_ws_running" \
			"$(z2_json_escape "$_zt_mode")" \
			"$_zt_timeout" \
			"$_zt_started_at" \
			"$_zt_ws_finished" \
			"$_zt_ws_step" \
			"$_zt_ws_total_steps" \
			"$(z2_json_escape "$_zt_ws_cur_name")" \
			"$(z2_json_escape "$_zt_ws_cur_id")" \
			"$(z2_json_escape "$_zt_ws_cur_ws")" \
			"$_zt_ws_base_score" \
			"$_zt_ws_total_targets" \
			"$(z2_json_escape "$_zt_ws_best_id")" \
			"$(z2_json_escape "$_zt_ws_best_name")" \
			"$(z2_json_escape "$_zt_ws_best_ws")" \
			"$_zt_ws_best_score" \
			"$_zt_ws_best_delta" \
			"$_zt_ws_best_avg" \
			"$_zt_ws_restored" \
			"$(z2_json_escape "${_zt_error:-}")" \
			"$(z2_json_escape "${_zt_restore_error:-}")" \
			"${_zt_initial_score:-null}"

		if [ -n "$_zt_ws_meta_tsv" ] && [ -s "$_zt_ws_meta_tsv" ]; then
			_zt_ws_first=1
			_zt_ws_sep="$(_zt_us)"
			while IFS="$_zt_ws_sep" read -r \
				_zt_r_id _zt_r_name _zt_r_mode _zt_r_ws _zt_r_base _zt_r_valid \
				_zt_r_pass _zt_r_tot _zt_r_pct _zt_r_delta _zt_r_avg _zt_r_err \
				_zt_r_jfile _zt_r_tfile _zt_r_has_gv
			do
				[ -n "$_zt_r_jfile" ] && [ -r "$_zt_r_jfile" ] || continue
				if [ "$_zt_ws_first" -eq 0 ]; then
					printf ','
				fi
				_zt_ws_first=0
				cat "$_zt_r_jfile"
			done < "$_zt_ws_meta_tsv"
		fi
		printf ']}\n'
	} | _zt_write_atomic "$Z2_JOBS_DIR/test.state.json"
}

_zt_sort_meta_tsv() {
	_zt_sm_in="$1"
	_zt_sm_out="$2"
	if [ ! -s "$_zt_sm_in" ]; then
		: > "$_zt_sm_out"
		return 0
	fi
	_zt_sm_sep="$(_zt_us)"
	# Sort descending by (valid, passed, has_googlevideo, -avg_ms), keeping original order on ties.
	awk -F'\037' '{
		valid = $6 + 0
		passed = $7 + 0
		avg = $11 + 0
		has_gv = ($15 + 0 ? 1 : 0)
		vkey = (valid ? 0 : 1)
		pkey = 999999 - passed
		gkey = (has_gv ? 0 : 1)
		akey = avg
		printf "%d\037%06d\037%d\037%09d\037%06d\037%s\n", vkey, pkey, gkey, akey, NR, $0
	}' "$_zt_sm_in" | LC_ALL=C sort -t "$_zt_sm_sep" -k1,1n -k2,2n -k3,3n -k4,4n -k5,5n | cut -d "$_zt_sm_sep" -f6- > "$_zt_sm_out"
}

_zt_write_report_txt() {
	_zt_wr_sorted="$1"
	_zt_wr_finished="$2"
	_zt_wr_ts="$(date -d "@$_zt_wr_finished" '+%Y-%m-%d %H:%M:%S' 2>/dev/null || printf '%s' "$_zt_wr_finished")"
	_zt_wr_sep="$(_zt_us)"
	{
		printf 'zapret2-wrt Strategy Test Report\n'
		printf '================================\n'
		printf 'Job ID:    %s\n' "$_zt_job_id"
		printf 'State:     %s\n' "$_zt_state"
		printf 'Mode:      %s\n' "$_zt_mode"
		printf 'Timeout:   %ss\n' "$_zt_timeout"
		printf 'Timestamp: %s\n' "$_zt_wr_ts"
		if [ "$_zt_compare" = 1 ]; then
			printf 'Baseline:  %s/%s\n' "$_zt_baseline_score" "$_zt_total_targets"
			printf 'Restored:  %s\n' "$_zt_restored"
		fi
		[ "$_zt_initial_score" = null ] || printf 'Initial:   %s/%s\n' "$_zt_initial_score" "$_zt_total_targets"
		[ -z "$_zt_error" ] || printf 'Error:     %s\n' "$_zt_error"
		[ -z "$_zt_restore_error" ] || printf 'Restore:   %s\n' "$_zt_restore_error"
		if [ -n "$_zt_best_id" ]; then
			printf 'Winner:    %s' "$_zt_best_id"
			[ -n "$_zt_best_ws" ] && printf ' (youtube_ws=%s)' "$_zt_best_ws"
			printf ' — %s/%s (delta=%+d, avg=%sms)\n' "$_zt_best_score" "$_zt_total_targets" "$_zt_best_delta" "$_zt_best_avg"
		else
			printf 'Winner:    none\n'
		fi
		printf '\n'
		printf '%-28s %-13s %7s %7s %8s %s\n' "STRATEGY" "YOUTUBE_WS" "SCORE" "DELTA" "AVG_MS" "STATUS"
		printf '%-28s %-13s %7s %7s %8s %s\n' "----------------------------" "-------------" "-------" "-------" "--------" "------"

		if [ -s "$_zt_wr_sorted" ]; then
			while IFS="$_zt_wr_sep" read -r \
				_zt_r_id _zt_r_name _zt_r_mode _zt_r_ws _zt_r_base _zt_r_valid \
				_zt_r_pass _zt_r_tot _zt_r_pct _zt_r_delta _zt_r_avg _zt_r_err \
				_zt_r_jfile _zt_r_tfile _zt_r_has_gv
			do
				_zt_r_label="$_zt_r_id"
				[ "$_zt_r_base" = "1" ] && _zt_r_label="baseline"
				_zt_r_ws_disp="${_zt_r_ws:--}"
				_zt_r_st="ok"
				[ "$_zt_r_valid" = "1" ] || _zt_r_st="invalid:${_zt_r_err}"
				_zt_r_dstr="$_zt_r_delta"
				case "$_zt_r_dstr" in
					-*) ;;
					*) _zt_r_dstr="+${_zt_r_dstr}" ;;
				esac
				printf '%-28s %-13s %3s/%-3s %7s %8s %s\n' \
					"$_zt_r_label" "$_zt_r_ws_disp" "$_zt_r_pass" "$_zt_r_tot" "$_zt_r_dstr" "${_zt_r_avg}ms" "$_zt_r_st"
			done < "$_zt_wr_sorted"

			printf '\nTarget Details\n'
			printf '--------------\n'
			while IFS="$_zt_wr_sep" read -r \
				_zt_r_id _zt_r_name _zt_r_mode _zt_r_ws _zt_r_base _zt_r_valid \
				_zt_r_pass _zt_r_tot _zt_r_pct _zt_r_delta _zt_r_avg _zt_r_err \
				_zt_r_jfile _zt_r_tfile _zt_r_has_gv
			do
				printf '\n[%s' "$_zt_r_id"
				[ -n "$_zt_r_ws" ] && printf ' | %s' "$_zt_r_ws"
				printf '] %s/%s\n' "$_zt_r_pass" "$_zt_r_tot"
				if [ "$_zt_r_valid" != "1" ]; then
					printf '  ERROR: %s\n' "$_zt_r_err"
					continue
				fi
				if [ -n "$_zt_r_tfile" ] && [ -r "$_zt_r_tfile" ]; then
					awk -F'\t' '{ printf "  %-22s %-4s code=%-3s %5sms %s\n", $1, $3, $4, $5, $6 }' "$_zt_r_tfile"
				fi
			done < "$_zt_wr_sorted"
		fi
	} | _zt_write_atomic "$Z2_JOBS_DIR/test.report.txt"
}

_zt_settle() {
	if z2_is_uint "$Z2_TEST_SETTLE_SEC" && [ "$Z2_TEST_SETTLE_SEC" -gt 0 ]; then
		sleep "$Z2_TEST_SETTLE_SEC"
	fi
}

_zt_run_probes() {
	_zt_rp_targets_file="$1"
	_zt_rp_out_tsv="$2"
	_zt_rp_cand_id="$3"
	_zt_rp_cand_ws="$4"

	: > "$_zt_rp_out_tsv"
	_ZT_RP_PASSED=0
	_ZT_RP_SUM_MS=0
	_ZT_RP_COUNT=0
	_ZT_RP_CANCELLED=0

	while IFS='|' read -r _zt_rp_key _zt_rp_url; do
		[ -n "$_zt_rp_url" ] || continue
		if [ -f "$Z2_JOBS_DIR/test.cancel" ]; then
			_ZT_RP_CANCELLED=1
			return 1
		fi
		_zt_rp_res="$(_zt_probe_url "$_zt_rp_url" "$_zt_timeout" "$_zt_rp_cand_id" "$_zt_rp_cand_ws")"
		_zt_rp_st=""
		_zt_rp_code=0
		_zt_rp_ms=0
		_zt_rp_reason=""
		read -r _zt_rp_st _zt_rp_code _zt_rp_ms _zt_rp_reason <<EOF
$_zt_rp_res
EOF
		[ "$_zt_rp_st" = "ok" ] || _zt_rp_st="fail"
		z2_is_uint "$_zt_rp_code" || _zt_rp_code=0
		z2_is_uint "$_zt_rp_ms" || _zt_rp_ms=0
		[ -n "$_zt_rp_reason" ] || _zt_rp_reason="probe_error"
		_zt_rp_key_s="$(_zt_sanitize_tsv "$_zt_rp_key")"
		_zt_rp_url_s="$(_zt_sanitize_tsv "$_zt_rp_url")"
		_zt_rp_reason_s="$(_zt_sanitize_tsv "$_zt_rp_reason")"
		printf '%s\t%s\t%s\t%s\t%s\t%s\n' \
			"$_zt_rp_key_s" "$_zt_rp_url_s" "$_zt_rp_st" "$_zt_rp_code" "$_zt_rp_ms" "$_zt_rp_reason_s" \
			>> "$_zt_rp_out_tsv"
		_ZT_RP_COUNT=$((_ZT_RP_COUNT + 1))
		_ZT_RP_SUM_MS=$((_ZT_RP_SUM_MS + _zt_rp_ms))
		if [ "$_zt_rp_st" = "ok" ]; then
			_ZT_RP_PASSED=$((_ZT_RP_PASSED + 1))
		fi
	done < "$_zt_rp_targets_file"
	return 0
}

_zt_append_row() {
	_zt_ar_id="$1"
	_zt_ar_name="$2"
	_zt_ar_mode="$3"
	_zt_ar_ws="$4"
	_zt_ar_is_base="$5"
	_zt_ar_valid="$6"
	_zt_ar_passed="$7"
	_zt_ar_total="$8"
	_zt_ar_delta="$9"
	_zt_ar_avg="${10}"
	_zt_ar_err="${11}"
	_zt_ar_tfile="${12}"
	_zt_ar_has_gv="${13:-0}"
	[ "$_zt_ar_has_gv" = "1" ] || _zt_ar_has_gv="0"

	_zt_ar_pct=0
	if [ "$_zt_ar_total" -gt 0 ]; then
		_zt_ar_pct=$((_zt_ar_passed * 100 / _zt_ar_total))
	fi

	_zt_row_seq=$((_zt_row_seq + 1))
	_zt_ar_jfile="$_zt_work_dir/row_${_zt_row_seq}.json"
	_zt_build_row_json \
		"$_zt_ar_id" "$_zt_ar_name" "$_zt_ar_mode" "$_zt_ar_ws" \
		"$_zt_ar_is_base" "$_zt_ar_valid" \
		"$_zt_ar_passed" "$_zt_ar_total" "$_zt_ar_pct" "$_zt_ar_delta" "$_zt_ar_avg" \
		"$_zt_ar_err" "$_zt_ar_tfile" > "$_zt_ar_jfile"

	printf '%s\037%s\037%s\037%s\037%s\037%s\037%s\037%s\037%s\037%s\037%s\037%s\037%s\037%s\037%s\n' \
		"$(_zt_sanitize_tsv "$_zt_ar_id")" \
		"$(_zt_sanitize_tsv "$_zt_ar_name")" \
		"$(_zt_sanitize_tsv "$_zt_ar_mode")" \
		"$(_zt_sanitize_tsv "$_zt_ar_ws")" \
		"$_zt_ar_is_base" "$_zt_ar_valid" \
		"$_zt_ar_passed" "$_zt_ar_total" "$_zt_ar_pct" "$_zt_ar_delta" "$_zt_ar_avg" \
		"$(_zt_sanitize_tsv "$_zt_ar_err")" \
		"$_zt_ar_jfile" "$_zt_ar_tfile" "$_zt_ar_has_gv" >> "$_zt_meta_tsv"
}

# A worker can be killed while its init child is still changing the service.
# Publish the PID that will exec init, then check the worker is still alive.
# This closes both races: recovery waits for an in-flight call and a late
# child refuses to start after recovery. A fresh shell gives us its real PID.
_zt_call_init() (
	export Z2_SUPPRESS_INIT_EVENT=1
	[ "$1" != restart ] || export Z2_PREPARED=1
	if [ -z "${_zt_job_id:-}" ]; then
		# Crash recovery already holds the common lock and has no live worker.
		"$Z2_INIT_SCRIPT" "$1"
		return $?
	fi
	_zt_init_rc=0
	sh -c '
		printf "%s\n" "$$" > "$1/init.$2" || exit 1
		read -r job < "$1/job" && [ "$job" = "$2" ] &&
			read -r worker < "$1/pid" && kill -0 "$worker" 2>/dev/null || exit 1
		! grep -q "^State:[[:space:]]*Z" "/proc/$worker/status" 2>/dev/null || exit 1
		exec "$3" "$4"
	' sh "$Z2_JOBS_DIR/test.lock" "$_zt_job_id" "$Z2_INIT_SCRIPT" "$1" || _zt_init_rc=$?
	rm -f "$Z2_JOBS_DIR/test.lock/init.$_zt_job_id"
	return "$_zt_init_rc"
)

_zt_stop_checked() {
	_zt_call_init stop >/dev/null 2>&1 || { echo stop_failed; return 1; }
	_zt_settle
	if z2_nfqws2_pid >/dev/null 2>&1; then echo still_running; return 1; fi
	if [ -r "$Z2_NFQUEUE_PROC" ] && awk -v q="$Z2_QNUM" '$1 == q { found=1 } END { exit !found }' "$Z2_NFQUEUE_PROC"; then
		echo queue_still_registered
		return 1
	fi
	if command -v nft >/dev/null 2>&1 && nft list table inet "$Z2_NFT_TABLE" >/dev/null 2>&1; then
		echo rules_still_installed
		return 1
	fi
	return 0
}

_zt_restart_checked() {
	_zt_old_pid="$(z2_nfqws2_pid 2>/dev/null || true)"
	_zt_call_init restart >/dev/null 2>&1 || { echo restart_failed; return 1; }
	_zt_settle
	z2_runtime_check || return 1
	_zt_new_pid="$(z2_nfqws2_pid 2>/dev/null)" || { echo nfqws2_not_running; return 1; }
	[ "$_zt_new_pid" != "$_zt_old_pid" ] || { echo pid_unchanged; return 1; }
}

# The production runtime tree stays untouched. Only the test process and the
# init call for a particular candidate see its temporary configuration.
_zt_start_candidate() (
	export Z2_RUN_DIR="$_zt_work_dir/runtime"
	export Z2_UCI_FILE="$Z2_RUN_DIR/active.uci"
	export Z2_AUTOHOSTLIST_FILE="$Z2_RUN_DIR/autohostlist.txt"
	mkdir -p "$Z2_RUN_DIR" && cp "$_zt_cfg" "$Z2_UCI_FILE" &&
		z2_uci_set main enabled 1 && z2_uci_set main mode "$_zt_c_mode" &&
		z2_uci_set main preset "$_zt_c_id" && z2_uci_set flowseal youtube_ws "$_zt_c_ws" ||
		{ echo config_failed; return 1; }
	if [ ! -d "$Z2_RUN_DIR/lists" ]; then
		Z2_STAGING=1 z2_prepare_lists "$Z2_RUN_DIR/lists" >/dev/null 2>&1 ||
			{ echo lists_failed; return 1; }
	fi
	if [ -f "$Z2_ETC_DIR/lists/autohostlist.txt" ]; then
		cp "$Z2_ETC_DIR/lists/autohostlist.txt" "$Z2_AUTOHOSTLIST_FILE" || { echo lists_failed; return 1; }
	else
		: > "$Z2_AUTOHOSTLIST_FILE" || { echo lists_failed; return 1; }
	fi
	_z2_ensure_autohostlist_owner "$Z2_AUTOHOSTLIST_FILE"
	# rpcd runs with umask 077; nfqws2 opens lists and autohostlist after dropping to Z2_UID.
	if [ "$(id -u)" = 0 ]; then
		chmod 0711 "$_zt_work_dir" "$Z2_RUN_DIR" "$Z2_RUN_DIR/lists" &&
			chmod 0644 "$Z2_RUN_DIR/lists/"*.txt || { echo lists_failed; return 1; }
	fi
	z2_render "$Z2_RUN_DIR/args.conf" "$Z2_RUN_DIR/ports.env" >/dev/null 2>&1 ||
		{ echo render_failed; return 1; }
	z2_validate "$Z2_RUN_DIR/args.conf" "$Z2_RUN_DIR/ports.env" >/dev/null 2>&1 ||
		{ echo validation_failed; return 1; }
	_zt_restart_checked
)

_zt_restore_original() (
	export Z2_TESTER_INTERNAL=1
	if [ "$1" = 1 ]; then
		if [ -s "$Z2_RUN_DIR/active.uci" ]; then export Z2_UCI_FILE="$Z2_RUN_DIR/active.uci"; fi
		_zt_restart_checked
	else
		_zt_stop_checked
	fi
)

# Invoked under the common lock before any writer, including watchdog. The
# recovery marker only contains a boolean and a generated job id, never UCI.
z2_test_recover() {
	# A supervisor delayed by a concurrent status query must never touch a
	# subsequent job. Check the id again here, under the common lock.
	if [ -n "${Z2_RECOVER_TEST_JOB:-}" ]; then
		[ "$(cat "$Z2_JOBS_DIR/test.lock/job" 2>/dev/null)" = "$Z2_RECOVER_TEST_JOB" ] || return 0
	fi
	_zt_rec_file="$Z2_JOBS_DIR/test.state.json"
	[ -r "$_zt_rec_file" ] || return 0
	grep -q '"state":"running"' "$_zt_rec_file" || return 0
	z2_test_is_running && return 0
	_zt_rec_restored=null
	_zt_rec_error=""
	if [ -r "$Z2_JOBS_DIR/test.recover" ]; then
		read -r _zt_rec_running _zt_rec_job < "$Z2_JOBS_DIR/test.recover" || return 1
		[ "$(cat "$Z2_JOBS_DIR/test.lock/job" 2>/dev/null)" = "$_zt_rec_job" ] || return 1
		_zt_init_pid="$(cat "$Z2_JOBS_DIR/test.lock/init.$_zt_rec_job" 2>/dev/null || true)"
		_zt_wait=0
		while z2_is_uint "$_zt_init_pid" && kill -0 "$_zt_init_pid" 2>/dev/null &&
		      ! grep -q '^State:[[:space:]]*Z' "/proc/$_zt_init_pid/status" 2>/dev/null; do
			# Leave the marker in place for the next recovery attempt if
			# init hangs. Never confirm a restore while it can be undone.
			[ "$_zt_wait" -lt 20 ] || return 1
			sleep 1
			_zt_wait=$((_zt_wait + 1))
		done
		if _zt_rec_error="$(_zt_restore_original "$_zt_rec_running")"; then
			_zt_rec_restored=true
		else
			_zt_rec_restored=false
		fi
		case "$_zt_rec_job" in
			''|*[!0-9a-z-]*) ;;
			test-*) rm -rf "$Z2_JOBS_DIR/.work_$_zt_rec_job" ;;
		esac
	fi
	awk -v now="$(_zt_now_sec)" -v restored="$_zt_rec_restored" -v err="$_zt_rec_error" '{
		sub(/"state":"running"/, "\"state\":\"error\"")
		sub(/"is_running":true/, "\"is_running\":false")
		sub(/"finished_at":0/, "\"finished_at\":" now)
		sub(/"restored":false/, "\"restored\":" restored)
		sub(/"error":"[^"]*"/, "\"error\":\"worker_lost\"")
		sub(/"restore_error":""/, "\"restore_error\":\"" err "\"")
		print
	}' "$_zt_rec_file" | _zt_write_atomic "$_zt_rec_file" || return 1
	rm -f "$Z2_JOBS_DIR/test.recover" "$Z2_JOBS_DIR/test.pid" "$Z2_JOBS_DIR/test.cancel"
	_zt_lock_release force
	[ "$_zt_rec_restored" != false ]
}

_zt_restore_and_finalize() {
	if [ "${_zt_finalized:-0}" -eq 1 ]; then
		return 0
	fi
	_zt_finalized=1
	trap '' INT TERM HUP

	if [ "$_zt_state" = "running" ]; then
		if [ -f "$Z2_JOBS_DIR/test.cancel" ]; then
			_zt_state="cancelled"
		else
			_zt_state="error"
		fi
	fi

	_zt_restored=null
	if [ "$_zt_snapshot_taken" = 1 ]; then
		if _zt_restore_error="$(_zt_restore_original "$_zt_orig_running")"; then
			_zt_restored=true
		else
			_zt_restored=false
			_zt_state="error"
		fi
	fi

	_zt_sorted_tsv="$_zt_work_dir/sorted.tsv"
	_zt_sort_meta_tsv "$_zt_meta_tsv" "$_zt_sorted_tsv"

	_zt_best_id=""
	_zt_best_name=""
	_zt_best_ws=""
	_zt_best_score=0
	_zt_best_delta=0
	_zt_best_avg=0

	if [ "$_zt_state" = completed ] && [ "$_zt_restored" = true ] && [ -s "$_zt_sorted_tsv" ]; then
		_zt_rf_sep="$(_zt_us)"
		while IFS="$_zt_rf_sep" read -r \
			_zt_b_id _zt_b_name _zt_b_mode _zt_b_ws _zt_b_base _zt_b_valid \
			_zt_b_pass _zt_b_tot _zt_b_pct _zt_b_delta _zt_b_avg _zt_b_err \
			_zt_b_jfile _zt_b_tfile _zt_b_has_gv
		do
			if [ "$_zt_b_mode" = preset ] && [ "$_zt_b_valid" = 1 ] && [ "$_zt_b_delta" -gt 0 ] &&
				{ [ "$_zt_initial_score" = null ] || [ "$_zt_b_pass" -gt "$_zt_initial_score" ]; }; then
				_zt_best_id="$_zt_b_id"
				_zt_best_name="$_zt_b_name"
				_zt_best_ws="$_zt_b_ws"
				_zt_best_score="$_zt_b_pass"
				_zt_best_delta="$_zt_b_delta"
				_zt_best_avg="$_zt_b_avg"
				break
			fi
		done < "$_zt_sorted_tsv"
	fi

	_zt_finished_at="$(_zt_now_sec)"
	_zt_write_state_json \
		"$_zt_state" "false" "$_zt_finished_at" \
		"$_zt_step" "$_zt_total_steps" \
		"" "" "" \
		"$_zt_baseline_score" "$_zt_total_targets" \
		"$_zt_best_id" "$_zt_best_name" "$_zt_best_ws" \
		"$_zt_best_score" "$_zt_best_delta" "$_zt_best_avg" \
		"$_zt_restored" "$_zt_sorted_tsv" || _zt_state=error

	_zt_write_report_txt "$_zt_sorted_tsv" "$_zt_finished_at" || true

	{
		printf 'BEST_PRESET=%s\n' "$(z2_sh_quote "$_zt_best_id")"
		printf 'BEST_YOUTUBE_WS=%s\n' "$(z2_sh_quote "$_zt_best_ws")"
		printf 'BEST_PASSED=%s\n' "$(z2_sh_quote "$_zt_best_score")"
		printf 'BEST_TOTAL=%s\n' "$(z2_sh_quote "$_zt_total_targets")"
	} | _zt_write_atomic "$Z2_JOBS_DIR/best.env" || true

	if [ -n "$_zt_custom_norm_file" ] && [ -f "$_zt_custom_norm_file" ]; then
		rm -f "$_zt_custom_norm_file"
	fi
	if [ -n "$_zt_work_dir" ] && [ -d "$_zt_work_dir" ]; then
		rm -rf "$_zt_work_dir"
	fi
	rm -f "$Z2_JOBS_DIR/test.cancel" "$Z2_JOBS_DIR/test.pid" "$Z2_JOBS_DIR/test.recover"
	_zt_lock_release "$_zt_job_id"

	if [ "$_zt_state" = "completed" ] && command -v z2_emit_event >/dev/null 2>&1; then
		z2_emit_event test_finished "best=${_zt_best_id} (${_zt_best_score}/${_zt_total_targets})" "" >/dev/null 2>&1 || true
	fi
}

_zt_on_signal() {
	_zt_state="cancelled"
	_zt_restore_and_finalize
	exit 0
}

_zt_worker() {
	_zt_job_id="$1"
	_zt_mode="$2"
	_zt_timeout="$3"
	_zt_scope="$4"
	_zt_custom_norm_file="$5"
	_zt_started_at="$6"

	unset Z2_LOCK_OWNER
	export Z2_TESTER_INTERNAL=1
	_zt_initial_score=null
	_zt_error=""
	_zt_restore_error=""
	_zt_compare=1
	if [ "$_zt_mode" = current ] || { [ "$_zt_mode" = custom ] && [ "$_zt_scope" = current ]; }; then
		_zt_compare=0
	fi
	_zt_tmp_seq=0
	_zt_row_seq=0
	_zt_finalized=0
	_zt_snapshot_taken=0
	_zt_state="running"
	_zt_step=0
	_zt_total_steps=1
	_zt_baseline_score=0
	_zt_total_targets=0
	_zt_best_id=""
	_zt_best_name=""
	_zt_best_ws=""
	_zt_best_score=0
	_zt_best_delta=0
	_zt_best_avg=0

	_zt_work_dir="$Z2_JOBS_DIR/.work_${_zt_job_id}"
	mkdir -p "$_zt_work_dir" "$Z2_RUN_DIR" || return 1
	if [ "$(id -u)" = 0 ]; then
		chmod a+x "$Z2_RUN_DIR" "$Z2_JOBS_DIR" && chmod 0711 "$_zt_work_dir" || return 1
	fi
	_zt_meta_tsv="$_zt_work_dir/meta.tsv"
	_zt_targets_file="$_zt_work_dir/targets.txt"
	_zt_cands_file="$_zt_work_dir/candidates.txt"
	: > "$_zt_meta_tsv"

	trap '_zt_restore_and_finalize' EXIT
	trap '_zt_on_signal' INT TERM HUP
	: > "$Z2_JOBS_DIR/test.lock/ready" || return 1
	if [ -f "$Z2_JOBS_DIR/test.cancel" ]; then
		_zt_state=cancelled
		_zt_restore_and_finalize
		return 0
	fi

	# Snapshot original state before Step 0
	if z2_nfqws2_pid >/dev/null 2>&1; then
		_zt_orig_running=1
	else
		_zt_orig_running=0
	fi
	_zt_cfg="${Z2_UCI_FILE:-$Z2_CONFIG_FILE}"
	if [ "$_zt_orig_running" = 1 ] && [ -s "$Z2_RUN_DIR/active.uci" ]; then
		_zt_cfg="$Z2_RUN_DIR/active.uci"
	fi
	_zt_orig_mode="$(Z2_UCI_FILE="$_zt_cfg" z2_uci_get main mode preset)"
	_zt_orig_preset="$(Z2_UCI_FILE="$_zt_cfg" z2_uci_get main preset general_ALT13)"
	_zt_orig_ws="$(Z2_UCI_FILE="$_zt_cfg" z2_uci_get flowseal youtube_ws disabled)"
	if [ "$_zt_orig_mode" = expert ]; then _zt_orig_preset=custom; fi

	_zt_build_targets "$_zt_mode" "$_zt_custom_norm_file" "$_zt_targets_file"
	_zt_prefer_gv=0
	if _zt_targets_include_youtube "$_zt_targets_file"; then
		_zt_prefer_gv=1
	fi
	_zt_total_targets="$(awk 'NF > 0 { c++ } END { print c + 0 }' "$_zt_targets_file")"
	z2_is_uint "$_zt_total_targets" || _zt_total_targets=0

	if [ "$_zt_total_targets" -eq 0 ]; then
		_zt_error=no_targets
		_zt_state="error"
		_zt_restore_and_finalize
		return 1
	fi

	# Measure the actual original service without a restart or config change.
	if [ "$_zt_orig_running" = 1 ] || [ "$_zt_compare" = 0 ]; then
		_zt_initial_pid="$(z2_nfqws2_pid 2>/dev/null || true)"
		_zt_initial_file="$_zt_work_dir/initial.tsv"
		_zt_write_state_json running true 0 0 1 "$_zt_orig_preset" "$_zt_orig_preset" "$_zt_orig_ws" \
			0 "$_zt_total_targets" "" "" "" 0 0 0 false "$_zt_meta_tsv"
		if ! _zt_error="$(z2_runtime_check)"; then
			_zt_state=error
		elif ! _zt_run_probes "$_zt_targets_file" "$_zt_initial_file" "$_zt_orig_preset" "$_zt_orig_ws"; then
			_zt_state=cancelled
		elif ! _zt_error="$(z2_runtime_check)" || [ "$(z2_nfqws2_pid)" != "$_zt_initial_pid" ]; then
			_zt_error="${_zt_error:-pid_changed}"
			_zt_state=error
		else
			_zt_initial_score="$_ZT_RP_PASSED"
			if [ "$_zt_compare" = 0 ]; then
				_zt_step=1
				_zt_append_row "$_zt_orig_preset" "$_zt_orig_preset" "$_zt_orig_mode" "$_zt_orig_ws" \
					0 1 "$_zt_initial_score" "$_zt_total_targets" 0 "$((_ZT_RP_SUM_MS / _zt_total_targets))" "" "$_zt_initial_file"
				_zt_state=completed
			fi
		fi
		if [ "$_zt_state" != running ]; then
			_zt_restore_and_finalize
			[ "$_zt_state" != error ]
			return $?
		fi
	fi

	_zt_build_candidates "$_zt_mode" "$_zt_scope" "$_zt_orig_mode" "$_zt_orig_preset" "$_zt_orig_ws" "$_zt_cands_file"
	_zt_cand_count="$(awk 'NF > 0 { c++ } END { print c + 0 }' "$_zt_cands_file")"
	z2_is_uint "$_zt_cand_count" || _zt_cand_count=0
	if [ "$_zt_cand_count" -eq 0 ]; then
		_zt_error=no_candidates
		_zt_state=error
		_zt_restore_and_finalize
		return 1
	fi
	_zt_total_steps=$((1 + _zt_cand_count))

	# Step 0: baseline (no bypass)
	if [ -f "$Z2_JOBS_DIR/test.cancel" ]; then
		_zt_state="cancelled"
		_zt_restore_and_finalize
		return 0
	fi

	_zt_step=0
	_zt_write_state_json \
		"running" "true" "0" \
		"$_zt_step" "$_zt_total_steps" \
		"Baseline (No bypass)" "baseline" "" \
		"0" "$_zt_total_targets" \
		"" "" "" "0" "0" "0" \
		"false" "$_zt_meta_tsv"

	if ! printf '%s %s\n' "$_zt_orig_running" "$_zt_job_id" | _zt_write_atomic "$Z2_JOBS_DIR/test.recover"; then
		_zt_state=error
		_zt_error=snapshot_failed
		_zt_restore_and_finalize
		return 1
	fi
	_zt_snapshot_taken=1
	if ! _zt_error="$(_zt_stop_checked)"; then
		_zt_state=error
		_zt_restore_and_finalize
		return 1
	fi

	_zt_base_tfile="$_zt_work_dir/targets_0.tsv"
	if ! _zt_run_probes "$_zt_targets_file" "$_zt_base_tfile" "baseline" ""; then
		_zt_state="cancelled"
		_zt_restore_and_finalize
		return 0
	fi
	_zt_baseline_score="$_ZT_RP_PASSED"
	_zt_base_avg=0
	if [ "$_ZT_RP_COUNT" -gt 0 ]; then
		_zt_base_avg=$((_ZT_RP_SUM_MS / _ZT_RP_COUNT))
	fi

	_zt_append_row \
		"baseline" "Baseline (No bypass)" "baseline" "" \
		"1" "1" \
		"$_zt_baseline_score" "$_zt_total_targets" "0" "$_zt_base_avg" \
		"" "$_zt_base_tfile" "0"

	_zt_step=1
	_zt_write_state_json \
		"running" "true" "0" \
		"$_zt_step" "$_zt_total_steps" \
		"Baseline (No bypass)" "baseline" "" \
		"$_zt_baseline_score" "$_zt_total_targets" \
		"" "" "" "0" "0" "0" \
		"false" "$_zt_meta_tsv"

	# Step 1..N: test each candidate strategy
	_zt_cand_idx=0
	while IFS='|' read -r _zt_c_mode _zt_c_id _zt_c_ws _zt_c_name; do
		[ -n "$_zt_c_id" ] || continue
		if [ -f "$Z2_JOBS_DIR/test.cancel" ]; then
			_zt_state="cancelled"
			break
		fi

		_zt_cand_idx=$((_zt_cand_idx + 1))
		_zt_step="$_zt_cand_idx"
		_zt_write_state_json \
			"running" "true" "0" \
			"$_zt_step" "$_zt_total_steps" \
			"$_zt_c_name" "$_zt_c_id" "$_zt_c_ws" \
			"$_zt_baseline_score" "$_zt_total_targets" \
			"" "" "" "0" "0" "0" \
			"false" "$_zt_meta_tsv"

		if ! _zt_error="$(_zt_start_candidate)"; then
			_zt_state=error
			_zt_append_row "$_zt_c_id" "$_zt_c_name" "$_zt_c_mode" "$_zt_c_ws" \
				0 0 0 "$_zt_total_targets" 0 0 "$_zt_error" ""
			break
		fi
		_zt_candidate_pid="$(z2_nfqws2_pid 2>/dev/null || true)"
		_zt_cand_tfile="$_zt_work_dir/targets_${_zt_cand_idx}.tsv"
		if ! _zt_run_probes "$_zt_targets_file" "$_zt_cand_tfile" "$_zt_c_id" "$_zt_c_ws"; then
			_zt_state="cancelled"
			break
		fi

		if ! _zt_error="$(Z2_RUN_DIR="$_zt_work_dir/runtime" z2_runtime_check)" ||
			[ "$(z2_nfqws2_pid 2>/dev/null)" != "$_zt_candidate_pid" ]; then
			_zt_state=error
			_zt_error="${_zt_error:-pid_changed}"
			_zt_append_row "$_zt_c_id" "$_zt_c_name" "$_zt_c_mode" "$_zt_c_ws" \
				0 0 0 "$_zt_total_targets" 0 0 "$_zt_error" ""
			break
		fi

		_zt_c_avg=0
		if [ "$_ZT_RP_COUNT" -gt 0 ]; then
			_zt_c_avg=$((_ZT_RP_SUM_MS / _ZT_RP_COUNT))
		fi
		_zt_c_delta=$((_ZT_RP_PASSED - _zt_baseline_score))

		_zt_c_has_gv=0
		if [ "$_zt_prefer_gv" -eq 1 ] && [ "$_zt_c_mode" = "preset" ] && _zt_preset_has_googlevideo "$_zt_c_id"; then
			_zt_c_has_gv=1
		fi

		_zt_append_row \
			"$_zt_c_id" "$_zt_c_name" "$_zt_c_mode" "$_zt_c_ws" \
			"0" "1" \
			"$_ZT_RP_PASSED" "$_zt_total_targets" "$_zt_c_delta" "$_zt_c_avg" \
			"" "$_zt_cand_tfile" "$_zt_c_has_gv"

		_zt_write_state_json \
			"running" "true" "0" \
			"$_zt_step" "$_zt_total_steps" \
			"$_zt_c_name" "$_zt_c_id" "$_zt_c_ws" \
			"$_zt_baseline_score" "$_zt_total_targets" \
			"" "" "" "0" "0" "0" \
			"false" "$_zt_meta_tsv"
	done < "$_zt_cands_file"

	if [ "$_zt_state" = "running" ] && [ -f "$Z2_JOBS_DIR/test.cancel" ]; then
		_zt_state=cancelled
	fi
	if [ "$_zt_state" = "running" ]; then
		_zt_state="completed"
		_zt_step="$_zt_total_steps"
	fi
	_zt_restore_and_finalize
	[ "$_zt_state" != error ]
}

# Wait only for this job. BusyBox ash keeps the original $$ in subshells,
# so use $! for the actual worker and a new ctl process to acquire the
# recovery lock with a live PID after an uncatchable signal.
_zt_supervise() {
	unset Z2_LOCK_OWNER Z2_TESTER_INTERNAL
	(
		# The parent publishes our PID before allowing any service changes.
		_zt_wait=0
		while [ "$(cat "$Z2_JOBS_DIR/test.lock/pid" 2>/dev/null)" = "$$" ]; do
			[ "$_zt_wait" -lt 20 ] && kill -0 "$$" 2>/dev/null || exit 1
			_zt_sleep_short
			_zt_wait=$((_zt_wait + 1))
		done
		[ "$(cat "$Z2_JOBS_DIR/test.lock/job" 2>/dev/null)" = "$_zt_job_id" ] || exit 1
		_zt_worker "$@"
	) &
	_zt_child=$!
	printf '%s\n' "$_zt_child" | _zt_write_atomic "$Z2_JOBS_DIR/test.pid" || {
		kill -TERM "$_zt_child" 2>/dev/null || true
		return 1
	}
	wait "$_zt_child" 2>/dev/null || true
	if [ "$(cat "$Z2_JOBS_DIR/test.lock/job" 2>/dev/null)" = "$_zt_job_id" ]; then
		Z2_RECOVER_TEST_JOB="$_zt_job_id" sh "$0" test status --json
	fi
}

z2_test_start() {
	_zt_st_mode="quick"
	_zt_st_targets=""
	_zt_st_targets_file=""
	_zt_st_scope="quick"
	_zt_st_timeout="4"
	_zt_st_bg=0
	_zt_st_json=0

	while [ "$#" -gt 0 ]; do
		case "$1" in
			--mode)
				[ "$#" -ge 2 ] || { printf '{"ok":false,"error":"missing --mode value"}\n'; return 1; }
				_zt_st_mode="$2"
				shift 2
				;;
			--targets)
				[ "$#" -ge 2 ] || { printf '{"ok":false,"error":"missing --targets value"}\n'; return 1; }
				_zt_st_targets="$2"
				shift 2
				;;
			--targets-file)
				[ "$#" -ge 2 ] || { printf '{"ok":false,"error":"missing --targets-file value"}\n'; return 1; }
				_zt_st_targets_file="$2"
				shift 2
				;;
			--scope)
				[ "$#" -ge 2 ] || { printf '{"ok":false,"error":"missing --scope value"}\n'; return 1; }
				_zt_st_scope="$2"
				shift 2
				;;
			--timeout)
				[ "$#" -ge 2 ] || { printf '{"ok":false,"error":"missing --timeout value"}\n'; return 1; }
				_zt_st_timeout="$2"
				shift 2
				;;
			--bg)
				_zt_st_bg=1
				shift
				;;
			--json)
				_zt_st_json=1
				shift
				;;
			*)
				if [ "$_zt_st_json" -eq 1 ]; then
					printf '{"ok":false,"error":"unknown option: %s"}\n' "$(z2_json_escape "$1")"
				else
					printf 'tester.sh: unknown option: %s\n' "$1" >&2
				fi
				return 1
				;;
		esac
	done

	if ! _zt_valid_mode "$_zt_st_mode"; then
		if [ "$_zt_st_json" -eq 1 ]; then
			printf '{"ok":false,"error":"invalid mode: %s"}\n' "$(z2_json_escape "$_zt_st_mode")"
		else
			printf 'tester.sh: invalid mode: %s\n' "$_zt_st_mode" >&2
		fi
		return 1
	fi

	case "$_zt_st_scope" in
		quick|current) ;;
		*)
			if [ "$_zt_st_json" -eq 1 ]; then
				printf '{"ok":false,"error":"invalid scope: %s"}\n' "$(z2_json_escape "$_zt_st_scope")"
			else
				printf 'tester.sh: invalid scope: %s\n' "$_zt_st_scope" >&2
			fi
			return 1
			;;
	esac

	if ! z2_is_uint "$_zt_st_timeout" || [ "$_zt_st_timeout" -lt 2 ] || [ "$_zt_st_timeout" -gt 15 ]; then
		if [ "$_zt_st_json" -eq 1 ]; then
			printf '{"ok":false,"error":"timeout must be integer 2..15"}\n'
		else
			printf 'tester.sh: timeout must be integer 2..15\n' >&2
		fi
		return 1
	fi

	mkdir -p "$Z2_JOBS_DIR" || return 1

	_zt_custom_norm=""
	if [ "$_zt_st_mode" = "custom" ]; then
		_zt_custom_norm="$Z2_JOBS_DIR/.custom_targets.$$"
		if [ -n "$_zt_st_targets_file" ]; then
			if [ ! -r "$_zt_st_targets_file" ]; then
				rm -f "$_zt_custom_norm"
				if [ "$_zt_st_json" -eq 1 ]; then
					printf '{"ok":false,"error":"targets file not readable"}\n'
				else
					printf 'tester.sh: targets file not readable: %s\n' "$_zt_st_targets_file" >&2
				fi
				return 1
			fi
			_zt_normalize_custom_targets_stream < "$_zt_st_targets_file" > "$_zt_custom_norm"
		else
			printf '%s\n' "$_zt_st_targets" | _zt_normalize_custom_targets_stream > "$_zt_custom_norm"
		fi
		if [ ! -s "$_zt_custom_norm" ]; then
			rm -f "$_zt_custom_norm"
			if [ "$_zt_st_json" -eq 1 ]; then
				printf '{"ok":false,"error":"no valid custom targets provided"}\n'
			else
				printf 'tester.sh: no valid custom targets provided\n' >&2
			fi
			return 1
		fi
	fi

	_zt_st_ts="$(_zt_now_sec)"
	_zt_job_id="test-${_zt_st_ts}-$$"
	_zt_mode="$_zt_st_mode"
	_zt_timeout="$_zt_st_timeout"
	_zt_started_at="$_zt_st_ts"

	if ! _zt_lock_acquire "$$" "$_zt_job_id"; then
		[ -n "$_zt_custom_norm" ] && rm -f "$_zt_custom_norm"
		if [ "$_zt_st_json" -eq 1 ]; then
			printf '{"ok":false,"error":"strategy test is already running"}\n'
		else
			printf '{"ok":false,"error":"strategy test is already running"}\n' >&2
		fi
		return 1
	fi

	rm -f "$Z2_JOBS_DIR/test.cancel" "$Z2_JOBS_DIR/test.pid" "$Z2_JOBS_DIR/best.env" "$Z2_JOBS_DIR/test.report.txt"
	_zt_write_state_json \
		"running" "true" "0" \
		"0" "1" \
		"Starting..." "" "" \
		"0" "0" \
		"" "" "" "0" "0" "0" \
		"false" "" || {
			_zt_lock_release "$_zt_job_id"
			printf '{"ok":false,"error":"state_write_failed"}\n'
			return 1
		}

	# Keep the common lock until the worker PID has been published. The
	# test reservation then protects the service through restoration.
	if [ "$_zt_st_bg" -eq 1 ]; then
		_zt_supervise "$_zt_job_id" "$_zt_st_mode" "$_zt_st_timeout" "$_zt_st_scope" "$_zt_custom_norm" "$_zt_st_ts" \
			</dev/null >/dev/null 2>&1 &
		_zt_monitor=$!
		_zt_wait=0
		while [ ! -s "$Z2_JOBS_DIR/test.pid" ] && kill -0 "$_zt_monitor" 2>/dev/null && [ "$_zt_wait" -lt 20 ]; do
			_zt_sleep_short
			_zt_wait=$((_zt_wait + 1))
		done
		_zt_bg_pid="$(cat "$Z2_JOBS_DIR/test.pid" 2>/dev/null || true)"
		if ! z2_is_uint "$_zt_bg_pid" || ! kill -0 "$_zt_bg_pid" 2>/dev/null ||
			! printf '%s\n' "$_zt_bg_pid" | _zt_write_atomic "$Z2_JOBS_DIR/test.lock/pid"; then
			_zt_lock_release "$_zt_job_id"
			printf '{"ok":false,"error":"worker_start_failed"}\n'
			return 1
		fi
		z2_lock_release
		printf '{"ok":true,"started":true,"job_id":"%s","pid":%s,"mode":"%s"}\n' \
			"$(z2_json_escape "$_zt_job_id")" "$_zt_bg_pid" "$(z2_json_escape "$_zt_st_mode")"
		return 0
	fi

	z2_lock_release
	_zt_worker "$_zt_job_id" "$_zt_st_mode" "$_zt_st_timeout" "$_zt_st_scope" "$_zt_custom_norm" "$_zt_st_ts"
	_zt_rc=$?
	if [ "$_zt_st_json" -eq 1 ]; then
		[ -r "$Z2_JOBS_DIR/test.state.json" ] && cat "$Z2_JOBS_DIR/test.state.json"
	else
		[ -r "$Z2_JOBS_DIR/test.report.txt" ] && cat "$Z2_JOBS_DIR/test.report.txt"
	fi
	return "$_zt_rc"
}

z2_test_status() {
	_zt_ss_json=0
	if [ "${1:-}" = "--json" ]; then
		_zt_ss_json=1
	fi
	_zt_ss_file="$Z2_JOBS_DIR/test.state.json"
	if [ ! -r "$_zt_ss_file" ]; then
		if [ "$_zt_ss_json" -eq 1 ]; then
			printf '{"schema":1,"state":"idle","is_running":false,"results":[]}\n'
		else
			printf 'State: idle\n'
		fi
		return 0
	fi

	# Re-check under the writer lock; another job may have started since the read.
	if grep -q '"state":"running"' "$_zt_ss_file" && ! z2_test_is_running; then
		if z2_lock_acquire 3 2>/dev/null; then z2_lock_release; fi
	fi

	if [ "$_zt_ss_json" -eq 1 ]; then
		cat "$_zt_ss_file"
		return 0
	fi

	awk '
	function get_str(s, key,    pat, p, r, e) {
		pat = "\"" key "\":\""
		p = index(s, pat)
		if (p == 0) return ""
		r = substr(s, p + length(pat))
		e = index(r, "\"")
		return (e > 0 ? substr(r, 1, e - 1) : r)
	}
	function get_num(s, key,    pat, p, r) {
		pat = "\"" key "\":"
		p = index(s, pat)
		if (p == 0) return "0"
		r = substr(s, p + length(pat))
		if (match(r, /^-?[0-9]+/)) return substr(r, RSTART, RLENGTH)
		return "0"
	}
	{
		buf = buf $0
	}
	END {
		st = get_str(buf, "state")
		mode = get_str(buf, "mode")
		step = get_num(buf, "step")
		tot = get_num(buf, "total_steps")
		cur = get_str(buf, "current_name")
		base = get_num(buf, "baseline_score")
		tcnt = get_num(buf, "total_targets")
		best = get_str(buf, "best_strategy")
		bws = get_str(buf, "best_youtube_ws")
		bscore = get_num(buf, "best_score")
		printf "State: %s (mode=%s, step=%s/%s)\n", st, mode, step, tot
		if (st == "running" && cur != "") printf "Current: %s\n", cur
		if (tcnt + 0 > 0 && index(buf, "\"is_baseline\":true")) printf "Baseline: %s/%s\n", base, tcnt
		if (!index(buf, "\"initial_score\":null")) printf "Initial: %s/%s\n", get_num(buf, "initial_score"), tcnt
		if (get_str(buf, "error") != "") printf "Error: %s\n", get_str(buf, "error")
		if (get_str(buf, "restore_error") != "") printf "Restore: %s\n", get_str(buf, "restore_error")
		if (best != "") {
			printf "Best: %s", best
			if (bws != "") printf " (youtube_ws=%s)", bws
			printf " %s/%s\n", bscore, tcnt
		}
	}' "$_zt_ss_file"
}

z2_test_stop() {
	_zt_sp_json=0
	if [ "${1:-}" = "--json" ]; then
		_zt_sp_json=1
	fi
	mkdir -p "$Z2_JOBS_DIR" || return 1
	: > "$Z2_JOBS_DIR/test.cancel"

	if z2_test_is_running; then
		if [ -f "$Z2_JOBS_DIR/test.lock/ready" ]; then kill -TERM "$_zt_lpid" 2>/dev/null || true; fi
		_zt_sp_wait=0
		while [ "$_zt_sp_wait" -lt 20 ] && z2_test_is_running; do
			_zt_sleep_short
			_zt_sp_wait=$((_zt_sp_wait + 1))
		done
	fi
	if z2_test_is_running; then
		printf '{"ok":false,"stopped":false,"error":"stopping"}\n'
		return 1
	fi
	z2_test_status --json >/dev/null
	if grep -q '"restored":false' "$Z2_JOBS_DIR/test.state.json" 2>/dev/null; then
		printf '{"ok":false,"stopped":true,"error":"restoration_failed"}\n'
		return 1
	fi

	if [ "$_zt_sp_json" -eq 1 ]; then
		printf '{"ok":true,"stopped":true}\n'
	else
		printf 'Strategy test stopped\n'
	fi
	return 0
}

z2_test_report() {
	if [ -r "$Z2_JOBS_DIR/test.report.txt" ]; then
		cat "$Z2_JOBS_DIR/test.report.txt"
		return 0
	fi
	return 1
}

z2_test_apply() (
	_zt_ap_preset="${1:-}"
	_zt_ap_ws="${2:-}"

	if z2_test_is_running; then
		printf 'tester.sh: cannot apply while strategy test is running\n' >&2
		return 1
	fi
	if [ -z "$_zt_ap_preset" ] || ! _zt_preset_exists "$_zt_ap_preset"; then
		printf 'tester.sh: preset not found: %s\n' "$_zt_ap_preset" >&2
		return 1
	fi
	# Only a verified winner may be applied through this command. In
	# particular, omitting youtube_ws must keep the measured variant.
	_zt_ap_best="$Z2_JOBS_DIR/best.env"
	if ! grep -Fxq "BEST_PRESET=$(z2_sh_quote "$_zt_ap_preset")" "$_zt_ap_best" 2>/dev/null; then
		printf 'tester.sh: no verified winner matching this preset\n' >&2
		return 1
	fi
	_zt_ap_measured="$(awk -F"'" '/^BEST_YOUTUBE_WS=/ {print $2; exit}' "$_zt_ap_best")"
	[ -n "$_zt_ap_ws" ] || _zt_ap_ws="$_zt_ap_measured"
	if ! _zt_valid_ws "$_zt_ap_ws" || [ "$_zt_ap_ws" != "$_zt_ap_measured" ]; then
		printf 'tester.sh: youtube_ws does not match the measured result\n' >&2
		return 1
	fi

	_zt_ap_tmp="$(mktemp -d "$Z2_RUN_DIR/winner.XXXXXX")" || return 1
	trap 'rm -rf "$_zt_ap_tmp"' EXIT
	cp "$(_z2_cfg_src)" "$_zt_ap_tmp/config" || return 1
	(
		Z2_UCI_FILE="$_zt_ap_tmp/config"
		z2_uci_set main mode preset &&
			z2_uci_set main preset "$_zt_ap_preset" &&
			z2_uci_set flowseal youtube_ws "$_zt_ap_ws"
	) || return 1
	_z2_pack_sources "$Z2_ETC_DIR" "$_zt_ap_tmp/sources.tar.gz" &&
		_z2_unpack_sources "$_zt_ap_tmp/sources.tar.gz" "$_zt_ap_tmp/sources" &&
		_z2_transaction tester "$_zt_ap_tmp/sources" "$_zt_ap_tmp/config"
)
