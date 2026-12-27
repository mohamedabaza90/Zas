-- Runs after attendance-simple.sql. The person's own screen gets only their place and hours; nothing here changes what management sees.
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
 if p_kind='link' then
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

 -- A person sees where they are and how long they have worked. The route and the day's analysis are for management only.
 select * into o from public.pva_att where user_id=u and out_at is null and in_at>now()-interval '14 hours' order by in_at desc limit 1;
 return jsonb_build_object('admin',false,'name',w.name,'now',now(),'linked',exists(select 1 from public.pva_att_people where user_id=u and token_hash is not null),
  'open',case when o.id is not null then jsonb_build_object('in',o.in_at,'site',(select z.name from priv.att_place(o.in_lat,o.in_lng,o.in_acc) z),'last',(select max(at) from public.pva_att_points where att_id=o.id)) end,
  'done',(select jsonb_build_object('sec',coalesce(round(extract(epoch from sum(s.out_at-s.in_at))),0),'in',min(s.in_at),'out',max(s.out_at)) from public.pva_att s
   where s.user_id=u and s.out_at is not null and s.day=coalesce(o.day,(now() at time zone 'Africa/Cairo')::date)));
end $$;
