// Research templates shared by the source planner and report builder.
export const PACKAGES = {
  standard: {
    id: 'standard',
    name: 'Standard Property Snapshot',
    openWebEnabled: false,
    sections: [
      'County Appraisal Property Search',
      'Owner, Address, and Property Identifier Cross-Check',
      'Source Trace and Discrepancy Notes'
    ],
    osintCategories: []
  },
  ownership_encumbrance: {
    id: 'ownership_encumbrance',
    name: 'Ownership & Encumbrance Intelligence Report',
    sections: [
      'County Appraisal District Lookup',
      'County Clerk Deed Index',
      'Grantor-Grantee Index',
      'Mortgage / Trust Deed Index',
      'Chain-of-Title Continuity Analysis'
    ],
    osintCategories: ['appraisal_district', 'business_registry', 'code_enforcement', 'archived_snapshots']
  },
  probate_heirship: {
    id: 'probate_heirship',
    name: 'Probate & Heirship Investigation Report',
    sections: [
      'Obituary Index',
      'Probate Case Index',
      'Licensed People Association Lookup',
      'Heir Candidate Scoring'
    ],
    osintCategories: ['probate', 'obituary', 'people_search', 'voter_files', 'jail', 'archived_snapshots']
  },
  asset_network: {
    id: 'asset_network',
    name: 'Asset & Property Network Report',
    sections: [
      'County Appraisal District Lookup',
      'Tax Collector / Assessment Record',
      'Parcel GIS Lookup',
      'County Clerk Deed Index',
      'Grantor-Grantee Index',
      'Chain-of-Title Continuity Analysis'
    ],
    osintCategories: ['appraisal_district', 'business_registry', 'people_search', 'code_enforcement', 'voter_files', 'archived_snapshots']
  },
  comprehensive: {
    id: 'comprehensive',
    name: 'Comprehensive Investigative Report',
    sections: [
      'County Appraisal District Lookup',
      'Tax Collector / Assessment Record',
      'Parcel GIS Lookup',
      'County Clerk Deed Index',
      'Grantor-Grantee Index',
      'Mortgage / Trust Deed Index',
      'Chain-of-Title Continuity Analysis',
      'Obituary Index',
      'Probate Case Index',
      'Licensed People Association Lookup',
      'Heir Candidate Scoring',
      'Cross-Source Discrepancy Analysis',
      'Confidence Matrix',
      'Recommended Next Steps'
    ],
    osintCategories: ['appraisal_district', 'probate', 'business_registry', 'obituary', 'people_search', 'voter_files', 'code_enforcement', 'jail', 'archived_snapshots']
  }
};

export function getPackage(packageId) {
  return Object.hasOwn(PACKAGES, packageId) ? PACKAGES[packageId] : null;
}

export const VALID_PACKAGE_IDS = Object.keys(PACKAGES);
export const PACKAGE_LIST = Object.values(PACKAGES);
