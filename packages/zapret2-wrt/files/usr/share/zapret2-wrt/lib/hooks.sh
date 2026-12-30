# Event dispatch and hook runner for zapret2-wrt (POSIX sh / BusyBox ash)

Z2_HOOK_TIMEOUT="${Z2_HOOK_TIMEOUT:-15}"
Z2_HOOKS_SYNC="${Z2_HOOKS_SYNC:-0}"
Z2_UBUS_BIN="${Z2_UBUS_BIN:-ubus}"

_z2_hooks_scan() {
	_zh_s_dir="$1"
	[ -d "$_zh_s_dir" ] || return 0
	(
		LC_ALL=C
		export LC_ALL
		for _zh_s_f in "$_zh_s_dir"/*.sh; do
			[ -f "$_zh_s_f" ] && printf '%s\n' "$_zh_s_f"
		done
	) | LC_ALL=C sort
}

_z2_hooks_status_extract() {
	_zh_sf="$1"
	[ -r "$_zh_sf" ] || return 1
	awk '
	function unquote_json(s,    out, i, len, ch, nxt) {
		out = ""
		len = length(s)
		for (i = 1; i <= len; i++) {
			ch = substr(s, i, 1)
			if (ch == "\\" && i < len) {
				i++
				nxt = substr(s, i, 1)
				if (nxt == "n") out = out "\n"
				else if (nxt == "r") out = out "\r"
				else if (nxt == "t") out = out "\t"
				else if (nxt == "b") out = out "\b"
				else if (nxt == "f") out = out "\f"
				else out = out nxt
			} else {
				out = out ch
			}
		}
		return out
	}
	function extract_str(line, key,    pat, rest, pos, i, len, ch, esc, val) {
		pat = "\"" key "\""
		pos = index(line, pat)
		if (pos == 0) return ""
		rest = substr(line, pos + length(pat))
		sub(/^[ \t]*:[ \t]*/, "", rest)
		if (substr(rest, 1, 1) != "\"") return ""
		len = length(rest)
		esc = 0
		val = ""
		for (i = 2; i <= len; i++) {
			ch = substr(rest, i, 1)
			if (esc) {
				val = val "\\" ch
				esc = 0
			} else if (ch == "\\") {
				esc = 1
			} else if (ch == "\"") {
				return unquote_json(val)
			} else {
				val = val ch
			}
		}
		return ""
	}
	function collect_issues(str,    i, len, ch, in_q, esc, cur) {
		len = length(str)
		in_q = 0
		esc = 0
		cur = ""
		for (i = 1; i <= len; i++) {
			ch = substr(str, i, 1)
			if (in_q) {
				if (esc) {
					cur = cur "\\" ch
					esc = 0
				} else if (ch == "\\") {
					esc = 1
				} else if (ch == "\"") {
					if (cur != "") {
						if (issues_json != "") issues_json = issues_json ","
						issues_json = issues_json "\"" cur "\""
						if (issues_csv != "") issues_csv = issues_csv ","
						issues_csv = issues_csv unquote_json(cur)
					}
					cur = ""
					in_q = 0
				} else {
					cur = cur ch
				}
			} else {
				if (ch == "\"") {
					in_q = 1
					cur = ""
				} else if (ch == "]") {
					in_issues = 0
					break
				}
			}
		}
	}
	function update_depth(line,    i, len, ch, in_q, esc) {
		len = length(line)
		in_q = 0
		esc = 0
		for (i = 1; i <= len; i++) {
			ch = substr(line, i, 1)
			if (in_q) {
				if (esc) esc = 0
				else if (ch == "\\") esc = 1
				else if (ch == "\"") in_q = 0
			} else {
				if (ch == "\"") in_q = 1
				else if (ch == "{") depth++
				else if (ch == "}") {
					if (in_strategy && depth == strat_depth) in_strategy = 0
					depth--
				}
			}
		}
	}
	BEGIN {
		depth = 0
		in_strategy = 0
		strat_depth = 0
		in_issues = 0
		health = ""
		strat_id = ""
		strat_mode = ""
		issues_csv = ""
		issues_json = ""
	}
	{
		line = $0
		sub(/\r$/, "", line)

		if (in_issues) {
			collect_issues(line)
		} else if (depth == 1) {
			if (health == "" && line ~ /^[ \t]*"health"[ \t]*:/) {
				health = extract_str(line, "health")
			} else if (line ~ /^[ \t]*"issues"[ \t]*:/) {
				pos = index(line, "[")
				if (pos > 0) {
					in_issues = 1
					collect_issues(substr(line, pos + 1))
				}
			} else if (line ~ /^[ \t]*"strategy"[ \t]*:[ \t]*\{/) {
				in_strategy = 1
				strat_depth = 2
			}
		} else if (in_strategy && depth == strat_depth) {
			if (strat_id == "" && line ~ /^[ \t]*"id"[ \t]*:/) {
				strat_id = extract_str(line, "id")
			} else if (strat_mode == "" && line ~ /^[ \t]*"mode"[ \t]*:/) {
				strat_mode = extract_str(line, "mode")
			}
		}

		update_depth(line)
	}
	END {
		gsub(/[\r\n]/, " ", health)
		gsub(/[\r\n]/, " ", strat_id)
		gsub(/[\r\n]/, " ", strat_mode)
		gsub(/[\r\n]/, " ", issues_csv)
		printf "HEALTH=%s\n", (health != "" ? health : "unknown")
		printf "STRATEGY_ID=%s\n", strat_id
		printf "STRATEGY_MODE=%s\n", strat_mode
		printf "ISSUES_CSV=%s\n", issues_csv
		printf "ISSUES_JSON=[%s]\n", issues_json
	}
	' "$_zh_sf" 2>/dev/null
}

# Minimal BusyBox builds without setsid still expose parent PIDs in procfs.
# Collect descendants before signaling the parent, which would reparent them.
_z2_hook_tree() {
	awk -v root="$1" '
		function emit(p,    i) {
			for (i in parent) if (parent[i] == p) emit(i)
			print p
		}
		/^Pid:/ { pid = $2 }
		/^PPid:/ { parent[pid] = $2 }
		END { emit(root) }
	' /proc/[0-9]*/status 2>/dev/null
}

_z2_run_hooks_worker() {
	# Scripts start independent operations, not nested controller calls.
	unset Z2_LOCK_OWNER Z2_TESTER_INTERNAL Z2_PREPARED
	# Hooks may invoke the CLI independently. Do not let them inherit
	# the transaction owner's lock bypass.
	unset Z2_LOCK_OWNER Z2_TESTER_INTERNAL Z2_PREPARED
	_zh_w_payload="$1"
	_zh_w_dir="$2"
	_zh_w_timeout="$3"
	_zh_w_event="$4"
	_zh_w_health="$5"
	_zh_w_strategy="$6"
	_zh_w_prev="$7"
	_zh_w_reason="$8"
	_zh_w_ts="$9"
	shift 9
	_zh_w_issues="$1"

	Z2_EVENT="$_zh_w_event"
	Z2_HEALTH="$_zh_w_health"
	Z2_STRATEGY="$_zh_w_strategy"
	Z2_PREV_STRATEGY="$_zh_w_prev"
	Z2_REASON="$_zh_w_reason"
	Z2_TIMESTAMP="$_zh_w_ts"
	Z2_ISSUES="$_zh_w_issues"
	export Z2_EVENT Z2_HEALTH Z2_STRATEGY Z2_PREV_STRATEGY Z2_REASON Z2_TIMESTAMP Z2_ISSUES

	_z2_hooks_scan "$_zh_w_dir" | while IFS= read -r _zh_hook; do
		[ -n "$_zh_hook" ] || continue
		[ -f "$_zh_hook" ] && [ -x "$_zh_hook" ] || continue

		if command -v setsid >/dev/null 2>&1; then
			_zh_isolated=1
			setsid "$_zh_hook" < "$_zh_w_payload" >/dev/null 2>&1 &
		else
			_zh_isolated=0
			"$_zh_hook" < "$_zh_w_payload" >/dev/null 2>&1 &
		fi
		_zh_hpid=$!
		(
			_zh_spid=""
			trap '[ -n "$_zh_spid" ] && kill "$_zh_spid" 2>/dev/null || true; exit 0' TERM
			sleep "$_zh_w_timeout" &
			_zh_spid=$!
			wait "$_zh_spid" 2>/dev/null || true
			# Once timeout has fired the worker must finish escalation,
			# even if the group leader exits on TERM before its children.
			trap '' TERM
			if [ "$_zh_isolated" -eq 1 ]; then
				set -- "-$_zh_hpid"
			else
				set -- $(_z2_hook_tree "$_zh_hpid")
				[ "$#" -gt 0 ] || set -- "$_zh_hpid"
			fi
			kill -TERM "$@" 2>/dev/null || true
			sleep 1
			kill -KILL "$@" 2>/dev/null || true
		) >/dev/null 2>&1 &
		_zh_wpid=$!
		wait "$_zh_hpid" 2>/dev/null || true
		kill -TERM "$_zh_wpid" 2>/dev/null || true
		wait "$_zh_wpid" 2>/dev/null || true
	done

	rm -f "$_zh_w_payload"
}

z2_hooks_list() {
	_zh_json=0
	if [ "${1:-}" = "--json" ]; then
		_zh_json=1
	fi

	_zh_en_raw="$(z2_uci_get hooks enabled 1)"
	if [ "$_zh_en_raw" = "1" ]; then
		_zh_en_bool="true"
	else
		_zh_en_bool="false"
	fi

	_zh_ubus_raw="$(z2_uci_get hooks ubus_events 1)"
	if [ "$_zh_ubus_raw" = "1" ]; then
		_zh_ubus_bool="true"
	else
		_zh_ubus_bool="false"
	fi

	_zh_dir="$Z2_ETC_DIR/hooks.d"
	_zh_items=""
	_zh_count=0
	_zh_human=""

	if [ -d "$_zh_dir" ]; then
		_zh_list_tmp="$Z2_RUN_DIR/hooks_list.$$.tmp"
		mkdir -p "$Z2_RUN_DIR" >/dev/null 2>&1 || true
		_z2_hooks_scan "$_zh_dir" > "$_zh_list_tmp" 2>/dev/null || : > "$_zh_list_tmp"
		while IFS= read -r _zh_f; do
			[ -n "$_zh_f" ] || continue
			[ -f "$_zh_f" ] || continue
			_zh_name="${_zh_f##*/}"
			if [ -x "$_zh_f" ]; then
				_zh_exec="true"
				_zh_mark="x"
			else
				_zh_exec="false"
				_zh_mark=" "
			fi
			_zh_size="$(wc -c < "$_zh_f" 2>/dev/null | awk '{ print $1; exit }' || echo 0)"
			z2_is_uint "$_zh_size" || _zh_size=0

			_zh_jname="$(z2_json_escape "$_zh_name")"
			_zh_jpath="$(z2_json_escape "$_zh_f")"
			_zh_entry="{\"name\":\"${_zh_jname}\",\"path\":\"${_zh_jpath}\",\"executable\":${_zh_exec},\"size\":${_zh_size}}"
			if [ -n "$_zh_items" ]; then
				_zh_items="${_zh_items},${_zh_entry}"
			else
				_zh_items="$_zh_entry"
			fi
			_zh_line="  [${_zh_mark}] ${_zh_name} (${_zh_size} bytes)"
			if [ -n "$_zh_human" ]; then
				_zh_human="${_zh_human}
${_zh_line}"
			else
				_zh_human="$_zh_line"
			fi
			_zh_count=$((_zh_count + 1))
		done < "$_zh_list_tmp"
		rm -f "$_zh_list_tmp"
	fi

	if [ "$_zh_json" -eq 1 ]; then
		_zh_jdir="$(z2_json_escape "$_zh_dir")"
		printf '{"enabled":%s,"ubus_events":%s,"hooks_dir":"%s","hooks":[%s]}\n' \
			"$_zh_en_bool" "$_zh_ubus_bool" "$_zh_jdir" "$_zh_items"
		return 0
	fi

	if [ "$_zh_count" -eq 0 ]; then
		printf 'No hooks found in %s\n' "$_zh_dir"
		return 0
	fi

	printf 'hooks: enabled=%s ubus_events=%s dir=%s\n' "$_zh_en_bool" "$_zh_ubus_bool" "$_zh_dir"
	printf '%s\n' "$_zh_human"
}

z2_emit_event() {
	_zh_event="${1:-unknown}"
	_zh_reason="${2:-}"
	_zh_prev="${3:-}"

	z2_record_event "$_zh_event" "$_zh_reason"

	if command -v z2_status_json >/dev/null 2>&1; then
		z2_status_json >/dev/null 2>&1 || true
	fi

	_zh_ts="$(date +%s 2>/dev/null || echo 0)"
	z2_is_uint "$_zh_ts" || _zh_ts=0

	_zh_health="unknown"
	_zh_strat_id=""
	_zh_strat_mode=""
	_zh_issues_csv=""
	_zh_issues_json="[]"
	_zh_status_file="$Z2_RUN_DIR/status.json"

	if [ -r "$_zh_status_file" ]; then
		_zh_parsed="$(_z2_hooks_status_extract "$_zh_status_file" || true)"
		if [ -n "$_zh_parsed" ]; then
			_zh_health="$(printf '%s\n' "$_zh_parsed" | awk 'index($0, "HEALTH=") == 1 { print substr($0, 8); exit }')"
			_zh_strat_id="$(printf '%s\n' "$_zh_parsed" | awk 'index($0, "STRATEGY_ID=") == 1 { print substr($0, 13); exit }')"
			_zh_strat_mode="$(printf '%s\n' "$_zh_parsed" | awk 'index($0, "STRATEGY_MODE=") == 1 { print substr($0, 15); exit }')"
			_zh_issues_csv="$(printf '%s\n' "$_zh_parsed" | awk 'index($0, "ISSUES_CSV=") == 1 { print substr($0, 12); exit }')"
			_zh_issues_json="$(printf '%s\n' "$_zh_parsed" | awk 'index($0, "ISSUES_JSON=") == 1 { print substr($0, 13); exit }')"
		fi
	fi

	[ -n "$_zh_health" ] || _zh_health="unknown"
	[ -n "$_zh_issues_json" ] || _zh_issues_json="[]"

	if [ -n "$_zh_strat_id" ]; then
		_zh_strategy="$_zh_strat_id"
	elif [ -n "$_zh_strat_mode" ]; then
		_zh_strategy="$_zh_strat_mode"
	else
		_zh_strategy="$(z2_uci_get main preset "")"
	fi

	mkdir -p "$Z2_RUN_DIR" || return 1
	_Z2_HOOK_SEQ=$(( ${_Z2_HOOK_SEQ:-0} + 1 ))
	_zh_payload="$Z2_RUN_DIR/event.$$.${_Z2_HOOK_SEQ}.json"
	if command -v mktemp >/dev/null 2>&1; then
		_zh_mk="$(mktemp "$Z2_RUN_DIR/event.XXXXXX" 2>/dev/null || true)"
		if [ -n "$_zh_mk" ]; then
			_zh_payload="${_zh_mk}.json"
			rm -f "$_zh_mk"
		fi
	fi
	_zh_payload_tmp="${_zh_payload}.tmp"

	_zh_jevent="$(z2_json_escape "$_zh_event")"
	_zh_jreason="$(z2_json_escape "$_zh_reason")"
	_zh_jhealth="$(z2_json_escape "$_zh_health")"
	_zh_jstrategy="$(z2_json_escape "$_zh_strategy")"
	_zh_jprev="$(z2_json_escape "$_zh_prev")"

	{
		printf '{"schema":1,"event":"%s","timestamp":%s,"reason":"%s","health":"%s","strategy":"%s","prev_strategy":"%s","issues":%s,"status":' \
			"$_zh_jevent" "$_zh_ts" "$_zh_jreason" "$_zh_jhealth" "$_zh_jstrategy" "$_zh_jprev" "$_zh_issues_json"
		if [ -r "$_zh_status_file" ] && [ -s "$_zh_status_file" ]; then
			_zh_first="$(awk 'NF { sub(/^[ \t]+/, ""); print substr($0, 1, 1); exit }' "$_zh_status_file" 2>/dev/null || true)"
			if [ "$_zh_first" = "{" ]; then
				cat "$_zh_status_file"
			else
				printf 'null'
			fi
		else
			printf 'null'
		fi
		printf '}\n'
	} > "$_zh_payload_tmp" && mv -f "$_zh_payload_tmp" "$_zh_payload" || {
		rm -f "$_zh_payload_tmp"
		return 1
	}

	_zh_ubus_en="$(z2_uci_get hooks ubus_events 1)"
	if [ "$_zh_ubus_en" = "1" ] && command -v "$Z2_UBUS_BIN" >/dev/null 2>&1; then
		"$Z2_UBUS_BIN" send zapret2.event "$(cat "$_zh_payload")" >/dev/null 2>&1 || true
	fi

	# Zero-overhead fast path when hooks are disabled or no executable *.sh exists
	_zh_en="$(z2_uci_get hooks enabled 1)"
	if [ "$_zh_en" != "1" ]; then
		rm -f "$_zh_payload"
		return 0
	fi

	_zh_dir="$Z2_ETC_DIR/hooks.d"
	_zh_has_exec=0
	if [ -d "$_zh_dir" ]; then
		for _zh_f in "$_zh_dir"/*.sh; do
			if [ -f "$_zh_f" ] && [ -x "$_zh_f" ]; then
				_zh_has_exec=1
				break
			fi
		done
	fi
	if [ "$_zh_has_exec" -eq 0 ]; then
		rm -f "$_zh_payload"
		return 0
	fi

	_zh_timeout="$Z2_HOOK_TIMEOUT"
	if ! z2_is_uint "$_zh_timeout" || [ "$_zh_timeout" -le 0 ]; then
		_zh_timeout=15
	fi

	if [ "${Z2_HOOKS_SYNC:-0}" = "1" ]; then
		(
			_z2_run_hooks_worker \
				"$_zh_payload" "$_zh_dir" "$_zh_timeout" \
				"$_zh_event" "$_zh_health" "$_zh_strategy" \
				"$_zh_prev" "$_zh_reason" "$_zh_ts" "$_zh_issues_csv"
		)
	else
		(
			_z2_run_hooks_worker \
				"$_zh_payload" "$_zh_dir" "$_zh_timeout" \
				"$_zh_event" "$_zh_health" "$_zh_strategy" \
				"$_zh_prev" "$_zh_reason" "$_zh_ts" "$_zh_issues_csv"
		) </dev/null >/dev/null 2>&1 &
	fi
	return 0
}

z2_hook_test() {
	_zh_t_json=0
	_zh_t_reason=""
	while [ "$#" -gt 0 ]; do
		case "$1" in
			--json) _zh_t_json=1 ;;
			*)
				if [ -z "$_zh_t_reason" ]; then
					_zh_t_reason="$1"
				else
					_zh_t_reason="${_zh_t_reason} $1"
				fi
				;;
		esac
		shift
	done
	[ -n "$_zh_t_reason" ] || _zh_t_reason="manual_test"

	_zh_t_en="$(z2_uci_get hooks enabled 1)"
	_zh_t_count=0
	if [ "$_zh_t_en" = "1" ] && [ -d "$Z2_ETC_DIR/hooks.d" ]; then
		for _zh_t_f in "$Z2_ETC_DIR/hooks.d"/*.sh; do
			if [ -f "$_zh_t_f" ] && [ -x "$_zh_t_f" ]; then
				_zh_t_count=$((_zh_t_count + 1))
			fi
		done
	fi

	_zh_t_ubus_en="$(z2_uci_get hooks ubus_events 1)"
	if [ "$_zh_t_ubus_en" = "1" ] && command -v "$Z2_UBUS_BIN" >/dev/null 2>&1; then
		_zh_t_ubus_sent="true"
	else
		_zh_t_ubus_sent="false"
	fi

	z2_emit_event test "$_zh_t_reason"

	if [ "$_zh_t_json" -eq 1 ]; then
		_zh_t_jreason="$(z2_json_escape "$_zh_t_reason")"
		printf '{"ok":true,"event":"test","reason":"%s","hooks_dispatched":%s,"ubus_sent":%s}\n' \
			"$_zh_t_jreason" "$_zh_t_count" "$_zh_t_ubus_sent"
		return 0
	fi

	printf 'test event emitted: reason=%s hooks_dispatched=%s ubus_sent=%s\n' \
		"$_zh_t_reason" "$_zh_t_count" "$_zh_t_ubus_sent"
}
