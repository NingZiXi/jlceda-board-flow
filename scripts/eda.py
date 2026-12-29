"""立创EDA 专业版（lceda-pro CLI）的读写工具。只有 swap --apply、reopen --save 会改工程，其余只读。
python eda.py <命令> --job <任务目录> ...
  init [--session ID]        认出打开的工程，写 job.json
  pull [--tag 名]            读回板子全部数据（毫米）→ state/board.json
  backup [--tag 名]          原理图每页 + PCB 源码存盘
  diff A.json B.json         比两次 pull：哪些元件/数量/焊盘变了
  netlist [--design d.json]  读网络表；给了设计表就逐脚比对断开/短路
  drc                        板子规则检查（PCB 页）+ 原理图检查
  reopen [--save]            关掉重开 PCB（写完线后必须做，否则连通性是旧的）
  swap C9=型号[|备选..] ...   换元件；默认只检查，--apply 才写
  export --out 目录          原理图 PDF、元件清单 xlsx
  gerber 层号 ... --out 目录 逐层导出 Gerber"""
import argparse,base64,io,json,os,re,shutil,subprocess,sys,tempfile,time,zipfile
MM=.0254
SYS_LIB='0819f05c4eef4c71ace90d822a990e87'      # 立创系统库；init 会重新读取

class Eda:
    def __init__(s,job):
        s.job=job;s.f=os.path.join(job,'job.json');s.c=json.load(open(s.f,encoding='utf-8')) if os.path.exists(s.f) else {}
        s.cli=s.c.get('cli') or shutil.which('lceda-pro') or shutil.which('easyeda-pro') or next((p for p in('D:/lceda-pro/lceda-pro.exe','C:/Program Files/lceda-pro/lceda-pro.exe','C:/Program Files/easyeda-pro/easyeda-pro.exe') if os.path.exists(p)),None)
        if not s.cli: raise SystemExit('找不到 lceda-pro，先用 easyeda-cli 技能探测安装位置')
    def save(s): os.makedirs(s.job,exist_ok=True);json.dump(s.c,open(s.f,'w',encoding='utf-8'),ensure_ascii=False,indent=1)
    def raw(s,*a): 
        r=subprocess.run([s.cli,*a],capture_output=True,encoding='utf-8',errors='replace').stdout;return json.loads(r[r.index('{'):])
    def inv(s,js,timeout=60000):
        """js 是异步函数体，用 return 返回。前台命令约 2 分钟就会被切到后台，单次不要超过 110 秒。"""
        fd,p=tempfile.mkstemp(suffix='.js');os.write(fd,js.encode('utf-8'));os.close(fd)      # 各用各的临时文件，避免两个脚本互相覆盖
        try: r=s.raw('invoke','--session',s.c['session'],'--code-file',p,'--timeout',str(timeout))
        finally: os.unlink(p)
        if not r['ok']: raise RuntimeError(json.dumps(r['error'],ensure_ascii=False)[:600])
        return r.get('value')
    def open(s,uuid):
        """切到某页并等它就绪。分成几次小调用：合成一次时偶尔会整个卡到超时。"""
        tab=uuid+'@'+s.c['project'];s.inv("await eda.dmt_EditorControl.openDocument('%s');return 1"%uuid,30000)
        s.inv("return await eda.dmt_EditorControl.waitForDocumentReady('%s',20000)"%tab,30000)
        if (s.inv("return await eda.dmt_SelectControl.getCurrentDocumentInfo()",20000) or {}).get('uuid')!=uuid: s.inv("await eda.dmt_EditorControl.activateDocument('%s');return 1"%tab,20000)
        time.sleep(1.5);return tab
    def pages(s):
        L=s.inv("return (await eda.dmt_Schematic.getAllSchematicsInfo()).map(x=>({name:x.name,uuid:x.uuid,page:x.page.map(p=>({name:p.name,uuid:p.uuid}))}))",30000)
        return next(x for x in L if x['uuid']==s.c['schematic']) if s.c.get('schematic') else L[0]
    def path(s,*a): p=os.path.join(s.job,*a);os.makedirs(os.path.dirname(p),exist_ok=True);return p

COUNT="const n={};for(const k of ['Line','Arc','Via','Fill','Pour','String','Image','Component'])n[k]=(await eda['pcb_Primitive'+k].getAllPrimitiveId()).length;"
PULL=COUNT+"""const g=(o,k)=>{try{return o['getState_'+k]()}catch(e){return null}};const src=p=>{try{return p?(p.polygon??(p.getSource?p.getSource():p)):null}catch(e){return null}};
const o={n,comps:[],lines:[],arcs:[],vias:[],fills:[],poured:[],outline:[]};
for(const c of await eda.pcb_PrimitiveComponent.getAll()){const id=g(c,'PrimitiveId');const ps=await eda.pcb_PrimitiveComponent.getAllPinsByPrimitiveId(id);const bb=await eda.pcb_Primitive.getPrimitivesBBox([id]);
 o.comps.push({id,ref:g(c,'Designator'),x:g(c,'X'),y:g(c,'Y'),rot:g(c,'Rotation'),layer:g(c,'Layer'),sku:g(c,'SupplierId'),mpn:g(c,'ManufacturerId'),bb,pads:(ps||[]).map(p=>[String(g(p,'PadNumber')),g(p,'X'),g(p,'Y'),g(p,'Rotation')||0,g(p,'Net')||'',g(p,'Layer'),g(p,'Pad'),g(p,'Hole')])})}
for(const l of await eda.pcb_PrimitiveLine.getAll())o.lines.push([g(l,'Net')||'',g(l,'Layer'),g(l,'StartX'),g(l,'StartY'),g(l,'EndX'),g(l,'EndY'),g(l,'LineWidth')]);
for(const l of await eda.pcb_PrimitiveArc.getAll())o.arcs.push([g(l,'Net')||'',g(l,'Layer'),g(l,'StartX'),g(l,'StartY'),g(l,'EndX'),g(l,'EndY'),g(l,'ArcAngle'),g(l,'LineWidth')]);
for(const v of await eda.pcb_PrimitiveVia.getAll())o.vias.push([g(v,'Net')||'',g(v,'X'),g(v,'Y'),g(v,'Diameter'),g(v,'HoleDiameter')]);
for(const f of await eda.pcb_PrimitiveFill.getAll())o.fills.push([g(f,'Net')||'',g(f,'Layer'),src(g(f,'ComplexPolygon'))]);
for(const p of await eda.pcb_PrimitivePoured.getAll())o.poured.push([g(p,'Net')||'',g(p,'Layer'),(g(p,'PourFills')||[]).map(q=>[q.fill,q.lineWidth,src(q.path)])]);
for(const p of await eda.pcb_PrimitivePolyline.getAll())if(g(p,'Layer')===11)o.outline.push([g(p,'LineWidth'),src(g(p,'Polygon'))]);
globalThis.__jb=JSON.stringify(o);return globalThis.__jb.length"""
def fetch(e,n,var='__jb'): return ''.join(e.inv('return globalThis.%s.slice(%d,%d)'%(var,i,i+2000000),60000) for i in range(0,n,2000000))
def pull(e,tag='board'):
    e.open(e.c['pcb']);d=json.loads(fetch(e,e.inv(PULL,110000)));p=e.path('state',tag+'.json');json.dump(d,open(p,'w',encoding='utf-8'),ensure_ascii=False);return d,p
def backup(e,tag=None,pages=None):
    tag=tag or time.strftime('%m%d-%H%M%S');out=[]
    P=e.pages();L=[(p['name'],p['uuid']) for p in P['page'] if not pages or p['name'] in pages]+[('PCB',e.c['pcb'])]
    for nm,u in L:
        e.open(u);n=e.inv("const f=await eda.sys_FileManager.getDocumentSource();globalThis.__jb=typeof f==='string'?f:await f.text();return globalThis.__jb.length",60000);t=fetch(e,n)
        if len(t)!=n: raise RuntimeError('备份不完整 '+nm)
        f=e.path('backup',tag,re.sub(r'[\\/:*?"<>|]','_',nm)+'.txt');open(f,'w',encoding='utf-8',newline='').write(t);out.append((nm,n))
    return tag,out
def diff(a,b):
    A={c['ref']:c for c in a['comps']};B={c['ref']:c for c in b['comps']};o=[]
    for k in a['n']:
        if a['n'][k]!=b['n'].get(k): o.append(('数量',k,a['n'][k],b['n'].get(k)))
    for r in sorted(set(A)|set(B)):
        x,y=A.get(r),B.get(r)
        if not x or not y: o.append(('元件',r,'有' if x else '无','有' if y else '无'));continue
        for k in('x','y','rot','layer','sku'):
            if x[k]!=y[k]: o.append((k,r,x[k],y[k]))
        if sorted(map(json.dumps,x['pads']))!=sorted(map(json.dumps,y['pads'])): o.append(('焊盘',r,'变了',''))
    key=lambda L:sorted(map(json.dumps,L))
    for k in('lines','arcs','vias','fills'):
        if key(a[k])!=key(b[k]): o.append(('走线',k,len(a[k]),len(b[k])))
    return o
def netlist(e):
    P=e.pages();e.open(P['page'][0]['uuid'])
    t=e.inv("await eda.sch_Document.waitForAllDocsConsistent({timeoutMs:60000});const n=await eda.sch_Netlist.getNetlist('JLCEDA');globalThis.__jb=typeof n==='string'?n:JSON.stringify(n);return globalThis.__jb.length",100000)
    n=json.loads(fetch(e,t));net={}
    for c in n['components'].values():
        r=c['props'].get('Designator')
        for p,v in (c.get('pins') or c.get('pinInfoMap') or {}).items():
            if isinstance(v,dict): p,v=str(v.get('number',p)),v.get('net','')
            net[r+'.'+str(p)]=v or ''
    return net
def compare(net,design):
    """design: {位号:{脚:网络}}。同一设计网络落到两个实际网络=断开；一个实际网络含两个设计网络=短路。"""
    m,b={}, {}
    for r,ps in design.items():
        for p,v in ps.items(): a=net.get('%s.%s'%(r,p));m.setdefault(v,set()).add(a);b.setdefault(a,set()).add(v)
    return {k:sorted(map(str,v)) for k,v in m.items() if len(v)>1 or None in v or '' in v},{str(k):sorted(v) for k,v in b.items() if k and len(v)>1}
def drc(e,sch=True):
    e.open(e.c['pcb']);r=e.inv("return await eda.pcb_Drc.check(true,false,true)",110000);p=[(g.get('name'),[(l['name'],len(l['list'])) for l in g.get('list',[])]) for g in r];s=None
    if sch: e.open(e.pages()['page'][0]['uuid']);s=e.inv("return (await eda.sch_Drc.check(true,false,true)).map(g=>[g.type,g.rule,(g.primitives||[]).map(p=>p.name).slice(0,12)])",60000)
    json.dump(dict(pcb=r,sch=s),open(e.path('state','drc.json'),'w',encoding='utf-8'),ensure_ascii=False);return p,s
def reopen(e,save=False):
    e.open(e.c['pcb'])
    if save and not e.inv("return await eda.pcb_Document.save()",60000): raise RuntimeError('保存失败')
    e.inv("return await eda.dmt_EditorControl.closeDocument('%s@%s')"%(e.c['pcb'],e.c['project']),30000);time.sleep(3);e.open(e.c['pcb'])
FIND="""const W=%s,o={};for(const c of await eda.sch_PrimitiveComponent.getAll()){const d=c.getState_Designator?.()||'';if(W.includes(d)){const i=c.getState_PrimitiveId();o[d]=[i,c.getState_SupplierId?.(),[c.getState_X(),c.getState_Y(),c.getState_Rotation(),c.getState_UniqueId?.(),(await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(i)).map(p=>[p.getState_PinNumber(),p.getState_X(),p.getState_Y()]).sort()]]}}return o"""
def swap(e,plan,apply):
    """plan {位号:[型号,备选...]}。原理图源数据替换 → 核对引脚 → 导入板子 → 只允许这些元件的料号变化。"""
    P=e.pages();where={}
    for p in P['page']:
        e.open(p['uuid']);f=e.inv(FIND%json.dumps(list(plan)),40000)
        for r,v in f.items(): where[r]=(p,v)
    miss=set(plan)-set(where)
    if miss: raise SystemExit('原理图里没有 '+','.join(miss))
    names=sorted({n for v in plan.values() for n in v})
    res=e.inv("return await eda.lib_Device.batchSearchDevices({queries:%s})"%json.dumps([dict(wd=n,limit=5) for n in names]),60000)
    ok={}
    for g in res:
        for d in g['devices']:
            if d['title'].lower()==g['wd'].lower(): a=d['attributes'];ok[g['wd']]=a.get('Supplier Part');print('库里有',g['wd'],a.get('Supplier Part'),a.get('Value'),a.get('Voltage Rating'),(d.get('footprint') or {}).get('displayTitle'))
    for r,v in plan.items(): print(r,'现在',where[r][1][1],'→',[(n,ok.get(n,'库里没有')) for n in v],'在页',where[r][0]['name'])
    if not apply: print('只检查，没有改动。确认后加 --apply');return
    a,_=pull(e,'before-swap');print('备份',backup(e,'swap-'+time.strftime('%m%d-%H%M%S'),{where[r][0]['name'] for r in plan}));want={}
    for r,v in plan.items():
        pg,(pid,_,_)=where[r]
        for n in v:
            if n not in ok: continue
            q=e.inv("return await eda.sch_SourcePrimitiveComponent.replace({projectId:'%s',schematicName:%s,pageName:%s,primitiveId:'%s',libraryUuid:'%s',name:%s})"%(e.c['project'],json.dumps(P['name']),json.dumps(pg['name']),pid,e.c.get('lib',SYS_LIB),json.dumps(n)),60000)
            if q['ok']: want[r]=ok[n];print(r,'→',n);break
            print(r,n,'被拒绝：',q['error']['message'][:60])       # 符号外框差超过 5% 会拒绝，且不产生改动
        else: raise SystemExit(r+' 的候选都换不上（已换的：%s），要么加备选，要么撤回'%list(want))
    for u in {where[r][0]['uuid'] for r in plan}:
        e.open(u);rs=[r for r in plan if where[r][0]['uuid']==u]
        for _ in range(8):
            f=e.inv(FIND%json.dumps(rs),40000)
            if all(r in f and f[r][1]==want[r] for r in rs): break
            time.sleep(1.5)                                                                  # 画布刷新比源数据慢
        bad=[r for r in rs if f[r][2]!=where[r][1][2]]
        if bad: raise SystemExit('引脚位置变了，不要保存：%s'%bad)
        print('原理图保存',e.inv('return await eda.sch_Document.save()',40000))
    e.open(e.c['pcb']);print('导入板子',e.inv("return await eda.pcb_Document.importChanges(undefined,true)",100000));time.sleep(5)
    b,_=pull(e,'after-swap');D=diff(a,b);x=[d for d in D if not(d[0]=='sku' and d[1] in plan)]
    print('变化',D)
    if x: raise SystemExit('出现预料外的变化，没有保存板子：%s'%x)
    reopen(e,True);c,_=pull(e,'after-swap');print('重开后预料外的变化',[d for d in diff(a,c) if not(d[0]=='sku' and d[1] in plan)]);print('规则检查',drc(e))
B64="if(!f)return null;const b=await new Promise(r=>{const q=new FileReader();q.onload=()=>r(String(q.result).split(',')[1]);q.readAsDataURL(f)});return [f.name,b]"
def getfile(e,expr,timeout=110000):
    r=e.inv("const f=await %s;%s"%(expr,B64),timeout)
    if not r: raise RuntimeError('没有导出文件')
    return r[0],base64.b64decode(r[1])
def export(e,out):
    os.makedirs(out,exist_ok=True);e.open(e.pages()['page'][0]['uuid'])
    _,b=getfile(e,"eda.sch_ManufactureData.getExportDocumentFile('s','PDF',{theme:'Black on White'},'All Schematic',{outputMethod:'Merged sheet'})")
    if b[:2]==b'PK': z=zipfile.ZipFile(io.BytesIO(b));b=z.read(next(n for n in z.namelist() if n.lower().endswith('.pdf')))      # 名为 PDF，实际是压缩包
    open(os.path.join(out,'原理图.pdf'),'wb').write(b);_,b=getfile(e,"eda.sch_ManufactureData.getBomFile('b','xlsx')");open(os.path.join(out,'元件清单.xlsx'),'wb').write(b)
def gerber(e,layers,out):
    os.makedirs(out,exist_ok=True);e.open(e.c['pcb']);R=[]
    for l in layers:                                                                         # 一次一层，合在一起会超过返回上限
        _,b=getfile(e,"eda.pcb_ManufactureData.getGerberFile('g',false,'mm',{integerNumber:4,decimalNumber:6},{metallicDrillingInformation:false,nonMetallicDrillingInformation:false,drillTable:false,flyingProbeTestingFile:false},[{layerId:%d,isMirror:false}])"%l)
        z=zipfile.ZipFile(io.BytesIO(b))
        for n in z.namelist():
            if re.search(r'\.g\w{1,2}$',n,re.I): open(os.path.join(out,os.path.basename(n)),'wb').write(z.read(n));R.append(os.path.basename(n))
    return R
def init(e,session):
    L=e.raw('session','list')['value'];L=L.get('sessions',L) if isinstance(L,dict) else L
    for x in L: print('会话',x.get('sessionId') or x.get('id'),x.get('origin'),x.get('title'),x.get('path'))
    ids=[x.get('sessionId') or x.get('id') for x in L]
    if not session and len(ids)!=1: raise SystemExit('有 %d 个会话，用 --session 指定；用户自己的会话只能用，不能关'%len(ids))
    e.c=dict(cli=e.cli,session=session or ids[0]);p=e.inv("return await eda.dmt_Project.getCurrentProjectInfo()",30000);e.c['project']=p['uuid']
    s=e.inv("return (await eda.dmt_Schematic.getAllSchematicsInfo()).map(x=>[x.name,x.uuid,x.page.map(p=>p.name)])",30000);b=e.inv("return (await eda.dmt_Pcb.getAllPcbsInfo()).map(x=>[x.name,x.uuid])",30000)
    print('工程',p.get('friendlyName') or p.get('name'));print('原理图',s);print('板子',b)
    if len(s)!=1 or len(b)!=1: print('不止一份，在 job.json 里改成要用的那份')
    e.c.update(schematic=s[0][1],pcb=b[0][1],lib=e.inv("return await eda.lib_LibrariesList.getSystemLibraryUuid()",30000));e.save()
def main():
    sys.stdout.reconfigure(encoding='utf-8');a=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument('cmd');a.add_argument('args',nargs='*');a.add_argument('--job',default='.');a.add_argument('--session');a.add_argument('--tag');a.add_argument('--design');a.add_argument('--out',default='.');a.add_argument('--apply',action='store_true');a.add_argument('--save',action='store_true');o=a.parse_intermixed_args()
    if o.cmd=='diff':
        x,y=[json.load(open(f,encoding='utf-8')) for f in o.args];D=diff(x,y);print('没有变化' if not D else '\n'.join(map(str,D)));return
    e=Eda(o.job)
    if o.cmd=='init': return init(e,o.session)
    if o.cmd=='pull': d,p=pull(e,o.tag or 'board');print(p,d['n'],'焊盘',sum(len(c['pads']) for c in d['comps']))
    elif o.cmd=='backup': print(*backup(e,o.tag))
    elif o.cmd=='netlist':
        n=netlist(e);json.dump(n,open(e.path('state','netlist.json'),'w',encoding='utf-8'),ensure_ascii=False);print('脚',len(n),'网络',len(set(n.values())-{''}))
        if o.design: x,y=compare(n,json.load(open(o.design,encoding='utf-8')));print('断开',x);print('短路',y)
    elif o.cmd=='drc': p,s=drc(e);print('板子','0 问题' if not p else p);print('原理图',s)
    elif o.cmd=='reopen': reopen(e,o.save);print('已重开')
    elif o.cmd=='swap': swap(e,{x.split('=')[0]:x.split('=',1)[1].split('|') for x in o.args},o.apply)
    elif o.cmd=='export': export(e,o.out);print('已导出到',o.out)
    elif o.cmd=='gerber': print(gerber(e,list(map(int,o.args)),o.out))
    else: a.error('没有这个命令')
if __name__=='__main__': main()
