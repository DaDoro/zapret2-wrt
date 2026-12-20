'use strict';
'require view';
'require dom';
'require poll';
'require zapret2.api as api';

function formatModeLabel(mode) {
	if (mode === 'expert')
		return _('Expert');
	if (mode === 'preset')
		return _('Preset');
	return mode || '—';
}

function formatGameFilterLabel(val) {
	switch (val) {
	case 'disabled':
		return _('Disabled');
	case 'tcp':
		return _('TCP');
	case 'udp':
		return _('UDP');
	case 'all':
		return _('TCP + UDP');
	default:
		return val || '—';
	}
}

function formatIpsetLabel(val) {
	switch (val) {
	case 'none':
		return _('None');
	case 'loaded':
		return _('Loaded');
	case 'any':
		return _('Any');
	default:
		return val || '—';
	}
}

function formatYoutubeWsLabel(val) {
	if (!val || val === 'disabled')
		return _('Disabled');
	return String(val);
}

function formatFlowOffloadLabel(val) {
	switch (val) {
	case 'hardware':
		return _('Hardware');
	case 'software':
		return _('Software');
	case 'none':
		return _('None');
	case 'donttouch':
		return _('Do not touch');
	default:
		return val || '—';
	}
}

function formatEventSummary(ev) {
	ev = ev || {};
	var type = ev.type && ev.type !== 'unknown' ? String(ev.type) : '';
	var reason = ev.reason ? String(ev.reason) : '';
	var ts = api.formatTimestamp(ev.timestamp);

	if (!type && !reason && ts === '—')
		return '—';

	var parts = [];
	if (type)
		parts.push(type);
	if (reason)
		parts.push(reason);
	if (ts !== '—')
		parts.push(ts);
	return parts.join(' · ');
}

function makeKvItem(label, valueEl) {
	return E('div', { 'class': 'z2-kv-item' }, [
		E('span', { 'class': 'z2-muted' }, label),
		valueEl
	]);
}

function makeStatTile(label, valueEl) {
	return E('div', { 'class': 'z2-stat-tile' }, [
		E('div', { 'class': 'z2-stat-label' }, label),
		valueEl
	]);
}

return view.extend({
	load: function() {
		return Promise.all([
			L.resolveDefault(api.status(), {}),
			L.resolveDefault(api.fakes(), {})
		]);
	},

	buildAlerts: function(status) {
		status = status || {};
		var network = status.network || {};
		var strategy = status.strategy || {};
		var issues = Array.isArray(status.issues) ? status.issues : [];
		var seen = Object.create(null);
		var alerts = [];

		for (var i = 0; i < issues.length; i++) {
			var code = String(issues[i] || '');
			if (!code || seen[code])
				continue;
			seen[code] = true;
			var info = api.issueInfo(code);
			alerts.push({
				code: code,
				severity: info.severity || 'info',
				title: info.title,
				description: info.description,
				action: info.action
			});
		}

		if (network.fw4_offload_conflict && !seen.fw4_offload_conflict) {
			seen.fw4_offload_conflict = true;
			var fwInfo = api.issueInfo('fw4_offload_conflict');
			alerts.push({
				code: 'fw4_offload_conflict',
				severity: fwInfo.severity || 'err',
				title: fwInfo.title,
				description: fwInfo.description,
				action: fwInfo.action
			});
		}

		if (strategy.tcp_ts_required) {
			alerts.push({
				code: 'windows_tcp_ts_tip',
				severity: 'info',
				title: _('Windows client TCP timestamps tip'),
				description: _('The active strategy uses TCP timestamps. On Windows clients, enable them if needed: %s').format('netsh int tcp set global timestamps=enabled'),
				action: null
			});
		}

		return alerts;
	},

	renderAlertAction: function(alert) {
		var self = this;
		var action = alert.action;
		var disabled = this.isReadonly || this.actionBusy;

		if (action === 'fix_fw4_offload') {
			return E('button', {
				'type': 'button',
				'class': 'btn cbi-button cbi-button-apply',
				'disabled': disabled ? 'disabled' : null,
				'click': function() {
					self.runFixFw4Offload();
				}
			}, _('Fix automatically'));
		}

		if (action === 'disable_debug') {
			return E('button', {
				'type': 'button',
				'class': 'btn cbi-button cbi-button-action',
				'disabled': disabled ? 'disabled' : null,
				'click': function() {
					self.runDisableDebug();
				}
			}, _('Disable debug log'));
		}

		if (action === 'restart') {
			return E('button', {
				'type': 'button',
				'class': 'btn cbi-button cbi-button-action',
				'disabled': disabled ? 'disabled' : null,
				'click': function() {
					self.runServiceAction('restart');
				}
			}, _('Restart service'));
		}

		if (action === 'open_strategies' || action === 'strategies') {
			return E('a', {
				'class': 'btn cbi-button cbi-button-neutral',
				'href': L.url('admin/services/zapret2/strategies')
			}, _('Open Strategies'));
		}

		if (action === 'settings') {
			return E('a', {
				'class': 'btn cbi-button cbi-button-neutral',
				'href': L.url('admin/services/zapret2/settings')
			}, _('Open Settings'));
		}

		if (action === 'diagnostics') {
			return E('a', {
				'class': 'btn cbi-button cbi-button-neutral',
				'href': L.url('admin/services/zapret2/settings')
			}, _('Open Diagnostics'));
		}

		return null;
	},

	setControlsBusy: function(busy) {
		this.actionBusy = !!busy;
		var dis = this.isReadonly || this.actionBusy;
		var r = this.refs;
		if (r) {
			r.startBtn.disabled = dis;
			r.stopBtn.disabled = dis;
			r.restartBtn.disabled = dis;
		}
		this.updateAlerts(this.statusData, true);
	},

	updateAlerts: function(status, force) {
		var r = this.refs;
		if (!r)
			return;

		var alerts = this.buildAlerts(status);
		var sig = alerts.map(function(a) { return a.code; }).join(',') + '|' + (this.actionBusy ? '1' : '0') + '|' + (this.isReadonly ? '1' : '0');

		if (alerts.length === 0) {
			r.alertsCard.classList.add('z2-hidden');
			if (this.lastAlertsSig !== '') {
				dom.content(r.alertList, []);
				this.lastAlertsSig = '';
			}
			return;
		}

		r.alertsCard.classList.remove('z2-hidden');
		if (!force && this.lastAlertsSig === sig)
			return;
		this.lastAlertsSig = sig;

		var nodes = [];
		for (var i = 0; i < alerts.length; i++) {
			var a = alerts[i];
			var sevCls = a.severity === 'err' ? 'is-err' : (a.severity === 'warn' ? 'is-warn' : 'is-info');
			var actNode = this.renderAlertAction(a);
			nodes.push(E('div', { 'class': 'z2-alert ' + sevCls }, [
				E('div', { 'class': 'z2-alert-body' }, [
					E('div', { 'style': 'font-weight:600;margin-bottom:.15rem' }, a.title),
					E('div', { 'class': 'z2-muted' }, a.description)
				]),
				actNode ? E('div', { 'class': 'z2-alert-actions' }, [actNode]) : E('span')
			]));
		}
		dom.content(r.alertList, nodes);
	},

	updateView: function(status, fakes) {
		status = status || {};
		fakes = fakes || this.fakesData || {};
		this.statusData = status;
		this.fakesData = fakes;

		var r = this.refs;
		if (!r)
			return;

		var service = status.service || {};
		var versions = status.versions || {};
		var strategy = status.strategy || {};
		var toggles = strategy.toggles || {};
		var network = status.network || {};
		var nfqueue = status.nfqueue || {};
		var lastEvent = status.last_event || {};

		var health = status.health || 'unknown';
		var meta = api.healthMeta(health);
		var dotCls = 'z2-hero-dot';
		if (health === 'ok')
			dotCls += ' is-ok';
		else if (health === 'degraded')
			dotCls += ' is-degraded';
		else if (health === 'stopped')
			dotCls += ' is-stopped';
		else if (health === 'down')
			dotCls += ' is-down';

		r.heroDot.className = dotCls;
		r.healthBadge.className = 'z2-badge ' + meta.cls;
		r.healthBadge.textContent = meta.label;

		var modeLabel = formatModeLabel(strategy.mode);
		var stratLabel = strategy.name || strategy.id || '—';
		if (strategy.name && strategy.id && strategy.name !== strategy.id)
			stratLabel = strategy.name + ' (' + strategy.id + ')';

		var pidText = service.running && service.pid ? _('PID %s').format(service.pid) : _('Not running');
		var uptimeText = service.running ? api.formatUptime(service.uptime_sec) : '—';
		r.heroSub.textContent = _('Mode: %s · Strategy: %s · %s · Uptime: %s').format(
			modeLabel,
			stratLabel,
			pidText,
			uptimeText
		);

		this.updateAlerts(status, false);

		r.kvMode.textContent = modeLabel;
		r.kvStrategy.textContent = stratLabel;
		r.kvGameFilter.textContent = formatGameFilterLabel(toggles.game_filter);
		r.kvIpset.textContent = formatIpsetLabel(toggles.ipset_mode);
		r.kvYoutubeWs.textContent = formatYoutubeWsLabel(toggles.youtube_ws);
		r.kvAutohost.textContent = toggles.autohostlist ? _('Enabled') : _('Disabled');
		r.kvDiscordFake.textContent = fakes.active_discord || '—';
		r.kvGameFake.textContent = fakes.active_game || '—';
		r.kvOffload.textContent = formatFlowOffloadLabel(network.flowoffload);
		r.kvExcluded.textContent = network.excluded_devices != null ? String(network.excluded_devices) : '0';

		r.statPkgVer.textContent = versions.package || '—';
		r.statNfqVer.textContent = versions.nfqws2 || '—';
		r.statPresetsVer.textContent = versions.presets || '—';
		r.statUptime.textContent = service.running ? api.formatUptime(service.uptime_sec) : '—';
		r.statRss.textContent = service.running ? api.formatKb(service.rss_kb) : '—';
		r.statRespawn.textContent = service.respawn_count != null ? String(service.respawn_count) : '0';
		r.statQnum.textContent = nfqueue.qnum != null ? String(nfqueue.qnum) : '—';
		r.statPktTcp.textContent = nfqueue.packets_tcp != null ? String(nfqueue.packets_tcp) : '0';
		r.statPktUdp.textContent = nfqueue.packets_udp != null ? String(nfqueue.packets_udp) : '0';
		r.statQDrop.textContent = nfqueue.queue_dropped != null ? String(nfqueue.queue_dropped) : '0';
		r.statUDrop.textContent = nfqueue.user_dropped != null ? String(nfqueue.user_dropped) : '0';

		r.kvPortsTcp.textContent = network.ports_tcp || '—';
		r.kvPortsUdp.textContent = network.ports_udp || '—';
		r.kvLastEvent.textContent = formatEventSummary(lastEvent);
	},

	refreshStatus: function(includeFakes) {
		var self = this;
		if (this.pollBusy)
			return Promise.resolve();
		this.pollBusy = true;

		var p = includeFakes
			? Promise.all([L.resolveDefault(api.status(), null), L.resolveDefault(api.fakes(), null)])
			: Promise.all([L.resolveDefault(api.status(), null), Promise.resolve(null)]);

		return p.then(function(res) {
			if (res[0] && typeof res[0] === 'object')
				self.updateView(res[0], res[1] || self.fakesData);
		}).finally(function() {
			self.pollBusy = false;
		});
	},

	runServiceAction: function(action) {
		var self = this;
		if (this.isReadonly || this.actionBusy)
			return;
		this.setControlsBusy(true);

		return api.serviceAction(action).then(function(res) {
			res = res || {};
			if (res.ok) {
				if (action === 'start')
					api.notifySuccess(_('Service started'));
				else if (action === 'stop')
					api.notifySuccess(_('Service stopped'));
				else
					api.notifySuccess(_('Service restarted'));
			} else {
				api.notifyError(_('Service action failed: %s').format(api.extractError(res)));
			}
			return self.refreshStatus(true);
		}, function(err) {
			api.notifyError(_('Service action failed: %s').format(api.extractError(err)));
		}).finally(function() {
			self.setControlsBusy(false);
		});
	},

	runFixFw4Offload: function() {
		var self = this;
		if (this.isReadonly || this.actionBusy)
			return;
		this.setControlsBusy(true);

		return api.fixFw4Offload().then(function(res) {
			res = res || {};
			if (!res.ok) {
				api.notifyError(_('Failed to update firewall offloading: %s').format(api.extractError(res)));
				return null;
			}
			return api.apply('fix_fw4_offload').then(function(applyRes) {
				applyRes = applyRes || {};
				if (applyRes.ok) {
					api.notifySuccess(_('Firewall software offloading disabled and settings applied'));
				} else {
					api.notifyWarning(_('Firewall updated, but apply reported an issue: %s').format(api.extractError(applyRes)));
				}
				return self.refreshStatus(true);
			});
		}, function(err) {
			api.notifyError(_('Failed to update firewall offloading: %s').format(api.extractError(err)));
		}).finally(function() {
			self.setControlsBusy(false);
		});
	},

	runDisableDebug: function() {
		var self = this;
		if (this.isReadonly || this.actionBusy)
			return;
		this.setControlsBusy(true);

		return api.debugTemp(0, 5).then(function(res) {
			res = res || {};
			if (res.ok) {
				api.notifySuccess(_('Debug logging disabled'));
			} else {
				api.notifyError(_('Failed to disable debug logging: %s').format(api.extractError(res)));
			}
			return self.refreshStatus(true);
		}, function(err) {
			api.notifyError(_('Failed to disable debug logging: %s').format(api.extractError(err)));
		}).finally(function() {
			self.setControlsBusy(false);
		});
	},

	render: function(data) {
		var self = this;
		api.loadCss();

		this.isReadonly = !L.hasViewPermission();
		this.actionBusy = false;
		this.pollBusy = false;
		this.lastAlertsSig = null;

		var status = (data && data[0]) || {};
		var fakes = (data && data[1]) || {};
		this.statusData = status;
		this.fakesData = fakes;

		var heroDot = E('span', { 'class': 'z2-hero-dot' });
		var healthBadge = E('span', { 'class': 'z2-badge muted' }, _('Unknown'));
		var heroSub = E('div', { 'class': 'z2-card-sub' }, '—');

		var startBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-apply',
			'disabled': this.isReadonly ? 'disabled' : null,
			'click': function() { self.runServiceAction('start'); }
		}, _('Start'));

		var stopBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-reset',
			'disabled': this.isReadonly ? 'disabled' : null,
			'click': function() { self.runServiceAction('stop'); }
		}, _('Stop'));

		var restartBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-action',
			'disabled': this.isReadonly ? 'disabled' : null,
			'click': function() { self.runServiceAction('restart'); }
		}, _('Restart'));

		var heroCard = E('div', { 'class': 'z2-card z2-hero' }, [
			E('div', { 'class': 'z2-hero-main' }, [
				heroDot,
				E('div', { 'style': 'min-width:0' }, [
					E('div', { 'style': 'display:flex;align-items:center;gap:.5rem;flex-wrap:wrap' }, [
						E('h2', { 'class': 'z2-card-title' }, 'Zapret2'),
						healthBadge
					]),
					heroSub
				])
			]),
			E('div', { 'class': 'z2-hero-actions' }, [startBtn, stopBtn, restartBtn])
		]);

		var alertList = E('div', { 'class': 'z2-alert-list' });
		var alertsCard = E('div', { 'class': 'z2-card z2-hidden' }, [
			E('div', { 'class': 'z2-card-head' }, [
				E('div', {}, [
					E('h3', { 'class': 'z2-card-title' }, _('Alerts & Recommendations')),
					E('p', { 'class': 'z2-card-sub' }, _('Detected health issues and strategy notes'))
				])
			]),
			alertList
		]);

		var kvMode = E('span', { 'style': 'font-weight:600' }, '—');
		var kvStrategy = E('span', { 'class': 'z2-mono', 'style': 'font-weight:600;word-break:break-word' }, '—');
		var kvGameFilter = E('span', {}, '—');
		var kvIpset = E('span', {}, '—');
		var kvYoutubeWs = E('span', {}, '—');
		var kvAutohost = E('span', {}, '—');
		var kvDiscordFake = E('span', { 'class': 'z2-mono' }, '—');
		var kvGameFake = E('span', { 'class': 'z2-mono' }, '—');
		var kvOffload = E('span', {}, '—');
		var kvExcluded = E('span', {}, '0');

		var strategyCard = E('div', { 'class': 'z2-card' }, [
			E('div', { 'class': 'z2-card-head' }, [
				E('div', {}, [
					E('h3', { 'class': 'z2-card-title' }, _('Active Strategy & Toggles')),
					E('p', { 'class': 'z2-card-sub' }, _('Current operating mode, Flowseal options, and active UDP fakes'))
				]),
				E('a', {
					'class': 'btn cbi-button cbi-button-action',
					'href': L.url('admin/services/zapret2/strategies')
				}, _('Configure Strategies'))
			]),
			E('div', { 'class': 'z2-kv-grid' }, [
				makeKvItem(_('Mode'), kvMode),
				makeKvItem(_('Strategy'), kvStrategy),
				makeKvItem(_('Game Filter'), kvGameFilter),
				makeKvItem(_('IPSet Filter'), kvIpset),
				makeKvItem(_('YouTube WS'), kvYoutubeWs),
				makeKvItem(_('Auto-hostlist'), kvAutohost),
				makeKvItem(_('Active Discord Fake'), kvDiscordFake),
				makeKvItem(_('Active Game Fake'), kvGameFake),
				makeKvItem(_('Flow Offload'), kvOffload),
				makeKvItem(_('Excluded Devices'), kvExcluded)
			])
		]);

		var statPkgVer = E('div', { 'class': 'z2-stat-value' }, '—');
		var statNfqVer = E('div', { 'class': 'z2-stat-value' }, '—');
		var statPresetsVer = E('div', { 'class': 'z2-stat-value' }, '—');
		var statUptime = E('div', { 'class': 'z2-stat-value' }, '—');
		var statRss = E('div', { 'class': 'z2-stat-value' }, '—');
		var statRespawn = E('div', { 'class': 'z2-stat-value' }, '0');
		var statQnum = E('div', { 'class': 'z2-stat-value' }, '—');
		var statPktTcp = E('div', { 'class': 'z2-stat-value' }, '0');
		var statPktUdp = E('div', { 'class': 'z2-stat-value' }, '0');
		var statQDrop = E('div', { 'class': 'z2-stat-value' }, '0');
		var statUDrop = E('div', { 'class': 'z2-stat-value' }, '0');

		var telemetryCard = E('div', { 'class': 'z2-card' }, [
			E('div', { 'class': 'z2-card-head' }, [
				E('div', {}, [
					E('h3', { 'class': 'z2-card-title' }, _('Live Telemetry')),
					E('p', { 'class': 'z2-card-sub' }, _('Versions, process health, and NFQUEUE counters (refreshed every 5 seconds)'))
				])
			]),
			E('div', { 'class': 'z2-stat-grid' }, [
				makeStatTile(_('zapret2-wrt Version'), statPkgVer),
				makeStatTile(_('nfqws2 Version'), statNfqVer),
				makeStatTile(_('Flowseal Presets'), statPresetsVer),
				makeStatTile(_('Uptime'), statUptime),
				makeStatTile(_('Memory (RSS)'), statRss),
				makeStatTile(_('Respawn Count'), statRespawn),
				makeStatTile(_('NFQUEUE Number'), statQnum),
				makeStatTile(_('TCP Packets'), statPktTcp),
				makeStatTile(_('UDP Packets'), statPktUdp),
				makeStatTile(_('Queue Dropped'), statQDrop),
				makeStatTile(_('User Dropped'), statUDrop)
			])
		]);

		var kvPortsTcp = E('span', { 'class': 'z2-mono', 'style': 'word-break:break-word;text-align:right' }, '—');
		var kvPortsUdp = E('span', { 'class': 'z2-mono', 'style': 'word-break:break-word;text-align:right' }, '—');
		var kvLastEvent = E('span', { 'style': 'word-break:break-word;text-align:right' }, '—');

		var eventsCard = E('div', { 'class': 'z2-card' }, [
			E('div', { 'class': 'z2-card-head' }, [
				E('div', {}, [
					E('h3', { 'class': 'z2-card-title' }, _('Ports & Last Event')),
					E('p', { 'class': 'z2-card-sub' }, _('Active firewall queue ports and most recent lifecycle event'))
				])
			]),
			E('div', { 'class': 'z2-kv-grid' }, [
				makeKvItem(_('Active TCP Ports'), kvPortsTcp),
				makeKvItem(_('Active UDP Ports'), kvPortsUdp),
				makeKvItem(_('Last Event'), kvLastEvent)
			])
		]);

		this.refs = {
			heroDot: heroDot,
			healthBadge: healthBadge,
			heroSub: heroSub,
			startBtn: startBtn,
			stopBtn: stopBtn,
			restartBtn: restartBtn,
			alertsCard: alertsCard,
			alertList: alertList,
			kvMode: kvMode,
			kvStrategy: kvStrategy,
			kvGameFilter: kvGameFilter,
			kvIpset: kvIpset,
			kvYoutubeWs: kvYoutubeWs,
			kvAutohost: kvAutohost,
			kvDiscordFake: kvDiscordFake,
			kvGameFake: kvGameFake,
			kvOffload: kvOffload,
			kvExcluded: kvExcluded,
			statPkgVer: statPkgVer,
			statNfqVer: statNfqVer,
			statPresetsVer: statPresetsVer,
			statUptime: statUptime,
			statRss: statRss,
			statRespawn: statRespawn,
			statQnum: statQnum,
			statPktTcp: statPktTcp,
			statPktUdp: statPktUdp,
			statQDrop: statQDrop,
			statUDrop: statUDrop,
			kvPortsTcp: kvPortsTcp,
			kvPortsUdp: kvPortsUdp,
			kvLastEvent: kvLastEvent
		};

		this.updateView(status, fakes);

		poll.add(L.bind(this.refreshStatus, this, false), 5);

		return E('div', { 'class': 'z2-wrap z2-stack' }, [
			heroCard,
			alertsCard,
			strategyCard,
			telemetryCard,
			eventsCard
		]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
