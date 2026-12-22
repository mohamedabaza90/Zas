// Reads a ZAS BOQ workbook (sheets BOQ_PH01, BOQ_PH02...) into chapters of items. Used by the page and by the first load.
// Columns: A code, B description, C unit, D quantity, E rate, F total, G notes, H chapter. Hidden rows are not part of the offer.
// m = materials only, l = labour only, b = one inclusive rate that stays unsplit, as in the BOQ. Anything not clearly stated is b.
function kindOf(d) {
  const t = d.replace(/^ب[^-]{2,18}-\s*/, '').trim();
  if (/^(مصنعي|عمالة|العمالة)/.test(t) && !/توريد/.test(t)) return 'l';
  if (/^توريد/.test(t) && !/مصنعي/.test(t) && !/^توريد\s*(و|،|\+)?\s*و?\s*(تركيب|تأسيس|تنفيذ|عمل)/.test(t)) return 'm';
  return 'b';
}
// The other layout: a "Plan vs Actual" workbook, one sheet per chapter with the header row (كود البند in V, البند in U, الوحدة S, الكمية R, خامات Q, مصنعيات P, إجمالي O, ملاحظات D).
// The price column says materials or labour; a note "شامل التوريد والتركيب" makes it one inclusive rate. Stages come from the sheet name.
function parsePVA(X, wb) {
  const out = [], first = wb.Sheets[wb.SheetNames[0]], cell = (s, a) => s && s[a] && s[a].v != null ? s[a].v : '', STG = { 'م1': 1, 'م2': 2, 'م3': 3, 'جاردن': 4, 'أثاث': 5 };
  let project = '', client = '', total = null, fee = null;
  for (let r = 1; r <= 100; r++) { const t = String(cell(first, 'D' + r)).trim(); if (t === 'Client Name:') client = String(cell(first, 'H' + r)).trim(); if (t === 'Project:') project = String(cell(first, 'H' + r)).trim(); const o = String(cell(first, 'O' + r)).trim(); if (o === 'إجمالي جميع الأقسام') total = +cell(first, 'M' + r); if (o === 'نسبة الإشراف') fee = +cell(first, 'N' + r) || null }
  wb.SheetNames.forEach((name, no) => {
    const ws = wb.Sheets[name]; if (!ws['!ref']) return; const end = X.utils.decode_range(ws['!ref']).e.r + 1; let h = 0;
    for (let r = 1; r <= Math.min(end, 40) && !h; r++) if (String(cell(ws, 'V' + r)).trim() === 'كود البند' && String(cell(ws, 'O' + r)).trim() === 'Planned Cost') h = r;
    if (!h) return;
    const ph = STG[name.split('-')[0].trim()] || 9, ch = { id: ph + '-' + no, ph, n: String(cell(ws, 'D' + (h - 2)) || name).replace(/^\d+\s*-\s*/, '').trim(), items: [] };
    for (let r = h + 2; r <= end; r++) {
      if (/الإضافية/.test(String(cell(ws, 'D' + r)))) break;
      const c = String(cell(ws, 'V' + r)).trim(); if (!/^\d\d\.\d{3}$/.test(c)) continue;
      const m = +cell(ws, 'Q' + r) || 0, l = +cell(ws, 'P' + r) || 0, n = String(cell(ws, 'D' + r)).trim(), q = Math.round((+cell(ws, 'R' + r) || 0) * 1e10) / 1e10;
      if (Math.abs(q * (m + l) - (+cell(ws, 'O' + r) || 0)) > 0.02) throw new Error('إجمالي البند ' + c + ' في شيت ' + name + ' مش مطابق للكمية × السعر');
      ch.items.push({ c, d: String(cell(ws, 'U' + r)).replace(/[ \t]+/g, ' ').replace(/ ?\r?\n ?/g, '\n').trim(), u: String(cell(ws, 'S' + r)).trim(), q, r: m + l, n, k: (m && l) || /شامل التوريد والتركيب/.test(n) ? 'b' : l ? 'l' : 'm' });
    }
    if (ch.items.length) out.push(ch);
  });
  const sum = out.reduce((a, c) => a + c.items.reduce((b, i) => b + i.q * i.r, 0), 0);
  if (total != null && Math.abs(sum - total) > 1) throw new Error('مجموع البنود مش مطابق لإجمالي الملف');
  return { name: project, client, fee, chapters: out };
}
function parseBOQ(X, wb) {
  if (!wb.SheetNames.some(n => /^BOQ_PH\d+/.test(n.trim()))) return parsePVA(X, wb);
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
