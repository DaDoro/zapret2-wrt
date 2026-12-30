# Runtime list normalization, CRUD, and domain routing check for zapret2-wrt (POSIX sh / BusyBox awk)

z2_clean_domain_stream() {
	awk '{
		s = $0
		gsub(/\r/, "", s)
		sub(/#.*$/, "", s)
		sub(/^[ \t]+/, "", s)
		sub(/[ \t]+$/, "", s)
		if (s == "") next

		exact = 0
		if (substr(s, 1, 1) == "^") {
			exact = 1
			s = substr(s, 2)
			sub(/^[ \t]+/, "", s)
		}

		s = tolower(s)
		if (s ~ /^(https?|ftp|wss?):\/\//) {
			sub(/^(https?|ftp|wss?):\/\//, "", s)
		}
		sub(/[\/?#].*$/, "", s)
		sub(/^[^@]*@/, "", s)
		sub(/:[0-9]+$/, "", s)
		sub(/^\.+/, "", s)
		sub(/\.+$/, "", s)
		if (!exact && substr(s, 1, 4) == "www.") {
			s = substr(s, 5)
		}

		if (s !~ /^[a-z0-9][a-z0-9.-]*[a-z0-9]$/) next
		if (index(s, ".") == 0) next
		if (index(s, "..") > 0) next
		if (index(s, "-.") > 0) next
		if (index(s, ".-") > 0) next

		out = (exact ? "^" s : s)
		if (!seen[out]++) print out
	}'
}

z2_clean_ip_stream() {
	awk '
	function valid_uint_max(tok, maxlen, maxval,    v) {
		if (tok == "" || length(tok) > maxlen) return 0
		if (tok !~ /^[0-9]+$/) return 0
		if (length(tok) > 1 && substr(tok, 1, 1) == "0") return 0
		v = tok + 0
		return (v >= 0 && v <= maxval)
	}
	function valid_ipv4(ip,    n, o, i) {
		n = split(ip, o, ".")
		if (n != 4) return 0
		for (i = 1; i <= 4; i++) {
			if (!valid_uint_max(o[i], 3, 255)) return 0
		}
		return 1
	}
	function valid_ipv6(ip,    pos) {
		if (ip !~ /^[0-9a-f:]+$/) return 0
		if (index(ip, ":") == 0) return 0
		if (index(ip, ":::") > 0) return 0
		pos = index(ip, "::")
		if (pos > 0 && index(substr(ip, pos + 2), "::") > 0) return 0
		return 1
	}
	{
		s = $0
		gsub(/\r/, "", s)
		sub(/#.*$/, "", s)
		sub(/^[ \t]+/, "", s)
		sub(/[ \t]+$/, "", s)
		if (s == "") next

		s = tolower(s)
		slash = index(s, "/")
		if (slash > 0) {
			if (index(substr(s, slash + 1), "/") > 0) next
			addr = substr(s, 1, slash - 1)
			pfx = substr(s, slash + 1)
		} else {
			addr = s
			pfx = ""
		}

		if (addr ~ /^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$/) {
			if (!valid_ipv4(addr)) next
			if (pfx != "" && !valid_uint_max(pfx, 2, 32)) next
		} else if (index(addr, ":") > 0) {
			if (!valid_ipv6(addr)) next
			if (pfx != "" && !valid_uint_max(pfx, 3, 128)) next
		} else {
			next
		}

		if (!seen[s]++) print s
	}'
}

_z2_clean_stream_by_mode() {
	if [ "${1:-domain}" = "ip" ]; then
		z2_clean_ip_stream
	else
		z2_clean_domain_stream
	fi
}

_z2_clean_dedup_files() {
	_zl_mode="$1"
	_zl_out="$2"
	shift 2

	# Do not hide a read failure behind the exit status of the cleaner.
	_zl_raw="$_zl_out.raw.$$"
	: > "$_zl_raw" || return 1
	for _zl_f in "$@"; do
		[ -n "$_zl_f" ] && [ -e "$_zl_f" ] || continue
		if ! { cat "$_zl_f" && printf '\n'; } >> "$_zl_raw"; then
			rm -f "$_zl_raw"
			return 1
		fi
	done
	_z2_clean_stream_by_mode "$_zl_mode" < "$_zl_raw" > "$_zl_out"
	_zl_rc=$?
	rm -f "$_zl_raw"
	return "$_zl_rc"
}

_z2_resolve_list_name() {
	case "${1:-}" in
		general|list-general|list-general.txt)
			_ZL_CANON="general"
			_ZL_SYS="list-general.txt"
			_ZL_USER="list-general-user.txt"
			_ZL_RUNTIME="list-general.txt"
			_ZL_MODE="domain"
			return 0
			;;
		google|list-google|list-google.txt)
			_ZL_CANON="google"
			_ZL_SYS="list-google.txt"
			_ZL_USER="list-google-user.txt"
			_ZL_RUNTIME="list-google.txt"
			_ZL_MODE="domain"
			return 0
			;;
		exclude|list-exclude|list-exclude.txt)
			_ZL_CANON="exclude"
			_ZL_SYS="list-exclude.txt"
			_ZL_USER="list-exclude-user.txt"
			_ZL_RUNTIME="list-exclude.txt"
			_ZL_MODE="domain"
			return 0
			;;
		ipset-all|ipset-all.txt)
			_ZL_CANON="ipset-all"
			_ZL_SYS="ipset-all.txt"
			_ZL_USER="ipset-all-user.txt"
			_ZL_RUNTIME="ipset-all.txt"
			_ZL_MODE="ip"
			return 0
			;;
		ipset-exclude|ipset-exclude.txt)
			_ZL_CANON="ipset-exclude"
			_ZL_SYS="ipset-exclude.txt"
			_ZL_USER="ipset-exclude-user.txt"
			_ZL_RUNTIME="ipset-exclude.txt"
			_ZL_MODE="ip"
			return 0
			;;
		autohostlist|autohostlist.txt)
			_ZL_CANON="autohostlist"
			_ZL_SYS=""
			_ZL_USER="autohostlist.txt"
			_ZL_RUNTIME="autohostlist.txt"
			_ZL_MODE="domain"
			return 0
			;;
		*)
			_ZL_CANON=""
			_ZL_SYS=""
			_ZL_USER=""
			_ZL_RUNTIME=""
			_ZL_MODE=""
			return 1
			;;
	esac
}

_z2_ensure_autohostlist_owner() {
	_zl_ao_path="$1"
	[ -f "$_zl_ao_path" ] || return 0
	if [ "$(id -u 2>/dev/null || echo 1)" -eq 0 ] && [ -n "${Z2_UID:-}" ]; then
		_zl_ao_uid="${Z2_UID%%:*}"
		_zl_ao_gid=""
		case "$Z2_UID" in
			*:*)
				_zl_ao_gid="${Z2_UID#*:}"
				_zl_ao_gid="${_zl_ao_gid%%,*}"
				;;
		esac
		if [ -n "$_zl_ao_gid" ]; then
			chown "${_zl_ao_uid}:${_zl_ao_gid}" "$_zl_ao_path" 2>/dev/null || true
		else
			chown "$_zl_ao_uid" "$_zl_ao_path" 2>/dev/null || true
		fi
		chmod 0644 "$_zl_ao_path" 2>/dev/null || true
	fi
}

z2_prepare_lists() {
	_zl_out_dir="${1:-$Z2_RUN_DIR/lists}"
	mkdir -p "$_zl_out_dir" || return 1

	_zl_tmp_dir="$_zl_out_dir/.tmp.$$"
	mkdir -p "$_zl_tmp_dir" || return 1

	_zl_sys_general="$(z2_find_system_list list-general.txt)"
	_zl_sys_google="$(z2_find_system_list list-google.txt)"
	_zl_sys_exclude="$(z2_find_system_list list-exclude.txt)"
	_zl_sys_ipset_all="$(z2_find_system_list ipset-all.txt)"
	_zl_sys_ipset_exclude="$(z2_find_system_list ipset-exclude.txt)"

	_zl_user_general="$Z2_ETC_DIR/lists/list-general-user.txt"
	_zl_user_google="$Z2_ETC_DIR/lists/list-google-user.txt"
	_zl_user_exclude="$Z2_ETC_DIR/lists/list-exclude-user.txt"
	_zl_user_ipset_all="$Z2_ETC_DIR/lists/ipset-all-user.txt"
	_zl_user_ipset_exclude="$Z2_ETC_DIR/lists/ipset-exclude-user.txt"

	_z2_clean_dedup_files domain "$_zl_out_dir/list-general.txt" "$_zl_sys_general" "$_zl_user_general" || { rm -rf "$_zl_tmp_dir"; return 1; }
	_z2_clean_dedup_files domain "$_zl_out_dir/list-google.txt" "$_zl_sys_google" "$_zl_user_google" || { rm -rf "$_zl_tmp_dir"; return 1; }
	_z2_clean_dedup_files ip "$_zl_out_dir/ipset-all.txt" "$_zl_sys_ipset_all" "$_zl_user_ipset_all" || { rm -rf "$_zl_tmp_dir"; return 1; }
	_z2_clean_dedup_files ip "$_zl_out_dir/ipset-exclude.txt" "$_zl_sys_ipset_exclude" "$_zl_user_ipset_exclude" || { rm -rf "$_zl_tmp_dir"; return 1; }

	# Priority merge for list-exclude.txt:
	# (sys_exclude - (user_general U user_google)) U user_exclude
	_zl_user_inc="$_zl_tmp_dir/user_inc.txt"
	_zl_user_exc="$_zl_tmp_dir/user_exc.txt"
	_zl_sys_exc="$_zl_tmp_dir/sys_exc.txt"
	_zl_filtered_sys="$_zl_tmp_dir/filtered_sys.txt"

	_z2_clean_dedup_files domain "$_zl_user_inc" "$_zl_user_general" "$_zl_user_google" || { rm -rf "$_zl_tmp_dir"; return 1; }
	_z2_clean_dedup_files domain "$_zl_user_exc" "$_zl_user_exclude" || { rm -rf "$_zl_tmp_dir"; return 1; }
	_z2_clean_dedup_files domain "$_zl_sys_exc" "$_zl_sys_exclude" || { rm -rf "$_zl_tmp_dir"; return 1; }

	if [ -s "$_zl_user_inc" ] && [ -s "$_zl_sys_exc" ]; then
		awk '
			FILENAME == ARGV[1] { excl[$0] = 1; next }
			{ if (!($0 in excl) && !seen[$0]++) print $0 }
		' "$_zl_user_inc" "$_zl_sys_exc" > "$_zl_filtered_sys" || { rm -rf "$_zl_tmp_dir"; return 1; }
	elif [ -s "$_zl_sys_exc" ]; then
		cp "$_zl_sys_exc" "$_zl_filtered_sys" || { rm -rf "$_zl_tmp_dir"; return 1; }
	else
		: > "$_zl_filtered_sys"
	fi

	_z2_clean_dedup_files domain "$_zl_out_dir/list-exclude.txt" "$_zl_filtered_sys" "$_zl_user_exc" || { rm -rf "$_zl_tmp_dir"; return 1; }

	rm -rf "$_zl_tmp_dir"

	if [ "$(id -u 2>/dev/null || echo 1)" -eq 0 ]; then
		chmod 0711 "$_zl_out_dir" && chmod 0644 "$_zl_out_dir/"*.txt || return 1
	fi

	_zl_autohost="$(z2_uci_get main autohostlist 0)"
	if [ "$_zl_autohost" = "1" ] && [ "${Z2_STAGING:-0}" != 1 ]; then
		mkdir -p "$Z2_ETC_DIR/lists" || return 1
		: >> "$Z2_ETC_DIR/lists/autohostlist.txt" || return 1
		_z2_ensure_autohostlist_owner "$Z2_ETC_DIR/lists/autohostlist.txt"
	fi

	return 0
}

z2_list_clean() {
	_zl_target="${1:-}"
	if [ -z "$_zl_target" ] || [ "$_zl_target" = "-" ]; then
		z2_clean_domain_stream
		return $?
	fi
	if [ ! -r "$_zl_target" ]; then
		printf 'lists.sh: file not readable: %s\n' "$_zl_target" >&2
		return 1
	fi
	_zl_base="${_zl_target##*/}"
	case "$_zl_base" in
		*ipset*) _zl_mode="ip" ;;
		*) _zl_mode="domain" ;;
	esac
	_zl_tmp="${_zl_target}.tmp.$$"
	if ! _z2_clean_stream_by_mode "$_zl_mode" < "$_zl_target" > "$_zl_tmp"; then
		rm -f "$_zl_tmp"
		return 1
	fi
	mv -f "$_zl_tmp" "$_zl_target" || { rm -f "$_zl_tmp"; return 1; }
	[ "$_zl_base" = "autohostlist.txt" ] && _z2_ensure_autohostlist_owner "$_zl_target"
	return 0
}

z2_list_add() {
	_zl_name="${1:-}"
	if ! _z2_resolve_list_name "$_zl_name"; then
		printf 'lists.sh: unknown list name: %s\n' "$_zl_name" >&2
		return 1
	fi
	shift
	if [ "$#" -eq 0 ]; then
		printf 'lists.sh: no entries provided\n' >&2
		return 1
	fi

	_zl_lists_dir="$Z2_ETC_DIR/lists"
	_zl_ufile="$_zl_lists_dir/$_ZL_USER"
	_zl_cand_file="$_zl_lists_dir/.add_cand.$$"
	_zl_exist_file="$_zl_lists_dir/.add_exist.$$"
	_zl_new_file="$_zl_lists_dir/.add_new.$$"
	_zl_tmp_file="${_zl_ufile}.tmp.$$"

	mkdir -p "$_zl_lists_dir" || return 1

	printf '%s\n' "$@" | _z2_clean_stream_by_mode "$_ZL_MODE" > "$_zl_cand_file" || {
		rm -f "$_zl_cand_file"
		return 1
	}

	if [ ! -s "$_zl_cand_file" ]; then
		rm -f "$_zl_cand_file"
		printf 'lists.sh: no valid %s entries provided\n' "$_ZL_MODE" >&2
		return 1
	fi

	if [ -r "$_zl_ufile" ]; then
		_z2_clean_stream_by_mode "$_ZL_MODE" < "$_zl_ufile" > "$_zl_exist_file" || {
			rm -f "$_zl_cand_file" "$_zl_exist_file"
			return 1
		}
	else
		: > "$_zl_exist_file"
	fi

	if [ -s "$_zl_exist_file" ]; then
		awk '
			FILENAME == ARGV[1] { have[$0] = 1; next }
			{ if (!($0 in have) && !seen[$0]++) print $0 }
		' "$_zl_exist_file" "$_zl_cand_file" > "$_zl_new_file" || {
			rm -f "$_zl_cand_file" "$_zl_exist_file" "$_zl_new_file"
			return 1
		}
	else
		cp "$_zl_cand_file" "$_zl_new_file" || {
			rm -f "$_zl_cand_file" "$_zl_exist_file" "$_zl_new_file"
			return 1
		}
	fi

	_zl_added="$(awk 'END { print NR + 0 }' "$_zl_new_file")"
	z2_is_uint "$_zl_added" || _zl_added=0

	if [ "$_zl_added" -gt 0 ]; then
		{
			if [ -r "$_zl_ufile" ] && [ -s "$_zl_ufile" ]; then
				cat "$_zl_ufile"
				# Ensure newline boundary before appending
				_zl_last_nl="$(awk '{ last = $0 } END { print (NR > 0 ? 1 : 0) }' "$_zl_ufile")"
				if [ "$_zl_last_nl" = "1" ]; then
					_zl_has_eol="$(tail -c 1 "$_zl_ufile" 2>/dev/null | wc -l | awk '{ print $1 + 0 }')"
					[ "$_zl_has_eol" -eq 0 ] && printf '\n'
				fi
			fi
			cat "$_zl_new_file"
		} > "$_zl_tmp_file" || {
			rm -f "$_zl_cand_file" "$_zl_exist_file" "$_zl_new_file" "$_zl_tmp_file"
			return 1
		}
		mv -f "$_zl_tmp_file" "$_zl_ufile" || {
			rm -f "$_zl_cand_file" "$_zl_exist_file" "$_zl_new_file" "$_zl_tmp_file"
			return 1
		}
	elif [ ! -f "$_zl_ufile" ]; then
		: > "$_zl_ufile"
	fi

	[ "$_ZL_CANON" = "autohostlist" ] && _z2_ensure_autohostlist_owner "$_zl_ufile"

	rm -f "$_zl_cand_file" "$_zl_exist_file" "$_zl_new_file"
	printf '%s\n' "$_zl_added"
	return 0
}

z2_list_remove() {
	_zl_name="${1:-}"
	if ! _z2_resolve_list_name "$_zl_name"; then
		printf 'lists.sh: unknown list name: %s\n' "$_zl_name" >&2
		return 1
	fi
	shift
	if [ "$#" -eq 0 ]; then
		printf 'lists.sh: no entries provided\n' >&2
		return 1
	fi

	_zl_lists_dir="$Z2_ETC_DIR/lists"
	_zl_ufile="$_zl_lists_dir/$_ZL_USER"
	if [ ! -r "$_zl_ufile" ]; then
		printf '0\n'
		return 0
	fi

	_zl_rm_file="$_zl_lists_dir/.rm_cand.$$"
	_zl_tmp_file="${_zl_ufile}.tmp.$$"
	_zl_cnt_file="$_zl_lists_dir/.rm_cnt.$$"

	printf '%s\n' "$@" | _z2_clean_stream_by_mode "$_ZL_MODE" > "$_zl_rm_file" || {
		rm -f "$_zl_rm_file"
		return 1
	}

	if [ ! -s "$_zl_rm_file" ]; then
		rm -f "$_zl_rm_file"
		printf '0\n'
		return 0
	fi

	Z2_RM_MODE="$_ZL_MODE" Z2_RM_CNT="$_zl_cnt_file" awk '
	function norm_domain(raw,    s, exact) {
		s = raw
		gsub(/\r/, "", s)
		sub(/#.*$/, "", s)
		sub(/^[ \t]+/, "", s)
		sub(/[ \t]+$/, "", s)
		if (s == "") return ""
		exact = 0
		if (substr(s, 1, 1) == "^") {
			exact = 1
			s = substr(s, 2)
			sub(/^[ \t]+/, "", s)
		}
		s = tolower(s)
		if (s ~ /^(https?|ftp|wss?):\/\//) {
			sub(/^(https?|ftp|wss?):\/\//, "", s)
		}
		sub(/[\/?#].*$/, "", s)
		sub(/^[^@]*@/, "", s)
		sub(/:[0-9]+$/, "", s)
		sub(/^\.+/, "", s)
		sub(/\.+$/, "", s)
		if (!exact && substr(s, 1, 4) == "www.") {
			s = substr(s, 5)
		}
		if (s !~ /^[a-z0-9][a-z0-9.-]*[a-z0-9]$/) return ""
		if (index(s, ".") == 0 || index(s, "..") > 0 || index(s, "-.") > 0 || index(s, ".-") > 0) return ""
		return (exact ? "^" s : s)
	}
	function norm_ip(raw,    s) {
		s = raw
		gsub(/\r/, "", s)
		sub(/#.*$/, "", s)
		sub(/^[ \t]+/, "", s)
		sub(/[ \t]+$/, "", s)
		if (s == "") return ""
		return tolower(s)
	}
	BEGIN {
		mode = ENVIRON["Z2_RM_MODE"]
		cnt_out = ENVIRON["Z2_RM_CNT"]
		removed = 0
	}
	FILENAME == ARGV[1] {
		rm_set[$0] = 1
		next
	}
	{
		raw = $0
		sub(/\r$/, "", raw)
		norm = (mode == "ip" ? norm_ip(raw) : norm_domain(raw))
		if (norm != "" && (norm in rm_set)) {
			removed++
			next
		}
		print raw
	}
	END {
		print removed > cnt_out
		close(cnt_out)
	}' "$_zl_rm_file" "$_zl_ufile" > "$_zl_tmp_file" || {
		rm -f "$_zl_rm_file" "$_zl_tmp_file" "$_zl_cnt_file"
		return 1
	}

	_zl_removed="$(awk 'NR == 1 { print $1 + 0; exit }' "$_zl_cnt_file" 2>/dev/null || echo 0)"
	z2_is_uint "$_zl_removed" || _zl_removed=0
	rm -f "$_zl_rm_file" "$_zl_cnt_file"

	if [ "$_zl_removed" -gt 0 ]; then
		mv -f "$_zl_tmp_file" "$_zl_ufile" || { rm -f "$_zl_tmp_file"; return 1; }
		[ "$_ZL_CANON" = "autohostlist" ] && _z2_ensure_autohostlist_owner "$_zl_ufile"
	else
		rm -f "$_zl_tmp_file"
	fi

	printf '%s\n' "$_zl_removed"
	return 0
}

z2_list_show() {
	_zl_name=""
	_zl_layer="user"
	for _zl_arg in "$@"; do
		case "$_zl_arg" in
			--system) _zl_layer="system" ;;
			--runtime) _zl_layer="runtime" ;;
			-*)
				printf 'lists.sh: unknown option: %s\n' "$_zl_arg" >&2
				return 1
				;;
			*)
				_zl_name="$_zl_arg"
				;;
		esac
	done

	if ! _z2_resolve_list_name "$_zl_name"; then
		printf 'lists.sh: unknown list name: %s\n' "$_zl_name" >&2
		return 1
	fi

	_zl_path=""
	case "$_zl_layer" in
		system)
			[ -n "$_ZL_SYS" ] && _zl_path="$(z2_find_system_list "$_ZL_SYS")"
			;;
		runtime)
			if [ "$_ZL_CANON" = "autohostlist" ] && [ ! -r "$Z2_RUN_DIR/lists/$_ZL_RUNTIME" ]; then
				_zl_path="$Z2_ETC_DIR/lists/$_ZL_USER"
			else
				_zl_path="$Z2_RUN_DIR/lists/$_ZL_RUNTIME"
			fi
			;;
		user)
			_zl_path="$Z2_ETC_DIR/lists/$_ZL_USER"
			;;
	esac

	if [ -n "$_zl_path" ] && [ -r "$_zl_path" ]; then
		cat "$_zl_path"
	fi
	return 0
}

_z2_count_list_file() {
	_zl_cf_mode="$1"
	_zl_cf_path="$2"
	if [ -z "$_zl_cf_path" ] || [ ! -r "$_zl_cf_path" ]; then
		printf '0\n'
		return 0
	fi
	_z2_clean_stream_by_mode "$_zl_cf_mode" < "$_zl_cf_path" | awk 'END { print NR + 0 }'
}

z2_list_stats() {
	_zl_json=0
	if [ "${1:-}" = "--json" ]; then
		_zl_json=1
	fi

	if [ "$_zl_json" -eq 1 ]; then
		printf '{"lists":['
	else
		printf '%-14s %8s %8s %8s\n' "LIST" "SYSTEM" "USER" "RUNTIME"
	fi

	_zl_first=1
	for _zl_item in general google exclude ipset-all ipset-exclude autohostlist; do
		_z2_resolve_list_name "$_zl_item" || continue
		_zl_sys_path=""
		[ -n "$_ZL_SYS" ] && _zl_sys_path="$(z2_find_system_list "$_ZL_SYS")"
		_zl_user_path="$Z2_ETC_DIR/lists/$_ZL_USER"
		if [ "$_ZL_CANON" = "autohostlist" ] && [ ! -r "$Z2_RUN_DIR/lists/$_ZL_RUNTIME" ]; then
			_zl_rt_path="$Z2_ETC_DIR/lists/$_ZL_USER"
		else
			_zl_rt_path="$Z2_RUN_DIR/lists/$_ZL_RUNTIME"
		fi

		_zl_c_sys="$(_z2_count_list_file "$_ZL_MODE" "$_zl_sys_path")"
		_zl_c_user="$(_z2_count_list_file "$_ZL_MODE" "$_zl_user_path")"
		_zl_c_rt="$(_z2_count_list_file "$_ZL_MODE" "$_zl_rt_path")"

		if [ "$_zl_json" -eq 1 ]; then
			[ "$_zl_first" -eq 0 ] && printf ','
			_zl_first=0
			_zl_j_name="$(z2_json_escape "$_ZL_CANON")"
			_zl_j_file="$(z2_json_escape "$_ZL_RUNTIME")"
			_zl_j_mode="$(z2_json_escape "$_ZL_MODE")"
			printf '{"name":"%s","file":"%s","mode":"%s","system":%s,"user":%s,"runtime":%s}' \
				"$_zl_j_name" "$_zl_j_file" "$_zl_j_mode" "$_zl_c_sys" "$_zl_c_user" "$_zl_c_rt"
		else
			printf '%-14s %8s %8s %8s\n' "$_ZL_CANON" "$_zl_c_sys" "$_zl_c_user" "$_zl_c_rt"
		fi
	done

	if [ "$_zl_json" -eq 1 ]; then
		printf ']}\n'
	fi
	return 0
}

z2_check_domain() {
	_zl_input=""
	_zl_json=0
	for _zl_arg in "$@"; do
		case "$_zl_arg" in
			--json) _zl_json=1 ;;
			*)
				if [ -z "$_zl_input" ]; then
					_zl_input="$_zl_arg"
				fi
				;;
		esac
	done

	if [ -z "$_zl_input" ]; then
		printf 'lists.sh: domain or URL required\n' >&2
		return 1
	fi

	_zl_norm="$(printf '%s\n' "$_zl_input" | z2_clean_domain_stream)"
	_zl_norm="${_zl_norm#^}"
	if [ -z "$_zl_norm" ]; then
		printf 'lists.sh: invalid domain or URL: %s\n' "$_zl_input" >&2
		return 1
	fi

	_zl_args_file="$Z2_RUN_DIR/args.conf"
	_zl_tmp_args=""
	_zl_tmp_ports=""
	if [ ! -r "$_zl_args_file" ] && command -v z2_render >/dev/null 2>&1; then
		_zl_tmp_base="$Z2_RUN_DIR"
		if ! mkdir -p "$_zl_tmp_base" 2>/dev/null; then
			_zl_tmp_base="/tmp"
		fi
		_zl_tmp_args="${_zl_tmp_base}/.check_args.$$"
		_zl_tmp_ports="${_zl_tmp_base}/.check_ports.$$"
		if z2_render "$_zl_tmp_args" "$_zl_tmp_ports" >/dev/null 2>&1; then
			_zl_args_file="$_zl_tmp_args"
		else
			rm -f "$_zl_tmp_args" "$_zl_tmp_ports"
			_zl_tmp_args=""
			_zl_tmp_ports=""
		fi
	fi

	Z2_CD_INPUT="$_zl_input" \
	Z2_CD_NORM="$_zl_norm" \
	Z2_CD_JSON="$_zl_json" \
	Z2_CD_RUN_LISTS="$Z2_RUN_DIR/lists" \
	Z2_CD_USER_LISTS="$Z2_ETC_DIR/lists" \
	Z2_CD_ARGS="$_zl_args_file" \
	awk '
	function trim(s) {
		sub(/^[ \t]+/, "", s)
		sub(/[ \t]+$/, "", s)
		return s
	}
	function unquote(s) {
		s = trim(s)
		if (length(s) >= 2) {
			if ((substr(s, 1, 1) == "\"" && substr(s, length(s), 1) == "\"") ||
			    (substr(s, 1, 1) == "\047" && substr(s, length(s), 1) == "\047")) {
				return substr(s, 2, length(s) - 2)
			}
		}
		return s
	}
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
	function norm_entry(raw,    s, exact) {
		s = raw
		gsub(/\r/, "", s)
		sub(/#.*$/, "", s)
		s = trim(s)
		if (s == "") return ""
		exact = 0
		if (substr(s, 1, 1) == "^") {
			exact = 1
			s = substr(s, 2)
			sub(/^[ \t]+/, "", s)
		}
		s = tolower(s)
		if (s ~ /^(https?|ftp|wss?):\/\//) {
			sub(/^(https?|ftp|wss?):\/\//, "", s)
		}
		sub(/[\/?#].*$/, "", s)
		sub(/^[^@]*@/, "", s)
		sub(/:[0-9]+$/, "", s)
		sub(/^\.+/, "", s)
		sub(/\.+$/, "", s)
		if (!exact && substr(s, 1, 4) == "www.") {
			s = substr(s, 5)
		}
		if (s == "") return ""
		return (exact ? "^" s : s)
	}
	function build_suffixes(h,    cur, dot) {
		suf_cnt = 0
		cur = h
		while (cur != "" && index(cur, ".") > 0) {
			suf_cnt++
			sufs[suf_cnt] = cur
			dot = index(cur, ".")
			if (dot == 0) break
			cur = substr(cur, dot + 1)
		}
	}
	function match_file(path,    ln, ent, i, matched) {
		if (path == "") return ""
		if (path in file_match_cache) return file_match_cache[path]

		# Load entries from file once
		if (!(path in file_loaded)) {
			file_loaded[path] = 1
			while ((getline ln < path) > 0) {
				ent = norm_entry(ln)
				if (ent != "") {
					file_ent[path SUBSEP ent] = 1
				}
			}
			close(path)
		}

		matched = ""
		for (i = 1; i <= suf_cnt; i++) {
			if (i == 1 && ((path SUBSEP ("^" sufs[i])) in file_ent)) {
				matched = sufs[i]
				break
			}
			if ((path SUBSEP sufs[i]) in file_ent) {
				matched = sufs[i]
				break
			}
		}
		file_match_cache[path] = matched
		return matched
	}
	function match_domain_csv(csv,    n, i, ent, j, arr, set) {
		if (csv == "") return ""
		n = split(csv, arr, ",")
		for (i = 1; i <= n; i++) {
			ent = norm_entry(arr[i])
			if (ent != "") set[ent] = 1
		}
		for (j = 1; j <= suf_cnt; j++) {
			if (j == 1 && (("^" sufs[j]) in set)) return sufs[j]
			if (sufs[j] in set) return sufs[j]
		}
		return ""
	}
	function csv_append(base, add,    n, i, tok, arr) {
		if (add == "") return base
		n = split(add, arr, ",")
		for (i = 1; i <= n; i++) {
			tok = trim(arr[i])
			if (tok == "") continue
			if (index("," base ",", "," tok ",") == 0) {
				base = (base == "" ? tok : base "," tok)
			}
		}
		return base
	}
	function sep_append(base, add, sep) {
		if (add == "") return base
		return (base == "" ? add : base sep add)
	}
	function expand_template(tname,    imp, n, i, sub_t, exl, m, j, arr) {
		if (tname == "" || !(tname in tpl_exists)) return
		if (tname in tpl_visiting) return
		tpl_visiting[tname] = 1

		if (tpl_excl_lists[tname] != "") {
			m = split(tpl_excl_lists[tname], arr, "\034")
			for (j = 1; j <= m; j++) {
				if (arr[j] != "") eff_excl_lists = sep_append(eff_excl_lists, arr[j], "\034")
			}
		}
		if (tpl_excl_domains[tname] != "") {
			eff_excl_domains = csv_append(eff_excl_domains, tpl_excl_domains[tname])
		}
		if (tpl_inc_lists[tname] != "") {
			m = split(tpl_inc_lists[tname], arr, "\034")
			for (j = 1; j <= m; j++) {
				if (arr[j] != "") eff_inc_lists = sep_append(eff_inc_lists, arr[j], "\034")
			}
		}
		if (tpl_inc_domains[tname] != "") {
			eff_inc_domains = csv_append(eff_inc_domains, tpl_inc_domains[tname])
		}

		if (tpl_imports[tname] != "") {
			n = split(tpl_imports[tname], arr, "\034")
			for (i = 1; i <= n; i++) {
				sub_t = arr[i]
				if (sub_t != "") expand_template(sub_t)
			}
		}

		delete tpl_visiting[tname]
	}
	function finalize_block(b,    name, tname, i, ln, v) {
		if (blk_lcnt[b] == 0) return
		tname = ""
		for (i = 1; i <= blk_lcnt[b]; i++) {
			ln = blk_lines[b, i]
			if (substr(ln, 1, 11) == "--template=") {
				tname = unquote(substr(ln, 12))
			}
		}
		if (tname != "") {
			tpl_exists[tname] = 1
			for (i = 1; i <= blk_lcnt[b]; i++) {
				ln = blk_lines[b, i]
				if (substr(ln, 1, 9) == "--import=") {
					v = unquote(substr(ln, 10))
					if (v != "") tpl_imports[tname] = sep_append(tpl_imports[tname], v, "\034")
				} else if (substr(ln, 1, 19) == "--hostlist-exclude=") {
					v = unquote(substr(ln, 20))
					if (v != "") tpl_excl_lists[tname] = sep_append(tpl_excl_lists[tname], v, "\034")
				} else if (substr(ln, 1, 27) == "--hostlist-exclude-domains=") {
					v = unquote(substr(ln, 28))
					if (v != "") tpl_excl_domains[tname] = csv_append(tpl_excl_domains[tname], v)
				} else if (substr(ln, 1, 11) == "--hostlist=") {
					v = unquote(substr(ln, 12))
					if (v != "") tpl_inc_lists[tname] = sep_append(tpl_inc_lists[tname], v, "\034")
				} else if (substr(ln, 1, 16) == "--hostlist-auto=") {
					v = unquote(substr(ln, 17))
					if (v != "") tpl_inc_lists[tname] = sep_append(tpl_inc_lists[tname], v, "\034")
				} else if (substr(ln, 1, 19) == "--hostlist-domains=") {
					v = unquote(substr(ln, 20))
					if (v != "") tpl_inc_domains[tname] = csv_append(tpl_inc_domains[tname], v)
				}
			}
			blk_is_tpl[b] = 1
		} else {
			blk_is_tpl[b] = 0
		}
	}
	BEGIN {
		input = ENVIRON["Z2_CD_INPUT"]
		norm = ENVIRON["Z2_CD_NORM"]
		json = ENVIRON["Z2_CD_JSON"] + 0
		run_lists = ENVIRON["Z2_CD_RUN_LISTS"]
		user_lists = ENVIRON["Z2_CD_USER_LISTS"]
		args_file = ENVIRON["Z2_CD_ARGS"]

		build_suffixes(norm)

		# 1. Check standard lists
		l_cnt = 0
		excluded = 0
		excl_match = ""

		ln_names[1] = "list-general.txt"
		ln_rt[1] = run_lists "/list-general.txt"
		ln_usr[1] = user_lists "/list-general-user.txt"

		ln_names[2] = "list-google.txt"
		ln_rt[2] = run_lists "/list-google.txt"
		ln_usr[2] = user_lists "/list-google-user.txt"

		ln_names[3] = "list-exclude.txt"
		ln_rt[3] = run_lists "/list-exclude.txt"
		ln_usr[3] = user_lists "/list-exclude-user.txt"

		ln_names[4] = "autohostlist.txt"
		ln_rt[4] = user_lists "/autohostlist.txt"
		ln_usr[4] = user_lists "/autohostlist.txt"

		for (k = 1; k <= 4; k++) {
			m = match_file(ln_rt[k])
			if (m != "") {
				if (k == 4) {
					src = "user"
				} else {
					um = match_file(ln_usr[k])
					src = (um != "" ? "user" : "system")
				}
				l_cnt++
				ml_name[l_cnt] = ln_names[k]
				ml_match[l_cnt] = m
				ml_src[l_cnt] = src
				if (k == 3) {
					excluded = 1
					excl_match = m
				}
			}
		}

		# 2. Parse args.conf into blocks separated by --new
		b_cnt = 1
		blk_lcnt[1] = 0
		if (args_file != "") {
			while ((getline ln < args_file) > 0) {
				sub(/\r$/, "", ln)
				ln = trim(ln)
				if (ln == "" || substr(ln, 1, 1) == "#") continue
				if (ln == "--new") {
					b_cnt++
					blk_lcnt[b_cnt] = 0
					continue
				}
				blk_lcnt[b_cnt]++
				blk_lines[b_cnt, blk_lcnt[b_cnt]] = ln
			}
			close(args_file)
		}

		# Pass 1: collect templates
		for (b = 1; b <= b_cnt; b++) {
			finalize_block(b)
		}

		# Pass 2: evaluate non-template profiles
		p_cnt = 0
		for (b = 1; b <= b_cnt; b++) {
			if (blk_is_tpl[b] || blk_lcnt[b] == 0) continue

			pname = ""
			proto = ""
			ports_tcpudp = ""
			ports_l7 = ""
			is_profile = 0
			eff_inc_lists = ""
			eff_inc_domains = ""
			eff_excl_lists = ""
			eff_excl_domains = ""
			imp_list = ""

			for (i = 1; i <= blk_lcnt[b]; i++) {
				ln = blk_lines[b, i]
				if (substr(ln, 1, 7) == "--name=") {
					pname = unquote(substr(ln, 8))
					is_profile = 1
				} else if (substr(ln, 1, 13) == "--filter-tcp=") {
					proto = csv_append(proto, "tcp")
					ports_tcpudp = csv_append(ports_tcpudp, unquote(substr(ln, 14)))
					is_profile = 1
				} else if (substr(ln, 1, 13) == "--filter-udp=") {
					proto = csv_append(proto, "udp")
					ports_tcpudp = csv_append(ports_tcpudp, unquote(substr(ln, 14)))
					is_profile = 1
				} else if (substr(ln, 1, 12) == "--filter-l7=") {
					proto = csv_append(proto, "l7")
					ports_l7 = csv_append(ports_l7, unquote(substr(ln, 13)))
					is_profile = 1
				} else if (substr(ln, 1, 9) == "--import=") {
					v = unquote(substr(ln, 10))
					if (v != "") imp_list = sep_append(imp_list, v, "\034")
					is_profile = 1
				} else if (substr(ln, 1, 11) == "--hostlist=") {
					v = unquote(substr(ln, 12))
					if (v != "") eff_inc_lists = sep_append(eff_inc_lists, v, "\034")
					is_profile = 1
				} else if (substr(ln, 1, 16) == "--hostlist-auto=") {
					v = unquote(substr(ln, 17))
					if (v != "") eff_inc_lists = sep_append(eff_inc_lists, v, "\034")
					is_profile = 1
				} else if (substr(ln, 1, 19) == "--hostlist-domains=") {
					v = unquote(substr(ln, 20))
					if (v != "") eff_inc_domains = csv_append(eff_inc_domains, v)
					is_profile = 1
				} else if (substr(ln, 1, 19) == "--hostlist-exclude=") {
					v = unquote(substr(ln, 20))
					if (v != "") eff_excl_lists = sep_append(eff_excl_lists, v, "\034")
					is_profile = 1
				} else if (substr(ln, 1, 27) == "--hostlist-exclude-domains=") {
					v = unquote(substr(ln, 28))
					if (v != "") eff_excl_domains = csv_append(eff_excl_domains, v)
					is_profile = 1
				}
			}

			if (!is_profile) continue
			if (pname == "") pname = "profile_" b

			# Recursively expand --import templates
			if (imp_list != "") {
				delete tpl_visiting
				ni = split(imp_list, imp_arr, "\034")
				for (i = 1; i <= ni; i++) {
					if (imp_arr[i] != "") expand_template(imp_arr[i])
				}
			}

			# Check exclusions first
			is_excl = 0
			if (eff_excl_domains != "" && match_domain_csv(eff_excl_domains) != "") {
				is_excl = 1
			}
			if (!is_excl && eff_excl_lists != "") {
				ne = split(eff_excl_lists, el_arr, "\034")
				for (i = 1; i <= ne; i++) {
					if (el_arr[i] != "" && match_file(el_arr[i]) != "") {
						is_excl = 1
						break
					}
				}
			}
			if (is_excl) continue

			# Check inclusions
			pm = ""
			if (eff_inc_domains != "") {
				pm = match_domain_csv(eff_inc_domains)
			}
			if (pm == "" && eff_inc_lists != "") {
				nl = split(eff_inc_lists, il_arr, "\034")
				for (i = 1; i <= nl; i++) {
					if (il_arr[i] != "") {
						pm = match_file(il_arr[i])
						if (pm != "") break
					}
				}
			}

			if (pm != "") {
				p_cnt++
				mp_name[p_cnt] = pname
				mp_proto[p_cnt] = proto
				mp_ports[p_cnt] = (ports_tcpudp != "" ? ports_tcpudp : ports_l7)
				mp_match[p_cnt] = pm
			}
		}

		# 3. Output
		if (json) {
			printf "{\"input\":\"%s\",\"normalized\":\"%s\",\"excluded\":%s,\"exclude_match\":%s,\"lists\":[", \
				jesc(input), jesc(norm), (excluded ? "true" : "false"), \
				(excluded ? "\"" jesc(excl_match) "\"" : "null")
			for (i = 1; i <= l_cnt; i++) {
				if (i > 1) printf ","
				printf "{\"name\":\"%s\",\"matched\":\"%s\",\"source\":\"%s\"}", \
					jesc(ml_name[i]), jesc(ml_match[i]), jesc(ml_src[i])
			}
			printf "],\"profiles\":["
			for (i = 1; i <= p_cnt; i++) {
				if (i > 1) printf ","
				printf "{\"name\":\"%s\",\"proto\":\"%s\",\"ports\":\"%s\",\"match\":\"%s\"}", \
					jesc(mp_name[i]), jesc(mp_proto[i]), jesc(mp_ports[i]), jesc(mp_match[i])
			}
			printf "]}\n"
		} else {
			printf "Domain: %s (input: %s)\n", norm, input
			if (excluded) {
				printf "Excluded: yes (matched %s in list-exclude.txt)\n", excl_match
			} else {
				printf "Excluded: no\n"
			}
			if (l_cnt > 0) {
				printf "Lists:\n"
				for (i = 1; i <= l_cnt; i++) {
					printf "  - %s (matched %s, source=%s)\n", ml_name[i], ml_match[i], ml_src[i]
				}
			} else {
				printf "Lists: none\n"
			}
			if (p_cnt > 0) {
				printf "Matching profiles:\n"
				for (i = 1; i <= p_cnt; i++) {
					printf "  - %s (proto=%s, ports=%s, match=%s)\n", \
						mp_name[i], mp_proto[i], mp_ports[i], mp_match[i]
				}
			} else {
				printf "No matching profiles\n"
			}
		}
	}'

	_zl_rc=$?
	[ -n "$_zl_tmp_args" ] && rm -f "$_zl_tmp_args"
	[ -n "$_zl_tmp_ports" ] && rm -f "$_zl_tmp_ports"
	return $_zl_rc
}
