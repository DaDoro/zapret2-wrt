# Remote presets/package update checker, atomic updater, and cron sync for zapret2-wrt (POSIX sh / BusyBox ash)

Z2_FETCH_CMD="${Z2_FETCH_CMD:-}"
Z2_CRONTAB_FILE="${Z2_CRONTAB_FILE:-/etc/crontabs/root}"
Z2_CRON_INIT="${Z2_CRON_INIT:-/etc/init.d/cron}"
Z2_UPDATE_CRON_MARKER="# zapret2-wrt-autoupdate"
Z2_CTL="${Z2_CTL:-/usr/bin/zapret2-ctl}"
Z2_UPDATE_MAX_BYTES="${Z2_UPDATE_MAX_BYTES:-2097152}"

_zu_strip_trailing_slashes() {
	_zu_s="$1"
	while [ "${_zu_s%/}" != "$_zu_s" ]; do
		_zu_s="${_zu_s%/}"
	done
	printf '%s\n' "$_zu_s"
}

_zu_is_valid_url() {
	_zu_u="${1:-}"
	case "$_zu_u" in
		http://?*|https://?*) ;;
		*) return 1 ;;
	esac
	Z2_U="$_zu_u" awk 'BEGIN {
		s = ENVIRON["Z2_U"]
		if (s ~ /[ \t\r\n\001-\037\177]/) exit 1
		if (s !~ /^https?:\/\/[^\/]+/) exit 1
		exit 0
	}'
}

_zu_resolve_urls() {
	_zu_override="${1:-}"
	_ZU_CONFIGURED=0
	_ZU_BASE_URL=""
	_ZU_FALLBACK_URL=""
	_ZU_API_URL=""
	_ZU_REPO=""
	_ZU_ERROR=""

	if [ -n "$_zu_override" ]; then
		if ! _zu_is_valid_url "$_zu_override"; then
			_ZU_ERROR="invalid update URL"
			return 1
		fi
		_zu_clean="$(_zu_strip_trailing_slashes "$_zu_override")"
		_ZU_CONFIGURED=1
		_ZU_BASE_URL="$_zu_clean"
		_ZU_API_URL=""
		_ZU_REPO="$_zu_clean"
		return 0
	fi

	_zu_repo="$(z2_uci_get updates presets_repo 'DaDoro/zapret2-wrt')"
	case "$_zu_repo" in
		http://*|https://*)
			if ! _zu_is_valid_url "$_zu_repo"; then
				_ZU_ERROR="invalid updates.presets_repo URL"
				return 1
			fi
			_zu_clean="$(_zu_strip_trailing_slashes "$_zu_repo")"
			_ZU_CONFIGURED=1
			_ZU_BASE_URL="$_zu_clean"
			_ZU_API_URL=""
			_ZU_REPO="$_zu_clean"
			return 0
			;;
		''|'USER/zapret2-wrt')
			_ZU_CONFIGURED=0
			_ZU_BASE_URL=""
			_ZU_API_URL=""
			_ZU_REPO="$_zu_repo"
			return 0
			;;
	esac

	case "$_zu_repo" in
		*..*|./*|*/.|.)
			_ZU_ERROR="invalid updates.presets_repo: ${_zu_repo}"
			return 1
			;;
	esac

	if Z2_R="$_zu_repo" awk 'BEGIN {
		s = ENVIRON["Z2_R"]
		if (s !~ /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/) exit 1
		exit 0
	}'; then
		_zu_owner_lc="$(printf '%s' "${_zu_repo%%/*}" | tr '[:upper:]' '[:lower:]')"
		_zu_repo_name="${_zu_repo#*/}"
		_ZU_CONFIGURED=1
		_ZU_BASE_URL="https://github.com/${_zu_repo}/releases/download/presets-latest"
		_ZU_FALLBACK_URL="https://${_zu_owner_lc}.github.io/${_zu_repo_name}/presets"
		_ZU_API_URL="https://api.github.com/repos/${_zu_repo}/releases/latest"
		_ZU_REPO="$_zu_repo"
		return 0
	fi

	_ZU_ERROR="invalid updates.presets_repo: ${_zu_repo}"
	return 1
}

_zu_fetch() {
	_zu_f_url="$1"
	_zu_f_out="$2"
	_zu_f_timeout="${3:-15}"
	if ! z2_is_uint "$_zu_f_timeout" || [ "$_zu_f_timeout" -eq 0 ]; then
		_zu_f_timeout=15
	fi

	rm -f "$_zu_f_out"

	if [ -n "${Z2_FETCH_CMD:-}" ]; then
		if ! "$Z2_FETCH_CMD" "$_zu_f_url" "$_zu_f_out" "$_zu_f_timeout"; then
			rm -f "$_zu_f_out"
			return 1
		fi
	else
		_zu_f_tried=0
		_zu_f_ok=0
		if command -v curl >/dev/null 2>&1; then
			_zu_f_tried=1
			if curl -fsSL --connect-timeout 5 --max-time "$_zu_f_timeout" -o "$_zu_f_out" "$_zu_f_url" && [ -s "$_zu_f_out" ]; then
				_zu_f_ok=1
			else
				rm -f "$_zu_f_out"
			fi
		fi
		if [ "$_zu_f_ok" -eq 0 ] && command -v uclient-fetch >/dev/null 2>&1; then
			_zu_f_tried=1
			if uclient-fetch -q --timeout="$_zu_f_timeout" -O "$_zu_f_out" "$_zu_f_url" && [ -s "$_zu_f_out" ]; then
				_zu_f_ok=1
			else
				rm -f "$_zu_f_out"
			fi
		fi
		if [ "$_zu_f_tried" -eq 0 ]; then
			_ZU_ERROR="no HTTP client available"
			return 1
		fi
		if [ "$_zu_f_ok" -eq 0 ]; then
			rm -f "$_zu_f_out"
			return 1
		fi
	fi

	if [ ! -s "$_zu_f_out" ]; then
		rm -f "$_zu_f_out"
		return 1
	fi
	return 0
}

_zu_fetch_from_base() {
	_zu_fb_rel="$1"
	_zu_fb_out="$2"
	_zu_fb_timeout="${3:-15}"
	if _zu_fetch "${_ZU_BASE_URL}/${_zu_fb_rel}" "$_zu_fb_out" "$_zu_fb_timeout"; then
		return 0
	fi
	if [ -n "$_ZU_FALLBACK_URL" ] && _zu_fetch "${_ZU_FALLBACK_URL}/${_zu_fb_rel}" "$_zu_fb_out" "$_zu_fb_timeout"; then
		return 0
	fi
	return 1
}

_zu_json_get_field() {
	_zu_jf_file="$1"
	_zu_jf_key="$2"
	_zu_jf_mode="$3"
	[ -r "$_zu_jf_file" ] || return 1

	Z2_JK="$_zu_jf_key" Z2_JM="$_zu_jf_mode" awk '
	BEGIN {
		key = ENVIRON["Z2_JK"]
		mode = ENVIRON["Z2_JM"]
		depth = 0
		bdepth = 0
		expect_key = 0
		want_colon = 0
		want_val = 0
		in_str = 0
		skip_esc = 0
		reading_key = 0
		reading_val = 0
		str_buf = ""
		found = 0
		result = ""
	}
	{
		line = $0
		len = length(line)
		for (i = 1; i <= len; i++) {
			c = substr(line, i, 1)
			if (in_str) {
				if (skip_esc) {
					if (reading_key || reading_val) {
						if (c == "\"") str_buf = str_buf "\""
						else if (c == "\\") str_buf = str_buf "\\"
						else if (c == "/") str_buf = str_buf "/"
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
						if (str_buf == key) want_colon = 1
					} else if (reading_val) {
						reading_val = 0
						result = str_buf
						found = 1
						exit 0
					}
				} else {
					if (reading_key || reading_val) str_buf = str_buf c
				}
				continue
			}

			if (c == " " || c == "\t" || c == "\r" || c == "\n") continue

			if (want_val) {
				if (mode == "str" && c == "\"") {
					want_val = 0
					in_str = 1
					skip_esc = 0
					reading_val = 1
					str_buf = ""
					continue
				}
				if (mode == "uint" && c ~ /^[0-9]$/) {
					num_buf = c
					j = i + 1
					while (j <= len) {
						nc = substr(line, j, 1)
						if (nc ~ /^[0-9]$/) {
							num_buf = num_buf nc
							j++
						} else {
							break
						}
					}
					if (j > len) {
						result = num_buf
						found = 1
						exit 0
					}
					nc = substr(line, j, 1)
					if (nc == " " || nc == "\t" || nc == "\r" || nc == "\n" || nc == "," || nc == "}" || nc == "]") {
						result = num_buf
						found = 1
						exit 0
					}
					want_val = 0
					i = j - 1
					continue
				}
				want_val = 0
			}

			if (want_colon) {
				if (c == ":") {
					want_colon = 0
					want_val = 1
					continue
				}
				want_colon = 0
			}

			if (c == "\"") {
				in_str = 1
				skip_esc = 0
				if (depth == 1 && bdepth == 0 && expect_key) {
					expect_key = 0
					reading_key = 1
					str_buf = ""
				}
			} else if (c == "{") {
				depth++
				if (depth == 1 && bdepth == 0) expect_key = 1
			} else if (c == "}") {
				depth--
				expect_key = 0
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
		if (!found) exit 1
		printf "%s\n", result
	}' "$_zu_jf_file" 2>/dev/null
}

_zu_json_get_str() {
	_zu_json_get_field "$1" "$2" str
}

_zu_json_get_uint() {
	_zu_json_get_field "$1" "$2" uint
}

_zu_strip_v() {
	_zu_sv="${1:-}"
	case "$_zu_sv" in
		v[0-9]*|V[0-9]*) printf '%s\n' "${_zu_sv#?}" ;;
		*) printf '%s\n' "$_zu_sv" ;;
	esac
}

_zu_current_presets_version() {
	for _zu_mf in "$Z2_ETC_DIR/presets/manifest.json" "$Z2_SHARE_DIR/presets/manifest.json"; do
		if [ -r "$_zu_mf" ]; then
			_zu_ver="$(_zu_json_get_str "$_zu_mf" version 2>/dev/null || true)"
			if [ -n "$_zu_ver" ]; then
				printf '%s\n' "$_zu_ver"
				return 0
			fi
		fi
	done
	printf 'builtin\n'
}

_zu_current_pkg_version() {
	if command -v _z2_read_pkg_version >/dev/null 2>&1; then
		_z2_read_pkg_version
		return 0
	fi
	if [ -r "$Z2_SHARE_DIR/VERSION" ]; then
		_zu_pver="$(awk 'NR == 1 { sub(/\r$/, ""); print; exit }' "$Z2_SHARE_DIR/VERSION" 2>/dev/null || true)"
		if [ -n "$_zu_pver" ]; then
			printf '%s\n' "$_zu_pver"
			return 0
		fi
	fi
	printf 'unknown\n'
}

_zu_current_nfqws2_version() {
	if command -v _z2_read_nfqws2_version >/dev/null 2>&1; then
		_z2_read_nfqws2_version
		return 0
	fi
	printf 'unknown\n'
}

_zu_emit_err() {
	_zu_ee_json="$1"
	_zu_ee_msg="$2"
	shift 2
	if [ "$_zu_ee_json" -eq 1 ]; then
		_zu_ee_extra=""
		for _zu_ee_pair in "$@"; do
			_zu_ee_extra="${_zu_ee_extra},${_zu_ee_pair}"
		done
		printf '{"ok":false%s,"error":"%s"}\n' "$_zu_ee_extra" "$(z2_json_escape "$_zu_ee_msg")"
		return 0
	fi
	printf 'updater: %s\n' "$_zu_ee_msg" >&2
	return 1
}

_zu_files_equal() {
	_zu_fe_a="$1"
	_zu_fe_b="$2"
	if command -v cmp >/dev/null 2>&1; then
		cmp -s "$_zu_fe_a" "$_zu_fe_b"
		return $?
	fi
	if [ "$(wc -c < "$_zu_fe_a" 2>/dev/null)" != "$(wc -c < "$_zu_fe_b" 2>/dev/null)" ]; then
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
	}' bfile="$_zu_fe_b" "$_zu_fe_a" 2>/dev/null
}

# Package tags and preset versions are independent numeric sequences.
# Return true only for strictly newer releases, never for a channel tag.
_zu_newer() {
	awk -v newer="$1" -v older="$2" -v kind="$3" 'BEGIN {
		if (kind == "pkg") {
			if (newer !~ /^[0-9]+\.[0-9]+\.[0-9]+(-r[0-9]+)?$/) exit 1
			if (older !~ /^[0-9]+\.[0-9]+\.[0-9]+(-r[0-9]+)?$/) exit 1
		} else {
			if (newer !~ /^[0-9]+(\.[0-9]+)*(-[0-9]+)?$/) exit 1
			if (older == "builtin") exit 0
			if (older !~ /^[0-9]+(\.[0-9]+)*(-[0-9]+)?$/) exit 1
		}
		n=split(newer,a,/(\.|-r?)/)
		m=split(older,b,/(\.|-r?)/)
		for (i=1; i<=n || i<=m; i++) {
			if (a[i]+0 != b[i]+0) exit (a[i]+0 > b[i]+0 ? 0 : 1)
		}
		exit 1
	}'
}

_zu_lua_compatible() (
	# The core owns executable Lua. Even legacy bundles without a hash map
	# must carry byte-identical copies of any scripts they provide.
	for _lua in "$1"/lua/*.lua; do
		[ -f "$_lua" ] || continue
		cmp -s "$_lua" "$Z2_SHARE_DIR/lua/${_lua##*/}" || exit 1
	done
	if grep -q '"required_lua_sha256"' "$1/manifest.json"; then
		# Schema 1 writes a flat map of basename to SHA-256.
		awk '
			{ line = line $0 }
			END {
				if (!sub(/^.*"required_lua_sha256"[[:space:]]*:[[:space:]]*\{/, "", line)) exit 1
				if (!sub(/\}.*/, "", line)) exit 1
				gsub(/[[:space:]]/, "", line)
				if (!length(line)) exit 0
				n=split(line, rows, ",")
				for (i=1; i<=n; i++) {
					if (rows[i] !~ /^"[a-zA-Z0-9_.-]+\.lua":"[a-f0-9]+"$/) exit 1
					split(rows[i],fields,"\"")
					if (length(fields[4]) != 64) exit 1
					print fields[4] "  " fields[2]
				}
			}
		' "$1/manifest.json" > "$2" || exit 1
		[ ! -s "$2" ] || (cd "$Z2_SHARE_DIR/lua" && sha256sum -c "$2" >/dev/null) || exit 1
	fi
)

z2_update_check() {
	_zu_c_url=""
	_zu_c_json=0

	while [ "$#" -gt 0 ]; do
		case "$1" in
			--json)
				_zu_c_json=1
				shift
				;;
			--url)
				if [ "$#" -lt 2 ]; then
					_zu_emit_err "$_zu_c_json" "missing value for --url"
					return $?
				fi
				_zu_c_url="$2"
				shift 2
				;;
			--url=*)
				_zu_c_url="${1#--url=}"
				shift
				;;
			*)
				_zu_emit_err "$_zu_c_json" "unknown option: $1"
				return $?
				;;
		esac
	done

	if ! _zu_resolve_urls "$_zu_c_url"; then
		_zu_emit_err "$_zu_c_json" "$_ZU_ERROR" '"configured":false'
		return $?
	fi

	_zu_cur_pkg="$(_zu_current_pkg_version)"
	_zu_cur_nfqws2="$(_zu_current_nfqws2_version)"
	_zu_cur_presets="$(_zu_current_presets_version)"

	if [ "$_ZU_CONFIGURED" -eq 0 ]; then
		if [ "$_zu_c_json" -eq 1 ]; then
			printf '{"ok":true,"configured":false,"repo":"%s","current":{"package":"%s","nfqws2":"%s","presets":"%s"},"remote":{"package":"","presets":""},"presets_update_available":false,"package_update_available":false,"message":"Updates repository is not configured"}\n' \
				"$(z2_json_escape "$_ZU_REPO")" \
				"$(z2_json_escape "$_zu_cur_pkg")" \
				"$(z2_json_escape "$_zu_cur_nfqws2")" \
				"$(z2_json_escape "$_zu_cur_presets")"
			return 0
		fi
		printf 'updates repository is not configured (current: package=%s nfqws2=%s presets=%s)\n' \
			"$_zu_cur_pkg" "$_zu_cur_nfqws2" "$_zu_cur_presets"
		return 0
	fi

	mkdir -p "$Z2_RUN_DIR" || {
		_zu_emit_err "$_zu_c_json" "cannot create runtime directory" '"configured":true'
		return $?
	}
	_zu_c_tmp="$Z2_RUN_DIR/update-check.$$"
	rm -rf "$_zu_c_tmp"
	mkdir -p "$_zu_c_tmp" || {
		_zu_emit_err "$_zu_c_json" "cannot create temp directory" '"configured":true'
		return $?
	}

	if ! _zu_fetch_from_base "manifest.json" "$_zu_c_tmp/manifest.json" 10; then
		rm -rf "$_zu_c_tmp"
		_zu_repo_j="\"repo\":\"$(z2_json_escape "$_ZU_REPO")\""
		_zu_emit_err "$_zu_c_json" "failed to fetch remote manifest.json" '"configured":true' "$_zu_repo_j"
		return $?
	fi

	_zu_rem_presets="$(_zu_json_get_str "$_zu_c_tmp/manifest.json" version 2>/dev/null || true)"
	_zu_rem_count="$(_zu_json_get_uint "$_zu_c_tmp/manifest.json" presets_count 2>/dev/null || true)"

	_zu_rem_pkg_raw=""
	_zu_rem_pkg=""
	if [ -n "$_ZU_API_URL" ]; then
		if _zu_fetch "$_ZU_API_URL" "$_zu_c_tmp/release.json" 8 2>/dev/null; then
			_zu_rem_pkg_raw="$(_zu_json_get_str "$_zu_c_tmp/release.json" tag_name 2>/dev/null || true)"
			_zu_rem_pkg="$(_zu_strip_v "$_zu_rem_pkg_raw")"
		fi
	fi

	rm -rf "$_zu_c_tmp"

	_zu_cur_pkg_norm="$(_zu_strip_v "$_zu_cur_pkg")"
	_zu_presets_avail="false"
	if _zu_newer "$_zu_rem_presets" "$_zu_cur_presets" presets; then
		_zu_presets_avail="true"
	fi
	_zu_pkg_avail="false"
	if _zu_newer "$_zu_rem_pkg" "$_zu_cur_pkg_norm" pkg; then
		_zu_pkg_avail="true"
	fi

	if [ "$_zu_c_json" -eq 1 ]; then
		_zu_count_field=""
		if z2_is_uint "$_zu_rem_count"; then
			_zu_count_field=",\"presets_count\":${_zu_rem_count}"
		fi
		printf '{"ok":true,"configured":true,"repo":"%s","current":{"package":"%s","nfqws2":"%s","presets":"%s"},"remote":{"package":"%s","presets":"%s"%s},"presets_update_available":%s,"package_update_available":%s}\n' \
			"$(z2_json_escape "$_ZU_REPO")" \
			"$(z2_json_escape "$_zu_cur_pkg")" \
			"$(z2_json_escape "$_zu_cur_nfqws2")" \
			"$(z2_json_escape "$_zu_cur_presets")" \
			"$(z2_json_escape "$_zu_rem_pkg")" \
			"$(z2_json_escape "$_zu_rem_presets")" \
			"$_zu_count_field" \
			"$_zu_presets_avail" \
			"$_zu_pkg_avail"
		return 0
	fi

	printf 'repo: %s\n' "$_ZU_REPO"
	printf 'presets: current=%s remote=%s update=%s' "$_zu_cur_presets" "${_zu_rem_presets:-unknown}" "$_zu_presets_avail"
	if z2_is_uint "$_zu_rem_count"; then
		printf ' count=%s' "$_zu_rem_count"
	fi
	printf '\n'
	printf 'package: current=%s remote=%s update=%s\n' "$_zu_cur_pkg" "${_zu_rem_pkg:-unknown}" "$_zu_pkg_avail"
	printf 'nfqws2: current=%s\n' "$_zu_cur_nfqws2"
	return 0
}

_zu_parse_sha256sums() {
	_zu_ps_file="$1"
	_zu_ps_target="$2"
	[ -r "$_zu_ps_file" ] || return 1

	Z2_TGT="$_zu_ps_target" awk '
	BEGIN {
		tgt = ENVIRON["Z2_TGT"]
		tgt_dot = "./" tgt
		count = 0
		bad = 0
		found = ""
	}
	{
		sub(/\r$/, "")
		if ($0 == "" || $0 ~ /^[ \t]*#/) next
		if (NF < 2) next
		h = $1
		rest = $0
		sub(/^[^ \t]+[ \t]+/, "", rest)
		sub(/^\*/, "", rest)
		sub(/[ \t]+$/, "", rest)
		if (rest == tgt || rest == tgt_dot) {
			if (h ~ /^[0-9a-fA-F]{64}$/) {
				found = tolower(h)
				count++
			} else {
				bad = 1
			}
		}
	}
	END {
		if (bad || count != 1) exit 1
		printf "%s\n", found
	}' "$_zu_ps_file" 2>/dev/null
}

_zu_check_tar_paths() {
	_zu_tp_file="$1"
	awk '
	BEGIN {
		real_count = 0
	}
	{
		sub(/\r$/, "")
		p = $0
		if (p == "") next
		if (substr(p, 1, 1) == "/") {
			print "leading slash: " p
			exit 1
		}
		if (index(p, "\\") > 0) {
			print "backslash: " p
			exit 1
		}
		if (p == ".." || p ~ /^\.\.\// || p ~ /\/\.\.$/ || p ~ /\/\.\.\//) {
			print "parent traversal: " p
			exit 1
		}
		if (p == "." || p == "./") next
		if (p !~ /^(\.\/)?(manifest\.json|(presets|lists|fakes|lua)(\/.*)?)$/) {
			print "disallowed path: " p
			exit 1
		}
		real_count++
	}
	END {
		if (real_count == 0) {
			print "empty archive"
			exit 1
		}
	}' "$_zu_tp_file" 2>/dev/null
}

_zu_check_tar_verbose() {
	_zu_tv_file="$1"
	awk '
	BEGIN {
		count = 0
	}
	{
		sub(/\r$/, "")
		if ($0 == "") next
		count++
		fc = substr($0, 1, 1)
		if (fc != "-" && fc != "d") {
			print "disallowed entry type: " fc
			exit 1
		}
		if (index($0, " -> ") > 0 || index($0, " link to ") > 0) {
			print "disallowed link entry"
			exit 1
		}
	}
	END {
		if (count == 0) {
			print "empty archive listing"
			exit 1
		}
	}' "$_zu_tv_file" 2>/dev/null
}

z2_update_presets() {
	_zu_p_url=""
	_zu_p_no_apply=0
	_zu_p_json=0

	while [ "$#" -gt 0 ]; do
		case "$1" in
			--json)
				_zu_p_json=1
				shift
				;;
			--no-apply)
				_zu_p_no_apply=1
				shift
				;;
			--url)
				if [ "$#" -lt 2 ]; then
					_zu_emit_err "$_zu_p_json" "missing value for --url"
					return 1
				fi
				_zu_p_url="$2"
				shift 2
				;;
			--url=*)
				_zu_p_url="${1#--url=}"
				shift
				;;
			*)
				_zu_emit_err "$_zu_p_json" "unknown option: $1"
				return 1
				;;
		esac
	done

	if ! _zu_resolve_urls "$_zu_p_url"; then
		_zu_emit_err "$_zu_p_json" "$_ZU_ERROR"
		return 1
	fi

	if [ "$_ZU_CONFIGURED" -eq 0 ]; then
		_zu_emit_err "$_zu_p_json" "updates repository is not configured"
		return 1
	fi

	_zu_p_tmp="$Z2_RUN_DIR/update.$$"
	rm -rf "$_zu_p_tmp"
	if ! mkdir -p "$_zu_p_tmp"; then
		_zu_emit_err "$_zu_p_json" "cannot create temp directory"
		return 1
	fi
	chmod 0700 "$_zu_p_tmp" 2>/dev/null || true

	_zu_sums="$_zu_p_tmp/SHA256SUMS"
	_zu_bundle="$_zu_p_tmp/presets-bundle.tar.gz"
	_zu_max_bytes="${Z2_UPDATE_MAX_BYTES:-2097152}"
	z2_is_uint "$_zu_max_bytes" || _zu_max_bytes=2097152

	_zu_active_base="$_ZU_BASE_URL"
	if ! _zu_fetch "${_zu_active_base}/SHA256SUMS" "$_zu_sums" 15; then
		if [ -n "$_ZU_FALLBACK_URL" ] && _zu_fetch "${_ZU_FALLBACK_URL}/SHA256SUMS" "$_zu_sums" 15; then
			_zu_active_base="$_ZU_FALLBACK_URL"
		else
			rm -rf "$_zu_p_tmp"
			_zu_emit_err "$_zu_p_json" "failed to download SHA256SUMS"
			return 1
		fi
	fi

	if ! _zu_fetch "${_zu_active_base}/presets-bundle.tar.gz" "$_zu_bundle" 45; then
		rm -rf "$_zu_p_tmp"
		_zu_emit_err "$_zu_p_json" "failed to download presets-bundle.tar.gz"
		return 1
	fi

	_zu_size="$(wc -c < "$_zu_bundle" 2>/dev/null | awk '{ print $1; exit }')"
	if ! z2_is_uint "$_zu_size" || [ "$_zu_size" -lt 1 ] || [ "$_zu_size" -gt "$_zu_max_bytes" ]; then
		rm -rf "$_zu_p_tmp"
		_zu_emit_err "$_zu_p_json" "bundle size out of bounds"
		return 1
	fi

	if ! command -v sha256sum >/dev/null 2>&1; then
		rm -rf "$_zu_p_tmp"
		_zu_emit_err "$_zu_p_json" "sha256sum is not available"
		return 1
	fi

	_zu_expected_hash="$(_zu_parse_sha256sums "$_zu_sums" "presets-bundle.tar.gz" || true)"
	if [ -z "$_zu_expected_hash" ]; then
		rm -rf "$_zu_p_tmp"
		_zu_emit_err "$_zu_p_json" "invalid or missing checksum entry for presets-bundle.tar.gz"
		return 1
	fi

	_zu_actual_hash="$(sha256sum "$_zu_bundle" 2>/dev/null | awk '{ print tolower($1); exit }')"
	if ! Z2_H="$_zu_actual_hash" awk 'BEGIN { exit (ENVIRON["Z2_H"] ~ /^[0-9a-f]{64}$/ ? 0 : 1) }'; then
		rm -rf "$_zu_p_tmp"
		_zu_emit_err "$_zu_p_json" "failed to compute bundle sha256"
		return 1
	fi

	if [ "$_zu_actual_hash" != "$_zu_expected_hash" ]; then
		rm -rf "$_zu_p_tmp"
		_zu_emit_err "$_zu_p_json" "sha256 mismatch"
		return 1
	fi

	if ! tar -tzf "$_zu_bundle" > "$_zu_p_tmp/tar_list.txt" 2>/dev/null; then
		rm -rf "$_zu_p_tmp"
		_zu_emit_err "$_zu_p_json" "invalid tar.gz archive"
		return 1
	fi

	_zu_path_err="$(_zu_check_tar_paths "$_zu_p_tmp/tar_list.txt" || true)"
	if [ -n "$_zu_path_err" ]; then
		rm -rf "$_zu_p_tmp"
		_zu_emit_err "$_zu_p_json" "unsafe archive path: ${_zu_path_err}"
		return 1
	fi

	if ! tar -tvzf "$_zu_bundle" > "$_zu_p_tmp/tar_verb.txt" 2>/dev/null; then
		rm -rf "$_zu_p_tmp"
		_zu_emit_err "$_zu_p_json" "failed to inspect archive entries"
		return 1
	fi

	_zu_verb_err="$(_zu_check_tar_verbose "$_zu_p_tmp/tar_verb.txt" || true)"
	if [ -n "$_zu_verb_err" ]; then
		rm -rf "$_zu_p_tmp"
		_zu_emit_err "$_zu_p_json" "unsafe archive entry: ${_zu_verb_err}"
		return 1
	fi

	_zu_staged="$_zu_p_tmp/staged"
	mkdir -p "$_zu_staged" || {
		rm -rf "$_zu_p_tmp"
		_zu_emit_err "$_zu_p_json" "cannot create staging directory"
		return 1
	}

	if ! (umask 022 && tar -xzf "$_zu_bundle" -C "$_zu_staged") >/dev/null 2>&1; then
		rm -rf "$_zu_p_tmp"
		_zu_emit_err "$_zu_p_json" "failed to extract presets bundle"
		return 1
	fi

	if [ ! -f "$_zu_staged/manifest.json" ]; then
		rm -rf "$_zu_p_tmp"
		_zu_emit_err "$_zu_p_json" "bundle missing manifest.json"
		return 1
	fi

	_zu_pcount=0
	for _zu_pf in "$_zu_staged"/presets/*.preset; do
		if [ -f "$_zu_pf" ]; then
			_zu_pcount=$((_zu_pcount + 1))
		fi
	done
	if [ "$_zu_pcount" -eq 0 ]; then
		rm -rf "$_zu_p_tmp"
		_zu_emit_err "$_zu_p_json" "bundle contains no preset files"
		return 1
	fi

	_zu_new_ver="$(_zu_json_get_str "$_zu_staged/manifest.json" version 2>/dev/null || true)"
	if [ -z "$_zu_new_ver" ]; then
		rm -rf "$_zu_p_tmp"
		_zu_emit_err "$_zu_p_json" "invalid manifest.json: missing version"
		return 1
	fi

	if ! mkdir -p "$Z2_ETC_DIR"; then
		rm -rf "$_zu_p_tmp"
		_zu_emit_err "$_zu_p_json" "cannot create config directory"
		return 1
	fi

	_zu_old_ver="$(_zu_current_presets_version)"
	_zu_state=unchanged
	_zu_applied=false
	_zu_rc=0
	if ! _zu_lua_compatible "$_zu_staged" "$_zu_p_tmp/lua.sha256"; then
		rm -rf "$_zu_p_tmp"
		_zu_emit_err "$_zu_p_json" "incompatible Lua scripts; update the core package first"
		return 1
	fi
	if [ "$_zu_old_ver" = "$_zu_new_ver" ]; then
		# Compare the actual resources, since generated_at changes on rebuild.
		_zu_installed="$Z2_ETC_DIR/presets"
		[ -f "$_zu_installed/manifest.json" ] || _zu_installed="$Z2_SHARE_DIR"
		for _zu_item in "$_zu_staged"/presets/*.preset "$_zu_staged"/lists/*.txt "$_zu_staged"/fakes/*.bin; do
			[ -f "$_zu_item" ] || continue
			_zu_rel="${_zu_item#"$_zu_staged"/}"
			if ! cmp -s "$_zu_item" "$_zu_installed/$_zu_rel"; then
				_zu_old_time="$(_zu_json_get_str "$Z2_ETC_DIR/presets/manifest.json" generated_at ||
					_zu_json_get_str "$Z2_SHARE_DIR/presets/manifest.json" generated_at)"
				_zu_new_time="$(_zu_json_get_str "$_zu_staged/manifest.json" generated_at)"
				if [ -n "$_zu_old_time" ] && [ "$_zu_new_time" \> "$_zu_old_time" ]; then
					_zu_state=deferred
				fi
				break
			fi
		done
	elif _zu_newer "$_zu_new_ver" "$_zu_old_ver" presets; then
		_zu_state=deferred
	else
		rm -rf "$_zu_p_tmp"
		_zu_emit_err "$_zu_p_json" "older or invalid preset version refused"
		return 1
	fi
	if [ "$_zu_state" = deferred ]; then
		_zu_tree="$_zu_p_tmp/config"
		_zu_reason=deferred
		if [ "$_zu_p_no_apply" -eq 0 ] && z2_nfqws2_pid >/dev/null 2>&1; then
			_zu_reason=presets_update
		fi
		if ! (umask 077; _z2_pack_sources "$Z2_ETC_DIR" "$_zu_p_tmp/local.tar.gz") ||
		   ! _z2_unpack_sources "$_zu_p_tmp/local.tar.gz" "$_zu_tree" ||
		   ! (Z2_ETC_DIR="$_zu_tree"; z2_migrate_imports) ||
		   ! rm -rf "$_zu_tree/presets" || ! mv "$_zu_staged" "$_zu_tree/presets"; then
			rm -rf "$_zu_p_tmp"
			_zu_emit_err "$_zu_p_json" "cannot stage preset update without losing local files"
			return 1
		fi
		_z2_transaction "$_zu_reason" "$_zu_tree" "$(_z2_cfg_src)" >"$_zu_p_tmp/apply.log" 2>&1 || _zu_rc=$?
		if [ "$_zu_rc" != 0 ]; then
			_zu_msg="$(cat "$_zu_p_tmp/apply.log")"
			_zu_rb=false
			case "$_zu_rc" in
				2) _zu_state=rolled_back; _zu_rb=true ;;
				3) _zu_state=restore_failed ;;
				*) _zu_state=rejected ;;
			esac
			rm -rf "$_zu_p_tmp"
			_zu_emit_err "$_zu_p_json" "presets update failed: $_zu_msg" \
				"\"state\":\"$_zu_state\"" "\"rolled_back\":$_zu_rb" '"applied":false' \
				"\"version\":\"$(z2_json_escape "$(_zu_current_presets_version)")\""
			return "$_zu_rc"
		fi
		if [ "$_zu_reason" = presets_update ]; then
			_zu_applied=true
			_zu_state=applied
		fi
	fi
	rm -rf "$_zu_p_tmp"
	if [ "$_zu_p_json" -eq 1 ]; then
		printf '{"ok":true,"state":"%s","version":"%s","presets_count":%s,"sha256":"%s","applied":%s}\n' \
			"$_zu_state" "$(z2_json_escape "$_zu_new_ver")" "$_zu_pcount" "$_zu_actual_hash" "$_zu_applied"
	else
		printf 'presets: %s version=%s presets_count=%s sha256=%s\n' \
			"$_zu_state" "$_zu_new_ver" "$_zu_pcount" "$_zu_actual_hash"
	fi
}

z2_update_due() {
	[ "$(z2_uci_get updates auto_update_lists 0)" = 1 ] || return 0
	_zu_interval="$(z2_uci_get updates auto_update_interval 24)"
	_z2_valid_update_interval "$_zu_interval" || return 1
	_zu_now="$(date +%s)" || return 1
	_zu_stamp="$Z2_RUN_DIR/update.last"
	_zu_last="$(cat "$_zu_stamp" 2>/dev/null || echo 0)"
	if z2_is_uint "$_zu_last" && [ "$_zu_last" -le "$_zu_now" ] &&
	   [ $((_zu_now - _zu_last)) -lt $((_zu_interval * 3600)) ]; then
		return 0
	fi
	z2_update_presets || return 1
	printf '%s\n' "$_zu_now" > "$_zu_stamp.tmp" && mv "$_zu_stamp.tmp" "$_zu_stamp"
}

z2_update_cron_sync() {
	_zu_cs_en="$(z2_uci_get updates auto_update_lists 0)"
	_zu_cs_dir="${Z2_CRONTAB_FILE%/*}"
	if [ "$_zu_cs_dir" = "$Z2_CRONTAB_FILE" ] || [ -z "$_zu_cs_dir" ]; then
		_zu_cs_dir="."
	fi

	if [ "$_zu_cs_en" != "1" ] && [ ! -f "$Z2_CRONTAB_FILE" ]; then
		return 0
	fi

	_zu_cs_tmp_base="${Z2_RUN_DIR:-/tmp}"
	if [ ! -d "$_zu_cs_tmp_base" ]; then
		mkdir -p "$_zu_cs_tmp_base" 2>/dev/null || _zu_cs_tmp_base="/tmp"
	fi
	_zu_cs_tmp="$_zu_cs_tmp_base/crontab.z2upd.tmp.$$"

	if [ -e "$Z2_CRONTAB_FILE" ]; then
		[ -r "$Z2_CRONTAB_FILE" ] || return 1
		Z2_UPD_TAG="$Z2_UPDATE_CRON_MARKER" awk '
			index($0, ENVIRON["Z2_UPD_TAG"]) == 0 { print }
		' "$Z2_CRONTAB_FILE" > "$_zu_cs_tmp" || { rm -f "$_zu_cs_tmp"; return 1; }
	else
		: > "$_zu_cs_tmp" || { rm -f "$_zu_cs_tmp"; return 1; }
	fi

	if [ "$_zu_cs_en" = "1" ]; then
		printf '15 * * * * /usr/bin/zapret2-ctl update due >/dev/null 2>&1 %s\n' \
			"$Z2_UPDATE_CRON_MARKER" >> "$_zu_cs_tmp" || { rm -f "$_zu_cs_tmp"; return 1; }
	fi

	if [ -f "$Z2_CRONTAB_FILE" ] && _zu_files_equal "$Z2_CRONTAB_FILE" "$_zu_cs_tmp"; then
		rm -f "$_zu_cs_tmp"
		return 0
	fi

	mkdir -p "$_zu_cs_dir" || { rm -f "$_zu_cs_tmp"; return 1; }
	_zu_cs_dest_tmp="${Z2_CRONTAB_FILE}.tmp.$$"
	cat "$_zu_cs_tmp" > "$_zu_cs_dest_tmp" && mv -f "$_zu_cs_dest_tmp" "$Z2_CRONTAB_FILE" || {
		rm -f "$_zu_cs_tmp" "$_zu_cs_dest_tmp"
		return 1
	}
	rm -f "$_zu_cs_tmp"

	if [ "$Z2_CRONTAB_FILE" = "/etc/crontabs/root" ] && [ -x "$Z2_CRON_INIT" ]; then
		"$Z2_CRON_INIT" reload >/dev/null 2>&1 || return 1
	fi
	return 0
}
