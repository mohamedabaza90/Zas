"""Builds the dated Drive copy of the ZAS system. Usage: python3 -I backup.py <file with the saved result of select priv.backup()> <output folder>
Contains no data. Prints one JSON line: file names, sha256, log_id and totals. Values, not formulas: it is a snapshot."""
import json,sys,os,re,hashlib,datetime as D
from zoneinfo import ZoneInfo
from openpyxl import Workbook
from openpyxl.styles import Font,PatternFill,Alignment,Border,Side
def load(p):
    t=open(p,encoding='utf-8').read()
    def find(o):
        if isinstance(o,dict):
            if 'items' in o and 'log_id' in o: return o
            for v in o.values():
                r=find(v)
                if r: return r
        elif isinstance(o,list):
            for v in o:
                r=find(v)
                if r: return r
        elif isinstance(o,str) and '"log_id"' in o:
            for m in re.finditer(r'[\[{]',o):
                try: v,_=json.JSONDecoder().raw_decode(o[m.start():])
                except ValueError: continue
                r=find(v)
                if r: return r
    try: r=find(json.loads(t))
    except ValueError: r=find(t)
    if not r: sys.exit('no backup data in the file')
    return r
d=load(sys.argv[1]);out=sys.argv[2];os.makedirs(out,exist_ok=True);TZ=ZoneInfo('Africa/Cairo')
g=lambda k:d.get(k) or []
def ts(x): return D.datetime.fromisoformat(re.sub(r'\.(\d+)',lambda m:'.'+m[1][:6].ljust(6,'0'),x)).astimezone(TZ).strftime('%Y-%m-%d %H:%M') if x else None
stamp=ts(d['at']);name='ZAS - نسخة '+stamp.replace(' ',' ').replace(':','-')
t=Side(style='thin',color='BFC4C4');B=Border(t,t,t,t);DK=PatternFill('solid',fgColor='111A1C');GR=PatternFill('solid',fgColor='EFF0EC');N='#,##0.00;[Red]-#,##0.00;0';Q='#,##0.##';RED='C02F14'
wb=Workbook();wb.remove(wb.active)
def safe(v): return "'"+v if isinstance(v,str) and v[:1] in '=+@' else v
def sh(n,w):
    s=wb.create_sheet(n);s.sheet_view.rightToLeft=True;s.sheet_view.showGridLines=False
    for i,x in enumerate(w): s.column_dimensions[chr(65+i)].width=x
    s.page_setup.orientation='landscape';s.page_setup.paperSize=9;s.page_setup.fitToWidth=1;s.page_setup.fitToHeight=0;s.sheet_properties.pageSetUpPr.fitToPage=True;return s
def put(s,r,c,v,b=False,col=None,fill=None,nf=None,al='center'):
    x=s.cell(r,c,safe(v));x.font=Font(name='Arial',size=10,bold=b,color=col);x.alignment=Alignment(horizontal=al,vertical='center',wrap_text=True,readingOrder=2);x.border=B
    if fill:x.fill=fill
    if nf:x.number_format=nf
def title(s,v,r=1,z=13):
    x=s.cell(r,1,v);x.font=Font(name='Arial',size=z,bold=r==1);x.alignment=Alignment(horizontal='right',readingOrder=2)
def head(s,r,H):
    for i,h in enumerate(H,1): put(s,r,i,h,True,'FFFFFF',DK)
    s.freeze_panes=s.cell(r+1,1);s.print_title_rows=f'{r}:{r}'
def table(n,W,H,rows,nf={},right=()):
    s=sh(n,W);head(s,1,H)
    for r,row in enumerate(rows,2):
        for k,v in enumerate(row,1): put(s,r,k,v,nf=nf.get(k),al='right' if k in right else 'center')
    if not rows: put(s,2,1,'لسه مفيش',al='right')
    return s
P=g('projects');nm={p['id']:p['name'] for p in P};its={i['id']:i for i in g('items')};mats={m['id']:m for m in g('mats')};short=lambda i:(i['descr'] or '').replace('\n',' ')[:120]
S=sh('الملخص',[34,26,14,18,18,20,12,44]);title(S,'منظومة ZAS، نسخة '+stamp,1,14);title(S,'نسخة للحفظ بالجنيه المصري قبل الإشراف. الشغل على الموقع: https://mohamedabaza90.github.io/Zas/',2,10);head(S,4,['المشروع','العميل','نسبة الإشراف','Planned','Actual','المتبقي','عدد البنود','ملف المقايسة'])
T=[0,0,0];r=5;used=set()
for p in P:
    L=[i for i in g('items') if i['project_id']==p['id']];pl=sum(i['qty']*i['rate'] for i in L if not i['extra']) if L else None;ac=sum((i['act_mat'] or 0)+(i['act_lab'] or 0) for i in L) if L else None
    for k,v in enumerate([p['name'],p['client'],p['fee'],pl,ac,None if pl is None else pl-ac,len(L) or None,p['src'] or 'المقايسة لسه ما اترفعتش'],1): put(S,r,k,v,k==1,nf={3:'0%',4:N,5:N,6:N}.get(k),al='right' if k in(1,8) else 'center')
    r+=1
    if not L: continue
    T=[T[0]+pl,T[1]+ac,T[2]+len(L)];tn=re.sub(r'[\\/*?:\[\]]',' ',p['name'])[:28];b0=tn;z=2
    while tn in used: tn=f'{b0} {z}';z+=1
    used.add(tn);s=sh(tn,[10,46,11,10,12,15,10,14,14,15,11,10,15,15,10,12,12,10,12,12,16,26,28,20,13,13]);title(s,f"{p['name']}، {p['client'] or ''}");head(s,3,['كود البند','البند','الوحدة','الكمية المخططة','سعر الوحدة','Planned','الكمية الفعلية','خامات فعلي','مصنعيات فعلي','Actual','نسبة الإنجاز','تم','ETC','EAC','أيام مخطط','البدء المخطط','الانتهاء المخطط','أيام فعلي','البدء الفعلي','الانتهاء الفعلي','فرق الانتهاء (يوم)','سبب التأخير','ملاحظات','الفراغ','البدء الأصلي','الانتهاء الأصلي']);k=4;sm=[0]*4
    for c in [c for c in g('chapters') if c['project_id']==p['id']]:
        C=[i for i in L if i['chapter_id']==c['id']]
        if not C: continue
        for q in range(1,25): put(s,k,q,c['name'] if q==1 else None,True,fill=GR,al='right')
        s.merge_cells(start_row=k,start_column=1,end_row=k,end_column=24);k+=1
        for i in C:
            ex,ca=i['extra'],i['cancelled'];pl=None if ex else i['qty']*i['rate'];a=None if i['act_mat'] is None and i['act_lab'] is None else (i['act_mat'] or 0)+(i['act_lab'] or 0);e,h=i['est_etc'],i['est_eac']
            if ex or ca: e=h=None
            else:
                if h is None: h=e+(a or 0) if e is not None else max(pl,a or 0)
                if e is None: e=max(0,h-(a or 0))
            no=' | '.join(x for x in[i['boq_note'],i['note']] if x) or None
            pe,ae=i['plan_end'],i.get('act_end');dy=lambda x:D.date.fromisoformat(x);NOW=dy(stamp[:10]);dl=None if ca or not pe else (dy(ae)-dy(pe)).days if ae else None if (i['progress'] or 0)>=100 or i['done'] else (NOW-dy(pe)).days if NOW>dy(pe) else None
            row=[i['code'],(i['descr'] or '')+('\n(خارج المقايسة)' if ex else '\n(ملغي)' if ca else ''),i['unit'],None if ex else i['qty'],None if ex else i['rate'],pl,i['act_qty'],i['act_mat'],i['act_lab'],a,None if i['progress'] is None else i['progress']/100,{True:'تم',False:'ما تمش'}.get(i['done']),e,h,i['plan_days'],i['plan_start'],i['plan_end'],i.get('act_days'),i.get('act_start'),i.get('act_end'),dl,i.get('delay_why'),no,i['room'],i.get('base_s'),i.get('base_e')]
            hot={7:not ex and i['act_qty'] is not None and i['act_qty']>i['qty'],10:a is not None and pl is not None and a>pl+.005,21:dl is not None and dl>0}
            for q,v in enumerate(row,1): put(s,k,q,v,bool(hot.get(q)),RED if hot.get(q) else None,nf={4:Q,5:N,6:N,7:Q,8:N,9:N,10:N,11:'0%',13:N,14:N}.get(q),al='right' if q in(2,22,23) else 'center')
            s.row_dimensions[k].height=min(400,max(18,14*max(sum(max(1,-(-len(x)//48)) for x in row[1].split('\n')),-(-len(no or '')//26))+4));k+=1
            for j,v in enumerate((pl,a,e,h)): sm[j]+=v or 0
    for q in range(1,25): put(s,k,q,{2:'الإجمالي',6:sm[0],10:sm[1],13:sm[2],14:sm[3]}.get(q),True,fill=GR,nf=N)
for k,v in enumerate(['الإجمالي',None,None,T[0],T[1],T[0]-T[1],T[2],None],1): put(S,r,k,v,True,fill=GR,nf=N if k in(4,5,6) else None)
I=lambda x:its.get(x) or {'code':None,'descr':'(بند اتحذف)'}
table('الدفعات',[26,10,40,12,13,24,34,15,15,18,17,24],['المشروع','كود البند','البند','النوع','التاريخ','لمين','البيان','المبلغ','الحالة','سجلها','وقت التسجيل','قرار الإدارة'],[[nm.get(e['project_id']),I(e['item_id'])['code'],short(I(e['item_id'])),'خامات' if e['part']=='am' else 'مصنعيات',e['day'],e['payee'],e['descr'],e['amount'],{'ok':'محسوبة','wait':'مستنية موافقة','no':'مرفوضة'}[e['st']],e['by_name'],ts(e['at']),' '.join(x for x in[e['dec_by'],ts(e['dec_at']),e['dec_note']] if x) or None] for e in g('entries')],{8:N},(3,7))
got={}
for x in g('rcv'): got[x['mat_id']]=got.get(x['mat_id'],0)+x['qty']
table('الخامات المخططة',[26,10,40,26,12,14,14,14],['المشروع','كود البند','البند','الخامة','الوحدة','المخطط','وصل','الباقي'],[[nm.get(m['project_id']),I(m['item_id'])['code'],short(I(m['item_id'])),m['name'],m['unit'],m['qty'] if m['qty'] is not None else 'خارج القايمة',got.get(m['id'],0),None if m['qty'] is None else m['qty']-got.get(m['id'],0)] for m in g('mats')],{6:Q,7:Q,8:'#,##0.##;[Red]-#,##0.##;0'},(3,))
table('الخامات الواردة',[26,10,26,13,12,12,34,18,17],['المشروع','كود البند','الخامة','التاريخ','الكمية','الوحدة','ملاحظة','سجلها','وقت التسجيل'],[[nm.get(x['project_id']),I(mats[x['mat_id']]['item_id'])['code'],mats[x['mat_id']]['name'],x['day'],x['qty'],mats[x['mat_id']]['unit'],x['note'],x['by_name'],ts(x['at'])] for x in g('rcv')],{5:Q},(7,))
U=lambda i:'%' if re.sub('ة$','ه',(i.get('unit') or '').strip()) in('مقطوعيه','فاتوره','') else i.get('unit')
ST={'pm':'عند مدير المشروعات','tech':'عند المكتب الفني','ok':'معتمد للصرف'};BN={b['id']:b for b in g('bills')};run_={};DAY=[]
for x in sorted(g('days'),key=lambda x:(x['day'] or '',x['id'])):
    if x['qty'] is not None: run_[x['item_id']]=round(run_.get(x['item_id'],0)+x['qty'],4)
    b=BN.get(x['bill_id']);DAY.append([nm.get(x['project_id']),I(x['item_id'])['code'],short(I(x['item_id'])),'رصيد من الشيت' if x['opening'] else 'توريد' if I(x['item_id']).get('kind')=='m' else 'تنفيذ',x['day'],x['qty'],U(I(x['item_id'])),run_.get(x['item_id']),x['who'],x['ref'],x['note'],x['by_name'],ts(x['at']),b and b['no']])
table('التسجيل اليومي',[26,10,40,14,13,12,12,14,24,16,34,18,17,10],['المشروع','كود البند','البند','النوع','التاريخ','الكمية','الوحدة','الإجمالي بعدها','المقاول / المورد','الفاتورة','ملاحظات','سجلها','وقت التسجيل','بيان رقم'],DAY,{6:Q,8:Q},(3,11))
table('بيانات الأسبوع',[26,8,13,24,20,20],['المشروع','رقم','حتى','الحالة','راجعه مدير المشروعات','اعتمده المكتب الفني'],[[nm.get(b['project_id']),b['no'],b['upto'],ST.get(b['st'],b['st']),b['pm_by'],b.get('tech_by')] for b in g('bills')])
table('المستخلصات',[26,8,24,10,40,12,12,12,12,14,12,14,22],['المشروع','بيان','المقاول / المورد','كود البند','البند','السابق','الحالي','الإجمالي','السعر','قيمة الحالي','ضمان 10%','بعد الضمان','الحالة'],[[nm.get(x['project_id']),(BN.get(x['bill_id']) or {}).get('no'),x['who'],I(x['item_id'])['code'],short(I(x['item_id'])),x['prev'],x['qty'],x['prev']+x['qty'],x['rate'],x['amount'],x['ret'],x['amount']-x['ret'],'فوق المخطط، مستني موافقة' if x['hold'] else 'معتمد'] for x in g('dues')],{6:Q,7:Q,8:Q,9:N,10:N,11:N,12:N},(5,))
WY={'client':'طلب من العميل','market':'سعر السوق','us':'على الشركة'}
table('أرصدة العملاء',[28,26,12,14,18,18,22],['المشروع','العميل','الإشراف','البداية حتى','العميل دفع قبلها','اتصرف قبلها','أكدها'],[[p['name'],p['client'],p['fee'],p.get('open_day'),p.get('open_in'),p.get('open_out'),p.get('open_ok') or 'محتاج تأكيد'] for p in P],{3:'0.##%',5:N,6:N})
table('دفعات العميل',[26,16,13,15,12,20,30,18,17,26],['المشروع','النوع','التاريخ','المبلغ','الطريقة','رقم الإيصال','ملاحظات','سجلها','وقت التسجيل','ملغية'],[[nm.get(x['project_id']),'شراها العميل' if x['kind']=='buy' else 'دفعة',x['day'],x['amount'],x['method'],x['ref'],x['note'],x['by_name'],ts(x['at']),x['void_why']] for x in g('receipts')],{4:N},(7,))
SG={z['id']:z for z in g('stages')};FE={p['id']:p['fee'] or 0 for p in P};SV={}
for i in g('items'):
    if i.get('stage_id') and not i['extra'] and not i['cancelled']: SV[i['stage_id']]=SV.get(i['stage_id'],0)+i['qty']*i['rate']
table('الدفعات المتفق عليها',[28,10,18,16,18],['المشروع','الدفعة','البنود قبل الإشراف','الإشراف','إجمالي الدفعة'],[[nm.get(z['project_id']),z['no'],SV.get(z['id'],0),z['amount']-z['amount']/(1+FE[z['project_id']]) if z['amount'] is not None else SV.get(z['id'],0)*FE[z['project_id']],z['amount'] if z['amount'] is not None else SV.get(z['id'],0)*(1+FE[z['project_id']])] for z in g('stages')],{3:N,4:N,5:N})
table('بنود الدفعات',[26,10,60,10,18],['المشروع','كود البند','البند','الدفعة','سبب الزيادة'],[[nm.get(i['project_id']),i['code'],short(i),(SG.get(i.get('stage_id')) or {}).get('no'),WY.get(i.get('over_why'))] for i in g('items') if i.get('stage_id') or i.get('over_why')],{},(3,))
table('المقاولين والفئات',[26,10,40,26,14,18],['المشروع','كود البند','البند','المقاول','الفئة','سجلها'],[[nm.get(x['project_id']),I(x['item_id'])['code'],short(I(x['item_id'])),x['who'],x['rate'],x['by_name']] for x in g('subs')],{5:N},(3,))
table('المستخلصات الصادرة',[26,10,26,28,16,14,14,16,18,17],['المشروع','رقم','المقاول','البند','إجمالي الأعمال','خصومات','ما سبق صرفه','صافي المستحق','نزّله','الوقت'],[[nm.get(x['project_id']),x['no'],x['who'],x['work'],x['total'],x['disc'],x['paid'],x['net'],x['by_name'],ts(x['at'])] for x in g('certs')],{5:N,6:N,7:N,8:N})
R={'admin':'الإدارة','ceo':'الإدارة','pm':'مدير المشروعات','tech':'المكتب الفني','fin':'الحسابات','site':'مهندس موقع','sales':'السيلز','driver':'السواق'}
rl=lambda x:R.get(x['role'],x['role'])
table('الفريق',[26,20,38,44,16],['الاسم','الدور','الإيميل','المشاريع','الحساب'],[[x['name'],rl(x),x['email'],'، '.join(nm.get(p,p) for p in x['pj'] or []) if x['role']=='site' else 'الكل','مفعّل' if x['on'] else 'لسه ما فعّلش'] for x in sorted(g('staff'),key=lambda x:(list(R).index(x['role']) if x['role'] in R else 99,x['name'] or ''))])
A={'set:aq':'الكمية الفعلية','set:p':'نسبة الإنجاز','set:dn':'تم / ما تمش','set:s':'البدء المخطط','set:e':'الانتهاء المخطط','set:g':'أيام التنفيذ المخططة','set:as':'البدء الفعلي','set:ae':'الانتهاء الفعلي','set:ag':'أيام التنفيذ الفعلية','set:why':'سبب التأخير','set:note':'ملاحظات','set:room':'الفراغ','set:etc':'ETC','set:eac':'EAC','set:xq':'الكمية المخططة','set:xr':'سعر المقايسة','set:xd':'توصيف البند','set:xc':'كود البند','set:xu':'وحدة البند','set:xk':'نوع البند','set:xx':'إلغاء البند','ent:add':'دفعة جديدة','ent:edit':'تعديل دفعة','ent:del':'حذف دفعة','ent:yes':'موافقة على دفعة','ent:no':'رفض دفعة','recv':'خامات وصلت','mat:add':'خامة مخططة','mat:edit':'تعديل خامة مخططة','mat:del':'حذف خامة مخططة','bill:make':'بيان أعمال جديد','bill:refresh':'تحديث بيان','bill:ok':'اعتماد بيان','bill:back':'رجوع بيان','day:add':'تسجيل يومي','day:edit':'تعديل تسجيل يومي','day:del':'حذف تسجيل يومي','bill:pay':'صرف مستخلص','bill:retpay':'صرف ضمان','bill:yes':'موافقة على مستخلص فوق المخطط','reset':'مسح التجريبي','client:recv':'دفعة من العميل','client:void':'إلغاء دفعة عميل','client:open':'أرقام بداية العميل','client:fee':'نسبة الإشراف','client:stage':'دفعة متفق عليها','client:stagedel':'مسح دفعة متفق عليها','client:assign':'توزيع بنود على دفعة','client:why':'سبب زيادة','sub':'مقاول وسعر','cert':'مستخلص صادر','import':'رفع مقايسة','admin:invite':'كود تفعيل','admin:staff':'تعديل الفريق','admin:sitecode':'كود مشروع','staff:add':'إضافة على مشروع','staff:remove':'إزالة من مشروع'}
def lv(a,v):
    if v and a.startswith('ent:') and v[:1]=='{':
        try: j=json.loads(v)
        except ValueError: return v
        return '، '.join(str(x) for x in[j.get('amount') or j.get('amt'),j.get('payee'),j.get('descr') or j.get('d'),j.get('day'),j.get('why')] if x) or None
    return v[:1000] if v else v
item=lambda l:l['ref_id'] in its and l['action'].split(':')[0] in('set','ent','mat','recv','sub','day')
s=table('سجل الحركات',[17,24,26,20,10,40,40,40],['الوقت','مين','المشروع','الحركة','كود البند','البند','قبل','بعد'],[[ts(l['at']),l['actor'],nm.get(l['project_id']),A.get(l['action']) or A.get(':'.join(l['action'].split(':')[:2])) or l['action'],its[l['ref_id']]['code'] if item(l) else None,short(its[l['ref_id']]) if item(l) else None,lv(l['action'],l['old']),lv(l['action'],l['new'])] for l in reversed(g('log'))],{},(6,7,8))
s.auto_filter.ref=f'A1:H{max(2,s.max_row)}'
X=os.path.join(out,name+'.xlsx');J=os.path.join(out,name+' - استرجاع.json');wb.save(X)
with open(J,'w',encoding='utf-8') as f: json.dump(d,f,ensure_ascii=False)
H=lambda p:hashlib.sha256(open(p,'rb').read()).hexdigest()
print(json.dumps({'log_id':d['log_id'],'xlsx':os.path.abspath(X),'xlsx_sha256':H(X),'json':os.path.abspath(J),'json_sha256':H(J),'planned':round(T[0],2),'actual':round(T[1],2),'items':T[2],'moves':len(g('log'))},ensure_ascii=False))
