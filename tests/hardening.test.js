import test from 'node:test';
import assert from 'node:assert/strict';
import {
  buildInputCriteria,
  normalizeResearchPayload,
  resolveInvestigationInput,
  validateResearchPayload
} from '../netlify/functions/_lib/validation.js';

test('validation normalizes profile URL and validates URL', () => {
  const payload = normalizeResearchPayload({
    packageId: 'standard',
    companyName: 'John Doe',
    county: 'Harris',
    websiteProfile: 'example.com',
    goals: 'Locate'
  });
  assert.equal(payload.website, 'https://example.com');
  assert.equal(validateResearchPayload(payload).length, 0);

  const bad = normalizeResearchPayload({ ...payload, websiteProfile: '://bad url' });
  assert.ok(validateResearchPayload(bad).some((e) => e.includes('URL is invalid')));
});

test('probate intake requires a secondary identifier for precision', () => {
  const payload = normalizeResearchPayload({
    packageId: 'probate_heirship',
    subjectName: 'Jane Doe',
    county: 'Harris'
  });

  assert.ok(validateResearchPayload(payload).some((e) => e.includes('additional identifier')));
});

test('validation blocks prohibited screening and harassment purposes', () => {
  const screeningPayload = normalizeResearchPayload({
    packageId: 'standard',
    subjectName: 'Jane Doe',
    county: 'Harris',
    goals: 'Run a tenant screening background check before lease approval'
  });

  const harassmentPayload = normalizeResearchPayload({
    packageId: 'standard',
    subjectName: 'Jane Doe',
    county: 'Harris',
    requestedFindings: 'Help me find my ex so I can stalk them'
  });

  assert.ok(validateResearchPayload(screeningPayload).some((e) => e.includes('tenant screening')));
  assert.ok(validateResearchPayload(harassmentPayload).some((e) => e.includes('stalking')));
});

test('input criteria preserves structured investigation seeds', () => {
  const payload = normalizeResearchPayload({
    packageId: 'asset_network',
    subjectName: 'Mercer Holdings LLC',
    subjectType: 'entity',
    county: 'Harris',
    state: 'tx',
    lastKnownAddress: '100 Main St, Houston, TX',
    parcelId: 'P-100',
    alternateNames: 'Mercer Holdings, Mercer Family Trust',
    subjectPhone: '(555) 111-2222',
    requestedFindings: 'Find related parcels, verify recorder hits',
    goals: 'Collections enforcement'
  });

  const criteria = buildInputCriteria(payload);
  assert.deepEqual(criteria.alternateNames, ['Mercer Holdings', 'Mercer Family Trust']);
  assert.equal(criteria.subjectType, 'entity');
  assert.ok(criteria.searchSeeds.includes('P-100'));
  assert.ok(criteria.searchSeeds.includes('100 Main St, Houston, TX'));
});

test('resolveInvestigationInput merges legacy order fields without losing structure', () => {
  const criteria = resolveInvestigationInput({
    subjectName: 'Jordan Mercer',
    county: 'Harris',
    state: 'TX',
    website: 'https://example.org/profile',
    input_criteria: {
      lastKnownAddress: '123 Main St',
      alternateNames: ['J. Mercer'],
      requestedFindings: 'Locate related parcels'
    }
  });

  assert.equal(criteria.subjectName, 'Jordan Mercer');
  assert.equal(criteria.lastKnownAddress, '123 Main St');
  assert.ok(criteria.alternateNames.includes('J. Mercer'));
});
