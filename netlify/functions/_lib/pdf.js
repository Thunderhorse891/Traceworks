// Printable text companion to the UTF-8 reports. Use WinAnsi in the standard
// Courier font, spelling out otherwise unsupported code points to avoid silently
// dropping or replacing characters in case numbers and names.
const specials = '€\u0000‚ƒ„…†‡ˆ‰Š‹Œ\u0000Ž\u0000\u0000‘’“”•–—˜™š›œ\u0000žŸ';

function printable(line) {
  return Array.from(line, (char) => {
    const code = char.codePointAt(0);
    if ((code >= 32 && code <= 126) || (code >= 160 && code <= 255)) return char;
    if (code === 9) return '    ';
    const index = specials.indexOf(char);
    if (index !== -1 && code !== 0) return String.fromCharCode(128 + index);
    return '[U+' + code.toString(16).toUpperCase().padStart(4, '0') + ']';
  }).join('');
}

function escapePdfText(input) {
  return input.replace(/[\\()]/g, '\\$&');
}

export function reportTextToPdfBuffer(text) {
  const lines = String(text || '').split(/\r\n?|\n/).flatMap((line) =>
    printable(line).match(/.{1,92}/g) || ['']
  );

  const pageSize = 56;
  const pageCount = Math.ceil(lines.length / pageSize);
  const pageRefs = Array.from({ length: pageCount }, (_, i) => (4 + 2 * i) + ' 0 R');
  const objects = [
    '<< /Type /Catalog /Pages 2 0 R >>',
    `<< /Type /Pages /Kids [${pageRefs.join(' ')}] /Count ${pageCount} >>`,
    '<< /Type /Font /Subtype /Type1 /BaseFont /Courier /Encoding /WinAnsiEncoding >>'
  ];

  for (let i = 0; i < pageCount; i++) {
    const page = lines.slice(i * pageSize, (i + 1) * pageSize);
    const stream = [
      'BT', '/F1 9.5 Tf', '44 744 Td', '12 TL',
      ...page.map((line) => `(${escapePdfText(line)}) Tj T*`),
      'ET', 'BT', '/F1 8 Tf', '44 36 Td', `(TraceWorks   ${i + 1} / ${pageCount}) Tj`, 'ET'
    ].join('\n');
    objects.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> >> /Contents ${5 + i * 2} 0 R >>`);
    objects.push(`<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`);
  }

  // Every character is a single byte once encoded as latin1.
  let pdf = '%PDF-1.4\n';
  const offsets = [];
  for (const [index, body] of objects.entries()) {
    offsets.push(pdf.length);
    pdf += `${index + 1} 0 obj\n${body}\nendobj\n`;
  }
  const xrefStart = pdf.length;
  pdf += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (const offset of offsets) pdf += `${String(offset).padStart(10, '0')} 00000 n \n`;
  pdf += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefStart}\n%%EOF`;
  return Buffer.from(pdf, 'latin1');
}
