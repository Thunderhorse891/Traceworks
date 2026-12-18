function safeArray(value) {
  return Array.isArray(value) ? value : [];
}

export function buildOsintDebug(order) {
  const workflow = order?.workflow_results || {};
  const osint = workflow?.osint || {};
  return {
    caseRef: order?.caseRef || order?.order_id || '',
    packageId: order?.packageId || workflow?.tier || '',
    status: order?.status || '',
    subjectName: order?.subjectName || workflow?.inputs?.subjectName || '',
    county: order?.county || workflow?.inputs?.county || '',
    state: order?.state || workflow?.inputs?.state || '',
    osint: {
      packageId: osint.packageId || '',
      osintCategories: safeArray(osint.osintCategories),
      preferredProviders: safeArray(osint.preferredProviders),
      queryPlan: safeArray(osint.queryPlan),
      providerHealth: safeArray(osint.providerHealth),
      coverage: osint.coverage || null,
      providerNote: osint.providerNote || '',
      repoReferences: safeArray(osint.repoReferences),
      repoCategoryResults: safeArray(osint.repoCategoryResults).map((category) => ({
        categoryId: category.categoryId || '',
        label: category.label || category.categoryId || '',
        preferredProviders: safeArray(category.preferredProviders),
        queryPlan: safeArray(category.queryPlan),
        repoReferences: safeArray(category.repoReferences),
        providerHealth: safeArray(category.providerHealth),
        sourceCount: safeArray(category.sources).length,
        topSources: safeArray(category.sources).slice(0, 5)
      })),
      topSources: safeArray(osint.sources).slice(0, 12)
    }
  };
}

export function buildRepoCategoryPanel(workflow = {}) {
  const osint = workflow.osint;
  if (!osint || !Array.isArray(osint.repoCategoryResults) || !osint.repoCategoryResults.length) return null;

  const items = [];
  for (const category of osint.repoCategoryResults) {
    const repoList = Array.isArray(category.repoReferences) ? category.repoReferences.slice(0, 2).map((repo) => repo.slug || repo.url).filter(Boolean) : [];
    const queryPreview = Array.isArray(category.queryPlan) ? category.queryPlan.slice(0, 2).join(' | ') : '';
    items.push(`${category.label || category.categoryId}: ${Number(category.sources?.length || 0)} cited lead(s); repo references ${repoList.length ? repoList.join(', ') : 'not listed'}; queries ${queryPreview || 'not captured'}.`);
  }

  if (Array.isArray(osint.repoReferences) && osint.repoReferences.length) {
    items.push(`Reference projects only (not executed): ${osint.repoReferences.slice(0, 5).map((repo) => repo.slug || repo.url).filter(Boolean).join(', ')}.`);
  }

  return {
    title: 'Repo-Mapped OSINT Category Runs',
    items
  };
}

export function appendRepoCategoryPanel(report = {}, workflow = {}) {
  const panel = buildRepoCategoryPanel(workflow);
  if (!panel) return report;
  const analysisPanels = Array.isArray(report.analysisPanels) ? report.analysisPanels : [];
  return {
    ...report,
    analysisPanels: [...analysisPanels, panel]
  };
}
