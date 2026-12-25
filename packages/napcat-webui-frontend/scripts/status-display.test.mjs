import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import ts from 'typescript';

const source = await readFile(new URL('../src/utils/status-display.ts', import.meta.url), 'utf8');
const { outputText } = ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.ES2022 } });
const { validateStatusDisplay } = await import(`data:text/javascript;base64,${Buffer.from(outputText).toString('base64')}`);

test('status trigger and title permit defaults and custom names', () => {
  assert.equal(validateStatusDisplay({ trigger: '#napcat', title: 'Napcat-Plus' }), '');
  assert.equal(validateStatusDisplay({ trigger: '  #状态  ', title: '我的机器人' }), '');
});

test('empty, multiline and excessively long inputs are rejected', () => {
  for (const trigger of ['', '   ', 'a\nb', 'a\rb', 'x'.repeat(65)]) {
    assert.ok(validateStatusDisplay({ trigger, title: 'Napcat-Plus' }));
  }
  for (const title of ['', '  ', 'a\nb', 'a\rb', 'x'.repeat(101)]) {
    assert.ok(validateStatusDisplay({ trigger: '#napcat', title }));
  }
  assert.equal(validateStatusDisplay({ trigger: 'x'.repeat(64), title: 'x'.repeat(100) }), '');
});

test('settings navigation exposes status display and all options', async () => {
  const page = await readFile(new URL('../src/pages/dashboard/config/status-display.tsx', import.meta.url), 'utf8');
  const navigation = await readFile(new URL('../src/pages/dashboard/config/index.tsx', import.meta.url), 'utf8');
  assert.match(navigation, /key: 'status-display', title: '状态显示'/);
  assert.match(navigation, /'status-display': <StatusDisplaySettings/);
  for (const key of ['showCpuUsage', 'showCpuModel', 'showCpuCores', 'showMemoryUsage', 'showMemoryTotal', 'showDiskUsage', 'showDiskTotal', 'showNetwork', 'showPublicIp', 'maskPublicIp']) assert.ok(page.includes(key), key);
  assert.match(page, /previewStatusDisplay\(draft\)/);
  assert.match(page, /setStatusDisplayConfig\(draft\)/);
  assert.match(page, /generation === previewGeneration.current/);
  assert.ok(!page.includes('保存并启用后，任何群聊或私聊发送唤醒词即可收到状态回复；无需启用 GSCore。'));
});
