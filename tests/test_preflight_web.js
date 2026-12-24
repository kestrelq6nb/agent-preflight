const test = require('node:test');
const assert = require('node:assert/strict');
const { checkContent } = require('../docs/preflight_web.js');

test('valid JSON passes', () => {
  assert.equal(checkContent('config.json', '{"ok":true}').ok, true);
});

test('invalid JSON reports line and exit 2 semantics', () => {
  const r = checkContent('config.json', '{\n  "a": 1,\n}');
  assert.equal(r.ok, false);
  assert.match(r.errors[0], /invalid JSON at line 3/);
});

test('valid Python passes', () => {
  assert.equal(checkContent('a.py', 'def f(x):\n    return [x, {"k": 1}]\n').ok, true);
});

test('unbalanced Python bracket fails', () => {
  const r = checkContent('a.py', 'def f(:\n');
  assert.equal(r.ok, false);
  assert.match(r.errors[0], /syntax error at line 1/);
});

test('max bytes enforces UTF-8 byte length', () => {
  const r = checkContent('u.txt', '你好', 3);
  assert.equal(r.ok, false);
  assert.match(r.errors[0], /6 bytes exceeds limit 3/);
});
