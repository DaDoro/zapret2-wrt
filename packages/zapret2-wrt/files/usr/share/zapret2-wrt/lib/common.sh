# Common helpers and overridable paths for zapret2-wrt (POSIX sh / BusyBox ash)

Z2_SHARE_DIR="${Z2_SHARE_DIR:-/usr/share/zapret2-wrt}"
Z2_ETC_DIR="${Z2_ETC_DIR:-/etc/zapret2-wrt}"
Z2_RUN_DIR="${Z2_RUN_DIR:-/var/run/zapret2}"
Z2_NFQWS2="${Z2_NFQWS2:-/usr/bin/nfqws2}"
Z2_UCI_CONFIG="${Z2_UCI_CONFIG:-zapret2}"
Z2_UCI_FILE="${Z2_UCI_FILE:-}"
Z2_QNUM="${Z2_QNUM:-200}"
Z2_FWMARK="${Z2_FWMARK:-0x40000000}"
Z2_UID="${Z2_UID:-1:1}"
Z2_POSTNAT_MARK="${Z2_POSTNAT_MARK:-0x20000000}"
Z2_EXCLUDED_CTMARK="${Z2_EXCLUDED_CTMARK:-0x10000000}"
Z2_NFT_TABLE="${Z2_NFT_TABLE:-zapret2_wrt}"
Z2_INIT_SCRIPT="${Z2_INIT_SCRIPT:-/etc/init.d/zapret2-wrt}"
Z2_NFQUEUE_PROC="${Z2_NFQUEUE_PROC:-/proc/net/netfilter/nfnetlink_queue}"
Z2_CONFIG_FILE="${Z2_CONFIG_FILE:-/etc/config/$Z2_UCI_CONFIG}"

z2_log() {
	level="$1"
	shift
	msg="$*"
	case "$level" in
		error) prio="err" ;;
		warning) prio="warn" ;;
		err|warn|notice|info|debug) prio="$level" ;;
		*) prio="info" ;;
	esac
	if command -v logger >/dev/null 2>&1; then
		logger -t zapret2-wrt -p "daemon.${prio}" -- "$msg" 2>/dev/null || \
			printf '%s [%s] zapret2-wrt: %s\n' "$(date '+%Y-%m-%d %H:%M:%S' 2>/dev/null || echo 0)" "$prio" "$msg" >&2
	else
		printf '%s [%s] zapret2-wrt: %s\n' "$(date '+%Y-%m-%d %H:%M:%S' 2>/dev/null || echo 0)" "$prio" "$msg" >&2
	fi
}

z2_is_uint() {
	case "${1:-}" in
		''|*[!0-9]*) return 1 ;;
		*) return 0 ;;
	esac
}

z2_trim() {
	Z2_TRIM_IN="${1:-}" awk 'BEGIN {
		s = ENVIRON["Z2_TRIM_IN"]
		gsub(/\r/, "", s)
		sub(/^[ \t\n]+/, "", s)
		sub(/[ \t\n]+$/, "", s)
		print s
	}'
}

z2_sh_quote() {
	Z2_QUOTE_IN="${1:-}" awk 'BEGIN {
		s = ENVIRON["Z2_QUOTE_IN"]
		gsub(/\047/, "\047\\\047\047", s)
		printf "\047%s\047", s
	}'
}

z2_json_escape() {
	Z2_JSON_IN="${1:-}" awk 'BEGIN {
		s = ENVIRON["Z2_JSON_IN"]
		out = ""
		len = length(s)
		for (i = 1; i <= len; i++) {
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
		printf "%s", out
	}'
}

z2_csv_merge() {
	# Concatenate all arguments with commas, trim, skip empty, dedup preserving order.
	joined=""
	for part in "$@"; do
		[ -n "$part" ] || continue
		if [ -n "$joined" ]; then
			joined="${joined},${part}"
		else
			joined="$part"
		fi
	done
	[ -n "$joined" ] || return 0
	Z2_CSV_IN="$joined" awk 'BEGIN {
		s = ENVIRON["Z2_CSV_IN"]
		n = split(s, arr, ",")
		out = ""
		for (i = 1; i <= n; i++) {
			tok = arr[i]
			gsub(/\r/, "", tok)
			sub(/^[ \t]+/, "", tok)
			sub(/[ \t]+$/, "", tok)
			if (tok == "" || seen[tok]++) continue
			out = (out == "" ? tok : out "," tok)
		}
		printf "%s", out
	}'
}

_z2_uci_fallback_file() {
	if [ -n "${Z2_UCI_FILE:-}" ]; then
		printf '%s\n' "$Z2_UCI_FILE"
		return 0
	fi
	if command -v uci >/dev/null 2>&1; then
		return 1
	fi
	printf '%s\n' "$Z2_CONFIG_FILE"
	return 0
}

_z2_uci_awk_query() {
	_uq_mode="$1"
	_uq_sec="$2"
	_uq_opt="$3"
	_uq_file="$4"
	[ -r "$_uq_file" ] || return 1

	Z2_UQ_MODE="$_uq_mode" Z2_UQ_SEC="$_uq_sec" Z2_UQ_OPT="$_uq_opt" awk '
	function ltrim(s) { sub(/^[ \t]+/, "", s); return s }
	function rtrim(s) { sub(/[ \t]+$/, "", s); return s }
	function strip_comment(s,    i, ch, q, out) {
		q = ""
		out = ""
		for (i = 1; i <= length(s); i++) {
			ch = substr(s, i, 1)
			if (q != "") {
				out = out ch
				if (ch == "\\" && q == "\"" && i < length(s)) {
					i++
					out = out substr(s, i, 1)
				} else if (ch == q) {
					if (q == "\047" && substr(s, i + 1, 3) == "\\\047\047") {
						out = out "\\\047\047"
						i += 3
					} else {
						q = ""
					}
				}
			} else {
				if (ch == "#" ) break
				if (ch == "\047" || ch == "\"") q = ch
				out = out ch
			}
		}
		return out
	}
	function parse_token(s,    i, ch, q, val, rest) {
		s = ltrim(s)
		if (s == "") {
			TOK_VAL = ""
			TOK_REST = ""
			return 0
		}
		ch = substr(s, 1, 1)
		if (ch == "\047" || ch == "\"") {
			q = ch
			val = ""
			for (i = 2; i <= length(s); i++) {
				ch = substr(s, i, 1)
				if (ch == "\\" && q == "\"" && i < length(s)) {
					i++
					val = val substr(s, i, 1)
				} else if (ch == q) {
					# Handle shell/UCI single-quote escape pattern: '\''
					if (q == "\047" && substr(s, i + 1, 3) == "\\\047\047") {
						val = val "\047"
						i += 3
					} else {
						TOK_VAL = val
						TOK_REST = substr(s, i + 1)
						return 1
					}
				} else {
					val = val ch
				}
			}
			TOK_VAL = val
			TOK_REST = ""
			return 1
		}
		if (match(s, /[ \t]/)) {
			TOK_VAL = substr(s, 1, RSTART - 1)
			TOK_REST = substr(s, RSTART)
		} else {
			TOK_VAL = s
			TOK_REST = ""
		}
		return 1
	}
	BEGIN {
		mode = ENVIRON["Z2_UQ_MODE"]
		want_sec = ENVIRON["Z2_UQ_SEC"]
		want_opt = ENVIRON["Z2_UQ_OPT"]
		cur_sec = ""
		found_opt = 0
		opt_val = ""
		list_count = 0
	}
	{
		line = $0
		sub(/\r$/, "", line)
		line = rtrim(ltrim(strip_comment(line)))
		if (line == "") next
		if (!parse_token(line)) next
		kw = TOK_VAL
		rest = TOK_REST
		if (kw == "config") {
			if (!parse_token(rest)) { cur_sec = ""; next }
			# section type = TOK_VAL
			if (parse_token(TOK_REST)) {
				cur_sec = TOK_VAL
			} else {
				cur_sec = ""
			}
		} else if (cur_sec == want_sec && kw == "option" && mode == "option") {
			if (!parse_token(rest)) next
			key = TOK_VAL
			if (key == want_opt) {
				parse_token(TOK_REST)
				opt_val = TOK_VAL
				found_opt = 1
			}
		} else if (cur_sec == want_sec && kw == "list" && mode == "list") {
			if (!parse_token(rest)) next
			key = TOK_VAL
			if (key == want_opt) {
				parse_token(TOK_REST)
				if (TOK_VAL != "") {
					print TOK_VAL
					list_count++
				}
			}
		}
	}
	END {
		if (mode == "option") {
			if (!found_opt) exit 1
			printf "%s", opt_val
		} else {
			if (list_count == 0) exit 1
		}
	}' "$_uq_file"
}

z2_uci_get() {
	_ug_sec="$1"
	_ug_opt="$2"
	_ug_def="${3:-}"
	if _ug_file="$(_z2_uci_fallback_file)"; then
		if _ug_val="$(_z2_uci_awk_query option "$_ug_sec" "$_ug_opt" "$_ug_file")"; then
			printf '%s\n' "$_ug_val"
			return 0
		fi
		printf '%s\n' "$_ug_def"
		return 0
	fi
	if _ug_val="$(uci -q get "${Z2_UCI_CONFIG}.${_ug_sec}.${_ug_opt}" 2>/dev/null)"; then
		printf '%s\n' "$_ug_val"
		return 0
	fi
	printf '%s\n' "$_ug_def"
	return 0
}

z2_uci_get_list() {
	_ul_sec="$1"
	_ul_opt="$2"
	if _ul_file="$(_z2_uci_fallback_file)"; then
		_z2_uci_awk_query list "$_ul_sec" "$_ul_opt" "$_ul_file" || true
		return 0
	fi
	_ul_raw="$(uci -q get "${Z2_UCI_CONFIG}.${_ul_sec}.${_ul_opt}" 2>/dev/null)" || return 0
	[ -n "$_ul_raw" ] || return 0
	Z2_LIST_RAW="$_ul_raw" awk 'BEGIN {
		n = split(ENVIRON["Z2_LIST_RAW"], a, /[ \t\n]+/)
		for (i = 1; i <= n; i++) {
			if (a[i] != "") print a[i]
		}
	}'
}

z2_find_preset() {
	preset_id="${1:-}"
	case "$preset_id" in
		''|*..*|*/*|*\\*) return 1 ;;
	esac
	for candidate in \
		"$Z2_ETC_DIR/imports/${preset_id}.preset" \
		"$Z2_ETC_DIR/presets/${preset_id}.preset" \
		"$Z2_ETC_DIR/presets/presets/${preset_id}.preset" \
		"$Z2_SHARE_DIR/presets/${preset_id}.preset"
	do
		if [ -f "$candidate" ]; then
			printf '%s\n' "$candidate"
			return 0
		fi
	done
	return 1
}

z2_find_system_list() {
	filename="${1:-}"
	case "$filename" in
		''|*..*|*/*|*\\*) return 0 ;;
	esac
	for candidate in \
		"$Z2_ETC_DIR/presets/lists/${filename}" \
		"$Z2_SHARE_DIR/lists/${filename}"
	do
		if [ -f "$candidate" ]; then
			printf '%s\n' "$candidate"
			return 0
		fi
	done
	return 0
}

z2_find_lua_dir() {
	printf '%s\n' "$Z2_SHARE_DIR/lua"
}

# Nested ctl calls from rpcd and init inherit the owner, never the right
# to release the caller's lock. The test job outlives its start command.
z2_lock_acquire() {
	_zlock="$Z2_RUN_DIR/lock"
	mkdir -p "$Z2_RUN_DIR" || return 1
	if [ -n "${Z2_LOCK_OWNER:-}" ] && [ "$(cat "$_zlock/pid" 2>/dev/null)" = "$Z2_LOCK_OWNER" ] &&
	   kill -0 "$Z2_LOCK_OWNER" 2>/dev/null; then
		return 0
	fi
	_zwait=0
	while ! mkdir "$_zlock" 2>/dev/null; do
		_zpid="$(cat "$_zlock/pid" 2>/dev/null)"
		if z2_is_uint "$_zpid" && ! kill -0 "$_zpid" 2>/dev/null; then
			if mkdir "$_zlock/reap" 2>/dev/null; then
				if [ "$(cat "$_zlock/pid" 2>/dev/null)" = "$_zpid" ]; then
					rm -f "$_zlock/pid"
				fi
				rmdir "$_zlock/reap" "$_zlock" 2>/dev/null || true
			fi
			continue
		fi
		[ "$_zwait" -lt "${1:-5}" ] || return 1
		sleep 1
		_zwait=$((_zwait + 1))
	done
	printf '%s\n' "$$" > "$_zlock/pid" || { rm -rf "$_zlock"; return 1; }
	export Z2_LOCK_OWNER="$$"
	[ "${Z2_TESTER_INTERNAL:-0}" != 1 ] || return 0
	_zjob="${Z2_JOBS_DIR:-$Z2_RUN_DIR/jobs}/test.lock/pid"
	if [ -f "$_zjob" ]; then
		_zpid="$(cat "$_zjob")"
		if z2_is_uint "$_zpid" && kill -0 "$_zpid" 2>/dev/null &&
		   ! grep -q '^State:[[:space:]]*Z' "/proc/$_zpid/status" 2>/dev/null; then
			z2_lock_release
			printf 'strategy test is running; stop it first\n' >&2
			return 1
		fi
	fi
	if command -v z2_test_recover >/dev/null 2>&1; then
		z2_test_recover || { z2_lock_release; return 1; }
	fi
	return 0
}

z2_lock_release() {
	[ "${Z2_LOCK_OWNER:-}" = "$$" ] || return 0
	if [ "$(cat "$Z2_RUN_DIR/lock/pid" 2>/dev/null)" = "$$" ]; then
		rm -rf "$Z2_RUN_DIR/lock"
	fi
	unset Z2_LOCK_OWNER
}

# Pre-split installations kept local imports at the top of the bundle.
# Never overwrite a distinct local file, even after an interrupted migration.
z2_migrate_imports() {
	for _zm_file in "$Z2_ETC_DIR"/presets/*.preset; do
		[ -f "$_zm_file" ] || continue
		_zm_to="$Z2_ETC_DIR/imports/${_zm_file##*/}"
		mkdir -p "$Z2_ETC_DIR/imports" || return 1
		if [ -e "$_zm_to" ]; then
			cmp -s "$_zm_file" "$_zm_to" || {
				printf 'Conflicting local presets: %s and %s\n' "$_zm_file" "$_zm_to" >&2
				return 1
			}
			rm -f "$_zm_file" || return 1
		else
			mv "$_zm_file" "$_zm_to" || return 1
		fi
	done
	return 0
}

z2_record_event() {
	ev_type="${1:-unknown}"
	ev_reason="${2:-}"
	ev_ts="$(date +%s 2>/dev/null || echo 0)"
	z2_is_uint "$ev_ts" || ev_ts=0
	mkdir -p "$Z2_RUN_DIR" || return 1
	tmp_ev="$Z2_RUN_DIR/last_event.env.tmp.$$"
	{
		printf 'EVENT_TYPE=%s\n' "$(z2_sh_quote "$ev_type")"
		printf 'EVENT_TS=%s\n' "$(z2_sh_quote "$ev_ts")"
		printf 'EVENT_REASON=%s\n' "$(z2_sh_quote "$ev_reason")"
	} > "$tmp_ev" && mv -f "$tmp_ev" "$Z2_RUN_DIR/last_event.env"
}

z2_nfqws2_pid() {
	pids=""
	if command -v pidof >/dev/null 2>&1; then
		pids="$(pidof nfqws2 2>/dev/null || true)"
	fi
	if [ -z "$pids" ] && [ -d /proc ]; then
		for cmd_file in /proc/[0-9]*/cmdline; do
			[ -r "$cmd_file" ] || continue
			cmd="$(tr '\0' ' ' < "$cmd_file" 2>/dev/null || true)"
			case "${cmd%% *}" in
				nfqws2|*/nfqws2)
					p="${cmd_file#/proc/}"
					p="${p%/cmdline}"
					if z2_is_uint "$p" && [ "$p" != "$$" ]; then
						pids="${pids:+$pids }$p"
					fi
					;;
			esac
		done
	fi
	[ -n "$pids" ] || return 1

	count=0
	first=""
	for p in $pids; do
		z2_is_uint "$p" || continue
		[ -n "$first" ] || first="$p"
		count=$((count + 1))
	done
	[ -n "$first" ] || return 1

	if [ "$count" -eq 1 ]; then
		printf '%s\n' "$first"
		return 0
	fi

	# Multiple matches: prefer the instance launched with args.conf
	for p in $pids; do
		z2_is_uint "$p" || continue
		cmd_file="/proc/$p/cmdline"
		[ -r "$cmd_file" ] || continue
		cmd="$(tr '\0' ' ' < "$cmd_file" 2>/dev/null || true)"
		case "$cmd" in
			*args.conf*)
				printf '%s\n' "$p"
				return 0
				;;
		esac
	done

	printf '%s\n' "$first"
	return 0
}

z2_validate_port_spec() {
	_zc_spec="${1:-}"
	[ -n "$_zc_spec" ] || return 1
	Z2_PORT_SPEC="$_zc_spec" awk '
	function valid_port(p,    v) {
		if (p == "" || length(p) > 5) return 0
		if (p !~ /^[0-9]+$/) return 0
		if (substr(p, 1, 1) == "0") return 0
		v = p + 0
		return (v >= 1 && v <= 65535)
	}
	BEGIN {
		s = ENVIRON["Z2_PORT_SPEC"]
		gsub(/\r/, "", s)
		n = split(s, arr, ",")
		if (n == 0) exit 1
		for (i = 1; i <= n; i++) {
			tok = arr[i]
			sub(/^[ \t]+/, "", tok)
			sub(/[ \t]+$/, "", tok)
			if (tok == "") exit 1
			dash = index(tok, "-")
			if (dash > 0) {
				if (index(substr(tok, dash + 1), "-") > 0) exit 1
				a = substr(tok, 1, dash - 1)
				b = substr(tok, dash + 1)
				if (!valid_port(a) || !valid_port(b)) exit 1
				if ((a + 0) > (b + 0)) exit 1
			} else {
				if (!valid_port(tok)) exit 1
			}
		}
		exit 0
	}'
}

_z2_uci_fallback_mutate() {
	_zc_op="$1"
	_zc_sec="$2"
	_zc_opt="$3"
	_zc_val="$4"
	_zc_file="$5"

	_zc_dir="${_zc_file%/*}"
	if [ "$_zc_dir" != "$_zc_file" ] && [ -n "$_zc_dir" ]; then
		mkdir -p "$_zc_dir" || return 1
	fi

	_zc_qval="$(z2_sh_quote "$_zc_val")"
	_zc_tmp="${_zc_file}.tmp.$$"

	if [ ! -f "$_zc_file" ]; then
		if [ "$_zc_op" = "del_list" ]; then
			return 0
		fi
		if [ "$_zc_op" = "set" ]; then
			printf "config %s '%s'\n\toption %s %s\n" "$_zc_sec" "$_zc_sec" "$_zc_opt" "$_zc_qval" > "$_zc_tmp" || {
				rm -f "$_zc_tmp"
				return 1
			}
		elif [ "$_zc_op" = "add_list" ]; then
			printf "config %s '%s'\n\tlist %s %s\n" "$_zc_sec" "$_zc_sec" "$_zc_opt" "$_zc_qval" > "$_zc_tmp" || {
				rm -f "$_zc_tmp"
				return 1
			}
		fi
		mv -f "$_zc_tmp" "$_zc_file" || { rm -f "$_zc_tmp"; return 1; }
		return 0
	fi

	Z2_UM_OP="$_zc_op" \
	Z2_UM_SEC="$_zc_sec" \
	Z2_UM_OPT="$_zc_opt" \
	Z2_UM_VAL="$_zc_val" \
	Z2_UM_QVAL="$_zc_qval" \
	awk '
	function ltrim(s) { sub(/^[ \t]+/, "", s); return s }
	function rtrim(s) { sub(/[ \t]+$/, "", s); return s }
	function strip_comment(s,    i, ch, q, out) {
		q = ""
		out = ""
		for (i = 1; i <= length(s); i++) {
			ch = substr(s, i, 1)
			if (q != "") {
				out = out ch
				if (ch == "\\" && q == "\"" && i < length(s)) {
					i++
					out = out substr(s, i, 1)
				} else if (ch == q) {
					if (q == "\047" && substr(s, i + 1, 3) == "\\\047\047") {
						out = out "\\\047\047"
						i += 3
					} else {
						q = ""
					}
				}
			} else {
				if (ch == "#") break
				if (ch == "\047" || ch == "\"") q = ch
				out = out ch
			}
		}
		return out
	}
	function parse_token(s,    i, ch, q, val) {
		s = ltrim(s)
		if (s == "") {
			TOK_VAL = ""
			TOK_REST = ""
			return 0
		}
		ch = substr(s, 1, 1)
		if (ch == "\047" || ch == "\"") {
			q = ch
			val = ""
			for (i = 2; i <= length(s); i++) {
				ch = substr(s, i, 1)
				if (ch == "\\" && q == "\"" && i < length(s)) {
					i++
					val = val substr(s, i, 1)
				} else if (ch == q) {
					if (q == "\047" && substr(s, i + 1, 3) == "\\\047\047") {
						val = val "\047"
						i += 3
					} else {
						TOK_VAL = val
						TOK_REST = substr(s, i + 1)
						return 1
					}
				} else {
					val = val ch
				}
			}
			TOK_VAL = val
			TOK_REST = ""
			return 1
		}
		if (match(s, /[ \t]/)) {
			TOK_VAL = substr(s, 1, RSTART - 1)
			TOK_REST = substr(s, RSTART)
		} else {
			TOK_VAL = s
			TOK_REST = ""
		}
		return 1
	}
	function leading_ws(s) {
		if (match(s, /^[ \t]+/)) return substr(s, RSTART, RLENGTH)
		return "\t"
	}
	function emit_all(    i) {
		for (i = 1; i <= n; i++) print lines[i]
	}
	BEGIN {
		op = ENVIRON["Z2_UM_OP"]
		want_sec = ENVIRON["Z2_UM_SEC"]
		want_opt = ENVIRON["Z2_UM_OPT"]
		want_val = ENVIRON["Z2_UM_VAL"]
		qval = ENVIRON["Z2_UM_QVAL"]
		n = 0
	}
	{
		raw = $0
		sub(/\r$/, "", raw)
		lines[++n] = raw
	}
	END {
		cur_sec = ""
		sec_found = 0
		sec_last_nonblank = 0
		sec_ended = 0
		opt_replaced = 0
		removed = 0

		for (i = 1; i <= n; i++) {
			raw = lines[i]
			trimmed = rtrim(ltrim(strip_comment(raw)))
			keep[i] = 1

			if (trimmed == "") continue

			kw = ""
			rest = ""
			if (parse_token(trimmed)) {
				kw = TOK_VAL
				rest = TOK_REST
			}

			if (kw == "config") {
				if (cur_sec == want_sec && !sec_ended) {
					sec_ended = 1
				}
				if (parse_token(rest) && parse_token(TOK_REST)) {
					cur_sec = TOK_VAL
				} else {
					cur_sec = ""
				}
				if (cur_sec == want_sec && !sec_found) {
					sec_found = 1
					sec_last_nonblank = i
				}
				continue
			}

			if (cur_sec == want_sec) {
				if (kw == "option" && op == "set") {
					if (parse_token(rest) && TOK_VAL == want_opt) {
						if (!opt_replaced) {
							ws = leading_ws(raw)
							lines[i] = ws "option " want_opt " " qval
							opt_replaced = 1
							sec_last_nonblank = i
						} else {
							keep[i] = 0
						}
						continue
					}
				} else if (kw == "list" && op == "add_list") {
					if (parse_token(rest) && TOK_VAL == want_opt) {
						parse_token(TOK_REST)
						if (TOK_VAL == "") {
							keep[i] = 0
							continue
						}
					}
				} else if (kw == "list" && op == "del_list") {
					if (parse_token(rest) && TOK_VAL == want_opt) {
						parse_token(TOK_REST)
						if (TOK_VAL == want_val) {
							keep[i] = 0
							removed++
							continue
						}
					}
				}
				sec_last_nonblank = i
			}
		}

		if (op == "set") {
			if (!sec_found) {
				emit_all()
				if (n > 0 && lines[n] != "") print ""
				print "config " want_sec " \047" want_sec "\047"
				print "\toption " want_opt " " qval
			} else if (opt_replaced) {
				for (i = 1; i <= n; i++) {
					if (keep[i]) print lines[i]
				}
			} else {
				for (i = 1; i <= n; i++) {
					if (keep[i]) print lines[i]
					if (i == sec_last_nonblank) {
						print "\toption " want_opt " " qval
					}
				}
			}
		} else if (op == "add_list") {
			if (!sec_found) {
				emit_all()
				if (n > 0 && lines[n] != "") print ""
				print "config " want_sec " \047" want_sec "\047"
				print "\tlist " want_opt " " qval
			} else {
				for (i = 1; i <= n; i++) {
					if (keep[i]) print lines[i]
					if (i == sec_last_nonblank) {
						print "\tlist " want_opt " " qval
					}
				}
			}
		} else if (op == "del_list") {
			for (i = 1; i <= n; i++) {
				if (keep[i]) print lines[i]
			}
		}
	}' "$_zc_file" > "$_zc_tmp" || { rm -f "$_zc_tmp"; return 1; }

	mv -f "$_zc_tmp" "$_zc_file" || { rm -f "$_zc_tmp"; return 1; }
	return 0
}

z2_uci_set() {
	_zc_sec="$1"
	_zc_opt="$2"
	_zc_val="$3"
	if _zc_file="$(_z2_uci_fallback_file)"; then
		_z2_uci_fallback_mutate set "$_zc_sec" "$_zc_opt" "$_zc_val" "$_zc_file"
		return $?
	fi
	uci set "${Z2_UCI_CONFIG}.${_zc_sec}.${_zc_opt}=${_zc_val}"
}

z2_uci_add_list() {
	_zc_sec="$1"
	_zc_opt="$2"
	_zc_val="$3"
	[ -n "$_zc_val" ] || return 1

	if z2_uci_get_list "$_zc_sec" "$_zc_opt" | Z2_NEED="$_zc_val" awk '
		BEGIN { need = ENVIRON["Z2_NEED"]; found = 0 }
		$0 == need { found = 1; exit }
		END { exit (found ? 0 : 1) }
	'; then
		return 0
	fi

	if _zc_file="$(_z2_uci_fallback_file)"; then
		_z2_uci_fallback_mutate add_list "$_zc_sec" "$_zc_opt" "$_zc_val" "$_zc_file"
		return $?
	fi
	uci add_list "${Z2_UCI_CONFIG}.${_zc_sec}.${_zc_opt}=${_zc_val}"
}

z2_uci_del_list() {
	_zc_sec="$1"
	_zc_opt="$2"
	_zc_val="$3"
	if _zc_file="$(_z2_uci_fallback_file)"; then
		_z2_uci_fallback_mutate del_list "$_zc_sec" "$_zc_opt" "$_zc_val" "$_zc_file"
		return $?
	fi
	uci -q del_list "${Z2_UCI_CONFIG}.${_zc_sec}.${_zc_opt}=${_zc_val}"
}

z2_uci_commit() {
	if _z2_uci_fallback_file >/dev/null; then
		return 0
	fi
	uci commit "$Z2_UCI_CONFIG"
}
