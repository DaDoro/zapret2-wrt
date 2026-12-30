'use strict';
'require view';
'require ui';
'require dom';
'require uci';
'require zapret2.api as api';

var ALL_DIFF_KEYS = [
	'mode',
	'preset',
	'game_filter',
	'game_ports_tcp',
	'game_ports_udp',
	'ipset_mode',
	'youtube_ws',
	'autohostlist',
	'active_fake_discord',
	'active_fake_game',
	'custom_profile'
];

function diffLabelFor(key) {
	switch (key) {
	case 'mode': return _('Mode');
	case 'preset': return _('Preset');
	case 'game_filter': return _('Game Filter');
	case 'game_ports_tcp': return _('Game TCP Ports');
	case 'game_ports_udp': return _('Game UDP Ports');
	case 'ipset_mode': return _('IPSet Filter');
	case 'youtube_ws': return _('YouTube WS');
	case 'autohostlist': return _('Auto-hostlist');
	case 'active_fake_discord': return _('Discord UDP Fake');
	case 'active_fake_game': return _('Game UDP Fake');
	case 'custom_profile': return _('Custom Profile');
	default: return key;
	}
}

function arrayBufferToBase64(buffer) {
	var bytes = new Uint8Array(buffer);
	var chunkSize = 0x8000;
	var binary = '';
	for (var i = 0; i < bytes.length; i += chunkSize) {
		var sub = bytes.subarray(i, i + chunkSize);
		binary += String.fromCharCode.apply(null, sub);
	}
	return btoa(binary);
}

function slugifyId(name) {
	var s = String(name || '').replace(/\.bat$/i, '');
	s = s.replace(/[^A-Za-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
	return s || 'custom_import';
}

function populateFakeSelect(selectEl, fakesList, selectedValue) {
	var seen = Object.create(null);
	var opts = [];
	var list = Array.isArray(fakesList) ? fakesList : [];

	for (var i = 0; i < list.length; i++) {
		var f = list[i];
		if (!f || !f.name || seen[f.name])
			continue;
		seen[f.name] = true;
		var label = _('%s (%s, %s)').format(f.name, f.layer || 'system', api.formatBytes(f.size));
		opts.push(E('option', { 'value': f.name }, label));
	}

	if (selectedValue && !seen[selectedValue]) {
		opts.unshift(E('option', { 'value': selectedValue }, selectedValue));
	}

	dom.content(selectEl, opts);
	if (selectedValue)
		selectEl.value = selectedValue;
}

function ensureOption(selectEl, value) {
	if (!value)
		return;
	for (var i = 0; i < selectEl.options.length; i++) {
		if (selectEl.options[i].value === value) {
			selectEl.value = value;
			return;
		}
	}
	selectEl.appendChild(E('option', { 'value': value }, value));
	selectEl.value = value;
}

return view.extend({
	load: function() {
		return Promise.all([
			L.resolveDefault(api.status(), {}),
			L.resolveDefault(api.presets(), {}),
			L.resolveDefault(api.fakes(), {}),
			uci.load('zapret2'),
			L.resolveDefault(api.customProfileGet(''), {}),
			L.resolveDefault(api.testStatus(), {})
		]);
	},

	readInitialState: function(status, presetsRes, fakesRes, customRes) {
		var strategy = (status && status.strategy) || {};
		var toggles = strategy.toggles || {};
		var uciAuto = uci.get('zapret2', 'main', 'autohostlist');
		var autoVal = uciAuto != null ? String(uciAuto) : (toggles.autohostlist ? '1' : '0');

		return {
			mode: uci.get('zapret2', 'main', 'mode') || strategy.mode || 'preset',
			preset: uci.get('zapret2', 'main', 'preset') || (presetsRes && presetsRes.active_preset) || strategy.id || 'general_ALT13',
			game_filter: uci.get('zapret2', 'flowseal', 'game_filter') || toggles.game_filter || 'disabled',
			game_ports_tcp: uci.get('zapret2', 'flowseal', 'game_ports_tcp') || '1024-65535',
			game_ports_udp: uci.get('zapret2', 'flowseal', 'game_ports_udp') || '1024-65535',
			ipset_mode: uci.get('zapret2', 'flowseal', 'ipset_mode') || toggles.ipset_mode || 'none',
			youtube_ws: uci.get('zapret2', 'flowseal', 'youtube_ws') || toggles.youtube_ws || 'disabled',
			autohostlist: autoVal === '1' ? '1' : '0',
			active_fake_discord: uci.get('zapret2', 'flowseal', 'active_fake_discord') || (fakesRes && fakesRes.active_discord) || 'ACTIVE_DISCORD_UDP',
			active_fake_game: uci.get('zapret2', 'flowseal', 'active_fake_game') || (fakesRes && fakesRes.active_game) || 'ACTIVE_GAME_UDP',
			custom_profile: (customRes && typeof customRes.content === 'string') ? customRes.content : ''
		};
	},

	getDiff: function() {
		var changedKeys = [];
		var labels = [];
		for (var i = 0; i < ALL_DIFF_KEYS.length; i++) {
			var k = ALL_DIFF_KEYS[i];
			if (k === this.importedKey || String(this.draft[k] == null ? '' : this.draft[k]) !== String(this.baseline[k] == null ? '' : this.baseline[k])) {
				changedKeys.push(k);
				labels.push(diffLabelFor(k));
			}
		}
		return {
			keys: changedKeys,
			labels: labels
		};
	},

	updateStagedBar: function() {
		if (!this.stagedBar)
			return;
		if (this.isReadonly) {
			this.stagedBar.update(0, []);
			return;
		}
		var diff = this.getDiff();
		this.stagedBar.update(diff.keys.length, diff.labels);
	},

	syncUI: function() {
		var r = this.refs;
		if (!r)
			return;

		r.modeExpertBtn.setAttribute('aria-pressed', String(this.draft.mode === 'expert'));
		r.modePresetBtn.setAttribute('aria-pressed', String(this.draft.mode === 'preset'));
		r.summary.textContent = this.draft.mode === 'expert' ? _('Expert Mode') : this.draft.preset;
		var isExpert = this.draft.mode === 'expert';
		r.modePresetBtn.classList.toggle('is-active', !isExpert);
		r.modeExpertBtn.classList.toggle('is-active', isExpert);
		r.presetSectionHint.classList.toggle('z2-hidden', !isExpert);
		r.presetGrid.style.opacity = isExpert ? '0.68' : '1';
		r.expertModeBadge.textContent = isExpert ? _('Active draft') : _('Inactive');
		r.expertModeBadge.className = isExpert ? 'z2-badge accent' : 'z2-badge muted';

		ensureOption(r.gameFilterSelect, this.draft.game_filter);
		r.gamePortsTcpInput.value = this.draft.game_ports_tcp;
		r.gamePortsUdpInput.value = this.draft.game_ports_udp;

		var tcpOn = this.draft.game_filter === 'tcp' || this.draft.game_filter === 'all';
		var udpOn = this.draft.game_filter === 'udp' || this.draft.game_filter === 'all';
		r.gamePortsTcpInput.disabled = this.isReadonly || !tcpOn;
		r.gamePortsUdpInput.disabled = this.isReadonly || !udpOn;
		r.gamePortsTcpField.style.opacity = tcpOn ? '1' : '0.6';
		r.gamePortsUdpField.style.opacity = udpOn ? '1' : '0.6';

		ensureOption(r.ipsetSelect, this.draft.ipset_mode);
		ensureOption(r.youtubeWsSelect, this.draft.youtube_ws);
		r.autohostCheckbox.checked = this.draft.autohostlist === '1';

		populateFakeSelect(r.discordFakeSelect, this.fakesList, this.draft.active_fake_discord);
		populateFakeSelect(r.gameFakeSelect, this.fakesList, this.draft.active_fake_game);

		if (r.customTextarea.value !== this.draft.custom_profile)
			r.customTextarea.value = this.draft.custom_profile;

		this.renderPresetGrid();
		this.updateStagedBar();
	},

	setDraft: function(key, value) {
		if (this.isReadonly || this.isApplying)
			return;
		this.draft[key] = value;
		this.syncUI();
	},

	renderPresetGrid: function() {
		var self = this;
		var r = this.refs;
		if (!r)
			return;

		var query = (this.searchQuery || '').trim().toLowerCase();
		var filter = this.activeFilter || 'all';
		var list = Array.isArray(this.presetsList) ? this.presetsList : [];
		var cards = [];

		for (var i = 0; i < list.length; i++) {
			var p = list[i];
			if (!p || !p.id)
				continue;

			var tags = Array.isArray(p.tags) ? p.tags : [];
			var tagsLower = tags.map(function(t) { return String(t || '').toLowerCase(); });

			if (filter === 'custom') {
				if (p.source !== 'user')
					continue;
			} else if (filter !== 'all') {
				if (tagsLower.indexOf(filter) === -1)
					continue;
			}

			if (query) {
				var hay = [
					p.id,
					p.name || '',
					p.ports_tcp || '',
					p.ports_udp || '',
					tags.join(' ')
				].join(' ').toLowerCase();
				if (hay.indexOf(query) === -1)
					continue;
			}

			var isActive = (p.id === this.baseline.preset && this.baseline.mode === 'preset');
			var isSelected = (p.id === this.draft.preset && this.draft.mode === 'preset');

			var cls = 'z2-preset-card';
			if (isActive)
				cls += ' is-active';
			if (isSelected)
				cls += ' is-selected';

			var badges = [];
			if (isActive)
				badges.push(E('span', { 'class': 'z2-badge ok' }, _('Active')));
			if (isSelected)
				badges.push(E('span', { 'class': 'z2-badge accent' }, _('Selected')));
			if (p.source === 'user')
				badges.push(E('span', { 'class': 'z2-badge info' }, _('Custom')));
			if (this.bestTestId && p.id === this.bestTestId)
				badges.push(E('span', { 'class': 'z2-badge ok' }, _('Test winner')));

			var tagBadges = [];
			var maxTags = Math.min(tags.length, 6);
			for (var t = 0; t < maxTags; t++) {
				var tagName = String(tags[t] || '');
				var tagCls = 'z2-badge ' + (tagName === 'tcp_ts' || tagName === 'experimental' ? 'warn' : 'muted');
				tagBadges.push(E('span', { 'class': tagCls }, tagName));
			}
			if (tags.length > maxTags) {
				tagBadges.push(E('span', { 'class': 'z2-badge muted' }, '+%d'.format(tags.length - maxTags)));
			}

			var selectPreset = (function(presetId) {
				return function() {
					if (self.isReadonly || self.isApplying)
						return;
					self.draft.mode = 'preset';
					self.draft.preset = presetId;
					self.syncUI();
					r.presetsCard.classList.add('z2-hidden');
					r.changePreset.setAttribute('aria-expanded', 'false');
					r.changePreset.focus();
				};
			})(p.id);

			cards.push(E('div', {
				'class': cls,
				'role': 'button',
				'aria-pressed': String(isSelected),
				'tabindex': this.isReadonly ? '-1' : '0',
				'click': selectPreset,
				'keydown': function(fn) {
					return function(ev) {
						if (ev.key === 'Enter' || ev.key === ' ') {
							ev.preventDefault();
							fn();
						}
					};
				}(selectPreset)
			}, [
				E('div', { 'class': 'z2-preset-head' }, [
					E('div', { 'style': 'min-width:0' }, [
						E('div', { 'style': 'word-break:break-word' }, p.name || p.id),
						E('div', { 'class': 'z2-mono z2-muted', 'style': 'font-size:.75rem;font-weight:400' }, p.id)
					]),
					E('div', { 'style': 'display:flex;gap:.25rem;flex-wrap:wrap;justify-content:flex-end' }, badges)
				]),
				E('div', { 'class': 'z2-preset-ports' },
					_('TCP: %s / UDP: %s').format(p.ports_tcp || '—', p.ports_udp || '—')
				),
				tagBadges.length > 0 ? E('div', { 'class': 'z2-preset-tags' }, tagBadges) : E('span')
			]));
		}

		if (cards.length === 0) {
			dom.content(r.presetGrid, E('div', { 'class': 'z2-muted', 'style': 'grid-column:1/-1;padding:.5rem 0' },
				_('No presets match the current filter.')));
			return;
		}

		dom.content(r.presetGrid, cards);
	},

	onDiscard: function() {
		if (this.isApplying)
			return;
		this.importedKey = null;
		this.draft = Object.assign({}, this.baseline);
		this.hideValidationResult();
		this.syncUI();
	},

	onApply: function() {
		var self = this;
		if (this.isReadonly || this.isApplying)
			return;

		var diff = this.getDiff();
		if (diff.keys.length === 0)
			return;

		var submitted = Object.assign({}, this.draft);
		var changes = {};
		diff.keys.forEach(function(k) { changes[k] = submitted[k]; });
		if (changes.preset || submitted.mode === 'expert')
			changes.mode = submitted.mode;
		if (changes.custom_profile != null && !changes.custom_profile.trim()) {
			api.notifyError(_('Custom profile is empty.'));
			return;
		}

		this.isApplying = true;
		this.stagedBar.setBusy(true);
		return api.strategyApply(changes).then(function(res) {
			res = res || {};
			if (res.ok) {
				self.baseline = submitted;
				self.importedKey = null;
				self.updateStagedBar();
				api.notifySuccess(_('Strategy settings saved and applied'));
				return L.resolveDefault(api.presets(), null).then(function(presetsRes) {
					if (presetsRes && Array.isArray(presetsRes.presets))
						self.presetsList = presetsRes.presets;
					self.syncUI();
				});
			}

			var outText = res.output || api.extractError(res);
			if (res.rolled_back) {
				ui.showModal(_('Changes rolled back'), [
					E('div', { 'class': 'z2-modal-body' }, [
						E('div', { 'class': 'z2-inline-result is-err' },
							_('The new configuration failed runtime checks and Zapret2 automatically rolled back to the last working configuration.')),
						E('div', { 'class': 'z2-code-box' }, [
							E('pre', { 'class': 'z2-pre' }, outText)
						])
					]),
					E('div', { 'class': 'right', 'style': 'margin-top:.75rem' }, [
						E('button', { 'type': 'button', 'class': 'btn cbi-button', 'click': ui.hideModal }, _('Close'))
					])
				]);
			} else {
				ui.showModal(res.code === 3 ? _('Recovery could not be verified.') : _('Validation failed'), [
					E('div', { 'class': 'z2-modal-body' }, [
						E('div', { 'class': 'z2-inline-result is-err' },
							_('Changes could not be applied. Check the service status and logs.')),
						E('div', { 'class': 'z2-code-box' }, [
							E('pre', { 'class': 'z2-pre' }, outText)
						])
					]),
					E('div', { 'class': 'right', 'style': 'margin-top:.75rem' }, [
						E('button', { 'type': 'button', 'class': 'btn cbi-button', 'click': ui.hideModal }, _('Close'))
					])
				]);
			}
		}).catch(function(err) {
			api.notifyError(api.extractError(err));
		}).finally(function() {
			self.isApplying = false;
			self.stagedBar.setBusy(false);
		});
	},

	hideValidationResult: function() {
		var r = this.refs;
		if (!r)
			return;
		r.validateResultBox.classList.add('z2-hidden');
		dom.content(r.validateResultBox, []);
	},

	showValidationResult: function(ok, summary, output) {
		var r = this.refs;
		if (!r)
			return;
		r.validateResultBox.className = 'z2-inline-result ' + (ok ? 'is-ok' : 'is-err');
		var children = [
			E('div', { 'style': 'font-weight:600;margin-bottom:.35rem' }, summary)
		];
		if (output) {
			children.push(E('div', { 'class': 'z2-code-box' }, [
				E('pre', { 'class': 'z2-pre' }, output)
			]));
		}
		dom.content(r.validateResultBox, children);
	},

	handleCopyPresetToExpert: function() {
		var self = this;
		if (this.isReadonly || this.isApplying)
			return;

		var presetId = this.draft.preset;
		if (!presetId) {
			api.notifyError(_('No preset selected'));
			return;
		}

		var before = this.draft.custom_profile;
		this.refs.copyPresetBtn.disabled = true;
		return api.customProfileGet(presetId).then(function(res) {
			res = res || {};
			if (!res.ok) {
				api.notifyError(_('Failed to export preset: %s').format(api.extractError(res)));
				return;
			}
			if (self.draft.custom_profile !== before || self.draft.preset !== presetId)
				return;
			self.draft.mode = 'expert';
			self.draft.custom_profile = String(res.content || '');
			self.hideValidationResult();
			self.syncUI();
			api.notifySuccess(_('Preset %s copied to Expert mode draft').format(presetId));
		}, function(err) {
			api.notifyError(_('Failed to export preset: %s').format(api.extractError(err)));
		}).finally(function() {
			self.refs.copyPresetBtn.disabled = self.isReadonly;
		});
	},

	handleValidateCustom: function() {
		var self = this;
		if (this.isReadonly || this.isApplying)
			return;

		var content = this.refs.customTextarea.value;
		this.refs.validateCustomBtn.disabled = true;

		return api.customProfileSet(content, 1).then(function(res) {
			res = res || {};
			if (self.refs.customTextarea.value !== content)
				return;
			var out = res.output || '';
			if (res.ok) {
				self.showValidationResult(true, _('Validation passed'), out || _('nfqws2 --dry-run succeeded with no errors.'));
			} else {
				self.showValidationResult(false, _('Validation failed'), out || api.extractError(res));
			}
		}, function(err) {
			self.showValidationResult(false, _('Validation failed'), api.extractError(err));
		}).finally(function() {
			self.refs.validateCustomBtn.disabled = self.isReadonly;
		});
	},

	handleFakeUpload: function(file) {
		var self = this;
		if (!file || this.isReadonly)
			return;

		if (file.size <= 0) {
			api.notifyError(_('Selected fake file is empty'));
			return;
		}
		if (file.size > 16384) {
			api.notifyError(_('Fake file exceeds the 16384 byte limit'));
			return;
		}
		if (!/^[A-Za-z0-9_.-]+\.bin$/.test(file.name)) {
			api.notifyError(_('Invalid fake filename. Use letters, digits, dots, underscores, or hyphens ending in .bin'));
			return;
		}

		var reader = new FileReader();
		reader.onload = function() {
			var b64;
			try {
				b64 = arrayBufferToBase64(reader.result);
			} catch (e) {
				api.notifyError(_('Failed to encode file data'));
				return;
			}
			api.fakeUpload(file.name, b64).then(function(res) {
				res = res || {};
				if (!res.ok) {
					api.notifyError(_('Failed to upload fake payload: %s').format(api.extractError(res)));
					return;
				}
				return api.fakes().then(function(fakesRes) {
					fakesRes = fakesRes || {};
					self.fakesList = Array.isArray(fakesRes.fakes) ? fakesRes.fakes : [];
					self.syncUI();
					api.notifySuccess(_('Uploaded fake payload: %s').format(res.file || file.name));
				});
			}, function(err) {
				api.notifyError(_('Failed to upload fake payload: %s').format(api.extractError(err)));
			});
		};
		reader.onerror = function() {
			api.notifyError(_('Failed to read selected file'));
		};
		reader.readAsArrayBuffer(file);
	},

	openImportBatModal: function() {
		var self = this;
		if (this.isReadonly)
			return;

		var busy = false;
		var batTextarea = E('textarea', {
			'id': 'z2-batTextarea',
			'class': 'z2-textarea',
			'rows': '8',
			'style': 'min-height:150px',
			'placeholder': _('Paste Flowseal 2.0+ .bat contents here...')
		});
		var fileInput = E('input', {
			'id': 'z2-fileInput',
			'type': 'file',
			'accept': '.bat,.txt',
			'change': function() {
				var file = fileInput.files && fileInput.files[0];
				if (!file)
					return;
				var reader = new FileReader();
				reader.onload = function() {
					batTextarea.value = String(reader.result || '');
					if (!idInput.value.trim())
						idInput.value = slugifyId(file.name);
					if (!nameInput.value.trim())
						nameInput.value = file.name.replace(/\.bat$/i, '');
				};
				reader.onerror = function() {
					api.notifyError(_('Failed to read .bat file'));
				};
				reader.readAsText(file);
				fileInput.value = '';
			}
		});

		var idInput = E('input', {
			'id': 'z2-idInput',
			'type': 'text',
			'class': 'cbi-input-text',
			'placeholder': _('e.g. my_custom_alt')
		});
		var nameInput = E('input', {
			'id': 'z2-nameInput',
			'type': 'text',
			'class': 'cbi-input-text',
			'placeholder': _('e.g. My Custom ALT')
		});

		var previewBox = E('div', { 'class': 'z2-hidden' });
		var previewBtn = E('button', { 'type': 'button', 'class': 'btn cbi-button cbi-button-neutral' }, _('Preview'));
		var savePresetBtn = E('button', { 'type': 'button', 'class': 'btn cbi-button cbi-button-apply' }, _('Save as Preset'));
		var saveCustomBtn = E('button', { 'type': 'button', 'class': 'btn cbi-button cbi-button-action' }, _('Save to Expert Mode'));
		var closeBtn = E('button', { 'type': 'button', 'class': 'btn cbi-button', 'click': ui.hideModal }, _('Close'));

		function setModalBusy(state) {
			busy = !!state;
			previewBtn.disabled = busy;
			savePresetBtn.disabled = busy;
			saveCustomBtn.disabled = busy;
		}

		function showModalError(msg) {
			previewBox.className = 'z2-inline-result is-err';
			dom.content(previewBox, E('div', {}, msg));
		}

		previewBtn.addEventListener('click', function() {
			if (busy)
				return;
			var content = batTextarea.value;
			if (!content.trim()) {
				showModalError(_('Paste .bat content or choose a file first.'));
				return;
			}
			setModalBusy(true);
			api.importBat(content, 'json', idInput.value.trim(), nameInput.value.trim()).then(function(res) {
				res = res || {};
				if (res.ok === false || !res.id) {
					showModalError(_('Preview failed: %s').format(api.extractError(res)));
					return;
				}
				if (!idInput.value.trim())
					idInput.value = res.id;
				if (!nameInput.value.trim() && res.name)
					nameInput.value = res.name;

				var profiles = Array.isArray(res.profiles) ? res.profiles : [];
				var tags = Array.isArray(res.tags) ? res.tags : [];
				var badges = [];
				for (var i = 0; i < tags.length; i++)
					badges.push(E('span', { 'class': 'z2-badge ' + (tags[i] === 'tcp_ts' ? 'warn' : 'muted') }, String(tags[i])));
				if (res.supports_youtube_ws)
					badges.push(E('span', { 'class': 'z2-badge info' }, 'YouTube WS'));
				if (res.tcp_ts_required)
					badges.push(E('span', { 'class': 'z2-badge warn' }, _('Requires TCP timestamps')));

				previewBox.className = 'z2-inline-result is-ok z2-stack';
				dom.content(previewBox, [
					E('div', { 'class': 'z2-kv-grid' }, [
						E('div', { 'class': 'z2-kv-item' }, [
							E('span', { 'class': 'z2-muted' }, _('Preset Name')),
							E('span', { 'style': 'font-weight:600' }, res.name || res.id)
						]),
						E('div', { 'class': 'z2-kv-item' }, [
							E('span', { 'class': 'z2-muted' }, _('Preset ID')),
							E('span', { 'class': 'z2-mono' }, res.id)
						]),
						E('div', { 'class': 'z2-kv-item' }, [
							E('span', { 'class': 'z2-muted' }, _('Profiles')),
							E('span', {}, String(profiles.length))
						]),
						E('div', { 'class': 'z2-kv-item' }, [
							E('span', { 'class': 'z2-muted' }, _('TCP Ports')),
							E('span', { 'class': 'z2-mono' }, res.ports_tcp || '—')
						]),
						E('div', { 'class': 'z2-kv-item' }, [
							E('span', { 'class': 'z2-muted' }, _('UDP Ports')),
							E('span', { 'class': 'z2-mono' }, res.ports_udp || '—')
						])
					]),
					profiles.length > 0 ? E('div', { 'class': 'z2-muted', 'style': 'font-size:.8rem' },
						_('Profile names: %s').format(profiles.join(', '))) : E('span'),
					badges.length > 0 ? E('div', { 'class': 'z2-preset-tags' }, badges) : E('span')
				]);
			}, function(err) {
				showModalError(_('Preview failed: %s').format(api.extractError(err)));
			}).finally(function() {
				setModalBusy(false);
			});
		});

		savePresetBtn.addEventListener('click', function() {
			if (busy)
				return;
			var content = batTextarea.value;
			var id = idInput.value.trim();
			var name = nameInput.value.trim();
			if (!content.trim()) {
				showModalError(_('Paste .bat content or choose a file first.'));
				return;
			}
			if (!id) {
				showModalError(_('Preset ID is required to save as a preset.'));
				return;
			}
			if (!/^[A-Za-z0-9_-]+$/.test(id)) {
				showModalError(_('Preset ID may only contain letters, digits, underscores, and hyphens.'));
				return;
			}
			setModalBusy(true);
			api.importBat(content, 'save_preset', id, name).then(function(res) {
				res = res || {};
				if (!res.ok) {
					showModalError(_('Failed to save preset: %s').format(api.extractError(res)));
					return;
				}
				return api.presets().then(function(presetsRes) {
					presetsRes = presetsRes || {};
					self.presetsList = Array.isArray(presetsRes.presets) ? presetsRes.presets : [];
					self.draft.mode = 'preset';
					self.draft.preset = id;
					self.importedKey = 'preset';
					self.syncUI();
					ui.hideModal();
					api.notifySuccess(_('Preset %s saved. Click Save & Apply to activate it.').format(id));
				});
			}, function(err) {
				showModalError(_('Failed to save preset: %s').format(api.extractError(err)));
			}).finally(function() {
				setModalBusy(false);
			});
		});

		saveCustomBtn.addEventListener('click', function() {
			if (busy)
				return;
			var content = batTextarea.value;
			if (!content.trim()) {
				showModalError(_('Paste .bat content or choose a file first.'));
				return;
			}
			if (self.draft.custom_profile !== self.baseline.custom_profile && !window.confirm(_('Replace the current Expert draft?')))
				return;
			setModalBusy(true);
			api.importBat(content, 'save_custom', idInput.value.trim(), nameInput.value.trim()).then(function(res) {
				res = res || {};
				if (!res.ok) {
					showModalError(_('Failed to save to Expert mode: %s').format(api.extractError(res)));
					return;
				}
				return api.customProfileGet('').then(function(cpRes) {
					cpRes = cpRes || {};
					var loaded = typeof cpRes.content === 'string' ? cpRes.content : '';
					if (!cpRes.ok || !loaded) {
						showModalError(api.extractError(cpRes));
						return;
					}
					self.importedKey = 'custom_profile';
					self.draft.custom_profile = loaded;
					self.draft.mode = 'expert';
					self.hideValidationResult();
					self.syncUI();
					ui.hideModal();
					api.notifySuccess(_('Imported to custom profile. Click Save & Apply to activate Expert mode.'));
				});
			}, function(err) {
				showModalError(_('Failed to save to Expert mode: %s').format(api.extractError(err)));
			}).finally(function() {
				setModalBusy(false);
			});
		});

		ui.showModal(_('Import Flowseal .bat Strategy'), [
			E('div', { 'class': 'z2-modal-body' }, [
				E('div', { 'class': 'z2-field' }, [
					E('label', { 'for': 'z2-fileInput', 'class': 'z2-field-label' }, _('Load from file (.bat or .txt)')),
					fileInput
				]),
				E('div', { 'class': 'z2-field' }, [
					E('label', { 'for': 'z2-batTextarea', 'class': 'z2-field-label' }, _('Strategy .bat contents')),
					batTextarea
				]),
				E('div', { 'class': 'z2-toggle-grid' }, [
					E('div', { 'class': 'z2-field' }, [
						E('label', { 'for': 'z2-idInput', 'class': 'z2-field-label' }, _('Preset ID')),
						idInput,
						E('div', { 'class': 'z2-field-hint' }, _('Letters, digits, underscores, and hyphens (required for Save as Preset)'))
					]),
					E('div', { 'class': 'z2-field' }, [
						E('label', { 'for': 'z2-nameInput', 'class': 'z2-field-label' }, _('Preset Name')),
						nameInput,
						E('div', { 'class': 'z2-field-hint' }, _('Optional display name'))
					])
				]),
				previewBox
			]),
			E('div', { 'class': 'z2-btn-row', 'style': 'justify-content:space-between;margin-top:.75rem' }, [
				previewBtn,
				E('div', { 'class': 'z2-btn-row' }, [savePresetBtn, saveCustomBtn, closeBtn])
			])
		]);
	},

	render: function(data) {
		var self = this;
		api.loadCss();

		this.isReadonly = !L.hasViewPermission();
		this.isApplying = false;
		this.searchQuery = '';
		this.activeFilter = 'all';

		var status = (data && data[0]) || {};
		var presetsRes = (data && data[1]) || {};
		var fakesRes = (data && data[2]) || {};
		var customRes = (data && data[4]) || {};
		var testSt = (data && data[5]) || {};
		this.bestTestId = (testSt && testSt.best_strategy) || '';

		this.presetsList = Array.isArray(presetsRes.presets) ? presetsRes.presets : [];
		this.fakesList = Array.isArray(fakesRes.fakes) ? fakesRes.fakes : [];

		this.baseline = this.readInitialState(status, presetsRes, fakesRes, customRes);
		this.draft = Object.assign({}, this.baseline);

		this.stagedBar = api.createStagedBar({
			onApply: function() { return self.onApply(); },
			onDiscard: function() { self.onDiscard(); }
		});

		var versions = status.versions || {};
		var bundleVersion = versions.presets || 'builtin';

		var modePresetBtn = E('button', {
			'type': 'button',
			'class': 'z2-pill',
			'disabled': this.isReadonly ? 'disabled' : null,
			'click': function() { self.setDraft('mode', 'preset'); }
		}, _('Preset'));

		var modeExpertBtn = E('button', {
			'type': 'button',
			'class': 'z2-pill',
			'disabled': this.isReadonly ? 'disabled' : null,
			'click': function() { self.setDraft('mode', 'expert'); }
		}, _('Expert'));

		var importBatBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-action',
			'disabled': this.isReadonly ? 'disabled' : null,
			'click': function() { self.openImportBatModal(); }
		}, _('Import .bat'));

		var updatePresetsBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-neutral',
			'disabled': this.isReadonly ? 'disabled' : null,
			'click': function() {
				updatePresetsBtn.disabled = true;
				api.updateCheck('').then(function(res) {
					res = res || {};
					if (res.configured === false) {
						api.notifyWarning(_('Configure presets repository in Settings → Updates first.'));
						return;
					}
					if (res.ok && res.presets_update_available) {
						var curV = (res.current && res.current.presets) || bundleVersion;
						var remV = (res.remote && res.remote.presets) || '—';
						ui.showModal(_('Update Presets'), [
							E('p', {}, _('Update presets from %s to %s?').format(curV, remV)),
							E('div', { 'class': 'z2-btn-row', 'style': 'justify-content:flex-end;margin-top:.75rem' }, [
								E('button', { 'type': 'button', 'class': 'btn cbi-button', 'click': ui.hideModal }, _('Cancel')),
								E('button', {
									'type': 'button',
									'class': 'btn cbi-button cbi-button-apply',
									'click': function() {
										ui.hideModal();
										api.updatePresets('').then(function(up) {
											up = up || {};
											if (!up.ok) {
												api.notifyError(api.updateMessage(up));
												return;
											}
											api.notifySuccess(api.updateMessage(up));
											if (up.version)
												bundleBadge.textContent = _('Presets: %s').format(up.version);
											return L.resolveDefault(api.presets(), null).then(function(pr) {
												if (pr && Array.isArray(pr.presets))
													self.presetsList = pr.presets;
												self.syncUI();
											});
										}, function(err) {
											api.notifyError(api.extractError(err));
										});
									}
								}, _('Update'))
							])
						]);
						return;
					}
					if (res.ok)
						api.notifySuccess(_('Presets are up to date.'));
					else
						api.notifyError(api.extractError(res));
				}, function(err) {
					api.notifyError(api.extractError(err));
				}).finally(function() {
					updatePresetsBtn.disabled = self.isReadonly;
				});
			}
		}, _('Update Presets'));

		var bundleBadge = E('span', { 'class': 'z2-badge info' }, _('Presets: %s').format(bundleVersion));
		var headerCard = E('div', { 'class': 'z2-card' }, [
			E('div', { 'class': 'z2-card-head', 'style': 'margin-bottom:0' }, [
				E('div', {}, [
					E('div', { 'style': 'display:flex;align-items:center;gap:.5rem;flex-wrap:wrap' }, [
						E('h2', { 'class': 'z2-card-title' }, _('Strategies')),
						bundleBadge
					]),
					E('p', { 'class': 'z2-card-sub' }, _('Choose a Flowseal preset, adjust runtime toggles, or edit a custom nfqws2 profile.'))
				]),
				E('div', { 'class': 'z2-btn-row' }, [
					E('div', { 'class': 'z2-filter-pills z2-strategy-modes' }, [modePresetBtn, modeExpertBtn]),
					updatePresetsBtn,
					importBatBtn
				])
			])
		]);

		var searchInput = E('input', {
			'type': 'search', 'aria-label': _('Search presets by name, ID, tag, or port...'),
			'class': 'cbi-input-text',
			'placeholder': _('Search presets by name, ID, tag, or port...'),
			'input': function() {
				self.searchQuery = searchInput.value;
				self.renderPresetGrid();
			}
		});

		var filterDefs = [
			{ id: 'all', label: _('All') },
			{ id: 'tcp_ts', label: 'tcp_ts' },
			{ id: 'badseq', label: 'badseq' },
			{ id: 'quic_upgrade', label: 'quic_upgrade' },
			{ id: 'custom', label: _('Custom') }
		];
		var pillButtons = [];
		for (var i = 0; i < filterDefs.length; i++) {
			(function(fd) {
				var btn = E('button', {
					'type': 'button',
					'class': 'z2-pill' + (fd.id === 'all' ? ' is-active' : ''),
					'click': function() {
						self.activeFilter = fd.id;
						for (var j = 0; j < pillButtons.length; j++)
							pillButtons[j].classList.toggle('is-active', pillButtons[j]._filterId === fd.id);
						self.renderPresetGrid();
					}
				}, fd.label);
				btn._filterId = fd.id;
				pillButtons.push(btn);
			})(filterDefs[i]);
		}

		var presetSectionHint = E('div', { 'class': 'z2-inline-result z2-hidden' },
			_('Expert Mode is active. Selecting a preset below switches the draft back to Preset Mode.'));
		var presetGrid = E('div', { 'class': 'z2-preset-grid' });

		var summary = E('strong', { 'class': 'z2-mono' });
		var changePreset = E('button', {
			'type': 'button', 'class': 'btn cbi-button',
			'aria-expanded': 'false', 'aria-controls': 'z2-library',
			'click': function() {
				var open = !presetsCard.classList.toggle('z2-hidden');
				changePreset.setAttribute('aria-expanded', String(open));
				if (open)
					searchInput.focus();
			}
		}, _('Change preset'));
		var presetsCard = E('div', { 'class': 'z2-card z2-stack z2-hidden', 'id': 'z2-library' }, [
			E('div', { 'class': 'z2-card-head', 'style': 'margin-bottom:0' }, [
				E('div', {}, [
					E('h3', { 'class': 'z2-card-title' }, _('Preset Library')),
					E('p', { 'class': 'z2-card-sub' }, _('Click a preset card to select it, then click Save & Apply.'))
				])
			]),
			presetSectionHint,
			E('div', { 'class': 'z2-search-row' }, [
				searchInput,
				E('div', { 'class': 'z2-filter-pills' }, pillButtons)
			]),
			presetGrid
		]);

		var gameFilterSelect = E('select', {
			'id': 'z2-gameFilterSelect',
			'class': 'cbi-input-select',
			'disabled': this.isReadonly ? 'disabled' : null,
			'change': function() { self.setDraft('game_filter', gameFilterSelect.value); }
		}, [
			E('option', { 'value': 'disabled' }, _('Disabled')),
			E('option', { 'value': 'tcp' }, _('TCP')),
			E('option', { 'value': 'udp' }, _('UDP')),
			E('option', { 'value': 'all' }, _('TCP + UDP'))
		]);

		var gamePortsTcpInput = E('input', {
			'id': 'z2-gamePortsTcpInput',
			'type': 'text',
			'class': 'cbi-input-text z2-mono',
			'placeholder': '1024-65535',
			'disabled': this.isReadonly ? 'disabled' : null,
			'input': function() {
				self.draft.game_ports_tcp = gamePortsTcpInput.value;
				self.updateStagedBar();
			}
		});
		var gamePortsTcpField = E('div', { 'class': 'z2-field' }, [
			E('label', { 'for': 'z2-gamePortsTcpInput', 'class': 'z2-field-label' }, _('Game TCP Ports')),
			gamePortsTcpInput,
			E('div', { 'class': 'z2-field-hint' }, _('Used when Game Filter is TCP or TCP + UDP'))
		]);

		var gamePortsUdpInput = E('input', {
			'id': 'z2-gamePortsUdpInput',
			'type': 'text',
			'class': 'cbi-input-text z2-mono',
			'placeholder': '1024-65535',
			'disabled': this.isReadonly ? 'disabled' : null,
			'input': function() {
				self.draft.game_ports_udp = gamePortsUdpInput.value;
				self.updateStagedBar();
			}
		});
		var gamePortsUdpField = E('div', { 'class': 'z2-field' }, [
			E('label', { 'for': 'z2-gamePortsUdpInput', 'class': 'z2-field-label' }, _('Game UDP Ports')),
			gamePortsUdpInput,
			E('div', { 'class': 'z2-field-hint' }, _('Used when Game Filter is UDP or TCP + UDP'))
		]);

		var ipsetSelect = E('select', {
			'id': 'z2-ipsetSelect',
			'class': 'cbi-input-select',
			'disabled': this.isReadonly ? 'disabled' : null,
			'change': function() { self.setDraft('ipset_mode', ipsetSelect.value); }
		}, [
			E('option', { 'value': 'none' }, _('None')),
			E('option', { 'value': 'loaded' }, _('Loaded')),
			E('option', { 'value': 'any' }, _('Any'))
		]);

		var youtubeWsSelect = E('select', {
			'id': 'z2-youtubeWsSelect',
			'class': 'cbi-input-select',
			'disabled': this.isReadonly ? 'disabled' : null,
			'change': function() { self.setDraft('youtube_ws', youtubeWsSelect.value); }
		}, [
			E('option', { 'value': 'disabled' }, _('Disabled')),
			E('option', { 'value': 'ws-disorder' }, 'ws-disorder'),
			E('option', { 'value': 'ws-disorder2' }, 'ws-disorder2'),
			E('option', { 'value': 'ws-fake' }, 'ws-fake')
		]);

		var autohostCheckbox = E('input', {
			'type': 'checkbox',
			'disabled': this.isReadonly ? 'disabled' : null,
			'change': function() { self.setDraft('autohostlist', autohostCheckbox.checked ? '1' : '0'); }
		});

		var discordFakeSelect = E('select', {
			'id': 'z2-discordFakeSelect',
			'class': 'cbi-input-select',
			'disabled': this.isReadonly ? 'disabled' : null,
			'change': function() { self.setDraft('active_fake_discord', discordFakeSelect.value); }
		});

		var gameFakeSelect = E('select', {
			'id': 'z2-gameFakeSelect',
			'class': 'cbi-input-select',
			'disabled': this.isReadonly ? 'disabled' : null,
			'change': function() { self.setDraft('active_fake_game', gameFakeSelect.value); }
		});

		var fakeFileInput = E('input', {
			'type': 'file',
			'accept': '.bin',
			'class': 'z2-hidden',
			'change': function() {
				var file = fakeFileInput.files && fakeFileInput.files[0];
				fakeFileInput.value = '';
				if (file)
					self.handleFakeUpload(file);
			}
		});

		var uploadFakeBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-neutral',
			'disabled': this.isReadonly ? 'disabled' : null,
			'click': function() { fakeFileInput.click(); }
		}, _('Upload custom .bin fake'));

		var togglesCard = E('div', { 'class': 'z2-card' }, [
			E('div', { 'class': 'z2-card-head' }, [
				E('div', {}, [
					E('h3', { 'class': 'z2-card-title' }, _('Flowseal 2.0+ Toggles')),
					E('p', { 'class': 'z2-card-sub' }, _('Filters, YouTube WS mode, auto-hostlist, and UDP fake payloads'))
				]),
				E('div', { 'class': 'z2-btn-row' }, [fakeFileInput, uploadFakeBtn])
			]),
			E('div', { 'class': 'z2-toggle-grid' }, [
				E('div', { 'class': 'z2-field' }, [
					E('label', { 'for': 'z2-gameFilterSelect', 'class': 'z2-field-label' }, _('Game Filter')),
					gameFilterSelect
				]),
				gamePortsTcpField,
				gamePortsUdpField,
				E('div', { 'class': 'z2-field' }, [
					E('label', { 'for': 'z2-ipsetSelect', 'class': 'z2-field-label' }, _('IPSet Filter')),
					ipsetSelect
				]),
				E('div', { 'class': 'z2-field' }, [
					E('label', { 'for': 'z2-youtubeWsSelect', 'class': 'z2-field-label' }, _('YouTube WS')),
					youtubeWsSelect
				]),
				E('div', { 'class': 'z2-field' }, [
					E('label', { 'class': 'z2-field-label' }, _('Auto-hostlist')),
					E('label', { 'class': 'z2-check-row' }, [
						autohostCheckbox,
						E('span', {}, _('Enable automatic hostlist discovery'))
					])
				]),
				E('div', { 'class': 'z2-field' }, [
					E('label', { 'for': 'z2-discordFakeSelect', 'class': 'z2-field-label' }, _('Discord UDP Fake')),
					discordFakeSelect
				]),
				E('div', { 'class': 'z2-field' }, [
					E('label', { 'for': 'z2-gameFakeSelect', 'class': 'z2-field-label' }, _('Game UDP Fake')),
					gameFakeSelect
				])
			])
		]);

		var expertModeBadge = E('span', { 'class': 'z2-badge muted' }, _('Inactive'));
		var customTextarea = E('textarea', {
			'aria-label': _('Custom Profile'),
			'class': 'z2-textarea',
			'rows': '16',
			'disabled': this.isReadonly ? 'disabled' : null,
			'placeholder': _('Paste or export nfqws2 arguments here (placeholders like {{LIST_GENERAL}}, {{FAKES_DIR}}, {{LUA_DIR}} are supported)...'),
			'input': function() {
				self.draft.custom_profile = customTextarea.value;
				self.hideValidationResult();
				self.updateStagedBar();
			}
		});

		var copyPresetBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-neutral',
			'disabled': this.isReadonly ? 'disabled' : null,
			'click': function() { self.handleCopyPresetToExpert(); }
		}, _('Copy current preset to Expert'));

		var validateCustomBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-action',
			'disabled': this.isReadonly ? 'disabled' : null,
			'click': function() { self.handleValidateCustom(); }
		}, _('Validate (--dry-run)'));

		var validateResultBox = E('div', { 'class': 'z2-inline-result z2-hidden' });

		var expertCard = E('div', { 'class': 'z2-card z2-stack' }, [
			E('div', { 'class': 'z2-card-head', 'style': 'margin-bottom:0' }, [
				E('div', {}, [
					E('div', { 'style': 'display:flex;align-items:center;gap:.5rem;flex-wrap:wrap' }, [
						E('h3', { 'class': 'z2-card-title' }, _('Expert Mode')),
						expertModeBadge
					]),
					E('p', { 'class': 'z2-card-sub' }, _('Edit the raw custom.profile passed to nfqws2 when Expert Mode is selected.'))
				]),
				E('div', { 'class': 'z2-btn-row' }, [copyPresetBtn, validateCustomBtn])
			]),
			customTextarea,
			validateResultBox
		]);

		this.refs = {
			summary: summary,
			changePreset: changePreset,
			presetsCard: presetsCard,
			modePresetBtn: modePresetBtn,
			modeExpertBtn: modeExpertBtn,
			presetSectionHint: presetSectionHint,
			presetGrid: presetGrid,
			gameFilterSelect: gameFilterSelect,
			gamePortsTcpInput: gamePortsTcpInput,
			gamePortsTcpField: gamePortsTcpField,
			gamePortsUdpInput: gamePortsUdpInput,
			gamePortsUdpField: gamePortsUdpField,
			ipsetSelect: ipsetSelect,
			youtubeWsSelect: youtubeWsSelect,
			autohostCheckbox: autohostCheckbox,
			discordFakeSelect: discordFakeSelect,
			gameFakeSelect: gameFakeSelect,
			expertModeBadge: expertModeBadge,
			customTextarea: customTextarea,
			copyPresetBtn: copyPresetBtn,
			validateCustomBtn: validateCustomBtn,
			validateResultBox: validateResultBox
		};

		this.syncUI();

		return E('div', { 'class': 'z2-wrap z2-stack' }, [
			this.stagedBar.el,
			headerCard,
			E('div', { 'class': 'z2-card z2-btn-row' }, [summary, changePreset]),
			togglesCard,
			presetsCard,
			expertCard
		]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
