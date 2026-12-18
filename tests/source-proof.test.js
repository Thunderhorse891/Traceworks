import test from 'node:test';
import assert from 'node:assert/strict';

import { runSourceProof } from '../netlify/functions/_lib/source-proof.js';

test('runSourceProof returns coverage details when coverage is not ready', async () => {
  const result = await runSourceProof({
    packageId: 'standard',
    subjectName: 'Jane Owner',
    county: 'Dallas',
    state: 'TX'
  }, {
    deps: {
      assessSourceProofGateImpl: () => ({
        launchReady: false,
        launchMessage: 'Coverage is not ready for Dallas County, TX.',
        launchBlockingAreas: ['jurisdiction'],
        launchBlockingDetails: [{ id: 'countyProperty_coverage', label: 'County property coverage', detail: 'No in-scope sources.' }],
        orderCoverage: { locationLabel: 'Dallas County, TX' }
      })
    }
  });

  assert.equal(result.ok, false);
  assert.equal(result.launchBlocked, true);
  assert.equal(result.blockingAreas[0], 'jurisdiction');
});

test('runSourceProof summarizes live provider and public-record output', async () => {
  const result = await runSourceProof({
    packageId: 'ownership_encumbrance',
    subjectName: 'Jane Owner',
    county: 'Harris',
    state: 'TX',
    allowOpenWeb: true,
    lastKnownAddress: '123 Main St'
  }, {
    deps: {
      assessSourceProofGateImpl: () => ({
        launchReady: true,
        manualReviewLikely: false,
        manualReviewDetails: [],
        orderCoverage: { locationLabel: 'Harris County, TX' }
      }),
      gatherOsintImpl: async () => ({
        coverage: {
          totalSources: 5,
          totalOpenWebSources: 2,
          totalStructuredEvidence: 3,
          distinctDomains: 2,
          providersWithHits: 2
        },
        providerHealth: [
          { provider: 'duckduckgo', hitCount: 1, ok: true },
          { provider: 'firecrawl', hitCount: 1, ok: true }
        ],
        providerNote: 'Open-web and structured sources both returned cited results.',
        sources: [
          { domain: 'example.com', provider: 'duckduckgo' },
          { domain: 'records.example', provider: 'firecrawl' }
        ],
        publicRecords: {
          requestedFamilies: ['countyProperty', 'countyRecorder'],
          executedFamilies: ['countyProperty', 'countyRecorder'],
          sourceHealth: { attempted: 3, found: 2, blocked: 0, skipped: 0, error: 0 },
          gaps: []
        }
      })
    }
  });

  assert.equal(result.ok, true);
  assert.equal(result.summary.totalStructuredEvidence, 3);
  assert.equal(result.summary.providersWithHits, 2);
  assert.equal(result.topSources.length, 2);
  assert.equal(result.orderCoverage.locationLabel, 'Harris County, TX');
});

test('runSourceProof can run a structured-only research plan', async () => {
  const result = await runSourceProof({
    packageId: 'standard',
    subjectName: 'Jane Owner',
    county: 'Harris',
    state: 'TX'
  }, {
    deps: {
      assessSourceProofGateImpl: () => ({
        launchReady: true,
        launchBlockingAreas: [],
        launchBlockingDetails: [],
        manualReviewLikely: false,
        manualReviewDetails: [],
        orderCoverage: { locationLabel: 'Harris County, TX' }
      }),
      gatherOsintImpl: async () => ({
        coverage: {
          totalSources: 1,
          totalOpenWebSources: 0,
          totalStructuredEvidence: 1,
          distinctDomains: 1,
          providersWithHits: 1
        },
        providerHealth: [{ provider: 'public-records', hitCount: 1, ok: true }],
        providerNote: 'Proof still ran.',
        sources: [{ domain: 'records.example', provider: 'public-records' }],
        publicRecords: {
          requestedFamilies: ['countyProperty'],
          executedFamilies: ['countyProperty'],
          sourceHealth: { attempted: 1, found: 1, blocked: 0, skipped: 0, error: 0 },
          gaps: []
        }
      })
    }
  });

  assert.equal(result.ok, true);
  assert.equal(result.summary.totalStructuredEvidence, 1);
  assert.equal(result.providerNote, 'Proof still ran.');
});

test('missing jurisdiction coverage stops source requests before transmitting a query', async () => {
  let requests = 0;
  const result = await runSourceProof({
    packageId: 'standard',
    subjectName: 'Dana Example',
    county: 'Dallas',
    state: 'TX',
    allowOpenWeb: true
  }, {
    env: { PUBLIC_RECORD_SOURCE_CONFIG: JSON.stringify({ countyProperty: [] }) },
    fetchImpl: async () => { requests += 1; return { ok: false, status: 404 }; }
  });

  assert.equal(result.ok, false);
  assert.equal(result.launchBlocked, true);
  assert.equal(requests, 0);
});

test('a valid proof runs only its configured record search without explicit open-web approval', async () => {
  const urls = [];
  const env = {
    PUBLIC_RECORD_SOURCE_CONFIG: JSON.stringify({
      probateIndex: [{
        id: 'test_probate',
        name: 'County Probate Index',
        type: 'json',
        request: { urlTemplate: 'https://records.example/probate?q={decedent}' },
        extraction: { itemsPath: 'cases', map: { caseNumber: 'id' } }
      }]
    })
  };
  for (const allowOpenWeb of [undefined, false, 'false']) {
    urls.length = 0;
    const result = await runSourceProof({
      packageId: 'probate_heirship',
      subjectName: 'Dana Example',
      county: 'Travis',
      state: 'TX',
      deathYear: '2020',
      allowOpenWeb
    }, {
      env,
      fetchImpl: async url => {
        urls.push(new URL(url));
        return { ok: true, status: 200, text: async () => '{"cases":[{"id":"A123"}]}' };
      }
    });

    assert.equal(result.ok, true);
    assert.equal(result.summary.totalOpenWebSources, 0);
    assert.equal(result.summary.totalStructuredEvidence, 1);
    assert.deepEqual(urls.map(url => url.hostname), ['records.example']);
    assert.equal(urls[0].searchParams.get('q'), 'Dana Example');
  }
});
