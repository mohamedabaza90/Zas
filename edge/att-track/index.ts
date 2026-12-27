// Receives location points from the Traccar Client app (form POST) and hands them to the database, which keeps only those between check-in and check-out.
// Deploy with verify_jwt = false: the app cannot send a login, so each phone is known by its own secret id.
import { createClient } from "npm:@supabase/supabase-js@2.45.4";
const db = createClient(Deno.env.get("SUPABASE_URL")!, Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")!, { auth: { persistSession: false } });
const num = (v: string | null) => (v === null || v === "" || !Number.isFinite(+v) ? null : +v);
Deno.serve(async (req) => {
  if (req.method !== "POST") return new Response("method", { status: 405 });
  if (+(req.headers.get("content-length") ?? 0) > 4096) return new Response("too large", { status: 413 });
  const f = new URLSearchParams((await req.text()).slice(0, 4096));
  const id = f.get("id") ?? "", lat = num(f.get("lat")), lng = num(f.get("lon")), t = num(f.get("timestamp"));
  // Anything that is not a usable point still gets 200, or the app would keep resending it and block the points behind it.
  if (!/^[A-Z2-9]{32}$/.test(id) || lat === null || lng === null || t === null || t < 1e9 || t > 1e11) return new Response("ignored");
  const { error } = await db.rpc("pva_att_point", { p_token: id, p_lat: lat, p_lng: lng, p_at: new Date(t * 1000).toISOString(), p_acc: num(f.get("accuracy")), p_batt: num(f.get("batt")) });
  if (error) { console.error(error.code, error.message); return new Response("retry", { status: 503 }); }
  return new Response("ok");
});
