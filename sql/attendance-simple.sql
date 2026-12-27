-- Runs after attendance.sql. Check-in asks nothing: the page sends the location and the place is worked out from it.
-- Management names a new place once, from the first check-in there. Adds the weekly report and a way to fill in a forgotten check-out.
begin;

-- A place can be a project site or anything else, such as the office. Deleting a project keeps the attendance.
alter table public.pva_att_sites alter column project_id drop not null, add column label text, alter column starts set default '10:00', alter column ends set default '18:00',
 drop constraint pva_att_sites_project_id_fkey, add constraint pva_att_sites_project_id_fkey foreign key(project_id) references public.pva_projects(id) on delete set null;
update public.pva_att_sites z set label=(select name from public.pva_projects r where r.id=z.project_id);
alter table public.pva_att_sites alter column label set not null;
alter table public.pva_att drop constraint pva_att_project_id_fkey, add constraint pva_att_project_id_fkey foreign key(project_id) references public.pva_projects(id) on delete set null, add column out_fix boolean not null default false;
comment on column public.pva_att.project_id is 'The only project the person is assigned to at check-in, if there is just one. A suggestion for naming a new place, not where they were.';

-- The approved place that holds a point, allowing for up to 100 m of GPS error. Worked out when read, so naming or moving a place corrects past days too.
-- Working hours belong to the person's role, not to the place: site, technical office and PM use site_start/site_end, everyone else day_start/day_end.
create or replace function priv.shift(u uuid) returns table(st time,en time) language sql stable set search_path='' as $$ select priv.k(case when f.role in('site','tech','pm') then 'site_start' else 'day_start' end)::time,priv.k(case when f.role in('site','tech','pm') then 'site_end' else 'day_end' end)::time from public.pva_staff f where f.user_id=u and f.role<>'admin' $$;
create function priv.att_place(la double precision,lo double precision,ac real) returns table(id bigint,name text,starts time,ends time) language sql stable set search_path to '' as $$
 select z.id,coalesce(r.name,z.label),z.starts,z.ends from public.pva_att_sites z left join public.pva_projects r on r.id=z.project_id
 where z.st='ok' and priv.att_m(z.lat,z.lng,la,lo)<=z.radius+least(coalesce(ac,0),100) order by priv.att_m(z.lat,z.lng,la,lo) limit 1 $$;

create or replace function priv.att_track(s public.pva_att) returns jsonb language plpgsql stable set search_path to '' as $$
declare p record; a record; t0 timestamptz; t1 timestamptz; fin timestamptz:=priv.att_end(s); m double precision; km double precision:=0; n int:=0; lastp timestamptz; bat real;
 stops jsonb:='[]'; gaps jsonb:='[]'; path jsonb:='[]'; moved interval; ss interval:='0'; gs interval:='0'; mode text; long boolean; known boolean; near boolean; quiet boolean:=false;
begin
 for p in select * from (
   select s.in_at at,s.in_lat lat,s.in_lng lng,null::real batt,0 k
   union all select x.at,x.lat,x.lng,x.batt,1 from public.pva_att_points x where x.att_id=s.id and x.at<=fin and coalesce(x.acc,0)<=100
   union all select s.out_at,s.out_lat,s.out_lng,null,2 where s.out_at is not null and s.out_lat is not null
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
    'site',(select q.name from priv.att_place(a.lat,a.lng,100) q)); end if;
  quiet:=false;
  if mode='gap' then gs:=gs+(p.at-t1); gaps:=gaps||jsonb_build_object('a',t1,'b',p.at,'min',round(extract(epoch from p.at-t1)/60)); end if;
  if p.lat is not null then km:=km+m/1000; a:=p; t0:=p.at; t1:=p.at; end if;
 end loop;
 moved:=greatest('0',fin-s.in_at-ss-gs);
 return jsonb_build_object('n',n,'last',lastp,'batt',bat,'km',round(km::numeric,1),'stop',round(extract(epoch from ss)/60),'gap',round(extract(epoch from gs)/60),'move',round(extract(epoch from moved)/60),'stops',stops,'gaps',gaps,'path',path);
end $$;

-- One session. "min" is null when nobody checked out within 14 hours: those hours are unknown and must not reach a payroll total.
create or replace function priv.att_row(s public.pva_att) returns jsonb language sql stable set search_path to '' as $$
 select jsonb_build_object('id',s.id,'uid',s.user_id,'name',s.name,'day',s.day,'in',s.in_at,'out',s.out_at,'fix',s.out_fix,'lost',o.lost,'min',case when not o.lost then round(extract(epoch from priv.att_end(s)-s.in_at)/60) end,
  'site',q.name,'osite',(select z.name from priv.att_place(s.out_lat,s.out_lng,s.out_acc) z),'lat',s.in_lat,'lng',s.in_lng,'acc',round(s.in_acc),'olat',s.out_lat,'olng',s.out_lng,
  'late',case when h.st is not null and not exists(select 1 from public.pva_att y where y.user_id=s.user_id and y.day=s.day and y.in_at<s.in_at) then greatest(0,floor(extract(epoch from (s.in_at at time zone 'Africa/Cairo')-(s.day+h.st))/60)) end,
  'early',case when h.st is not null and s.out_at is not null and not exists(select 1 from public.pva_att y where y.user_id=s.user_id and y.day=s.day and y.in_at>s.in_at)
   then greatest(0,floor(extract(epoch from (s.day+h.en)-(s.out_at at time zone 'Africa/Cairo'))/60)) end,
  'track',(select jsonb_build_object('n',count(*),'last',max(at)) from public.pva_att_points where att_id=s.id),
  'linked',exists(select 1 from public.pva_att_people z where z.user_id=s.user_id and z.token_hash is not null))
 from (select s.out_at is null and s.in_at<now()-interval '14 hours' lost) o left join priv.att_place(s.in_lat,s.in_lng,s.in_acc) q on true left join priv.shift(s.user_id) h on true $$;

create or replace function priv.att_report(p_day date default null) returns jsonb language sql stable set search_path to '' as $$
 with q as (select coalesce(p_day,(now() at time zone 'Africa/Cairo')::date) d)
 select jsonb_build_object('day',q.d,
  'rows',(select coalesce(jsonb_agg(priv.att_row(s)||jsonb_build_object('guess',s.project_id,'sum',priv.att_track(s)-'path'-'stops'-'gaps') order by s.in_at),'[]') from public.pva_att s where s.day=q.d),
  'none',(select coalesce(jsonb_agg(jsonb_build_object('name',f.name,'on',f.user_id is not null,'linked',exists(select 1 from public.pva_att_people y where y.user_id=f.user_id and y.token_hash is not null)) order by f.name),'[]')
   from public.pva_staff f where f.active and f.role<>'admin' and not exists(select 1 from public.pva_att s where s.user_id=f.user_id and s.day=q.d)),
  'free',(select coalesce(jsonb_agg(jsonb_build_object('id',r.id,'n',r.name) order by r.created_at),'[]') from public.pva_projects r where not exists(select 1 from public.pva_att_sites z where z.project_id=r.id and z.st='ok')),
  'sites',(select coalesce(jsonb_agg(jsonb_build_object('id',z.id,'site',coalesce(r.name,z.label),'lat',z.lat,'lng',z.lng,'s',to_char(z.starts,'HH24:MI'),'e',to_char(z.ends,'HH24:MI'),'rad',z.radius) order by z.id),'[]') from public.pva_att_sites z left join public.pva_projects r on r.id=z.project_id where z.st='ok')) from q $$;

-- Seven days, Friday to Thursday, around the given day: days and hours per person, as a base for salaries. Time between check-in and check-out, breaks included.
-- Hours count once the person checks out; "open" counts sessions left without a check-out. Someone with no check-in is listed with 0 days, which may be a holiday.
create function priv.att_week(p_day date default null) returns jsonb language sql stable set search_path to '' as $$
 with d as (select x-((extract(isodow from x)::int+2)%7) a from (select coalesce(p_day,(now() at time zone 'Africa/Cairo')::date) x) y),
 r as (select s.user_id,s.name,s.day,s.in_at,s.out_at,priv.att_row(s) j,(priv.att_track(s)->>'km')::numeric km from public.pva_att s,d where s.day between d.a and d.a+6),
 g as (select user_id,day,min(in_at) i,max(out_at) o,sum(case when out_at is not null then (j->>'min')::int end) m,sum((j->>'late')::int) l,count(*) filter(where (j->>'lost')::boolean) op,
   (select string_agg(distinct x,'، ') from unnest(array_agg(j->>'site')||array_agg(j->>'osite')) x) at from r group by 1,2),
 p as (select user_id,(array_agg(name order by in_at desc))[1] name,sum(km) km from r group by 1
  union all select f.user_id,f.name,0 from public.pva_staff f where f.active and f.role<>'admin' and not exists(select 1 from r where r.user_id=f.user_id))
 select jsonb_build_object('from',d.a,'to',d.a+6,'people',(select coalesce(jsonb_agg(jsonb_build_object('name',p.name,'km',p.km,
   'days',(select count(*) from g where g.user_id=p.user_id),'min',(select coalesce(sum(m),0) from g where g.user_id=p.user_id),'late',(select coalesce(sum(l),0) from g where g.user_id=p.user_id),
   'open',(select coalesce(sum(op),0) from g where g.user_id=p.user_id),
   'list',(select coalesce(jsonb_agg(jsonb_build_object('day',g.day,'in',g.i,'out',g.o,'min',coalesce(g.m,0),'late',coalesce(g.l,0),'open',g.op,'at',g.at) order by g.day),'[]') from g where g.user_id=p.user_id)) order by p.name),'[]') from p)) from d $$;

create or replace function public.pva_att(p_kind text,p jsonb default '{}') returns jsonb language plpgsql security definer set search_path to '' as $$
declare w record; u uuid:=auth.uid(); o public.pva_att; a constant text:='ABCDEFGHJKLMNPQRSTUVWXYZ23456789'; b bytea; k text:=''; t timestamptz; nm text;
 la double precision:=(p->>'lat')::double precision; lo double precision:=(p->>'lng')::double precision; ac real:=(p->>'acc')::real; pd text:=nullif(p->>'pid',''); dy date:=nullif(p->>'day','')::date;
begin
 if u is null then raise exception 'ادخل بحسابك الأول' using errcode='28000'; end if;
 select * into w from priv.who(null,null);
 if w.role='admin' then
  if p_kind='week' then return jsonb_build_object('admin',true,'name',w.name)||priv.att_week(dy);
  elsif p_kind in('track','place','fix') then
   select * into o from public.pva_att where id=(p->>'id')::bigint for update; if not found then raise exception 'التسجيل ده مش موجود'; end if;
   if p_kind='track' then return priv.att_track(o);
   elsif p_kind='place' then
    if pd is not null then select name into nm from public.pva_projects where id=pd; else nm:=nullif(left(trim(p->>'label'),80),''); end if;
    if nm is null then raise exception 'اختار المكان أو اكتب اسمه'; end if;
    if o.in_acc>100 then raise exception 'دقة التسجيل ده % متر، ومش كفاية لتحديد مكان. استنى تسجيل أدق',round(o.in_acc); end if;
    if exists(select 1 from public.pva_att_sites where st='ok' and (project_id=pd or pd is null and label=nm)) then raise exception '% متسجل له مكان قبل كده. الغيه من «الأماكن» الأول',nm; end if;
    insert into public.pva_att_sites(project_id,label,lat,lng,acc,st,by_user,by_name,ok_at) values(pd,nm,o.in_lat,o.in_lng,o.in_acc,'ok',u,w.name,now());
   else
    if o.out_at is not null and not o.out_fix then raise exception 'الموظف سجل انصرافه بنفسه'; end if;
    t:=(o.day+(p->>'t')::time) at time zone 'Africa/Cairo'; if t<=o.in_at then t:=(o.day+1+(p->>'t')::time) at time zone 'Africa/Cairo'; end if;
    if t is null or t>now() or t>o.in_at+interval '20 hours' then raise exception 'الوقت ده مش ماشي مع وقت الحضور'; end if;
    update public.pva_att set out_at=t,out_fix=true where id=o.id;
   end if;
  elsif p_kind='edit' then update public.pva_att_sites set starts=(p->>'s')::time,ends=(p->>'e')::time,radius=(p->>'rad')::int where id=(p->>'id')::bigint and st='ok'; if not found then raise exception 'المكان ده مش شغال'; end if;
  elsif p_kind='reset' then update public.pva_att_sites set st='old' where id=(p->>'id')::bigint and st='ok'; if not found then raise exception 'المكان ده مش شغال'; end if;
  elsif p_kind<>'state' then raise exception 'إجراء غير معروف'; end if;
  return jsonb_build_object('admin',true,'name',w.name)||priv.att_report(dy);
 end if;

 perform 1 from public.pva_staff where user_id=u for update; -- one action at a time for each person
 -- The page says what is recorded and who sees it right beside the button, so pressing it is the agreement.
 if p_kind in('in','link','consent') then insert into public.pva_att_people(user_id) values(u) on conflict do nothing; end if;
 if p_kind='track' then select * into o from public.pva_att where id=(p->>'id')::bigint and user_id=u; if not found then raise exception 'التسجيل ده مش موجود'; end if; return priv.att_track(o);
 elsif p_kind='link' then
  b:=decode(replace(gen_random_uuid()::text||gen_random_uuid()::text,'-',''),'hex'); for i in 0..31 loop k:=k||substr(a,get_byte(b,i)%32+1,1); end loop;
  update public.pva_att_people set token_hash=encode(sha256(convert_to(k,'UTF8')),'hex'),track_at=now() where user_id=u; return jsonb_build_object('token',k);
 elsif p_kind='unlink' then update public.pva_att_people set token_hash=null,track_at=null where user_id=u;
 elsif p_kind in('in','out') then
  if la is null or lo is null or ac is null or la not between -90 and 90 or lo not between -180 and 180 or ac<0 then raise exception 'المكان ما وصلش. جرّب تاني'; end if;
  select * into o from public.pva_att where user_id=u and out_at is null and in_at>now()-interval '14 hours' order by in_at desc limit 1;
  if p_kind='in' then
   if o.id is not null then raise exception 'إنت مسجل حضور بالفعل. سجل انصراف الأول'; end if;
   insert into public.pva_att(user_id,name,project_id,day,in_lat,in_lng,in_acc) values(u,w.name,case when cardinality(w.pids)=1 then w.pids[1] end,(now() at time zone 'Africa/Cairo')::date,la,lo,ac);
  else
   if o.id is null then raise exception 'مفيش حضور مفتوح تسجل له انصراف'; end if;
   update public.pva_att set out_at=now(),out_lat=la,out_lng=lo,out_acc=ac where id=o.id;
  end if;
 elsif p_kind not in('state','consent') then raise exception 'إجراء غير معروف'; end if;

 return jsonb_build_object('admin',false,'name',w.name,'linked',exists(select 1 from public.pva_att_people where user_id=u and token_hash is not null),
  'open',(select priv.att_row(s) from public.pva_att s where s.user_id=u and s.out_at is null and s.in_at>now()-interval '14 hours' order by s.in_at desc limit 1),
  'today',(select coalesce(jsonb_agg(priv.att_row(s) order by s.in_at),'[]') from public.pva_att s where s.user_id=u and s.day=(now() at time zone 'Africa/Cairo')::date));
end $$;

comment on column public.pva_att.in_dist is 'No longer used'; comment on column public.pva_att.out_dist is 'No longer used';
revoke execute on function priv.att_place(double precision,double precision,real),priv.att_week(date) from public,anon,authenticated;
commit;
