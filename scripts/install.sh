#!/bin/sh
set -eu

REPO="${Z2_REPO:-DaDoro/zapret2-wrt}"
VERSION="latest"
INSTALL_LUCI=1
ADD_FEED=0
DRY_RUN=0
ASSUME_YES=0
TMPDIR_Z2="/tmp/z2-install.$$"

cleanup() {
	rm -rf "$TMPDIR_Z2"
}
trap cleanup EXIT INT TERM

log() {
	printf '%s\n' "$*"
}

warn() {
	printf 'WARNING: %s\n' "$*" >&2
}

die() {
	printf 'ERROR: %s\n' "$*" >&2
	exit 1
}

usage() {
	cat <<'EOF'
Usage: install.sh [OPTIONS]

Install zapret2-wrt (and optionally luci-app-zapret2-wrt) on OpenWrt
23.05/24.10 (opkg) or 25.12+ (apk).

Options:
  --repo <owner/repo>     GitHub repository hosting releases (default: $Z2_REPO or DaDoro/zapret2-wrt)
  --version <ver|latest>  Release tag/version to install (default: latest)
  --no-luci               Skip installing luci-app-zapret2-wrt
  --add-feed              Add the GitHub Pages package feed (and on apk, install the repo signing key into /etc/apk/keys/zapret2-wrt.rsa.pub)
  --dry-run               Print planned actions without downloading or modifying the system
  --yes                   Proceed without interactive confirmation
  -h, --help              Show this help message and exit
EOF
}

is_safe_repo() {
	case "$1" in
		*..*|./*|*/.|/*|*/|*/*/*) return 1 ;;
	esac
	Z2_CHECK="$1" awk 'BEGIN {
		s = ENVIRON["Z2_CHECK"]
		if (s !~ /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/) exit 1
		exit 0
	}'
}

is_safe_token() {
	Z2_CHECK="$1" awk 'BEGIN {
		s = ENVIRON["Z2_CHECK"]
		if (s !~ /^[A-Za-z0-9._+-]+$/) exit 1
		exit 0
	}'
}

fetch_file() {
	_url="$1"
	_out="$2"
	rm -f "$_out"
	_tried=0
	if command -v curl >/dev/null 2>&1; then
		_tried=1
		if curl -fsSL --connect-timeout 10 --max-time 60 -o "$_out" "$_url" && [ -s "$_out" ]; then
			return 0
		fi
		rm -f "$_out"
	fi
	if command -v uclient-fetch >/dev/null 2>&1; then
		_tried=1
		if uclient-fetch -q --timeout=30 -O "$_out" "$_url" && [ -s "$_out" ]; then
			return 0
		fi
		rm -f "$_out"
	fi
	if [ "$_tried" -eq 0 ]; then
		die "Neither curl nor uclient-fetch is available."
	fi
	return 1
}

detect_pkg_mgr() {
	if command -v apk >/dev/null 2>&1; then
		PKG_MGR="apk"
		ARCH="$(apk --print-arch 2>/dev/null || true)"
		LUCI_ARCH="noarch"
	elif command -v opkg >/dev/null 2>&1; then
		PKG_MGR="opkg"
		ARCH="$(opkg print-architecture 2>/dev/null | awk '
			$1 == "arch" && $2 != "all" && $2 != "noarch" {
				prio = ($3 + 0)
				if (!found || prio >= best_prio) {
					best_prio = prio
					best_arch = $2
					found = 1
				}
			}
			END { if (found) print best_arch }
		' || true)"
		LUCI_ARCH="all"
	else
		die "Could not detect OpenWrt package manager (neither apk nor opkg found)."
	fi

	if [ -z "$ARCH" ]; then
		die "Failed to detect system architecture via ${PKG_MGR}."
	fi
	if ! is_safe_token "$ARCH"; then
		die "Detected unexpected architecture name: ${ARCH}"
	fi
}

is_pkg_installed() {
	_pkg="$1"
	if [ "$PKG_MGR" = "apk" ]; then
		apk info -e "$_pkg" >/dev/null 2>&1
	else
		opkg list-installed 2>/dev/null | awk -v p="$_pkg" '$1 == p { found = 1 } END { exit !found }'
	fi
}

check_conflicts() {
	CONFLICTS=""
	for _c in zapret zapret2; do
		if is_pkg_installed "$_c"; then
			if [ -z "$CONFLICTS" ]; then
				CONFLICTS="$_c"
			else
				CONFLICTS="$CONFLICTS $_c"
			fi
		fi
	done

	if [ -n "$CONFLICTS" ]; then
		warn "Conflicting package(s) installed: ${CONFLICTS}"
		log "Migration steps:"
		log "  1. Back up any custom lists or rules from /opt/zapret or /opt/zapret2."
		for _c in $CONFLICTS; do
			log "  2. Stop/disable and remove ${_c}:"
			if [ "$PKG_MGR" = "apk" ]; then
				log "     [ -x /etc/init.d/${_c} ] && /etc/init.d/${_c} stop && /etc/init.d/${_c} disable"
				log "     apk del ${_c}"
			else
				log "     [ -x /etc/init.d/${_c} ] && /etc/init.d/${_c} stop && /etc/init.d/${_c} disable"
				log "     opkg remove ${_c}"
			fi
		done
		log "  3. Re-run this installer."
		if [ "$DRY_RUN" -ne 1 ]; then
			die "Aborting due to conflicting package(s): ${CONFLICTS}"
		fi
	fi
}

check_overlay_space() {
	if [ "$INSTALL_LUCI" -eq 1 ]; then
		MIN_KB=750
	else
		MIN_KB=650
	fi

	if ! [ -d /overlay ]; then
		warn "/overlay directory not found; skipping free space check."
		return 0
	fi

	FREE_KB="$(df -k /overlay 2>/dev/null | awk 'NR > 1 && NF >= 4 { avail = $4 } END { print avail }' || true)"
	case "$FREE_KB" in
		''|*[!0-9]*)
			warn "Could not determine free space on /overlay; skipping free space check."
			return 0
			;;
	esac

	log "Overlay free space: ${FREE_KB} KiB (minimum required: ${MIN_KB} KiB)"
	if [ "$FREE_KB" -lt "$MIN_KB" ]; then
		warn "Insufficient free space on /overlay (${FREE_KB} KiB < ${MIN_KB} KiB)."
		if [ "$DRY_RUN" -ne 1 ]; then
			die "Free at least ${MIN_KB} KiB on /overlay (or pass --no-luci if applicable) and retry."
		fi
	fi
}

resolve_release_tag() {
	if [ "$VERSION" != "latest" ]; then
		TAG="$VERSION"
		PKG_VER="${TAG#v}"
		return 0
	fi

	_api_latest="https://api.github.com/repos/${REPO}/releases/latest"
	_rel_json="$TMPDIR_Z2/release.json"
	fetch_file "$_api_latest" "$_rel_json" || die "Failed to fetch latest release metadata from ${_api_latest}"

	TAG="$(awk '
		match($0, /"tag_name"[[:space:]]*:[[:space:]]*"[^"]+"/) {
			s = substr($0, RSTART, RLENGTH)
			sub(/^"tag_name"[[:space:]]*:[[:space:]]*"/, "", s)
			sub(/"$/, "", s)
			print s
			exit
		}
	' "$_rel_json")"

	if [ -z "$TAG" ] || [ "$TAG" = "presets-latest" ]; then
		_api_list="https://api.github.com/repos/${REPO}/releases?per_page=30"
		_list_json="$TMPDIR_Z2/releases.json"
		fetch_file "$_api_list" "$_list_json" || die "Failed to fetch release list from ${_api_list}"
		TAG="$(tr '\n' ' ' < "$_list_json" | awk '{ gsub(/\{"url"/, "\n{\"url\""); print }' | awk '
			match($0, /"tag_name"[[:space:]]*:[[:space:]]*"[^"]+"/) {
				s = substr($0, RSTART, RLENGTH)
				sub(/^"tag_name"[[:space:]]*:[[:space:]]*"/, "", s)
				sub(/"$/, "", s)
				if (s != "presets-latest") {
					print s
					exit
				}
			}
		')"
	fi

	if [ -z "$TAG" ]; then
		die "Could not resolve latest release tag for ${REPO}."
	fi
	if ! is_safe_token "$TAG"; then
		die "Resolved unexpected release tag: ${TAG}"
	fi
	PKG_VER="${TAG#v}"
}

find_asset_in_sums() {
	_sums_file="$1"
	_pkg_name="$2"
	_arch_pat="$3"
	_ext="$4"
	awk -v pkg="$_pkg_name" -v arch="$_arch_pat" -v ext="$_ext" '
		NF >= 2 {
			f = $2
			sub(/^\*/, "", f)
			sub(/^\.\//, "", f)
			if (f ~ ("^" pkg "[-_].*[-_]" arch "\\." ext "$")) {
				print f
				exit
			}
			if (arch == "any" && f ~ ("^" pkg "[-_].*\\." ext "$")) {
				print f
				exit
			}
		}
	' "$_sums_file"
}

verify_sha256() {
	_sums_file="$1"
	_asset_name="$2"
	_file_path="$3"

	command -v sha256sum >/dev/null 2>&1 || die "sha256sum is required to verify downloaded packages."

	_expected="$(awk -v name="$_asset_name" '
		NF >= 2 {
			f = $2
			sub(/^\*/, "", f)
			sub(/^\.\//, "", f)
			if (f == name) {
				print $1
				exit
			}
		}
	' "$_sums_file")"

	if [ -z "$_expected" ]; then
		die "SHA-256 entry for ${_asset_name} not found in SHA256SUMS."
	fi

	_actual="$(sha256sum "$_file_path" | awk '{print $1}')"
	if [ "$_actual" != "$_expected" ]; then
		die "SHA-256 mismatch for ${_asset_name} (expected ${_expected}, got ${_actual})."
	fi
	log "SHA-256 verified: ${_asset_name}"
}

has_apk_signing_key() {
	for _k in /etc/apk/keys/zapret2-wrt*.pub; do
		if [ -f "$_k" ]; then
			return 0
		fi
	done
	return 1
}

install_apk_signing_key() {
	_key_pages_base="$1"
	_key_url="${_key_pages_base}/apk/zapret2-wrt.rsa.pub"
	_tmp_key="$TMPDIR_Z2/zapret2-wrt.rsa.pub"
	_dst_key="/etc/apk/keys/zapret2-wrt.rsa.pub"

	if ! fetch_file "$_key_url" "$_tmp_key"; then
		warn "Could not download APK signing key from ${_key_url}; falling back to --allow-untrusted if no key is installed."
		return 0
	fi

	_key_size="$(wc -c < "$_tmp_key" | awk '{print $1}')"
	if [ -z "$_key_size" ] || [ "$_key_size" -le 0 ] || [ "$_key_size" -gt 4096 ]; then
		rm -f "$_tmp_key"
		warn "Downloaded APK signing key has unexpected size; leaving /etc/apk/keys unchanged."
		return 0
	fi

	if ! grep -q '^-----BEGIN PUBLIC KEY-----$' "$_tmp_key" || ! grep -q '^-----END PUBLIC KEY-----$' "$_tmp_key"; then
		rm -f "$_tmp_key"
		warn "Downloaded APK signing key is not a valid PEM public key; leaving /etc/apk/keys unchanged."
		return 0
	fi

	mkdir -p /etc/apk/keys
	chmod 0644 "$_tmp_key"
	mv "$_tmp_key" "$_dst_key"
	log "Installed APK signing key: /etc/apk/keys/zapret2-wrt.rsa.pub (remove anytime with: rm -f /etc/apk/keys/zapret2-wrt.rsa.pub)"
}

configure_feed() {
	_owner="$(printf '%s' "${REPO%%/*}" | tr '[:upper:]' '[:lower:]')"
	_name="${REPO#*/}"
	_pages_base="https://${_owner}.github.io/${_name}"

	if [ "$PKG_MGR" = "apk" ]; then
		_feed_dir="/etc/apk/repositories.d"
		_feed_file="${_feed_dir}/zapret2-wrt.list"
		mkdir -p "$_feed_dir"
		{
			printf '%s/apk/%s\n' "$_pages_base" "$ARCH"
			if [ "$INSTALL_LUCI" -eq 1 ]; then
				printf '%s/apk/%s\n' "$_pages_base" "$LUCI_ARCH"
			fi
		} > "$_feed_file"
		log "Added APK feed to ${_feed_file}"
	else
		_feed_file="/etc/opkg/customfeeds.conf"
		mkdir -p /etc/opkg
		_tmp_feed="$TMPDIR_Z2/customfeeds.conf"
		if [ -f "$_feed_file" ]; then
			grep -Ev '^src/gz[[:space:]]+zapret2_wrt(_luci)?[[:space:]]' "$_feed_file" > "$_tmp_feed" || true
		else
			: > "$_tmp_feed"
		fi
		printf 'src/gz zapret2_wrt %s/ipk/%s\n' "$_pages_base" "$ARCH" >> "$_tmp_feed"
		if [ "$INSTALL_LUCI" -eq 1 ]; then
			printf 'src/gz zapret2_wrt_luci %s/ipk/%s\n' "$_pages_base" "$LUCI_ARCH" >> "$_tmp_feed"
		fi
		mv "$_tmp_feed" "$_feed_file"
		log "Added opkg feed to ${_feed_file}"
	fi
}

while [ "$#" -gt 0 ]; do
	case "$1" in
		--repo)
			[ "$#" -ge 2 ] || die "Missing value for --repo"
			REPO="$2"
			shift 2
			;;
		--repo=*)
			REPO="${1#--repo=}"
			shift
			;;
		--version)
			[ "$#" -ge 2 ] || die "Missing value for --version"
			VERSION="$2"
			shift 2
			;;
		--version=*)
			VERSION="${1#--version=}"
			shift
			;;
		--no-luci)
			INSTALL_LUCI=0
			shift
			;;
		--add-feed)
			ADD_FEED=1
			shift
			;;
		--dry-run)
			DRY_RUN=1
			shift
			;;
		--yes|-y)
			ASSUME_YES=1
			shift
			;;
		-h|--help)
			usage
			exit 0
			;;
		*)
			die "Unknown option: $1 (use --help for usage)"
			;;
	esac
done

if [ "$REPO" = "USER/zapret2-wrt" ] && [ "$DRY_RUN" -ne 1 ]; then
	die "Repository is still set to placeholder 'USER/zapret2-wrt'. Pass --repo <owner/repo> or set Z2_REPO."
fi

if ! is_safe_repo "$REPO"; then
	die "Invalid repository format '${REPO}'. Expected <owner/repo>."
fi

if [ "$VERSION" != "latest" ] && ! is_safe_token "$VERSION"; then
	die "Invalid version value '${VERSION}'."
fi

detect_pkg_mgr

log "zapret2-wrt installer"
log "  Repository:      ${REPO}"
log "  Version:         ${VERSION}"
log "  Package manager: ${PKG_MGR}"
log "  Architecture:    ${ARCH}"
if [ "$INSTALL_LUCI" -eq 1 ]; then
	log "  LuCI package:    yes (${LUCI_ARCH})"
else
	log "  LuCI package:    no (--no-luci)"
fi
if [ "$ADD_FEED" -eq 1 ]; then
	log "  Add feed:        yes"
else
	log "  Add feed:        no"
fi
if [ "$PKG_MGR" = "apk" ]; then
	if [ "$ADD_FEED" -eq 1 ]; then
		if has_apk_signing_key; then
			log "  APK signing key: already present in /etc/apk/keys (will refresh /etc/apk/keys/zapret2-wrt.rsa.pub)"
		else
			log "  APK signing key: will install /etc/apk/keys/zapret2-wrt.rsa.pub"
		fi
	else
		if has_apk_signing_key; then
			log "  APK signing key: already present in /etc/apk/keys"
		else
			log "  APK signing key: not modified (pass --add-feed to trust repo key & feed)"
		fi
	fi
fi

check_conflicts
check_overlay_space

_owner_lc="$(printf '%s' "${REPO%%/*}" | tr '[:upper:]' '[:lower:]')"
_repo_name="${REPO#*/}"
_pages_base="https://${_owner_lc}.github.io/${_repo_name}"

if [ "$DRY_RUN" -eq 1 ]; then
	if [ "$VERSION" = "latest" ]; then
		_plan_tag="<latest>"
		_plan_ver="<ver>"
	else
		_plan_tag="$VERSION"
		_plan_ver="${VERSION#v}"
	fi
	_dl_base="https://github.com/${REPO}/releases/download/${_plan_tag}"
	log ""
	log "[dry-run] Planned actions (no downloads, no system changes):"
	if [ "$VERSION" = "latest" ]; then
		log "  - Resolve latest release tag via https://api.github.com/repos/${REPO}/releases/latest"
	fi
	log "  - Download ${_dl_base}/SHA256SUMS"
	if [ "$PKG_MGR" = "apk" ]; then
		log "  - Download ${_dl_base}/zapret2-wrt-${_plan_ver}-${ARCH}.apk"
		if [ "$INSTALL_LUCI" -eq 1 ]; then
			log "  - Download ${_dl_base}/luci-app-zapret2-wrt-${_plan_ver}.apk"
		fi
		log "  - Verify SHA-256 checksums via sha256sum"
		if [ "$ADD_FEED" -eq 1 ]; then
			log "  - Download ${_pages_base}/apk/zapret2-wrt.rsa.pub -> /etc/apk/keys/zapret2-wrt.rsa.pub"
			log "  - Run: apk add <core.apk> [<luci.apk>]"
			log "  - Write /etc/apk/repositories.d/zapret2-wrt.list (${_pages_base}/apk/${ARCH})"
		elif has_apk_signing_key; then
			log "  - Run: apk add <core.apk> [<luci.apk>]"
		else
			log "  - Run: apk add --allow-untrusted <core.apk> [<luci.apk>]"
		fi
	else
		log "  - Download ${_dl_base}/zapret2-wrt_${_plan_ver}_${ARCH}.ipk"
		if [ "$INSTALL_LUCI" -eq 1 ]; then
			log "  - Download ${_dl_base}/luci-app-zapret2-wrt_${_plan_ver}_${LUCI_ARCH}.ipk"
		fi
		log "  - Verify SHA-256 checksums via sha256sum"
		log "  - Run: opkg install <core.ipk> [<luci.ipk>]"
		if [ "$ADD_FEED" -eq 1 ]; then
			log "  - Update /etc/opkg/customfeeds.conf (${_pages_base}/ipk/${ARCH})"
		fi
	fi
	log "  - Run: uci set zapret2.updates.presets_repo='${REPO}' && uci commit zapret2"
	log "  - Run: /etc/init.d/zapret2-wrt enable && /etc/init.d/zapret2-wrt start"
	exit 0
fi

if [ "$ASSUME_YES" -ne 1 ] && [ -t 0 ]; then
	printf 'Proceed with installation? [y/N]: '
	read -r _ans || _ans=""
	case "$_ans" in
		y|Y|yes|YES) ;;
		*)
			log "Installation cancelled."
			exit 0
			;;
	esac
fi

mkdir -p "$TMPDIR_Z2"
resolve_release_tag
log "Resolved release tag: ${TAG} (package version: ${PKG_VER})"

DL_BASE="https://github.com/${REPO}/releases/download/${TAG}"
SUMS_FILE="$TMPDIR_Z2/SHA256SUMS"
log "Downloading SHA256SUMS..."
fetch_file "${DL_BASE}/SHA256SUMS" "$SUMS_FILE" || die "Failed to download ${DL_BASE}/SHA256SUMS"

if [ "$PKG_MGR" = "apk" ]; then
	CORE_ASSET="$(find_asset_in_sums "$SUMS_FILE" "zapret2-wrt" "$ARCH" "apk")"
	[ -n "$CORE_ASSET" ] || CORE_ASSET="zapret2-wrt-${PKG_VER}-${ARCH}.apk"
else
	CORE_ASSET="$(find_asset_in_sums "$SUMS_FILE" "zapret2-wrt" "$ARCH" "ipk")"
	[ -n "$CORE_ASSET" ] || CORE_ASSET="zapret2-wrt_${PKG_VER}_${ARCH}.ipk"
fi

CORE_FILE="$TMPDIR_Z2/$CORE_ASSET"
log "Downloading ${CORE_ASSET}..."
fetch_file "${DL_BASE}/${CORE_ASSET}" "$CORE_FILE" || die "Failed to download ${DL_BASE}/${CORE_ASSET}"
verify_sha256 "$SUMS_FILE" "$CORE_ASSET" "$CORE_FILE"

LUCI_FILE=""
if [ "$INSTALL_LUCI" -eq 1 ]; then
	if [ "$PKG_MGR" = "apk" ]; then
		LUCI_ASSET="$(find_asset_in_sums "$SUMS_FILE" "luci-app-zapret2-wrt" "any" "apk")"
		[ -n "$LUCI_ASSET" ] || LUCI_ASSET="luci-app-zapret2-wrt-${PKG_VER}.apk"
	else
		LUCI_ASSET="$(find_asset_in_sums "$SUMS_FILE" "luci-app-zapret2-wrt" "all" "ipk")"
		[ -n "$LUCI_ASSET" ] || LUCI_ASSET="luci-app-zapret2-wrt_${PKG_VER}_all.ipk"
	fi
	LUCI_FILE="$TMPDIR_Z2/$LUCI_ASSET"
	log "Downloading ${LUCI_ASSET}..."
	fetch_file "${DL_BASE}/${LUCI_ASSET}" "$LUCI_FILE" || die "Failed to download ${DL_BASE}/${LUCI_ASSET}"
	verify_sha256 "$SUMS_FILE" "$LUCI_ASSET" "$LUCI_FILE"
fi

log "Installing package(s) via ${PKG_MGR}..."
if [ "$PKG_MGR" = "apk" ]; then
	if [ "$ADD_FEED" -eq 1 ]; then
		install_apk_signing_key "$_pages_base"
	fi
	if has_apk_signing_key; then
		if [ -n "$LUCI_FILE" ]; then
			apk add "$CORE_FILE" "$LUCI_FILE"
		else
			apk add "$CORE_FILE"
		fi
	else
		warn "No zapret2-wrt APK signing key found in /etc/apk/keys; using --allow-untrusted (SHA-256 already verified)."
		if [ -n "$LUCI_FILE" ]; then
			apk add --allow-untrusted "$CORE_FILE" "$LUCI_FILE"
		else
			apk add --allow-untrusted "$CORE_FILE"
		fi
	fi
else
	if [ -n "$LUCI_FILE" ]; then
		opkg install "$CORE_FILE" "$LUCI_FILE"
	else
		opkg install "$CORE_FILE"
	fi
fi

if [ "$ADD_FEED" -eq 1 ]; then
	configure_feed
fi

if command -v uci >/dev/null 2>&1; then
	uci set "zapret2.updates.presets_repo=${REPO}"
	uci commit zapret2
	log "Configured zapret2.updates.presets_repo='${REPO}'."
fi

if [ -x /etc/init.d/zapret2-wrt ]; then
	/etc/init.d/zapret2-wrt enable
	/etc/init.d/zapret2-wrt start
	log "Enabled and started zapret2-wrt."
fi

log "Installation complete."
