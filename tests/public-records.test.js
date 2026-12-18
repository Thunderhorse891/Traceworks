import test from 'node:test';
import assert from 'node:assert/strict';

import { gatherPublicRecordIntel } from '../netlify/functions/_lib/public-records.js';
import { runStandardReport } from '../netlify/functions/_lib/tier-handlers.js';
import { buildPropertySearchTerms, classifyPropertyResult } from '../netlify/functions/_lib/sources/county-property.js';

function jsonResponse(status, data) {
  return {
    ok: status >= 200 && status < 300,
    status,
    async text() {
      return JSON.stringify(data);
    }
  };
}

function htmlResponse(status, html) {
  return {
    ok: status >= 200 && status < 300,
    status,
    async text() {
      return html;
    }
  };
}

test('property discovery builds name-order, surname, parcel, address, and alias paths', () => {
  const terms = buildPropertySearchTerms({
    owner: 'Dana Example',
    address: '123 Main St, Hutto, TX',
    parcel: 'R123',
    alternateNames: ['Example Holdings LLC']
  });

  assert.ok(terms.includes('Dana Example'));
  assert.ok(terms.includes('Example, Dana'));
  assert.ok(terms.includes('Example Dana'));
  assert.ok(terms.includes('Example'));
  assert.ok(terms.includes('Example Holdings LLC'));
  assert.ok(terms.includes('123 Main St, Hutto, TX'));
  assert.ok(terms.includes('R123'));
});

test('multipath WCAD discovery keeps surname-only records as unverified candidates', async () => {
  const requested = [];
  const fetchImpl = async (url) => {
    const term = new URL(url).searchParams.get('f');
    requested.push(term);
    const rows = term === 'Example'
      ? [{
          PropertyQuickRefID: 'R1',
          PropertyNumber: 'ACCOUNT-1',
          OwnerName: 'EXAMPLE, SOMEONE ELSE',
          SitusAddress: '100 OTHER ST'
        }]
      : [];
    return jsonResponse(200, { ResultList: rows });
  };

  const out = await gatherPublicRecordIntel(
    {
      packageKey: 'standard',
      input: { ownerName: 'Dana Example', county: 'Williamson', state: 'TX' }
    },
    { fetchImpl, env: { TRACEWORKS_STRICT_SOURCES: 'true' } }
  );

  assert.ok(requested.includes('Dana Example'));
  assert.ok(requested.includes('Example, Dana'));
  assert.ok(requested.includes('Example Dana'));
  assert.ok(requested.includes('Example'));
  assert.equal(out.findings.propertyMatches.length, 0);
  assert.equal(out.findings.propertyCandidates.length, 1);
  assert.equal(out.findings.propertyCandidates[0].matchLevel, 'possible');
  assert.equal(out.findings.propertyCandidates[0].needsVerification, true);
  assert.equal(out.findings.propertyDiscovery.verdict, 'candidate_only');
  assert.equal(out.findings.propertyDiscovery.searchPathsAttempted, 4);
  for (const source of out.sources) {
    const expectedCount = JSON.parse(source.queryUsed).owner === 'Example' ? 1 : 0;
    assert.equal(source.data.length, expectedCount);
  }
  assert.match(out.gaps[0], /broad candidate record/);
});

test('multipath WCAD discovery promotes exact owner records and deduplicates variants', async () => {
  const fetchImpl = async () => jsonResponse(200, {
    ResultList: [{
      PropertyQuickRefID: 'R2',
      PropertyNumber: 'ACCOUNT-2',
      OwnerName: 'DANA EXAMPLE',
      SitusAddress: '200 MATCH ST'
    }]
  });

  const out = await gatherPublicRecordIntel(
    {
      packageKey: 'standard',
      input: { ownerName: 'Dana Example', county: 'Williamson', state: 'TX' }
    },
    { fetchImpl, env: { TRACEWORKS_STRICT_SOURCES: 'true' } }
  );

  assert.equal(out.findings.property.length, 1);
  assert.equal(out.findings.propertyMatches.length, 1);
  assert.equal(out.findings.propertyMatches[0].matchLevel, 'confirmed');
  assert.equal(out.findings.propertyCandidates.length, 0);
  assert.deepEqual(out.gaps, []);
  assert.ok(out.findings.propertyMatches[0].matchedQueries.length >= 3);
  assert.equal(out.findings.propertyDiscovery.verdict, 'matched');
});

test('identity scoring confirms reversed exact names and any returned property identifier', () => {
  const nameMatch = classifyPropertyResult(
    { owner: 'EXAMPLE, DANA', address: '200 MATCH ST', propertyId: 'R2' },
    { owner: 'Dana Example' }
  );
  assert.equal(nameMatch.matchLevel, 'confirmed');
  assert.equal(nameMatch.matchScore, 95);

  const identifierMatch = classifyPropertyResult(
    { owner: 'OTHER OWNER', propertyId: 'R2', account: 'ACCOUNT-2' },
    { parcel: 'ACCOUNT-2' }
  );
  assert.equal(identifierMatch.matchLevel, 'confirmed');
  assert.equal(identifierMatch.matchScore, 100);
});

test('identity scoring does not accept a numeric-only address or surname overlap', () => {
  const result = classifyPropertyResult(
    { owner: 'EXAMPLE, SOMEONE ELSE', address: '200 OTHER ST' },
    { owner: 'Dana Example', address: '200' }
  );
  assert.equal(result.matchLevel, 'possible');
  assert.equal(result.needsVerification, true);
  assert.ok(result.matchConflicts.length > 0);
});

test('standard workflow is partial rather than successful when only broad candidates exist', async () => {
  const fetchImpl = async (url) => {
    const term = new URL(url).searchParams.get('f');
    return jsonResponse(200, {
      ResultList: term === 'Example'
        ? [{ PropertyQuickRefID: 'R9', PropertyNumber: 'A9', OwnerName: 'EXAMPLE, SOMEONE ELSE', SitusAddress: '900 OTHER ST' }]
        : []
    });
  };

  const workflow = await runStandardReport(
    {
      order_id: 'TW-CANDIDATE-ONLY',
      packageId: 'standard',
      input_criteria: { subjectName: 'Dana Example', county: 'Williamson', state: 'TX' }
    },
    { fetchImpl, env: { TRACEWORKS_STRICT_SOURCES: 'true' } }
  );

  assert.equal(workflow.overallStatus, 'partial');
  assert.equal(workflow.publicRecords.findings.propertyMatches.length, 0);
  assert.match(workflow.partialReasons.join(' '), /manual identity verification/);
});

test('gatherPublicRecordIntel runs config-driven html/json adapters and logs evidence', async () => {
  const env = {
    TRACEWORKS_STRICT_SOURCES: 'true',
    PUBLIC_RECORD_SOURCE_CONFIG: JSON.stringify({
      countyProperty: [
        {
          id: 'county_property_demo_html',
          name: 'County Property Search Demo',
          type: 'html',
          request: { urlTemplate: 'https://example.com/property-search?q={address}', method: 'GET' },
          extraction: {
            itemRegex: '<tr><td>([^<]*)</td><td>([^<]*)</td><td>([^<]*)</td></tr>',
            map: { owner: 1, address: 2, parcel: 3 }
          }
        }
      ],
      countyRecorder: [
        {
          id: 'county_recorder_demo_html',
          name: 'County Recorder Demo',
          type: 'html',
          request: { urlTemplate: 'https://example.com/recorder-search?name={owner}' },
          extraction: {
            itemRegex: '<tr><td>([^<]*)</td><td>([^<]*)</td><td>([^<]*)</td><td>([^<]*)</td></tr>',
            map: { recordingDate: 1, instrumentType: 2, grantorGrantee: 3, instrumentNumber: 4 }
          }
        }
      ],
      probateIndex: [],
      entitySearch: [
        {
          id: 'entity_search_demo_json',
          name: 'Entity Search Demo',
          type: 'json',
          request: { urlTemplate: 'https://example.com/entity-search?name={entityName}' },
          extraction: {
            itemsPath: 'results',
            map: { entityName: 'name', state: 'state', status: 'status', filingNumber: 'filingNumber' }
          }
        }
      ]
    })
  };

  const fetchImpl = async (url) => {
    if (url.includes('/property-search')) {
      return htmlResponse(200, '<table><tr><td>Jane Owner</td><td>100 Main St</td><td>A-1</td></tr></table>');
    }
    if (url.includes('/recorder-search')) {
      return htmlResponse(200, '<table><tr><td>2024-01-01</td><td>Deed</td><td>Jane Owner</td><td>12345</td></tr></table>');
    }
    if (url.includes('/entity-search')) {
      return jsonResponse(200, { results: [{ name: 'Main Holdings LLC', state: 'TX', status: 'active', filingNumber: 'F-77' }] });
    }
    return htmlResponse(404, 'not found');
  };

  const out = await gatherPublicRecordIntel(
    {
      packageKey: 'asset_network',
      input: { address: '100 Main St', ownerName: 'Jane Owner', entityName: 'Main Holdings LLC' }
    },
    { fetchImpl, env }
  );

  assert.equal(out.gaps.length, 0);
  assert.equal(out.findings.property.length, 1);
  assert.equal(out.findings.recorder.length, 1);
  assert.equal(out.findings.entity.length, 1);
  assert.ok(out.evidence.length >= 3);
  assert.ok(out.sources.every((s) => s.queryUsed && s.sourceUrl));
});

test('gatherPublicRecordIntel fails loudly in strict mode when config is missing', async () => {
  await assert.rejects(
    gatherPublicRecordIntel(
      { packageKey: 'ownership_encumbrance', input: { ownerName: 'Missing Config' } },
      { env: { TRACEWORKS_STRICT_SOURCES: 'true', PUBLIC_RECORD_SOURCE_CONFIG: '{"countyProperty":[],"countyRecorder":[],"probateIndex":[],"entitySearch":[]}' } }
    ),
    /Missing required public record source configuration/
  );
});


test('gatherPublicRecordIntel records blocked/error sources without aborting full run', async () => {
  const env = {
    TRACEWORKS_STRICT_SOURCES: 'true',
    PUBLIC_RECORD_SOURCE_CONFIG: JSON.stringify({
      countyProperty: [
        {
          id: 'ok_html',
          name: 'OK HTML',
          type: 'html',
          request: { urlTemplate: 'https://example.com/ok?q={address}' },
          extraction: { itemRegex: '<tr><td>([^<]*)</td></tr>', map: { owner: 1 } }
        },
        {
          id: 'blocked_html',
          name: 'Blocked HTML',
          type: 'html',
          request: { urlTemplate: 'https://example.com/blocked?q={address}' },
          extraction: { itemRegex: '<tr><td>([^<]*)</td></tr>', map: { owner: 1 } }
        }
      ],
      countyRecorder: [{ id: 'rec_ok', name: 'Recorder OK', type: 'html', request: { urlTemplate: 'https://example.com/rec?q={owner}' }, extraction: { itemRegex: '<tr><td>([^<]*)</td></tr>', map: { recordingDate: 1 } } }],
      probateIndex: [],
      entitySearch: []
    })
  };

  const fetchImpl = async (url) => {
    if (url.includes('/ok')) return htmlResponse(200, '<table><tr><td>Jane Owner</td></tr></table>');
    if (url.includes('/blocked')) return { ok: false, status: 403, async text() { return 'forbidden'; } };
    if (url.includes('/rec')) return htmlResponse(200, '<table><tr><td>2024-01-01</td></tr></table>');
    return { ok: false, status: 500, async text() { return 'error'; } };
  };

  const out = await gatherPublicRecordIntel(
    { packageKey: 'standard', input: { address: '100 Main St', ownerName: 'Jane Owner' } },
    { fetchImpl, env }
  );

  assert.ok(out.findings.property.length >= 1);
  assert.ok(out.sources.some((s) => s.status === 'blocked'));
  assert.equal(out.sourceHealth.attempted, out.evidence.length);
  assert.ok(out.sourceHealth.blocked >= 1);
});

test('gatherPublicRecordIntel keeps the standard package scoped to property sources', async () => {
  const env = {
    TRACEWORKS_STRICT_SOURCES: 'true',
    PUBLIC_RECORD_SOURCE_CONFIG: JSON.stringify({
      countyProperty: [
        {
          id: 'county_property_demo_html',
          name: 'County Property Search Demo',
          type: 'html',
          request: { urlTemplate: 'https://example.com/property-search?q={owner}', method: 'GET' },
          extraction: {
            itemRegex: '<tr><td>([^<]*)</td></tr>',
            map: { owner: 1 }
          }
        }
      ],
      countyRecorder: [
        {
          id: 'county_recorder_demo_html',
          name: 'County Recorder Demo',
          type: 'html',
          request: { urlTemplate: 'https://example.com/recorder-search?name={owner}' },
          extraction: {
            itemRegex: '<tr><td>([^<]*)</td></tr>',
            map: { recordingDate: 1 }
          }
        }
      ],
      probateIndex: [],
      entitySearch: []
    })
  };

  const fetchImpl = async (url) => {
    if (url.includes('/property-search')) {
      return htmlResponse(200, '<table><tr><td>Jane Owner</td></tr></table>');
    }
    throw new Error(`unexpected fetch: ${url}`);
  };

  const out = await gatherPublicRecordIntel(
    {
      packageKey: 'standard',
      input: { ownerName: 'Jane Owner' }
    },
    { fetchImpl, env }
  );

  assert.deepEqual(out.requestedFamilies, ['countyProperty']);
  assert.deepEqual(out.executedFamilies, ['countyProperty']);
  assert.equal(Array.isArray(out.findings.recorder), false);
});

test('gatherPublicRecordIntel skips sources when the order lacks the required query signal', async () => {
  let fetchCount = 0;
  const env = {
    TRACEWORKS_STRICT_SOURCES: 'true',
    PUBLIC_RECORD_SOURCE_CONFIG: JSON.stringify({
      countyProperty: [
        {
          id: 'county_property_address_only',
          name: 'County Property Address Only',
          type: 'html',
          request: { urlTemplate: 'https://example.com/property-search?q={address}', method: 'GET' },
          extraction: {
            itemRegex: '<tr><td>([^<]*)</td></tr>',
            map: { owner: 1 }
          }
        }
      ],
      countyRecorder: [
        {
          id: 'county_recorder_address_only',
          name: 'County Recorder Address Only',
          type: 'html',
          request: { urlTemplate: 'https://example.com/recorder-search?q={address}', method: 'GET' },
          extraction: {
            itemRegex: '<tr><td>([^<]*)</td></tr>',
            map: { recordingDate: 1 }
          }
        }
      ],
      probateIndex: [],
      entitySearch: []
    })
  };

  const fetchImpl = async () => {
    fetchCount += 1;
    return htmlResponse(200, '<table></table>');
  };

  const out = await gatherPublicRecordIntel(
    {
      packageKey: 'standard',
      input: { ownerName: 'Jane Owner', address: '' }
    },
    { fetchImpl, env }
  );

  assert.equal(fetchCount, 0);
  assert.ok(out.sources.some((source) => source.status === 'skipped'));
  assert.equal(out.sourceHealth.skipped, 1);
});

test('gatherPublicRecordIntel skips county-scoped sources outside their configured jurisdiction', async () => {
  let fetchCount = 0;
  const env = {
    TRACEWORKS_STRICT_SOURCES: 'true',
    PUBLIC_RECORD_SOURCE_CONFIG: JSON.stringify({
      countyProperty: [
        {
          id: 'harris_property_only',
          name: 'Harris County Property Search',
          type: 'html',
          coverage: { states: ['TX'], counties: ['Harris'] },
          request: { urlTemplate: 'https://example.com/property-search?q={owner}', method: 'GET' },
          extraction: {
            itemRegex: '<tr><td>([^<]*)</td></tr>',
            map: { owner: 1 }
          }
        }
      ],
      countyRecorder: [],
      probateIndex: [],
      entitySearch: []
    })
  };

  const fetchImpl = async () => {
    fetchCount += 1;
    return htmlResponse(200, '<table><tr><td>Jane Owner</td></tr></table>');
  };

  const out = await gatherPublicRecordIntel(
    {
      packageKey: 'standard',
      input: { ownerName: 'Jane Owner', county: 'Dallas', state: 'TX' }
    },
    { fetchImpl, env }
  );

  assert.equal(fetchCount, 0);
  assert.equal(out.sourceHealth.skipped, 1);
  assert.ok(out.evidence[0].notes.includes('only covers Harris County in TX'));
});

test('gatherPublicRecordIntel retries transient source failures before succeeding', async () => {
  let attempts = 0;
  const env = {
    TRACEWORKS_STRICT_SOURCES: 'true',
    SOURCE_HTTP_MAX_RETRIES: '1',
    SOURCE_HTTP_RETRY_DELAY_MS: '1',
    PUBLIC_RECORD_SOURCE_CONFIG: JSON.stringify({
      countyProperty: [
        {
          id: 'county_property_retry_html',
          name: 'County Property Retry HTML',
          type: 'html',
          request: { urlTemplate: 'https://example.com/property-search?q={owner}', method: 'GET' },
          extraction: {
            itemRegex: '<tr><td>([^<]*)</td><td>([^<]*)</td><td>([^<]*)</td></tr>',
            map: { owner: 1, address: 2, parcel: 3 }
          }
        }
      ],
      countyRecorder: [
        {
          id: 'county_recorder_address_only',
          name: 'County Recorder Address Only',
          type: 'html',
          request: { urlTemplate: 'https://example.com/recorder-search?q={address}', method: 'GET' },
          extraction: {
            itemRegex: '<tr><td>([^<]*)</td></tr>',
            map: { recordingDate: 1 }
          }
        }
      ],
      probateIndex: [],
      entitySearch: []
    })
  };

  const fetchImpl = async () => {
    attempts += 1;
    if (attempts === 1) return { ok: false, status: 503, async text() { return 'temporary outage'; } };
    return htmlResponse(200, '<table><tr><td>Jane Owner</td><td>100 Main St</td><td>A-1</td></tr></table>');
  };

  const out = await gatherPublicRecordIntel(
    {
      packageKey: 'standard',
      input: { ownerName: 'Jane Owner' }
    },
    { fetchImpl, env }
  );

  assert.equal(attempts, 2);
  assert.equal(out.findings.property.length, 1);
  assert.equal(out.sourceHealth.skipped, 0);
  assert.ok(out.evidence.some((item) => item.attempts === 2));
});
