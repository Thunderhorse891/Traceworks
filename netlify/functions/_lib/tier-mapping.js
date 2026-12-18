export const REPORT_TIER = {
  STANDARD_REPORT: 'STANDARD_REPORT',
  OWNERSHIP_ENCUMBRANCE_REPORT: 'OWNERSHIP_ENCUMBRANCE_REPORT',
  PROBATE_HEIRSHIP_REPORT: 'PROBATE_HEIRSHIP_REPORT',
  ASSET_NETWORK_REPORT: 'ASSET_NETWORK_REPORT',
  COMPREHENSIVE_REPORT: 'COMPREHENSIVE_REPORT'
};

// Maps canonical package IDs (from packages.js) to internal tier enum values.
const PACKAGE_TO_TIER = {
  standard: REPORT_TIER.STANDARD_REPORT,
  ownership_encumbrance: REPORT_TIER.OWNERSHIP_ENCUMBRANCE_REPORT,
  probate_heirship: REPORT_TIER.PROBATE_HEIRSHIP_REPORT,
  asset_network: REPORT_TIER.ASSET_NETWORK_REPORT,
  comprehensive: REPORT_TIER.COMPREHENSIVE_REPORT
};

export function resolveReportTier({ packageId }) {
  if (Object.hasOwn(PACKAGE_TO_TIER, packageId)) return PACKAGE_TO_TIER[packageId];
  throw new Error('Unknown report type: ' + packageId);
}
