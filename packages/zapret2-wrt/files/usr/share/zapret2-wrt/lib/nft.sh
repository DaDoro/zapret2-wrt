# nftables generation and lifecycle helpers for zapret2-wrt (POSIX sh / BusyBox ash)
# Expects lib/common.sh to be sourced first.

# Fallback defaults if sourced standalone (e.g. unit tests)
Z2_SHARE_DIR="${Z2_SHARE_DIR:-/usr/share/zapret2-wrt}"
Z2_ETC_DIR="${Z2_ETC_DIR:-/etc/zapret2-wrt}"
Z2_RUN_DIR="${Z2_RUN_DIR:-/var/run/zapret2}"
Z2_QNUM="${Z2_QNUM:-200}"
Z2_FWMARK="${Z2_FWMARK:-0x40000000}"
Z2_POSTNAT_MARK="${Z2_POSTNAT_MARK:-0x20000000}"
Z2_EXCLUDED_CTMARK="${Z2_EXCLUDED_CTMARK:-0x10000000}"
Z2_NFT_TABLE="${Z2_NFT_TABLE:-zapret2_wrt}"

_z2_nft_unique_list() {
	_out=""
	for _item in "$@"; do
		[ -n "$_item" ] || continue
		case " $_out " in
			*" $_item "*) ;;
			*) _out="${_out:+$_out }$_item" ;;
		esac
	done
	printf '%s\n' "$_out"
}

_z2_nft_norm_tokens() {
	Z2_TOK_IN="${1:-}" awk 'BEGIN {
		s = ENVIRON["Z2_TOK_IN"]
		gsub(/[\r\n\t,]+/, " ", s)
		n = split(s, arr, /[ ]+/)
		out = ""
		for (i = 1; i <= n; i++) {
			t = arr[i]
			if (t == "" || seen[t]++) continue
			out = (out == "" ? t : out " " t)
		}
		printf "%s", out
	}'
}

_z2_nft_validate_uint() {
	_val="${1:-}"
	_def="${2:-0}"
	case "$_val" in
		''|*[!0-9]*) printf '%s\n' "$_def" ;;
		*) printf '%s\n' "$_val" ;;
	esac
}

_z2_nft_pkt_range() {
	_n="${1:-0}"
	case "$_n" in
		''|0|*[!0-9]*) return 1 ;;
		1) printf '1\n' ;;
		*) printf '1-%s\n' "$_n" ;;
	esac
}

_z2_nft_sanitize_ports() {
	# Accepts comma/whitespace-separated ports (1..65535) or A-B ranges.
	# Outputs nftables-ready "p1, p2, a-b" with no empty tokens or trailing commas.
	Z2_PORTS_IN="${1:-}" awk 'BEGIN {
		s = ENVIRON["Z2_PORTS_IN"]
		gsub(/[\r\n\t ]+/, ",", s)
		n = split(s, arr, ",")
		out = ""
		for (i = 1; i <= n; i++) {
			tok = arr[i]
			if (tok == "") continue
			if (tok ~ /^[0-9]+$/) {
				p = tok + 0
				if (p < 1 || p > 65535) continue
				norm = sprintf("%d", p)
			} else if (tok ~ /^[0-9]+-[0-9]+$/) {
				split(tok, r, "-")
				a = r[1] + 0
				b = r[2] + 0
				if (a < 1 || b > 65535 || a > b) continue
				norm = (a == b ? sprintf("%d", a) : sprintf("%d-%d", a, b))
			} else {
				continue
			}
			if (seen[norm]++) continue
			out = (out == "" ? norm : out ", " norm)
		}
		printf "%s", out
	}'
}

_z2_nft_sanitize_ipv4s() {
	Z2_IPS_IN="${1:-}" awk 'BEGIN {
		s = ENVIRON["Z2_IPS_IN"]
		gsub(/[\r\n\t,]+/, " ", s)
		n = split(s, arr, /[ ]+/)
		out = ""
		for (i = 1; i <= n; i++) {
			tok = arr[i]
			if (tok == "") continue
			if (tok !~ /^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+(\/[0-9]+)?$/) continue
			addr = tok
			mask = ""
			if (index(tok, "/") > 0) {
				addr = substr(tok, 1, index(tok, "/") - 1)
				mask = substr(tok, index(tok, "/") + 1)
				if ((mask + 0) > 32) continue
			}
			m = split(addr, o, ".")
			if (m != 4) continue
			ok = 1
			for (j = 1; j <= 4; j++) {
				if ((o[j] + 0) > 255) { ok = 0; break }
			}
			if (!ok) continue
			norm = sprintf("%d.%d.%d.%d", o[1]+0, o[2]+0, o[3]+0, o[4]+0)
			if (mask != "") norm = norm "/" sprintf("%d", mask + 0)
			if (seen[norm]++) continue
			out = (out == "" ? norm : out ", " norm)
		}
		printf "%s", out
	}'
}

_z2_nft_sanitize_macs() {
	Z2_MACS_IN="${1:-}" awk 'BEGIN {
		s = ENVIRON["Z2_MACS_IN"]
		gsub(/[\r\n\t,]+/, " ", s)
		n = split(s, arr, /[ ]+/)
		out = ""
		for (i = 1; i <= n; i++) {
			tok = tolower(arr[i])
			if (tok == "") continue
			if (tok !~ /^[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]:[0-9a-f][0-9a-f]$/) continue
			if (seen[tok]++) continue
			out = (out == "" ? tok : out ", " tok)
		}
		printf "%s", out
	}'
}

_z2_nft_format_quoted_set() {
	_res=""
	for _item in "$@"; do
		[ -n "$_item" ] || continue
		case "$_item" in
			*\"*|*\\*) continue ;;
		esac
		if [ -n "$_res" ]; then
			_res="${_res}, \"${_item}\""
		else
			_res="\"${_item}\""
		fi
	done
	printf '%s\n' "$_res"
}

_z2_nft_resolve_l3_dev() {
	_name="$1"
	_l3=""
	if command -v ubus >/dev/null 2>&1 && command -v jsonfilter >/dev/null 2>&1; then
		_l3="$(ubus call "network.interface.${_name}" status 2>/dev/null | jsonfilter -e '@.l3_device' 2>/dev/null || true)"
	fi
	if [ -n "$_l3" ]; then
		printf '%s\n' "$_l3"
		return 0
	fi
	return 1
}

_z2_nft_default_route_devs() {
	_fam="$1"
	command -v ip >/dev/null 2>&1 || return 0
	ip "$_fam" route show default 2>/dev/null | awk '{
		for (i = 1; i < NF; i++) {
			if ($i == "dev" && $(i + 1) != "") {
				d = $(i + 1)
				if (!seen[d]++) print d
			}
		}
	}'
}

_z2_nft_discover_ifaces() {
	# Sets Z2_DISC_WAN_IFACES, Z2_DISC_WAN6_IFACES, Z2_DISC_LAN_IFACES.
	_disable_ipv6="$(z2_uci_get network disable_ipv6 0)"
	_uci_wan="$(_z2_nft_norm_tokens "$(z2_uci_get_list network wan_ifaces)")"
	_resolved_uci_wan=""

	if [ -n "$_uci_wan" ]; then
		for _if in $_uci_wan; do
			if _dev="$(_z2_nft_resolve_l3_dev "$_if")"; then
				_resolved_uci_wan="${_resolved_uci_wan:+$_resolved_uci_wan }$_dev"
			else
				_resolved_uci_wan="${_resolved_uci_wan:+$_resolved_uci_wan }$_if"
			fi
		done
		_resolved_uci_wan="$(_z2_nft_unique_list $_resolved_uci_wan)"
	fi

	# WAN IPv4
	if [ -n "${Z2_WAN_IFACES+x}" ]; then
		Z2_DISC_WAN_IFACES="$(_z2_nft_unique_list $(_z2_nft_norm_tokens "$Z2_WAN_IFACES"))"
	elif [ -n "$_resolved_uci_wan" ]; then
		Z2_DISC_WAN_IFACES="$_resolved_uci_wan"
	else
		Z2_DISC_WAN_IFACES="$(_z2_nft_unique_list $(_z2_nft_default_route_devs -4))"
	fi

	# WAN IPv6
	if [ -n "${Z2_WAN6_IFACES+x}" ]; then
		Z2_DISC_WAN6_IFACES="$(_z2_nft_unique_list $(_z2_nft_norm_tokens "$Z2_WAN6_IFACES"))"
	elif [ "$_disable_ipv6" = "1" ]; then
		Z2_DISC_WAN6_IFACES=""
	else
		_wan6_raw="$(_z2_nft_default_route_devs -6)"
		if [ -n "$_wan6_raw" ]; then
			Z2_DISC_WAN6_IFACES="$(_z2_nft_unique_list $_wan6_raw)"
		elif [ -n "$_resolved_uci_wan" ]; then
			Z2_DISC_WAN6_IFACES="$_resolved_uci_wan"
		else
			Z2_DISC_WAN6_IFACES=""
		fi
	fi

	# LAN
	if [ -n "${Z2_LAN_IFACES+x}" ]; then
		Z2_DISC_LAN_IFACES="$(_z2_nft_unique_list $(_z2_nft_norm_tokens "$Z2_LAN_IFACES"))"
	else
		_uci_lan="$(_z2_nft_norm_tokens "$(z2_uci_get_list network lan_ifaces)")"
		[ -n "$_uci_lan" ] || _uci_lan="lan"
		_resolved_lan=""
		for _if in $_uci_lan; do
			if _dev="$(_z2_nft_resolve_l3_dev "$_if")"; then
				_resolved_lan="${_resolved_lan:+$_resolved_lan }$_dev"
			elif [ "$_if" = "lan" ]; then
				_resolved_lan="${_resolved_lan:+$_resolved_lan }br-lan"
			else
				_resolved_lan="${_resolved_lan:+$_resolved_lan }$_if"
			fi
		done
		Z2_DISC_LAN_IFACES="$(_z2_nft_unique_list $_resolved_lan)"
	fi
}

_z2_nft_is_wireless_dev() {
	_dev="$1"
	_sys_net="${Z2_SYS_NET:-/sys/class/net}"
	if [ -e "${_sys_net}/${_dev}/wireless" ] || [ -e "${_sys_net}/${_dev}/phy80211" ]; then
		return 0
	fi
	case "$_dev" in
		phy*-ap*|wlan[0-9]*|ath[0-9]*|ra[0-9]*|rai[0-9]*|rax[0-9]*|*.sta[0-9]*)
			return 0
			;;
	esac
	return 1
}

_z2_nft_discover_flow_devs() {
	_mode="$1"
	_lan_devs="$2"
	_wan_devs="$3"
	_wan6_devs="$4"
	_sys_net="${Z2_SYS_NET:-/sys/class/net}"

	if [ -n "${Z2_FLOW_DEVS+x}" ]; then
		_z2_nft_unique_list $(_z2_nft_norm_tokens "$Z2_FLOW_DEVS")
		return 0
	fi

	_candidates=""
	for _d in $_lan_devs; do
		if [ -d "${_sys_net}/${_d}/brif" ]; then
			for _p in "${_sys_net}/${_d}/brif"/*; do
				[ -e "$_p" ] || continue
				_candidates="${_candidates:+$_candidates }${_p##*/}"
			done
		else
			_candidates="${_candidates:+$_candidates }$_d"
		fi
	done

	for _d in $_wan_devs $_wan6_devs; do
		_candidates="${_candidates:+$_candidates }$_d"
	done

	_unique="$(_z2_nft_unique_list $_candidates)"
	_final=""
	for _d in $_unique; do
		[ -e "${_sys_net}/${_d}" ] || continue
		if [ "$_mode" = "hardware" ] && _z2_nft_is_wireless_dev "$_d"; then
			continue
		fi
		_final="${_final:+$_final }$_d"
	done

	printf '%s\n' "$_final"
}

z2_nft_generate() {
	_ports_env="${1:-$Z2_RUN_DIR/ports.env}"
	PORTS_TCP=""
	PORTS_UDP=""
	PRESET_ID=""
	PRESET_NAME=""
	TCP_TS_REQUIRED=""
	ACTIVE_FAKE_DISCORD=""
	ACTIVE_FAKE_GAME=""

	if [ -r "$_ports_env" ]; then
		. "$_ports_env"
	else
		z2_log err "ports.env not readable: $_ports_env"
		return 1
	fi

	_table="${Z2_NFT_TABLE:-zapret2_wrt}"
	_flowoffload="$(z2_uci_get network flowoffload hardware)"
	_pkt_out_tcp="$(_z2_nft_validate_uint "$(z2_uci_get network pkt_out_tcp 20)" 20)"
	_pkt_in_tcp="$(_z2_nft_validate_uint "$(z2_uci_get network pkt_in_tcp 10)" 10)"
	_pkt_out_udp="$(_z2_nft_validate_uint "$(z2_uci_get network pkt_out_udp 5)" 5)"
	_pkt_in_udp="$(_z2_nft_validate_uint "$(z2_uci_get network pkt_in_udp 3)" 3)"
	_disable_ipv6="$(z2_uci_get network disable_ipv6 0)"
	_filter_ttl_icmp="$(z2_uci_get network filter_ttl_expired_icmp 1)"
	_excl_ips_raw="$(z2_uci_get_list devices excluded_ips)"
	_excl_macs_raw="$(z2_uci_get_list devices excluded_macs)"

	_tcp_ports="$(_z2_nft_sanitize_ports "$PORTS_TCP")"
	_udp_ports="$(_z2_nft_sanitize_ports "$PORTS_UDP")"
	_excl_ips="$(_z2_nft_sanitize_ipv4s "$_excl_ips_raw")"
	_excl_macs="$(_z2_nft_sanitize_macs "$_excl_macs_raw")"

	_tcp_out_range="$(_z2_nft_pkt_range "$_pkt_out_tcp" || true)"
	_tcp_in_range="$(_z2_nft_pkt_range "$_pkt_in_tcp" || true)"
	_udp_out_range="$(_z2_nft_pkt_range "$_pkt_out_udp" || true)"
	_udp_in_range="$(_z2_nft_pkt_range "$_pkt_in_udp" || true)"

	_z2_nft_discover_ifaces
	_wan_devs="$Z2_DISC_WAN_IFACES"
	_wan6_devs="$Z2_DISC_WAN6_IFACES"
	[ "$_disable_ipv6" = "1" ] && _wan6_devs=""
	_lan_devs="$Z2_DISC_LAN_IFACES"

	_wanif_elems="$(_z2_nft_format_quoted_set $_wan_devs)"
	_wanif6_elems="$(_z2_nft_format_quoted_set $_wan6_devs)"
	_lanif_elems="$(_z2_nft_format_quoted_set $_lan_devs)"

	_flow_devs=""
	_flow_elems=""
	case "$_flowoffload" in
		hardware|software)
			_flow_devs="$(_z2_nft_discover_flow_devs "$_flowoffload" "$_lan_devs" "$_wan_devs" "$_wan6_devs")"
			_flow_elems="$(_z2_nft_format_quoted_set $_flow_devs)"
			;;
	esac

	# Atomic create-if-missing, delete, recreate in one nft -f transaction
	printf 'table inet %s\n' "$_table"
	printf 'delete table inet %s\n' "$_table"
	printf 'table inet %s {\n' "$_table"

	# Sets
	printf '\tset wanif {\n'
	printf '\t\ttype ifname\n'
	[ -n "$_wanif_elems" ] && printf '\t\telements = { %s }\n' "$_wanif_elems"
	printf '\t}\n\n'

	printf '\tset wanif6 {\n'
	printf '\t\ttype ifname\n'
	[ -n "$_wanif6_elems" ] && printf '\t\telements = { %s }\n' "$_wanif6_elems"
	printf '\t}\n\n'

	printf '\tset lanif {\n'
	printf '\t\ttype ifname\n'
	[ -n "$_lanif_elems" ] && printf '\t\telements = { %s }\n' "$_lanif_elems"
	printf '\t}\n\n'

	printf '\tset excluded_ipv4 {\n'
	printf '\t\ttype ipv4_addr\n'
	printf '\t\tflags interval\n'
	printf '\t\tauto-merge\n'
	[ -n "$_excl_ips" ] && printf '\t\telements = { %s }\n' "$_excl_ips"
	printf '\t}\n\n'

	printf '\tset excluded_mac {\n'
	printf '\t\ttype ether_addr\n'
	[ -n "$_excl_macs" ] && printf '\t\telements = { %s }\n' "$_excl_macs"
	printf '\t}\n\n'

	# LAN exclusions
	printf '\tchain lan_exclude {\n'
	printf '\t\ttype filter hook prerouting priority mangle - 1; policy accept;\n'
	if [ -n "$_lanif_elems" ] && [ -n "$_excl_ips" ]; then
		printf '\t\tiifname @lanif ip saddr @excluded_ipv4 ct mark set ct mark | %s\n' "$Z2_EXCLUDED_CTMARK"
	fi
	if [ -n "$_lanif_elems" ] && [ -n "$_excl_macs" ]; then
		printf '\t\tiifname @lanif ether saddr @excluded_mac ct mark set ct mark | %s\n' "$Z2_EXCLUDED_CTMARK"
	fi
	printf '\t}\n\n'

	# Predefrag for nfqws2-injected packets
	printf '\tchain predefrag {\n'
	printf '\t\ttype filter hook output priority -401; policy accept;\n'
	printf '\t\tmeta mark & %s != 0 jump predefrag_nfqws\n' "$Z2_FWMARK"
	printf '\t}\n\n'

	printf '\tchain predefrag_nfqws {\n'
	printf '\t\tmeta mark & %s != 0 notrack\n' "$Z2_POSTNAT_MARK"
	printf '\t\tip frag-off & 0x1fff != 0 notrack\n'
	printf '\t\texthdr frag exists notrack\n'
	printf '\t\ttcp flags ! syn,rst,ack notrack\n'
	printf '\t}\n\n'

	# Postnat outgoing hook & rules
	printf '\tchain postnat_hook {\n'
	printf '\t\ttype filter hook postrouting priority srcnat + 1; policy accept;\n'
	printf '\t\tmeta mark & %s == 0 ct mark & %s == 0 jump postnat\n' "$Z2_FWMARK" "$Z2_EXCLUDED_CTMARK"
	printf '\t}\n\n'

	printf '\tchain postnat {\n'
	if [ -n "$_wanif_elems" ]; then
		if [ -n "$_tcp_ports" ] && [ -n "$_tcp_out_range" ]; then
			printf '\t\tmeta nfproto ipv4 oifname @wanif tcp dport { %s } ct original packets %s meta mark set meta mark | %s ct mark set ct mark | %s counter queue flags bypass to %s comment "z2_tcp_out"\n' \
				"$_tcp_ports" "$_tcp_out_range" "$Z2_POSTNAT_MARK" "$Z2_FWMARK" "$Z2_QNUM"
		fi
		if [ -n "$_udp_ports" ] && [ -n "$_udp_out_range" ]; then
			printf '\t\tmeta nfproto ipv4 oifname @wanif udp dport { %s } ct original packets %s meta mark set meta mark | %s ct mark set ct mark | %s counter queue flags bypass to %s comment "z2_udp_out"\n' \
				"$_udp_ports" "$_udp_out_range" "$Z2_POSTNAT_MARK" "$Z2_FWMARK" "$Z2_QNUM"
		fi
	fi
	if [ "$_disable_ipv6" != "1" ] && [ -n "$_wanif6_elems" ]; then
		if [ -n "$_tcp_ports" ] && [ -n "$_tcp_out_range" ]; then
			printf '\t\tmeta nfproto ipv6 oifname @wanif6 tcp dport { %s } ct original packets %s meta mark set meta mark | %s ct mark set ct mark | %s counter queue flags bypass to %s comment "z2_tcp_out"\n' \
				"$_tcp_ports" "$_tcp_out_range" "$Z2_POSTNAT_MARK" "$Z2_FWMARK" "$Z2_QNUM"
		fi
		if [ -n "$_udp_ports" ] && [ -n "$_udp_out_range" ]; then
			printf '\t\tmeta nfproto ipv6 oifname @wanif6 udp dport { %s } ct original packets %s meta mark set meta mark | %s ct mark set ct mark | %s counter queue flags bypass to %s comment "z2_udp_out"\n' \
				"$_udp_ports" "$_udp_out_range" "$Z2_POSTNAT_MARK" "$Z2_FWMARK" "$Z2_QNUM"
		fi
	fi
	printf '\t}\n\n'

	# Prenat incoming hook & rules
	printf '\tchain prenat_hook {\n'
	printf '\t\ttype filter hook prerouting priority dstnat - 1; policy accept;\n'
	printf '\t\tct mark & %s == 0 jump prenat\n' "$Z2_EXCLUDED_CTMARK"
	printf '\t}\n\n'

	printf '\tchain prenat {\n'
	if [ -n "$_wanif_elems" ]; then
		if [ -n "$_tcp_ports" ] && [ -n "$_tcp_in_range" ]; then
			printf '\t\tmeta nfproto ipv4 iifname @wanif tcp sport { %s } ct reply packets %s ct mark set ct mark | %s queue flags bypass to %s\n' \
				"$_tcp_ports" "$_tcp_in_range" "$Z2_FWMARK" "$Z2_QNUM"
		fi
		if [ -n "$_udp_ports" ] && [ -n "$_udp_in_range" ]; then
			printf '\t\tmeta nfproto ipv4 iifname @wanif udp sport { %s } ct reply packets %s ct mark set ct mark | %s queue flags bypass to %s\n' \
				"$_udp_ports" "$_udp_in_range" "$Z2_FWMARK" "$Z2_QNUM"
		fi
	fi
	if [ "$_disable_ipv6" != "1" ] && [ -n "$_wanif6_elems" ]; then
		if [ -n "$_tcp_ports" ] && [ -n "$_tcp_in_range" ]; then
			printf '\t\tmeta nfproto ipv6 iifname @wanif6 tcp sport { %s } ct reply packets %s ct mark set ct mark | %s queue flags bypass to %s\n' \
				"$_tcp_ports" "$_tcp_in_range" "$Z2_FWMARK" "$Z2_QNUM"
		fi
		if [ -n "$_udp_ports" ] && [ -n "$_udp_in_range" ]; then
			printf '\t\tmeta nfproto ipv6 iifname @wanif6 udp sport { %s } ct reply packets %s ct mark set ct mark | %s queue flags bypass to %s\n' \
				"$_udp_ports" "$_udp_in_range" "$Z2_FWMARK" "$Z2_QNUM"
		fi
	fi
	printf '\t}\n'

	# TTL-expired ICMP filtering
	if [ "$_filter_ttl_icmp" = "1" ]; then
		printf '\n\tchain prerouting_icmp {\n'
		printf '\t\ttype filter hook prerouting priority dstnat + 1; policy accept;\n'
		printf '\t\ticmp type time-exceeded ct state invalid drop\n'
		printf '\t\ticmp type time-exceeded ct mark & %s != 0 drop\n' "$Z2_FWMARK"
		if [ "$_disable_ipv6" != "1" ]; then
			printf '\t\ticmpv6 type time-exceeded ct state invalid drop\n'
			printf '\t\ticmpv6 type time-exceeded ct mark & %s != 0 drop\n' "$Z2_FWMARK"
		fi
		printf '\t}\n'
	fi

	# Flow offloading (hardware or software)
	if [ -n "$_flow_elems" ] && { [ "$_flowoffload" = "hardware" ] || [ "$_flowoffload" = "software" ]; }; then
		printf '\n\tflowtable ft {\n'
		printf '\t\thook ingress priority filter - 1;\n'
		printf '\t\tdevices = { %s };\n' "$_flow_elems"
		[ "$_flowoffload" = "hardware" ] && printf '\t\tflags offload;\n'
		printf '\t}\n\n'

		printf '\tchain forward_hook {\n'
		printf '\t\ttype filter hook forward priority filter - 1; policy accept;\n'
		[ -n "$_wanif_elems" ] && printf '\t\tmeta nfproto ipv4 oifname @wanif jump flow_offload\n'
		if [ "$_disable_ipv6" != "1" ] && [ -n "$_wanif6_elems" ]; then
			printf '\t\tmeta nfproto ipv6 oifname @wanif6 jump flow_offload\n'
		fi
		printf '\t}\n\n'

		printf '\tchain flow_offload {\n'
		printf '\t\tct mark & %s != 0 meta l4proto { tcp, udp } flow add @ft\n' "$Z2_EXCLUDED_CTMARK"
		if [ -n "$_tcp_ports" ] && [ -n "$_tcp_out_range" ]; then
			printf '\t\ttcp dport { %s } ct original packets %s return\n' "$_tcp_ports" "$_tcp_out_range"
		fi
		if [ -n "$_udp_ports" ] && [ -n "$_udp_out_range" ]; then
			printf '\t\tudp dport { %s } ct original packets %s return\n' "$_udp_ports" "$_udp_out_range"
		fi
		printf '\t\tmeta l4proto { tcp, udp } flow add @ft\n'
		printf '\t\tmeta l4proto { tcp, udp } counter comment "z2_offload_fallback"\n'
		printf '\t}\n'
	fi

	printf '}\n'
}

z2_nft_start() {
	_ports_env="${1:-$Z2_RUN_DIR/ports.env}"
	mkdir -p "$Z2_RUN_DIR" 2>/dev/null || true
	if [ -d "$Z2_RUN_DIR" ] && [ -w "$Z2_RUN_DIR" ]; then
		_tmp_nft="${Z2_RUN_DIR}/ruleset.nft.tmp.$$"
	else
		_tmp_nft="/tmp/zapret2-nft.tmp.$$"
	fi

	if ! z2_nft_generate "$_ports_env" > "$_tmp_nft"; then
		rm -f "$_tmp_nft"
		return 1
	fi

	if _err="$(nft -f "$_tmp_nft" 2>&1)"; then
		rm -f "$_tmp_nft"
		z2_log info "nftables table inet ${Z2_NFT_TABLE:-zapret2_wrt} applied"
		return 0
	fi

	_snippet="$(sed -n '1,40p' "$_tmp_nft" 2>/dev/null || head -n 40 "$_tmp_nft" 2>/dev/null || true)"
	rm -f "$_tmp_nft"
	z2_log err "nft -f failed: ${_err}"
	[ -n "$_snippet" ] && z2_log err "ruleset snippet: ${_snippet}"
	return 1
}

z2_nft_stop() {
	nft delete table inet "${Z2_NFT_TABLE:-zapret2_wrt}" 2>/dev/null || true
	return 0
}

z2_nft_reload() {
	z2_nft_start "${1:-$Z2_RUN_DIR/ports.env}"
}

z2_nft_table_exists() {
	nft list table inet "${Z2_NFT_TABLE:-zapret2_wrt}" >/dev/null 2>&1
}

z2_nft_packets_counters() {
	_z2_counters="$(nft list chain inet "${Z2_NFT_TABLE:-zapret2_wrt}" postnat 2>/dev/null)" || return 1
	printf '%s\n' "$_z2_counters" | awk '
		/z2_tcp_out/ {
			for (i = 1; i < NF; i++) {
				if (i > 1 && $(i - 1) == "counter" && $i == "packets" && $(i + 1) ~ /^[0-9]+$/) {
					has_tcp = 1; tcp += $(i + 1)
					break
				}
			}
			next
		}
		/z2_udp_out/ {
			for (i = 1; i < NF; i++) {
				if (i > 1 && $(i - 1) == "counter" && $i == "packets" && $(i + 1) ~ /^[0-9]+$/) {
					has_udp = 1; udp += $(i + 1)
					break
				}
			}
		}
		END {
			printf "%s %s\n", (has_tcp ? sprintf("%.0f",tcp) : "-"), (has_udp ? sprintf("%.0f",udp) : "-")
		}
	'
}
