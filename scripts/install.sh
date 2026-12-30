#!/bin/sh
set -eu

REPO="${Z2_REPO:-DaDoro/zapret2-wrt}"
VERSION="latest"
INSTALL_LUCI=1
ADD_FEED=0
DRY_RUN=0
ASSUME_YES=0
KEY_SHA256=""
TMPDIR_Z2=""
restore_feed=0
marker=""
old_id=""
svc=/etc/init.d/zapret2-wrt
restore_service=0

# The pre-removal script in older IPKs stops and disables the service
# before the new package's preinst can see its original state.
restore_service_state() {
	[ "$restore_service" = 1 ] || return 0
	[ -x "$svc" ] || return 1
	if "$svc" enabled; then
		[ "$was_enabled" = 1 ] || "$svc" disable || return 1
	else
		[ "$was_enabled" = 0 ] || "$svc" enable || return 1
	fi
	if [ "$was_running" = 1 ] && ! "$svc" running >/dev/null 2>&1; then
		"$svc" start || return 1
		"$svc" running >/dev/null 2>&1 || return 1
	fi
	restore_service=0
}

install_packages() {
	if [ -x "$svc" ]; then
		was_enabled=0
		was_running=0
		if "$svc" enabled; then was_enabled=1; fi
		if "$svc" running >/dev/null 2>&1; then was_running=1; fi
		restore_service=1
	fi
	"$@"
	restore_service_state || die "Could not restore the previous service state. Check $svc status."
}

cleanup() {
	restore_service_state || warn "Could not restore the previous service state. Check $svc status."
	if [ "$restore_feed" = 1 ]; then
		for _dst in "$feed_file" "$key_file" "${marker:-}"; do
			[ -n "$_dst" ] || continue
			_old="$TMPDIR_Z2/old.${_dst##*/}"
			if [ -f "$_old" ]; then
				cp "$_old" "$_dst" || warn "Could not restore $_dst"
			else
				rm -f "$_dst"
			fi
		done
	fi
	[ -z "$TMPDIR_Z2" ] || rm -rf "$TMPDIR_Z2"
}
trap cleanup EXIT
trap 'exit 1' INT TERM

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
  --add-feed              Trust the signed repository and install by name (latest only)
  --key-sha256 HASH       Pin public key SHA-256 (required when rotating a key)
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

# Accept package releases only, independently of JSON whitespace and key order.
package_tags() {
	tr -d '\r\n' < "$1" | awk '{
		while (match($0, /"tag_name"[[:space:]]*:[[:space:]]*"v?[0-9]+\.[0-9]+\.[0-9]+-r[0-9]+"/)) {
			tag = substr($0, RSTART, RLENGTH)
			gsub(/^.*:"?|[[:space:]"]/, "", tag)
			print tag
			$0 = substr($0, RSTART + RLENGTH)
		}
	}'
}

resolve_release_tag() {
	if [ "$VERSION" != latest ]; then
		TAG="v${VERSION#v}"
	else
		_api="https://api.github.com/repos/${REPO}/releases"
		_json="$TMPDIR_Z2/release.json"
		TAG=""
		if fetch_file "$_api/latest" "$_json"; then
			TAG="$(package_tags "$_json" | head -n 1)"
		fi
		if [ -z "$TAG" ]; then
			fetch_file "$_api?per_page=30" "$_json" || die "Could not fetch releases"
			TAG="$(package_tags "$_json" | awk '
				{ t=$0; sub(/^v/, ""); split($0,v,/\.|-r/)
				  for (i=1; i<=4; i++) {
				    if (v[i]+0 < best[i]+0) break
				    if (v[i]+0 > best[i]+0 || !tag) {
				      tag=t
				      for (j=1; j<=4; j++) best[j]=v[j]
				      break
				    }
				  }
				} END { print tag }')"
		fi
		[ -n "$TAG" ] || die "Could not resolve a package release for $REPO"
	fi
	PKG_VER="${TAG#v}"
	if [ "$VERSION" = latest ] && [ -f /usr/share/zapret2-wrt/VERSION ]; then
		awk -v nextver="$PKG_VER" '
			NR==1 {
				split(nextver,a,/\.|-r/); split($0,b,/\.|-r/)
				for(i=1; i<=4; i++) if(a[i]+0 != b[i]+0) exit (a[i]+0 < b[i]+0)
			}' /usr/share/zapret2-wrt/VERSION || die "Automatic downgrade to $PKG_VER refused"
	fi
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
			if (f !~ /^[A-Za-z0-9._+-]+$/) next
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

# Verify both repository indexes before changing trust or repository configuration.
prepare_key() {
	mkdir "$TMPDIR_Z2/keys"
	if [ "$PKG_MGR" = apk ]; then
		key_name=zapret2-wrt.rsa.pub
		key_url="$_pages_base/apk/$key_name"
		key_file="/etc/apk/keys/$key_name"
		known_key="$key_file"
	else
		key_name=zapret2-wrt.pub
		key_url="$_pages_base/ipk/$key_name"
		marker="/etc/opkg/$key_name"
		known_key="$marker"
	fi
	key_tmp="$TMPDIR_Z2/keys/$key_name"
	fetch_file "$key_url" "$key_tmp" || die "Could not download signing key: $key_url"
	[ "$(wc -c < "$key_tmp")" -le 4096 ] || die "Invalid key size"
	key_hash="$(sha256sum "$key_tmp" | awk '{print $1}')"
	log "Signing key SHA-256: $key_hash"
	if [ -n "$KEY_SHA256" ]; then
		[ "$key_hash" = "$KEY_SHA256" ] || die "Signing key SHA-256 mismatch"
	elif [ -f "$known_key" ]; then
		[ "$(sha256sum "$known_key" | awk '{print $1}')" = "$key_hash" ] ||
			die "Signing key changed. Verify its fingerprint independently and pass --key-sha256."
	fi

	if [ "$PKG_MGR" = apk ]; then
		# Never install additional, unchecked keys from a multi-key PEM.
		awk 'NR==1 && /^-----BEGIN PUBLIC KEY-----$/ { next }
		     /^-----END PUBLIC KEY-----$/ && !done { done=1; next }
		     done || !/^[A-Za-z0-9+\/=]+$/ { bad=1 }
		     END { exit bad || !done }' "$key_tmp" || die "Invalid APK signing key"
	else
		grep -Eq '^option[[:space:]]+check_signature([[:space:]]+1)?[[:space:]]*$' /etc/opkg.conf ||
			die "Enable opkg signature verification before adding the feed"
		fingerprint="$(usign -F -p "$key_tmp")" || die "Invalid usign signing key"
		printf '%s\n' "$fingerprint" | grep -Eq '^[0-9a-f]{16}$' || die "Invalid usign fingerprint"
		key_file="/etc/opkg/keys/$fingerprint"
		if [ -f "$marker" ]; then
			old_id="$(usign -F -p "$marker")" || die "Invalid existing key"
			printf '%s\n' "$old_id" | grep -Eq '^[0-9a-f]{16}$' || die "Invalid old fingerprint"
		fi
	fi
}

verify_index() {
	_arch="$1"
	if [ "$PKG_MGR" = apk ]; then
		_index="$_pages_base/apk/$_arch/packages.adb"
		fetch_file "$_index" "$TMPDIR_Z2/packages.adb" || die "Missing $_index"
		apk --keys-dir "$TMPDIR_Z2/keys" verify "$TMPDIR_Z2/packages.adb" ||
			die "Invalid signature for $_index"
		printf '%s\n' "$_index" >> "$TMPDIR_Z2/feed"
	else
		_index="$_pages_base/ipk/$_arch"
		for _part in Packages.gz Packages.sig; do
			fetch_file "$_index/$_part" "$TMPDIR_Z2/$_part" || die "Missing $_index/$_part"
		done
		gzip -dc "$TMPDIR_Z2/Packages.gz" > "$TMPDIR_Z2/Packages"
		usign -V -m "$TMPDIR_Z2/Packages" -p "$key_tmp" || die "Invalid signature for $_index"
		printf 'src/gz %s %s\n' "$2" "$_index" >> "$TMPDIR_Z2/feed"
	fi
}

configure_feed() {
	prepare_key
	if [ "$PKG_MGR" = apk ]; then
		feed_file=/etc/apk/repositories.d/zapret2-wrt.list
	else
		feed_file=/etc/opkg/customfeeds.conf
		if [ -f "$feed_file" ]; then
			awk '$1 != "src/gz" || $2 !~ /^zapret2_wrt(_luci)?$/' "$feed_file" > "$TMPDIR_Z2/feed"
		fi
	fi
	verify_index "$ARCH" zapret2_wrt
	if [ "$INSTALL_LUCI" = 1 ]; then
		verify_index "$LUCI_ARCH" zapret2_wrt_luci
	fi

	for _dst in "$feed_file" "$key_file" "${marker:-}"; do
		[ -n "$_dst" ] || continue
		if [ -f "$_dst" ]; then
			cp "$_dst" "$TMPDIR_Z2/old.${_dst##*/}"
		fi
	done
	restore_feed=1
	mkdir -p "${feed_file%/*}" "${key_file%/*}"
	cp "$key_tmp" "$key_file"
	[ -z "${marker:-}" ] || cp "$key_tmp" "$marker"
	cp "$TMPDIR_Z2/feed" "$feed_file"

	set -- zapret2-wrt
	[ "$INSTALL_LUCI" = 0 ] || set -- "$@" luci-app-zapret2-wrt
	if [ "$PKG_MGR" = apk ]; then
		apk update
		# Adding by name also replaces an existing world pin from a file install.
		install_packages apk add --upgrade "$@"
		for _pkg in "$@"; do
			grep -Fxq "$_pkg" /etc/apk/world || die "World still pins $_pkg"
		done
	else
		opkg update
		install_packages opkg install "$@"
		if [ -n "${old_id:-}" ] && [ "$old_id" != "$fingerprint" ]; then
			rm -f "/etc/opkg/keys/$old_id"
		fi
	fi
	restore_feed=0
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
		--key-sha256)
			[ "$#" -ge 2 ] || die "Missing value for --key-sha256"
			KEY_SHA256="$2"
			shift 2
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

if [ "$ADD_FEED" = 1 ] && [ "$VERSION" != latest ]; then
	die "Use --version without --add-feed to select a fixed package version"
fi
if [ "$VERSION" != latest ] && ! is_safe_token "$VERSION"; then die "Invalid version"; fi
if [ "$VERSION" != latest ] && ! printf '%s\n' "$VERSION" | grep -Eq '^v?[0-9]+\.[0-9]+\.[0-9]+-r[0-9]+$'; then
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
if [ "$ADD_FEED" = 1 ]; then
	log "  Trust and install the repository signing key from GitHub Pages."
	if [ "$PKG_MGR" = apk ]; then
		log "  APK signing key: /etc/apk/keys/zapret2-wrt.rsa.pub"
	else
		log "  opkg signing key: /etc/opkg/keys/<fingerprint>"
	fi
fi

check_conflicts
check_overlay_space

_owner_lc="$(printf '%s' "${REPO%%/*}" | tr '[:upper:]' '[:lower:]')"
_repo_name="${REPO#*/}"
_pages_base="https://${_owner_lc}.github.io/${_repo_name}"

if [ "$DRY_RUN" = 1 ]; then
	log "[dry-run] No downloads or changes"
	if [ "$ADD_FEED" = 1 ]; then
		if [ "$PKG_MGR" = apk ]; then
			log "Verify signed indexes and write /etc/apk/repositories.d/zapret2-wrt.list"
			log "$_pages_base/apk/$ARCH/packages.adb"
			[ "$INSTALL_LUCI" = 0 ] || log "$_pages_base/apk/noarch/packages.adb"
			log "apk update && apk add zapret2-wrt [luci-app-zapret2-wrt] --upgrade"
		else
			log "Verify Packages.sig and write /etc/opkg/customfeeds.conf"
			log "opkg update && opkg install zapret2-wrt [luci-app-zapret2-wrt]"
		fi
	else
		log "Download release files and verify SHA256SUMS"
		if [ "$PKG_MGR" = apk ]; then
			log "Verify with temporary keys and run apk add <core.apk> [<luci.apk>]"
		else
			log "opkg update && opkg install <core.ipk> [<luci.ipk>]"
		fi
	fi
	exit 0
fi

if [ "$ASSUME_YES" -ne 1 ]; then
	[ -t 0 ] || die "Non-interactive installation requires --yes"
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

install_files() {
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

	set -- "$CORE_FILE"
	[ -z "$LUCI_FILE" ] || set -- "$@" "$LUCI_FILE"
	if [ "$PKG_MGR" = apk ]; then
		prepare_key
		apk --keys-dir "$TMPDIR_Z2/keys" verify "$@"
		for trusted in /etc/apk/keys/*.pub; do
			if [ -f "$trusted" ] && [ "$trusted" != "$key_file" ]; then
				cp "$trusted" "$TMPDIR_Z2/keys/"
			fi
		done
		install_packages apk --keys-dir "$TMPDIR_Z2/keys" add "$@"
	else
		opkg update
		install_packages opkg install "$@"
	fi
}

TMPDIR_Z2="$(mktemp -d /tmp/z2-install.XXXXXX)"
had_config=0
if [ -f /etc/config/zapret2 ]; then had_config=1; fi
if [ "$ADD_FEED" = 1 ]; then
	configure_feed
else
	install_files
fi

if [ "$had_config" = 0 ] && command -v uci >/dev/null 2>&1; then
	uci set "zapret2.updates.presets_repo=${REPO}"
	uci commit zapret2
	log "Configured zapret2.updates.presets_repo='${REPO}'."
fi

log "Installation complete. Check the service with zapret2-ctl status."
