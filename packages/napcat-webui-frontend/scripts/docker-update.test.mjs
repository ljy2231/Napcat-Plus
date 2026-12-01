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
const artifact = { version: '0.5.3', digest: `sha256:${'a'.repeat(64)}` };
const state = { slots: [], index: 0, calls: 0, sources: [], previews: 0, preview: artifact, failPreview: false, pendingPreview: null, result: { data: idle, loading: false, refresh() {}, async runAsync() { return idle; } }, failPost: false };
const fakeHooks = {
  useState(initial) { const i = state.index++; if (!(i in state.slots)) state.slots[i] = initial; return [state.slots[i], value => { state.slots[i] = value; }]; },
  useRef(initial) { const i = state.index++; return state.slots[i] ??= { current: initial }; },
  useEffect() {},
};
const manager = {
  async previewDockerUpdate() { state.previews++; if (state.failPreview) throw state.failPreview; return state.pendingPreview ?? state.preview; },
  async startDockerUpdate(expectedVersion, expectedDigest) { state.calls++; state.sources.push({ source: 'ghcr', expectedVersion, expectedDigest }); if (state.failPost) throw state.failPost; return { accepted: true }; },
  getDockerUpdateStatus() {},
};
globalThis.__dockerTest = { React, fakeHooks, util, manager, state };
const source = compile(await readFile(new URL('../src/components/docker-update.tsx', import.meta.url), 'utf8'))
  .replace("import { Button } from '@heroui/button';", "const Button = 'button';")
  .replace("import { useRequest } from 'ahooks';", "const useRequest = () => globalThis.__dockerTest.state.result;")
  .replace("import { useEffect, useRef, useState } from 'react';", "const { useEffect, useRef, useState } = globalThis.__dockerTest.fakeHooks;")
  .replace("import ConsoleManager from '@/controllers/console_manager';", "const ConsoleManager = globalThis.__dockerTest.manager;")
  .replace(/import \{([^}]+)\} from '@\/utils\/docker-update';/, 'const {$1} = globalThis.__dockerTest.util;');
const { DockerUpdatePanel } = await load('const React = globalThis.__dockerTest.React;\n' + source);
function reset(data = idle) { state.slots = []; state.index = 0; state.calls = 0; state.sources = []; state.previews = 0; state.preview = artifact; state.failPreview = false; state.pendingPreview = null; state.failPost = false; state.result = { data, loading: false, refresh() {}, async runAsync() { return data; } }; }
function tree() { state.index = 0; return DockerUpdatePanel(); }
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
  assert.equal(button(root, '更新 Docker').props.isDisabled, false);
  button(root, '更新 Docker').props.onPress(); await tick(); root = tree();
  assert.equal(state.calls, 0); assert.match(text(root), /从官方 GHCR 下载并更新整个 Docker 容器/); assert.match(text(root), /请先备份/);
  button(root, '取消').props.onPress(); assert.equal(button(tree(), '确认更新 Docker'), undefined);
  button(tree(), '更新 Docker').props.onPress(); await tick(); root = tree();
  const confirm = button(root, '确认更新 Docker'); confirm.props.onPress(); confirm.props.onPress();
  await tick(); root = tree();
  assert.equal(state.calls, 1); assert.deepEqual(state.sources, [{ source: 'ghcr', expectedVersion: artifact.version, expectedDigest: artifact.digest }]); assert.match(text(root), /受理不代表更新完成/);
  assert.equal(button(root, '更新 Docker').props.isDisabled, true);
  button(root, '刷新更新器状态').props.onPress(); await tick();
  assert.equal(button(tree(), '更新 Docker').props.isDisabled, false);
});

test('disabled, running, blocked and disconnected states never allow update', () => {
  for (const data of [{ enabled: false, phase: 'disabled' }, { ...idle, phase: 'pulling' }, { ...idle, phase: 'applying' }, { ...idle, phase: 'rolling_back' }, { ...idle, phase: 'blocked' }, undefined]) {
    reset(data); if (data === undefined) state.result.data = undefined;
    const root = tree();
    assert.equal(button(root, '更新 Docker').props.isDisabled, true);
  }
});

test('rate limited UI reports a recoverable wait and disables the action', () => {
  reset({ enabled: true, phase: 'rate_limited', retryAt: Date.now() / 1000 + 30 });
  const root = tree();
  assert.match(text(root), /等待限制解除/);
  assert.equal(button(root, '更新 Docker').props.isDisabled, true);
});

test('interrupted submission reports uncertainty and requires reconnect', async () => {
  reset(); state.failPost = Error('disconnected');
  button(tree(), '更新 Docker').props.onPress(); await tick(); button(tree(), '确认更新 Docker').props.onPress(); await tick();
  let root = tree(); assert.match(text(root), /disconnected/); assert.match(text(root), /结果尚未确认/); assert.equal(button(root, '更新 Docker').props.isDisabled, true);
  state.result.runAsync = async () => { throw Error('offline'); };
  button(root, '刷新更新器状态').props.onPress(); await tick(); root = tree();
  assert.match(text(root), /无法连接更新器/); assert.match(text(root), /offline/); assert.equal(button(root, '更新 Docker').props.isDisabled, true);
});

test('confirmation shows the official artifact and offers no mirror source', async () => {
  reset(); let root = tree();
  assert.equal(nodes(root).find(node => node.type === 'fieldset'), undefined);
  assert.equal(nodes(root).find(node => node.type === 'input'), undefined);
  assert.doesNotMatch(text(root), /国内镜像站|mirror|下载源/);
  button(root, '更新 Docker').props.onPress(); await tick(); root = tree();
  const confirmation = text(nodes(root).find(node => node.props.id === 'docker-update-confirm'));
  assert.match(confirmation, /官方 GHCR/);
  assert.match(confirmation, /正式 Release 和 GHCR 的官方版本及官方 SHA/);
  assert.match(confirmation, /自动信任/);
  assert.match(confirmation, /不逐版人工批准/);
  assert.match(confirmation, /官方摘要校验/);
  assert.match(text(root), new RegExp(artifact.version.replace(/\./g, '\\.')));
  assert.match(text(root), new RegExp(artifact.digest));
  assert.doesNotMatch(text(root), /已批准镜像|管理员批准|签名/);
  button(root, '确认更新 Docker').props.onPress(); await tick();
  assert.deepEqual(state.sources, [{ source: 'ghcr', expectedVersion: artifact.version, expectedDigest: artifact.digest }]);
});

test('HTTP server error is displayed instead of generic axios message', async () => {
  reset(); state.failPost = { message: 'Request failed with status code 400', response: { data: { message: '官方 SHA 不匹配' } } };
  button(tree(), '更新 Docker').props.onPress(); await tick(); button(tree(), '确认更新 Docker').props.onPress(); await tick();
  assert.match(text(tree()), /官方 SHA 不匹配/);
  assert.equal(button(tree(), '更新 Docker').props.isDisabled, true);
});

test('controller posts the fixed official source and expectations', async () => {
  const calls = [];
  globalThis.__dockerControllerTest = { async post(url, body) { calls.push({ url, body }); return { data: { data: { accepted: true } } }; } };
  const controllerSource = compile(await readFile(new URL('../src/controllers/console_manager.ts', import.meta.url), 'utf8'))
    .replace("import { serverRequest } from '@/utils/request';", 'const serverRequest = globalThis.__dockerControllerTest;')
    .replace("import { DOCKER_UPDATE_SOURCE } from '@/utils/docker-update';", "const DOCKER_UPDATE_SOURCE = 'ghcr';");
  const { default: Controller } = await load(controllerSource);
  assert.deepEqual(await Controller.startDockerUpdate(artifact.version, artifact.digest), { accepted: true });
  assert.deepEqual(calls, [{ url: '/Console/docker-update/update', body: { source: 'ghcr', expectedVersion: artifact.version, expectedDigest: artifact.digest } }]);
});
