// Treat all provider and imported citation strings as untrusted input.
export function renderSourceUrl(raw, escapeHtml) {
  const value = String(raw || '').trim();
  if (!value) return '<strong>Not captured</strong>';
  const text = escapeHtml(value);
  if (/^https?:\/\//i.test(value) && !/[\s\\]/.test(value) && URL.canParse(value)) {
    const url = new URL(value);
    if (!url.username && !url.password && url.hostname) {
      return `<a href="${escapeHtml(url.href)}" target="_blank" rel="noreferrer noopener">${text}</a>`;
    }
  }
  return `<strong>${text}</strong>`;
}
