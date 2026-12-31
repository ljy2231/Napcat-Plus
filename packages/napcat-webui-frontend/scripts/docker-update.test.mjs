import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import ts from 'typescript';
import React from 'react';

const compile = source => ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ES2022, jsx: ts.JsxEmit.React } }).outputText;
const load = source => import(`data:text/javascript;base64,${Buffer.from(source).toString('base64')}`);
const util = await load(compile(await readFile(new URL('../src/utils/docker-update.ts', import.meta.url), 'utf8')));
const idle = { enabled: true, phase: 'idle', generation: 2 };

test('parses known phases and refuses invalid states', () => {
  for (const phase of ['idle', 'pulling', 'applying', 'rolling_back', 'succeeded', 'failed', 'blocked', 'rate_limited']) assert.equal(util.parseDockerUpdateStatus({ enabled: true, phase }).phase, phase);
  assert.equal(util.parseDockerUpdateStatus({ enabled: false, phase: 'disabled' }).enabled, false);
  for (const value of [null, {}, { enabled: true, phase: 'disabled' }, { enabled: false, phase: 'idle' }, { enabled: true, phase: 'other' }]) assert.equal(util.parseDockerUpdateStatus(value), undefined);
  assert.equal(util.parseDockerUpdateStatus({ ...idle, generation: -1 }).generation, undefined);
});

test('rate limit retains Unix seconds and does not unlock without host confirmation', () => {
  const limited = util.parseDockerUpdateStatus({ enabled: true, phase: 'rate_limited', retryAt: 1700000060.5 });
  assert.equal(limited.retryAt, 1700000060.5);
  assert.equal(util.canStartDockerUpdate(limited, false, false), false);
  assert.match(util.dockerUpdatePhaseLabel(limited.phase), /等待/);
  for (const retryAt of [-1, Infinity, NaN, '1700000060']) assert.equal(util.parseDockerUpdateStatus({ ...limited, retryAt }).retryAt, undefined);
});

test('only enabled, non-running, unblocked and confirmed status may start', () => {
  assert.equal(util.canStartDockerUpdate(idle, false, false), true);
  assert.equal(util.canStartDockerUpdate(idle, true, false), false);
  assert.equal(util.canStartDockerUpdate(idle, false, true), false);
  for (const phase of ['pulling', 'applying', 'rolling_back', 'blocked', 'rate_limited']) assert.equal(util.canStartDockerUpdate({ ...idle, phase }, false, false), false);
  assert.equal(util.canStartDockerUpdate(undefined, false, false), false);
  assert.equal(util.isAcceptedDockerUpdate({ accepted: true }), true);
  for (const result of [null, {}, { accepted: false }, { accepted: 'true' }]) assert.equal(util.isAcceptedDockerUpdate(result), false);
});

// Exercise event handlers with a tiny deterministic hook harness; no network is used.
const artifact = { version: '0.6.4', digest: `sha256:${'a'.repeat(64)}` };
const state = { slots: [], index: 0, calls: 0, sources: [], previews: 0, preview: artifact, failPreview: false, pendingPreview: null, result: { data: idle, loading: false, refresh() {}, async runAsync() { return idle; } }, failPost: false };
const fakeHooks = {
  useState(initial) { const i = state.index++; if (!(i in state.slots)) state.slots[i] = initial; return [state.slots[i], value => { state.slots[i] = value; }]; },
  useRef(initial) { const i = state.index++; return state.slots[i] ??= { current: initial }; },
  useEffect() {},
};
const manager = {
  async previewDockerUpdate() { state.previews++; if (state.failPreview) throw state.failPreview; return state.pendingPreview ?? state.preview; },
  async getStatus() { return { version: state.running }; },
  async getProxyConfig() { return { docker: state.proxy }; },
  async startDockerUpdate(expectedVersion, expectedDigest, expectedProxyMode) { state.calls++; state.sources.push({ source: 'ghcr', expectedVersion, expectedDigest, expectedProxyMode }); if (state.failPost) throw state.failPost; return { accepted: true }; },
  getDockerUpdateStatus() {},
};
globalThis.__dockerTest = { React, fakeHooks, util, manager, state };
const source = compile(await readFile(new URL('../src/components/docker-update.tsx', import.meta.url), 'utf8'))
  .replace("import { Button } from '@heroui/button';", "const Button = 'button';")
  .replace(/import .* from '@heroui\/modal';/, "const Modal='dialog', ModalContent='div', ModalHeader='header', ModalBody='div', ModalFooter='footer';")
  .replace("import { useRequest } from 'ahooks';", "const useRequest = () => globalThis.__dockerTest.state.result;")
  .replace("import { useEffect, useRef, useState } from 'react';", "const { useEffect, useRef, useState } = globalThis.__dockerTest.fakeHooks;")
  .replace("import ConsoleManager from '@/controllers/console_manager';", "const ConsoleManager = globalThis.__dockerTest.manager;")
  .replace(/import \{([^}]+)\} from '@\/utils\/docker-update';/, 'const {$1} = globalThis.__dockerTest.util;');
const { DockerUpdateAction } = await load('const React = globalThis.__dockerTest.React;\n' + source);
function reset(data = idle) { state.running = '0.6.3'; state.proxy = { mode: 'builtin' }; state.slots = []; state.index = 0; state.calls = 0; state.sources = []; state.previews = 0; state.preview = artifact; state.failPreview = false; state.pendingPreview = null; state.failPost = false; state.result = { data, loading: false, refresh() {}, async runAsync() { return data; } }; }
function tree() { state.index = 0; return DockerUpdateAction({ refreshVersion() {} }); }
function nodes(node, list = []) {
  if (Array.isArray(node)) node.forEach(item => nodes(item, list));
  else if (node && typeof node === 'object' && node.props) { list.push(node); nodes(node.props.children, list); }
  return list;
}
function button(root, text) { return nodes(root).find(node => node.type === 'button' && node.props.children === text); }
function text(root) {
  if (typeof root === 'string' || typeof root === 'number') return String(root);
  if (Array.isArray(root)) return root.map(text).join(' ');
  return root?.props ? text(root.props.children) : '';
}
const tick = () => new Promise(resolve => setImmediate(resolve));

test('explicit confirmation gates POST and prevents duplicate submissions', async () => {
  reset(); let root = tree();
  assert.equal(button(root, '更新').props.isDisabled, false);
  button(root, '更新').props.onPress(); await tick(); root = tree();
  assert.equal(state.calls, 0); assert.match(text(root), /确定使用内置代理进行更新到 V0.6.4 吗？/); assert.match(text(root), /请先备份/);
  button(root, '取消').props.onPress(); assert.equal(button(tree(), '确认更新'), undefined);
  button(tree(), '更新').props.onPress(); await tick(); root = tree();
  const confirm = button(root, '确认更新'); confirm.props.onPress(); confirm.props.onPress();
  await tick(); root = tree();
  assert.equal(state.calls, 1); assert.deepEqual(state.sources, [{ source: 'ghcr', expectedVersion: artifact.version, expectedDigest: artifact.digest, expectedProxyMode: 'builtin' }]); assert.match(text(root), /受理不代表更新完成/);
  assert.equal(button(root, '更新').props.isDisabled, true);
  button(root, '重新连接').props.onPress(); await tick();
  assert.equal(button(tree(), '更新').props.isDisabled, false);
});

test('only disabled deployments link to the release updater installation guide', () => {
  reset({ enabled: false, phase: 'disabled' });
  const root = tree();
  assert.equal(nodes(root).find(node => node.type === 'a').props.href, 'https://github.com/ljy2231/Napcat-Plus#readme');
  assert.match(text(root), /更新器未启用/);
  reset();
  assert.equal(nodes(tree()).find(node => node.type === 'a'), undefined);
});

test('disabled, running, blocked and disconnected states never allow update', () => {
  for (const data of [{ enabled: false, phase: 'disabled' }, { ...idle, phase: 'pulling' }, { ...idle, phase: 'applying' }, { ...idle, phase: 'rolling_back' }, { ...idle, phase: 'blocked' }, undefined]) {
    reset(data); if (data === undefined) state.result.data = undefined;
    const root = tree();
    assert.equal(button(root, '更新').props.isDisabled, true);
  }
});

test('rate limited UI reports a recoverable wait and disables the action', () => {
  reset({ enabled: true, phase: 'rate_limited', retryAt: Date.now() / 1000 + 30 });
  const root = tree();
  assert.match(text(root), /等待限制解除/);
  assert.equal(button(root, '更新').props.isDisabled, true);
});

test('interrupted submission reports uncertainty and requires reconnect', async () => {
  reset(); state.failPost = Error('disconnected');
  button(tree(), '更新').props.onPress(); await tick(); button(tree(), '确认更新').props.onPress(); await tick();
  let root = tree(); assert.match(text(root), /disconnected/); assert.match(text(root), /结果尚未确认/); assert.equal(button(root, '更新').props.isDisabled, true);
  state.result.runAsync = async () => { throw Error('offline'); };
  button(root, '重新连接').props.onPress(); await tick(); root = tree();
  assert.match(text(root), /无法连接更新器/); assert.match(text(root), /offline/); assert.equal(button(root, '更新').props.isDisabled, true);
});

test('idle details stay hidden; dialog waits for preview and dismissal never posts', async () => {
  reset({ ...idle, message: 'host setup complete' });
  const root = tree();
  assert.doesNotMatch(text(root), /更新器空闲|host setup complete|自动信任|策略代数|Beta Docker 更新/);
  let resolve;
  state.pendingPreview = new Promise(done => { resolve = done; });
  const update = button(root, '更新');
  update.props.onPress(); update.props.onPress();
  assert.equal(state.previews, 1);
  assert.equal(button(tree(), '确认更新'), undefined);
  resolve(artifact); await tick();
  const modal = nodes(tree()).find(node => node.type === 'dialog');
  assert.equal(modal.props.isOpen, true);
  modal.props.onClose();
  button(modal, '确认更新').props.onPress(); await tick();
  assert.equal(button(tree(), '确认更新'), undefined);
  assert.equal(state.calls, 0);
});

test('host and legacy previews use the Docker proxy and submit the confirmed mode', async () => {
  for (const [mode, label] of Object.entries({ direct: '直连', builtin: '内置代理', custom: '自定义代理' })) {
    for (const legacy of [false, true]) {
      reset(); state.proxy = { mode, url: 'https://proxy.example' };
      state.preview = legacy ? artifact : { ...artifact, proxyMode: mode };
      button(tree(), '更新').props.onPress(); await tick();
      assert.ok(text(tree()).includes(`确定使用${label}进行更新到 V0.6.4 吗？`));
      button(tree(), '确认更新').props.onPress(); await tick();
      assert.deepEqual(state.sources, [{ source: 'ghcr', expectedVersion: artifact.version, expectedDigest: artifact.digest, expectedProxyMode: mode }]);
    }
  }
});

test('changed Docker mode or custom address requires a new preview', async () => {
  for (const mode of ['builtin', 'custom']) {
    reset(); state.proxy = { mode: 'custom', url: 'https://one.example' };
    button(tree(), '更新').props.onPress(); await tick();
    state.proxy = { mode, url: 'https://two.example' };
    button(tree(), '确认更新').props.onPress(); await tick();
    assert.equal(state.calls, 0); assert.match(text(tree()), /代理设置已变化.*请重试/);
    assert.equal(button(tree(), '更新').props.isDisabled, false);
  }
});

test('bad preview, mode mismatch and unverified running version fail closed', async () => {
  for (const patch of [{ preview: {} }, { preview: { ...artifact, digest: 'bad' } }, { preview: { ...artifact, proxyMode: 'invalid' } }, { preview: { ...artifact, proxyMode: 'direct' } }, { running: 'unknown' }, { failPreview: Error('offline') }]) {
    reset(); Object.assign(state, patch);
    button(tree(), '更新').props.onPress(); await tick();
    assert.equal(button(tree(), '确认更新'), undefined);
    assert.match(text(tree()), /预检失败/); assert.equal(state.calls, 0);
  }
});

test('host preview cannot reinstall or downgrade the running release', async () => {
  for (const running of ['0.6.4', 'v0.6.4+build', '0.6.10', '1.0.0']) {
    reset(); state.running = running;
    button(tree(), '更新').props.onPress(); await tick();
    assert.match(text(tree()), /已是最新版本/); assert.equal(button(tree(), '确认更新'), undefined);
    assert.equal(state.calls, 0);
  }
  assert.equal(util.isNewerDockerVersion('0.6.10', '0.6.9'), true);
});

test('HTTP server error is displayed instead of generic axios message', async () => {
  reset(); state.failPost = { message: 'Request failed with status code 400', response: { data: { message: '官方 SHA 不匹配' } } };
  button(tree(), '更新').props.onPress(); await tick(); button(tree(), '确认更新').props.onPress(); await tick();
  assert.match(text(tree()), /官方 SHA 不匹配/);
  assert.equal(button(tree(), '更新').props.isDisabled, true);
});

test('controller posts the fixed official source and expectations', async () => {
  const calls = [];
  globalThis.__dockerControllerTest = { async post(url, body) { calls.push({ url, body }); return { data: { data: { accepted: true } } }; } };
  const controllerSource = compile(await readFile(new URL('../src/controllers/console_manager.ts', import.meta.url), 'utf8'))
    .replace("import { serverRequest } from '@/utils/request';", 'const serverRequest = globalThis.__dockerControllerTest;')
    .replace("import { DOCKER_UPDATE_SOURCE } from '@/utils/docker-update';", "const DOCKER_UPDATE_SOURCE = 'ghcr';");
  const { default: Controller } = await load(controllerSource);
  assert.deepEqual(await Controller.startDockerUpdate(artifact.version, artifact.digest, 'builtin'), { accepted: true });
  assert.deepEqual(calls, [{ url: '/Console/docker-update/update', body: { source: 'ghcr', expectedVersion: artifact.version, expectedDigest: artifact.digest, expectedProxyMode: 'builtin' } }]);
});
