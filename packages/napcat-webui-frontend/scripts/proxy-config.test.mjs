import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import vm from 'node:vm';
import ts from 'typescript';
const compile = (source) => ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true } }).outputText;
const helperSource = await readFile(new URL('../src/utils/proxy-config.ts', import.meta.url), 'utf8');
const helperModule = { exports: {} };
vm.runInNewContext(compile(helperSource), { module: helperModule, exports: helperModule.exports, URL });
const helpers = helperModule.exports;
const pageSource = await readFile(new URL('../src/pages/dashboard/config/proxy.tsx', import.meta.url), 'utf8');
const defaults = () => ({ github: { mode: 'direct', url: '' }, docker: { mode: 'direct', url: '' } });
const deferred = () => { let resolve, reject; const promise = new Promise((a, b) => { resolve = a; reject = b; }); return { promise, resolve, reject }; };
function pageHarness () {
  let cursor = 0; const hooks = []; let effects = []; let tree; const cleanup = [];
  const savedCalls = []; const testedCalls = []; const pending = []; const notices = [];
  const react = {
    useState (initial) { const i = cursor++; if (!(i in hooks)) hooks[i] = initial; return [hooks[i], value => { hooks[i] = typeof value === 'function' ? value(hooks[i]) : value; }]; },
    useRef (initial) { const i = cursor++; if (!(i in hooks)) hooks[i] = { current: initial }; return hooks[i]; },
    useEffect (fn, deps) { const i = cursor++; if (!hooks[i]) { hooks[i] = deps; effects.push(() => { const result = fn(); if (result) cleanup.push(result); }); } },
  };
  const manager = {
    getProxyConfig: async () => defaults(),
    setProxyConfig: async value => { savedCalls.push(value); return value; },
    testProxyConfig: value => { testedCalls.push(value); const task = deferred(); pending.push(task); return task.promise; },
  };
  const jsx = (type, props) => ({ type, props: props ?? {} });
  const mocks = {
    react, 'react/jsx-runtime': { jsx, jsxs: jsx, Fragment: 'Fragment' },
    'react-hot-toast': { __esModule: true, default: { success: message => notices.push(message) } },
    '@/controllers/console_manager': { __esModule: true, default: manager }, '@/utils/proxy-config': helpers,
  };
  const module = { exports: {} };
  vm.runInNewContext(compile(pageSource), { module, exports: module.exports, require: id => mocks[id] ?? new Proxy({}, { get: (_, key) => String(key) }), URL });
  const render = () => { cursor = 0; tree = module.exports.default(); const current = effects; effects = []; current.forEach(fn => fn()); return tree; };
  const nodes = () => { const result = []; const walk = value => { if (!value || typeof value !== 'object') return; if (Array.isArray(value)) { value.forEach(walk); return; } if (value.type) { result.push(value); walk(value.props.children); } }; walk(tree); return result; };
  const text = value => { if (value == null || typeof value === 'boolean') return ''; if (typeof value !== 'object') return String(value); return Array.isArray(value) ? value.map(text).join('') : text(value.props?.children); };
  const button = label => nodes().find(node => node.type === 'Button' && text(node.props.children) === label);
  const section = label => nodes().find(node => node.props['aria-label'] === label);
  const pressMode = (label, mode) => { const group = section(label); const buttons = group.props.children[1].props.children; buttons.find(node => text(node.props.children) === mode).props.onPress(); render(); };
  const flush = async () => { await new Promise(resolve => setImmediate(resolve)); render(); };
  render();
  return { render, nodes, text: () => text(tree), button, pressMode, pending, savedCalls, testedCalls, flush, unmount: () => cleanup.forEach(fn => fn()) };
}

test('proxy modes normalize builtin/direct and preserve custom input', () => {
  assert.equal(helpers.BUILTIN_PROXY_URL, 'https://hub.002230.xyz:50000/');
  assert.equal(helpers.proxyModeValue({ mode: 'custom', url: 'https://x/' }, 'builtin').url, helpers.BUILTIN_PROXY_URL);
  assert.equal(helpers.proxyModeValue({ mode: 'builtin', url: helpers.BUILTIN_PROXY_URL }, 'direct').url, '');
  assert.equal(helpers.proxyModeValue({ mode: 'custom', url: 'https://x/a/' }, 'custom').url, 'https://x/a/');
});
test('GitHub allows URL prefixes but Docker rejects registry paths and credentials', () => {
  assert.equal(helpers.validateProxyConfig(defaults()), '');
  assert.equal(helpers.validateProxyConfig({ ...defaults(), github: { mode: 'custom', url: 'https://proxy.test/prefix/' } }), '');
  for (const url of ['https://registry.test/path', 'https://u:p@registry.test', 'ftp://registry.test', 'https://registry.test?q=x', 'invalid']) assert.ok(helpers.validateProxyConfig({ ...defaults(), docker: { mode: 'custom', url } }));
  assert.equal(helpers.validateProxyConfig({ ...defaults(), docker: { mode: 'custom', url: 'http://registry.test:5000/' } }), '');
});
test('page loads direct mode and provides concise deployment/risk notices', async () => {
  const h = pageHarness(); await h.flush();
  assert.ok(h.text().includes('网页 Docker 更新仍需宿主更新器'));
  h.pressMode('GitHub 代理设置', '使用内置代理');
  assert.ok(h.text().includes(helpers.BUILTIN_PROXY_URL));
  assert.ok(h.text().includes('自定义 HTTP 代理没有传输加密'));
  assert.ok(h.text().includes('不向代理发送账号 Token'));
  await h.button('保存配置').props.onSubmit?.();
  const form = h.nodes().find(node => node.type === 'form'); form.props.onSubmit({ preventDefault () {} }); await h.flush();
  assert.equal(h.savedCalls[0].github.url, helpers.BUILTIN_PROXY_URL);
  assert.equal(h.savedCalls[0].docker.mode, 'direct');
  assert.equal(h.button('保存配置').props.isDisabled, true);
});
test('testing sends complete draft and discards stale response after edits', async () => {
  const h = pageHarness(); await h.flush();
  h.button('测试连接').props.onPress(); h.render();
  assert.equal(h.testedCalls.length, 1); assert.ok(h.testedCalls[0].github); assert.ok(h.testedCalls[0].docker);
  h.pressMode('GitHub 代理设置', '使用内置代理');
  h.pending[0].resolve({ github: { ok: true, message: 'STALE' }, docker: { ok: true, message: 'STALE' } }); await h.flush();
  assert.ok(!h.text().includes('STALE'));
  h.button('测试连接').props.onPress(); h.render();
  h.pending[1].resolve({ github: { ok: true, message: 'Github OK' }, docker: { ok: false, message: 'Docker unavailable' } }); await h.flush();
  assert.ok(h.text().includes('Github OK')); assert.ok(h.text().includes('Docker unavailable'));
  h.button('放弃修改').props.onPress(); h.render(); assert.ok(!h.text().includes('Github OK'));
  assert.equal(h.button('保存配置').props.isDisabled, true);
});
test('proxy controller and navigation use agreed endpoints', async () => {
  const source = await readFile(new URL('../src/controllers/console_manager.ts', import.meta.url), 'utf8');
  const navigation = await readFile(new URL('../src/pages/dashboard/config/index.tsx', import.meta.url), 'utf8');
  assert.match(source, /getProxyConfig/); assert.match(source, /setProxyConfig/); assert.match(source, /testProxyConfig/);
  assert.match(source, /'\/Console\/proxy\/test', config/);
  assert.match(navigation, /key: 'proxy', title: '代理设置'/); assert.match(navigation, /proxy: <ProxySettings/);
});
