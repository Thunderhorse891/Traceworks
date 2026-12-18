import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile, readdir } from 'node:fs/promises';
import { PACKAGE_LIST } from '../netlify/functions/_lib/packages.js';

test('repo ships GitHub Actions CI and stable local verification scripts', async () => {
  const pkg = JSON.parse(await readFile('package.json', 'utf8'));
  const ciWorkflow = await readFile('.github/workflows/ci.yml', 'utf8');

  assert.equal(pkg.scripts.test, 'node --test --test-concurrency=1');
  assert.equal(pkg.scripts.ci, 'npm run check');
  assert.ok(ciWorkflow.includes('npm ci'));
  assert.ok(ciWorkflow.includes('npm run ci'));
});

test('public landing page never collects queries or serves research artifacts', async () => {
  const files = await readdir('public');
  assert.deepEqual(files.sort(), ['favicon.svg', 'index.html']);
  const html = await readFile('public/index.html', 'utf8');
  assert.match(html, /TraceWorks/i);
  assert.doesNotMatch(html, /<(?:form|input|script|iframe|textarea)\b|\bon\w+\s*=/i);

  const functions = await readdir('netlify/functions');
  assert.deepEqual(functions, ['_lib']);
  const rootFiles = await readdir('.');
  assert.equal(rootFiles.some(name => /\.zip$/i.test(name)), false);
});

test('research plans do not depend on pricing or a delivery schedule', () => {
  assert.ok(PACKAGE_LIST.length > 0);
  for (const plan of PACKAGE_LIST) {
    for (const key of ['amount', 'price', 'currency', 'deliveryHours']) {
      assert.equal(Object.hasOwn(plan, key), false, plan.id + ' has a commercial field ' + key);
    }
  }
});

test('static site blocks scripts and form submissions and exposes no API redirects', async () => {
  const settings = await readFile('netlify.toml', 'utf8');
  assert.ok(settings.includes("default-src 'none'"));
  assert.ok(settings.includes("form-action 'none'"));
  assert.doesNotMatch(settings, /script-src|\[\[redirects\]\]|^\s*schedule\s*=/m);
});

test('desktop catalog contains only portable review links and research metadata', async () => {
  const data = JSON.parse(await readFile('desktop/app/traceworks.json', 'utf8'));
  assert.deepEqual(data.topics.map(topic => topic.id), PACKAGE_LIST.map(plan => plan.id));
  assert.ok(data.portals.some(item => item.counties.includes('Williamson')));
  for (const entry of data.portals) {
    assert.deepEqual(Object.keys(entry).sort(), ['counties', 'family', 'name', 'url']);
    const portal = new URL(entry.url);
    assert.equal(portal.protocol, 'https:');
    assert.equal(portal.username + portal.password + portal.search, '');
    assert.doesNotMatch(entry.url, /[{}]/);
  }
});
