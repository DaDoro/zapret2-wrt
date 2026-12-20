'use strict';
'require baseclass';
'require rpc';
'require ui';

/* Read RPC methods (16) */
var callStatus = rpc.declare({
	object: 'zapret2',
	method: 'status'
});

var callPresets = rpc.declare({
	object: 'zapret2',
	method: 'presets'
});

var callFakes = rpc.declare({
	object: 'zapret2',
	method: 'fakes'
});

var callListStats = rpc.declare({
	object: 'zapret2',
	method: 'list_stats'
});

var callListShow = rpc.declare({
	object: 'zapret2',
	method: 'list_show',
	params: ['name', 'scope']
});

var callCheckDomain = rpc.declare({
	object: 'zapret2',
	method: 'check_domain',
	params: ['domain']
});

var callDevices = rpc.declare({
	object: 'zapret2',
	method: 'devices'
});

var callHooksList = rpc.declare({
	object: 'zapret2',
	method: 'hooks_list'
});

var callWatchdogStatus = rpc.declare({
	object: 'zapret2',
	method: 'watchdog_status'
});

var callNftDump = rpc.declare({
	object: 'zapret2',
	method: 'nft_dump'
});

var callLogs = rpc.declare({
	object: 'zapret2',
	method: 'logs',
	params: ['lines']
});

var callCustomProfileGet = rpc.declare({
	object: 'zapret2',
	method: 'custom_profile_get',
	params: ['from_preset']
});

var callBackupExport = rpc.declare({
	object: 'zapret2',
	method: 'backup_export'
});

var callTestStatus = rpc.declare({
	object: 'zapret2',
	method: 'test_status'
});

var callTestReport = rpc.declare({
	object: 'zapret2',
	method: 'test_report'
});

var callUpdateCheck = rpc.declare({
	object: 'zapret2',
	method: 'update_check',
	params: ['url']
});

/* Write RPC methods (18) */
var callServiceAction = rpc.declare({
	object: 'zapret2',
	method: 'service_action',
	params: ['action']
});

var callValidate = rpc.declare({
	object: 'zapret2',
	method: 'validate'
});

var callApply = rpc.declare({
	object: 'zapret2',
	method: 'apply',
	params: ['reason']
});

var callRollback = rpc.declare({
	object: 'zapret2',
	method: 'rollback'
});

var callSetToggle = rpc.declare({
	object: 'zapret2',
	method: 'set_toggle',
	params: ['key', 'value']
});

var callListUpdate = rpc.declare({
	object: 'zapret2',
	method: 'list_update',
	params: ['name', 'action', 'entries']
});

var callDeviceAction = rpc.declare({
	object: 'zapret2',
	method: 'device_action',
	params: ['action', 'target']
});

var callImportBat = rpc.declare({
	object: 'zapret2',
	method: 'import_bat',
	params: ['content', 'mode', 'id', 'name']
});

var callHookTest = rpc.declare({
	object: 'zapret2',
	method: 'hook_test',
	params: ['reason']
});

var callWatchdogSet = rpc.declare({
	object: 'zapret2',
	method: 'watchdog_set',
	params: ['enabled', 'interval']
});

var callFixFw4Offload = rpc.declare({
	object: 'zapret2',
	method: 'fix_fw4_offload'
});

var callCustomProfileSet = rpc.declare({
	object: 'zapret2',
	method: 'custom_profile_set',
	params: ['content', 'validate_only']
});

var callFakeUpload = rpc.declare({
	object: 'zapret2',
	method: 'fake_upload',
	params: ['name', 'data_b64']
});

var callDebugTemp = rpc.declare({
	object: 'zapret2',
	method: 'debug_temp',
	params: ['enabled', 'minutes']
});

var callBackupRestore = rpc.declare({
	object: 'zapret2',
	method: 'backup_restore',
	params: ['data_b64']
});

var callTestStart = rpc.declare({
	object: 'zapret2',
	method: 'test_start',
	params: ['mode', 'targets', 'timeout']
});

var callTestStop = rpc.declare({
	object: 'zapret2',
	method: 'test_stop'
});

var callUpdatePresets = rpc.declare({
	object: 'zapret2',
	method: 'update_presets',
	params: ['url']
});

/* UCI commit helper */
var callUciCommit = rpc.declare({
	object: 'uci',
	method: 'commit',
	params: ['config']
});

function isValidUintMax(tok, maxLen, maxVal) {
	if (!tok || tok.length > maxLen)
		return false;
	if (!/^[0-9]+$/.test(tok))
		return false;
	if (tok.length > 1 && tok.charAt(0) === '0')
		return false;
	var v = parseInt(tok, 10);
	return v >= 0 && v <= maxVal;
}

function isValidIpv4(ip) {
	var parts = ip.split('.');
	if (parts.length !== 4)
		return false;
	for (var i = 0; i < 4; i++) {
		if (!isValidUintMax(parts[i], 3, 255))
			return false;
	}
	return true;
}

function isValidIpv6(ip) {
	if (!/^[0-9a-f:]+$/.test(ip))
		return false;
	if (ip.indexOf(':') === -1)
		return false;
	if (ip.indexOf(':::') !== -1)
		return false;
	var dcolon = ip.indexOf('::');
	if (dcolon !== -1 && ip.indexOf('::', dcolon + 2) !== -1)
		return false;
	return true;
}

function showNotification(msg, kind, timeout) {
	var content = E('p', {}, String(msg == null ? '' : msg));
	if (typeof ui.addTimeLimitedNotification === 'function') {
		ui.addTimeLimitedNotification(null, content, timeout || 5000, kind);
	} else {
		ui.addNotification(null, content, kind);
	}
}

function fallbackCopy(text) {
	var ta = document.createElement('textarea');
	ta.value = text;
	ta.setAttribute('readonly', 'readonly');
	ta.style.position = 'fixed';
	ta.style.top = '-9999px';
	ta.style.left = '-9999px';
	document.body.appendChild(ta);
	ta.select();
	var ok = false;
	try {
		ok = document.execCommand('copy');
	} catch (e) {
		ok = false;
	}
	document.body.removeChild(ta);
	return ok;
}

return baseclass.extend({
	/* Read RPC */
	status: function() { return callStatus(); },
	presets: function() { return callPresets(); },
	fakes: function() { return callFakes(); },
	listStats: function() { return callListStats(); },
	listShow: function(name, scope) { return callListShow(name, scope); },
	checkDomain: function(domain) { return callCheckDomain(domain); },
	devices: function() { return callDevices(); },
	hooksList: function() { return callHooksList(); },
	watchdogStatus: function() { return callWatchdogStatus(); },
	nftDump: function() { return callNftDump(); },
	logs: function(lines) { return callLogs(lines); },
	customProfileGet: function(from_preset) { return callCustomProfileGet(from_preset); },
	backupExport: function() { return callBackupExport(); },
	testStatus: function() { return callTestStatus(); },
	testReport: function() { return callTestReport(); },
	updateCheck: function(url) { return callUpdateCheck(url); },

	/* Write RPC */
	serviceAction: function(action) { return callServiceAction(action); },
	validate: function() { return callValidate(); },
	apply: function(reason) { return callApply(reason); },
	rollback: function() { return callRollback(); },
	setToggle: function(key, value) { return callSetToggle(key, value); },
	listUpdate: function(name, action, entries) { return callListUpdate(name, action, entries); },
	deviceAction: function(action, target) { return callDeviceAction(action, target); },
	importBat: function(content, mode, id, name) { return callImportBat(content, mode, id, name); },
	hookTest: function(reason) { return callHookTest(reason); },
	watchdogSet: function(enabled, interval) { return callWatchdogSet(enabled, interval); },
	fixFw4Offload: function() { return callFixFw4Offload(); },
	customProfileSet: function(content, validate_only) { return callCustomProfileSet(content, validate_only); },
	fakeUpload: function(name, data_b64) { return callFakeUpload(name, data_b64); },
	debugTemp: function(enabled, minutes) { return callDebugTemp(enabled, minutes); },
	backupRestore: function(data_b64) { return callBackupRestore(data_b64); },
	testStart: function(mode, targets, timeout) { return callTestStart(mode, targets, timeout); },
	testStop: function() { return callTestStop(); },
	updatePresets: function(url) { return callUpdatePresets(url); },

	/* UCI */
	uciCommit: function(config) { return callUciCommit(config); },

	/* Stylesheet loader */
	loadCss: function() {
		if (document.getElementById('z2-css'))
			return;
		var href = '/luci-static/resources/zapret2/zapret2.css';
		if (typeof L !== 'undefined' && typeof L.resource === 'function') {
			try {
				href = L.resource('zapret2/zapret2.css');
			} catch (e) {
				href = '/luci-static/resources/zapret2/zapret2.css';
			}
		}
		var link = document.createElement('link');
		link.id = 'z2-css';
		link.rel = 'stylesheet';
		link.href = href;
		document.head.appendChild(link);
	},

	/* Formatters */
	formatUptime: function(sec) {
		var s = parseInt(sec, 10);
		if (isNaN(s) || s < 0)
			return '—';
		var d = Math.floor(s / 86400);
		s %= 86400;
		var h = Math.floor(s / 3600);
		s %= 3600;
		var m = Math.floor(s / 60);
		s %= 60;
		var parts = [];
		if (d > 0)
			parts.push(d + 'd');
		if (h > 0 || d > 0)
			parts.push(h + 'h');
		if (m > 0 || h > 0 || d > 0)
			parts.push(m + 'm');
		if (parts.length < 3)
			parts.push(s + 's');
		return parts.join(' ');
	},

	formatBytes: function(bytes) {
		var n = Number(bytes);
		if (isNaN(n) || n < 0)
			return '—';
		if (n < 1024)
			return Math.round(n) + ' B';
		var units = ['KiB', 'MiB', 'GiB', 'TiB'];
		var val = n / 1024;
		var idx = 0;
		while (val >= 1024 && idx < units.length - 1) {
			val /= 1024;
			idx++;
		}
		return (val >= 100 ? val.toFixed(0) : val.toFixed(1)) + ' ' + units[idx];
	},

	formatKb: function(kb) {
		var n = Number(kb);
		if (isNaN(n) || n < 0)
			return '—';
		return this.formatBytes(n * 1024);
	},

	formatTimestamp: function(ts) {
		if (ts == null || ts === '' || ts === 0 || ts === '0')
			return '—';
		var num = Number(ts);
		var d;
		if (!isNaN(num) && isFinite(num)) {
			d = new Date(num < 1e12 ? num * 1000 : num);
		} else {
			d = new Date(ts);
		}
		if (isNaN(d.getTime()))
			return '—';
		try {
			return d.toLocaleString();
		} catch (e) {
			return d.toISOString();
		}
	},

	/* Client-side list cleaning matching lib/lists.sh */
	cleanDomainLines: function(text, isIp) {
		var rawLines = String(text == null ? '' : text).replace(/\r/g, '').split('\n');
		var seen = Object.create(null);
		var out = [];
		var nonEmpty = 0;

		for (var i = 0; i < rawLines.length; i++) {
			var raw = rawLines[i].trim();
			if (!raw)
				continue;
			nonEmpty++;

			var s = rawLines[i].replace(/#.*$/, '').trim();
			if (!s)
				continue;

			if (isIp) {
				s = s.toLowerCase();
				var slash = s.indexOf('/');
				var addr = s;
				var pfx = '';
				if (slash !== -1) {
					if (s.indexOf('/', slash + 1) !== -1)
						continue;
					addr = s.slice(0, slash);
					pfx = s.slice(slash + 1);
				}
				if (/^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$/.test(addr)) {
					if (!isValidIpv4(addr))
						continue;
					if (pfx !== '' && !isValidUintMax(pfx, 2, 32))
						continue;
				} else if (addr.indexOf(':') !== -1) {
					if (!isValidIpv6(addr))
						continue;
					if (pfx !== '' && !isValidUintMax(pfx, 3, 128))
						continue;
				} else {
					continue;
				}
				if (!seen[s]) {
					seen[s] = true;
					out.push(s);
				}
			} else {
				var exact = false;
				if (s.charAt(0) === '^') {
					exact = true;
					s = s.slice(1).trim();
				}
				s = s.toLowerCase();
				s = s.replace(/^(https?|ftp|wss?):\/\//, '');
				s = s.replace(/[/?#].*$/, '');
				s = s.replace(/^[^@]*@/, '');
				s = s.replace(/:[0-9]+$/, '');
				s = s.replace(/^\.+/, '');
				s = s.replace(/\.+$/, '');
				if (!exact && s.slice(0, 4) === 'www.')
					s = s.slice(4);

				if (!/^[a-z0-9][a-z0-9.-]*[a-z0-9]$/.test(s))
					continue;
				if (s.indexOf('.') === -1 || s.indexOf('..') !== -1 ||
				    s.indexOf('-.') !== -1 || s.indexOf('.-') !== -1)
					continue;

				var entry = exact ? ('^' + s) : s;
				if (!seen[entry]) {
					seen[entry] = true;
					out.push(entry);
				}
			}
		}

		return {
			text: out.join('\n'),
			lines: out,
			count: out.length,
			removed: Math.max(0, nonEmpty - out.length)
		};
	},

	/* Status & diagnostics metadata */
	healthMeta: function(health) {
		switch (health) {
		case 'ok':
			return { cls: 'ok', label: _('Running'), symbol: '●' };
		case 'degraded':
			return { cls: 'warn', label: _('Degraded'), symbol: '▲' };
		case 'stopped':
			return { cls: 'muted', label: _('Stopped'), symbol: '○' };
		case 'down':
			return { cls: 'err', label: _('Down'), symbol: '■' };
		default:
			return { cls: 'muted', label: _('Unknown'), symbol: '?' };
		}
	},

	issueInfo: function(code) {
		switch (code) {
		case 'fw4_offload_conflict':
			return {
				severity: 'err',
				title: _('Firewall software offloading conflict'),
				description: _('fw4 software flow offloading bypasses NFQUEUE and breaks DPI circumvention. Disable software offloading and use hardware offload mode instead.'),
				action: 'fix_fw4_offload'
			};
		case 'nfqws2_down':
			return {
				severity: 'err',
				title: _('nfqws2 daemon is not running'),
				description: _('The zapret2 packet processor is stopped or crashed. Start or restart the service and inspect logs if it fails again.'),
				action: 'restart'
			};
		case 'nft_missing':
			return {
				severity: 'err',
				title: _('nftables ruleset missing'),
				description: _('The inet zapret2_wrt table is not loaded, so traffic is not being queued to nfqws2. Restart the service to rebuild firewall rules.'),
				action: 'restart'
			};
		case 'queue_drops':
		case 'queue_dropped':
			return {
				severity: 'warn',
				title: _('NFQUEUE packet drops detected'),
				description: _('Packets were dropped by the netfilter queue. Consider reducing load, checking CPU usage, or checking queue configuration.'),
				action: 'diagnostics'
			};
		case 'debug_log_enabled':
		case 'debug_enabled':
			return {
				severity: 'warn',
				title: _('Debug logging is enabled'),
				description: _('Verbose logging consumes extra CPU and memory. Disable debug logging when troubleshooting is complete.'),
				action: 'disable_debug'
			};
		case 'low_flash':
			return {
				severity: 'warn',
				title: _('Low flash storage space'),
				description: _('Overlay filesystem free space is critically low. Remove unused presets, fakes, or large user lists before upgrading.'),
				action: null
			};
		case 'tcp_ts_required':
			return {
				severity: 'warn',
				title: _('TCP timestamps required'),
				description: _('The active strategy uses TCP timestamp fooling, which requires net.ipv4.tcp_timestamps=1 on the router kernel.'),
				action: 'settings'
			};
		case 'nfqueue_missing':
			return {
				severity: 'err',
				title: _('kmod-nft-queue kernel module missing'),
				description: _('The kernel NFQUEUE module for nftables is not installed or failed to load. Install kmod-nft-queue and restart.'),
				action: null
			};
		case 'presets_outdated':
			return {
				severity: 'info',
				title: _('Presets bundle may be outdated'),
				description: _('A newer preset format or bundle version is available. Review installed presets and update if needed.'),
				action: 'strategies'
			};
		default:
			return {
				severity: 'info',
				title: code ? String(code) : _('Notice'),
				description: _('Check Diagnostics for additional details.'),
				action: 'diagnostics'
			};
		}
	},

	extractError: function(res) {
		if (res == null)
			return _('Unknown error');
		if (typeof res === 'string')
			return res || _('Unknown error');
		return res.error || res.output || res.message || _('Unknown error');
	},

	/* Clipboard & notifications */
	copyText: function(text) {
		var self = this;
		var value = String(text == null ? '' : text);
		if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
			return navigator.clipboard.writeText(value).then(function() {
				self.notifySuccess(_('Copied to clipboard'));
				return true;
			}, function() {
				if (fallbackCopy(value)) {
					self.notifySuccess(_('Copied to clipboard'));
					return true;
				}
				self.notifyError(_('Failed to copy to clipboard'));
				return false;
			});
		}
		if (fallbackCopy(value)) {
			this.notifySuccess(_('Copied to clipboard'));
			return Promise.resolve(true);
		}
		this.notifyError(_('Failed to copy to clipboard'));
		return Promise.resolve(false);
	},

	notifySuccess: function(msg) { showNotification(msg, 'success', 4000); },
	notifyError: function(msg) { showNotification(msg, 'danger', 7000); },
	notifyWarning: function(msg) { showNotification(msg, 'warning', 6000); },

	/* Sticky staged-changes bar */
	createStagedBar: function(opts) {
		opts = opts || {};
		var onApply = typeof opts.onApply === 'function' ? opts.onApply : function() {};
		var onDiscard = typeof opts.onDiscard === 'function' ? opts.onDiscard : function() {};

		var isDirty = false;
		var isBusy = false;

		var textEl = E('div', { 'class': 'z2-sticky-text' });
		var detailEl = E('div', { 'class': 'z2-sticky-detail z2-muted' });

		var discardBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-reset',
			'click': function() {
				if (!isBusy)
					onDiscard();
			}
		}, _('Discard'));

		var applyBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-apply',
			'click': function() {
				if (!isBusy)
					onApply();
			}
		}, _('Save & Apply'));

		var el = E('div', { 'class': 'z2-sticky-bar' }, [
			E('div', { 'class': 'z2-sticky-info' }, [textEl, detailEl]),
			E('div', { 'class': 'z2-btn-row' }, [discardBtn, applyBtn])
		]);

		function beforeUnload(ev) {
			if (!isDirty)
				return;
			ev.preventDefault();
			ev.returnValue = '';
			return '';
		}
		window.addEventListener('beforeunload', beforeUnload);

		return {
			el: el,
			update: function(changedCount, labelsArray) {
				var count = parseInt(changedCount, 10) || 0;
				isDirty = count > 0;
				el.classList.toggle('is-dirty', isDirty);
				if (isDirty) {
					textEl.textContent = count === 1
						? _('1 unsaved change')
						: String(count) + ' ' + _('unsaved changes');
					detailEl.textContent = Array.isArray(labelsArray) && labelsArray.length > 0
						? labelsArray.join(' · ')
						: '';
				} else {
					textEl.textContent = '';
					detailEl.textContent = '';
				}
			},
			setBusy: function(busy) {
				isBusy = !!busy;
				applyBtn.disabled = isBusy;
				discardBtn.disabled = isBusy;
				applyBtn.textContent = isBusy ? _('Applying...') : _('Save & Apply');
			},
			destroy: function() {
				window.removeEventListener('beforeunload', beforeUnload);
			}
		};
	}
});
