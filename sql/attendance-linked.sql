-- "Linked" now means the phone has really sent a point, not that the person pressed the button. The set-up steps stay on screen until then,
-- and management sees who is not sending.
do $do$
declare e record; d text; begin
 create or replace function priv.att_live(u uuid) returns boolean language sql stable set search_path to '' as
 $f$ select exists(select 1 from public.pva_att_people y where y.user_id=u and y.token_hash is not null) and exists(select 1 from public.pva_att a join public.pva_att_points x on x.att_id=a.id where a.user_id=u) $f$;
 revoke execute on function priv.att_live(uuid) from public,anon,authenticated;
 for e in select * from (values
  (1,'priv.att_driver(public.pva_att_free)','exists(select 1 from public.pva_att_people x where x.user_id=s.user_id and x.token_hash is not null)','priv.att_live(s.user_id)'),
  (2,'priv.att_row(public.pva_att)','exists(select 1 from public.pva_att_people z where z.user_id=s.user_id and z.token_hash is not null)','priv.att_live(s.user_id)'),
  (3,'priv.att_report(date)','exists(select 1 from public.pva_att_people y where y.user_id=f.user_id and y.token_hash is not null)','priv.att_live(f.user_id)'),
  (4,'public.pva_att(text,jsonb)','exists(select 1 from public.pva_att_people where user_id=u and token_hash is not null)','priv.att_live(u)')) v(n,f,a,b) order by n
 loop
  d:=pg_get_functiondef(e.f::regprocedure);
  if (length(d)-length(replace(d,e.a,'')))/length(e.a)<>1 then raise exception 'patch % did not match once in %',e.n,e.f; end if;
  execute replace(d,e.a,e.b);
 end loop; end $do$;
