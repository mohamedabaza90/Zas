-- Runs after attendance-worker.sql. Drivers have no hours and no buttons: they agree once, and the app records their route
-- inside a stated window. When the signal drops they get a phone alert.
begin;

-- The window is what the person agreed to. Changing it stops recording until they agree to the new one.
create table public.pva_att_free(email text primary key references public.pva_staff(email) on update cascade on delete cascade,
 starts time not null default '08:00', ends time not null default '18:00' check(ends>starts), days int[] not null default '{1,2,3,4,6,7}', agreed text, agreed_at timestamptz);
comment on column public.pva_att_free.days is 'ISO weekdays: 1 Monday to 7 Sunday';
alter table public.pva_att_free enable row level security; revoke all on public.pva_att_free from anon,authenticated;
alter table public.pva_att add column auto boolean not null default false;
comment on column public.pva_att.auto is 'A driver day opened by the first signal: in and out are the first and last signals, not buttons.';
create unique index pva_att_auto on public.pva_att(user_id,day) where auto;

create function priv.att_win(f public.pva_att_free) returns text language sql stable set search_path to '' as $$ select f.starts||'-'||f.ends||'/'||array_to_string(f.days,',') $$;
create function priv.att_on(f public.pva_att_free,t timestamptz) returns boolean language sql stable set search_path to '' as
$$ select coalesce(f.agreed=priv.att_win(f) and t>=f.agreed_at,false) and extract(isodow from l)::int=any(f.days) and l::time>=f.starts and l::time<f.ends from (select t at time zone 'Africa/Cairo' l) z $$;

create function priv.att_driver(f public.pva_att_free) returns jsonb language sql stable set search_path to '' as $$
 select jsonb_build_object('win',priv.att_win(f),'s',to_char(f.starts,'HH24:MI'),'e',to_char(f.ends,'HH24:MI'),'days',f.days,'agreed',coalesce(f.agreed=priv.att_win(f),false),'on',priv.att_on(f,now()),
  'linked',exists(select 1 from public.pva_att_people x where x.user_id=s.user_id and x.token_hash is not null),'push',exists(select 1 from public.pva_push x where x.email=f.email),
  'last',(select max(x.at) from public.pva_att_points x join public.pva_att a on a.id=x.att_id where a.user_id=s.user_id))
 from public.pva_staff s where s.email=f.email $$;

create or replace function public.pva_att_point(p_token text,p_lat double precision,p_lng double precision,p_at timestamptz,p_acc real default null,p_batt real default null) returns boolean language plpgsql security definer set search_path to '' as $$
declare v record; i bigint; f public.pva_att_free; begin
 select s.user_id,s.name,s.email into v from public.pva_att_people x join public.pva_staff s on s.user_id=x.user_id and s.active where x.token_hash=encode(sha256(convert_to(p_token,'UTF8')),'hex');
 if v.user_id is null or p_at>now()+interval '5 minutes' or p_lat not between -90 and 90 or p_lng not between -180 and 180 then return false; end if;
 select * into f from public.pva_att_free where email=v.email;
 if f.email is not null then
  if not priv.att_on(f,p_at) or coalesce(p_acc,0)>100 then return false; end if;
  insert into public.pva_att(user_id,name,day,in_at,in_lat,in_lng,in_acc,out_at,out_lat,out_lng,out_acc,auto) values(v.user_id,v.name,(p_at at time zone 'Africa/Cairo')::date,p_at,p_lat,p_lng,coalesce(p_acc,0),p_at,p_lat,p_lng,coalesce(p_acc,0),true) on conflict(user_id,day) where auto do nothing;
  select id into i from public.pva_att where user_id=v.user_id and auto and day=(p_at at time zone 'Africa/Cairo')::date for update;
  update public.pva_att set in_at=p_at,in_lat=p_lat,in_lng=p_lng,in_acc=coalesce(p_acc,0) where id=i and p_at<in_at;
  update public.pva_att set out_at=p_at,out_lat=p_lat,out_lng=p_lng,out_acc=coalesce(p_acc,0) where id=i and p_at>out_at;
 else
  select s.id into i from public.pva_att s where s.user_id=v.user_id and not s.auto and p_at>=s.in_at and p_at<=priv.att_end(s)+case when s.out_at is null then interval '5 minutes' else interval '0' end order by s.in_at desc limit 1;
 end if;
 if i is null then return false; end if;
 insert into public.pva_att_points values(i,p_at,p_lat,p_lng,p_acc,p_batt) on conflict do nothing; return true;
end $$;

-- One alert for each silence of an hour or more, inside the window only. A parked iPhone can go quiet too, so the text says "no signal", not "you switched it off".
create function priv.att_alert() returns void language sql set search_path to '' as $$
 select priv.note(array[z.email],'track',extract(epoch from z.last)::bigint::text,'التتبع محتاجك','مفيش إشارة من الساعة '||to_char(z.last at time zone 'Africa/Cairo','HH24:MI')||'. دوس هنا وشغّل التتبع تاني.','attend',null,false)
 from (select f.email,greatest((priv.att_driver(f)->>'last')::timestamptz,f.agreed_at,((now() at time zone 'Africa/Cairo')::date+f.starts) at time zone 'Africa/Cairo',(select x.track_at from public.pva_att_people x where x.user_id=s.user_id)) last
  from public.pva_att_free f join public.pva_staff s on s.email=f.email and s.active where priv.att_on(f,now())) z where z.last<now()-interval '1 hour' $$;
select cron.schedule('zas-att-alert','*/10 * * * *','select priv.att_alert()');

-- Small changes to functions that exist already. Stops if the text it expects is not there exactly once.
do $do$
declare e record; d text; begin
 for e in select * from (values
  (1,'priv.shift(uuid)','f.role<>''admin''','f.role<>''admin'' and not exists(select 1 from public.pva_att_free x where x.email=f.email)'),
  (2,'priv.att_month(text,date)','cross join lateral priv.shift(f.user_id) h','left join lateral priv.shift(f.user_id) h on true'),
  (3,'priv.att_row(public.pva_att)','''fix'',s.out_fix,','''fix'',s.out_fix,''auto'',s.auto,'),
  (4,'priv.att_week(date)','''km'',p.km,','''km'',p.km,''free'',not exists(select 1 from priv.shift(p.user_id)),'),
  (5,'priv.att_report(date)','from public.pva_staff f where f.active and f.role<>''admin'' and not exists(','from public.pva_staff f where f.active and f.role<>''admin'' and not exists(select 1 from public.pva_att_free x where x.email=f.email) and not exists('),
  (6,'priv.att_report(date)','''free'',(select','''team'',(select coalesce(jsonb_agg(jsonb_build_object(''e'',f.email,''n'',f.name,''on'',f.user_id is not null,''d'',(select priv.att_driver(x) from public.pva_att_free x where x.email=f.email)) order by f.name),''[]'') from public.pva_staff f where f.active and f.role<>''admin''),''free'',(select'),
  (7,'public.pva_att(text,jsonb)','elsif p_kind=''reset'' then','elsif p_kind=''driver'' then if (p->>''on'')::boolean then insert into public.pva_att_free(email) select email from public.pva_staff where email=p->>''e'' and role<>''admin'' on conflict do nothing; else delete from public.pva_att_free where email=p->>''e''; end if;
  elsif p_kind=''reset'' then'),
  (8,'public.pva_att(text,jsonb)','declare w record;','declare w record; fr public.pva_att_free;'),
  (9,'public.pva_att(text,jsonb)','if p_kind in(''in'',''link'',''consent'') then','select * into fr from public.pva_att_free where email=w.email;
 if fr.email is not null then
  if p_kind=''agree'' then if p->>''win'' is distinct from priv.att_win(fr) then raise exception ''المواعيد اتغيرت. اقراها تاني ووافق''; end if; update public.pva_att_free set agreed=priv.att_win(fr),agreed_at=now() where email=fr.email returning * into fr;
  elsif p_kind=''link'' and fr.agreed is distinct from priv.att_win(fr) then raise exception ''وافق الأول''; elsif p_kind not in(''link'',''state'',''consent'') then raise exception ''إجراء غير معروف''; end if;
 end if;
 if p_kind in(''in'',''link'',''consent'',''agree'') then'),
  (10,'public.pva_att(text,jsonb)','elsif p_kind not in(''state'',''consent'') then','elsif p_kind not in(''state'',''consent'') and not(p_kind=''agree'' and fr.email is not null) then'),
  (11,'public.pva_att(text,jsonb)','-- A person sees where','if fr.email is not null then return jsonb_build_object(''admin'',false,''name'',w.name,''driver'',priv.att_driver(fr)); end if;
 -- A person sees where')) v(n,f,a,b) order by n
 loop
  d:=pg_get_functiondef(e.f::regprocedure);
  if (length(d)-length(replace(d,e.a,'')))/length(e.a)<>1 then raise exception 'patch % did not match once in %',e.n,e.f; end if;
  execute replace(d,e.a,e.b);
 end loop; end $do$;

revoke execute on function priv.att_win(public.pva_att_free),priv.att_on(public.pva_att_free,timestamptz),priv.att_driver(public.pva_att_free),priv.att_alert() from public,anon,authenticated;
commit;
