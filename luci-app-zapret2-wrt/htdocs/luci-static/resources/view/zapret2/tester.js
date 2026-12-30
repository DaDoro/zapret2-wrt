'use strict';
'require view';
'require ui';
'require dom';
'require poll';
'require zapret2.api as api';

var MODES = ['current', 'quick', 'all', 'youtube', 'custom'];

function stateMeta(st) {
	switch (st) {
	case 'running': return { cls: 'info', label: _('Running') };
	case 'completed': return { cls: 'ok', label: _('Completed') };
	case 'cancelled': return { cls: 'warn', label: _('Cancelled') };
	case 'error': return { cls: 'err', label: _('Error') };
	default: return { cls: 'muted', label: _('Idle') };
	}
}

function targetBadge(t) {
	if (t.ok && t.completed !== false)
		return E('span', { 'class': 'z2-badge ok' }, _('OK'));
	var r = String(t.reason || '').toLowerCase();
	if (t.responded && r.indexOf('http_') === 0)
		return E('span', { 'class': 'z2-badge warn' }, _('HTTP response'));
	if (r.indexOf('timeout') !== -1 || r.indexOf('timed') !== -1)
		return E('span', { 'class': 'z2-badge warn' }, _('Timeout'));
	if (r.indexOf('tls') !== -1 || r.indexOf('ssl') !== -1 || r.indexOf('reset') !== -1 || r.indexOf('rst') !== -1)
		return E('span', { 'class': 'z2-badge err' }, _('TLS/RST'));
	if (r.indexOf('dns') !== -1 || r.indexOf('resolve') !== -1)
		return E('span', { 'class': 'z2-badge err' }, _('DNS'));
	return E('span', { 'class': 'z2-badge err' }, _('Error'));
}

function scoreClass(pct) {
	var p = Number(pct) || 0;
	if (p >= 80)
		return 'is-good';
	if (p >= 50)
		return 'is-mid';
	return 'is-bad';
}

function deltaBadge(delta, isBaseline) {
	if (isBaseline)
		return E('span', { 'class': 'z2-badge muted' }, '—');
	var d = Number(delta) || 0;
	if (d > 0)
		return E('span', { 'class': 'z2-badge ok' }, '+%d'.format(d));
	if (d < 0)
		return E('span', { 'class': 'z2-badge err' }, '%d'.format(d));
	return E('span', { 'class': 'z2-badge muted' }, '0');
}

function canRecommend(st, row) {
	return st.state === 'completed' && st.restored === true && !st.is_running &&
		!st.error && !st.restore_error && st.mode !== 'current' &&
		row.valid === true && row.mode === 'preset' && row.id && row.id !== 'custom' &&
		!row.is_baseline && Number(row.passed) > 0 && Number(row.delta) > 0 &&
		Number(row.passed) > Number(st.baseline_score) &&
		(st.initial_score == null || Number(row.passed) > Number(st.initial_score));
}

function rowKey(row) {
	return [row.id || '', row.youtube_ws || '', row.is_baseline ? 'b' : 'p'].join('|');
}

return view.extend({
	handleSaveApply: null,
	handleSave: null,
	handleReset: null,

	load: function() {
		return L.resolveDefault(api.testStatus(), {
			state: 'idle',
			is_running: false,
			results: []
		});
	},

	applyStrategy: function(id, ws, btn) {
		var self = this;
		if (this.isReadonly || this.isApplying || this.isRunning || !id)
			return;
		this.isApplying = true;
		var origText = btn ? btn.textContent : '';
		if (btn) {
			btn.disabled = true;
			btn.textContent = _('Applying...');
		}
		var chain = api.strategyApply({ mode: 'preset', preset: id, youtube_ws: ws }).then(function(res) {
			res = res || {};
			if (res.ok)
				api.notifySuccess(_('Strategy %s applied').format(id));
			else if (res.rolled_back)
				api.notifyWarning(_('Apply failed and was rolled back: %s').format(api.extractError(res)));
			else
				api.notifyError(_('Failed to apply strategy: %s').format(api.extractError(res)));
		}).catch(function(err) {
			api.notifyError(api.extractError(err));
		}).finally(function() {
			self.isApplying = false;
			if (btn) {
				btn.disabled = self.isReadonly || self.isRunning;
				btn.textContent = origText;
			}
		});
		return chain;
	},

	refreshStatus: function() {
		var self = this;
		return L.resolveDefault(api.testStatus(), null).then(function(res) {
			if (res && typeof res === 'object') {
				var wasRunning = self.isRunning;
				self.updateView(res);
				if (wasRunning && !self.isRunning && !self.forcePoll) {
					self.forcePoll = false;
				}
			}
		});
	},

	updateView: function(st) {
		var self = this;
		var r = this.refs;
		if (!r)
			return;
		st = st || {};
		this.data = st;

		var state = st.state || 'idle';
		var running = !!st.is_running || state === 'running';
		this.isRunning = running;

		r.startBtn.disabled = this.isReadonly || running;
		r.stopBtn.disabled = this.isReadonly || !running;
		r.timeoutSelect.disabled = this.isReadonly || running;
		r.customTextarea.disabled = this.isReadonly || running;
		for (var m = 0; m < r.modeBtns.length; m++)
			r.modeBtns[m].disabled = this.isReadonly || running;

		var isIdle = state === 'idle' && !(Array.isArray(st.results) && st.results.length > 0);
		r.progressCard.classList.toggle('z2-hidden', isIdle);

		var meta = stateMeta(state);
		r.stateBadge.className = 'z2-badge ' + meta.cls;
		r.stateBadge.textContent = meta.label;

		var step = Number(st.step) || 0;
		var totalSteps = Number(st.total_steps) || 0;
		var pct = totalSteps > 0 ? Math.min(100, Math.round((step / totalSteps) * 100)) : 0;
		r.progressFill.style.width = pct + '%';

		var progText = totalSteps > 0
			? _('Step %d / %d (%d%%)').format(step, totalSteps, pct)
			: '';
		if (running && st.current_name) {
			var cur = st.current_name + (st.current_ws ? ' [' + st.current_ws + ']' : '');
			progText = progText ? (progText + ' — ' + cur) : cur;
		}
		var results = Array.isArray(st.results) ? st.results : [];
		var winner = results.find(function(row) {
			return canRecommend(st, row) && row.id === st.best_strategy &&
				(row.youtube_ws || '') === (st.best_youtube_ws || '') &&
				Number(row.passed) === Number(st.best_score) && Number(st.best_delta) > 0;
		});
		if (st.initial_score != null)
			progText += ' · ' + _('Original strategy %d/%d').format(st.initial_score, st.total_targets);
		if (!running && state !== 'idle') {
			if (st.error)
				progText += ' · ' + _('Test failed at %s').format(st.error);
			if (st.restored === false)
				progText += ' · ' + _('Recovery could not be verified.') + ' ' + (st.restore_error || '');
			else if (st.restored === true)
				progText += ' · ' + _('Original strategy restored');
			if (st.restored === true && state === 'completed' && !winner)
				progText += ' · ' + _('No advantage detected.');
		}
		r.progressLabel.textContent = progText;
		if (winner) {
			r.winnerBar.classList.remove('z2-hidden');
			var wInfo = [
				E('strong', {}, st.best_name || st.best_strategy),
				st.best_youtube_ws ? E('span', { 'class': 'z2-badge info' }, st.best_youtube_ws) : null,
				E('span', { 'class': 'z2-badge ok' }, '%d/%d'.format(Number(st.best_score) || 0, Number(st.total_targets) || 0)),
				deltaBadge(st.best_delta, false),
				E('span', { 'class': 'z2-muted' }, _('%d ms').format(Number(st.best_avg_ms) || 0))
			].filter(Boolean);
			var applyWinBtn = E('button', {
				'type': 'button',
				'class': 'btn cbi-button cbi-button-apply',
				'disabled': (this.isReadonly || running) ? 'disabled' : null,
				'click': function(ev) {
					self.applyStrategy(st.best_strategy, st.best_youtube_ws || '', ev.currentTarget);
				}
			}, _('Apply Winner'));
			dom.content(r.winnerBar, [
				E('div', { 'style': 'display:flex;align-items:center;gap:.45rem;flex-wrap:wrap' }, [
					E('span', { 'class': 'z2-muted' }, _('Best:'))
				].concat(wInfo)),
				applyWinBtn
			]);
		} else {
			r.winnerBar.classList.add('z2-hidden');
			dom.content(r.winnerBar, []);
		}

		r.exportBtn.disabled = running || results.length === 0;
		if (results.length === 0) {
			dom.content(r.resultsWrap, E('div', { 'class': 'z2-muted' },
				running ? _('Waiting for first probe result...') : _('No test results yet. Choose a mode and start a test.')));
			return;
		}

		var rows = [];
		for (var i = 0; i < results.length; i++) {
			(function(row) {
				var rk = rowKey(row);
				var expanded = !!self.expanded[rk];
				var passed = Number(row.passed) || 0;
				var total = Number(row.total) || 0;
				var rpct = Number(row.pct);
				if (isNaN(rpct))
					rpct = total > 0 ? Math.round((passed / total) * 100) : 0;

				var badges = [];
				if (row.is_baseline)
					badges.push(E('span', { 'class': 'z2-badge muted' }, _('Baseline')));
				if (row.youtube_ws)
					badges.push(E('span', { 'class': 'z2-badge info' }, String(row.youtube_ws)));
				if (row.valid === false)
					badges.push(E('span', { 'class': 'z2-badge err' }, _('Invalid')));

				var detailsBtn = E('button', {
					'type': 'button',
					'class': 'btn cbi-button',
					'aria-expanded': String(expanded),
					'data-row': i,
					'click': function(ev) {
						var index = ev.currentTarget.getAttribute('data-row');
						self.expanded[rk] = !self.expanded[rk];
						self.updateView(self.data);
						var button = r.resultsWrap.querySelector('button[data-row="' + index + '"]');
						if (button) button.focus();
					}
				}, expanded ? _('Hide') : _('Details'));

				var actions = [detailsBtn];
				if (canRecommend(st, row)) {
					actions.push(E('button', {
						'type': 'button',
						'class': 'btn cbi-button cbi-button-apply',
						'disabled': (self.isReadonly || running) ? 'disabled' : null,
						'click': function(ev) {
							self.applyStrategy(row.id, row.youtube_ws || '', ev.currentTarget);
						}
					}, _('Apply')));
				}

				rows.push(E('tr', {}, [
					E('td', {}, [
						E('div', { 'style': 'font-weight:600;word-break:break-word' }, row.name || row.id || '—'),
						badges.length ? E('div', { 'class': 'z2-preset-tags', 'style': 'margin-top:.2rem' }, badges) : null
					]),
					E('td', {}, [
						E('div', { 'class': 'z2-score-bar ' + scoreClass(rpct) }, [
							E('span', { 'class': 'z2-mono' }, '%d/%d'.format(passed, total)),
							E('span', { 'class': 'z2-score-bar-track' }, [
								E('span', { 'class': 'z2-score-bar-fill', 'style': 'width:' + Math.max(0, Math.min(100, rpct)) + '%' })
							]),
							E('span', { 'class': 'z2-muted' }, '%d%%'.format(rpct))
						])
					]),
					E('td', {}, deltaBadge(row.delta, row.is_baseline || st.restored == null)),
					E('td', { 'class': 'z2-mono' }, _('%d ms').format(Number(row.avg_ms) || 0)),
					E('td', {}, E('div', { 'class': 'z2-btn-row' }, actions))
				]));

				if (expanded) {
					var targets = Array.isArray(row.targets) ? row.targets : [];
					var detailBody;
					if (targets.length === 0) {
						detailBody = E('div', { 'class': 'z2-muted' }, row.error || _('No target probe details available.'));
					} else {
						var trows = targets.map(function(t) {
							return E('tr', {}, [
								E('td', { 'style': 'font-weight:600' }, t.key || '—'),
								E('td', { 'class': 'z2-mono', 'style': 'word-break:break-all' }, t.url || '—'),
								E('td', {}, targetBadge(t)),
								E('td', { 'class': 'z2-mono' }, Number(t.code) > 0 ? String(t.code) : '—'),
								E('td', { 'class': 'z2-mono' }, _('%d ms').format(Number(t.ms) || 0)),
								E('td', { 'class': 'z2-muted' }, t.reason || '—')
							]);
						});
						detailBody = E('div', { 'class': 'z2-table-wrap' }, [
							E('table', { 'class': 'z2-table' }, [
								E('thead', {}, E('tr', {}, [
									E('th', {}, _('Target')),
									E('th', {}, _('URL')),
									E('th', {}, _('Status')),
									E('th', {}, _('HTTP')),
									E('th', {}, _('Latency')),
									E('th', {}, _('Reason'))
								])),
								E('tbody', {}, trows)
							])
						]);
					}
					rows.push(E('tr', { 'class': 'z2-detail-row' }, [
						E('td', { 'colspan': '5' }, detailBody)
					]));
				}
			})(results[i]);
		}

		dom.content(r.resultsWrap, E('div', { 'class': 'z2-table-wrap' }, [
			E('table', { 'class': 'z2-table z2-test-results' }, [
				E('thead', {}, E('tr', {}, [
					E('th', {}, _('Strategy')),
					E('th', {}, _('Score')),
					E('th', {}, _('vs Baseline')),
					E('th', {}, _('Avg Latency')),
					E('th', {}, _('Actions'))
				])),
				E('tbody', {}, rows)
			])
		]));
	},

	render: function(data) {
		var self = this;
		api.loadCss();

		this.isReadonly = !L.hasViewPermission();
		this.isApplying = false;
		this.isRunning = false;
		this.forcePoll = false;
		this.expanded = Object.create(null);
		this.selectedMode = (data && data.mode && MODES.indexOf(data.mode) !== -1)
			? data.mode
			: 'quick';

		var modeLabels = {
			current: _('Current'),
			quick: _('Quick'),
			all: _('All Presets'),
			youtube: _('YouTube'),
			custom: _('Custom Domains')
		};
		var modeDescriptions = {
			current: _('Test the running strategy without restarting the service.'),
			quick: _('Compare commonly used presets.'),
			all: _('Compare all installed presets.'),
			youtube: _('Compare presets and YouTube settings.'),
			custom: _('Compare common presets on your own URLs.')
		};
		var modeHint = E('div', { 'class': 'z2-muted' }, modeDescriptions[this.selectedMode]);
		var warning = E('div', {
			'class': 'z2-alert is-warn' + (this.selectedMode === 'current' ? ' z2-hidden' : '')
		}, _('Traffic processing will be interrupted for all devices during comparison.'));

		var modeBtns = MODES.map(function(id) {
			var btn = E('button', {
				'type': 'button',
				'aria-pressed': String(self.selectedMode === id),
				'class': 'z2-mode-card' + (self.selectedMode === id ? ' is-active' : ''),
				'disabled': self.isReadonly ? 'disabled' : null,
				'click': function() {
					if (self.isRunning || self.isReadonly)
						return;
					self.selectedMode = id;
					for (var i = 0; i < modeBtns.length; i++) {
						modeBtns[i].classList.toggle('is-active', modeBtns[i]._mode === id);
						modeBtns[i].setAttribute('aria-pressed', String(modeBtns[i]._mode === id));
					}
					modeHint.textContent = modeDescriptions[id];
					warning.classList.toggle('z2-hidden', id === 'current');
					customField.classList.toggle('z2-hidden', id !== 'custom');
				}
			}, modeLabels[id]);
			btn._mode = id;
			return btn;
		});

		var timeoutSelect = E('select', {
			'id': 'z2-test-timeout',
			'class': 'cbi-input-select',
			'style': 'width:auto',
			'disabled': this.isReadonly ? 'disabled' : null
		}, ['3', '4', '6', '8', '10'].map(function(sec) {
			return E('option', { 'value': sec }, _('%s s').format(sec));
		}));
		timeoutSelect.value = (data && data.timeout && ['3', '4', '6', '8', '10'].indexOf(String(data.timeout)) !== -1)
			? String(data.timeout)
			: '4';

		var customTextarea = E('textarea', {
			'id': 'z2-test-urls',
			'class': 'z2-textarea',
			'rows': '5',
			'style': 'min-height:110px',
			'placeholder': 'https://example.com',
			'disabled': this.isReadonly ? 'disabled' : null
		});

		var customField = E('div', {
			'class': 'z2-field' + (this.selectedMode === 'custom' ? '' : ' z2-hidden')
		}, [
			E('label', { 'for': 'z2-test-urls', 'class': 'z2-field-label' }, _('Custom URLs (one per line)')),
			customTextarea,
			E('span', { 'class': 'z2-field-hint' }, _('Maximum 30 URLs.'))
		]);

		var startBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-apply',
			'disabled': this.isReadonly ? 'disabled' : null,
			'click': function() {
				if (self.isReadonly || self.isRunning)
					return;
				var customText = self.selectedMode === 'custom' ? customTextarea.value.trim() : '';
				if (self.selectedMode === 'custom' && !customText) {
					api.notifyWarning(_('Enter at least one URL to test.'));
					return;
				}
				var timeout = parseInt(timeoutSelect.value, 10) || 4;
				startBtn.disabled = true;
				api.testStart(self.selectedMode, customText, timeout).then(function(res) {
					res = res || {};
					if (res.ok !== true) {
						api.notifyError(api.extractError(res));
						startBtn.disabled = self.isReadonly;
						return;
					}
					self.isRunning = true;
					self.forcePoll = true;
					api.notifySuccess(_('Strategy test started'));
					return self.refreshStatus();
				}, function(err) {
					api.notifyError(api.extractError(err));
					startBtn.disabled = self.isReadonly;
				});
			}
		}, _('Start Test'));

		var stopBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-negative',
			'disabled': 'disabled',
			'click': function() {
				if (self.isReadonly || !self.isRunning)
					return;
				stopBtn.disabled = true;
				api.testStop().then(function(res) {
					res = res || {};
					if (res.ok !== true)
						api.notifyError(api.extractError(res));
					else
						api.notifyWarning(_('Stopping test and restoring original strategy...'));
					self.forcePoll = true;
					return self.refreshStatus();
				}, function(err) {
					api.notifyError(api.extractError(err));
				});
			}
		}, _('Stop Test'));

		var controlsCard = E('div', { 'class': 'z2-card z2-stack' }, [
			E('div', { 'class': 'z2-card-head', 'style': 'margin-bottom:0' }, [
				E('div', {}, [
					E('h3', { 'class': 'z2-card-title' }, _('Strategy Tester')),
					E('p', { 'class': 'z2-card-sub' }, _('Scores count completed HTTP requests with a 2xx or 3xx response. A response alone does not confirm access to content.'))
				])
			]),
			E('div', { 'class': 'z2-mode-grid' }, modeBtns),
			modeHint,
			warning,
			customField,
			E('div', { 'class': 'z2-btn-row' }, [
				E('label', { 'for': 'z2-test-timeout', 'class': 'z2-field-label', 'style': 'margin-right:.2rem' }, _('Timeout')),
				timeoutSelect,
				startBtn,
				stopBtn
			])
		]);

		var stateBadge = E('span', { 'class': 'z2-badge muted' }, _('Idle'));
		var progressFill = E('div', { 'class': 'z2-progress-fill', 'style': 'width:0%' });
		var progressLabel = E('div', { 'role': 'status', 'class': 'z2-muted', 'style': 'font-size:.82rem' });
		var winnerBar = E('div', { 'class': 'z2-winner-bar z2-hidden' });

		var progressCard = E('div', { 'class': 'z2-card z2-stack z2-hidden' }, [
			E('div', { 'class': 'z2-card-head', 'style': 'margin-bottom:0' }, [
				E('h3', { 'class': 'z2-card-title' }, _('Progress & Summary')),
				stateBadge
			]),
			E('div', { 'class': 'z2-progress' }, [progressFill]),
			progressLabel,
			winnerBar
		]);

		var exportBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button',
			'disabled': 'disabled',
			'click': function() {
				api.testReport().then(function(res) {
					var text = typeof res === 'string'
						? res
						: ((res && (res.report || res.output || res.content)) || '');
					if (!text) {
						api.notifyWarning(_('No report available yet.'));
						return;
					}
					var blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
					var url = URL.createObjectURL(blob);
					var a = document.createElement('a');
					a.href = url;
					a.download = 'zapret2-test-report.txt';
					document.body.appendChild(a);
					a.click();
					document.body.removeChild(a);
					setTimeout(function() { URL.revokeObjectURL(url); }, 1000);
				}, function(err) {
					api.notifyError(api.extractError(err));
				});
			}
		}, _('Export Report (.txt)'));

		var refreshBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button',
			'click': function() { self.refreshStatus(); }
		}, _('Refresh'));

		var resultsWrap = E('div', {});
		var resultsCard = E('div', { 'class': 'z2-card z2-stack' }, [
			E('div', { 'class': 'z2-card-head', 'style': 'margin-bottom:0' }, [
				E('h3', { 'class': 'z2-card-title' }, _('Results')),
				E('div', { 'class': 'z2-btn-row' }, [exportBtn, refreshBtn])
			]),
			resultsWrap
		]);

		this.refs = {
			modeBtns: modeBtns,
			timeoutSelect: timeoutSelect,
			customTextarea: customTextarea,
			startBtn: startBtn,
			stopBtn: stopBtn,
			progressCard: progressCard,
			stateBadge: stateBadge,
			progressFill: progressFill,
			progressLabel: progressLabel,
			winnerBar: winnerBar,
			exportBtn: exportBtn,
			resultsWrap: resultsWrap
		};

		this.updateView(data);

		poll.add(function() {
			if (!self.isRunning && !self.forcePoll)
				return;
			var wasRunning = self.isRunning;
			self.forcePoll = false;
			return L.resolveDefault(api.testStatus(), null).then(function(res) {
				if (!res || typeof res !== 'object')
					return;
				self.updateView(res);
				if (wasRunning && !self.isRunning)
					self.forcePoll = false;
			});
		}, 2);

		return E('div', { 'class': 'z2-wrap z2-stack' }, [
			controlsCard,
			progressCard,
			resultsCard
		]);
	}
});
