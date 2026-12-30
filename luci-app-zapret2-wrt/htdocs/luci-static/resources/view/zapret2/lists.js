'use strict';
'require view';
'require ui';
'require dom';
'require zapret2.api as api';

return view.extend({
	handleSaveApply: null,
	handleSave: null,
	handleReset: null,

	load: function() {
		return Promise.all([
			L.resolveDefault(api.listStats(), { lists: [] }),
			L.resolveDefault(api.listShow('general', 'user'), {}),
			L.resolveDefault(api.devices(), { devices: [], excluded_ips: [], excluded_macs: [] })
		]);
	},

	render: function(data) {
		api.loadCss();

		var isReadonly = !L.hasViewPermission();
		var initialStats = data && data[0] ? data[0] : { lists: [] };
		var initialListRes = data && data[1] ? data[1] : {};
		var initialDevices = data && data[2] ? data[2] : { devices: [], excluded_ips: [], excluded_macs: [] };

		var listsMeta = [
			{ name: 'general', label: _('General'), mode: 'domain' },
			{ name: 'google', label: _('Google / YouTube'), mode: 'domain' },
			{ name: 'exclude', label: _('Exclude domains'), mode: 'domain' },
			{ name: 'ipset-all', label: _('IP Set (all)'), mode: 'ip' },
			{ name: 'ipset-exclude', label: _('IP Set (exclude)'), mode: 'ip' },
			{ name: 'autohostlist', label: _('Auto Hostlist'), mode: 'domain' }
		];

		var scopes = [
			{ id: 'user', label: _('User (editable)') },
			{ id: 'system', label: _('System (read-only)') },
			{ id: 'runtime', label: _('Runtime (read-only)') }
		];

		function buildStatsMap(res) {
			var map = Object.create(null);
			var arr = res && Array.isArray(res.lists) ? res.lists : [];
			for (var i = 0; i < arr.length; i++) {
				var item = arr[i];
				if (item && item.name)
					map[item.name] = item;
			}
			return map;
		}

		function findListMeta(name) {
			for (var i = 0; i < listsMeta.length; i++) {
				if (listsMeta[i].name === name)
					return listsMeta[i];
			}
			return listsMeta[0];
		}

		function isIpList(name) {
			var st = statsMap[name];
			if (st && st.mode)
				return st.mode === 'ip';
			return findListMeta(name).mode === 'ip';
		}

		var statsMap = buildStatsMap(initialStats);
		var activeList = 'general';
		var activeScope = 'user';
		var currentListRes = initialListRes || {};
		var listReqId = 0;
		var drafts = Object.create(null);
		var pending = Object.create(null);
		window.addEventListener('beforeunload', function(ev) {
			if (Object.keys(drafts).length) {
				ev.preventDefault();
				ev.returnValue = '';
			}
		});
		var devicesState = initialDevices || {};

		/* ---------- 1. Check Domain Card ---------- */
		var checkInput = E('input', {
			'type': 'text',
			'class': 'cbi-input-text',
			'placeholder': _('rr3---sn.googlevideo.com or https://...'),
			'aria-label': _('Domain or URL to check')
		});

		var checkBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-action'
		}, _('Check'));

		var checkResultBox = E('div', { 'class': 'z2-stack' });

		function renderCheckResult(res) {
			res = res || {};
			if (res.ok === false || res.error) {
				dom.content(checkResultBox, E('div', { 'class': 'z2-inline-result is-err' }, [
					E('strong', {}, _('Check failed: ')),
					String(api.extractError(res))
				]));
				return;
			}

			var normalized = res.normalized || res.input || '—';
			var excluded = !!res.excluded;
			var matchedLists = Array.isArray(res.lists) ? res.lists : [];
			var matchedProfiles = Array.isArray(res.profiles) ? res.profiles : [];

			var statusBadge;
			if (excluded) {
				statusBadge = E('span', { 'class': 'z2-badge warn' },
					_('Excluded (%s)').format(res.exclude_match || '—'));
			} else if (matchedLists.length > 0 || matchedProfiles.length > 0) {
				statusBadge = E('span', { 'class': 'z2-badge ok' }, _('Active'));
			} else {
				statusBadge = E('span', { 'class': 'z2-badge muted' }, _('Not matched'));
			}

			var children = [
				E('div', { 'class': 'z2-inline-result' }, [
					E('div', { 'class': 'z2-toolbar' }, [
						E('span', { 'class': 'z2-muted' }, _('Normalized:')),
						E('strong', { 'class': 'z2-mono' }, normalized),
						statusBadge
					])
				])
			];

			if (matchedLists.length > 0) {
				var listRows = matchedLists.map(function(item) {
					item = item || {};
					return E('tr', {}, [
						E('td', { 'class': 'z2-mono' }, item.name || '—'),
						E('td', { 'class': 'z2-mono' }, item.matched || '—'),
						E('td', {}, item.source || '—')
					]);
				});
				children.push(E('div', { 'class': 'z2-stack' }, [
					E('div', { 'class': 'z2-field-label' }, _('Matched Lists')),
					E('div', { 'class': 'z2-table-wrap' }, [
						E('table', { 'class': 'z2-table' }, [
							E('thead', {}, [
								E('tr', {}, [
									E('th', {}, _('List')),
									E('th', {}, _('Matched Entry')),
									E('th', {}, _('Source'))
								])
							]),
							E('tbody', {}, listRows)
						])
					])
				]));
			}

			if (matchedProfiles.length > 0) {
				var profRows = matchedProfiles.map(function(p) {
					p = p || {};
					return E('tr', {}, [
						E('td', { 'class': 'z2-mono' }, p.name || '—'),
						E('td', {}, p.proto || '—'),
						E('td', { 'class': 'z2-mono' }, p.ports || '—'),
						E('td', { 'class': 'z2-mono' }, p.match || '—')
					]);
				});
				children.push(E('div', { 'class': 'z2-stack' }, [
					E('div', { 'class': 'z2-field-label' }, _('Matched Strategy Profiles')),
					E('div', { 'class': 'z2-table-wrap' }, [
						E('table', { 'class': 'z2-table' }, [
							E('thead', {}, [
								E('tr', {}, [
									E('th', {}, _('Profile')),
									E('th', {}, _('Protocol')),
									E('th', {}, _('Ports')),
									E('th', {}, _('Matched Entry'))
								])
							]),
							E('tbody', {}, profRows)
						])
					])
				]));
			}

			if (!excluded && matchedLists.length === 0 && matchedProfiles.length === 0) {
				children.push(E('div', { 'class': 'z2-muted' },
					_('This domain did not match any active list or strategy profile.')));
			}

			dom.content(checkResultBox, children);
		}

		function doCheckDomain() {
			var val = (checkInput.value || '').trim();
			if (!val) {
				api.notifyWarning(_('Enter a domain name or URL to check.'));
				checkInput.focus();
				return;
			}
			checkBtn.disabled = true;
			checkBtn.textContent = _('Checking...');
			dom.content(checkResultBox, E('div', { 'class': 'z2-muted' }, _('Checking domain...')));

			api.checkDomain(val).then(function(res) {
				renderCheckResult(res);
			}, function(err) {
				dom.content(checkResultBox, E('div', { 'class': 'z2-inline-result is-err' }, [
					E('strong', {}, _('Check failed: ')),
					String(err && err.message ? err.message : err)
				]));
			}).finally(function() {
				checkBtn.disabled = false;
				checkBtn.textContent = _('Check');
			});
		}

		checkBtn.addEventListener('click', doCheckDomain);
		checkInput.addEventListener('keydown', function(ev) {
			if (ev.key === 'Enter') {
				ev.preventDefault();
				doCheckDomain();
			}
		});

		var checkCard = E('div', { 'class': 'z2-card' }, [
			E('div', { 'class': 'z2-card-head' }, [
				E('div', {}, [
					E('h3', { 'class': 'z2-card-title' }, _('Check Domain')),
					E('p', { 'class': 'z2-card-sub' },
						_('Normalize a domain or URL and test whether it is excluded or matched by active lists and strategy profiles.'))
				])
			]),
			E('div', { 'class': 'z2-stack' }, [
				E('div', { 'class': 'z2-search-row' }, [checkInput, checkBtn]),
				checkResultBox
			])
		]);

		/* ---------- 2. Domain & IP Lists Card ---------- */
		var listTabsBar = E('div', { 'class': 'z2-subtabs', 'role': 'tablist' });
		var scopePillsBar = E('div', { 'class': 'z2-filter-pills' });
		var listMetaLabel = E('span', { 'class': 'z2-muted z2-mono' });
		var listEditorBox = E('div', { 'class': 'z2-stack' });
		var listTabButtons = Object.create(null);
		var listTabBadges = Object.create(null);
		var scopeButtons = Object.create(null);

		function updateListStatsBadges() {
			for (var i = 0; i < listsMeta.length; i++) {
				var name = listsMeta[i].name;
				var st = statsMap[name] || {};
				var uCount = st.user != null ? Number(st.user) : 0;
				var rCount = st.runtime != null ? Number(st.runtime) : 0;
				var sCount = st.system != null ? Number(st.system) : 0;
				var badge = listTabBadges[name];
				var btn = listTabButtons[name];
				if (badge)
					badge.textContent = String(uCount) + ' / ' + String(rCount);
				if (btn)
					btn.title = _('System: %d · User: %d · Runtime: %d').format(sCount, uCount, rCount);
			}
		}

		function updateActiveTabStyles() {
			for (var i = 0; i < listsMeta.length; i++) {
				var name = listsMeta[i].name;
				var btn = listTabButtons[name];
				if (btn) {
					btn.classList.toggle('is-active', name === activeList);
					btn.setAttribute('aria-selected', String(name === activeList));
				}
			}
			for (var j = 0; j < scopes.length; j++) {
				var sid = scopes[j].id;
				var sbtn = scopeButtons[sid];
				if (sbtn)
					sbtn.classList.toggle('is-active', sid === activeScope);
			}
		}

		function refreshListStats() {
			return L.resolveDefault(api.listStats(), null).then(function(res) {
				if (res && Array.isArray(res.lists)) {
					statsMap = buildStatsMap(res);
					updateListStatsBadges();
				}
			});
		}

		function loadActiveList() {
			var reqId = ++listReqId;
			var name = activeList;
			var scope = activeScope;
			updateActiveTabStyles();
			listMetaLabel.textContent = _('Loading...');
			dom.content(listEditorBox, E('div', { 'class': 'z2-muted' }, _('Loading list content...')));

			return api.listShow(name, scope).then(function(res) {
				if (reqId !== listReqId)
					return;
				currentListRes = res || {};
				renderListEditor(currentListRes);
			}, function(err) {
				if (reqId !== listReqId)
					return;
				renderListEditor({ error: err && err.message || String(err) });
			});
		}

		function renderListEditor(res) {
			res = res || {};
			var name = activeList;
			var generation = listReqId;
			if (res.ok !== true || res.error || typeof res.content !== 'string' ||
			    res.name !== name || res.scope !== activeScope || typeof res.truncated !== 'boolean' ||
			    (activeScope === 'user' && !res.revision)) {
				listMetaLabel.textContent = '—';
				dom.content(listEditorBox, E('div', { 'class': 'z2-inline-result is-err' }, [
					E('strong', {}, _('Failed to load list: ')),
					String(api.extractError(res)) + ' ',
					E('button', { 'type': 'button', 'class': 'btn cbi-button', 'click': loadActiveList }, _('Retry'))
				]));
				return;
			}

			function bindDraft(field, initial) {
				var draft = drafts[name];
				field.value = draft ? draft.value : initial;
				field.addEventListener('input', function() {
					// While saving, even a return to the initial text is a new edit.
					if (field.value === initial && !pending[name])
						delete drafts[name];
					else
						drafts[name] = { value: field.value, revision: draft ? draft.revision : res.revision };
				});
			}

			function saved(sent) {
				if (drafts[name] === sent)
					delete drafts[name];
				refreshListStats();
				if (name === activeList && activeScope === 'user')
					return loadActiveList();
			}

			var linesCount = res.lines != null ? Number(res.lines) : 0;
			var bytesCount = res.bytes != null ? Number(res.bytes) : 0;
			var truncated = !!res.truncated;
			var content = typeof res.content === 'string' ? res.content : '';
			var isIp = isIpList(activeList);

			listMetaLabel.textContent = truncated
				? _('%d lines / %s (truncated)').format(linesCount, api.formatBytes(bytesCount))
				: _('%d lines / %s').format(linesCount, api.formatBytes(bytesCount));

			/* Case A: Editable user scope and NOT truncated */
			if (activeScope === 'user' && !truncated) {
				var textarea = E('textarea', {
					'class': 'z2-textarea',
					'rows': '12',
					'spellcheck': 'false',
					'placeholder': isIp
						? _('One IPv4/IPv6 address or CIDR per line...')
						: _('One domain per line (prefix with ^ for exact match)...')
				});
				textarea.setAttribute('aria-label', findListMeta(name).label);
				bindDraft(textarea, content);
				textarea.disabled = isReadonly;

				var cleanBtn = E('button', {
					'type': 'button',
					'class': 'btn cbi-button',
					'disabled': isReadonly ? 'disabled' : null
				}, _('Clean URLs'));

				var saveBtn = E('button', {
					'type': 'button',
					'class': 'btn cbi-button cbi-button-save',
					'disabled': isReadonly ? 'disabled' : null
				}, _('Save list'));

				var saveApplyBtn = E('button', {
					'type': 'button',
					'class': 'btn cbi-button cbi-button-apply',
					'disabled': isReadonly ? 'disabled' : null
				}, _('Save & Apply'));

				var editorStatus = E('div', { 'class': 'z2-hidden' });

				function setEditorBusy(busy) {
					var dis = busy || isReadonly;
					cleanBtn.disabled = dis;
					saveBtn.disabled = dis;
					saveApplyBtn.disabled = dis;

				}

				function showEditorResult(kind, text) {
					editorStatus.className = 'z2-inline-result ' + (kind === 'ok' ? 'is-ok' : 'is-err');
					editorStatus.textContent = text;
				}

				cleanBtn.addEventListener('click', function() {
					var cleaned = api.cleanDomainLines(textarea.value, isIp);
					textarea.value = cleaned.text;
					textarea.dispatchEvent(new Event('input'));
					api.notifySuccess(_('Cleaned: %d kept, %d removed').format(cleaned.count, cleaned.removed));
				});

				function performSave(andApply) {
					if (pending[name] || generation !== listReqId || isReadonly)
						return;
					var sent = drafts[name];
					var revision = sent ? sent.revision : res.revision;
					var raw = textarea.value;
					pending[name] = true;
					setEditorBusy(true);
					if (andApply)
						saveApplyBtn.textContent = _('Applying...');
					else
						saveBtn.textContent = _('Saving...');
					api.listUpdate(name, 'replace', raw, revision, andApply).then(function(upd) {
						if (!upd || !upd.ok) {
							if (upd && upd.rolled_back)
								throw new Error(_('Changes rolled back'));
							throw new Error(api.extractError(upd));
						}
						if (drafts[name] !== sent && drafts[name] && upd.revision)
							drafts[name].revision = upd.revision;
						api.notifySuccess(andApply ? _('List saved and applied.') :
							_('Saved %s (%d lines).').format(name, Number(upd.lines) || 0));
						return saved(sent);
					}).catch(function(err) {
						var msg = _('Failed to save list: %s').format(api.extractError(err));
						showEditorResult('err', msg);
						api.notifyError(msg);
					}).finally(function() {
						delete pending[name];
						saveBtn.textContent = _('Save list');
						saveApplyBtn.textContent = _('Save & Apply');
						setEditorBusy(false);
					});
				}

				saveBtn.addEventListener('click', function() { performSave(false); });
				saveApplyBtn.addEventListener('click', function() { performSave(true); });

				var reloadBtn = E('button', {
					'type': 'button', 'class': 'btn cbi-button',
					'click': function() {
						if (pending[name] || (drafts[name] && !window.confirm(_('Discard this draft and reload the list?'))))
							return;
						delete drafts[name];
						loadActiveList();
					}
				}, _('Reload'));

				dom.content(listEditorBox, [
					textarea,
					E('div', { 'class': 'z2-btn-row' }, [cleanBtn, saveBtn, saveApplyBtn, reloadBtn]),
					editorStatus
				]);
				return;
			}

			/* Case B: Truncated preview or read-only scope (system / runtime) */
			var allLines = content ? content.replace(/\r/g, '').split('\n') : [];
			var previewChildren = [];

			if (truncated) {
				previewChildren.push(E('div', { 'class': 'z2-alert is-warn' }, [
					E('div', { 'class': 'z2-alert-body' }, [
						E('strong', {}, _('Preview truncated: ')),
						_('This file exceeds the 128 KiB preview limit. Only the first portion is displayed.')
					])
				]));
			}

			var filterInput = E('input', {
				'type': 'search',
				'class': 'cbi-input-text',
				'placeholder': _('Filter displayed lines...'),
				'aria-label': _('Filter displayed lines')
			});
			var filterCount = E('span', { 'class': 'z2-muted z2-mono' });
			var preEl = E('pre', { 'class': 'z2-pre' });

			function applyPreviewFilter() {
				var q = (filterInput.value || '').trim().toLowerCase();
				var matched;
				if (!q) {
					matched = allLines;
				} else {
					matched = [];
					for (var i = 0; i < allLines.length; i++) {
						if (allLines[i].toLowerCase().indexOf(q) !== -1)
							matched.push(allLines[i]);
					}
				}
				filterCount.textContent = _('%d / %d shown').format(matched.length, allLines.length);
				preEl.textContent = matched.length > 0 ? matched.join('\n') : _('(no matching lines)');
			}

			filterInput.addEventListener('input', applyPreviewFilter);
			applyPreviewFilter();

			previewChildren.push(E('div', { 'class': 'z2-search-row' }, [filterInput, filterCount]));
			previewChildren.push(E('div', { 'class': 'z2-code-box' }, [preEl]));

			/* Compact add/remove controls for truncated editable user list */
			if (activeScope === 'user' && truncated) {
				var batchTa = E('textarea', {
					'class': 'z2-textarea',
					'rows': '4',
					'spellcheck': 'false',
					'style': 'min-height:96px',
					'placeholder': isIp
						? _('Enter IPv4/IPv6 addresses or CIDRs to add or remove (one per line)...')
						: _('Enter domains to add or remove (one per line)...')
				});
				batchTa.setAttribute('aria-label', _('Quick Edit (large user list)'));
				bindDraft(batchTa, '');
				batchTa.disabled = isReadonly;

				var addBtn = E('button', {
					'type': 'button',
					'class': 'btn cbi-button cbi-button-add',
					'disabled': isReadonly ? 'disabled' : null
				}, _('Add entries'));

				var rmBtn = E('button', {
					'type': 'button',
					'class': 'btn cbi-button cbi-button-remove',
					'disabled': isReadonly ? 'disabled' : null
				}, _('Remove entries'));

				function doBatchUpdate(action) {
					var raw = (batchTa.value || '').trim();
					if (!raw) {
						api.notifyWarning(_('Enter at least one entry first.'));
						batchTa.focus();
						return;
					}
					var targetList = name;
					var sent = drafts[name];
					addBtn.disabled = true;
					rmBtn.disabled = true;
					batchTa.disabled = true;

					api.listUpdate(targetList, action, raw).then(function(upd) {
						upd = upd || {};
						if (!upd.ok) {
							api.notifyError(_('Update failed: %s').format(api.extractError(upd)));
							return null;
						}
						var n = upd.count != null ? Number(upd.count) : (upd.lines != null ? Number(upd.lines) : 0);
						batchTa.value = '';
						if (action === 'add')
							api.notifySuccess(_('Added %d entries to %s.').format(n, targetList));
						else
							api.notifySuccess(_('Removed %d entries from %s.').format(n, targetList));
						return saved(sent);
					}, function(err) {
						api.notifyError(_('Update failed: %s').format(err && err.message ? err.message : String(err)));
					}).finally(function() {
						if (activeList === targetList && activeScope === 'user') {
							addBtn.disabled = isReadonly;
							rmBtn.disabled = isReadonly;
							batchTa.disabled = isReadonly;
						}
					});
				}

				addBtn.addEventListener('click', function() { doBatchUpdate('add'); });
				rmBtn.addEventListener('click', function() { doBatchUpdate('remove'); });

				previewChildren.push(E('div', { 'class': 'z2-stack' }, [
					E('div', { 'class': 'z2-field-label' }, _('Quick Edit (large user list)')),
					batchTa,
					E('div', { 'class': 'z2-btn-row' }, [addBtn, rmBtn])
				]));
			}

			dom.content(listEditorBox, previewChildren);
		}

		listsMeta.forEach(function(meta) {
			var badge = E('span', { 'class': 'z2-badge muted' }, '0 / 0');
			var btn = E('button', {
				'type': 'button',
				'class': 'z2-subtab',
				'role': 'tab',
				'click': function() {
					if (activeList === meta.name)
						return;
					activeList = meta.name;
					loadActiveList();
				}
			}, [
				meta.label + ' ',
				badge
			]);
			listTabButtons[meta.name] = btn;
			listTabBadges[meta.name] = badge;
			listTabsBar.appendChild(btn);
		});

		scopes.forEach(function(sc) {
			var btn = E('button', {
				'type': 'button',
				'class': 'z2-pill',
				'click': function() {
					if (activeScope === sc.id)
						return;
					activeScope = sc.id;
					loadActiveList();
				}
			}, sc.label);
			scopeButtons[sc.id] = btn;
			scopePillsBar.appendChild(btn);
		});

		updateListStatsBadges();
		updateActiveTabStyles();
		renderListEditor(currentListRes);

		var listsCard = E('div', { 'class': 'z2-card' }, [
			E('div', { 'class': 'z2-card-head' }, [
				E('div', {}, [
					E('h3', { 'class': 'z2-card-title' }, _('Domain & IP Lists')),
					E('p', { 'class': 'z2-card-sub' },
						_('Edit user override lists or inspect bundled system and merged runtime lists.'))
				])
			]),
			E('div', { 'class': 'z2-stack' }, [
				listTabsBar,
				E('div', { 'class': 'z2-toolbar' }, [
					scopePillsBar,
					E('div', { 'class': 'z2-toolbar-spacer' }),
					listMetaLabel
				]),
				listEditorBox
			])
		]);

		/* ---------- 3. LAN Device Exclusions Card ---------- */
		var refreshDevBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button'
		}, _('Refresh devices'));

		var manualDevInput = E('input', {
			'type': 'text',
			'class': 'cbi-input-text',
			'placeholder': _('IPv4, CIDR, or MAC (e.g. 192.168.1.50 or aa:bb:cc:dd:ee:ff)'),
			'aria-label': _('IPv4, CIDR, or MAC address to exclude'),
			'disabled': isReadonly ? 'disabled' : null
		});

		var manualDevBtn = E('button', {
			'type': 'button',
			'class': 'btn cbi-button cbi-button-action',
			'disabled': isReadonly ? 'disabled' : null
		}, _('Exclude'));

		var chipsContainer = E('div', { 'class': 'z2-chip-list' });
		var devicesTableWrap = E('div', { 'class': 'z2-table-wrap' });

		function reloadDevices() {
			refreshDevBtn.disabled = true;
			refreshDevBtn.textContent = _('Refreshing...');
			return L.resolveDefault(api.devices(), null).then(function(res) {
				if (res) {
					devicesState = res;
					renderDevices();
				}
			}).finally(function() {
				refreshDevBtn.disabled = false;
				refreshDevBtn.textContent = _('Refresh devices');
			});
		}

		function notifyDeviceState(res) {
			if (res.state === 'deferred')
				api.notifyWarning(_('Saved for the next service start.'));
			else if (res.state === 'applied')
				api.notifySuccess(_('Rules updated for new connections. Existing connections may keep their previous behavior.'));
			else
				api.notifyWarning(_('Rule changes have not been verified.'));
		}

		function doDeviceAction(action, target, btnEl) {
			if (isReadonly || !target)
				return;
			if (btnEl)
				btnEl.disabled = true;
			api.deviceAction(action, target).then(function(res) {
				res = res || {};
				if (!res.ok) {
					api.notifyError(_('Device update failed: %s').format(api.extractError(res)));
					return null;
				}
				notifyDeviceState(res);
				return reloadDevices();
			}, function(err) {
				api.notifyError(_('Device update failed: %s').format(err && err.message ? err.message : String(err)));
			}).finally(function() {
				if (btnEl)
					btnEl.disabled = isReadonly;
			});
		}

		function renderDevices() {
			var state = devicesState || {};
			var exIps = Array.isArray(state.excluded_ips) ? state.excluded_ips : [];
			var exMacs = Array.isArray(state.excluded_macs) ? state.excluded_macs : [];
			var devs = Array.isArray(state.devices) ? state.devices : [];

			/* Chips */
			var chips = [];
			exIps.forEach(function(ip) {
				if (!ip) return;
				var rmBtn = E('button', {
					'type': 'button',
					'class': 'z2-chip-rm',
					'title': _('Include %s').format(ip),
					'aria-label': _('Include %s').format(ip),
					'disabled': isReadonly ? 'disabled' : null,
					'click': function(ev) { doDeviceAction('include', ip, ev.currentTarget); }
				}, '×');
				chips.push(E('span', { 'class': 'z2-chip' }, [
					E('span', { 'class': 'z2-muted' }, _('IP:')),
					E('span', { 'class': 'z2-mono' }, ip),
					rmBtn
				]));
			});
			exMacs.forEach(function(mac) {
				if (!mac) return;
				var rmBtn = E('button', {
					'type': 'button',
					'class': 'z2-chip-rm',
					'title': _('Include %s').format(mac),
					'aria-label': _('Include %s').format(mac),
					'disabled': isReadonly ? 'disabled' : null,
					'click': function(ev) { doDeviceAction('include', mac, ev.currentTarget); }
				}, '×');
				chips.push(E('span', { 'class': 'z2-chip' }, [
					E('span', { 'class': 'z2-muted' }, _('MAC:')),
					E('span', { 'class': 'z2-mono' }, mac),
					rmBtn
				]));
			});

			if (chips.length > 0)
				dom.content(chipsContainer, chips);
			else
				dom.content(chipsContainer, E('span', { 'class': 'z2-muted' }, _('No devices are currently excluded.')));

			/* Table */
			var rows;
			if (devs.length === 0) {
				rows = [
					E('tr', {}, [
						E('td', { 'colspan': '6', 'class': 'z2-muted' }, _('No LAN devices discovered.'))
					])
				];
			} else {
				rows = devs.map(function(dev) {
					dev = dev || {};
					var ip = dev.ip || '';
					var mac = dev.mac || '';
					var isEx = !!(dev.excluded || dev.excluded_by_ip || dev.excluded_by_mac);

					var statusBadge = isEx
						? E('span', { 'class': 'z2-badge warn' }, _('Excluded'))
						: E('span', { 'class': 'z2-badge ok' }, _('Active'));

					var actionBtns = [];
					if (ip) {
						if (dev.ip_rule && dev.ip_rule.indexOf('/') !== -1) {
							actionBtns.push(E('span', { 'class': 'z2-muted' }, _('Excluded by subnet %s').format(dev.ip_rule)));
						} else if (dev.excluded_by_ip) {
							actionBtns.push(E('button', {
								'type': 'button',
								'class': 'btn cbi-button',
								'disabled': isReadonly ? 'disabled' : null,
								'click': function(ev) { doDeviceAction('include', ip, ev.currentTarget); }
							}, _('Include IP')));
						} else {
							actionBtns.push(E('button', {
								'type': 'button',
								'class': 'btn cbi-button',
								'disabled': isReadonly ? 'disabled' : null,
								'click': function(ev) { doDeviceAction('exclude', ip, ev.currentTarget); }
							}, _('Exclude IP')));
						}
					}
					if (mac) {
						if (dev.excluded_by_mac) {
							actionBtns.push(E('button', {
								'type': 'button',
								'class': 'btn cbi-button',
								'disabled': isReadonly ? 'disabled' : null,
								'click': function(ev) { doDeviceAction('include', mac, ev.currentTarget); }
							}, _('Include MAC')));
						} else {
							actionBtns.push(E('button', {
								'type': 'button',
								'class': 'btn cbi-button',
								'disabled': isReadonly ? 'disabled' : null,
								'click': function(ev) { doDeviceAction('exclude', mac, ev.currentTarget); }
							}, _('Exclude MAC')));
						}
					}
					if (isEx && !dev.excluded_by_ip && !dev.excluded_by_mac) {
						actionBtns.push(E('span', { 'class': 'z2-muted' }, _('Excluded by rule')));
					}

					return E('tr', {}, [
						E('td', {}, dev.hostname || '—'),
						E('td', { 'class': 'z2-mono' }, ip || '—'),
						E('td', { 'class': 'z2-mono' }, mac || '—'),
						E('td', {}, dev.state || '—'),
						E('td', {}, statusBadge),
						E('td', {}, E('div', { 'class': 'z2-btn-row' }, actionBtns))
					]);
				});
			}

			dom.content(devicesTableWrap, E('table', { 'class': 'z2-table' }, [
				E('thead', {}, [
					E('tr', {}, [
						E('th', {}, _('Hostname')),
						E('th', {}, _('IP Address')),
						E('th', {}, _('MAC Address')),
						E('th', {}, _('State')),
						E('th', {}, _('Status')),
						E('th', {}, _('Actions'))
					])
				]),
				E('tbody', {}, rows)
			]));
		}

		function doManualExclude() {
			var target = (manualDevInput.value || '').trim();
			if (!target) {
				api.notifyWarning(_('Enter an IPv4 address, CIDR, or MAC address.'));
				manualDevInput.focus();
				return;
			}
			manualDevBtn.disabled = true;
			api.deviceAction('exclude', target).then(function(res) {
				res = res || {};
				if (!res.ok) {
					api.notifyError(_('Exclude failed: %s').format(api.extractError(res)));
					return null;
				}
				manualDevInput.value = '';
				notifyDeviceState(res);
				return reloadDevices();
			}, function(err) {
				api.notifyError(_('Exclude failed: %s').format(err && err.message ? err.message : String(err)));
			}).finally(function() {
				manualDevBtn.disabled = isReadonly;
			});
		}

		refreshDevBtn.addEventListener('click', reloadDevices);
		manualDevBtn.addEventListener('click', doManualExclude);
		manualDevInput.addEventListener('keydown', function(ev) {
			if (ev.key === 'Enter') {
				ev.preventDefault();
				doManualExclude();
			}
		});

		renderDevices();

		var devicesCard = E('div', { 'class': 'z2-card' }, [
			E('div', { 'class': 'z2-card-head' }, [
				E('div', {}, [
					E('h3', { 'class': 'z2-card-title' }, _('LAN Device Exclusions')),
					E('p', { 'class': 'z2-card-sub' },
						_('Bypass zapret2 for specific LAN devices by IPv4, CIDR, or MAC address.'))
				]),
				E('div', { 'class': 'z2-btn-row' }, [refreshDevBtn])
			]),
			E('div', { 'class': 'z2-stack' }, [
				E('div', { 'class': 'z2-search-row' }, [manualDevInput, manualDevBtn]),
				E('div', { 'class': 'z2-stack' }, [
					E('div', { 'class': 'z2-field-label' }, _('Active Exclusions')),
					chipsContainer
				]),
				devicesTableWrap
			])
		]);

		return E('div', { 'class': 'z2-wrap z2-stack' }, [
			E('h2', { 'class': 'cbi-section-title' }, _('Lists & Devices')),
			checkCard,
			listsCard,
			devicesCard
		]);
	}
});
