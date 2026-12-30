# Fakes and presets discovery/selection helpers for zapret2-wrt (POSIX sh / BusyBox awk)

_z2_fake_exists() {
	_zf_fn="${1:-}"
	case "$_zf_fn" in
		''|*..*|*/*|*\\*) return 1 ;;
	esac
	for _zf_dir in \
		"$Z2_ETC_DIR/fakes" \
		"$Z2_ETC_DIR/presets/fakes" \
		"$Z2_SHARE_DIR/fakes"
	do
		if [ -f "$_zf_dir/${_zf_fn}.bin" ]; then
			return 0
		fi
	done
	return 1
}

z2_fakes_list() {
	_zf_json=0
	[ "${1:-}" = "--json" ] && _zf_json=1

	_zf_active_discord="$(z2_uci_get flowseal active_fake_discord ACTIVE_DISCORD_UDP)"
	_zf_active_game="$(z2_uci_get flowseal active_fake_game ACTIVE_GAME_UDP)"

	{
		for _zf_pair in \
			"user:$Z2_ETC_DIR/fakes" \
			"preset:$Z2_ETC_DIR/presets/fakes" \
			"system:$Z2_SHARE_DIR/fakes"
		do
			_zf_layer="${_zf_pair%%:*}"
			_zf_dir="${_zf_pair#*:}"
			[ -d "$_zf_dir" ] || continue
			for _zf_f in "$_zf_dir"/*.bin; do
				[ -f "$_zf_f" ] || continue
				_zf_file="${_zf_f##*/}"
				_zf_name="${_zf_file%.bin}"
				_zf_size="$(wc -c < "$_zf_f" 2>/dev/null | awk '{ print $1 + 0 }')"
				z2_is_uint "$_zf_size" || _zf_size=0
				printf '%s\t%s\t%s\t%s\n' "$_zf_name" "$_zf_file" "$_zf_layer" "$_zf_size"
			done
		done
	} | Z2_FL_JSON="$_zf_json" \
		Z2_FL_DISCORD="$_zf_active_discord" \
		Z2_FL_GAME="$_zf_active_game" \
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
		BEGIN {
			json = ENVIRON["Z2_FL_JSON"] + 0
			active_discord = ENVIRON["Z2_FL_DISCORD"]
			active_game = ENVIRON["Z2_FL_GAME"]
			cnt = 0
		}
		NF >= 4 {
			name = $1
			if (name == "" || seen[name]++) next
			cnt++
			names[cnt] = name
			files[cnt] = $2
			layers[cnt] = $3
			sizes[cnt] = $4 + 0
		}
		END {
			# Simple selection sort by name (small list)
			for (i = 1; i <= cnt; i++) {
				min_i = i
				for (j = i + 1; j <= cnt; j++) {
					if (names[j] < names[min_i]) min_i = j
				}
				if (min_i != i) {
					t = names[i]; names[i] = names[min_i]; names[min_i] = t
					t = files[i]; files[i] = files[min_i]; files[min_i] = t
					t = layers[i]; layers[i] = layers[min_i]; layers[min_i] = t
					t = sizes[i]; sizes[i] = sizes[min_i]; sizes[min_i] = t
				}
			}

			if (json) {
				printf "{\"active_discord\":\"%s\",\"active_game\":\"%s\",\"fakes\":[", \
					jesc(active_discord), jesc(active_game)
				for (i = 1; i <= cnt; i++) {
					if (i > 1) printf ","
					printf "{\"name\":\"%s\",\"file\":\"%s\",\"layer\":\"%s\",\"size\":%d}", \
						jesc(names[i]), jesc(files[i]), jesc(layers[i]), sizes[i]
				}
				printf "]}\n"
			} else {
				printf "Active Discord fake: %s\n", active_discord
				printf "Active Game fake:    %s\n", active_game
				for (i = 1; i <= cnt; i++) {
					printf "  %-36s  %-6s  %6d B\n", names[i], layers[i], sizes[i]
				}
			}
		}'
}

z2_fakes_set() {
	_zf_target="${1:-}"
	_zf_raw="${2:-}"

	case "$_zf_target" in
		discord) _zf_opt="active_fake_discord" ;;
		game) _zf_opt="active_fake_game" ;;
		*)
			printf 'fakes.sh: target must be discord or game (got: %s)\n' "$_zf_target" >&2
			return 1
			;;
	esac

	_zf_name="${_zf_raw%.bin}"
	case "$_zf_name" in
		''|*..*|*/*|*\\*)
			printf 'fakes.sh: invalid fake name: %s\n' "$_zf_raw" >&2
			return 1
			;;
	esac

	if ! _z2_fake_exists "$_zf_name"; then
		printf 'fakes.sh: fake payload not found: %s.bin\n' "$_zf_name" >&2
		return 1
	fi

	z2_uci_set flowseal "$_zf_opt" "$_zf_name" || return 1
	z2_uci_commit || return 1
	return 0
}

z2_presets_list() {
	_zf_json=0
	[ "${1:-}" = "--json" ] && _zf_json=1

	_zf_active="$(z2_uci_get main preset general_ALT13)"

	{
		for _zf_pair in \
			"user:$Z2_ETC_DIR/imports" \
			"user:$Z2_ETC_DIR/presets" \
			"user:$Z2_ETC_DIR/presets/presets" \
			"system:$Z2_SHARE_DIR/presets"
		do
			_zf_src="${_zf_pair%%:*}"
			_zf_dir="${_zf_pair#*:}"
			[ -d "$_zf_dir" ] || continue
			for _zf_f in "$_zf_dir"/*.preset; do
				[ -f "$_zf_f" ] || continue
				printf '%s\t%s\n' "$_zf_src" "$_zf_f"
			done
		done
	} | Z2_PL_JSON="$_zf_json" \
		Z2_PL_ACTIVE="$_zf_active" \
		awk -F'\t' '
		function trim(s) {
			sub(/^[ \t]+/, "", s)
			sub(/[ \t]+$/, "", s)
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
		function base_no_ext(path,    s, idx) {
			s = path
			while ((idx = index(s, "/")) > 0) s = substr(s, idx + 1)
			if (length(s) > 7 && substr(s, length(s) - 6) == ".preset") {
				s = substr(s, 1, length(s) - 7)
			}
			return s
		}
		function read_preset_header(src, path,    ln, nr, body, colon, key, val, pid, pname, ptcp, pudp, ptags, sup_ws, ts_req, tn, tarr, i, tok) {
			pid = ""
			pname = ""
			ptcp = ""
			pudp = ""
			ptags = ""
			sup_ws = 0
			nr = 0
			while ((getline ln < path) > 0) {
				nr++
				if (nr == 1 && substr(ln, 1, 3) == "\357\273\277") {
					ln = substr(ln, 4)
				}
				sub(/\r$/, "", ln)
				ln = trim(ln)
				if (ln == "") continue
				if (substr(ln, 1, 1) == "[") break
				if (substr(ln, 1, 1) == "#") {
					body = trim(substr(ln, 2))
					colon = index(body, ":")
					if (colon > 0) {
						key = tolower(trim(substr(body, 1, colon - 1)))
						val = trim(substr(body, colon + 1))
						if (key == "id") pid = val
						else if (key == "name") pname = val
						else if (key == "ports_tcp") ptcp = val
						else if (key == "ports_udp") pudp = val
						else if (key == "tags") ptags = val
						else if (key == "supports_youtube_ws") sup_ws = (tolower(val) == "true" ? 1 : 0)
					}
				}
			}
			close(path)

			if (pid == "") pid = base_no_ext(path)
			if (pname == "") pname = pid
			if (pid in seen) return
			seen[pid] = 1

			ts_req = 0
			if (ptags != "") {
				tn = split(ptags, tarr, ",")
				for (i = 1; i <= tn; i++) {
					tok = tolower(trim(tarr[i]))
					if (tok == "tcp_ts") { ts_req = 1; break }
				}
			}

			cnt++
			p_id[cnt] = pid
			p_name[cnt] = pname
			p_src[cnt] = src
			p_tcp[cnt] = ptcp
			p_udp[cnt] = pudp
			p_tags[cnt] = ptags
			p_ts[cnt] = ts_req
			p_ws[cnt] = sup_ws
			p_act[cnt] = (pid == active ? 1 : 0)
		}
		BEGIN {
			json = ENVIRON["Z2_PL_JSON"] + 0
			active = ENVIRON["Z2_PL_ACTIVE"]
			cnt = 0
		}
		NF >= 2 {
			read_preset_header($1, $2)
		}
		END {
			# Selection sort by id
			for (i = 1; i <= cnt; i++) {
				min_i = i
				for (j = i + 1; j <= cnt; j++) {
					if (p_id[j] < p_id[min_i]) min_i = j
				}
				if (min_i != i) {
					t = p_id[i]; p_id[i] = p_id[min_i]; p_id[min_i] = t
					t = p_name[i]; p_name[i] = p_name[min_i]; p_name[min_i] = t
					t = p_src[i]; p_src[i] = p_src[min_i]; p_src[min_i] = t
					t = p_tcp[i]; p_tcp[i] = p_tcp[min_i]; p_tcp[min_i] = t
					t = p_udp[i]; p_udp[i] = p_udp[min_i]; p_udp[min_i] = t
					t = p_tags[i]; p_tags[i] = p_tags[min_i]; p_tags[min_i] = t
					t = p_ts[i]; p_ts[i] = p_ts[min_i]; p_ts[min_i] = t
					t = p_ws[i]; p_ws[i] = p_ws[min_i]; p_ws[min_i] = t
					t = p_act[i]; p_act[i] = p_act[min_i]; p_act[min_i] = t
				}
			}

			if (json) {
				printf "{\"active_preset\":\"%s\",\"presets\":[", jesc(active)
				for (i = 1; i <= cnt; i++) {
					if (i > 1) printf ","
					printf "{\"id\":\"%s\",\"name\":\"%s\",\"source\":\"%s\",\"ports_tcp\":\"%s\",\"ports_udp\":\"%s\",\"tags\":[", \
						jesc(p_id[i]), jesc(p_name[i]), jesc(p_src[i]), jesc(p_tcp[i]), jesc(p_udp[i])
					t_first = 1
					if (p_tags[i] != "") {
						tn = split(p_tags[i], tarr, ",")
						for (k = 1; k <= tn; k++) {
							tok = trim(tarr[k])
							if (tok == "") continue
							if (!t_first) printf ","
							t_first = 0
							printf "\"%s\"", jesc(tok)
						}
					}
					printf "],\"tcp_ts_required\":%s,\"supports_youtube_ws\":%s,\"active\":%s}", \
						(p_ts[i] ? "true" : "false"), (p_ws[i] ? "true" : "false"), (p_act[i] ? "true" : "false")
				}
				printf "]}\n"
			} else {
				for (i = 1; i <= cnt; i++) {
					mark = (p_act[i] ? "*" : " ")
					printf "%s %-22s  %-22s  %-6s  tags=[%s]\n", \
						mark, p_id[i], p_name[i], p_src[i], p_tags[i]
				}
			}
		}'
}
