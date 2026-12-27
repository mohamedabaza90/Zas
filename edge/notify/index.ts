// sends what the database queued: phone alerts now, and team email once a mail account is set as secrets (MAIL_USER, MAIL_PASS)
import webpush from "npm:web-push@3.6.7";
import nodemailer from "npm:nodemailer@6.9.16";
const URL_ = Deno.env.get("SUPABASE_URL")!, KEY = Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, SITE = "https://mohamedabaza90.github.io/Zas/";
const rpc = async (f: string, b: unknown) => { const r = await fetch(`${URL_}/rest/v1/rpc/${f}`, { method: "POST", headers: { apikey: KEY, authorization: `Bearer ${KEY}`, "content-type": "application/json" }, body: JSON.stringify(b) }); if (!r.ok) throw new Error(f + " " + r.status); return r.status === 204 ? null : r.json().catch(() => null); };
const esc = (s: string) => String(s ?? "").replace(/[&<>"]/g, (c) => `&#${c.charCodeAt(0)};`);
Deno.serve(async (q) => {
  const hook = q.headers.get("x-hook") || "";
  let w: any; try { w = await rpc("pva_notify_take", { p_hook: hook }); } catch { return new Response("no", { status: 403 }); }
  let v = w.vapid;
  if (!v?.vapid_pub) { const k = webpush.generateVAPIDKeys(); await rpc("pva_notify_done", { p_hook: hook, p: { vapid_pub: k.publicKey, vapid_priv: k.privateKey } }); w = await rpc("pva_notify_take", { p_hook: hook }); v = w.vapid; }
  webpush.setVapidDetails(SITE, v.vapid_pub, v.vapid_priv);
  const push: number[] = [], mail: number[] = [], gone: string[] = []; let sent = 0, err = 0;
  await Promise.all(w.push.map(async (n: any) => { let bad = false;
    for (const s of n.s) try { await webpush.sendNotification(s, JSON.stringify({ id: n.id, t: n.t, b: n.b.slice(0, 700), tab: n.tab, pj: n.pj, u: n.u }), { TTL: 86400, urgency: "high" }); sent++; } catch (e: any) { if (e?.statusCode === 404 || e?.statusCode === 410) gone.push(s.endpoint); else { err++; bad = true; } }
    if (!bad) push.push(n.id); }));
  const user = Deno.env.get("MAIL_USER"), pass = Deno.env.get("MAIL_PASS"); let mails = 0;
  if (user && pass && w.mail.length) { const t = nodemailer.createTransport({ host: Deno.env.get("MAIL_HOST") || "smtp.gmail.com", port: 465, secure: true, auth: { user, pass } });
    for (const m of w.mail) try { await t.sendMail({ from: `"ZAS Innovation" <${user}>`, to: m.email, subject: m.l.length === 1 ? m.l[0].t : `ZAS: ${m.l.length} حاجات محتاجة متابعتك`, html: `<div dir="rtl" style="font:16px/1.7 Tahoma,Arial,sans-serif;color:#101719"><p>أهلًا ${esc(m.name)}،</p>${m.l.map((x: any) => `<p><b>${esc(x.t)}</b><br>${esc(x.b).replace(/\n/g, "<br>")}</p>`).join("")}<p><a href="${SITE}">افتح النظام</a></p></div>` }); mail.push(...m.ids); mails++; } catch { err++; } }
  await rpc("pva_notify_done", { p_hook: hook, p: { push, mail, gone } });
  return Response.json({ sent, mails, gone: gone.length, err });
});
