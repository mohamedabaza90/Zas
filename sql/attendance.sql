-- Attendance and work-day tracking for Plan vs Actual. Adds new objects only; nothing existing is changed.
-- Access goes through the functions only: the tables have RLS on, no policies and no grants for anon/authenticated.
begin;

create table public.pva_att_sites(
 id bigint generated always as identity primary key,
 project_id text not null references public.pva_projects(id) on delete cascade,
 lat double precision not null check(lat between -90 and 90), lng double precision not null check(lng between -180 and 180), acc real not null,
 starts time not null, ends time not null, radius int not null default 200 check(radius between 50 and 2000),
 st text not null default 'wait' check(st in('wait','ok','no','old')),
 by_user uuid not null, by_name text not null, at timestamptz not null default now(), ok_at timestamptz);
create unique index pva_att_sites_live on public.pva_att_sites(project_id,st) where st in('wait','ok');

create table public.pva_att_people(user_id uuid primary key references auth.users(id) on delete cascade, consent_at timestamptz not null default now(), track_at timestamptz, token_hash text unique);

create table public.pva_att(
 id bigint generated always as identity primary key, user_id uuid not null, name text not null,
 project_id text references public.pva_projects(id) on delete cascade, day date not null,
 in_at timestamptz not null default now(), in_lat double precision not null, in_lng double precision not null, in_acc real not null, in_dist real,
 out_at timestamptz, out_lat double precision, out_lng double precision, out_acc real, out_dist real);
create index pva_att_day on public.pva_att(day);
create index pva_att_user on public.pva_att(user_id,in_at desc);
create index pva_att_project on public.pva_att(project_id);

create table public.pva_att_points(
 att_id bigint not null references public.pva_att(id) on delete cascade, at timestamptz not null,
 lat double precision not null, lng double precision not null, acc real, batt real, primary key(att_id,at));

alter table public.pva_att_sites enable row level security; alter table public.pva_att_people enable row level security;
alter table public.pva_att enable row level security; alter table public.pva_att_points enable row level security;
revoke all on public.pva_att_sites,public.pva_att_people,public.pva_att,public.pva_att_points from anon,authenticated;

-- metres between two points
create function priv.att_m(a1 double precision,o1 double precision,a2 double precision,o2 double precision) returns double precision language sql immutable strict set search_path to '' as
$$ select 12742000*asin(least(1,sqrt(power(sin(radians(a2-a1)/2),2)+cos(radians(a1))*cos(radians(a2))*power(sin(radians(o2-o1)/2),2)))) $$;

-- in = inside the site radius, out = outside it even after the GPS error, unsure = the GPS error is too big to tell
create function priv.att_where(d real,acc real,radius int) returns text language sql immutable set search_path to '' as
$$ select case when d is null or radius is null then null when d<=radius then 'in' when d-acc>radius then 'out' else 'unsure' end $$;

-- A session nobody closed stops counting after 14 hours.
create function priv.att_end(s public.pva_att) returns timestamptz language sql stable set search_path to '' as
$$ select coalesce(s.out_at,least(now(),s.in_at+interval '14 hours')) $$;

-- One session analysed: stops (5+ minutes within 150 m), distance between places, and gaps with no signal (25+ minutes).
create function priv.att_track(s public.pva_att) returns jsonb language plpgsql stable set search_path to '' as $$
declare p record; a record; t0 timestamptz; t1 timestamptz; fin timestamptz:=priv.att_end(s); m double precision; km double precision:=0; n int:=0; lastp timestamptz; bat real;
 stops jsonb:='[]'; gaps jsonb:='[]'; path jsonb:='[]'; moved interval; ss interval:='0'; gs interval:='0'; mode text; long boolean; known boolean; near boolean; quiet boolean:=false;
begin
 for p in select * from (
   select s.in_at at,s.in_lat lat,s.in_lng lng,null::real batt,0 k
   union all select x.at,x.lat,x.lng,x.batt,1 from public.pva_att_points x where x.att_id=s.id and coalesce(x.acc,0)<=100
   union all select s.out_at,s.out_lat,s.out_lng,null,2 where s.out_at is not null
   union all select fin,null,null,null,3) z order by at,k
 loop
  if p.k=1 then n:=n+1; lastp:=p.at; bat:=coalesce(p.batt,bat); end if;
  if p.lat is not null then path:=path||jsonb_build_array(jsonb_build_array(round(p.lat::numeric,5),round(p.lng::numeric,5),p.at)); end if;
  if a is null then a:=p; t0:=p.at; t1:=p.at; continue; end if;
  m:=case when p.lat is null then null else priv.att_m(a.lat,a.lng,p.lat,p.lng) end;
  long:=p.at-t1>=interval '25 minutes';
  -- The phone pauses GPS while it is still, so a silent spell that ends close by counts as a stop, flagged quiet because nothing was seen during it.
  known:=n>case when p.k=1 then 1 else 0 end; near:=long and known and p.k<3 and m<=500; quiet:=quiet or near;
  mode:=case when m<=150 and (not long or near) then 'stay' when near then 'left' when long then 'gap' when p.lat is null then 'left' else 'go' end;
  if mode='stay' then t1:=p.at; continue; end if;
  if mode='left' then t1:=p.at; end if;
  if t1-t0>=interval '5 minutes' then ss:=ss+(t1-t0); stops:=stops||jsonb_build_object('a',t0,'b',t1,'min',round(extract(epoch from t1-t0)/60),'lat',a.lat,'lng',a.lng,'quiet',quiet,
    'site',(select r.name from public.pva_att_sites q join public.pva_projects r on r.id=q.project_id where q.st='ok' and priv.att_m(q.lat,q.lng,a.lat,a.lng)<=q.radius+100 order by priv.att_m(q.lat,q.lng,a.lat,a.lng) limit 1)); end if;
  quiet:=false;
  if mode='gap' then gs:=gs+(p.at-t1); gaps:=gaps||jsonb_build_object('a',t1,'b',p.at,'min',round(extract(epoch from p.at-t1)/60)); end if;
  if p.lat is not null then km:=km+m/1000; a:=p; t0:=p.at; t1:=p.at; end if;
 end loop;
 moved:=greatest('0',fin-s.in_at-ss-gs);
 return jsonb_build_object('n',n,'last',lastp,'batt',bat,'km',round(km::numeric,1),'stop',round(extract(epoch from ss)/60),'gap',round(extract(epoch from gs)/60),'move',round(extract(epoch from moved)/60),'stops',stops,'gaps',gaps,'path',path);
end $$;

create function priv.att_row(s public.pva_att) returns jsonb language sql stable set search_path to '' as $$
 select jsonb_build_object('id',s.id,'uid',s.user_id,'name',s.name,'pid',s.project_id,'site',(select name from public.pva_projects where id=s.project_id),
  'in',s.in_at,'out',s.out_at,'lost',s.out_at is null and s.in_at<now()-interval '14 hours','min',round(extract(epoch from priv.att_end(s)-s.in_at)/60),
  'ind',round(s.in_dist),'inw',priv.att_where(s.in_dist,s.in_acc,q.radius),'outd',round(s.out_dist),'outw',priv.att_where(s.out_dist,s.out_acc,q.radius),
  'late',case when q.id is not null and not exists(select 1 from public.pva_att y where y.user_id=s.user_id and y.day=s.day and y.in_at<s.in_at) then greatest(0,floor(extract(epoch from (s.in_at at time zone 'Africa/Cairo')-(s.day+q.starts))/60)) end,
  'early',case when q.id is not null and s.out_at is not null and not exists(select 1 from public.pva_att y where y.user_id=s.user_id and y.day=s.day and y.in_at>s.in_at)
   then greatest(0,floor(extract(epoch from (s.day+q.ends+case when q.ends<=q.starts then interval '1 day' else interval '0' end)-(s.out_at at time zone 'Africa/Cairo'))/60)) end,
  'track',(select jsonb_build_object('n',count(*),'last',max(at)) from public.pva_att_points where att_id=s.id),
  'linked',exists(select 1 from public.pva_att_people z where z.user_id=s.user_id and z.token_hash is not null))
 from (select 1) o left join public.pva_att_sites q on q.project_id=s.project_id and q.st='ok' $$;

-- The day for management. "none" lists everyone but the admin with no check-in; it does not know days off, so it is not a list of absences.
create function priv.att_report(p_day date default null) returns jsonb language sql stable set search_path to '' as $$
 with q as (select coalesce(p_day,(now() at time zone 'Africa/Cairo')::date) d)
 select jsonb_build_object('day',q.d,
  'rows',(select coalesce(jsonb_agg(priv.att_row(s)||jsonb_build_object('sum',priv.att_track(s)-'path'-'stops'-'gaps') order by s.in_at),'[]') from public.pva_att s where s.day=q.d),
  'none',(select coalesce(jsonb_agg(jsonb_build_object('name',f.name,'on',f.user_id is not null,'linked',exists(select 1 from public.pva_att_people y where y.user_id=f.user_id and y.token_hash is not null),'sites',(select string_agg(r.name,'، ') from public.pva_staff_projects x join public.pva_projects r on r.id=x.project_id where x.email=f.email)) order by f.name),'[]')
   from public.pva_staff f where f.active and f.role<>'admin' and not exists(select 1 from public.pva_att s where s.user_id=f.user_id and s.day=q.d)),
  'wait',(select coalesce(jsonb_agg(jsonb_build_object('id',z.id,'site',r.name,'lat',z.lat,'lng',z.lng,'acc',round(z.acc),'s',to_char(z.starts,'HH24:MI'),'e',to_char(z.ends,'HH24:MI'),'rad',z.radius,'by',z.by_name,'at',z.at) order by z.at),'[]') from public.pva_att_sites z join public.pva_projects r on r.id=z.project_id where z.st='wait'),
  'sites',(select coalesce(jsonb_agg(jsonb_build_object('id',z.id,'site',r.name,'lat',z.lat,'lng',z.lng,'s',to_char(z.starts,'HH24:MI'),'e',to_char(z.ends,'HH24:MI'),'rad',z.radius) order by r.created_at),'[]') from public.pva_att_sites z join public.pva_projects r on r.id=z.project_id where z.st='ok')) from q $$;

create function public.pva_att(p_kind text,p jsonb default '{}') returns jsonb language plpgsql security definer set search_path to '' as $$
declare w record; u uuid:=auth.uid(); o public.pva_att; z public.pva_att_sites; q public.pva_att_people; a constant text:='ABCDEFGHJKLMNPQRSTUVWXYZ23456789'; b bytea; k text:='';
 la double precision:=(p->>'lat')::double precision; lo double precision:=(p->>'lng')::double precision; ac real:=(p->>'acc')::real; pd text:=nullif(p->>'pid',''); d real;
begin
 if u is null then raise exception 'ادخل بحسابك الأول' using errcode='28000'; end if;
 select * into w from priv.who(null,null);
 if w.role='admin' then
  if p_kind='state' then return jsonb_build_object('admin',true,'name',w.name)||priv.att_report(nullif(p->>'day','')::date);
  elsif p_kind='track' then select * into o from public.pva_att where id=(p->>'id')::bigint; if not found then raise exception 'التسجيل ده مش موجود'; end if; return priv.att_track(o);
  elsif p_kind='ok' then
   select * into z from public.pva_att_sites where id=(p->>'id')::bigint and st='wait' for update; if not found then raise exception 'الطلب ده اتراجع قبل كده أو اتبعت غيره'; end if;
   update public.pva_att_sites set st='old' where project_id=z.project_id and st='ok';
   update public.pva_att_sites set st='ok',ok_at=now(),starts=(p->>'s')::time,ends=(p->>'e')::time,radius=(p->>'rad')::int where id=z.id returning * into z;
   update public.pva_att set in_dist=priv.att_m(z.lat,z.lng,in_lat,in_lng),out_dist=priv.att_m(z.lat,z.lng,out_lat,out_lng) where project_id=z.project_id and in_dist is null;
  elsif p_kind='no' then update public.pva_att_sites set st='no' where id=(p->>'id')::bigint and st='wait'; if not found then raise exception 'الطلب ده اتراجع قبل كده'; end if;
  elsif p_kind='reset' then update public.pva_att_sites set st='old' where id=(p->>'id')::bigint and st='ok'; if not found then raise exception 'اللوكيشن ده مش شغال'; end if;
  else raise exception 'إجراء غير معروف'; end if;
  return jsonb_build_object('admin',true,'name',w.name)||priv.att_report(nullif(p->>'day','')::date);
 end if;

 perform 1 from public.pva_staff where user_id=u for update; -- one action at a time for each person
 select * into q from public.pva_att_people where user_id=u;
 if p_kind='consent' then insert into public.pva_att_people(user_id) values(u) on conflict do nothing;
 elsif p_kind<>'state' and q.user_id is null then raise exception 'وافق على تسجيل المكان الأول';
 elsif p_kind='track' then select * into o from public.pva_att where id=(p->>'id')::bigint and user_id=u; if not found then raise exception 'التسجيل ده مش موجود'; end if; return priv.att_track(o);
 elsif p_kind='link' then
  b:=decode(replace(gen_random_uuid()::text||gen_random_uuid()::text,'-',''),'hex'); for i in 0..31 loop k:=k||substr(a,get_byte(b,i)%32+1,1); end loop;
  update public.pva_att_people set token_hash=encode(sha256(convert_to(k,'UTF8')),'hex'),track_at=now() where user_id=u; return jsonb_build_object('token',k);
 elsif p_kind='unlink' then update public.pva_att_people set token_hash=null,track_at=null where user_id=u;
 elsif p_kind in('site','in','out') then
  if la is null or lo is null or ac is null or la not between -90 and 90 or lo not between -180 and 180 or ac<0 then raise exception 'المكان ما وصلش. جرّب تاني'; end if;
  if pd is not null and not pd=any(w.pids) then raise exception 'المشروع مش مسند لحسابك' using errcode='42501'; end if;
  select * into o from public.pva_att where user_id=u and out_at is null and in_at>now()-interval '14 hours' order by in_at desc limit 1;
  if p_kind='site' then
   if pd is null then raise exception 'اختار الموقع'; end if;
   if ac>50 then raise exception 'دقة المكان % متر، والمطلوب 50 أو أقل. اطلع في مكان مفتوح وجرّب تاني',round(ac); end if;
   if exists(select 1 from public.pva_att_sites where project_id=pd and st='ok') then raise exception 'لوكيشن الموقع معتمد خلاص'; end if;
   if exists(select 1 from public.pva_att_sites where project_id=pd and st='wait' and by_user<>u) then raise exception 'زميلك سجل اللوكيشن، ومستني الاعتماد'; end if;
   update public.pva_att_sites set st='old' where project_id=pd and st='wait';
   insert into public.pva_att_sites(project_id,lat,lng,acc,starts,ends,by_user,by_name) values(pd,la,lo,ac,(p->>'s')::time,(p->>'e')::time,u,w.name);
  else
   select * into z from public.pva_att_sites where project_id=case when p_kind='in' then pd else o.project_id end and st='ok'; d:=case when z.id is not null then priv.att_m(z.lat,z.lng,la,lo) end;
   if p_kind='in' then
    if o.id is not null then raise exception 'إنت مسجل حضور بالفعل. سجل انصراف الأول'; end if;
    insert into public.pva_att(user_id,name,project_id,day,in_lat,in_lng,in_acc,in_dist) values(u,w.name,pd,(now() at time zone 'Africa/Cairo')::date,la,lo,ac,d);
   else
    if o.id is null then raise exception 'مفيش حضور مفتوح تسجل له انصراف'; end if;
    update public.pva_att set out_at=now(),out_lat=la,out_lng=lo,out_acc=ac,out_dist=d where id=o.id;
   end if;
  end if;
 elsif p_kind<>'state' then raise exception 'إجراء غير معروف'; end if;

 return jsonb_build_object('admin',false,'name',w.name,'consent',exists(select 1 from public.pva_att_people where user_id=u),'linked',exists(select 1 from public.pva_att_people where user_id=u and token_hash is not null),
  'sites',(select coalesce(jsonb_agg(jsonb_build_object('pid',r.id,'n',r.name,'st',coalesce(y.st,'none'),'mine',y.by_user=u,'s',to_char(y.starts,'HH24:MI'),'e',to_char(y.ends,'HH24:MI')) order by r.created_at),'[]')
   from public.pva_projects r left join lateral (select * from public.pva_att_sites x where x.project_id=r.id and x.st in('ok','wait') order by x.st limit 1) y on true where r.id=any(w.pids)),
  'open',(select priv.att_row(s) from public.pva_att s where s.user_id=u and s.out_at is null and s.in_at>now()-interval '14 hours' order by s.in_at desc limit 1),
  'today',(select coalesce(jsonb_agg(priv.att_row(s) order by s.in_at),'[]') from public.pva_att s where s.user_id=u and s.day=(now() at time zone 'Africa/Cairo')::date));
end $$;

-- Called by the att-track edge function for every point the phone sends. Points outside a check-in/check-out are dropped, never stored.
create function public.pva_att_point(p_token text,p_lat double precision,p_lng double precision,p_at timestamptz,p_acc real default null,p_batt real default null) returns boolean language plpgsql security definer set search_path to '' as $$
declare v uuid; i bigint; begin
 select x.user_id into v from public.pva_att_people x join public.pva_staff f on f.user_id=x.user_id and f.active where x.token_hash=encode(sha256(convert_to(p_token,'UTF8')),'hex');
 if v is null or p_at>now()+interval '5 minutes' or p_lat not between -90 and 90 or p_lng not between -180 and 180 then return false; end if;
 select s.id into i from public.pva_att s where s.user_id=v and p_at>=s.in_at and p_at<=priv.att_end(s)+case when s.out_at is null then interval '5 minutes' else interval '0' end order by s.in_at desc limit 1;
 if i is null then return false; end if;
 insert into public.pva_att_points values(i,p_at,p_lat,p_lng,p_acc,p_batt) on conflict do nothing; return true;
end $$;

revoke execute on function priv.att_m(double precision,double precision,double precision,double precision),priv.att_where(real,real,int),priv.att_end(public.pva_att),priv.att_track(public.pva_att),priv.att_row(public.pva_att),priv.att_report(date) from public,anon,authenticated;
revoke execute on function public.pva_att(text,jsonb) from public,anon; grant execute on function public.pva_att(text,jsonb) to authenticated;
revoke execute on function public.pva_att_point(text,double precision,double precision,timestamptz,real,real) from public,anon,authenticated;
grant execute on function public.pva_att_point(text,double precision,double precision,timestamptz,real,real) to service_role;
commit;
