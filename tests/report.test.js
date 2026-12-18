import test from 'node:test';
import assert from 'node:assert/strict';
import { buildReport, reportToHtml } from '../netlify/functions/_lib/report.js';
import { buildDynamicReportFromWorkflow, dynamicReportToHtml, dynamicReportToText } from '../netlify/functions/_lib/dynamic-report-builder.js';
import { CONFIDENCE, SOURCE_STATUS } from '../netlify/functions/_lib/workflow-results.js';
import { normalizeResearchPayload, validateResearchPayload } from '../netlify/functions/_lib/validation.js';
import { REPORT_TIER, resolveReportTier } from '../netlify/functions/_lib/tier-mapping.js';

const PACKAGE_IDS = ['standard', 'ownership_encumbrance', 'probate_heirship', 'asset_network', 'comprehensive'];

test('all report types generate non-blank sections with actionable findings', () => {
  for (const id of PACKAGE_IDS) {
    const report = buildReport({ packageId: id, caseRef: 'TW-TEST-1', intel: { sources: [], providerNote: '' } });
    assert.ok(report.dossierName.length > 0);
    assert.ok(report.caseRef.startsWith('TW-'));
    assert.ok(report.sections.length >= 4);
    assert.ok(Array.isArray(report.evidenceMatrix));
    assert.ok(report.redFlags.length >= 1);
    assert.ok(report.nextActions48h.length >= 4);
    for (const section of report.sections) {
      assert.ok(section.title.trim().length > 0);
      for (const finding of section.findings) {
        assert.ok(finding.trim().length > 0);
        assert.notEqual(finding.toLowerCase(), 'null');
      }
    }
  }
});

test('html rendering includes evidence matrix and action sections', () => {
  const html = reportToHtml(buildReport({ packageId: 'ownership_encumbrance', caseRef: 'TW-TEST-2' }));
  assert.ok(html.includes('Ownership &amp; Encumbrance') || html.includes('Intelligence Report'));
  assert.ok(html.includes('Source Citations'));
  assert.ok(html.includes('Evidence Matrix'));
  assert.ok(html.includes('Next 48 Hours Actions'));
  assert.equal(html.includes('null'), false);
});

test('research validation rejects missing subject and county', () => {
  const errors = validateResearchPayload(normalizeResearchPayload({ packageId: 'standard' }));
  assert.ok(errors.some(error => /subject name/i.test(error)));
  assert.ok(errors.some(error => /county/i.test(error)));
});

test('report disclaimer explains limitations and professional review', () => {
  const report = buildReport({ packageId: 'standard', caseRef: 'TW-TEST-3' });
  assert.ok(report.disclaimer.includes('not legal advice'));
  assert.ok(report.disclaimer.includes('licensed professionals'));
});

test('report does not inject fabricated fallback citations when direct hits are missing', () => {
  const report = buildReport({
    packageId: 'standard',
    caseRef: 'TW-TEST-4',
    intel: { sources: [] }
  });

  const lines = report.sections.flatMap((section) => section.findings);
  assert.equal(report.sources.length, 0);
  assert.equal(report.evidenceMatrix.length, 0);
  assert.ok(lines.some((line) => line.includes('did not return a cited source hit')));
});

test('dynamic report counts skipped sources separately from errors', () => {
  const report = buildDynamicReportFromWorkflow(
    {
      tier: 'comprehensive',
      orderId: 'TW-TEST-5',
      overallStatus: 'partial',
      inputs: { ownerName: 'Jane Owner' },
      sources: [
        {
          sourceId: 'county_property',
          sourceLabel: 'County Property',
          sourceUrl: 'https://example.com/property',
          queryUsed: '{"owner":"Jane Owner"}',
          queriedAt: new Date().toISOString(),
          status: SOURCE_STATUS.SKIPPED,
          confidence: CONFIDENCE.NOT_VERIFIED,
          errorDetail: 'No address supplied.',
          data: []
        },
        {
          sourceId: 'county_recorder',
          sourceLabel: 'County Recorder',
          sourceUrl: 'https://example.com/recorder',
          queryUsed: '{"owner":"Jane Owner"}',
          queriedAt: new Date().toISOString(),
          status: SOURCE_STATUS.ERROR,
          confidence: CONFIDENCE.NOT_VERIFIED,
          errorDetail: 'Unexpected upstream error.',
          data: []
        }
      ]
    },
    { packageId: 'comprehensive' }
  );

  assert.equal(report.sourceSummary.skipped, 1);
  assert.equal(report.sourceSummary.errors, 1);

  const text = dynamicReportToText(report);
  assert.ok(text.includes('- Skipped: 1'));
  assert.ok(text.includes('- Errors: 1'));
});

test('dynamic report surfaces workflow intelligence panels from real derived data', () => {
  const report = buildDynamicReportFromWorkflow(
    {
      tier: 'comprehensive',
      orderId: 'TW-TEST-6',
      overallStatus: 'partial',
      inputs: { ownerName: 'Jane Owner' },
      partialReasons: ['county_clerk_deed_index: Source unavailable'],
      publicRecords: {
        standard: { gaps: ['No county property sources were in scope for the supplied identifiers or jurisdiction.'] }
      },
      chainAnalysis: {
        chainStatus: 'gaps_or_conflicts',
        chronologicalSequence: [{ instrumentNumber: '1' }, { instrumentNumber: '2' }],
        gaps: ['Missing deed between 2021 and 2022'],
        conflictFlags: ['Chain mismatch between instrument 1 and 2']
      },
      scoredCandidates: [
        { name: 'Alex Mercer', label: 'probable', score: 9, phone: '(555) 111-2222' }
      ],
      discrepancy: {
        conflicts: ['Owner name mismatches across queried sources.'],
        unresolvedFlags: ['manual_owner_reconciliation_required']
      },
      confidenceMatrix: {
        stronglySupported: [],
        moderatelySupported: [{ sourceId: 'county_property' }],
        weakOrSpeculative: [{ sourceId: 'probate_case_index' }],
        requiresManualValidation: [{ sourceId: 'people_association_lookup' }]
      },
      osint: {
        providerNote: 'Premium OSINT enrichment returned 2 cited lead(s) across 2 provider(s).',
        coverage: { totalOpenWebSources: 2, providersWithHits: 2 },
        sources: [
          { provider: 'firecrawl', title: 'County record lead', url: 'https://county.example/record' }
        ]
      },
      sources: [
        {
          sourceId: 'county_property',
          sourceLabel: 'County Property',
          sourceUrl: 'https://example.com/property',
          queryUsed: '{"owner":"Jane Owner"}',
          queriedAt: new Date().toISOString(),
          status: SOURCE_STATUS.FOUND,
          confidence: CONFIDENCE.LIKELY,
          errorDetail: null,
          data: []
        }
      ]
    },
    { packageId: 'comprehensive' }
  );

  const text = dynamicReportToText(report);
  assert.ok(text.includes('## Investigative Analysis'));
  assert.ok(text.includes('### Chain Analysis'));
  assert.ok(text.includes('### Heir Candidate Review'));
  assert.ok(text.includes('### Confidence Matrix'));
  assert.ok(text.includes('### Coverage Gaps'));
  assert.ok(text.includes('### Open-Web OSINT Enrichment'));

  const html = dynamicReportToHtml(report);
  assert.ok(html.includes('Cross-Source Discrepancies'));
  assert.ok(html.includes('Alex Mercer'));
  assert.ok(html.includes('Manual validation required: 1'));
  assert.ok(html.includes('County record lead'));
});

test('dynamic report separates linked property matches from broad candidates', () => {
  const report = buildDynamicReportFromWorkflow(
    {
      tier: 'standard',
      orderId: 'TW-TEST-PROPERTY',
      overallStatus: 'partial',
      inputs: { ownerName: 'Dana Example' },
      publicRecords: {
        findings: {
          propertyMatches: [],
          propertyCandidates: [{ owner: 'Another Example', address: '100 Example St', matchLevel: 'possible' }]
        },
        gaps: ['No exact or likely county property match found.']
      },
      sources: []
    },
    { packageId: 'standard' }
  );

  const text = dynamicReportToText(report);
  assert.ok(text.includes('### Property Discovery'));
  assert.ok(text.includes('Confirmed or likely property matches: 0'));
  assert.ok(text.includes('Broad candidates requiring identity verification: 1'));
  assert.ok(text.includes('No candidate was attributed to the submitted person'));
});

test('each research plan resolves directly to its report type', () => {
  for (const packageId of PACKAGE_IDS) {
    assert.equal(resolveReportTier({ packageId }), REPORT_TIER[packageId.toUpperCase() + '_REPORT']);
  }
  assert.throws(() => resolveReportTier({ packageId: 'unknown' }));
  assert.throws(() => resolveReportTier({ packageId: 'constructor' }));
});

test('unrelated leads do not count as support for a section or elevate confidence by volume', () => {
  const sources = Array.from({ length: 10 }, (_, index) => ({
    title: 'Unrelated lead ' + index, url: 'https://example.org/' + index, confidence: 'low'
  }));
  const options = { packageId: 'standard', caseRef: 'TW-SCOPE' };
  const one = buildReport({ ...options, intel: { sources: sources.slice(0, 1) } });
  const many = buildReport({ ...options, intel: { sources } });
  assert.equal(many.confidence, one.confidence);
  assert.doesNotMatch(many.confidence, /^(high|confirmed|verified)$/i);
  assert.equal(many.sources.length, sources.length);
  for (const section of many.sections) {
    assert.ok(section.findings.some(line => line.includes('did not return a cited source hit')));
    assert.doesNotMatch(section.findings.join(' '), /Unrelated lead/);
  }

  const sectionTitle = one.sections[1].title;
  const matched = buildReport({ ...options, intel: { sources: [{ ...sources[0], sectionTitle, title: 'Relevant finding' }] } });
  assert.match(matched.sections[1].findings.join(' '), /Relevant finding/);
  assert.doesNotMatch(matched.sections[0].findings.join(' '), /Relevant finding/);
});

test('provider markup is inert and only web citations become clickable in both HTML reports', () => {
  const sources = [
    { title: 'Review <Example>', url: 'file:///sample.txt' },
    { title: 'Public record', url: 'https://records.example/one' }
  ];
  const summary = reportToHtml(buildReport({ packageId: 'standard', intel: { sources } }));
  const details = dynamicReportToHtml(buildDynamicReportFromWorkflow({
    tier: 'standard', orderId: 'TW-LINKS', inputs: {}, overallStatus: 'partial',
    sources: sources.map(({ title, url }, i) => ({
      sourceId: 's' + i, sourceLabel: title, sourceUrl: url, status: SOURCE_STATUS.NOT_FOUND,
      confidence: CONFIDENCE.NOT_VERIFIED, data: []
    }))
  }, { packageId: 'standard' }));

  for (const html of [summary, details]) {
    assert.match(html, /Review &lt;Example&gt;/);
    assert.doesNotMatch(html, /<Example>/);
    assert.doesNotMatch(html, /href=["']file:/i);
    assert.ok(html.includes('href="https://records.example/one"'));
  }
});
