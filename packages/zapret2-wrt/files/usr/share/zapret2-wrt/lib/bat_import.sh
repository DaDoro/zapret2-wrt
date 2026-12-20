# Flowseal 2.0+ .bat strategy importer for zapret2-wrt (POSIX sh / BusyBox ash / BusyBox awk)

_z2_bat_is_valid_id() {
	case "${1:-}" in
		''|*[!A-Za-z0-9_-]*) return 1 ;;
		*) return 0 ;;
	esac
}

_z2_bat_make_temp_uci() {
	_zbm_out="$1"
	_zbm_mode="$2"
	_zbm_preset="${3:-}"
	_zbm_src=""
	if [ -n "${Z2_UCI_FILE:-}" ] && [ -r "$Z2_UCI_FILE" ]; then
		_zbm_src="$Z2_UCI_FILE"
	elif [ -r "$Z2_CONFIG_FILE" ]; then
		_zbm_src="$Z2_CONFIG_FILE"
	fi

	if [ -n "$_zbm_src" ]; then
		Z2_BM_MODE="$_zbm_mode" Z2_BM_PRESET="$_zbm_preset" awk '
		function ltrim(s) { sub(/^[ \t]+/, "", s); return s }
		function rtrim(s) { sub(/[ \t]+$/, "", s); return s }
		function sh_q(s) { gsub(/\047/, "\047\\\047\047", s); return "\047" s "\047" }
		BEGIN {
			mode = ENVIRON["Z2_BM_MODE"]
			preset = ENVIRON["Z2_BM_PRESET"]
			in_main = 0
			saw_main = 0
			wrote_mode = 0
			wrote_preset = 0
		}
		{
			raw = $0
			sub(/\r$/, "", raw)
			t = rtrim(ltrim(raw))
			if (t ~ /^config[ \t]+/) {
				if (in_main) {
					if (!wrote_mode) { print "\toption mode " sh_q(mode); wrote_mode = 1 }
					if (preset != "" && !wrote_preset) { print "\toption preset " sh_q(preset); wrote_preset = 1 }
				}
				in_main = (t ~ /^config[ \t]+[^ \t]+[ \t]+(\047main\047|"main"|main)[ \t]*$/)
				if (in_main) saw_main = 1
				print raw
				next
			}
			if (in_main && t ~ /^option[ \t]+(\047mode\047|"mode"|mode)[ \t]+/) {
				if (!wrote_mode) { print "\toption mode " sh_q(mode); wrote_mode = 1 }
				next
			}
			if (in_main && preset != "" && t ~ /^option[ \t]+(\047preset\047|"preset"|preset)[ \t]+/) {
				if (!wrote_preset) { print "\toption preset " sh_q(preset); wrote_preset = 1 }
				next
			}
			print raw
		}
		END {
			if (in_main) {
				if (!wrote_mode) print "\toption mode " sh_q(mode)
				if (preset != "" && !wrote_preset) print "\toption preset " sh_q(preset)
			} else if (!saw_main) {
				print "config zapret2 \047main\047"
				print "\toption mode " sh_q(mode)
				if (preset != "") print "\toption preset " sh_q(preset)
			}
		}' "$_zbm_src" > "$_zbm_out"
	else
		{
			printf "config zapret2 'main'\n"
			printf '\toption mode %s\n' "$(z2_sh_quote "$_zbm_mode")"
			if [ -n "$_zbm_preset" ]; then
				printf '\toption preset %s\n' "$(z2_sh_quote "$_zbm_preset")"
			fi
		} > "$_zbm_out"
	fi
}

_z2_bat_parse_awk() {
	_zbp_file="$1"
	_zbp_source="$2"
	_zbp_name="$3"
	_zbp_id="$4"
	_zbp_format="$5"

	Z2_BAT_SOURCE="$_zbp_source" \
	Z2_BAT_NAME="$_zbp_name" \
	Z2_BAT_ID="$_zbp_id" \
	Z2_BAT_FORMAT="$_zbp_format" \
	awk '
	function ltrim(s) { sub(/^[ \t]+/, "", s); return s }
	function rtrim(s) { sub(/[ \t]+$/, "", s); return s }
	function trim(s) { return rtrim(ltrim(s)) }

	function strip_quotes(s,    out, i, c) {
		out = ""
		for (i = 1; i <= length(s); i++) {
			c = substr(s, i, 1)
			if (c != "\"") out = out c
		}
		return out
	}

	function replace_bs_to_slash(s,    out, i, c) {
		out = ""
		for (i = 1; i <= length(s); i++) {
			c = substr(s, i, 1)
			out = out (c == "\\" ? "/" : c)
		}
		return out
	}

	function lstrip_slashes(s,    i, c) {
		i = 1
		while (i <= length(s)) {
			c = substr(s, i, 1)
			if (c != "\\" && c != "/") break
			i++
		}
		return substr(s, i)
	}

	function is_alnum(c) {
		return index("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789", c) > 0
	}

	function make_preset_id(stem,    out, i, c, in_sep) {
		out = ""
		in_sep = 1
		for (i = 1; i <= length(stem); i++) {
			c = substr(stem, i, 1)
			if (is_alnum(c)) {
				if (in_sep && out != "") out = out "_"
				out = out c
				in_sep = 0
			} else {
				in_sep = 1
			}
		}
		return out
	}

	function normalize_stem(filename,    s, i, c, last_sep) {
		last_sep = 0
		for (i = 1; i <= length(filename); i++) {
			c = substr(filename, i, 1)
			if (c == "/" || c == "\\") last_sep = i
		}
		s = substr(filename, last_sep + 1)
		if (length(s) >= 4 && tolower(substr(s, length(s) - 3)) == ".bat") {
			s = substr(s, 1, length(s) - 4)
		}
		return s
	}

	function json_esc(s,    out, i, c) {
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
			else if (c in ctrl_map) out = out ctrl_map[c]
			else out = out c
		}
		return out
	}

	function escape_dquotes(s,    out, i, c) {
		out = ""
		for (i = 1; i <= length(s); i++) {
			c = substr(s, i, 1)
			if (c == "\"") out = out "\\\""
			else out = out c
		}
		return out
	}

	function format_flag_value(flag, value, force_quote) {
		if (force_quote || value ~ /[ \t\r\n]/) {
			return flag "=\"" escape_dquotes(value) "\""
		}
		return flag "=" value
	}

	function split_flag_value(tok,    eq) {
		if (substr(tok, 1, 2) == "--" && (eq = index(tok, "=")) > 0) {
			SF_FLAG = substr(tok, 1, eq - 1)
			SF_VAL = strip_quotes(substr(tok, eq + 1))
			SF_HAS_VAL = 1
		} else {
			SF_FLAG = tok
			SF_VAL = ""
			SF_HAS_VAL = 0
		}
	}

	function replace_ci(s, find_lower, repl,    flen, out, pos, ls) {
		flen = length(find_lower)
		if (flen == 0) return s
		out = ""
		while ((pos = index(tolower(s), find_lower)) > 0) {
			out = out substr(s, 1, pos - 1) repl
			s = substr(s, pos + flen)
		}
		return out s
	}

	function replace_var_prefix(s, var_lower, placeholder,    vlen, out, pos, rest, c, changed) {
		vlen = length(var_lower)
		out = ""
		changed = 0
		while ((pos = index(tolower(s), var_lower)) > 0) {
			changed = 1
			out = out substr(s, 1, pos - 1) placeholder "/"
			rest = substr(s, pos + vlen)
			while (length(rest) > 0) {
				c = substr(rest, 1, 1)
				if (c == "\\" || c == "/") rest = substr(rest, 2)
				else break
			}
			s = rest
		}
		if (!changed) return s
		return replace_bs_to_slash(out s)
	}

	function rewrite_var_paths(val) {
		if (index(tolower(val), "%bin%") > 0) {
			val = replace_var_prefix(val, "%bin%", "{{FAKES_DIR}}")
		}
		if (index(tolower(val), "%lists%") > 0) {
			val = replace_var_prefix(val, "%lists%", "{{LISTS_DIR}}")
		}
		if (index(tolower(val), "%lua%") > 0) {
			val = replace_var_prefix(val, "%lua%", "{{LUA_DIR}}")
		}
		return val
	}

	function is_comment_line(line,    t, tl) {
		t = ltrim(line)
		if (substr(t, 1, 2) == "::") return 1
		tl = tolower(t)
		if (tl == "rem" || substr(tl, 1, 4) == "rem " || substr(tl, 1, 4) == "rem\t") return 1
		return 0
	}

	function find_winws2_end(line,    ll, offset, pos, prev_c, after_pos, next_c, matched_end) {
		ll = tolower(line)
		offset = 0
		while (1) {
			pos = index(ll, "winws2")
			if (pos == 0) return 0
			# Check left boundary
			if (pos > 1) {
				prev_c = substr(ll, pos - 1, 1)
				if (is_alnum(prev_c) || prev_c == "_" || prev_c == "-") {
					offset += pos + 5
					ll = substr(ll, pos + 6)
					continue
				}
			}
			# Match winws2.exe or standalone winws2
			after_pos = pos + 6
			if (substr(ll, after_pos, 4) == ".exe") {
				after_pos += 4
				if (substr(ll, after_pos, 1) == "\"") after_pos++
				return offset + after_pos - 1
			}
			next_c = substr(ll, after_pos, 1)
			if (next_c == "" || next_c == " " || next_c == "\t" || next_c == "\"") {
				if (next_c == "\"") after_pos++
				return offset + after_pos - 1
			}
			offset += pos + 5
			ll = substr(ll, pos + 6)
		}
	}

	function extract_ports(kind, val,    n, i, arr, p, pl) {
		n = split(val, arr, ",")
		for (i = 1; i <= n; i++) {
			p = trim(arr[i])
			if (p == "") continue
			pl = tolower(p)
			if (pl == "%gamefiltertcp%" || pl == "%gamefilterudp%" || pl == "%gamefilter%") continue
			if (kind == "tcp") {
				if (!seen_tcp[p]++) {
					ports_tcp = (ports_tcp == "" ? p : ports_tcp "," p)
				}
			} else {
				if (!seen_udp[p]++) {
					ports_udp = (ports_udp == "" ? p : ports_udp "," p)
				}
			}
		}
	}

	function rewrite_token(tok, block_key,    fl, val, ref, rel, lrel, dkey, repl, gf_repl) {
		split_flag_value(tok)
		if (!SF_HAS_VAL) return tok
		fl = tolower(SF_FLAG)
		val = SF_VAL

		# --lua-init handling
		if (fl == "--lua-init") {
			if (substr(val, 1, 1) == "@") {
				ref = substr(val, 2)
				if (tolower(substr(ref, 1, 5)) == "%lua%") {
					rel = replace_bs_to_slash(lstrip_slashes(substr(ref, 6)))
					if (tolower(rel) == "blobs.lua") {
						return "--lua-init=@{{LUA_DIR}}/blobs-loader.lua"
					}
					return "--lua-init=@{{LUA_DIR}}/" rel
				}
				return "--lua-init=@" replace_bs_to_slash(ref)
			}
			return format_flag_value(SF_FLAG, val, 1)
		}

		# Paired system + user list files
		if (fl == "--hostlist" || fl == "--hostlist-exclude" || fl == "--ipset" || fl == "--ipset-exclude") {
			if (tolower(substr(val, 1, 7)) == "%lists%") {
				rel = replace_bs_to_slash(lstrip_slashes(substr(val, 8)))
				lrel = tolower(rel)
				dkey = ""
				repl = ""
				if (fl == "--hostlist" && (lrel == "list-general.txt" || lrel == "list-general-user.txt")) {
					repl = "--hostlist={{LIST_GENERAL}}"; dkey = "hostlist:general"
				} else if (fl == "--hostlist" && (lrel == "list-google.txt" || lrel == "list-google-user.txt")) {
					repl = "--hostlist={{LIST_GOOGLE}}"; dkey = "hostlist:google"
				} else if (fl == "--hostlist-exclude" && (lrel == "list-exclude.txt" || lrel == "list-exclude-user.txt")) {
					repl = "--hostlist-exclude={{LIST_EXCLUDE}}"; dkey = "hostlist-exclude:exclude"
				} else if (fl == "--ipset-exclude" && (lrel == "ipset-exclude.txt" || lrel == "ipset-exclude-user.txt")) {
					repl = "--ipset-exclude={{IPSET_EXCLUDE}}"; dkey = "ipset-exclude:exclude"
				} else if (fl == "--ipset" && lrel == "ipset-all.txt") {
					repl = "#ipset_loaded:--ipset={{IPSET_ALL}}"; dkey = "ipset:all"
				}
				if (dkey != "") {
					if (seen_dedup[block_key SUBSEP dkey]++) return ""
					return repl
				}
				return format_flag_value(SF_FLAG, "{{LISTS_DIR}}/" rel, 0)
			}
		}

		# GameFilter variables
		if (index(tolower(val), "%gamefiltertcp%") > 0) {
			val = replace_ci(val, "%gamefiltertcp%", "{{GAME_FILTER_TCP}}")
		}
		if (index(tolower(val), "%gamefilterudp%") > 0) {
			val = replace_ci(val, "%gamefilterudp%", "{{GAME_FILTER_UDP}}")
		}
		if (index(tolower(val), "%gamefilter%") > 0) {
			gf_repl = (fl == "--filter-tcp" ? "{{GAME_FILTER_TCP}}" : "{{GAME_FILTER_UDP}}")
			val = replace_ci(val, "%gamefilter%", gf_repl)
		}

		# Other %BIN% / %LISTS% / %LUA% references
		val = rewrite_var_paths(val)
		return format_flag_value(SF_FLAG, val, 0)
	}

	BEGIN {
		for (k = 1; k <= 31; k++) {
			if (k == 8 || k == 9 || k == 10 || k == 12 || k == 13) continue
			ctrl_map[sprintf("%c", k)] = sprintf("\\u%04x", k)
		}

		src_arg = ENVIRON["Z2_BAT_SOURCE"]
		opt_name = ENVIRON["Z2_BAT_NAME"]
		opt_id = ENVIRON["Z2_BAT_ID"]
		out_format = ENVIRON["Z2_BAT_FORMAT"]

		nlines = 0
		ports_tcp = ""
		ports_udp = ""
		supports_ws = 0
	}

	{
		raw = $0
		if (NR == 1 && substr(raw, 1, 3) == "\357\273\277") {
			raw = substr(raw, 4)
		}
		gsub(/\r/, "", raw)
		nlines++
		lines[nlines] = raw
	}

	END {
		if (nlines == 0) {
			print "bat_import: empty input" > "/dev/stderr"
			exit 1
		}

		# 1. Locate winws2 invocation
		start_idx = 0
		winws_end = 0
		for (i = 1; i <= nlines; i++) {
			if (is_comment_line(lines[i])) continue
			wpos = find_winws2_end(lines[i])
			if (wpos > 0) {
				start_idx = i
				winws_end = wpos
				break
			}
		}

		if (start_idx == 0) {
			print "bat_import: no winws2 invocation found in .bat input" > "/dev/stderr"
			exit 1
		}

		# 2. Join ^-continued lines including blank lines immediately after ^
		after_exe = substr(lines[start_idx], winws_end + 1)
		cmdline = ""
		need_cont = 0
		for (idx = start_idx; idx <= nlines; idx++) {
			if (idx == start_idx) {
				cur = after_exe
			} else {
				cur = lines[idx]
			}
			cur_r = rtrim(cur)
			if (trim(cur_r) == "") {
				if (idx == start_idx) {
					need_cont = 1
					continue
				}
				if (need_cont) continue
				break
			}
			if (substr(cur_r, length(cur_r), 1) == "^") {
				piece = trim(substr(cur_r, 1, length(cur_r) - 1))
				if (piece != "") {
					cmdline = (cmdline == "" ? piece : cmdline " " piece)
				}
				need_cont = 1
			} else {
				piece = trim(cur_r)
				if (piece != "") {
					cmdline = (cmdline == "" ? piece : cmdline " " piece)
				}
				need_cont = 0
				break
			}
		}

		# 3. Tokenize preserving double-quoted substrings
		ntoks = 0
		in_q = 0
		buf = ""
		clen = length(cmdline)
		for (i = 1; i <= clen; i++) {
			ch = substr(cmdline, i, 1)
			if (ch == "\"") {
				in_q = !in_q
				buf = buf ch
			} else if ((ch == " " || ch == "\t" || ch == "\n" || ch == "\r") && !in_q) {
				if (buf != "") {
					toks[++ntoks] = buf
					buf = ""
				}
			} else {
				buf = buf ch
			}
		}
		if (buf != "") toks[++ntoks] = buf

		# 4. Extract --wf-* ports, detect YouTubeWS placeholders, filter tokens
		nftoks = 0
		for (i = 1; i <= ntoks; i++) {
			tok = toks[i]
			tl = tolower(tok)
			if (tl == "%youtubewsoptions%" || tl == "%youtubewsprofile%") {
				supports_ws = 1
				continue
			}
			split_flag_value(tok)
			fl = tolower(SF_FLAG)
			if (substr(fl, 1, 5) == "--wf-") {
				if (SF_HAS_VAL) {
					if (fl == "--wf-tcp-out") extract_ports("tcp", SF_VAL)
					else if (fl == "--wf-udp-out") extract_ports("udp", SF_VAL)
				}
				continue
			}
			ftoks[++nftoks] = tok
		}

		# 5. Split remaining tokens on --new
		nchunks = 0
		cur_len = 0
		for (i = 1; i <= nftoks; i++) {
			if (tolower(ftoks[i]) == "--new") {
				if (cur_len > 0) {
					nchunks++
					ch_len[nchunks] = cur_len
					for (j = 1; j <= cur_len; j++) ch_tok[nchunks, j] = cur_toks[j]
					cur_len = 0
				}
			} else {
				cur_len++
				cur_toks[cur_len] = ftoks[i]
			}
		}
		if (cur_len > 0) {
			nchunks++
			ch_len[nchunks] = cur_len
			for (j = 1; j <= cur_len; j++) ch_tok[nchunks, j] = cur_toks[j]
		}

		# 6. Split [global] before first --template= or --name= in chunk 1
		g_raw_len = 0
		nblocks = 0
		if (nchunks >= 1) {
			split_at = 0
			for (j = 1; j <= ch_len[1]; j++) {
				split_flag_value(ch_tok[1, j])
				fl = tolower(SF_FLAG)
				if (fl == "--template" || fl == "--name") {
					split_at = j
					break
				}
			}
			if (split_at > 0) {
				for (j = 1; j < split_at; j++) g_raw[++g_raw_len] = ch_tok[1, j]
				nblocks++
				b_raw_len[nblocks] = 0
				for (j = split_at; j <= ch_len[1]; j++) {
					b_raw_len[nblocks]++
					b_raw[nblocks, b_raw_len[nblocks]] = ch_tok[1, j]
				}
			} else {
				for (j = 1; j <= ch_len[1]; j++) g_raw[++g_raw_len] = ch_tok[1, j]
			}
			for (c = 2; c <= nchunks; c++) {
				nblocks++
				b_raw_len[nblocks] = ch_len[c]
				for (j = 1; j <= ch_len[c]; j++) b_raw[nblocks, j] = ch_tok[c, j]
			}
		}

		# 7. Rewrite global, template, and profile blocks
		g_cnt = 0
		all_text = ""
		for (j = 1; j <= g_raw_len; j++) {
			rw = rewrite_token(g_raw[j], "global")
			if (rw != "") {
				g_cnt++
				g_out[g_cnt] = rw
				all_text = (all_text == "" ? rw : all_text "\n" rw)
			}
		}

		t_cnt = 0
		p_cnt = 0
		p_fallback = 0
		for (b = 1; b <= nblocks; b++) {
			has_tmpl = 0
			has_prof = 0
			tname = ""
			pname = ""
			for (j = 1; j <= b_raw_len[b]; j++) {
				split_flag_value(b_raw[b, j])
				fl = tolower(SF_FLAG)
				if (fl == "--template" && SF_HAS_VAL) {
					has_tmpl = 1
					tname = SF_VAL
					break
				}
				if (fl == "--name" && SF_HAS_VAL) {
					has_prof = 1
					pname = SF_VAL
				}
			}

			lc = 0
			bkey = "blk" b
			joined = ""
			for (j = 1; j <= b_raw_len[b]; j++) {
				rw = rewrite_token(b_raw[b, j], bkey)
				if (rw != "") {
					lc++
					blk_lines[lc] = rw
					joined = (joined == "" ? rw : joined "\n" rw)
					all_text = (all_text == "" ? rw : all_text "\n" rw)
				}
			}
			if (lc == 0) continue

			if (has_tmpl) {
				t_cnt++
				t_name[t_cnt] = tname
				t_lcnt[t_cnt] = lc
				for (j = 1; j <= lc; j++) t_line[t_cnt, j] = blk_lines[j]
			} else {
				if (!has_prof) {
					p_fallback++
					pname = "profile_" p_fallback
				}
				# Classify when= condition (game_tcp/game_udp BEFORE ipset!=none!)
				when = ""
				if (index(joined, "{{GAME_FILTER_TCP}}") > 0) {
					when = "game_tcp"
				} else if (index(joined, "{{GAME_FILTER_UDP}}") > 0) {
					when = "game_udp"
				} else if (index(joined, "#ipset_loaded:--ipset={{IPSET_ALL}}") > 0) {
					when = "ipset!=none"
				}
				p_cnt++
				p_name[p_cnt] = pname
				p_when[p_cnt] = when
				p_lcnt[p_cnt] = lc
				for (j = 1; j <= lc; j++) p_line[p_cnt, j] = blk_lines[j]
			}
		}

		if (p_cnt == 0) {
			print "bat_import: no profiles produced from .bat input" > "/dev/stderr"
			exit 1
		}

		# 8. Derive source, stem, display name, and deterministic ID
		if (src_arg == "-") {
			source_name = "stdin"
			if (opt_name != "") {
				stem = opt_name
			} else {
				stem = "custom_import"
			}
		} else {
			source_name = src_arg
			# Keep basename only
			last_sep = 0
			for (i = 1; i <= length(source_name); i++) {
				c = substr(source_name, i, 1)
				if (c == "/" || c == "\\") last_sep = i
			}
			source_name = substr(source_name, last_sep + 1)
			stem = normalize_stem(source_name)
		}

		if (opt_name != "") {
			disp_name = opt_name
		} else if (src_arg == "-" && opt_id != "") {
			disp_name = opt_id
		} else {
			disp_name = stem
		}

		if (opt_id != "") {
			preset_id = opt_id
		} else {
			preset_id = make_preset_id(stem)
			if (preset_id == "") preset_id = "custom_import"
		}

		# 9. Compute sorted unique tags
		all_lc = tolower(all_text)
		stem_lc = tolower(stem " " disp_name)
		ntags = 0
		if (index(all_lc, "tcp_seq=") > 0 || index(all_lc, "tcp_ack=") > 0 || index(all_lc, "badseq") > 0) tags[++ntags] = "badseq"
		if (index(all_lc, "badsum") > 0) tags[++ntags] = "badsum"
		if (index(stem_lc, "exp") > 0) tags[++ntags] = "experimental"
		if (index(all_lc, "fakedsplit") > 0) tags[++ntags] = "fakedsplit"
		if (index(all_lc, "hostfakesplit") > 0) tags[++ntags] = "hostfakesplit"
		if (index(all_lc, "ip_id=zero") > 0) tags[++ntags] = "ip_id_zero"
		if (index(all_lc, "multidisorder") > 0) tags[++ntags] = "multidisorder"
		if (index(all_lc, "multisplit") > 0) tags[++ntags] = "multisplit"
		if (index(all_lc, "quic_upgrade") > 0) tags[++ntags] = "quic_upgrade"
		if (index(all_lc, "seqovl=") > 0) tags[++ntags] = "seqovl"
		tcp_ts_req = 0
		if (index(all_lc, "tcp_ts=") > 0) {
			tags[++ntags] = "tcp_ts"
			tcp_ts_req = 1
		}
		if (index(all_lc, "udplen") > 0) tags[++ntags] = "udplen"

		tags_csv = ""
		for (i = 1; i <= ntags; i++) {
			tags_csv = (tags_csv == "" ? tags[i] : tags_csv "," tags[i])
		}

		# 10. Format output
		if (out_format == "custom_raw") {
			for (i = 1; i <= g_cnt; i++) {
				if (substr(g_out[i], 1, 7) == "--qnum=") continue
				print g_out[i]
			}
			emitted = 0
			for (t = 1; t <= t_cnt; t++) {
				if (emitted > 0) print "--new"
				for (j = 1; j <= t_lcnt[t]; j++) {
					ln = t_line[t, j]
					if (substr(ln, 1, 14) == "#ipset_loaded:") continue
					print ln
				}
				emitted++
			}
			for (p = 1; p <= p_cnt; p++) {
				if (p_when[p] == "ipset!=none") continue
				if (emitted > 0) print "--new"
				for (j = 1; j <= p_lcnt[p]; j++) {
					ln = p_line[p, j]
					if (substr(ln, 1, 14) == "#ipset_loaded:") continue
					print ln
				}
				emitted++
			}
			exit 0
		}

		ws_str = (supports_ws ? "true" : "false")
		ts_str = (tcp_ts_req ? "true" : "false")

		preset_text = "# zapret2-wrt preset v1\n"
		preset_text = preset_text "# id: " preset_id "\n"
		preset_text = preset_text "# name: " disp_name "\n"
		preset_text = preset_text "# source: " source_name "\n"
		preset_text = preset_text "# ports_tcp: " ports_tcp "\n"
		preset_text = preset_text "# ports_udp: " ports_udp "\n"
		preset_text = preset_text "# tags: " tags_csv "\n"
		preset_text = preset_text "# supports_youtube_ws: " ws_str "\n"

		if (g_cnt > 0) {
			preset_text = preset_text "\n[global]\n"
			for (i = 1; i <= g_cnt; i++) {
				preset_text = preset_text g_out[i] "\n"
			}
		}

		for (t = 1; t <= t_cnt; t++) {
			preset_text = preset_text "\n[template:" t_name[t] "]\n"
			for (j = 1; j <= t_lcnt[t]; j++) {
				preset_text = preset_text t_line[t, j] "\n"
			}
		}

		for (p = 1; p <= p_cnt; p++) {
			if (p_when[p] != "") {
				preset_text = preset_text "\n[profile:" p_name[p] " | when=" p_when[p] "]\n"
			} else {
				preset_text = preset_text "\n[profile:" p_name[p] "]\n"
			}
			for (j = 1; j <= p_lcnt[p]; j++) {
				preset_text = preset_text p_line[p, j] "\n"
			}
		}

		if (out_format == "json") {
			tags_json = ""
			for (i = 1; i <= ntags; i++) {
				tags_json = (tags_json == "" ? "" : tags_json ",") "\"" json_esc(tags[i]) "\""
			}
			profs_json = ""
			for (p = 1; p <= p_cnt; p++) {
				profs_json = (profs_json == "" ? "" : profs_json ",") "\"" json_esc(p_name[p]) "\""
			}
			printf "{\"id\":\"%s\",\"name\":\"%s\",\"ports_tcp\":\"%s\",\"ports_udp\":\"%s\",\"tcp_ts_required\":%s,\"supports_youtube_ws\":%s,\"tags\":[%s],\"profiles\":[%s],\"preset_text\":\"%s\"}\n", \
				json_esc(preset_id), \
				json_esc(disp_name), \
				json_esc(ports_tcp), \
				json_esc(ports_udp), \
				ts_str, \
				ws_str, \
				tags_json, \
				profs_json, \
				json_esc(preset_text)
		} else {
			printf "%s", preset_text
		}
	}' "$_zbp_file"
}

z2_import_bat() {
	_zb_input=""
	_zb_name=""
	_zb_id=""
	_zb_mode="preview"
	_zb_save_id=""
	_zb_end_opts=0

	while [ "$#" -gt 0 ]; do
		if [ "$_zb_end_opts" -eq 0 ]; then
			case "$1" in
				--)
					_zb_end_opts=1
					shift
					continue
					;;
				--name)
					if [ "$#" -lt 2 ]; then
						printf 'bat_import: missing value for --name\n' >&2
						return 1
					fi
					_zb_name="$2"
					shift 2
					continue
					;;
				--id)
					if [ "$#" -lt 2 ]; then
						printf 'bat_import: missing value for --id\n' >&2
						return 1
					fi
					_zb_id="$2"
					shift 2
					continue
					;;
				--preview)
					_zb_mode="preview"
					shift
					continue
					;;
				--json)
					_zb_mode="json"
					shift
					continue
					;;
				--save-preset)
					if [ "$#" -lt 2 ]; then
						printf 'bat_import: missing value for --save-preset\n' >&2
						return 1
					fi
					_zb_mode="save-preset"
					_zb_save_id="$2"
					shift 2
					continue
					;;
				--save-custom)
					_zb_mode="save-custom"
					shift
					continue
					;;
				-)
					if [ -n "$_zb_input" ]; then
						printf 'bat_import: unexpected extra input: %s\n' "$1" >&2
						return 1
					fi
					_zb_input="-"
					shift
					continue
					;;
				-*)
					printf 'bat_import: unknown option: %s\n' "$1" >&2
					return 1
					;;
			esac
		fi
		if [ -n "$_zb_input" ]; then
			printf 'bat_import: unexpected extra input: %s\n' "$1" >&2
			return 1
		fi
		_zb_input="$1"
		shift
	done

	if [ -z "$_zb_input" ]; then
		printf 'bat_import: usage: z2_import_bat <input_file_or_dash> [--name <name>] [--id <id>] [--preview|--json|--save-preset <id>|--save-custom]\n' >&2
		return 1
	fi

	if [ -n "$_zb_id" ] && ! _z2_bat_is_valid_id "$_zb_id"; then
		printf 'bat_import: invalid preset id: %s\n' "$_zb_id" >&2
		return 1
	fi

	if [ "$_zb_mode" = "save-preset" ]; then
		if ! _z2_bat_is_valid_id "$_zb_save_id"; then
			printf 'bat_import: invalid preset id: %s\n' "$_zb_save_id" >&2
			return 1
		fi
		[ -n "$_zb_id" ] || _zb_id="$_zb_save_id"
	fi

	_zb_tmp_dir="${TMPDIR:-/tmp}"
	_zb_tmp_in="${_zb_tmp_dir}/z2_bat_in.$$"
	_zb_tmp_out="${_zb_tmp_dir}/z2_bat_out.$$"
	_zb_tmp_uci="${_zb_tmp_dir}/z2_bat_uci.$$"
	_zb_tmp_args="${_zb_tmp_dir}/z2_bat_args.$$"
	_zb_tmp_ports="${_zb_tmp_dir}/z2_bat_ports.$$"
	_zb_tmp_etc="${_zb_tmp_dir}/z2_bat_etc.$$"

	if [ "$_zb_input" = "-" ]; then
		cat > "$_zb_tmp_in" || {
			printf 'bat_import: failed to read stdin\n' >&2
			rm -f "$_zb_tmp_in"
			return 1
		}
		_zb_source="-"
	else
		if [ ! -f "$_zb_input" ] || [ ! -r "$_zb_input" ]; then
			printf 'bat_import: file not found or unreadable: %s\n' "$_zb_input" >&2
			return 1
		fi
		cat "$_zb_input" > "$_zb_tmp_in" || {
			printf 'bat_import: failed to read file: %s\n' "$_zb_input" >&2
			rm -f "$_zb_tmp_in"
			return 1
		}
		_zb_source="$_zb_input"
	fi

	_zb_can_validate=0
	if command -v z2_render >/dev/null 2>&1 && command -v z2_validate >/dev/null 2>&1; then
		if [ -x "${Z2_NFQWS2:-}" ] || command -v "${Z2_NFQWS2:-/usr/bin/nfqws2}" >/dev/null 2>&1; then
			_zb_can_validate=1
		fi
	fi

	case "$_zb_mode" in
		preview)
			_z2_bat_parse_awk "$_zb_tmp_in" "$_zb_source" "$_zb_name" "$_zb_id" "preset"
			_zb_rc=$?
			rm -f "$_zb_tmp_in"
			return "$_zb_rc"
			;;
		json)
			_z2_bat_parse_awk "$_zb_tmp_in" "$_zb_source" "$_zb_name" "$_zb_id" "json"
			_zb_rc=$?
			rm -f "$_zb_tmp_in"
			return "$_zb_rc"
			;;
		save-preset)
			if ! _z2_bat_parse_awk "$_zb_tmp_in" "$_zb_source" "$_zb_name" "$_zb_id" "preset" > "$_zb_tmp_out"; then
				rm -f "$_zb_tmp_in" "$_zb_tmp_out"
				return 1
			fi
			rm -f "$_zb_tmp_in"

			_zb_dest_dir="$Z2_ETC_DIR/presets"
			_zb_dest="${_zb_dest_dir}/${_zb_save_id}.preset"
			_zb_dest_tmp="${_zb_dest_dir}/.${_zb_save_id}.preset.tmp.$$"
			mkdir -p "$_zb_dest_dir" || {
				printf 'bat_import: failed to create directory: %s\n' "$_zb_dest_dir" >&2
				rm -f "$_zb_tmp_out"
				return 1
			}
			mv -f "$_zb_tmp_out" "$_zb_dest_tmp" 2>/dev/null || {
				cp "$_zb_tmp_out" "$_zb_dest_tmp" || {
					rm -f "$_zb_tmp_out" "$_zb_dest_tmp"
					return 1
				}
				rm -f "$_zb_tmp_out"
			}
			mv -f "$_zb_dest_tmp" "$_zb_dest" || {
				rm -f "$_zb_dest_tmp"
				return 1
			}

			if [ "$_zb_can_validate" -eq 1 ]; then
				_zb_tmp_lists="${_zb_tmp_dir}/z2_bat_lists.$$"
				if command -v z2_prepare_lists >/dev/null 2>&1; then
					mkdir -p "$_zb_tmp_lists" || { rm -f "$_zb_dest"; return 1; }
					z2_prepare_lists "$_zb_tmp_lists" || { rm -f "$_zb_dest"; rm -rf "$_zb_tmp_lists"; return 1; }
				fi
				_z2_bat_make_temp_uci "$_zb_tmp_uci" "preset" "$_zb_save_id" || {
					rm -f "$_zb_dest" "$_zb_tmp_uci"
					rm -rf "$_zb_tmp_lists"
					return 1
				}
				if ! Z2_LISTS_DIR="$_zb_tmp_lists" Z2_UCI_FILE="$_zb_tmp_uci" z2_render "$_zb_tmp_args" "$_zb_tmp_ports" || \
				   ! Z2_LISTS_DIR="$_zb_tmp_lists" Z2_UCI_FILE="$_zb_tmp_uci" z2_validate "$_zb_tmp_args" "$_zb_tmp_ports"
				then
					rm -f "$_zb_dest" "$_zb_tmp_uci" "$_zb_tmp_args" "$_zb_tmp_ports"
					rm -rf "$_zb_tmp_lists"
					printf 'bat_import: validation failed for preset: %s\n' "$_zb_save_id" >&2
					return 1
				fi
				rm -f "$_zb_tmp_uci" "$_zb_tmp_args" "$_zb_tmp_ports"
				rm -rf "$_zb_tmp_lists"
			fi

			printf '%s\n' "$_zb_dest"
			return 0
			;;
		save-custom)
			_zb_dest_dir="$Z2_ETC_DIR"
			_zb_dest="${_zb_dest_dir}/custom.profile"
			_zb_dest_tmp="${_zb_dest_dir}/.custom.profile.tmp.$$"
			mkdir -p "$_zb_dest_dir" || {
				printf 'bat_import: failed to create directory: %s\n' "$_zb_dest_dir" >&2
				rm -f "$_zb_tmp_in"
				return 1
			}

			if command -v z2_render >/dev/null 2>&1; then
				if ! _z2_bat_parse_awk "$_zb_tmp_in" "$_zb_source" "$_zb_name" "custom_import_tmp" "preset" > "$_zb_tmp_out"; then
					rm -f "$_zb_tmp_in" "$_zb_tmp_out"
					return 1
				fi
				rm -f "$_zb_tmp_in"

				mkdir -p "$_zb_tmp_etc/presets" || {
					rm -f "$_zb_tmp_out"
					rm -rf "$_zb_tmp_etc"
					return 1
				}
				mv -f "$_zb_tmp_out" "$_zb_tmp_etc/presets/custom_import_tmp.preset" || {
					rm -f "$_zb_tmp_out"
					rm -rf "$_zb_tmp_etc"
					return 1
				}
				_z2_bat_make_temp_uci "$_zb_tmp_uci" "preset" "custom_import_tmp" || {
					rm -f "$_zb_tmp_uci"
					rm -rf "$_zb_tmp_etc"
					return 1
				}
				_zb_saved_autohost="${Z2_AUTOHOSTLIST_FILE:-$Z2_ETC_DIR/lists/autohostlist.txt}"
				if ! Z2_ETC_DIR="$_zb_tmp_etc" \
					Z2_AUTOHOSTLIST_FILE="$_zb_saved_autohost" \
					Z2_UCI_FILE="$_zb_tmp_uci" \
					z2_render "$_zb_tmp_args" "$_zb_tmp_ports"
				then
					rm -f "$_zb_tmp_uci" "$_zb_tmp_args" "$_zb_tmp_ports"
					rm -rf "$_zb_tmp_etc"
					return 1
				fi
				rm -f "$_zb_tmp_ports"
				rm -rf "$_zb_tmp_etc"
				awk '
					substr($0, 1, 7) == "--qnum=" { next }
					{ print }
				' "$_zb_tmp_args" > "$_zb_dest_tmp" || {
					rm -f "$_zb_tmp_uci" "$_zb_tmp_args" "$_zb_dest_tmp"
					return 1
				}
				rm -f "$_zb_tmp_args"
			else
				if ! _z2_bat_parse_awk "$_zb_tmp_in" "$_zb_source" "$_zb_name" "$_zb_id" "custom_raw" > "$_zb_dest_tmp"; then
					rm -f "$_zb_tmp_in" "$_zb_dest_tmp"
					return 1
				fi
				rm -f "$_zb_tmp_in"
			fi

			mv -f "$_zb_dest_tmp" "$_zb_dest" || {
				rm -f "$_zb_tmp_uci" "$_zb_dest_tmp"
				return 1
			}

			if [ "$_zb_can_validate" -eq 1 ]; then
				_zb_tmp_lists="${_zb_tmp_dir}/z2_bat_lists.$$"
				if command -v z2_prepare_lists >/dev/null 2>&1; then
					mkdir -p "$_zb_tmp_lists" || { rm -f "$_zb_dest"; return 1; }
					z2_prepare_lists "$_zb_tmp_lists" || { rm -f "$_zb_dest"; rm -rf "$_zb_tmp_lists"; return 1; }
				fi
				_z2_bat_make_temp_uci "$_zb_tmp_uci" "expert" "" || {
					rm -f "$_zb_dest" "$_zb_tmp_uci"
					rm -rf "$_zb_tmp_lists"
					return 1
				}
				if ! Z2_LISTS_DIR="$_zb_tmp_lists" Z2_UCI_FILE="$_zb_tmp_uci" z2_render "$_zb_tmp_args" "$_zb_tmp_ports" || \
				   ! Z2_LISTS_DIR="$_zb_tmp_lists" Z2_UCI_FILE="$_zb_tmp_uci" z2_validate "$_zb_tmp_args" "$_zb_tmp_ports"
				then
					rm -f "$_zb_dest" "$_zb_tmp_uci" "$_zb_tmp_args" "$_zb_tmp_ports"
					rm -rf "$_zb_tmp_lists"
					printf 'bat_import: validation failed for custom.profile\n' >&2
					return 1
				fi
				rm -f "$_zb_tmp_uci" "$_zb_tmp_args" "$_zb_tmp_ports"
				rm -rf "$_zb_tmp_lists"
			else
				rm -f "$_zb_tmp_uci"
			fi

			printf '%s\n' "$_zb_dest"
			return 0
			;;
	esac
}
