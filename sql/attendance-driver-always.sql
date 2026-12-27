-- Runs after attendance-driver.sql. The owner's decision, 27 Dec 2026: a driver is recorded all day, every day.
-- The driver still agrees first, to a text that says so, and can stop from the page. Management sees that they stopped.
begin;
alter table public.pva_att_free alter column starts set default '00:00', alter column ends set default '24:00', alter column days set default '{1,2,3,4,5,6,7}', add column stopped_at timestamptz;
comment on column public.pva_att_free.stopped_at is 'Set when the driver stops the recording, cleared when they agree again.';

-- Alerts go out between 9 am and 9 pm only. Silence is counted from 8 am at the earliest, so a van parked overnight does not ring at dawn.
create or replace function priv.att_alert() returns void language sql set search_path to '' as $$
 select priv.note(array[z.email],'track',extract(epoch from z.last)::bigint::text,'التتبع محتاجك','مفيش إشارة من الساعة '||to_char(z.last at time zone 'Africa/Cairo','HH24:MI')||'. دوس هنا وشغّل التتبع تاني.','attend',null,false)
 from (select f.email,greatest((priv.att_driver(f)->>'last')::timestamptz,f.agreed_at,((now() at time zone 'Africa/Cairo')::date+greatest(f.starts,'08:00')) at time zone 'Africa/Cairo',(select x.track_at from public.pva_att_people x where x.user_id=s.user_id)) last
  from public.pva_att_free f join public.pva_staff s on s.email=f.email and s.active where priv.att_on(f,now())) z
 where z.last<now()-interval '1 hour' and extract(hour from now() at time zone 'Africa/Cairo')<21 $$;

do $do$
declare e record; d text; begin
 for e in select * from (values
  (1,'priv.att_driver(public.pva_att_free)','''on'',priv.att_on(f,now()),','''on'',priv.att_on(f,now()),''stopped'',f.stopped_at,'),
  (2,'public.pva_att(text,jsonb)','set agreed=priv.att_win(fr),agreed_at=now() where email=fr.email returning * into fr;','set agreed=priv.att_win(fr),agreed_at=now(),stopped_at=null where email=fr.email returning * into fr;
  elsif p_kind=''stop'' then update public.pva_att_free set agreed=null,stopped_at=now() where email=fr.email returning * into fr;'),
  (3,'public.pva_att(text,jsonb)','not(p_kind=''agree'' and fr.email is not null)','not(p_kind in(''agree'',''stop'') and fr.email is not null)')) v(n,f,a,b) order by n
 loop
  d:=pg_get_functiondef(e.f::regprocedure);
  if (length(d)-length(replace(d,e.a,'')))/length(e.a)<>1 then raise exception 'patch % did not match once in %',e.n,e.f; end if;
  execute replace(d,e.a,e.b);
 end loop; end $do$;
commit;
