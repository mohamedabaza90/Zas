-- HR section: people who applied for jobs, Google Maps contractors and suppliers, openings. Nothing existing is changed.
create table public.pva_hr(
 id bigint generated always as identity primary key, g text not null check(g in('job','gcon','gsup')),
 k text not null, nk text not null, role text not null default '', name text not null, day date, years numeric, company text, sal_now numeric, sal_want numeric, via text,
 res text, why text, note text, cv text, n int not null default 1, x jsonb,
 st text, st_by text, st_at timestamptz, sn text, iv_at timestamptz, sc jsonb, score numeric, sc_note text, sc_by text, sc_at timestamptz,
 at timestamptz not null default now(), gone_at timestamptz, unique(g,k,nk,role));
create index pva_hr_g on public.pva_hr(g,role) where gone_at is null;
create table public.pva_hr_log(id bigint generated always as identity primary key, hr_id bigint not null references public.pva_hr(id) on delete cascade, at timestamptz not null default now(), actor text not null, t text not null);
create index pva_hr_log_i on public.pva_hr_log(hr_id);
create table public.pva_hr_jobs(role text primary key, ad boolean not null default false, base text, must text, plus text, bad text, ord int not null default 99, by_name text, at timestamptz not null default now());
alter table public.pva_hr enable row level security; alter table public.pva_hr_log enable row level security; alter table public.pva_hr_jobs enable row level security;
revoke all on public.pva_hr,public.pva_hr_log,public.pva_hr_jobs from anon,authenticated;

create function priv.hr_day(t text) returns date language sql immutable set search_path to '' as $f$
 select case when t ~ '^\d{4}-\d\d-\d\d' then left(t,10)::date when t ~ '^\d{1,2}/\d{1,2}/\d{4}' then to_date(substring(t from '^\d{1,2}/\d{1,2}/\d{4}'),'DD/MM/YYYY') end $f$;

create function priv.hr_st(t text) returns text language sql immutable set search_path to '' as $f$
 select case when t is null or t='جديد' then null when t like '%اتكلم%' then 'call' when t like '%مقابل%' then 'iv' when t like '%اختبار%' then 'test' when t like '%عرض%' then 'offer' when t like '%اتعين%' or t like '%تعيين%' then 'hire' when t like '%احتياط%' then 'hold' when t like '%اعتذر%' then 'out' when t like '%رفض%' or t like '%مرفوض%' then 'no'
  when t like '%اتبعتله%' then 'sent' when t like 'قدّم%' then 'app' when t like '%ردش%' then 'na' when t='مش مهتم' then 'nint' when t='مش مقاول' then 'notc' when t like '%غلط%' then 'bad' end $f$;

-- rows as the sheet shows them. what people did on the system (stage, scores, notes) is never overwritten from the sheet
create function priv.hr_sync(p_g text, rows jsonb, p_whole boolean default true) returns text language plpgsql set search_path to '' as $f$
declare c int; o int; a int; b int; d int:=0; begin
 create temp table if not exists hr_in(i int,k text,nk text,role text,name text,day date,years numeric,company text,sal_now numeric,sal_want numeric,via text,res text,why text,note text,cv text,x jsonb,st text,n int) on commit drop; truncate pg_temp.hr_in;
 if p_g='job' then
  insert into pg_temp.hr_in select distinct on(k,nk,role) i,k,nk,role,name,day,years,company,sn,sw,via,res,why,note,cv,x,st,count(*) over(partition by k,nk,role) from(
   select i,coalesce(priv.app_tel(z->>3),'-') k,priv.app_nm(z->>1) nk,coalesce(priv.nm(z->>2),'وظيفة تانية') role,left(priv.nm(z->>1),120) name,priv.hr_day(z->>0) as day,priv.app_num(z->>4) years,left(priv.nm(z->>5),150) company,priv.app_num(z->>6) sn,priv.app_num(z->>7) sw,priv.nm(z->>8) via,
    priv.nm(z->>9) res,left(priv.nm(z->>10),1500) why,left(priv.nm(z->>15),2500) note,case when z->>14 ~ '^https://(drive|docs)\.google\.com/' then z->>14 end cv,case when priv.nm(z->>12) is not null then jsonb_build_object('iv',priv.nm(z->>12)) end x,priv.hr_st(priv.nm(z->>11)) st
   from jsonb_array_elements(rows) with ordinality q(z,i) where priv.nm(z->>1) is not null) s order by k,nk,role,i desc;
 elsif p_g in('gcon','gsup') then
  insert into pg_temp.hr_in select distinct on(k) i,k,nk,role,name,day,null,null,null,null,'Apify',null,null,note,null,x,st,1 from(
   select i,priv.app_tel(z->>2) k,priv.app_nm(z->>0) nk,coalesce(priv.nm(z->>1),'') role,left(priv.nm(z->>0),120) name,priv.hr_day(z->>13) as day,left(priv.nm(z->>16),500) note,priv.hr_st(priv.nm(z->>15)) st,
    jsonb_strip_nulls(jsonb_build_object('ar',priv.nm(z->>3),'gv',priv.nm(z->>4),'ad',left(priv.nm(z->>5),200),'r',priv.app_num(z->>6),'rn',priv.app_num(z->>7),'p',priv.app_num(z->>9),'m',case when z->>10 ~ '^https://' then z->>10 end,'w',case when z->>11 ~ '^https?://' then left(z->>11,200) end)) x
   from jsonb_array_elements(rows) with ordinality q(z,i) where priv.nm(z->>0) is not null and priv.app_tel(z->>2) is not null) s order by k,i;
 else raise exception 'نوع غير معروف'; end if;
 select count(*) into c from pg_temp.hr_in; select count(*) into o from public.pva_hr where g=p_g and gone_at is null;
 if c=0 or p_whole and c<o*0.8 then raise exception 'الشيت رجع ناقص (% من %)، فما اتغيرش حاجة',c,o; end if;
 with u as(update public.pva_hr h set name=i.name,day=i.day,years=i.years,company=i.company,sal_now=i.sal_now,sal_want=i.sal_want,via=i.via,res=i.res,why=i.why,note=i.note,cv=i.cv,x=i.x,n=i.n,gone_at=null,st=case when h.st_at is null then i.st else h.st end from pg_temp.hr_in i where h.g=p_g and h.k=i.k and h.nk=i.nk and h.role=i.role
  and (h.name,h.day,h.years,h.company,h.sal_now,h.sal_want,h.via,h.res,h.why,h.note,h.cv,h.x,h.n,h.gone_at,case when h.st_at is null then h.st end) is distinct from (i.name,i.day,i.years,i.company,i.sal_now,i.sal_want,i.via,i.res,i.why,i.note,i.cv,i.x,i.n,null::timestamptz,case when h.st_at is null then i.st end) returning 1) select count(*) into b from u;
 insert into public.pva_hr(g,k,nk,role,name,day,years,company,sal_now,sal_want,via,res,why,note,cv,x,st,n) select p_g,k,nk,role,name,day,years,company,sal_now,sal_want,via,res,why,note,cv,x,st,n from pg_temp.hr_in order by i on conflict(g,k,nk,role) do nothing; get diagnostics a=row_count;
 if p_whole then update public.pva_hr h set gone_at=now() where g=p_g and gone_at is null and not exists(select 1 from pg_temp.hr_in i where i.k=h.k and i.nk=h.nk and i.role=h.role); get diagnostics d=row_count; end if;
 return a||'/'||b||'/'||d; end $f$;

create function public.pva_hr(p_kind text, p jsonb default '{}'::jsonb) returns jsonb language plpgsql security definer set search_path to '' as $f$
declare w record; a public.pva_hr; t text; v numeric; td date:=(now() at time zone 'Africa/Cairo')::date; m0 date; ws numeric[]:=array[30,25,25,10,10]; i int; begin
 select * into w from priv.who(null,null); if w.email is null or not(w.role='admin' or w.email=any(string_to_array(coalesce(priv.k('hr_extra'),''),','))) then raise exception 'قسم الموارد البشرية للإدارة بس' using errcode='42501'; end if;
 if p_kind='home' then
  return jsonb_build_object('me',w.name,'adm',w.role='admin','at',priv.k('hr_at'),'err',nullif(priv.k('hr_err'),''),'cat',priv.k('apps_at'),
   'k',(select jsonb_build_object('n',count(*) filter(where g='job'),'n1',count(*) filter(where g='job' and day>=td-1),'n7',count(*) filter(where g='job' and day>td-7),'wait',count(*) filter(where g='job' and res is null and st is null),'yes',count(*) filter(where g='job' and res in('نقابله','مناسب') and st is null),'miss',count(*) filter(where g='job' and res='ناقص بيانات' and st is null),
     'iv',count(*) filter(where g='job' and st='iv' and iv_at>=now()),'due',count(*) filter(where g='job' and st in('iv','test') and score is null and coalesce(iv_at,st_at,now()-interval '1 day')<now()),'dec',count(*) filter(where g='job' and st in('iv','test') and score is not null),'hire',count(*) filter(where g='job' and st='hire'),
     'gc',count(*) filter(where g='gcon'),'gs',count(*) filter(where g='gsup'),'gd',count(*) filter(where g='gcon' and st is not null)) from public.pva_hr where gone_at is null),
   'c',(select jsonb_build_object('n',count(*),'n1',count(*) filter(where day>=td-1),'n7',count(*) filter(where day>td-7),'top',count(*) filter(where (r->>'c')='4'),'topw',count(*) filter(where (r->>'c')='4' and st is null),'wait',count(*) filter(where r is null)) from public.pva_apps z where priv.app_on(z)),
   'emp',(select count(*) from public.pva_emp where active),
   'days',(select jsonb_agg(jsonb_build_object('d',d::date,'j',(select count(*) from public.pva_hr where g='job' and gone_at is null and day=d::date),'c',(select count(*) from public.pva_apps where gone_at is null and same_as is null and day=d::date)) order by d) from generate_series(td-13,td,interval '1 day') d),
   'jobs',(select coalesce(jsonb_agg(to_jsonb(q) order by q.ad desc,q.ord,q.n desc),'[]') from(select j.role,j.ad,j.base,j.must,j.plus,j.bad,j.ord,count(h.id) n,count(h.id) filter(where h.res in('نقابله','مناسب')) y,count(h.id) filter(where h.st='call') c,count(h.id) filter(where h.st in('iv','test')) i,count(h.id) filter(where h.st='offer') o,count(h.id) filter(where h.st='hire') h from public.pva_hr_jobs j left join public.pva_hr h on h.g='job' and h.role=j.role and h.gone_at is null group by j.role) q),
   'ivs',(select coalesce(jsonb_agg(jsonb_build_object('id',id,'n',name,'r',role,'t',iv_at) order by iv_at),'[]') from(select * from public.pva_hr where g='job' and gone_at is null and st='iv' and iv_at>now()-interval '12 hours' order by iv_at limit 10) q));
 elsif p_kind='list' then
  t:=priv.nm(p->>'q');
  return (with b as materialized(
    select h.id,h.name n,h.k ph,h.role r,h.day d,h.years y,h.res s,h.st,h.score sc,null::numeric c,h.cv is not null cv,h.sal_want sw,h.company l,h.x,h.iv_at iv,h.nk,case when h.g<>'job' then exists(select 1 from public.pva_apps z where z.k=h.k and z.gone_at is null) end ap,h.via vi from public.pva_hr h where p->>'g'<>'con' and h.g=p->>'g' and h.gone_at is null
    union all
    select z.id,coalesce(z.r->>'nm',z.name),coalesce(z.r->>'ph',z.k),coalesce(z.r->>'t',z.trades[1],'أخرى'),z.day,z.years,null,z.st,coalesce(z.vs,(z.r->>'s')::numeric),(z.r->>'c')::numeric,z.links<>'{}',null,left(z.last,120),jsonb_strip_nulls(jsonb_build_object('w',z.r->>'w','tm',z.team,'pr',priv.app_shown(z),'fs',substring(z.note from 'درجة الفورم (\d+)'))),null,z.nk,null,'الفورم' from public.pva_apps z where p->>'g'='con' and priv.app_on(z)),
   f as(select * from b where (t is null or b.nk like '%'||priv.app_nm(t)||'%' or b.ph like '%'||regexp_replace(t,'\D','','g')||'%' and t ~ '\d{3}' or b.r like '%'||t||'%' or b.l ilike '%'||t||'%' or b.x->>'ad' ilike '%'||t||'%')
     and (p->>'s' is null or case p->>'s' when 'new' then b.s is null when 'yes' then b.s in('نقابله','مناسب') when 'miss' then b.s='ناقص بيانات' when 'bad' then b.s='مش مناسب' when 'top' then b.c=4 when 'ok' then b.c=3 when 'unr' then b.sc is null when 'p1' then (b.x->>'p')='1' when 'p2' then (b.x->>'p')='2' else true end)
     and (p->>'st' is null or case p->>'st' when '-' then b.st is null when 'due' then b.st in('iv','test') and b.sc is null when 'dec' then b.st in('iv','test') and b.sc is not null else b.st=p->>'st' end) and (p->>'gv' is null or b.x->>'gv'=p->>'gv')),
   e as(select * from f where p->>'r' is null or f.r=p->>'r')
   select jsonb_build_object('t',(select count(*) from e),'rs',(select coalesce(jsonb_agg(jsonb_build_array(r,c) order by c desc,r),'[]') from(select r,count(*) c from f group by r) z),'gvs',case when p->>'g' in('gcon','gsup') then (select coalesce(jsonb_agg(z.gv order by z.c desc),'[]') from(select x->>'gv' gv,count(*) c from b where x->>'gv' is not null group by 1 having count(*)>=10) z) end,
    'l',(select coalesce(jsonb_agg(to_jsonb(z)-'nk'-'o' order by z.o),'[]') from(select e.*,row_number() over(order by (coalesce(e.st,'') in('no','out','bad','notc','nint')),case when p->>'o'='new' then 0 when p->>'g'='job' then case when e.sc is not null then 0 when e.s in('نقابله','مناسب') then 1 when e.s is null then 2 when e.s='ناقص بيانات' then 3 else 4 end when p->>'g'='con' then 0 else (e.x->>'p')::int end,
       case when p->>'o'='new' then null when p->>'g' in('gcon','gsup') then (e.x->>'rn')::numeric else e.sc end desc nulls last,e.d desc nulls last,e.id desc) o from e order by o limit 30 offset greatest(0,coalesce((p->>'off')::int,0))) z)));
 elsif p_kind='emp' then
  m0:=date_trunc('month',td)::date;
  return jsonb_build_object('m',m0,'from',priv.k('att_from'),'l',(select coalesce(jsonb_agg(jsonb_build_object('n',e.name,'t',e.title,'h',e.hired,'acc',s.user_id is not null,'d',(select count(distinct x.day) from public.pva_att x where x.user_id=s.user_id and x.day>=greatest(m0,priv.k('att_from')::date)),'td',exists(select 1 from public.pva_att x where x.user_id=s.user_id and x.day=td),'lv',(select count(*) from public.pva_leaves v where v.emp_id=e.id and v.day>=m0)) order by e.id),'[]') from public.pva_emp e left join public.pva_staff s on s.email=e.email where e.active));
 elsif p_kind='job' then
  if w.role<>'admin' then raise exception 'تشغيل وقفل الوظايف للإدارة بس' using errcode='42501'; end if;
  update public.pva_hr_jobs set ad=(p->>'ad')::boolean,by_name=w.name,at=now() where role=p->>'role'; if not found then raise exception 'الوظيفة مش موجودة'; end if;
  insert into public.pva_log(actor,action,new) values(w.name,'hr:job',(p->>'role')||': '||case when (p->>'ad')::boolean then 'بنعين فيها' else 'واقفة' end); return '{"ok":true}';
 end if;
 select * into a from public.pva_hr where id=(p->>'id')::bigint and gone_at is null for update; if not found then raise exception 'الشخص مش موجود'; end if;
 if p_kind='st' then t:=nullif(p->>'st','');
  if a.g='job' and t is not null and t not in('call','iv','test','offer','hire','hold','out','no') or a.g<>'job' and t is not null and t not in('sent','app','na','nint','notc','bad') then raise exception 'مرحلة غير معروفة'; end if;
  if t is distinct from a.st and (t in('offer','hire','no') or a.st in('offer','hire','no')) and w.role<>'admin' then raise exception 'العرض والتعيين والرفض للإدارة بس' using errcode='42501'; end if;
  if t='iv' and nullif(p->>'iv','') is null then raise exception 'اكتب ميعاد المقابلة'; end if;
  insert into public.pva_hr_log(hr_id,actor,t) select a.id,w.name,concat_ws('، ',coalesce((jsonb_build_object('call','اتكلمنا معاه','iv','مقابلة','test','اختبار عملي','offer','عرض شغل','hire','اتعين','hold','احتياطي','out','اعتذر','no','مرفوض','sent','مهتم واتبعتله اللينك','app','قدّم في الفورم','na','ما ردش','nint','مش مهتم','notc','مش مقاول','bad','الرقم غلط')->>t),'رجع جديد'),case when t='iv' then to_char((p->>'iv')::timestamp,'DD/MM/YYYY HH24:MI') end,left(priv.nm(p->>'sn'),500));
  update public.pva_hr set st=t,sn=left(priv.nm(p->>'sn'),500),iv_at=case when t='iv' then (p->>'iv')::timestamp at time zone 'Africa/Cairo' else iv_at end,st_by=w.name,st_at=now() where id=a.id returning * into a;
 elsif p_kind='score' then
  if a.g<>'job' then raise exception 'درجات المقابلة للوظايف بس'; end if; if jsonb_typeof(p->'sc') is distinct from 'array' or jsonb_array_length(p->'sc')<>5 then raise exception 'قيّم البنود الخمسة'; end if; v:=0;
  for i in 0..4 loop if (p->'sc'->>i) is null or (p->'sc'->>i)::numeric not between 1 and 5 then raise exception 'كل بند من 1 لـ 5'; end if; v:=v+ws[i+1]*(p->'sc'->>i)::numeric/5; end loop;
  update public.pva_hr set sc=p->'sc',score=round(v),sc_note=left(priv.nm(p->>'sn'),1500),sc_by=w.name,sc_at=now() where id=a.id returning * into a;
  insert into public.pva_hr_log(hr_id,actor,t) values(a.id,w.name,concat_ws('، ','تقييم المقابلة '||a.score||' من 100',a.sc_note));
 elsif p_kind<>'one' then raise exception 'إجراء غير معروف'; end if;
 return jsonb_build_object('one',(to_jsonb(a)-'nk'-'gone_at')||jsonb_build_object('iv',to_char(a.iv_at at time zone 'Africa/Cairo','YYYY-MM-DD"T"HH24:MI'),'log',(select coalesce(jsonb_agg(jsonb_build_object('at',l.at,'a',l.actor,'t',l.t) order by l.id desc),'[]') from public.pva_hr_log l where hr_id=a.id),'oth',(select jsonb_agg(jsonb_build_object('id',id,'r',role,'d',day)) from public.pva_hr z where a.g='job' and a.k<>'-' and z.g='job' and z.k=a.k and z.id<>a.id and z.gone_at is null)));
end $f$;
revoke all on function public.pva_hr(text,jsonb) from public,anon; grant execute on function public.pva_hr(text,jsonb) to authenticated;

-- the form's own script gives the sheet rows, only to whoever holds the key kept in priv.kv
create function priv.hr_ask(p_tab text, p_from int default 2) returns void language plpgsql set search_path to '' as $f$ declare q bigint; begin
 if coalesce(priv.k('hr_url'),'')='' then return; end if;
 q:=net.http_post(url:=priv.k('hr_url'),body:=jsonb_build_object('hrk',priv.k('hr_key'),'tab',p_tab,'from',p_from),headers:='{"content-type":"application/json"}'::jsonb,timeout_milliseconds:=90000);
 perform priv.drv_kv('hr_req_'||p_tab||'_'||p_from,q::text); end $f$;
create function priv.hr_take() returns void language plpgsql set search_path to '' as $f$ declare r record; z record; j jsonb; e text; begin
 for r in select k,v from priv.kv where k like 'hr\_req\_%' and v<>'' loop
  select * into z from net._http_response where id=r.v::bigint; if not found then continue; end if;
  begin if z.status_code is distinct from 200 then raise exception 'قراية شيت المتقدمين ما تمتش (%)',coalesce(z.status_code::text,z.error_msg); end if; j:=z.content::jsonb; if j->>'ok' is distinct from 'true' then raise exception 'قراية شيت المتقدمين اترفضت'; end if;
   e:=priv.hr_sync(j->>'g',j->'rows',j->>'g'='job'); if j->>'g'='job' then perform priv.drv_kv('hr_at',now()::text); end if; perform priv.drv_kv('hr_err',''); if (j->>'next') is not null then perform priv.hr_ask(j->>'g',(j->>'next')::int); end if;
  exception when others then perform priv.drv_kv('hr_err',left(sqlerrm,300)); end;
  delete from net._http_response where id=r.v::bigint; delete from priv.kv where k=r.k and v=r.v;
 end loop; end $f$;
create function priv.hr_note(h int default null) returns void language plpgsql set search_path to '' as $f$ declare l timestamp:=now() at time zone 'Africa/Cairo'; d date:=l::date; b text; n int; c int; y int; w int; begin
 if coalesce(h,extract(hour from l)::int)<>9 then return; end if;
 select count(*) filter(where day=d-1),count(*) filter(where res in('نقابله','مناسب') and st is null),count(*) filter(where st in('iv','test') and score is not null) into n,y,w from public.pva_hr where g='job' and gone_at is null; select count(*) into c from public.pva_apps where gone_at is null and same_as is null and day=d-1;
 select string_agg(x,E'\n') into b from(select unnest(array['متقدمين للوظايف إمبارح: '||n||coalesce(' ('||(select string_agg(role||' '||q,'، ' order by q desc) from(select role,count(*) q from public.pva_hr where g='job' and gone_at is null and day=d-1 group by 1 order by 2 desc limit 4) s)||')',''),'مقاولين جداد إمبارح: '||c,'مرشحين للمقابلة ولسه محدش كلمهم: '||y,
  (select 'مقابلات النهارده: '||string_agg(name||' '||to_char(iv_at at time zone 'Africa/Cairo','HH24:MI'),'، ' order by iv_at) from public.pva_hr where g='job' and st='iv' and (iv_at at time zone 'Africa/Cairo')::date=d having count(*)>0),case when w>0 then 'اتقيموا ومستنيين قرارك: '||w end]) x) s where x is not null;
 perform priv.note(array[priv.k('owner')],'hr',d::text,'الموارد البشرية: '||(n+c)||' متقدم جديد إمبارح',b,null,null,false); end $f$;
revoke all on function priv.hr_day(text),priv.hr_st(text),priv.hr_sync(text,jsonb,boolean),priv.hr_ask(text,int),priv.hr_take(),priv.hr_note(int) from public,anon,authenticated;

-- schedule
select cron.schedule('zas-hr-ask','3-59/10 * * * *',$$select priv.hr_ask('job')$$);
select cron.schedule('zas-hr-take','* * * * *',$$select priv.hr_take()$$);
select cron.schedule('zas-hr-google','27 1 * * *',$$select priv.hr_ask('gcon'); select priv.hr_ask('gsup')$$);
select cron.schedule('zas-hr-note','1 6,7 * * *',$$select priv.hr_note()$$);

-- access: the people named in priv.kv hr_full (kept in the database only) see the whole section, every other member of staff looks at the contractors only
do $do$ declare d text:=pg_get_functiondef('public.pva_hr(text,jsonb)'::regprocedure); r text[]; begin
 foreach r slice 1 in array array[[$a$ws numeric[]:=array[30,25,25,10,10]; i int; begin$a$,$a$ws numeric[]:=array[30,25,25,10,10]; i int; fu boolean; begin$a$],
[$a$if w.email is null or not(w.role='admin' or w.email=any(string_to_array(coalesce(priv.k('hr_extra'),''),','))) then raise exception 'قسم الموارد البشرية للإدارة بس' using errcode='42501'; end if;$a$,$a$if w.email is null then raise exception 'الصفحة دي لموظفين الشركة بس' using errcode='42501'; end if; fu:=w.email=any(string_to_array(coalesce(priv.k('hr_full'),''),','));
 if p_kind='me' then return jsonb_build_object('full',fu); end if;
 if not fu then
  if p_kind='home' then return jsonb_build_object('me',w.name,'full',false,'at',priv.k('apps_at')); end if;
  if p_kind not in('list','one','con','pics') or p_kind='list' and coalesce(p->>'g','') not in('con','gcon','gsup') or p_kind='one' and not exists(select 1 from public.pva_hr z where z.id=(p->>'id')::bigint and z.g in('gcon','gsup')) then raise exception 'المسموح لحسابك المقاولين بس' using errcode='42501'; end if;
 end if;
 if p_kind='con' then return (select jsonb_build_object('one',jsonb_build_object('id',z.id,'e',z.r->>'e','x',z.r->>'x','m',z.r->>'m','l',z.last,'o',z.note)) from public.pva_apps z where z.id=(p->>'id')::bigint and priv.app_on(z)); end if;
 if p_kind='pics' then return jsonb_build_object('l',(select coalesce(jsonb_agg(distinct l),'[]') from public.pva_apps z,unnest(z.links) l where (z.id=(p->>'id')::bigint or z.same_as=(p->>'id')::bigint) and exists(select 1 from public.pva_apps y where y.id=(p->>'id')::bigint and priv.app_on(y)))); end if;$a$],
[$a$'adm',w.role='admin'$a$,$a$'full',true$a$],
[$a$if w.role<>'admin' then raise exception 'تشغيل وقفل الوظايف للإدارة بس' using errcode='42501'; end if;$a$,$a$$a$],
[$a$  if t is distinct from a.st and (t in('offer','hire','no') or a.st in('offer','hire','no')) and w.role<>'admin' then raise exception 'العرض والتعيين والرفض للإدارة بس' using errcode='42501'; end if;$a$,$a$$a$] ] loop if length(d)-length(replace(d,r[1],''))<>length(r[1]) then raise exception 'no match: %',left(r[1],60); end if; d:=replace(d,r[1],r[2]); end loop; execute d; end $do$;
do $do$ declare d text:=pg_get_functiondef('priv.hr_note(int)'::regprocedure); begin if position('b,null,null,false)' in d)=0 then raise exception 'note'; end if; execute replace(d,'b,null,null,false)',$a$b,'hr',null,false)$a$); end $do$;
