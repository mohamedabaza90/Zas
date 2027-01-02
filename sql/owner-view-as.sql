-- the owner opens the system as one of the staff and sees exactly what that person sees.
-- everything runs inside a block that is always undone, so nothing done while watching is ever kept
create or replace function public.pva_as(p_as text, p_fn text, p jsonb default '{}'::jsonb)
returns jsonb language plpgsql security definer set search_path to '' as $function$
declare w record; t public.pva_staff; f record; a text; r jsonb; c jsonb; n0 bigint; n1 bigint; begin
 select * into w from priv.who(null,null);
 if w.email is null or not priv.boss(w.email) then raise exception 'المشاهدة بحساب حد تاني لمحمد أباظة بس' using errcode='42501'; end if;
 select * into t from public.pva_staff where email=lower(trim(p_as)) and active;
 if not found then raise exception 'الحساب ده مش موجود أو موقوف' using errcode='42501'; end if;
 if t.user_id is null then raise exception '% لسه ما فعّلش حسابه',t.name using errcode='42501'; end if;
 select x.oid,x.proargnames,x.proargtypes,x.prorettype into f from pg_catalog.pg_proc x where x.pronamespace='public'::regnamespace and x.proname=p_fn and p_fn ~ '^pva_[a-z_]+$' and p_fn<>'pva_as' and pg_catalog.has_function_privilege('authenticated',x.oid,'execute');
 if not found then raise exception 'إجراء غير معروف'; end if;
 if exists(select 1 from jsonb_object_keys(coalesce(p,'{}')) k where not k=any(coalesce(f.proargnames,'{}'))) then raise exception 'إجراء غير معروف'; end if;
 select string_agg(format('%I => %L::%s',k.key,case when jsonb_typeof(k.value)='null' then null else p->>k.key end,format_type(f.proargtypes[array_position(f.proargnames,k.key)-1],null)),',') into a from jsonb_each(coalesce(p,'{}')) k;
 select coalesce(sum(n_tup_ins+n_tup_upd+n_tup_del),0) into n0 from pg_catalog.pg_stat_xact_user_tables where schemaname !~ '^pg_temp';
 begin
  c:=coalesce(nullif(current_setting('request.jwt.claims',true),''),'{}')::jsonb||jsonb_build_object('sub',t.user_id,'email',t.email);
  perform set_config('request.jwt.claims',c::text,true),set_config('request.jwt.claim.sub',t.user_id::text,true);
  if f.prorettype='void'::regtype then execute format('select public.%I(%s)',p_fn,coalesce(a,'')); else execute format('select to_jsonb(public.%I(%s))',p_fn,coalesce(a,'')) into r; end if;
  select coalesce(sum(n_tup_ins+n_tup_upd+n_tup_del),0) into n1 from pg_catalog.pg_stat_xact_user_tables where schemaname !~ '^pg_temp';
  raise exception using errcode='ZASRB',message='undo';
 exception when sqlstate 'ZASRB' then null; end;
 if n1>n0 and coalesce(p->>'p_kind','') not in('state','me') then raise exception 'إنت بتتفرج بس على شاشة %. مفيش حاجة اتحفظت.',t.name using errcode='ZVIEW'; end if;
 return r; end $function$;
revoke all on function public.pva_as(text,text,jsonb) from public,anon;
grant execute on function public.pva_as(text,text,jsonb) to authenticated;
