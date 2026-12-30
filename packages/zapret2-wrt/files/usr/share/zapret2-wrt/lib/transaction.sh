# Run all file preparation in a private directory. args.conf always names the
# final files. Only the copy handed to nfqws2 for verification uses scratch paths.
_z2_prepare() (
	_stage="$1"
	_live="$Z2_ETC_DIR"
	Z2_ETC_DIR="$2"
	Z2_UCI_FILE="$3"
	[ -s "$Z2_UCI_FILE" ] || { echo "missing configuration" >&2; exit 1; }
	mkdir -p "$_stage" || exit 1
	cp "$Z2_UCI_FILE" "$_stage/active.uci" || exit 1
	Z2_UCI_FILE="$_stage/active.uci"
	Z2_STAGING=1
	Z2_AUTOHOSTLIST_FILE="${Z2_AUTOHOSTLIST_FILE:-$_live/lists/autohostlist.txt}"
	if [ "${4:-}" = render ]; then
		z2_prepare_lists "$_stage/lists" && z2_render "$_stage/args.conf" "$_stage/ports.env"
		exit $?
	fi
	# nfqws2 checks hostlist access *after* dropping privileges. The parent
	# transaction, backup, UCI and import directories must stay private.
	_check="$(mktemp -d /tmp/z2-lists.XXXXXX)" || exit 1
	trap 'rm -rf "$_check"' EXIT
	z2_prepare_lists "$_check/lists" || exit 1
	z2_render "$_stage/args.conf" "$_stage/ports.env" || exit 1
	if [ -f "$Z2_ETC_DIR/lists/autohostlist.txt" ]; then
		cp "$Z2_ETC_DIR/lists/autohostlist.txt" "$_check/auto.txt" || exit 1
	else
		: > "$_check/auto.txt" || exit 1
	fi
	_z2_ensure_autohostlist_owner "$_check/auto.txt"
	if [ "$(id -u)" = 0 ]; then
		chmod 0600 "$_check/auto.txt" &&
			chmod 0711 "$_check" "$_check/lists" &&
			chmod 0644 "$_check/lists/"*.txt || exit 1
	fi
	Z2_FROM="${Z2_LISTS_DIR:-$Z2_RUN_DIR/lists}" Z2_AUTO="$Z2_AUTOHOSTLIST_FILE" Z2_TO="$_check" awk '
		function remap(s, from, to,    p) {
			p=index(s,from)
			if (p) return substr(s,1,p-1) to substr(s,p+length(from))
			return s
		}
		{ s=remap($0,ENVIRON["Z2_FROM"] "/",ENVIRON["Z2_TO"] "/lists/")
		  print remap(s,ENVIRON["Z2_AUTO"],ENVIRON["Z2_TO"] "/auto.txt") }
	' "$_stage/args.conf" > "$_stage/check.conf" || exit 1
	z2_validate "$_stage/check.conf" "$_stage/ports.env" || exit 1
	mv "$_check/lists" "$_stage/lists"
)

_z2_activate_files() (
	_stage="$1"
	# These moves stay within tmpfs. Keep the old generation until every
	# rename succeeds, including the files used for status and hotplug.
	mkdir "$_stage/before" || exit 1
	if [ "$(id -u)" = 0 ]; then
		chmod a+x "$Z2_RUN_DIR" || exit 1
	fi
	if [ "$(z2_uci_get main autohostlist 0)" = 1 ]; then
		mkdir -p "$Z2_ETC_DIR/lists" && : >> "$Z2_ETC_DIR/lists/autohostlist.txt" || exit 1
		_z2_ensure_autohostlist_owner "$Z2_ETC_DIR/lists/autohostlist.txt"
	fi
	_done=""
	for _file in lists args.conf ports.env active.uci; do
		if { [ ! -e "$Z2_RUN_DIR/$_file" ] || mv "$Z2_RUN_DIR/$_file" "$_stage/before/"; } &&
		   mv "$_stage/$_file" "$Z2_RUN_DIR/"; then
			_done="$_done $_file"
		else
			for _item in $_done; do mv "$Z2_RUN_DIR/$_item" "$_stage/"; done
			for _item in "$_stage/before"/*; do [ ! -e "$_item" ] || mv "$_item" "$Z2_RUN_DIR/"; done
			exit 1
		fi
	done
)

cmd_render() (
	mkdir -p "$Z2_RUN_DIR" || exit 1
	_tmp="$(mktemp -d "$Z2_RUN_DIR/render.XXXXXX")" || exit 1
	trap 'rm -rf "$_tmp"' EXIT
	_z2_prepare "$_tmp" "$Z2_ETC_DIR" "$(_z2_cfg_src)" "${1:-render}" && _z2_activate_files "$_tmp"
)

cmd_validate() (
	if [ "$#" -ge 1 ]; then
		z2_validate "$1" "${2:-}"
		exit $?
	fi
	mkdir -p "$Z2_RUN_DIR" || exit 1
	_tmp="$(mktemp -d "$Z2_RUN_DIR/validate.XXXXXX")" || exit 1
	trap 'rm -rf "$_tmp"' EXIT
	_z2_prepare "$_tmp" "$Z2_ETC_DIR" "$(_z2_cfg_src)"
)

_z2_pack_sources() (
	cd "$1" || exit 1
	_archive="$2"
	set --
	for _item in ./* ./.[!.]* ./..?*; do
		case "$_item" in ./last-good|./previous) continue ;; esac
		[ -e "$_item" ] && set -- "$@" "$_item"
	done
	if [ "$#" -gt 0 ]; then
		tar -czf "$_archive" "$@" && tar -tzf "$_archive" >/dev/null
	else
		: > "$_archive"
	fi
)

_z2_unpack_sources() {
	[ -f "$1" ] && mkdir -p "$2" && { [ ! -s "$1" ] || tar -xzf "$1" -C "$2"; }
}

_z2_snapshot() (
	# Compress before writing to flash. Never replace a known-good snapshot
	# with the unconfirmed UCI values visible before a restart.
	umask 077
	mkdir "$1" && cp "$2/args.conf" "$2/ports.env" "$1/" &&
	cp "$2/active.uci" "$1/zapret2" &&
	_z2_pack_sources "$3" "$1/sources.tar.gz" &&
	(cd "$1" && sha256sum zapret2 args.conf ports.env sources.tar.gz > SHA256SUMS)
)

_z2_snapshot_valid() (
	cd "$1" && [ -s SHA256SUMS ] && sha256sum -c SHA256SUMS >/dev/null
)

_z2_rotate() (
	cd "$Z2_ETC_DIR" || exit 1
	if [ -d previous ]; then mv previous "$1/retired" || exit 1; fi
	if [ -d last-good ] && ! mv last-good previous; then
		[ ! -d "$1/retired" ] || mv "$1/retired" previous
		exit 1
	fi
	if ! mv "$1/pending" last-good; then
		[ ! -d previous ] || mv previous last-good
		[ ! -d "$1/retired" ] || mv "$1/retired" previous
		exit 1
	fi
)

_z2_restart_checked() {
	Z2_PREPARED=1 Z2_SUPPRESS_INIT_EVENT=1 "$Z2_INIT_SCRIPT" restart || {
		printf 'zapret2-ctl: init restart failed\n' >&2
		return 1
	}
	if [ "${Z2_SKIP_RUNTIME_CHECKS:-0}" != 1 ]; then
		sleep 2
		z2_runtime_check >&2 || return 1
	fi
	rm -f "$Z2_RUN_DIR/manual-stop"
}

_z2_sync_cron() {
	if command -v z2_watchdog_sync >/dev/null 2>&1; then z2_watchdog_sync || return 1; fi
	if command -v z2_update_cron_sync >/dev/null 2>&1; then z2_update_cron_sync || return 1; fi
	return 0
}

# A restore/update stages a complete replacement on the same filesystem.
# Keep the old directory and UCI until both the launch and cron sync succeed.
_z2_switch_sources() {
	cp -a "$1" "$_disk/new" && chmod 0755 "$_disk/new" || return 1
	case "$_cfg" in
		"$Z2_ETC_DIR"/*) cp -p "$2" "$_disk/new/${_cfg#"$Z2_ETC_DIR"/}" || return 1 ;;
		*) cp -p "$2" "$_disk/config.new" && cp -p "$_cfg" "$_disk/config.old" || return 1 ;;
	esac
	mv "$Z2_ETC_DIR" "$_disk/old" || return 1
	mv "$_disk/new" "$Z2_ETC_DIR" || return 1
	for _history in last-good previous; do
		[ ! -e "$_disk/old/$_history" ] || mv "$_disk/old/$_history" "$Z2_ETC_DIR/" || return 1
	done
	[ ! -f "$_disk/config.new" ] || mv -f "$_disk/config.new" "$_cfg"
}

_z2_undo_switch() {
	[ -d "$_disk/old" ] || return 0
	if [ -d "$Z2_ETC_DIR" ]; then
		for _history in last-good previous; do
			[ ! -e "$Z2_ETC_DIR/$_history" ] || mv "$Z2_ETC_DIR/$_history" "$_disk/old/" || return 1
		done
		mv "$Z2_ETC_DIR" "$_disk/rejected" || return 1
	fi
	mv "$_disk/old" "$Z2_ETC_DIR" || return 1
	[ ! -f "$_disk/config.old" ] || mv -f "$_disk/config.old" "$_cfg"
}

_z2_stage_snapshot() {
	_z2_snapshot_valid "$1" && _z2_unpack_sources "$1/sources.tar.gz" "$2" &&
	_z2_prepare "$3" "$2" "$1/zapret2"
}

_z2_recover() {
	if [ "$_replace" = 1 ]; then
		_z2_undo_switch || return 1
		if [ -s "$_ram/ready/before/active.uci" ]; then
			_z2_activate_files "$_ram/ready/before" || return 1
			export Z2_UCI_FILE="$Z2_RUN_DIR/active.uci"
		else
			cmd_render checked || return 1
		fi
	else
		_good="$Z2_ETC_DIR/last-good"
		if ! _z2_stage_snapshot "$_good" "$_ram/recover" "$_ram/restart"; then
			# No history on the first attempt. Invalidate the rejected generation
			# instead of leaving it available to status, hotplug or a later start.
			for _item in args.conf ports.env active.uci lists; do
				rm -rf "$Z2_RUN_DIR/$_item"
				[ ! -e "$_ram/ready/before/$_item" ] || mv "$_ram/ready/before/$_item" "$Z2_RUN_DIR/"
			done
			echo "zapret2-ctl: no valid last-good snapshot to restore" >&2
			return 1
		fi
		# A successful restore must not require another full copy on flash
		# until after all files have been validated.
		_z2_switch_sources "$_ram/recover" "$_good/zapret2" || { _z2_undo_switch; return 1; }
		_z2_activate_files "$_ram/restart" || return 1
	fi
	_z2_sync_cron && _z2_restart_checked || return 1
	_z2_emit_or_record rollback "failed $_reason" "$_prev"
	echo "zapret2-ctl: previous configuration restored and verified" >&2
	return 0
}

_z2_transaction() (
	_reason="$1"
	_source="${2:-$Z2_ETC_DIR}"
	_cfg="$(_z2_cfg_src)"
	_input="${3:-$_cfg}"
	_replace=0
	[ "$_source" = "$Z2_ETC_DIR" ] || _replace=1
	[ -d "$_source" ] && [ -s "$_input" ] || { echo "incomplete configuration" >&2; exit 1; }
	_ram="$(mktemp -d "$Z2_RUN_DIR/apply.XXXXXX")" || exit 1
	_disk="$(mktemp -d "$Z2_ETC_DIR.tx.XXXXXX")" || { rm -rf "$_ram"; exit 1; }
	_keep=0
	trap 'rm -rf "$_ram"; [ "$_keep" = 1 ] || rm -rf "$_disk"' EXIT
	if [ "$_replace" = 1 ]; then
		[ ! -e "$_source/last-good" ] && [ ! -e "$_source/previous" ] || exit 1
		[ "$(Z2_UCI_FILE="$_input" z2_uci_get main mode '')" ] || { echo "invalid config" >&2; exit 1; }
	fi
	if [ "$_replace" = 1 ] && [ -z "$Z2_UCI_FILE" ] && command -v uci >/dev/null 2>&1; then
		# Validate the full UCI syntax with the native parser, without loading
		# unrelated pending changes from the default delta directory.
		mkdir "$_ram/config" "$_ram/delta" &&
			cp "$_input" "$_ram/config/zapret2" &&
			uci -q -c "$_ram/config" -P "$_ram/delta" show zapret2 >/dev/null ||
			{ echo "invalid UCI configuration" >&2; exit 1; }
	fi
	_z2_prepare "$_ram/ready" "$_source" "$_input" || exit 1
	_prev="$(awk -F"'" '/^PRESET_ID=/ {print $2; exit}' "$Z2_RUN_DIR/ports.env" 2>/dev/null)"
	_record=1
	case "$_reason" in debug_temp|debug_off|debug_timeout|deferred) _record=0 ;; esac
	if [ "$_record" = 1 ]; then
		_z2_snapshot "$_ram/snap" "$_ram/ready" "$_source" || exit 1
		if _z2_snapshot_valid "$Z2_ETC_DIR/last-good" &&
		   cmp -s "$_ram/snap/SHA256SUMS" "$Z2_ETC_DIR/last-good/SHA256SUMS" &&
		   cmp -s "$_input" "$_cfg" &&
		   cmp -s "$_ram/ready/args.conf" "$Z2_RUN_DIR/args.conf" &&
		   cmp -s "$_ram/ready/ports.env" "$Z2_RUN_DIR/ports.env" &&
		   z2_runtime_check >/dev/null 2>&1 &&
		   { [ "$_replace" = 0 ] || { _z2_pack_sources "$Z2_ETC_DIR" "$_ram/live.tgz" &&
		       cmp -s "$_ram/live.tgz" "$_ram/snap/sources.tar.gz"; }; }; then
			exit 0
		fi
		cp -a "$_ram/snap" "$_disk/pending" && _z2_snapshot_valid "$_disk/pending" || exit 1
	fi
	if [ "$_replace" = 1 ]; then
		_keep=1
		if ! _z2_switch_sources "$_source" "$_input"; then
			_z2_undo_switch || exit 3
			_keep=0
			exit 1
		fi
		if [ "$_reason" = deferred ]; then _keep=0; exit 0; fi
	fi
	if ! _z2_activate_files "$_ram/ready"; then
		_z2_undo_switch || exit 3
		_keep=0
		exit 1
	fi
	if _z2_restart_checked && { [ "$_replace" = 0 ] || _z2_sync_cron; } &&
	   { [ "$_record" = 0 ] || _z2_rotate "$_disk"; }; then
		_keep=0
		_event=strategy_changed
		[ "$_reason" != rollback ] || _event=rollback
		_z2_emit_or_record "$_event" "$_reason" "$_prev"
		exit 0
	fi
	# A temporary debug request never switches persistent sources. Restore
	# the exact runtime generation, including its previous debug flag.
	if [ "$_record" = 0 ]; then
		if [ -s "$_ram/ready/before/args.conf" ] &&
		   _z2_activate_files "$_ram/ready/before" && _z2_restart_checked; then
			exit 2
		fi
		exit 3
	fi
	_keep=1
	if _z2_recover; then _keep=0; exit 2; fi
	# Retain a rescue directory only if a filesystem operation itself failed.
	if [ -d "$Z2_ETC_DIR" ] && [ -s "$_cfg" ] && [ -s "$Z2_RUN_DIR/active.uci" ] &&
	   cmp -s "$_cfg" "$Z2_RUN_DIR/active.uci"; then _keep=0; fi
	if [ ! -d "$_disk/old" ] && [ ! -f "$_disk/config.old" ]; then _keep=0; fi
	if [ "$_keep" = 1 ]; then printf 'Preserved recovery files in %s\n' "$_disk" >&2; fi
	echo "zapret2-ctl: restoration not confirmed" >&2
	exit 3
)

cmd_apply() {
	case "${1:-}" in
		'') _z2_transaction manual ;;
		--reason) _z2_transaction "${2:-manual}" ;;
		--reason=*) _z2_transaction "${1#--reason=}" ;;
		*) printf 'zapret2-ctl apply: unknown option: %s\n' "$1" >&2; return 1 ;;
	esac
}

cmd_rollback() (
	_good="$Z2_ETC_DIR/previous"
	[ -f "$_good/SHA256SUMS" ] || _good="$Z2_ETC_DIR/last-good"
	_z2_snapshot_valid "$_good" || { echo 'no valid snapshot to restore' >&2; exit 1; }
	_tmp="$(mktemp -d "$Z2_RUN_DIR/rollback.XXXXXX")" || exit 1
	trap 'rm -rf "$_tmp"' EXIT
	_z2_unpack_sources "$_good/sources.tar.gz" "$_tmp" || exit 1
	_z2_transaction rollback "$_tmp" "$_good/zapret2"
)
