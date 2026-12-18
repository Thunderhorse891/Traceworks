import test from 'node:test';
import assert from 'node:assert/strict';
import { reportTextToPdfBuffer } from '../netlify/functions/_lib/pdf.js';
import { mkdtemp, rm, readdir } from 'node:fs/promises';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { buildDynamicReportFromWorkflow } from '../netlify/functions/_lib/dynamic-report-builder.js';
import { saveReportArtifacts, readArtifact } from '../netlify/functions/_lib/artifacts.js';

async function workspace(t) {
  const dir = await mkdtemp(join(tmpdir(), 'tw-artifacts-'));
  const prior = process.env.REPORT_ARTIFACT_ROOT;
  process.env.REPORT_ARTIFACT_ROOT = join(dir, 'reports');
  t.after(async () => {
    if (prior === undefined) delete process.env.REPORT_ARTIFACT_ROOT;
    else process.env.REPORT_ARTIFACT_ROOT = prior;
    await rm(dir, { recursive: true, force: true });
  });
  return dir;
}

function reportFor(orderId) {
  return buildDynamicReportFromWorkflow({
    tier: 'standard', orderId, overallStatus: 'partial', sources: [],
    inputs: { subjectName: 'Dana <Example>' }
  }, { packageId: 'standard' });
}

test('local reports round-trip in all four formats without a hosted service', async t => {
  const dir = await workspace(t);
  const id = 'TW-SAMPLE_01';
  const report = reportFor(id);
  const saved = await saveReportArtifacts(report);
  const folder = join(dir, 'reports', id);

  assert.equal(saved.htmlPath, join(folder, 'report.html'));
  assert.equal(saved.textPath, join(folder, 'report.txt'));
  assert.equal(saved.pdfPath, join(folder, 'report.pdf'));
  assert.equal(saved.jsonPath, join(folder, 'workflow-results.json'));

  const pdf = await readArtifact(id, 'pdf');
  assert.equal(pdf.contentType, 'application/pdf');
  assert.equal(pdf.isBase64Encoded, true);
  assert.equal(Buffer.from(pdf.body, 'base64').subarray(0, 4).toString('utf8'), '%PDF');

  const html = await readArtifact(id, 'html');
  assert.ok(html.body.includes('Dana &lt;Example&gt;'));
  assert.ok(!html.body.includes('<Example>'));
  assert.ok((await readArtifact(id, 'txt')).body.includes('Dana <Example>'));
  assert.deepEqual(JSON.parse((await readArtifact(id, 'json')).body), JSON.parse(JSON.stringify(report)));
  await assert.rejects(readArtifact(id, 'unknown'));
});

test('artifact reads and writes reject invalid case IDs before file operations', async t => {
  const dir = await workspace(t);
  for (const id of ['', '..', '../other', '..\\other', 'other/case', 'X:bad', 'CON', 'nul', 'LPT2', 'a'.repeat(129)]) {
    await assert.rejects(saveReportArtifacts(reportFor(id)), /Invalid case ID/);
    await assert.rejects(readArtifact(id, 'pdf'), /Invalid case ID/);
  }
  assert.deepEqual(await readdir(dir), []);
});

test('PDF pagination preserves all evidence lines and valid object offsets', () => {
  const lines = Array.from({ length: 405 }, (_, index) => 'Evidence line ' + index);
  const pdf = reportTextToPdfBuffer(lines.join('\n')).toString('latin1');
  const pages = pdf.match(/\/Type\s*\/Page\b/g) ?? [];
  assert.ok(pages.length > 1);
  assert.equal(Number(pdf.match(/\/Count\s+(\d+)/)?.[1]), pages.length);
  assert.deepEqual([...pdf.matchAll(/Evidence line \d+/g)].map(m => m[0]), lines);
  const offset = Number(pdf.match(/startxref\s+(\d+)/)?.[1]);
  assert.equal(pdf.slice(offset, offset + 4), 'xref');
  const entries = [...pdf.matchAll(/^(\d{10}) 00000 n/mg)];
  assert.ok(entries.length > pages.length);
  entries.forEach(([_, position], i) => {
    assert.ok(pdf.startsWith((i + 1) + ' 0 obj', Number(position)));
  });
});
