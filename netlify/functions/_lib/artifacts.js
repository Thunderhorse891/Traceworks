import { mkdir, writeFile, access, readFile } from 'node:fs/promises';
import { join } from 'node:path';
import { dynamicReportToHtml, dynamicReportToText } from './dynamic-report-builder.js';
import { reportTextToPdfBuffer } from './pdf.js';

const ARTIFACT_TYPES = {
  html: {
    diskName: 'report.html',
    contentType: 'text/html; charset=utf-8',
    filename: (orderId) => `${orderId}-report.html`,
  },
  txt: {
    diskName: 'report.txt',
    contentType: 'text/plain; charset=utf-8',
    filename: (orderId) => `${orderId}-report.txt`,
  },
  pdf: {
    diskName: 'report.pdf',
    contentType: 'application/pdf',
    filename: (orderId) => `${orderId}-report.pdf`,
    readDisk: async (path) => ({ body: (await readFile(path)).toString('base64'), isBase64Encoded: true })
  },
  json: {
    diskName: 'workflow-results.json',
    contentType: 'application/json; charset=utf-8',
    filename: (orderId) => `${orderId}-workflow-results.json`,
  }
};

function artifactDirectory(caseId) {
  if (typeof caseId !== 'string' || !/^[a-zA-Z0-9_-]{1,128}$/.test(caseId)
    || /^(?:CON|PRN|AUX|NUL|COM[0-9]|LPT[0-9])$/i.test(caseId)) {
    throw new Error('Invalid case ID.');
  }
  return join(process.env.REPORT_ARTIFACT_ROOT || '.data/reports', caseId);
}

export async function saveReportArtifacts(report) {
  const dir = artifactDirectory(report.orderId);
  const html = dynamicReportToHtml(report);
  const text = dynamicReportToText(report);
  const pdf = reportTextToPdfBuffer(text);

  await mkdir(dir, { recursive: true, mode: 0o700 });

  const htmlPath = join(dir, 'report.html');
  const textPath = join(dir, 'report.txt');
  const pdfPath = join(dir, 'report.pdf');
  const jsonPath = join(dir, 'workflow-results.json');

  await writeFile(htmlPath, html, { mode: 0o600 });
  await writeFile(textPath, text, { mode: 0o600 });
  await writeFile(pdfPath, pdf, { mode: 0o600 });
  await writeFile(jsonPath, JSON.stringify(report, null, 2), { mode: 0o600 });

  return { htmlPath, textPath, pdfPath, jsonPath };
}

export async function assertArtifactExists(path) {
  await access(path);
  return true;
}

export async function readArtifact(orderId, kind = 'html') {
  const spec = Object.hasOwn(ARTIFACT_TYPES, kind) ? ARTIFACT_TYPES[kind] : null;
  if (!spec) {
    throw new Error(`Unsupported artifact format: ${kind}`);
  }

  const diskPath = join(artifactDirectory(orderId), spec.diskName);
  const payload = spec.readDisk
    ? await spec.readDisk(diskPath)
    : { body: await readFile(diskPath, 'utf8'), isBase64Encoded: false };

  return {
    ...payload,
    contentType: spec.contentType,
    filename: spec.filename(orderId)
  };
}
