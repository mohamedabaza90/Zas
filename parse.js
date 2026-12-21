// Reads a ZAS BOQ workbook (sheets BOQ_PH01, BOQ_PH02...) into chapters of items. Used by the page and by the first load.
// Columns: A code, B description, C unit, D quantity, E rate, F total, G notes, H chapter. Hidden rows are not part of the offer.
// m = materials only, l = labour only, b = one inclusive rate that stays unsplit, as in the BOQ. Anything not clearly stated is b.
function kindOf(d) {
  const t = d.replace(/^ب[^-]{2,18}-\s*/, '').trim();
  if (/^(مصنعي|عمالة|العمالة)/.test(t) && !/توريد/.test(t)) return 'l';
  if (/^توريد/.test(t) && !/مصنعي/.test(t) && !/^توريد\s*(و|،|\+)?\s*و?\s*(تركيب|تأسيس|تنفيذ|عمل)/.test(t)) return 'm';
  return 'b';
}
function parseBOQ(X, wb) {
  const out = [], P = wb.Sheets['Project Details'], cell = (s, a) => s && s[a] ? s[a].v : '';
  for (const name of wb.SheetNames.filter(n => /^BOQ_PH\d+/.test(n.trim()))) {
    const ws = wb.Sheets[name], ph = +name.match(/\d+/)[0], rng = X.utils.decode_range(ws['!ref']), rows = ws['!rows'] || [];
    for (let r = rng.s.r; r <= rng.e.r; r++) {
      const v = c => { const x = ws[X.utils.encode_cell({ r, c })]; return x ? x.v : ''; }, code = String(v(0)).trim();
      if (!/^\d\d\.\d{3}$/.test(code) || (rows[r] && rows[r].hidden)) continue;
      const id = ph + '-' + code.slice(0, 2);
      let ch = out.find(x => x.id === id);
      if (!ch) out.push(ch = { id, ph, n: String(v(7) || 'باب ' + code.slice(0, 2)).trim(), items: [] });
      const d = String(v(1)).replace(/[ \t]+/g, ' ').replace(/ ?\r?\n ?/g, '\n').trim(), n = String(v(6) || '').trim();
      const it = { c: code, d, u: String(v(2)).trim(), q: Math.round((+v(3) || 0) * 1000) / 1000, r: +v(4) || 0, n, k: kindOf(d) };
      if (/إلغاء البند/.test(n)) it.x = true;
      ch.items.push(it);
    }
  }
  return { name: String(cell(P, 'C4') || cell(P, 'B4') || ''), client: String(cell(P, 'C3') || cell(P, 'B3') || ''), chapters: out };
}
if (typeof module !== 'undefined') module.exports = { parseBOQ, kindOf };
