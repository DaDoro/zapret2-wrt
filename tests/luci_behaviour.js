// Offline LuCI harness. Exercise the unmodified page handlers with delayed RPC.
'use strict';
const fs = require('node:fs');
const assert = require('node:assert/strict');
const path = 'luci-app-zapret2-wrt/htdocs/luci-static/resources/';
const source = name => fs.readFileSync(path + name + '.js', 'utf8');
const tick = () => new Promise(resolve => setImmediate(resolve));
const mock = {};
const view = { extend: v => v };
const rpc = { declare: def => (...args) => Promise.resolve(mock[def.method]?.(...args) ?? {}) };
const ui = { addNotification() {}, showModal(title, items) { ui.modal = items; }, hideModal() {} };
const L = { hasViewPermission: () => true, resolveDefault: (p, fallback) => p.catch(() => fallback) };
const uci = { get: (pkg, section, key) => uci[key], load: async () => {}, unload() {} };
global.window = { addEventListener() {} };
global.document = { getElementById: () => true };
String.prototype.format = function(...args) { return this.replace(/%[ds]/g, () => args.shift()); };
const dom = { content(el, items) { el.children = [items].flat().filter(Boolean); } };
function E(tag, attrs, content) {
	const el = {
		tag, ...attrs, style: {},
		classList: { toggle() {}, add() {}, remove() {} },
		setAttribute(key, value) { this[key] = value; },
		appendChild(item) { this.children.push(item); },
		addEventListener(event, fn) { this[event] = fn; },
		get options() { return this.children; },
		focus() { document.focus = this; }
	};
	dom.content(el, content);
	return el;
}
function find(el, match) {
	if (typeof el !== 'object') return;
	if (match(el)) return el;
	for (const item of el.children) {
		const result = find(item, match);
		if (result) return result;
	}
}
const txt = (el, text) => find(el, x => x.children[0] === text);
const editor = el => find(el, x => x.tag === 'textarea');
const api = new Function('baseclass', 'rpc', 'ui', '_', 'E', source('zapret2/api'))(view, rpc, ui, k => k, E);
const page = name => new Function('view', 'api', 'ui', 'L', 'E', 'dom', '_', 'uci',
	source('view/zapret2/' + name))(view, api, ui, L, E, dom, k => k, uci);

async function lists() {
	const model = page('lists');
	mock.list_show = () => Promise.reject(new Error('timeout'));
	for (const res of [(await model.load())[1], {}, { ok: true, name: 'wrong', scope: 'user', content: '' }]) {
		const el = model.render([{}, res]);
		assert(!editor(el));
		assert(txt(el, 'Retry'));
	}
	mock.list_show = (name, scope) => ({ name, scope, ok: true, revision: 'r1', truncated: false, content: '' });
	const el = model.render(await model.load());
	let saved;
	mock.list_update = (name, action, entries, revision) => {
		assert.deepEqual([name, action, entries, revision], ['general', 'replace', 'old.example', 'r1']);
		return new Promise(resolve => { saved = resolve; });
	};
	editor(el).value = 'old.example';
	editor(el).input();
	txt(el, 'Save list').click();
	txt(el, 'Google / YouTube ').click();
	await tick();
	editor(el).value = 'other.example';
	editor(el).input();
	saved({ok:true, lines:1, revision:'r2'});
	await tick();
	assert.equal(editor(el).value, 'other.example');
	txt(el, 'General ').click();
	await tick();
	txt(el, 'Google / YouTube ').click();
	await tick();
	assert.equal(editor(el).value, 'other.example');

	// If another edit restores the initial text during Save & Apply, keep
	// it as an unsaved draft against the version returned by the first write.
	let google = { content: '', revision: 'r1' };
	mock.list_show = (name, scope) => ({ name, scope, ok: true, truncated: false, ...google });
	mock.list_update = (name, action, entries, revision, id, n, sum, apply) => {
		assert.deepEqual([name, entries, revision, apply], ['google', 'other.example', 'r1', 1]);
		return new Promise(resolve => { saved = resolve; });
	};
	txt(el, 'Save & Apply').click();
	txt(el, 'General ').click();
	await tick();
	txt(el, 'Google / YouTube ').click();
	await tick();
	editor(el).value = '';
	editor(el).input();
	google = { content: 'other.example\n', revision: 'r2' };
	saved({ok:true, revision:'r2'});
	await tick();
	assert.equal(editor(el).value, '');
	editor(el).value = 'after.example';
	editor(el).input();
	let second;
	mock.list_update = (name, action, entries, revision) => {
		second = [name, action, entries, revision];
		return {ok: true, revision: 'r3'};
	};
	txt(el, 'Save list').click();
	await tick();
	assert.deepEqual(second, ['google', 'replace', 'after.example', 'r2']);
}

async function strategies() {
	const model = page('strategies');
	const el = model.render([{}, { presets: [{ id:'first' }, { id:'second' }] }]);
	const change = txt(el, 'Change preset');
	change.click();
	assert.equal(document.focus.type, 'search');
	find(el, x => x.role === 'button').keydown({key:' ', preventDefault() {}});
	assert.equal(document.focus, change);
	assert(find(el, x => x.role === 'button' && x['aria-pressed'] === 'true'));
	let applied;
	mock.strategy_apply = (...args) => {
		assert.equal(args[10], 'draft A');
		return new Promise(resolve => { applied = resolve; });
	};
	model.draft.mode = 'expert';
	model.draft.custom_profile = 'draft A';
	const done = model.onApply();
	editor(el).value = 'draft B';
	editor(el).input();
	applied({ok:true});
	await done;
	assert.equal(model.baseline.custom_profile, 'draft A');
	assert.deepEqual(model.getDiff().keys, ['custom_profile']);
}

async function settings() {
	const model = page('settings');
	uci.flowoffload = 'hardware';
	const el = model.render(await model.load());
	assert(!txt(el, 'Export Backup (.tar.gz)'));
	mock.rollback = () => { uci.flowoffload = 'none'; return {ok:true}; };
	txt(el, 'Restore previous configuration').click();
	txt({children:ui.modal}, 'Confirm Rollback').click();
	await tick();
	assert.equal(find(el, x => x.id === 'z2-flowoffloadSelect').value, 'none');
}

async function transport() {
	let b64 = '';
	mock.upload = (id, offset, part) => {
		assert.equal(offset, b64.length);
		assert(part.length <= 16384);
		b64 += part;
		return {ok:true, upload:'temp', offset:b64.length};
	};
	let writes = 0;
	const payload = 'some.example\n'.repeat(6000);
	mock.list_update = (name, action, data, revision, id, n, checksum) => {
		assert.equal(data, '');
		assert.equal(id, 'temp');
		assert.equal(Buffer.from(b64, 'base64').toString(), payload);
		assert.equal(n, Buffer.byteLength(payload));
		assert.match(checksum, /^\d+$/);
		writes++;
	};
	await api.listUpdate('general', 'replace', payload, 'hash');
	mock.upload = () => ({ok:true, upload:'temp', offset:1});
	await assert.rejects(api.listUpdate('general', 'replace', payload, 'hash'));
	assert.equal(writes, 1);
	let restores = 0;
	mock.backup_restore = () => { restores++; };
	await assert.rejects(api.backupRestore(Buffer.alloc(262145).toString('base64')));
	mock.upload = () => Promise.reject(new Error('timeout'));
	await assert.rejects(api.backupRestore(Buffer.alloc(262144).toString('base64')), /timeout/);
	assert.equal(restores, 0);
}
(async () => { await lists(); await strategies(); await settings(); await transport(); })()
	.catch(err => { console.error(err); process.exitCode = 1; });
