-- Owner's decision, 27 Dec 2026: the first lateness of a month is a warning with no deduction, however long. Deductions start with the second.
-- Steps after that stay as they were: up to an hour a quarter then half a day, over an hour by its own count (second half a day, third a full day).
do $do$
declare e record; d text; f regprocedure:='priv.att_month(text,date)'; begin
 d:=pg_get_functiondef(f);
 for e in select * from (values
  (1,'least(row_number() over(partition by c order by day),3)::int n from c)','least(row_number() over(partition by c order by day),3)::int n,c in(1,2) and row_number() over(partition by c in(1,2) order by day)=1 fl from c)'),
  (2,'case c when 1 then (array[0,.25,.5])[n]','case when fl then 0 when c=1 then (array[.25,.25,.5])[n]'),
  (3,'when 2 then (array[.25,.5,1])[n] when 3 then','when c=2 then (array[.25,.5,1])[n] when c=3 then'),
  (4,'count(*) filter(where c in(1,3) and n=1) wn','count(*) filter(where fl or c=3 and n=1) wn'),
  (5,'''w'',c in(1,3) and n=1)','''w'',fl or c=3 and n=1)')) v(n,a,b) order by n
 loop
  if (length(d)-length(replace(d,e.a,'')))/length(e.a)<>1 then raise exception 'patch % did not match once',e.n; end if;
  d:=replace(d,e.a,e.b);
 end loop; execute d; end $do$;
