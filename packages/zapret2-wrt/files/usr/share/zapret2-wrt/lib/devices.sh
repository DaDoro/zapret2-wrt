# LAN devices discovery and exclusion management for zapret2-wrt (POSIX sh / BusyBox ash / BusyBox awk)

Z2_DHCP_LEASES="${Z2_DHCP_LEASES:-/tmp/dhcp.leases}"
Z2_NEIGH_FILE="${Z2_NEIGH_FILE:-}"
Z2_LAN_DEV="${Z2_LAN_DEV:-br-lan}"

_z2_is_ipv4_or_cidr() {
	_zd_val="${1:-}"
	[ -n "$_zd_val" ] || return 1
	Z2_IP_CHECK="$_zd_val" awk 'BEGIN {
		s = ENVIRON["Z2_IP_CHECK"]
		slash = index(s, "/")
		if (slash > 0) {
			ip = substr(s, 1, slash - 1)
			mask = substr(s, slash + 1)
			if (mask !~ /^(0|[1-9][0-9]*)$/) exit 1
			if ((mask + 0) > 32) exit 1
		} else {
			ip = s
		}
		n = split(ip, o, ".")
		if (n != 4) exit 1
		for (i = 1; i <= 4; i++) {
			if (o[i] !~ /^(0|[1-9][0-9]*)$/) exit 1
			if ((o[i] + 0) > 255) exit 1
		}
		exit 0
	}'
}

_z2_normalize_mac() {
	_zd_mac="${1:-}"
	[ -n "$_zd_mac" ] || return 1
	Z2_MAC_CHECK="$_zd_mac" awk 'BEGIN {
		s = ENVIRON["Z2_MAC_CHECK"]
		if (s !~ /^[0-9A-Fa-f][0-9A-Fa-f]:[0-9A-Fa-f][0-9A-Fa-f]:[0-9A-Fa-f][0-9A-Fa-f]:[0-9A-Fa-f][0-9A-Fa-f]:[0-9A-Fa-f][0-9A-Fa-f]:[0-9A-Fa-f][0-9A-Fa-f]$/) {
			exit 1
		}
		print tolower(s)
		exit 0
	}'
}

z2_devices_list() {
	_zd_json=0
	while [ "$#" -gt 0 ]; do
		case "$1" in
			--json) _zd_json=1; shift ;;
			*)
				printf 'devices: unknown option: %s\n' "$1" >&2
				return 1
				;;
		esac
	done

	_zd_tmp_dir="${TMPDIR:-/tmp}"
	_zd_tmp_dhcp="${_zd_tmp_dir}/z2_dev_dhcp.$$"
	_zd_tmp_neigh="${_zd_tmp_dir}/z2_dev_neigh.$$"
	_zd_tmp_exc_ip="${_zd_tmp_dir}/z2_dev_eip.$$"
	_zd_tmp_exc_mac="${_zd_tmp_dir}/z2_dev_emac.$$"

	if [ -r "$Z2_DHCP_LEASES" ]; then
		cat "$Z2_DHCP_LEASES" > "$_zd_tmp_dhcp" 2>/dev/null || : > "$_zd_tmp_dhcp"
	else
		: > "$_zd_tmp_dhcp"
	fi

	if [ -n "${Z2_NEIGH_FILE:-}" ]; then
		if [ -r "$Z2_NEIGH_FILE" ]; then
			cat "$Z2_NEIGH_FILE" > "$_zd_tmp_neigh" 2>/dev/null || : > "$_zd_tmp_neigh"
		else
			: > "$_zd_tmp_neigh"
		fi
	elif command -v ip >/dev/null 2>&1; then
		ip -4 neigh show dev "$Z2_LAN_DEV" > "$_zd_tmp_neigh" 2>/dev/null || : > "$_zd_tmp_neigh"
	else
		: > "$_zd_tmp_neigh"
	fi

	z2_uci_get_list devices excluded_ips > "$_zd_tmp_exc_ip" 2>/dev/null || : > "$_zd_tmp_exc_ip"
	z2_uci_get_list devices excluded_macs > "$_zd_tmp_exc_mac" 2>/dev/null || : > "$_zd_tmp_exc_mac"

	Z2_DEV_DHCP="$_zd_tmp_dhcp" \
	Z2_DEV_NEIGH="$_zd_tmp_neigh" \
	Z2_DEV_EIP="$_zd_tmp_exc_ip" \
	Z2_DEV_EMAC="$_zd_tmp_exc_mac" \
	Z2_DEV_JSON="$_zd_json" \
	awk '
	function ltrim(s) { sub(/^[ \t]+/, "", s); return s }
	function rtrim(s) { sub(/[ \t]+$/, "", s); return s }
	function trim(s) { return rtrim(ltrim(s)) }

	function is_ipv4(s,    n, o, i) {
		n = split(s, o, ".")
		if (n != 4) return 0
		for (i = 1; i <= 4; i++) {
			if (o[i] !~ /^(0|[1-9][0-9]*)$/) return 0
			if ((o[i] + 0) > 255) return 0
		}
		return 1
	}

	function ipv4_to_int(ip,    o) {
		split(ip, o, ".")
		return ((o[1] + 0) * 16777216) + ((o[2] + 0) * 65536) + ((o[3] + 0) * 256) + (o[4] + 0)
	}

	function ip_in_cidr(ip, cidr,    slash, net, plen, div, ip_val, net_val) {
		slash = index(cidr, "/")
		if (slash == 0) return (ip == cidr)
		net = substr(cidr, 1, slash - 1)
		plen = substr(cidr, slash + 1) + 0
		if (!is_ipv4(ip) || !is_ipv4(net)) return 0
		if (plen == 0) return 1
		if (plen == 32) return (ip == net)
		div = 2 ^ (32 - plen)
		ip_val = ipv4_to_int(ip)
		net_val = ipv4_to_int(net)
		return (int(ip_val / div) == int(net_val / div))
	}

	function is_mac(s) {
		return (s ~ /^[0-9A-Fa-f][0-9A-Fa-f]:[0-9A-Fa-f][0-9A-Fa-f]:[0-9A-Fa-f][0-9A-Fa-f]:[0-9A-Fa-f][0-9A-Fa-f]:[0-9A-Fa-f][0-9A-Fa-f]:[0-9A-Fa-f][0-9A-Fa-f]$/)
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

	function add_device_ip(ip,    idx) {
		if (ip in ip_idx) return ip_idx[ip]
		dev_cnt++
		idx = dev_cnt
		ip_idx[ip] = idx
		dev_ip[idx] = ip
		dev_mac[idx] = ""
		dev_host[idx] = ""
		dev_state[idx] = ""
		return idx
	}

	BEGIN {
		for (k = 1; k <= 31; k++) {
			if (k == 8 || k == 9 || k == 10 || k == 12 || k == 13) continue
			ctrl_map[sprintf("%c", k)] = sprintf("\\u%04x", k)
		}

		f_dhcp = ENVIRON["Z2_DEV_DHCP"]
		f_neigh = ENVIRON["Z2_DEV_NEIGH"]
		f_eip = ENVIRON["Z2_DEV_EIP"]
		f_emac = ENVIRON["Z2_DEV_EMAC"]
		want_json = ENVIRON["Z2_DEV_JSON"] + 0

		dev_cnt = 0
		eip_cnt = 0
		emac_cnt = 0

		# 1. Read DHCP leases: <ts> <mac> <ip> <host> <clientid>
		while ((getline line < f_dhcp) > 0) {
			sub(/\r$/, "", line)
			line = trim(line)
			if (line == "") continue
			nf = split(line, f, /[ \t]+/)
			if (nf < 3) continue
			mac = tolower(f[2])
			ip = f[3]
			host = (nf >= 4 ? f[4] : "")
			if (host == "*") host = ""
			if (!is_ipv4(ip)) continue
			idx = add_device_ip(ip)
			if (is_mac(mac)) dev_mac[idx] = mac
			if (host != "" && dev_host[idx] == "") dev_host[idx] = host
			if (dev_state[idx] == "") dev_state[idx] = "DHCP"
		}
		close(f_dhcp)

		# 2. Read neighbor entries
		while ((getline line < f_neigh) > 0) {
			sub(/\r$/, "", line)
			line = trim(line)
			if (line == "") continue
			nf = split(line, f, /[ \t]+/)
			if (nf < 2) continue
			ip = f[1]
			if (!is_ipv4(ip)) continue
			mac = ""
			state = ""
			for (i = 2; i <= nf; i++) {
				tok = tolower(f[i])
				if (tok == "lladdr" && i + 1 <= nf) {
					cand = tolower(f[i + 1])
					if (is_mac(cand)) mac = cand
					i++
				} else if (tok == "dev" || tok == "used" || tok == "probes" || tok == "ref") {
					i++
				} else if (tok == "router" || tok == "proxy" || tok == "extern_learn" || tok == "offload") {
					continue
				} else {
					st_u = toupper(f[i])
					if (st_u == "REACHABLE" || st_u == "STALE" || st_u == "DELAY" || st_u == "PROBE" || st_u == "PERMANENT" || st_u == "FAILED") {
						state = st_u
					} else if (st_u == "INCOMPLETE") {
						state = "FAILED"
					}
				}
			}
			idx = add_device_ip(ip)
			if (mac != "") dev_mac[idx] = mac
			if (state != "") {
				dev_state[idx] = state
			} else if (dev_state[idx] == "") {
				dev_state[idx] = "FAILED"
			}
		}
		close(f_neigh)

		# 3. Read excluded IPs/CIDRs
		while ((getline line < f_eip) > 0) {
			sub(/\r$/, "", line)
			val = trim(line)
			if (val == "") continue
			if (!seen_eip[val]++) {
				eip_cnt++
				eips[eip_cnt] = val
			}
		}
		close(f_eip)

		# 4. Read excluded MACs (normalized lowercase)
		while ((getline line < f_emac) > 0) {
			sub(/\r$/, "", line)
			val = tolower(trim(line))
			if (val == "") continue
			if (!seen_emac[val]++) {
				emac_cnt++
				emacs[emac_cnt] = val
			}
		}
		close(f_emac)

		# Mark MACs already present on active/DHCP devices
		for (i = 1; i <= dev_cnt; i++) {
			if (dev_mac[i] != "") mac_present[dev_mac[i]] = 1
		}

		# 5. Append offline excluded IPs/CIDRs not already present by exact IP
		for (i = 1; i <= eip_cnt; i++) {
			ev = eips[i]
			if (!(ev in ip_idx)) {
				idx = add_device_ip(ev)
				dev_state[idx] = "STATIC"
			}
		}

		# 6. Append offline excluded MACs not already present on any device
		for (i = 1; i <= emac_cnt; i++) {
			em = emacs[i]
			if (!(em in mac_present)) {
				dev_cnt++
				dev_ip[dev_cnt] = ""
				dev_mac[dev_cnt] = em
				dev_host[dev_cnt] = ""
				dev_state[dev_cnt] = "STATIC"
			}
		}

		# 7. Compute exclusion flags per device
		for (i = 1; i <= dev_cnt; i++) {
			ex_ip = 0
			ex_mac = 0
			if (dev_ip[i] != "") {
				if (dev_ip[i] in seen_eip) {
					ip_rule[i] = dev_ip[i]
					ex_ip = 1
				} else if (is_ipv4(dev_ip[i])) {
					for (j = 1; j <= eip_cnt; j++) {
						if (index(eips[j], "/") > 0 && ip_in_cidr(dev_ip[i], eips[j])) {
							ip_rule[i] = eips[j]
							ex_ip = 1
							break
						}
					}
				}
			}
			if (dev_mac[i] != "" && (dev_mac[i] in seen_emac)) {
				ex_mac = 1
			}
			dev_ex_ip[i] = ex_ip
			dev_ex_mac[i] = ex_mac
			dev_ex[i] = (ex_ip || ex_mac ? 1 : 0)
		}

		# 8. Output
		if (want_json) {
			printf "{\"devices\":["
			for (i = 1; i <= dev_cnt; i++) {
				if (i > 1) printf ","
				printf "{\"ip\":\"%s\",\"mac\":\"%s\",\"hostname\":\"%s\",\"state\":\"%s\",\"ip_rule\":\"%s\",\"mac_rule\":\"%s\",\"excluded_by_ip\":%s,\"excluded_by_mac\":%s,\"excluded\":%s}", \
					json_esc(dev_ip[i]), \
					json_esc(dev_mac[i]), \
					json_esc(dev_host[i]), \
					json_esc(dev_state[i]), \
					json_esc(ip_rule[i]), (dev_ex_mac[i] ? json_esc(dev_mac[i]) : ""), \
					(dev_ex_ip[i] ? "true" : "false"), \
					(dev_ex_mac[i] ? "true" : "false"), \
					(dev_ex[i] ? "true" : "false")
			}
			printf "],\"excluded_ips\":["
			for (i = 1; i <= eip_cnt; i++) {
				if (i > 1) printf ","
				printf "\"%s\"", json_esc(eips[i])
			}
			printf "],\"excluded_macs\":["
			for (i = 1; i <= emac_cnt; i++) {
				if (i > 1) printf ","
				printf "\"%s\"", json_esc(emacs[i])
			}
			printf "]}\n"
		} else {
			printf "%-18s %-17s %-24s %-10s %s\n", "IP", "MAC", "HOSTNAME", "STATE", "EXCLUDED"
			for (i = 1; i <= dev_cnt; i++) {
				dip = (dev_ip[i] != "" ? dev_ip[i] : "-")
				dmac = (dev_mac[i] != "" ? dev_mac[i] : "-")
				dhost = (dev_host[i] != "" ? dev_host[i] : "-")
				dstate = (dev_state[i] != "" ? dev_state[i] : "STATIC")
				if (dev_ex_ip[i] && dev_ex_mac[i]) dex = "yes (ip,mac)"
				else if (dev_ex_ip[i]) dex = "yes (ip)"
				else if (dev_ex_mac[i]) dex = "yes (mac)"
				else dex = "no"
				printf "%-18s %-17s %-24s %-10s %s\n", dip, dmac, dhost, dstate, dex
			}
		}
	}'
	_zd_rc=$?
	rm -f "$_zd_tmp_dhcp" "$_zd_tmp_neigh" "$_zd_tmp_exc_ip" "$_zd_tmp_exc_mac"
	return "$_zd_rc"
}

_z2_devices_verify() (
	_rules="$(nft list table inet "$Z2_NFT_TABLE")" || exit 1
	for _kind in ips macs; do
		case "$_kind" in
			ips) _match='ip saddr @excluded_ipv4' ;;
			macs) _match='ether saddr @excluded_mac' ;;
		esac
		_entries="$(z2_uci_get_list devices "excluded_$_kind")"
		if [ -n "$_entries" ]; then
			printf '%s\n' "$_rules" | grep -qF "$_match" || exit 1
		else
			if printf '%s\n' "$_rules" | grep -qF "$_match"; then exit 1; fi
		fi
	done
	exit 0
)

_z2_devices_change() (
	_action="$1"
	_target="$2"
	if _z2_is_ipv4_or_cidr "$_target"; then
		_key=excluded_ips
	elif _target="$(_z2_normalize_mac "$2")"; then
		_key=excluded_macs
	else
		printf 'devices: invalid IPv4/CIDR or MAC address: %s\n' "$2" >&2
		exit 1
	fi
	_cfg="${Z2_UCI_FILE:-$Z2_CONFIG_FILE}"
	_tmp="$(mktemp -d "$Z2_RUN_DIR/devices.XXXXXX")" || exit 1
	trap 'rm -rf "$_tmp"' EXIT
	cp -p "$_cfg" "$_tmp/config" || exit 1
	_pid="$(z2_nfqws2_pid 2>/dev/null || true)"
	_active="$Z2_RUN_DIR/active.uci"
	# Update only the exclusions. Do not inadvertently enable pending
	# network settings when rebuilding the table for an existing process.
	if [ -n "$_pid" ] && [ -f "$_active" ]; then
		cp -p "$_active" "$_tmp/active" || exit 1
		Z2_UCI_FILE="$_tmp/active" "$_action" devices "$_key" "$_target" || exit 1
	fi
	if ! "$_action" devices "$_key" "$_target" || ! z2_uci_commit; then
		if [ -z "$Z2_UCI_FILE" ]; then uci -q revert "$Z2_UCI_CONFIG.devices.$_key"; fi
		exit 1
	fi
	if [ -z "$_pid" ]; then
		echo deferred
		exit 0
	fi
	_candidate="$_cfg"
	[ ! -f "$_tmp/active" ] || _candidate="$_tmp/active"
	if Z2_UCI_FILE="$_candidate" z2_nft_reload &&
	   Z2_UCI_FILE="$_candidate" _z2_devices_verify &&
	   [ "$(z2_nfqws2_pid)" = "$_pid" ] &&
	   { [ ! -f "$_tmp/active" ] || mv "$_tmp/active" "$_active"; }; then
		echo applied
		exit 0
	fi
	printf 'devices: could not verify updated exclusions\n' >&2
	cp -p "$_tmp/config" "$_cfg.revert.$$" && mv -f "$_cfg.revert.$$" "$_cfg" || {
		printf 'devices: UCI restore failed\n' >&2
		exit 1
	}
	[ -f "$_active" ] || _active="$_cfg"
	Z2_UCI_FILE="$_active" z2_nft_reload && Z2_UCI_FILE="$_active" _z2_devices_verify ||
		printf 'devices: previous rules not confirmed\n' >&2
	exit 1
)

z2_devices_exclude() {
	_z2_devices_change z2_uci_add_list "${1:-}"
}

z2_devices_include() {
	_z2_devices_change z2_uci_del_list "${1:-}"
}
