# Preset/expert renderer and nfqws2 validator for zapret2-wrt (POSIX sh / BusyBox awk)

_z2_render_preset_awk() {
	_rp_preset_file="$1"
	_rp_out_args="$2"
	_rp_out_meta="$3"

	Z2_R_LUA_DIR="$4" \
	Z2_R_LISTS_DIR="$5" \
	Z2_R_FAKES_DIR="$6" \
	Z2_R_AUTOHOST_FILE="$7" \
	Z2_R_GAME_FILTER="$8" \
	Z2_R_GAME_TCP="$9" \
	Z2_R_GAME_UDP="${10}" \
	Z2_R_IPSET_MODE="${11}" \
	Z2_R_YOUTUBE_WS="${12}" \
	Z2_R_AUTOHOST="${13}" \
	Z2_R_EXTRA_TCP="${14}" \
	Z2_R_EXTRA_UDP="${15}" \
	Z2_R_QNUM="${16}" \
	Z2_R_FWMARK="${17}" \
	Z2_R_DEBUG_LOG="${18}" \
	Z2_R_UID="${19}" \
	Z2_R_META_OUT="$_rp_out_meta" \
	awk '
	function ltrim(s) { sub(/^[ \t]+/, "", s); return s }
	function rtrim(s) { sub(/[ \t]+$/, "", s); return s }
	function trim(s) { return rtrim(ltrim(s)) }
	function strip_trailing_slash(s) { sub(/\/+$/, "", s); return s }

	function replace_all(s, find, repl,    out, pos, flen) {
		flen = length(find)
		if (flen == 0) return s
		out = ""
		while ((pos = index(s, find)) > 0) {
			out = out substr(s, 1, pos - 1) repl
			s = substr(s, pos + flen)
		}
		return out s
	}

	function apply_replacements(ln) {
		ln = replace_all(ln, "{{LUA_DIR}}", lua_dir)
		ln = replace_all(ln, "{{FAKES_DIR}}", fakes_dir)
		ln = replace_all(ln, "{{LIST_GENERAL}}", lists_dir "/list-general.txt")
		ln = replace_all(ln, "{{LIST_GOOGLE}}", lists_dir "/list-google.txt")
		ln = replace_all(ln, "{{LIST_EXCLUDE}}", lists_dir "/list-exclude.txt")
		ln = replace_all(ln, "{{IPSET_ALL}}", lists_dir "/ipset-all.txt")
		ln = replace_all(ln, "{{IPSET_EXCLUDE}}", lists_dir "/ipset-exclude.txt")
		ln = replace_all(ln, "{{AUTOHOSTLIST}}", autohost_file)
		ln = replace_all(ln, "{{GAME_FILTER_TCP}}", game_tcp)
		ln = replace_all(ln, "{{GAME_FILTER_UDP}}", game_udp)
		return ln
	}

	function dedup_csv_add(csv,    n, i, tok, arr) {
		if (csv == "") return
		n = split(csv, arr, ",")
		for (i = 1; i <= n; i++) {
			tok = trim(arr[i])
			if (tok != "" && !csv_seen[tok]++) {
				csv_out = (csv_out == "" ? tok : csv_out "," tok)
			}
		}
	}

	function reset_csv() {
		delete csv_seen
		csv_out = ""
	}

	function filter_ipset_line(raw_ln) {
		if (substr(raw_ln, 1, ipset_prefix_len) == ipset_prefix) {
			if (ipset_mode != "loaded") return ""
			raw_ln = trim(substr(raw_ln, ipset_prefix_len + 1))
			if (raw_ln == "") return ""
		}
		return apply_replacements(raw_ln)
	}

	BEGIN {
		lua_dir = strip_trailing_slash(ENVIRON["Z2_R_LUA_DIR"])
		lists_dir = strip_trailing_slash(ENVIRON["Z2_R_LISTS_DIR"])
		fakes_dir = strip_trailing_slash(ENVIRON["Z2_R_FAKES_DIR"])
		autohost_file = ENVIRON["Z2_R_AUTOHOST_FILE"]
		game_filter = ENVIRON["Z2_R_GAME_FILTER"]
		game_tcp = trim(ENVIRON["Z2_R_GAME_TCP"])
		game_udp = trim(ENVIRON["Z2_R_GAME_UDP"])
		ipset_mode = ENVIRON["Z2_R_IPSET_MODE"]
		youtube_ws = ENVIRON["Z2_R_YOUTUBE_WS"]
		autohost = ENVIRON["Z2_R_AUTOHOST"]
		extra_tcp = ENVIRON["Z2_R_EXTRA_TCP"]
		extra_udp = ENVIRON["Z2_R_EXTRA_UDP"]
		qnum = ENVIRON["Z2_R_QNUM"]
		fwmark = ENVIRON["Z2_R_FWMARK"]
		debug_log = ENVIRON["Z2_R_DEBUG_LOG"]
		uid_opt = ENVIRON["Z2_R_UID"]
		meta_out = ENVIRON["Z2_R_META_OUT"]

		ipset_prefix = "#ipset_loaded:"
		ipset_prefix_len = length(ipset_prefix)

		meta_id = ""
		meta_name = ""
		meta_ports_tcp = ""
		meta_ports_udp = ""
		meta_tags = ""
		supports_ws = 0

		in_header = 1
		cur_kind = ""
		cur_idx = 0
		g_cnt = 0
		t_cnt = 0
		p_cnt = 0
		parse_err = ""
	}

	{
		raw = $0
		if (NR == 1 && substr(raw, 1, 3) == "\357\273\277") {
			raw = substr(raw, 4)
		}
		sub(/\r$/, "", raw)
		line = trim(raw)
		if (line == "") next

		if (substr(line, 1, 1) == "[" && substr(line, length(line), 1) == "]") {
			in_header = 0
			header = trim(substr(line, 2, length(line) - 2))
			if (header == "global") {
				cur_kind = "global"
				cur_idx = 0
			} else if (substr(header, 1, 9) == "template:") {
				cur_kind = "template"
				t_cnt++
				cur_idx = t_cnt
				t_name[cur_idx] = trim(substr(header, 10))
				t_lcnt[cur_idx] = 0
			} else if (substr(header, 1, 8) == "profile:") {
				spec = trim(substr(header, 9))
				when = ""
				bar = index(spec, "|")
				if (bar > 0) {
					name = trim(substr(spec, 1, bar - 1))
					cond = trim(substr(spec, bar + 1))
					if (substr(cond, 1, 5) == "when=") {
						when = trim(substr(cond, 6))
					} else if (cond != "") {
						parse_err = "Unsupported profile condition: " cond
						exit 2
					}
				} else {
					name = spec
				}
				cur_kind = "profile"
				p_cnt++
				cur_idx = p_cnt
				p_name[cur_idx] = name
				p_when[cur_idx] = when
				p_lcnt[cur_idx] = 0
			} else {
				parse_err = "Unknown preset section: [" header "]"
				exit 2
			}
			next
		}

		if (in_header && substr(line, 1, 1) == "#") {
			body = trim(substr(line, 2))
			colon = index(body, ":")
			if (colon > 0) {
				key = tolower(trim(substr(body, 1, colon - 1)))
				val = trim(substr(body, colon + 1))
				if (key == "id") meta_id = val
				else if (key == "name") meta_name = val
				else if (key == "ports_tcp") meta_ports_tcp = val
				else if (key == "ports_udp") meta_ports_udp = val
				else if (key == "tags") meta_tags = val
				else if (key == "supports_youtube_ws") supports_ws = (tolower(val) == "true" ? 1 : 0)
			}
			next
		}

		if (substr(line, 1, 1) == "#" && substr(line, 1, ipset_prefix_len) != ipset_prefix) {
			next
		}

		if (cur_kind == "global") {
			g_cnt++
			g_lines[g_cnt] = line
		} else if (cur_kind == "template") {
			t_lcnt[cur_idx]++
			t_lines[cur_idx, t_lcnt[cur_idx]] = line
		} else if (cur_kind == "profile") {
			p_lcnt[cur_idx]++
			p_lines[cur_idx, p_lcnt[cur_idx]] = line
		} else {
			parse_err = "Unexpected line outside preset section: " line
			exit 2
		}
	}

	END {
		if (parse_err != "") {
			print "render.sh: " parse_err > "/dev/stderr"
			exit 2
		}

		if (p_cnt == 0) {
			print "render.sh: preset contains no profiles" > "/dev/stderr"
			exit 2
		}
		use_ws = (youtube_ws != "disabled" && supports_ws == 1)

		# Global args: qnum, fwmark, uid, optional debug=syslog
		has_uid = 0
		for (i = 1; i <= g_cnt; i++) {
			if (substr(g_lines[i], 1, 6) == "--uid=" || substr(g_lines[i], 1, 7) == "--user=") {
				has_uid = 1
				break
			}
		}

		out_g_cnt = 0
		if (qnum != "") {
			out_g_cnt++
			out_g[out_g_cnt] = "--qnum=" qnum
			global_seen[out_g[out_g_cnt]] = 1
		}
		if (fwmark != "") {
			out_g_cnt++
			out_g[out_g_cnt] = "--fwmark=" fwmark
			global_seen[out_g[out_g_cnt]] = 1
		}
		if (uid_opt != "" && !has_uid) {
			out_g_cnt++
			out_g[out_g_cnt] = "--uid=" uid_opt
			global_seen[out_g[out_g_cnt]] = 1
		}
		if (debug_log == "1") {
			out_g_cnt++
			out_g[out_g_cnt] = "--debug=syslog"
			global_seen[out_g[out_g_cnt]] = 1
		}

		pg_cnt = 0
		for (i = 1; i <= g_cnt; i++) {
			rl = filter_ipset_line(g_lines[i])
			if (rl != "") {
				pg_cnt++
				pg_lines[pg_cnt] = rl
				global_seen[rl] = 1
			}
		}

		if (use_ws) {
			ws_g_cnt = 0
			ws_g[++ws_g_cnt] = "--ipcache-hostname=1"
			ws_g[++ws_g_cnt] = apply_replacements("--lua-init=@{{LUA_DIR}}/wssize-retry.lua")
			if (youtube_ws == "ws-fake") {
				ws_g[++ws_g_cnt] = "--blob=gz:0x00000000"
			}

			# Insert right before the first --lua-init= line in preset_global
			ins_pos = pg_cnt + 1
			for (i = 1; i <= pg_cnt; i++) {
				if (substr(pg_lines[i], 1, 11) == "--lua-init=") {
					ins_pos = i
					break
				}
			}

			for (i = 1; i < ins_pos; i++) {
				out_g[++out_g_cnt] = pg_lines[i]
			}
			for (i = 1; i <= ws_g_cnt; i++) {
				if (!global_seen[ws_g[i]]) {
					out_g[++out_g_cnt] = ws_g[i]
					global_seen[ws_g[i]] = 1
				}
			}
			for (i = ins_pos; i <= pg_cnt; i++) {
				out_g[++out_g_cnt] = pg_lines[i]
			}
		} else {
			for (i = 1; i <= pg_cnt; i++) {
				out_g[++out_g_cnt] = pg_lines[i]
			}
		}

		# Emit global lines
		for (i = 1; i <= out_g_cnt; i++) {
			print out_g[i]
		}

		# Collect blocks: templates -> optional GooglevideoWS -> active profiles
		b_cnt = 0

		for (t = 1; t <= t_cnt; t++) {
			lc = 0
			for (i = 1; i <= t_lcnt[t]; i++) {
				rl = filter_ipset_line(t_lines[t, i])
				if (rl != "") {
					lc++
					cur_blk[lc] = rl
				}
			}
			if (lc > 0) {
				b_cnt++
				b_lcnt[b_cnt] = lc
				for (i = 1; i <= lc; i++) b_lines[b_cnt, i] = cur_blk[i]
			}
		}

		if (use_ws) {
			lc = 0
			cur_blk[++lc] = "--name=GooglevideoWS"
			cur_blk[++lc] = "--filter-tcp=443"
			cur_blk[++lc] = "--hostlist-domains=googlevideo.com"
			cur_blk[++lc] = "--payload=all"
			cur_blk[++lc] = "--lua-desync=wssize_first_retry"
			cur_blk[++lc] = "--lua-desync=wssize_fixer:wsize=1:scale=1"
			cur_blk[++lc] = "--payload=tls_client_hello"
			if (youtube_ws == "ws-disorder") {
				cur_blk[++lc] = "--lua-desync=multidisorder:pos=1,midsld-1:ip_id=zero"
			} else if (youtube_ws == "ws-disorder2") {
				cur_blk[++lc] = "--lua-desync=multidisorder:pos=1,sld+2,midsld+2,endhost-3:ip_id=zero"
			} else if (youtube_ws == "ws-fake") {
				cur_blk[++lc] = "--lua-desync=fake:blob=gz:tcp_seq=-10000:tcp_ack=-66000:ip_id=zero:repeats=5"
				cur_blk[++lc] = "--lua-desync=multidisorder:pos=1,midsld:ip_id=zero"
			}
			b_cnt++
			b_lcnt[b_cnt] = lc
			for (i = 1; i <= lc; i++) b_lines[b_cnt, i] = cur_blk[i]
		}

		# Build active profiles list
		ap_cnt = 0
		for (p = 1; p <= p_cnt; p++) {
			when = p_when[p]
			if (when == "game_tcp" && game_filter != "tcp" && game_filter != "all") continue
			if (when == "game_udp" && game_filter != "udp" && game_filter != "all") continue
			if (when == "ipset!=none" && ipset_mode == "none") continue

			lc = 0
			has_list_gen = 0
			has_filter_tcp = 0
			for (i = 1; i <= p_lcnt[p]; i++) {
				raw_ln = p_lines[p, i]
				if (index(raw_ln, "{{LIST_GENERAL}}") > 0) has_list_gen = 1
				if (substr(raw_ln, 1, 13) == "--filter-tcp=") has_filter_tcp = 1
				rl = filter_ipset_line(raw_ln)
				if (rl != "") {
					lc++
					cur_blk[lc] = rl
				}
			}
			if (lc > 0) {
				ap_cnt++
				ap_name[ap_cnt] = p_name[p]
				ap_gen[ap_cnt] = has_list_gen
				ap_ftcp[ap_cnt] = has_filter_tcp
				ap_lcnt[ap_cnt] = lc
				for (i = 1; i <= lc; i++) ap_lines[ap_cnt, i] = cur_blk[i]
			}
		}

		# Autohostlist injection matching render_preview.py
		if (autohost == "1" && ap_cnt > 0) {
			target = 0
			for (a = 1; a <= ap_cnt; a++) {
				if (tolower(ap_name[a]) == "domain tls") {
					target = a
					break
				}
			}
			if (target == 0) {
				for (a = 1; a <= ap_cnt; a++) {
					if (ap_gen[a] && ap_ftcp[a]) {
						target = a
						break
					}
				}
			}
			if (target > 0) {
				already = 0
				ins_at = 0
				for (i = 1; i <= ap_lcnt[target]; i++) {
					if (substr(ap_lines[target, i], 1, 16) == "--hostlist-auto=") {
						already = 1
						break
					}
					if (substr(ap_lines[target, i], 1, 11) == "--hostlist=") {
						ins_at = i + 1
					}
				}
				if (!already) {
					hl_arg = "--hostlist-auto=" autohost_file
					old_len = ap_lcnt[target]
					if (ins_at > 0) {
						for (i = old_len; i >= ins_at; i--) {
							ap_lines[target, i + 1] = ap_lines[target, i]
						}
						ap_lines[target, ins_at] = hl_arg
					} else {
						ap_lines[target, old_len + 1] = hl_arg
					}
					ap_lcnt[target] = old_len + 1
				}
			}
		}

		for (a = 1; a <= ap_cnt; a++) {
			b_cnt++
			b_lcnt[b_cnt] = ap_lcnt[a]
			for (i = 1; i <= ap_lcnt[a]; i++) b_lines[b_cnt, i] = ap_lines[a, i]
		}

		# Emit blocks separated strictly by --new
		for (b = 1; b <= b_cnt; b++) {
			if (b > 1) print "--new"
			for (i = 1; i <= b_lcnt[b]; i++) {
				print b_lines[b, i]
			}
		}

		# Compute effective TCP/UDP ports
		reset_csv()
		dedup_csv_add(meta_ports_tcp)
		if (use_ws) dedup_csv_add("443")
		if (game_filter == "tcp" || game_filter == "all") dedup_csv_add(game_tcp)
		if (extra_tcp != "") dedup_csv_add(extra_tcp)
		eff_tcp = csv_out

		reset_csv()
		dedup_csv_add(meta_ports_udp)
		if (game_filter == "udp" || game_filter == "all") dedup_csv_add(game_udp)
		if (extra_udp != "") dedup_csv_add(extra_udp)
		eff_udp = csv_out

		# Check tcp_ts tag
		tcp_ts_req = "0"
		tn = split(meta_tags, tarr, ",")
		for (i = 1; i <= tn; i++) {
			if (tolower(trim(tarr[i])) == "tcp_ts") {
				tcp_ts_req = "1"
				break
			}
		}

		print meta_id > meta_out
		print meta_name > meta_out
		print eff_tcp > meta_out
		print eff_udp > meta_out
		print tcp_ts_req > meta_out
		close(meta_out)
	}' "$_rp_preset_file" > "$_rp_out_args"
}

_z2_render_expert_awk() {
	_re_custom_file="$1"
	_re_out_args="$2"
	_re_out_meta="$3"

	Z2_R_LUA_DIR="$4" \
	Z2_R_LISTS_DIR="$5" \
	Z2_R_FAKES_DIR="$6" \
	Z2_R_AUTOHOST_FILE="$7" \
	Z2_R_GAME_TCP="$8" \
	Z2_R_GAME_UDP="$9" \
	Z2_R_EXTRA_TCP="${10}" \
	Z2_R_EXTRA_UDP="${11}" \
	Z2_R_QNUM="${12}" \
	Z2_R_FWMARK="${13}" \
	Z2_R_DEBUG_LOG="${14}" \
	Z2_R_UID="${15}" \
	Z2_R_META_OUT="$_re_out_meta" \
	awk '
	function ltrim(s) { sub(/^[ \t]+/, "", s); return s }
	function rtrim(s) { sub(/[ \t]+$/, "", s); return s }
	function trim(s) { return rtrim(ltrim(s)) }
	function strip_trailing_slash(s) { sub(/\/+$/, "", s); return s }

	function replace_all(s, find, repl,    out, pos, flen) {
		flen = length(find)
		if (flen == 0) return s
		out = ""
		while ((pos = index(s, find)) > 0) {
			out = out substr(s, 1, pos - 1) repl
			s = substr(s, pos + flen)
		}
		return out s
	}

	function apply_replacements(ln) {
		ln = replace_all(ln, "{{LUA_DIR}}", lua_dir)
		ln = replace_all(ln, "{{FAKES_DIR}}", fakes_dir)
		ln = replace_all(ln, "{{LIST_GENERAL}}", lists_dir "/list-general.txt")
		ln = replace_all(ln, "{{LIST_GOOGLE}}", lists_dir "/list-google.txt")
		ln = replace_all(ln, "{{LIST_EXCLUDE}}", lists_dir "/list-exclude.txt")
		ln = replace_all(ln, "{{IPSET_ALL}}", lists_dir "/ipset-all.txt")
		ln = replace_all(ln, "{{IPSET_EXCLUDE}}", lists_dir "/ipset-exclude.txt")
		ln = replace_all(ln, "{{AUTOHOSTLIST}}", autohost_file)
		ln = replace_all(ln, "{{GAME_FILTER_TCP}}", game_tcp)
		ln = replace_all(ln, "{{GAME_FILTER_UDP}}", game_udp)
		return ln
	}

	function add_ports(kind, csv,    n, i, tok, arr) {
		if (csv == "") return
		n = split(csv, arr, ",")
		for (i = 1; i <= n; i++) {
			tok = trim(arr[i])
			if (tok == "") continue
			if (kind == "tcp") {
				if (!tcp_seen[tok]++) eff_tcp = (eff_tcp == "" ? tok : eff_tcp "," tok)
			} else {
				if (!udp_seen[tok]++) eff_udp = (eff_udp == "" ? tok : eff_udp "," tok)
			}
		}
	}

	BEGIN {
		lua_dir = strip_trailing_slash(ENVIRON["Z2_R_LUA_DIR"])
		lists_dir = strip_trailing_slash(ENVIRON["Z2_R_LISTS_DIR"])
		fakes_dir = strip_trailing_slash(ENVIRON["Z2_R_FAKES_DIR"])
		autohost_file = ENVIRON["Z2_R_AUTOHOST_FILE"]
		game_tcp = trim(ENVIRON["Z2_R_GAME_TCP"])
		game_udp = trim(ENVIRON["Z2_R_GAME_UDP"])
		extra_tcp = ENVIRON["Z2_R_EXTRA_TCP"]
		extra_udp = ENVIRON["Z2_R_EXTRA_UDP"]
		qnum = ENVIRON["Z2_R_QNUM"]
		fwmark = ENVIRON["Z2_R_FWMARK"]
		debug_log = ENVIRON["Z2_R_DEBUG_LOG"]
		uid_opt = ENVIRON["Z2_R_UID"]
		meta_out = ENVIRON["Z2_R_META_OUT"]

		lcnt = 0
		has_qnum = 0
		has_fwmark = 0
		has_uid = 0
		has_debug = 0
		eff_tcp = ""
		eff_udp = ""
		tcp_ts_req = "0"
	}

	{
		raw = $0
		if (NR == 1 && substr(raw, 1, 3) == "\357\273\277") {
			raw = substr(raw, 4)
		}
		sub(/\r$/, "", raw)
		ln = trim(raw)
		if (ln == "" || substr(ln, 1, 1) == "#") next
		ln = apply_replacements(ln)
		lines[++lcnt] = ln
		if (substr(ln, 1, 7) == "--qnum=") has_qnum = 1
		if (substr(ln, 1, 9) == "--fwmark=") has_fwmark = 1
		if (substr(ln, 1, 6) == "--uid=" || substr(ln, 1, 7) == "--user=") has_uid = 1
		if (substr(ln, 1, 8) == "--debug=") has_debug = 1
		if (substr(ln, 1, 13) == "--filter-tcp=") add_ports("tcp", substr(ln, 14))
		if (substr(ln, 1, 13) == "--filter-udp=") add_ports("udp", substr(ln, 14))
		if (index(ln, "tcp_ts") > 0) tcp_ts_req = "1"
	}

	END {
		if (qnum != "" && !has_qnum) print "--qnum=" qnum
		if (fwmark != "" && !has_fwmark) print "--fwmark=" fwmark
		if (uid_opt != "" && !has_uid) print "--uid=" uid_opt
		if (debug_log == "1" && !has_debug) print "--debug=syslog"
		for (i = 1; i <= lcnt; i++) {
			print lines[i]
		}

		add_ports("tcp", extra_tcp)
		add_ports("udp", extra_udp)

		print "custom" > meta_out
		print "Custom (Expert)" > meta_out
		print eff_tcp > meta_out
		print eff_udp > meta_out
		print tcp_ts_req > meta_out
		close(meta_out)
	}' "$_re_custom_file" > "$_re_out_args"
}

z2_render() {
	out_args="${1:-$Z2_RUN_DIR/args.conf}"
	out_ports="${2:-$Z2_RUN_DIR/ports.env}"

	mode="$(z2_uci_get main mode preset)"
	preset_id="$(z2_uci_get main preset general_ALT13)"
	autohostlist="$(z2_uci_get main autohostlist 0)"
	debug_log="$(z2_uci_get main debug_log 0)"
	if [ -r "$Z2_RUN_DIR/debug_until" ]; then
		_zr_until="$(cat "$Z2_RUN_DIR/debug_until")"
		if z2_is_uint "$_zr_until" && [ "$_zr_until" -gt "$(date +%s)" ]; then
			debug_log=1
		fi
	fi

	game_filter="$(z2_uci_get flowseal game_filter disabled)"
	game_ports_tcp="$(z2_uci_get flowseal game_ports_tcp 1024-65535)"
	game_ports_udp="$(z2_uci_get flowseal game_ports_udp 1024-65535)"
	ipset_mode="$(z2_uci_get flowseal ipset_mode none)"
	youtube_ws="$(z2_uci_get flowseal youtube_ws disabled)"
	active_discord="$(z2_uci_get flowseal active_fake_discord ACTIVE_DISCORD_UDP)"
	active_game="$(z2_uci_get flowseal active_fake_game ACTIVE_GAME_UDP)"

	extra_ports_tcp="$(z2_uci_get network extra_ports_tcp '')"
	extra_ports_udp="$(z2_uci_get network extra_ports_udp '')"

	case "$game_filter" in
		disabled|tcp|udp|all) ;;
		*)
			printf 'render.sh: invalid game_filter: %s\n' "$game_filter" >&2
			return 1
			;;
	esac
	case "$ipset_mode" in
		none|loaded|any) ;;
		*)
			printf 'render.sh: invalid ipset_mode: %s\n' "$ipset_mode" >&2
			return 1
			;;
	esac
	case "$youtube_ws" in
		disabled|ws-disorder|ws-disorder2|ws-fake) ;;
		*)
			printf 'render.sh: invalid youtube_ws: %s\n' "$youtube_ws" >&2
			return 1
			;;
	esac

	lua_dir="$(z2_find_lua_dir)"
	lists_dir="${Z2_LISTS_DIR:-$Z2_RUN_DIR/lists}"
	fakes_dir="${Z2_FAKES_DIR:-$Z2_SHARE_DIR/fakes}"
	autohostlist_file="${Z2_AUTOHOSTLIST_FILE:-$Z2_ETC_DIR/lists/autohostlist.txt}"

	args_dir="${out_args%/*}"
	ports_dir="${out_ports%/*}"
	[ "$args_dir" != "$out_args" ] && mkdir -p "$args_dir"
	[ "$ports_dir" != "$out_ports" ] && mkdir -p "$ports_dir"

	_zr_tmp_args="${out_args}.tmp.$$"
	_zr_tmp_ports="${out_ports}.tmp.$$"
	_zr_tmp_meta="${out_ports}.meta.$$"

	case "$mode" in
		preset)
			preset_file="$(z2_find_preset "$preset_id")" || {
				printf 'render.sh: preset not found: %s\n' "$preset_id" >&2
				return 1
			}
			if ! _z2_render_preset_awk \
				"$preset_file" "$_zr_tmp_args" "$_zr_tmp_meta" \
				"$lua_dir" "$lists_dir" "$fakes_dir" "$autohostlist_file" \
				"$game_filter" "$game_ports_tcp" "$game_ports_udp" \
				"$ipset_mode" "$youtube_ws" "$autohostlist" \
				"$extra_ports_tcp" "$extra_ports_udp" \
				"$Z2_QNUM" "$Z2_FWMARK" "$debug_log" "$Z2_UID"
			then
				rm -f "$_zr_tmp_args" "$_zr_tmp_ports" "$_zr_tmp_meta"
				return 1
			fi
			;;
		expert)
			custom_file="$Z2_ETC_DIR/custom.profile"
			if [ ! -f "$custom_file" ]; then
				printf 'render.sh: expert profile not found: %s\n' "$custom_file" >&2
				return 1
			fi
			if ! _z2_render_expert_awk \
				"$custom_file" "$_zr_tmp_args" "$_zr_tmp_meta" \
				"$lua_dir" "$lists_dir" "$fakes_dir" "$autohostlist_file" \
				"$game_ports_tcp" "$game_ports_udp" \
				"$extra_ports_tcp" "$extra_ports_udp" \
				"$Z2_QNUM" "$Z2_FWMARK" "$debug_log" "$Z2_UID"
			then
				rm -f "$_zr_tmp_args" "$_zr_tmp_ports" "$_zr_tmp_meta"
				return 1
			fi
			;;
		*)
			printf 'render.sh: invalid mode: %s\n' "$mode" >&2
			return 1
			;;
	esac

	if grep -qE '\{\{[[:alnum:]_]+\}\}' "$_zr_tmp_args" || [ ! -s "$_zr_tmp_meta" ]; then
		printf 'render.sh: incomplete preset or unresolved placeholder\n' >&2
		rm -f "$_zr_tmp_args" "$_zr_tmp_meta"
		return 1
	fi
	meta_id="$(awk 'NR == 1 { print; exit }' "$_zr_tmp_meta")"
	meta_name="$(awk 'NR == 2 { print; exit }' "$_zr_tmp_meta")"
	eff_tcp="$(awk 'NR == 3 { print; exit }' "$_zr_tmp_meta")"
	eff_udp="$(awk 'NR == 4 { print; exit }' "$_zr_tmp_meta")"
	tcp_ts_req="$(awk 'NR == 5 { print; exit }' "$_zr_tmp_meta")"
	rm -f "$_zr_tmp_meta"

	if [ "$mode" = "preset" ]; then
		[ -n "$meta_id" ] || meta_id="$preset_id"
		[ -n "$meta_name" ] || meta_name="$meta_id"
	fi
	[ "$tcp_ts_req" = "1" ] || tcp_ts_req="0"

	{
		printf 'PORTS_TCP=%s\n' "$(z2_sh_quote "$eff_tcp")"
		printf 'PORTS_UDP=%s\n' "$(z2_sh_quote "$eff_udp")"
		printf 'PRESET_ID=%s\n' "$(z2_sh_quote "$meta_id")"
		printf 'PRESET_NAME=%s\n' "$(z2_sh_quote "$meta_name")"
		printf 'TCP_TS_REQUIRED=%s\n' "$(z2_sh_quote "$tcp_ts_req")"
		printf 'ACTIVE_FAKE_DISCORD=%s\n' "$(z2_sh_quote "$active_discord")"
		printf 'ACTIVE_FAKE_GAME=%s\n' "$(z2_sh_quote "$active_game")"
	} > "$_zr_tmp_ports" || {
		rm -f "$_zr_tmp_args" "$_zr_tmp_ports"
		return 1
	}

	mv -f "$_zr_tmp_args" "$out_args" || { rm -f "$_zr_tmp_args" "$_zr_tmp_ports"; return 1; }
	mv -f "$_zr_tmp_ports" "$out_ports" || { rm -f "$_zr_tmp_ports"; return 1; }
	return 0
}

z2_validate() {
	args_conf="$1"
	ports_env="${2:-}"

	if [ -z "$args_conf" ] || [ ! -f "$args_conf" ]; then
		printf 'validate: args file not found: %s\n' "$args_conf" >&2
		return 1
	fi
	if [ ! -x "$Z2_NFQWS2" ] && ! command -v "$Z2_NFQWS2" >/dev/null 2>&1; then
		printf 'validate: nfqws2 binary not executable: %s\n' "$Z2_NFQWS2" >&2
		return 1
	fi

	active_discord=""
	active_game=""
	if [ -n "$ports_env" ] && [ -r "$ports_env" ]; then
		# shellcheck disable=SC1090
		active_discord="$(
			ACTIVE_FAKE_DISCORD=""
			. "$ports_env" >/dev/null 2>&1 || true
			printf '%s' "$ACTIVE_FAKE_DISCORD"
		)"
		# shellcheck disable=SC1090
		active_game="$(
			ACTIVE_FAKE_GAME=""
			. "$ports_env" >/dev/null 2>&1 || true
			printf '%s' "$ACTIVE_FAKE_GAME"
		)"
	fi
	[ -n "$active_discord" ] || active_discord="$(z2_uci_get flowseal active_fake_discord ACTIVE_DISCORD_UDP)"
	[ -n "$active_game" ] || active_game="$(z2_uci_get flowseal active_fake_game ACTIVE_GAME_UDP)"

	dry_conf="${args_conf}.dry.$$"
	lua_conf="${args_conf}.lua.$$"
	out_tmp="${args_conf}.out.$$"
	err_tmp="${args_conf}.err.$$"

	# Check 1: CLI --dry-run (@file MUST be the only CLI argument)
	# nfqws2 still attempts droproot()/setgroups() in --dry-run when --uid/--user is present,
	# so strip those flags only when validating as non-root.
	strip_uid=0
	if [ "$(id -u 2>/dev/null || echo 1)" -ne 0 ]; then
		strip_uid=1
	fi
	{
		printf '%s\n' '--dry-run'
		Z2_V_STRIP_UID="$strip_uid" awk '{
			sub(/\r$/, "")
			if ($0 == "--dry-run" || $0 == "--interpreter") next
			if (ENVIRON["Z2_V_STRIP_UID"] == "1" && (substr($0, 1, 6) == "--uid=" || substr($0, 1, 7) == "--user=")) next
			print
		}' "$args_conf"
	} > "$dry_conf" || {
		rm -f "$dry_conf" "$lua_conf" "$out_tmp" "$err_tmp"
		return 1
	}

	if ! "$Z2_NFQWS2" "@${dry_conf}" >"$out_tmp" 2>"$err_tmp"; then
		printf 'validate: nfqws2 --dry-run failed:\n' >&2
		cat "$err_tmp" >&2
		rm -f "$dry_conf" "$lua_conf" "$out_tmp" "$err_tmp"
		return 1
	fi

	# Check 2: Lua init check via --interpreter
	has_lua=0
	{
		printf '%s\n' '--interpreter'
		awk '{
			sub(/\r$/, "")
			if ($0 ~ /^--(blob|lua-init)=/) print
		}' "$args_conf"
	} > "$lua_conf" || {
		rm -f "$dry_conf" "$lua_conf" "$out_tmp" "$err_tmp"
		return 1
	}

	if awk 'NR > 1 { found = 1; exit } END { exit (found ? 0 : 1) }' "$lua_conf"; then
		has_lua=1
	fi

	if [ "$has_lua" -eq 1 ]; then
		if ! ZAPRET2_FAKES_USER_DIR="$Z2_ETC_DIR/fakes" \
			ZAPRET2_FAKES_PRESET_DIR="$Z2_ETC_DIR/presets/fakes" \
			ZAPRET2_FAKES_SYS_DIR="$Z2_SHARE_DIR/fakes" \
			ZAPRET2_ACTIVE_DISCORD="$active_discord" \
			ZAPRET2_ACTIVE_GAME="$active_game" \
			"$Z2_NFQWS2" "@${lua_conf}" >"$out_tmp" 2>"$err_tmp"
		then
			printf 'validate: nfqws2 --interpreter Lua check failed:\n' >&2
			cat "$err_tmp" >&2
			rm -f "$dry_conf" "$lua_conf" "$out_tmp" "$err_tmp"
			return 1
		fi
	fi

	rm -f "$dry_conf" "$lua_conf" "$out_tmp" "$err_tmp"
	return 0
}
