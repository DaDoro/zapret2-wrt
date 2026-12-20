'use strict';
'require view';
'require ui';
'require dom';
'require uci';
'require zapret2.api as api';

return view.extend({
	handleSaveApply: null,
	handleSave: null,
	handleReset: null,

	load: function() {
		return Promise.all([
			uci.load('zapret2').catch(function() {}),
			L.resolveDefault(api.status(), {}),
			L.resolveDefault(api.hooksList(), {}),
			L.resolveDefault(api.watchdogStatus(), {}),
			L.resolveDefault(api.logs(100), {})
		]);
	},

	render: function(data) {
		api.loadCss();

		var isReadonly = !L.hasViewPermission();
		var currentStatus = data && data[1] ? data[1] : {};
		var currentHooks = data && data[2] ? data[2] : {};
		var currentWatchdog = data && data[3] ? data[3] : {};
		var initialLogs = data && data[4] ? data[4] : {};

		function uciGetOpt(section, option, fallback) {
			try {
				var v = uci.get('zapret2', section, option);
				return v != null ? String(v) : fallback;
			} catch (e) {
				return fallback;
			}
		}

		function uciGetListText(section, option, fallback) {
			try {
				var v = uci.get('zapret2', section, option);
				if (Array.isArray(v))
					return v.filter(function(item) { return item != null && String(item).trim() !== ''; }).join(' ');
				if (v != null)
					return String(v).trim();
				return fallback;
			} catch (e) {
				return fallback;
			}
		}

		function parseListInput(raw) {
			return String(raw == null ? '' : raw)
				.split(/[\s,]+/)
				.map(function(s) { return s.trim(); })
				.filter(function(s) { return s.length > 0; });
		}

		function isDebugEnabled(statusObj) {
			var issues = statusObj && Array.isArray(statusObj.issues) ? statusObj.issues : [];
			for (var i = 0; i < issues.length; i++) {
				if (issues[i] === 'debug_log_enabled' || issues[i] === 'debug_enabled')
					return true;
			}
			return uciGetOpt('main', 'debug_log', '0') === '1';
		}

		function hasFw4Conflict(statusObj) {
			return !!(statusObj && statusObj.network && statusObj.network.fw4_offload_conflict);
		}

		function refreshUci() {
			try {
				uci.unload('zapret2');
			} catch (e) {
				/* ignore */
			}
			return uci.load('zapret2').catch(function() {});
		}

		function refreshStatusAndState() {
			return Promise.all([
				refreshUci(),
				L.resolveDefault(api.status(), null)
			]).then(function(res) {
				if (res && res[1])
					currentStatus = res[1];
				updateConflictBanner();
				updateStatusJsonPreview();
				updateDebugBadge();
			});
		}

		function uint8ArrayToBase64(bytes) {
			var chunkSize = 8192;
			var binary = '';
			for (var i = 0; i < bytes.length; i += chunkSize) {
				var sub = bytes.subarray(i, Math.min(i + chunkSize, bytes.length));
				binary += String.fromCharCode.apply(null, sub);
			}
			return btoa(binary);
		}

		function base64ToUint8Array(b64) {
			var clean = String(b64 || '').replace(/[\s\r\n]+/g, '');
			var binary = atob(clean);
			var len = binary.length;
			var bytes = new Uint8Array(len);
			for (var i = 0; i < len; i++)
				bytes[i] = binary.charCodeAt(i);
			return bytes;
		}

		/* =========================================================
		 * Tab 1: Network & Offload
		 * ========================================================= */
		var conflictBanner = E('div', { 'class': 'z2-alert is-err z2-hidden' });
		var fixOffloadBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-apply',
			'disabled': isReadonly ? 'disabled' : null
		}, _('Fix automatically'));

		dom.content(conflictBanner, [
			E('div', { 'class': 'z2-alert-body' }, [
				E('div', { 'style': 'font-weight:600' }, _('Firewall software offloading conflict')),
				E('div', { 'class': 'z2-muted' },
					_('fw4 software flow offloading bypasses NFQUEUE and breaks DPI circumvention. Disable software offloading and switch to hardware mode.'))
			]),
			E('div', { 'class': 'z2-alert-actions' }, [fixOffloadBtn])
		]);

		function updateConflictBanner() {
			conflictBanner.classList.toggle('z2-hidden', !hasFw4Conflict(currentStatus));
		}

		var flowoffloadSelect = E('select', {
			'class': 'cbi-input-select',
			'disabled': isReadonly ? 'disabled' : null
		}, [
			E('option', { 'value': 'hardware' }, _('Hardware (recommended)')),
			E('option', { 'value': 'software' }, _('Software')),
			E('option', { 'value': 'none' }, _('None')),
			E('option', { 'value': 'donttouch' }, _('Do not touch'))
		]);
		flowoffloadSelect.value = uciGetOpt('network', 'flowoffload', 'hardware');

		var autoPortsCheck = E('input', {
			'type': 'checkbox',
			'disabled': isReadonly ? 'disabled' : null
		});
		autoPortsCheck.checked = uciGetOpt('network', 'auto_ports', '1') === '1';

		var extraTcpInput = E('input', {
			'type': 'text',
			'class': 'cbi-input-text z2-mono',
			'placeholder': _('e.g. 8443,2053'),
			'disabled': isReadonly ? 'disabled' : null
		});
		extraTcpInput.value = uciGetOpt('network', 'extra_ports_tcp', '');

		var extraUdpInput = E('input', {
			'type': 'text',
			'class': 'cbi-input-text z2-mono',
			'placeholder': _('e.g. 50000-50100'),
			'disabled': isReadonly ? 'disabled' : null
		});
		extraUdpInput.value = uciGetOpt('network', 'extra_ports_udp', '');

		var pktOutTcpInput = E('input', {
			'type': 'number',
			'class': 'cbi-input-text',
			'min': '0',
			'step': '1',
			'disabled': isReadonly ? 'disabled' : null
		});
		pktOutTcpInput.value = uciGetOpt('network', 'pkt_out_tcp', '20');

		var pktInTcpInput = E('input', {
			'type': 'number',
			'class': 'cbi-input-text',
			'min': '0',
			'step': '1',
			'disabled': isReadonly ? 'disabled' : null
		});
		pktInTcpInput.value = uciGetOpt('network', 'pkt_in_tcp', '10');

		var pktOutUdpInput = E('input', {
			'type': 'number',
			'class': 'cbi-input-text',
			'min': '0',
			'step': '1',
			'disabled': isReadonly ? 'disabled' : null
		});
		pktOutUdpInput.value = uciGetOpt('network', 'pkt_out_udp', '5');

		var pktInUdpInput = E('input', {
			'type': 'number',
			'class': 'cbi-input-text',
			'min': '0',
			'step': '1',
			'disabled': isReadonly ? 'disabled' : null
		});
		pktInUdpInput.value = uciGetOpt('network', 'pkt_in_udp', '3');

		var disableIpv6Check = E('input', {
			'type': 'checkbox',
			'disabled': isReadonly ? 'disabled' : null
		});
		disableIpv6Check.checked = uciGetOpt('network', 'disable_ipv6', '0') === '1';

		var filterTtlCheck = E('input', {
			'type': 'checkbox',
			'disabled': isReadonly ? 'disabled' : null
		});
		filterTtlCheck.checked = uciGetOpt('network', 'filter_ttl_expired_icmp', '1') === '1';

		var lanIfacesInput = E('input', {
			'type': 'text',
			'class': 'cbi-input-text z2-mono',
			'placeholder': _('lan'),
			'disabled': isReadonly ? 'disabled' : null
		});
		lanIfacesInput.value = uciGetListText('network', 'lan_ifaces', 'lan');

		var wanIfacesInput = E('input', {
			'type': 'text',
			'class': 'cbi-input-text z2-mono',
			'placeholder': _('Empty = auto-detect'),
			'disabled': isReadonly ? 'disabled' : null
		});
		wanIfacesInput.value = uciGetListText('network', 'wan_ifaces', '');

		var netResultBox = E('div', { 'class': 'z2-hidden' });
		var netSaveBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-apply',
			'disabled': isReadonly ? 'disabled' : null
		}, _('Save & Apply'));

		function showNetResult(kind, text) {
			netResultBox.className = 'z2-inline-result ' + (kind === 'ok' ? 'is-ok' : (kind === 'err' ? 'is-err' : ''));
			netResultBox.textContent = text;
		}

		fixOffloadBtn.addEventListener('click', function() {
			if (isReadonly)
				return;
			fixOffloadBtn.disabled = true;
			fixOffloadBtn.textContent = _('Fixing...');

			api.fixFw4Offload().then(function(res) {
				res = res || {};
				if (!res.ok) {
					var errMsg = api.extractError(res);
					showNetResult('err', _('Failed to fix fw4 offload conflict: %s').format(errMsg));
					api.notifyError(_('Failed to fix fw4 offload conflict: %s').format(errMsg));
					return null;
				}
				return api.apply('fix_fw4_offload').then(function(ap) {
					ap = ap || {};
					if (ap.ok) {
						api.notifySuccess(_('fw4 offload conflict fixed and applied.'));
						showNetResult('ok', _('fw4 offload conflict fixed and applied.'));
					} else if (ap.rolled_back) {
						api.notifyWarning(_('Offload updated, but apply failed and was rolled back: %s').format(api.extractError(ap)));
						showNetResult('err', _('Offload updated, but apply failed and was rolled back: %s').format(api.extractError(ap)));
					} else {
						api.notifyError(_('Offload updated, but apply failed: %s').format(api.extractError(ap)));
						showNetResult('err', _('Offload updated, but apply failed: %s').format(api.extractError(ap)));
					}
					return refreshStatusAndState().then(function() {
						flowoffloadSelect.value = uciGetOpt('network', 'flowoffload', 'hardware');
					});
				});
			}, function(err) {
				var msg = err && err.message ? err.message : String(err);
				showNetResult('err', _('Failed to fix fw4 offload conflict: %s').format(msg));
				api.notifyError(_('Failed to fix fw4 offload conflict: %s').format(msg));
			}).finally(function() {
				fixOffloadBtn.disabled = isReadonly;
				fixOffloadBtn.textContent = _('Fix automatically');
			});
		});

		function parseNonNegInt(raw) {
			var s = String(raw == null ? '' : raw).trim();
			if (!/^[0-9]+$/.test(s))
				return null;
			return parseInt(s, 10);
		}

		netSaveBtn.addEventListener('click', function() {
			if (isReadonly)
				return;

			var pktFields = [
				{ label: _('TCP packets out'), val: parseNonNegInt(pktOutTcpInput.value) },
				{ label: _('TCP packets in'), val: parseNonNegInt(pktInTcpInput.value) },
				{ label: _('UDP packets out'), val: parseNonNegInt(pktOutUdpInput.value) },
				{ label: _('UDP packets in'), val: parseNonNegInt(pktInUdpInput.value) }
			];
			for (var i = 0; i < pktFields.length; i++) {
				if (pktFields[i].val === null || pktFields[i].val < 0) {
					api.notifyWarning(_('%s must be a non-negative integer.').format(pktFields[i].label));
					return;
				}
			}

			var lanList = parseListInput(lanIfacesInput.value);
			var wanList = parseListInput(wanIfacesInput.value);

			netSaveBtn.disabled = true;
			netSaveBtn.textContent = _('Applying...');

			try {
				if (!uci.get('zapret2', 'network'))
					uci.add('zapret2', 'network', 'network');

				uci.set('zapret2', 'network', 'flowoffload', flowoffloadSelect.value);
				uci.set('zapret2', 'network', 'auto_ports', autoPortsCheck.checked ? '1' : '0');
				uci.set('zapret2', 'network', 'extra_ports_tcp', (extraTcpInput.value || '').trim());
				uci.set('zapret2', 'network', 'extra_ports_udp', (extraUdpInput.value || '').trim());
				uci.set('zapret2', 'network', 'pkt_out_tcp', String(pktFields[0].val));
				uci.set('zapret2', 'network', 'pkt_in_tcp', String(pktFields[1].val));
				uci.set('zapret2', 'network', 'pkt_out_udp', String(pktFields[2].val));
				uci.set('zapret2', 'network', 'pkt_in_udp', String(pktFields[3].val));
				uci.set('zapret2', 'network', 'disable_ipv6', disableIpv6Check.checked ? '1' : '0');
				uci.set('zapret2', 'network', 'filter_ttl_expired_icmp', filterTtlCheck.checked ? '1' : '0');

				if (lanList.length > 0)
					uci.set('zapret2', 'network', 'lan_ifaces', lanList);
				else
					uci.unset('zapret2', 'network', 'lan_ifaces');

				if (wanList.length > 0)
					uci.set('zapret2', 'network', 'wan_ifaces', wanList);
				else
					uci.unset('zapret2', 'network', 'wan_ifaces');
			} catch (e) {
				netSaveBtn.disabled = isReadonly;
				netSaveBtn.textContent = _('Save & Apply');
				showNetResult('err', _('Failed to stage UCI changes: %s').format(e && e.message ? e.message : String(e)));
				api.notifyError(_('Failed to stage UCI changes: %s').format(e && e.message ? e.message : String(e)));
				return;
			}

			uci.save().then(function() {
				return api.uciCommit('zapret2');
			}).then(function() {
				return api.apply('settings');
			}).then(function(ap) {
				ap = ap || {};
				if (ap.ok) {
					showNetResult('ok', _('Network settings saved and applied.'));
					api.notifySuccess(_('Network settings saved and applied.'));
				} else if (ap.rolled_back) {
					var rbMsg = _('Settings committed, but apply failed and was rolled back: %s').format(api.extractError(ap));
					showNetResult('err', rbMsg);
					api.notifyWarning(rbMsg);
				} else {
					var erMsg = _('Settings committed, but apply failed: %s').format(api.extractError(ap));
					showNetResult('err', erMsg);
					api.notifyError(erMsg);
				}
				return refreshStatusAndState();
			}, function(err) {
				var msg = err && err.message ? err.message : String(err);
				showNetResult('err', _('Failed to save network settings: %s').format(msg));
				api.notifyError(_('Failed to save network settings: %s').format(msg));
			}).finally(function() {
				netSaveBtn.disabled = isReadonly;
				netSaveBtn.textContent = _('Save & Apply');
			});
		});

		updateConflictBanner();

		var networkPanel = E('div', { 'class': 'z2-stack' }, [
			conflictBanner,
			E('div', { 'class': 'z2-card' }, [
				E('div', { 'class': 'z2-card-head' }, [
					E('div', {}, [
						E('h3', { 'class': 'z2-card-title' }, _('Network & Offload')),
						E('p', { 'class': 'z2-card-sub' },
							_('Configure flow offloading, queued ports, packet limits, IPv6, and interfaces.'))
					])
				]),
				E('div', { 'class': 'z2-stack' }, [
					E('div', { 'class': 'z2-toggle-grid' }, [
						E('div', { 'class': 'z2-field' }, [
							E('label', { 'class': 'z2-field-label' }, _('Flow Offload')),
							flowoffloadSelect,
							E('span', { 'class': 'z2-field-hint' }, _('Use Hardware mode on routers with fw4 offload enabled.'))
						]),
						E('div', { 'class': 'z2-field' }, [
							E('label', { 'class': 'z2-field-label' }, _('LAN interfaces')),
							lanIfacesInput,
							E('span', { 'class': 'z2-field-hint' }, _('Space or comma separated list, e.g. lan.'))
						]),
						E('div', { 'class': 'z2-field' }, [
							E('label', { 'class': 'z2-field-label' }, _('WAN interfaces')),
							wanIfacesInput,
							E('span', { 'class': 'z2-field-hint' }, _('Leave empty to auto-detect uplink interfaces.'))
						]),
						E('div', { 'class': 'z2-field' }, [
							E('label', { 'class': 'z2-field-label' }, _('Extra TCP ports')),
							extraTcpInput,
							E('span', { 'class': 'z2-field-hint' }, _('Additional TCP ports or ranges (e.g. 8443,2053).'))
						]),
						E('div', { 'class': 'z2-field' }, [
							E('label', { 'class': 'z2-field-label' }, _('Extra UDP ports')),
							extraUdpInput,
							E('span', { 'class': 'z2-field-hint' }, _('Additional UDP ports or ranges (e.g. 50000-50100).'))
						])
					]),
					E('div', { 'class': 'z2-toggle-grid' }, [
						E('div', { 'class': 'z2-field' }, [
							E('label', { 'class': 'z2-field-label' }, _('TCP packets out (pkt_out_tcp)')),
							pktOutTcpInput
						]),
						E('div', { 'class': 'z2-field' }, [
							E('label', { 'class': 'z2-field-label' }, _('TCP packets in (pkt_in_tcp)')),
							pktInTcpInput
						]),
						E('div', { 'class': 'z2-field' }, [
							E('label', { 'class': 'z2-field-label' }, _('UDP packets out (pkt_out_udp)')),
							pktOutUdpInput
						]),
						E('div', { 'class': 'z2-field' }, [
							E('label', { 'class': 'z2-field-label' }, _('UDP packets in (pkt_in_udp)')),
							pktInUdpInput
						])
					]),
					E('div', { 'class': 'z2-toggle-grid' }, [
						E('label', { 'class': 'z2-check-row' }, [
							autoPortsCheck,
							E('span', {}, _('Auto-sync ports from preset'))
						]),
						E('label', { 'class': 'z2-check-row' }, [
							disableIpv6Check,
							E('span', {}, _('Disable IPv6'))
						]),
						E('label', { 'class': 'z2-check-row' }, [
							filterTtlCheck,
							E('span', {}, _('Filter TTL expired ICMP'))
						])
					]),
					E('div', { 'class': 'z2-btn-row' }, [netSaveBtn]),
					netResultBox
				])
			])
		]);

		/* =========================================================
		 * Tab 2: Integration (API & Hooks)
		 * ========================================================= */
		var apiSnippets = [
			'ubus call zapret2 status',
			'zapret2-ctl status --json',
			'cat /var/run/zapret2/status.json'
		];

		var snippetRows = apiSnippets.map(function(cmd) {
			return E('div', { 'class': 'z2-kv-item', 'style': 'align-items:center' }, [
				E('code', { 'class': 'z2-mono' }, cmd),
				E('button', {
					'type': 'button',
					'class': 'btn cbi-button',
					'click': function() { api.copyText(cmd); }
				}, _('Copy'))
			]);
		});

		var pullApiCard = E('div', { 'class': 'z2-card' }, [
			E('div', { 'class': 'z2-card-head' }, [
				E('div', {}, [
					E('h3', { 'class': 'z2-card-title' }, _('Pull API Snippets')),
					E('p', { 'class': 'z2-card-sub' },
						_('Read live service status from external scripts, dashboards, or monitoring tools.'))
				])
			]),
			E('div', { 'class': 'z2-stack' }, snippetRows)
		]);

		var statusJsonPre = E('pre', { 'class': 'z2-pre' });
		var refreshJsonBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button'
		}, _('Refresh JSON'));

		function updateStatusJsonPreview() {
			try {
				statusJsonPre.textContent = JSON.stringify(currentStatus || {}, null, 2);
			} catch (e) {
				statusJsonPre.textContent = '{}';
			}
		}

		updateStatusJsonPreview();

		refreshJsonBtn.addEventListener('click', function() {
			refreshJsonBtn.disabled = true;
			refreshJsonBtn.textContent = _('Refreshing...');
			L.resolveDefault(api.status(), null).then(function(res) {
				if (res) {
					currentStatus = res;
					updateStatusJsonPreview();
					updateConflictBanner();
					updateDebugBadge();
				}
			}).finally(function() {
				refreshJsonBtn.disabled = false;
				refreshJsonBtn.textContent = _('Refresh JSON');
			});
		});

		var statusJsonCard = E('div', { 'class': 'z2-card' }, [
			E('div', { 'class': 'z2-card-head' }, [
				E('div', {}, [
					E('h3', { 'class': 'z2-card-title' }, _('Live Status JSON')),
					E('p', { 'class': 'z2-card-sub' }, _('Inspect the raw JSON payload returned by ubus status.'))
				]),
				E('div', { 'class': 'z2-btn-row' }, [
					refreshJsonBtn,
					E('button', {
						'type': 'button',
						'class': 'btn cbi-button',
						'click': function() { api.copyText(statusJsonPre.textContent); }
					}, _('Copy'))
				])
			]),
			E('details', {}, [
				E('summary', { 'style': 'cursor:pointer;font-weight:600;margin-bottom:.5rem' },
					_('Live Status JSON Preview')),
				E('div', { 'class': 'z2-code-box' }, [statusJsonPre])
			])
		]);

		/* Hooks Configuration & Scripts */
		var hooksEnabledCheck = E('input', {
			'type': 'checkbox',
			'disabled': isReadonly ? 'disabled' : null
		});
		hooksEnabledCheck.checked = currentHooks && currentHooks.enabled != null
			? !!currentHooks.enabled
			: (uciGetOpt('hooks', 'enabled', '1') === '1');

		var ubusEventsCheck = E('input', {
			'type': 'checkbox',
			'disabled': isReadonly ? 'disabled' : null
		});
		ubusEventsCheck.checked = currentHooks && currentHooks.ubus_events != null
			? !!currentHooks.ubus_events
			: (uciGetOpt('hooks', 'ubus_events', '1') === '1');

		var saveHooksBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-save',
			'disabled': isReadonly ? 'disabled' : null
		}, _('Save hooks settings'));

		var testHookBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-action',
			'disabled': isReadonly ? 'disabled' : null
		}, _('Send test event'));

		var hooksDirLabel = E('span', { 'class': 'z2-mono z2-muted' });
		var hooksTableWrap = E('div', { 'class': 'z2-table-wrap' });
		var hookTestResult = E('div', { 'class': 'z2-hidden' });

		function renderHooksList() {
			var info = currentHooks || {};
			hooksDirLabel.textContent = info.hooks_dir || '/etc/zapret2-wrt/hooks.d';
			var list = Array.isArray(info.hooks) ? info.hooks : [];
			var rows;
			if (list.length === 0) {
				rows = [
					E('tr', {}, [
						E('td', { 'colspan': '4', 'class': 'z2-muted' }, _('No hook scripts installed.'))
					])
				];
			} else {
				rows = list.map(function(h) {
					h = h || {};
					var execBadge = h.executable
						? E('span', { 'class': 'z2-badge ok' }, _('Yes'))
						: E('span', { 'class': 'z2-badge warn' }, _('No'));
					return E('tr', {}, [
						E('td', { 'class': 'z2-mono' }, h.name || '—'),
						E('td', { 'class': 'z2-mono' }, h.path || '—'),
						E('td', {}, execBadge),
						E('td', { 'class': 'z2-mono' }, api.formatBytes(h.size))
					]);
				});
			}

			dom.content(hooksTableWrap, E('table', { 'class': 'z2-table' }, [
				E('thead', {}, [
					E('tr', {}, [
						E('th', {}, _('Name')),
						E('th', {}, _('Path')),
						E('th', {}, _('Executable')),
						E('th', {}, _('Size'))
					])
				]),
				E('tbody', {}, rows)
			]));
		}

		function reloadHooks() {
			return L.resolveDefault(api.hooksList(), null).then(function(res) {
				if (res) {
					currentHooks = res;
					if (res.enabled != null)
						hooksEnabledCheck.checked = !!res.enabled;
					if (res.ubus_events != null)
						ubusEventsCheck.checked = !!res.ubus_events;
					renderHooksList();
				}
			});
		}

		saveHooksBtn.addEventListener('click', function() {
			if (isReadonly)
				return;
			var enVal = hooksEnabledCheck.checked ? '1' : '0';
			var ubVal = ubusEventsCheck.checked ? '1' : '0';
			saveHooksBtn.disabled = true;
			saveHooksBtn.textContent = _('Saving...');

			api.setToggle('hooks_enabled', enVal).then(function(r1) {
				r1 = r1 || {};
				if (!r1.ok)
					throw new Error(api.extractError(r1));
				return api.setToggle('ubus_events', ubVal);
			}).then(function(r2) {
				r2 = r2 || {};
				if (!r2.ok)
					throw new Error(api.extractError(r2));
				api.notifySuccess(_('Hooks settings saved.'));
				return reloadHooks();
			}, function(err) {
				api.notifyError(_('Failed to save hooks settings: %s').format(err && err.message ? err.message : String(err)));
			}).finally(function() {
				saveHooksBtn.disabled = isReadonly;
				saveHooksBtn.textContent = _('Save hooks settings');
			});
		});

		testHookBtn.addEventListener('click', function() {
			if (isReadonly)
				return;
			testHookBtn.disabled = true;
			testHookBtn.textContent = _('Sending...');
			hookTestResult.className = 'z2-inline-result';
			hookTestResult.textContent = _('Sending test event...');

			api.hookTest('luci_test').then(function(res) {
				res = res || {};
				if (res.ok === false || res.error) {
					hookTestResult.className = 'z2-inline-result is-err';
					dom.content(hookTestResult, E('span', {},
						_('Test event failed: %s').format(api.extractError(res))));
					return;
				}
				hookTestResult.className = 'z2-inline-result is-ok';
				var summary;
				if (res.hooks_dispatched != null) {
					summary = _('Test event sent (reason: %s, hooks dispatched: %d, ubus sent: %s).').format(
						res.reason || 'luci_test',
						Number(res.hooks_dispatched) || 0,
						res.ubus_sent ? _('Yes') : _('No')
					);
				} else {
					summary = _('Test event sent.');
				}
				dom.content(hookTestResult, E('div', { 'class': 'z2-stack' }, [
					E('div', {}, summary),
					E('pre', { 'class': 'z2-pre' }, JSON.stringify(res, null, 2))
				]));
			}, function(err) {
				hookTestResult.className = 'z2-inline-result is-err';
				dom.content(hookTestResult, E('span', {},
					_('Test event failed: %s').format(err && err.message ? err.message : String(err))));
			}).finally(function() {
				testHookBtn.disabled = isReadonly;
				testHookBtn.textContent = _('Send test event');
			});
		});

		renderHooksList();

		var hooksCard = E('div', { 'class': 'z2-card' }, [
			E('div', { 'class': 'z2-card-head' }, [
				E('div', {}, [
					E('h3', { 'class': 'z2-card-title' }, _('Hooks Configuration & Scripts')),
					E('p', { 'class': 'z2-card-sub' }, [
						_('Scripts directory: '),
						hooksDirLabel
					])
				])
			]),
			E('div', { 'class': 'z2-stack' }, [
				E('div', { 'class': 'z2-toggle-grid' }, [
					E('label', { 'class': 'z2-check-row' }, [
						hooksEnabledCheck,
						E('span', {}, _('Hooks enabled'))
					]),
					E('label', { 'class': 'z2-check-row' }, [
						ubusEventsCheck,
						E('span', {}, _('Emit ubus events'))
					])
				]),
				E('div', { 'class': 'z2-btn-row' }, [saveHooksBtn, testHookBtn]),
				hookTestResult,
				hooksTableWrap
			])
		]);

		/* Cron Watchdog Card */
		var wdEnabledCheck = E('input', {
			'type': 'checkbox',
			'disabled': isReadonly ? 'disabled' : null
		});
		wdEnabledCheck.checked = currentWatchdog && currentWatchdog.enabled != null
			? !!currentWatchdog.enabled
			: (uciGetOpt('hooks', 'watchdog', '0') === '1');

		var wdIntervalInput = E('input', {
			'type': 'number',
			'class': 'cbi-input-text',
			'min': '1',
			'max': '60',
			'step': '1',
			'disabled': isReadonly ? 'disabled' : null
		});
		wdIntervalInput.value = currentWatchdog && currentWatchdog.interval != null
			? String(currentWatchdog.interval)
			: uciGetOpt('hooks', 'watchdog_interval', '5');

		var saveWdBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-save',
			'disabled': isReadonly ? 'disabled' : null
		}, _('Save Watchdog'));

		var wdCronVal = E('span', {});
		var wdStateVal = E('span', { 'class': 'z2-mono' });
		var wdCheckVal = E('span', { 'class': 'z2-mono' });
		var wdIssuesVal = E('span', { 'class': 'z2-mono' });

		function renderWatchdogStatus() {
			var wd = currentWatchdog || {};
			dom.content(wdCronVal, wd.cron_installed
				? E('span', { 'class': 'z2-badge ok' }, _('Yes'))
				: E('span', { 'class': 'z2-badge muted' }, _('No')));

			wdStateVal.textContent = wd.last_state ? String(wd.last_state) : '—';

			if (wd.last_check != null && wd.last_check !== '' && wd.last_check !== 0 && wd.last_check !== '0') {
				var fmt = api.formatTimestamp(wd.last_check);
				wdCheckVal.textContent = fmt !== '—' ? fmt : String(wd.last_check);
			} else {
				wdCheckVal.textContent = '—';
			}

			if (Array.isArray(wd.last_issues)) {
				wdIssuesVal.textContent = wd.last_issues.length > 0 ? wd.last_issues.join(', ') : '—';
			} else if (wd.last_issues) {
				wdIssuesVal.textContent = String(wd.last_issues);
			} else {
				wdIssuesVal.textContent = '—';
			}
		}

		function reloadWatchdog() {
			return L.resolveDefault(api.watchdogStatus(), null).then(function(res) {
				if (res) {
					currentWatchdog = res;
					if (res.enabled != null)
						wdEnabledCheck.checked = !!res.enabled;
					if (res.interval != null)
						wdIntervalInput.value = String(res.interval);
					renderWatchdogStatus();
				}
			});
		}

		saveWdBtn.addEventListener('click', function() {
			if (isReadonly)
				return;
			var interval = parseNonNegInt(wdIntervalInput.value);
			if (interval === null || interval < 1 || interval > 60) {
				api.notifyWarning(_('Watchdog interval must be an integer between 1 and 60 minutes.'));
				wdIntervalInput.focus();
				return;
			}
			saveWdBtn.disabled = true;
			saveWdBtn.textContent = _('Saving...');

			api.watchdogSet(wdEnabledCheck.checked ? 1 : 0, interval).then(function(res) {
				res = res || {};
				if (!res.ok) {
					api.notifyError(_('Failed to update watchdog: %s').format(api.extractError(res)));
					return null;
				}
				api.notifySuccess(_('Watchdog settings saved.'));
				return reloadWatchdog();
			}, function(err) {
				api.notifyError(_('Failed to update watchdog: %s').format(err && err.message ? err.message : String(err)));
			}).finally(function() {
				saveWdBtn.disabled = isReadonly;
				saveWdBtn.textContent = _('Save Watchdog');
			});
		});

		renderWatchdogStatus();

		var watchdogCard = E('div', { 'class': 'z2-card' }, [
			E('div', { 'class': 'z2-card-head' }, [
				E('div', {}, [
					E('h3', { 'class': 'z2-card-title' }, _('Cron Watchdog')),
					E('p', { 'class': 'z2-card-sub' },
						_('Periodically verify service health and emit events or recover automatically.'))
				])
			]),
			E('div', { 'class': 'z2-stack' }, [
				E('div', { 'class': 'z2-toggle-grid' }, [
					E('label', { 'class': 'z2-check-row' }, [
						wdEnabledCheck,
						E('span', {}, _('Enable cron watchdog'))
					]),
					E('div', { 'class': 'z2-field' }, [
						E('label', { 'class': 'z2-field-label' }, _('Interval (minutes, 1–60)')),
						wdIntervalInput
					])
				]),
				E('div', { 'class': 'z2-btn-row' }, [saveWdBtn]),
				E('div', { 'class': 'z2-kv-grid' }, [
					E('div', { 'class': 'z2-kv-item' }, [E('span', { 'class': 'z2-muted' }, _('Cron installed')), wdCronVal]),
					E('div', { 'class': 'z2-kv-item' }, [E('span', { 'class': 'z2-muted' }, _('Last state')), wdStateVal]),
					E('div', { 'class': 'z2-kv-item' }, [E('span', { 'class': 'z2-muted' }, _('Last check')), wdCheckVal]),
					E('div', { 'class': 'z2-kv-item' }, [E('span', { 'class': 'z2-muted' }, _('Last issues')), wdIssuesVal])
				])
			])
		]);

		var integrationPanel = E('div', { 'class': 'z2-stack z2-hidden' }, [
			pullApiCard,
			statusJsonCard,
			hooksCard,
			watchdogCard
		]);

		/* =========================================================
		 * Tab 3: Diagnostics & Backup
		 * ========================================================= */
		var debugBadge = E('span', { 'class': 'z2-badge muted' });
		var debugOnBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-action',
			'disabled': isReadonly ? 'disabled' : null
		}, _('Enable Debug Log (5 min auto-off)'));
		var debugOffBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button',
			'disabled': isReadonly ? 'disabled' : null
		}, _('Disable Debug Log'));

		function updateDebugBadge() {
			var on = isDebugEnabled(currentStatus);
			debugBadge.className = 'z2-badge ' + (on ? 'warn' : 'muted');
			debugBadge.textContent = on ? _('Debug: Enabled') : _('Debug: Disabled');
		}

		function setDebugMode(enabled) {
			if (isReadonly)
				return;
			debugOnBtn.disabled = true;
			debugOffBtn.disabled = true;
			api.debugTemp(enabled ? 1 : 0, 5).then(function(res) {
				res = res || {};
				if (!res.ok) {
					api.notifyError(_('Failed to change debug log state: %s').format(api.extractError(res)));
					return null;
				}
				if (enabled)
					api.notifySuccess(_('Debug logging enabled (auto-disables in %d min).').format(Number(res.minutes) || 5));
				else
					api.notifySuccess(_('Debug logging disabled.'));
				return refreshStatusAndState();
			}, function(err) {
				api.notifyError(_('Failed to change debug log state: %s').format(err && err.message ? err.message : String(err)));
			}).finally(function() {
				debugOnBtn.disabled = isReadonly;
				debugOffBtn.disabled = isReadonly;
			});
		}

		debugOnBtn.addEventListener('click', function() { setDebugMode(true); });
		debugOffBtn.addEventListener('click', function() { setDebugMode(false); });
		updateDebugBadge();

		var debugCard = E('div', { 'class': 'z2-card' }, [
			E('div', { 'class': 'z2-card-head' }, [
				E('div', {}, [
					E('h3', { 'class': 'z2-card-title' }, _('Temporary Debug Log')),
					E('p', { 'class': 'z2-card-sub' },
						_('Temporarily enable verbose nfqws2 logging for troubleshooting. Automatically turns off after 5 minutes.'))
				]),
				debugBadge
			]),
			E('div', { 'class': 'z2-btn-row' }, [debugOnBtn, debugOffBtn])
		]);

		/* Service Logs */
		var logsLinesSelect = E('select', { 'class': 'cbi-input-select', 'style': 'width:auto' }, [
			E('option', { 'value': '50' }, _('50 lines')),
			E('option', { 'value': '100' }, _('100 lines')),
			E('option', { 'value': '200' }, _('200 lines')),
			E('option', { 'value': '500' }, _('500 lines'))
		]);
		logsLinesSelect.value = '100';

		var rawLogsText = initialLogs && typeof initialLogs.output === 'string' ? initialLogs.output : '';
		var logsPre = E('pre', { 'class': 'z2-pre' }, rawLogsText || _('No log entries found.'));
		var logsRefreshBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button'
		}, _('Refresh'));

		function loadLogs() {
			var count = parseInt(logsLinesSelect.value, 10) || 100;
			logsRefreshBtn.disabled = true;
			logsRefreshBtn.textContent = _('Refreshing...');
			api.logs(count).then(function(res) {
				res = res || {};
				if (res.ok === false || res.error) {
					rawLogsText = '';
					logsPre.textContent = _('Failed to load logs: %s').format(api.extractError(res));
					return;
				}
				rawLogsText = typeof res.output === 'string' ? res.output : '';
				logsPre.textContent = rawLogsText || _('No log entries found.');
			}, function(err) {
				rawLogsText = '';
				logsPre.textContent = _('Failed to load logs: %s').format(err && err.message ? err.message : String(err));
			}).finally(function() {
				logsRefreshBtn.disabled = false;
				logsRefreshBtn.textContent = _('Refresh');
			});
		}

		logsRefreshBtn.addEventListener('click', loadLogs);
		logsLinesSelect.addEventListener('change', loadLogs);

		var logsCard = E('div', { 'class': 'z2-card' }, [
			E('div', { 'class': 'z2-card-head' }, [
				E('div', {}, [
					E('h3', { 'class': 'z2-card-title' }, _('Service Logs (logread)')),
					E('p', { 'class': 'z2-card-sub' }, _('Recent zapret2-wrt and nfqws2 log messages.'))
				]),
				E('div', { 'class': 'z2-btn-row' }, [
					logsLinesSelect,
					logsRefreshBtn,
					E('button', {
						'type': 'button',
						'class': 'btn cbi-button',
						'click': function() { api.copyText(rawLogsText); }
					}, _('Copy'))
				])
			]),
			E('div', { 'class': 'z2-code-box' }, [logsPre])
		]);

		/* Active nftables Rules (lazy-loaded) */
		var nftLoaded = false;
		var rawNftText = '';
		var nftPre = E('pre', { 'class': 'z2-pre' },
			_('Click "Load nftables dump" to inspect the active inet zapret2_wrt table.'));
		var nftLoadBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button'
		}, _('Load nftables dump'));

		nftLoadBtn.addEventListener('click', function() {
			nftLoadBtn.disabled = true;
			nftLoadBtn.textContent = _('Loading...');
			api.nftDump().then(function(res) {
				res = res || {};
				nftLoaded = true;
				if (!res.ok) {
					rawNftText = typeof res.output === 'string' ? res.output : '';
					nftPre.textContent = rawNftText || _('Failed to load nftables dump: %s').format(api.extractError(res));
					return;
				}
				rawNftText = typeof res.output === 'string' ? res.output : '';
				nftPre.textContent = rawNftText || _('(empty table)');
			}, function(err) {
				rawNftText = '';
				nftPre.textContent = _('Failed to load nftables dump: %s').format(err && err.message ? err.message : String(err));
			}).finally(function() {
				nftLoadBtn.disabled = false;
				nftLoadBtn.textContent = nftLoaded ? _('Refresh') : _('Load nftables dump');
			});
		});

		var nftCard = E('div', { 'class': 'z2-card' }, [
			E('div', { 'class': 'z2-card-head' }, [
				E('div', {}, [
					E('h3', { 'class': 'z2-card-title' }, _('Active nftables Rules')),
					E('p', { 'class': 'z2-card-sub' }, _('Inspect the live inet zapret2_wrt firewall table.'))
				]),
				E('div', { 'class': 'z2-btn-row' }, [
					nftLoadBtn,
					E('button', {
						'type': 'button',
						'class': 'btn cbi-button',
						'click': function() { api.copyText(rawNftText); }
					}, _('Copy'))
				])
			]),
			E('div', { 'class': 'z2-code-box' }, [nftPre])
		]);

		/* Rollback Card */
		var rollbackBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-negative',
			'disabled': isReadonly ? 'disabled' : null
		}, _('Rollback to last-good'));
		var rollbackResult = E('div', { 'class': 'z2-hidden' });

		rollbackBtn.addEventListener('click', function() {
			if (isReadonly)
				return;
			ui.showModal(_('Rollback to last-good'), [
				E('p', {}, _('Restore the last-known-good configuration snapshot and restart zapret2? Current unsaved changes will be overwritten.')),
				E('div', { 'class': 'right z2-btn-row', 'style': 'justify-content:flex-end' }, [
					E('button', {
						'type': 'button',
						'class': 'btn cbi-button',
						'click': ui.hideModal
					}, _('Cancel')),
					E('button', {
						'type': 'button',
						'class': 'btn cbi-button cbi-button-negative',
						'click': function() {
							ui.hideModal();
							rollbackBtn.disabled = true;
							rollbackBtn.textContent = _('Rolling back...');
							api.rollback().then(function(res) {
								res = res || {};
								if (!res.ok) {
									var errMsg = api.extractError(res);
									rollbackResult.className = 'z2-inline-result is-err';
									rollbackResult.textContent = _('Rollback failed: %s').format(errMsg);
									api.notifyError(_('Rollback failed: %s').format(errMsg));
									return null;
								}
								var out = res.output ? String(res.output) : _('Rollback completed.');
								rollbackResult.className = 'z2-inline-result is-ok';
								rollbackResult.textContent = out;
								api.notifySuccess(_('Rolled back to last-good snapshot.'));
								return refreshStatusAndState();
							}, function(err) {
								var msg = err && err.message ? err.message : String(err);
								rollbackResult.className = 'z2-inline-result is-err';
								rollbackResult.textContent = _('Rollback failed: %s').format(msg);
								api.notifyError(_('Rollback failed: %s').format(msg));
							}).finally(function() {
								rollbackBtn.disabled = isReadonly;
								rollbackBtn.textContent = _('Rollback to last-good');
							});
						}
					}, _('Confirm Rollback'))
				])
			]);
		});

		var rollbackCard = E('div', { 'class': 'z2-card' }, [
			E('div', { 'class': 'z2-card-head' }, [
				E('div', {}, [
					E('h3', { 'class': 'z2-card-title' }, _('Rollback')),
					E('p', { 'class': 'z2-card-sub' },
						_('Revert configuration and lists to the last-known-good snapshot created during the previous successful apply.'))
				])
			]),
			E('div', { 'class': 'z2-stack' }, [
				E('div', { 'class': 'z2-btn-row' }, [rollbackBtn]),
				rollbackResult
			])
		]);

		/* Backup & Restore Card */
		var exportBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-action'
		}, _('Export Backup (.tar.gz)'));

		exportBtn.addEventListener('click', function() {
			exportBtn.disabled = true;
			exportBtn.textContent = _('Exporting...');
			api.backupExport().then(function(res) {
				res = res || {};
				if (!res.ok || !res.data_b64) {
					api.notifyError(_('Backup export failed: %s').format(api.extractError(res)));
					return;
				}
				var bytes = base64ToUint8Array(res.data_b64);
				var blob = new Blob([bytes], { type: 'application/gzip' });
				var url = URL.createObjectURL(blob);
				var a = document.createElement('a');
				a.href = url;
				a.download = res.filename || 'zapret2-wrt-backup.tar.gz';
				document.body.appendChild(a);
				a.click();
				document.body.removeChild(a);
				setTimeout(function() { URL.revokeObjectURL(url); }, 1000);
				api.notifySuccess(_('Backup exported (%s).').format(api.formatBytes(res.size || bytes.length)));
			}, function(err) {
				api.notifyError(_('Backup export failed: %s').format(err && err.message ? err.message : String(err)));
			}).finally(function() {
				exportBtn.disabled = false;
				exportBtn.textContent = _('Export Backup (.tar.gz)');
			});
		});

		var restoreInput = E('input', {
			'type': 'file',
			'accept': '.gz,.tgz,.tar.gz',
			'disabled': isReadonly ? 'disabled' : null
		});
		var restoreBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-negative',
			'disabled': isReadonly ? 'disabled' : null
		}, _('Restore Backup (.tar.gz)'));
		var restoreResult = E('div', { 'class': 'z2-hidden' });

		restoreBtn.addEventListener('click', function() {
			if (isReadonly)
				return;
			var file = restoreInput.files && restoreInput.files[0];
			if (!file) {
				api.notifyWarning(_('Select a .tar.gz backup archive first.'));
				return;
			}
			if (file.size <= 0) {
				api.notifyError(_('Selected backup archive is empty.'));
				return;
			}
			if (file.size > 262144) {
				api.notifyError(_('Backup archive exceeds the 256 KiB limit (%s).').format(api.formatBytes(file.size)));
				return;
			}

			ui.showModal(_('Restore Backup'), [
				E('p', {}, _('Restore archive %s (%s)? Existing /etc/config/zapret2 and /etc/zapret2-wrt files will be overwritten and applied.').format(file.name, api.formatBytes(file.size))),
				E('div', { 'class': 'right z2-btn-row', 'style': 'justify-content:flex-end' }, [
					E('button', {
						'type': 'button',
						'class': 'btn cbi-button',
						'click': ui.hideModal
					}, _('Cancel')),
					E('button', {
						'type': 'button',
						'class': 'btn cbi-button cbi-button-negative',
						'click': function() {
							ui.hideModal();
							restoreBtn.disabled = true;
							restoreBtn.textContent = _('Restoring...');
							restoreResult.className = 'z2-inline-result';
							restoreResult.textContent = _('Uploading and restoring backup...');

							var reader = new FileReader();
							reader.onerror = function() {
								restoreBtn.disabled = isReadonly;
								restoreBtn.textContent = _('Restore Backup (.tar.gz)');
								restoreResult.className = 'z2-inline-result is-err';
								restoreResult.textContent = _('Failed to read selected file.');
								api.notifyError(_('Failed to read selected file.'));
							};
							reader.onload = function(ev) {
								var b64;
								try {
									var bytes = new Uint8Array(ev.target.result);
									b64 = uint8ArrayToBase64(bytes);
								} catch (e) {
									restoreBtn.disabled = isReadonly;
									restoreBtn.textContent = _('Restore Backup (.tar.gz)');
									restoreResult.className = 'z2-inline-result is-err';
									restoreResult.textContent = _('Failed to encode archive: %s').format(e && e.message ? e.message : String(e));
									return;
								}

								api.backupRestore(b64).then(function(res) {
									res = res || {};
									if (res.ok) {
										restoreResult.className = 'z2-inline-result is-ok';
										dom.content(restoreResult, E('div', { 'class': 'z2-stack' }, [
											E('strong', {}, _('Backup restored and applied successfully.')),
											res.output ? E('pre', { 'class': 'z2-pre' }, String(res.output)) : E('span', {})
										]));
										restoreInput.value = '';
										api.notifySuccess(_('Backup restored and applied.'));
										return refreshStatusAndState();
									}
									restoreResult.className = 'z2-inline-result is-err';
									var detail = res.output || res.error || _('Unknown error');
									var header = res.restored && !res.applied
										? _('Archive extracted, but apply failed.')
										: _('Backup restore failed.');
									dom.content(restoreResult, E('div', { 'class': 'z2-stack' }, [
										E('strong', {}, header),
										E('pre', { 'class': 'z2-pre' }, String(detail))
									]));
									api.notifyError(header);
									return res.restored ? refreshStatusAndState() : null;
								}, function(err) {
									var msg = err && err.message ? err.message : String(err);
									restoreResult.className = 'z2-inline-result is-err';
									restoreResult.textContent = _('Backup restore failed: %s').format(msg);
									api.notifyError(_('Backup restore failed: %s').format(msg));
								}).finally(function() {
									restoreBtn.disabled = isReadonly;
									restoreBtn.textContent = _('Restore Backup (.tar.gz)');
								});
							};
							reader.readAsArrayBuffer(file);
						}
					}, _('Confirm Restore'))
				])
			]);
		});

		var backupCard = E('div', { 'class': 'z2-card' }, [
			E('div', { 'class': 'z2-card-head' }, [
				E('div', {}, [
					E('h3', { 'class': 'z2-card-title' }, _('Backup & Restore')),
					E('p', { 'class': 'z2-card-sub' },
						_('Export or restore /etc/config/zapret2 and /etc/zapret2-wrt as a .tar.gz archive (max 256 KiB).'))
				])
			]),
			E('div', { 'class': 'z2-stack' }, [
				E('div', { 'class': 'z2-btn-row' }, [exportBtn]),
				E('div', { 'class': 'z2-kv-item', 'style': 'border-bottom:none;flex-wrap:wrap;gap:.5rem' }, [
					E('div', { 'class': 'z2-field' }, [
						E('label', { 'class': 'z2-field-label' }, _('Restore from archive')),
						restoreInput
					]),
					restoreBtn
				]),
				restoreResult
			])
		]);

		var diagnosticsPanel = E('div', { 'class': 'z2-stack z2-hidden' }, [
			debugCard,
			logsCard,
			nftCard,
			rollbackCard,
			backupCard
		]);

		/* =========================================================
		 * Tab 4: Updates
		 * ========================================================= */
		var vers = (currentStatus && currentStatus.versions) || {};
		var verPkgBadge = E('span', { 'class': 'z2-badge muted' }, _('Package: %s').format(vers.package || '—'));
		var verNfqBadge = E('span', { 'class': 'z2-badge muted' }, _('nfqws2: %s').format(vers.nfqws2 || '—'));
		var verPresetsBadge = E('span', { 'class': 'z2-badge info' }, _('Presets: %s').format(vers.presets || '—'));

		var updRepoInput = E('input', {
			'type': 'text',
			'class': 'cbi-input-text z2-mono',
			'placeholder': 'owner/repo or https://...',
			'disabled': isReadonly ? 'disabled' : null
		});
		updRepoInput.value = uciGetOpt('updates', 'presets_repo', 'DaDoro/zapret2-wrt');

		var updAutoCheck = E('input', {
			'type': 'checkbox',
			'disabled': isReadonly ? 'disabled' : null
		});
		updAutoCheck.checked = uciGetOpt('updates', 'auto_update_lists', '0') === '1';

		var updIntervalInput = E('input', {
			'type': 'number',
			'class': 'cbi-input-text',
			'min': '1',
			'max': '168',
			'step': '1',
			'disabled': isReadonly ? 'disabled' : null
		});
		updIntervalInput.value = uciGetOpt('updates', 'auto_update_interval', '24');

		var updResultBox = E('div', { 'class': 'z2-hidden' });
		function showUpdResult(kind, content) {
			updResultBox.className = 'z2-inline-result ' + (kind === 'ok' ? 'is-ok' : (kind === 'err' ? 'is-err' : ''));
			dom.content(updResultBox, content);
		}
		function getUpdUrlArg() {
			var v = (updRepoInput.value || '').trim();
			return /^https?:\/\//i.test(v) ? v : '';
		}

		var updSaveBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-save',
			'disabled': isReadonly ? 'disabled' : null
		}, _('Save Update Settings'));

		var updCheckBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-neutral'
		}, _('Check for Updates'));

		var updNowBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-apply',
			'disabled': isReadonly ? 'disabled' : null
		}, _('Update Presets Now'));

		updSaveBtn.addEventListener('click', function() {
			if (isReadonly)
				return;
			var hrs = parseNonNegInt(updIntervalInput.value);
			if (hrs === null || hrs < 1 || hrs > 168) {
				api.notifyWarning(_('Interval must be an integer between 1 and 168 hours.'));
				updIntervalInput.focus();
				return;
			}
			var repo = (updRepoInput.value || '').trim() || 'DaDoro/zapret2-wrt';
			updSaveBtn.disabled = true;
			updSaveBtn.textContent = _('Saving...');
			api.setToggle('presets_repo', repo).then(function(r1) {
				if (!r1 || !r1.ok)
					throw new Error(api.extractError(r1));
				return api.setToggle('auto_update_lists', updAutoCheck.checked ? '1' : '0');
			}).then(function(r2) {
				if (!r2 || !r2.ok)
					throw new Error(api.extractError(r2));
				return api.setToggle('auto_update_interval', String(hrs));
			}).then(function(r3) {
				if (!r3 || !r3.ok)
					throw new Error(api.extractError(r3));
				api.notifySuccess(_('Update settings saved.'));
				showUpdResult('ok', E('span', {}, _('Update settings saved.')));
			}, function(err) {
				var msg = api.extractError(err);
				api.notifyError(msg);
				showUpdResult('err', E('span', {}, msg));
			}).finally(function() {
				updSaveBtn.disabled = isReadonly;
				updSaveBtn.textContent = _('Save Update Settings');
			});
		});

		updCheckBtn.addEventListener('click', function() {
			updCheckBtn.disabled = true;
			updCheckBtn.textContent = _('Checking...');
			showUpdResult('', E('span', {}, _('Checking for updates...')));
			api.updateCheck(getUpdUrlArg()).then(function(res) {
				res = res || {};
				if (res.configured === false) {
					showUpdResult('', E('span', {}, _('Updates repository is not configured. Enter owner/repo or a bundle URL and save.')));
					return;
				}
				if (!res.ok) {
					showUpdResult('err', E('span', {}, api.extractError(res)));
					return;
				}
				var cur = res.current || {};
				var rem = res.remote || {};
				var msg = res.presets_update_available
					? _('Update available: presets %s → %s').format(cur.presets || '—', rem.presets || '—')
					: _('Presets are up to date (%s).').format(cur.presets || '—');
				showUpdResult(res.presets_update_available ? '' : 'ok', E('div', { 'class': 'z2-stack' }, [
					E('strong', {}, msg),
					E('div', { 'class': 'z2-muted z2-mono' }, _('Package: %s → %s').format(cur.package || '—', rem.package || '—'))
				]));
			}, function(err) {
				showUpdResult('err', E('span', {}, api.extractError(err)));
			}).finally(function() {
				updCheckBtn.disabled = false;
				updCheckBtn.textContent = _('Check for Updates');
			});
		});

		updNowBtn.addEventListener('click', function() {
			if (isReadonly)
				return;
			updNowBtn.disabled = true;
			updNowBtn.textContent = _('Updating...');
			showUpdResult('', E('span', {}, _('Downloading and verifying presets bundle...')));
			api.updatePresets(getUpdUrlArg()).then(function(res) {
				res = res || {};
				if (res.ok) {
					if (res.version)
						verPresetsBadge.textContent = _('Presets: %s').format(res.version);
					showUpdResult('ok', E('div', { 'class': 'z2-stack' }, [
						E('strong', {}, _('Presets updated to %s (%d presets).').format(res.version || '—', Number(res.presets_count) || 0)),
						res.sha256 ? E('span', { 'class': 'z2-mono z2-muted', 'style': 'word-break:break-all' }, 'SHA-256: ' + res.sha256) : null
					].filter(Boolean)));
					api.notifySuccess(_('Presets updated.'));
					return refreshStatusAndState();
				}
				var header = res.rolled_back ? _('Update failed validation and was rolled back.') : _('Presets update failed.');
				showUpdResult('err', E('div', { 'class': 'z2-stack' }, [
					E('strong', {}, header),
					E('pre', { 'class': 'z2-pre' }, String(res.output || api.extractError(res)))
				]));
				api.notifyError(header);
			}, function(err) {
				var msg = api.extractError(err);
				showUpdResult('err', E('span', {}, msg));
				api.notifyError(msg);
			}).finally(function() {
				updNowBtn.disabled = isReadonly;
				updNowBtn.textContent = _('Update Presets Now');
			});
		});

		var updatesPanel = E('div', { 'class': 'z2-stack z2-hidden' }, [
			E('div', { 'class': 'z2-card' }, [
				E('div', { 'class': 'z2-card-head' }, [
					E('div', {}, [
						E('h3', { 'class': 'z2-card-title' }, _('Updates')),
						E('p', { 'class': 'z2-card-sub' }, _('Configure presets source, scheduled updates, and check for new bundles.'))
					])
				]),
				E('div', { 'class': 'z2-stack' }, [
					E('div', { 'class': 'z2-preset-tags' }, [verPkgBadge, verNfqBadge, verPresetsBadge]),
					E('div', { 'class': 'z2-field' }, [
						E('label', { 'class': 'z2-field-label' }, _('Presets Repository or URL')),
						updRepoInput
					]),
					E('div', { 'class': 'z2-toggle-grid' }, [
						E('label', { 'class': 'z2-check-row' }, [
							updAutoCheck,
							E('span', {}, _('Auto-update presets'))
						]),
						E('div', { 'class': 'z2-field' }, [
							E('label', { 'class': 'z2-field-label' }, _('Interval (hours)')),
							updIntervalInput
						])
					]),
					E('div', { 'class': 'z2-btn-row' }, [updSaveBtn, updCheckBtn, updNowBtn]),
					updResultBox
				])
			])
		]);

		/* =========================================================
		 * Main Sub-tab Navigation (all panels kept mounted)
		 * ========================================================= */
		var tabs = [
			{ id: 'network', label: _('Network & Offload'), panel: networkPanel },
			{ id: 'integration', label: _('Integration (API & Hooks)'), panel: integrationPanel },
			{ id: 'diagnostics', label: _('Diagnostics & Backup'), panel: diagnosticsPanel },
			{ id: 'updates', label: _('Updates'), panel: updatesPanel }
		];

		var tabBar = E('div', { 'class': 'z2-subtabs', 'role': 'tablist' });
		var tabButtons = Object.create(null);

		function selectTab(id) {
			for (var i = 0; i < tabs.length; i++) {
				var t = tabs[i];
				var active = t.id === id;
				t.panel.classList.toggle('z2-hidden', !active);
				if (tabButtons[t.id]) {
					tabButtons[t.id].classList.toggle('is-active', active);
					tabButtons[t.id].setAttribute('aria-selected', active ? 'true' : 'false');
				}
			}
		}

		tabs.forEach(function(t) {
			var btn = E('button', {
				'type': 'button',
				'class': 'z2-subtab',
				'role': 'tab',
				'click': function() { selectTab(t.id); }
			}, t.label);
			tabButtons[t.id] = btn;
			tabBar.appendChild(btn);
		});

		selectTab('network');

		return E('div', { 'class': 'z2-wrap z2-stack' }, [
			E('h2', { 'class': 'cbi-section-title' }, _('Settings & Diagnostics')),
			tabBar,
			networkPanel,
			integrationPanel,
			diagnosticsPanel,
			updatesPanel
		]);
	}
});
