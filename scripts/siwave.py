"""用 Ansys SIwave 复核直流压降（power.py dc 已经够用，要更权威的数字时再跑）。实测可用：Ansys EM 2023 R1。
python siwave.py --job 目录 dc.json      （dc.json 格式同 power.py，另加 "gnd":"电池负极脚，如 J1.1"）
建模那步要用装了 ansys-pythonnet 的 Python，路径用环境变量 PYTHONNET_PY 指定（本机 D:/sim_mb/venv）。不经过 AEDT 主界面建模：AEDT 批处理启动经常卡死。
结果在 目录/siwave/rep/：el_Vias.txt（每个过孔电流和限值）、el_Current_Sources.txt（末端电压）。Icepak 在这台电脑上启动不了求解器，发热用 power.py heat。"""
import json,os,subprocess,sys
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)));sys.stdout.reconfigure(encoding='utf-8')
job=sys.argv[sys.argv.index('--job')+1];cfg=json.load(open([a for a in sys.argv[1:] if a.endswith('.json')][0],encoding='utf-8'))
R=os.environ.get('ANSYSEM_ROOT231') or r'F:\ANSYS\v231\Win64';D=os.path.abspath(os.path.join(job,'siwave')).replace('\\','/');os.makedirs(D+'/rep',exist_ok=True)
from geom import *
b=Board(job);LY={'T':'TOP','G':'IN1','P':'IN2','B':'BOTTOM'};net_of={p['k']:p['net'] for p in b.pads};g0=cfg['gnd'];m=lambda p:[round(p[0]*1e-3,8),round(p[1]*1e-3,8)]
V=[];I=[];N=[]
for k,r in enumerate(cfg['rails']):
    n=net_of[r['from'][0]];N.append(n)
    if n==net_of[g0]: continue
    V.append(['V%d'%k,r['from'],[g0],8.0])
    for nm,ps,i in r['to']: I.append(['I%d_%d'%(k,len(I)),ps,[g0],i])
for r in cfg['rails']:                                     # 地回路：从负载的地脚流回电池负极。用一个悬空脚当参考即可，这里借第一段电源的入口
    if net_of[r['from'][0]]==net_of[g0]:
        for nm,ps,i in r['to']: I.append(['G%d'%len(I),V[0][1],ps,i])
U={}                                                       # 大块铜先并成整块；走线必须按“线”给，按多边形给会因为太窄被忽略，看着像断路
for n,l,g,k in b.copper:
    if n in N and k!='线': U.setdefault((n,l),[]).append(g)
for p in b.pads:
    if p['net'] in N: [U.setdefault((p['net'],l),[]).append(p['g']) for l in p['L'] if l in b.layers]
for n,x,y,d,h in b.via:
    if n in N: [U.setdefault((n,l),[]).append(Point(x,y).buffer(d/2)) for l in b.layers]
U={k:unary_union(v).buffer(.003).buffer(-.003).simplify(.002) for k,v in U.items()}
PA=[dict(net=n,layer=LY[LN[l]],w=w*M*1e-3,pts=[m((x0*M,y0*M)),m((x1*M,y1*M))]) for n,l,x0,y0,x1,y1,w in b.d['lines'] if n in N and l in LN]
for n,l,x0,y0,x1,y1,a,w in b.d['arcs']:
    if n in N and l in LN: q=[(x0,y0)]+arc(x0,y0,x1,y1,a);PA+=[dict(net=n,layer=LY[LN[l]],w=w*M*1e-3,pts=[m((u[0]*M,u[1]*M)),m((v[0]*M,v[1]*M))]) for u,v in zip(q,q[1:])]
G=dict(nets=sorted(set(N)),paths=PA,polys=[dict(net=n,layer=LY[l],outer=[m(c) for c in q.exterior.coords[:-1]],holes=[[m(c) for c in r.coords[:-1]] for r in q.interiors]) for (n,l),g in U.items() for q in parts(g) if q.area>1e-3],vias=[dict(net=n,xy=m((x,y)),d=d*1e-3,hole=h*1e-3) for n,x,y,d,h in b.via if n in N],
 pads=[dict(name=p['k'],net=p['net'],layer='ALL' if len(p['L'])==4 else LY[p['L']],xy=m((p['x'],p['y'])),geo='rect',sx=(p['g'].bounds[2]-p['g'].bounds[0])*1e-3,sy=(p['g'].bounds[3]-p['g'].bounds[1])*1e-3,rot=0,hole=(p['hole'] or .9)*1e-3 if len(p['L'])==4 else 0) for p in b.pads if p['net'] in N])
json.dump(G,open(D+'/geo.json','w'));json.dump(dict(V=V,I=I),open(D+'/case.json','w'))
PY=os.environ.get('PYTHONNET_PY') or 'D:/sim_mb/venv/Scripts/python.exe'
subprocess.run([PY,os.path.join(os.path.dirname(os.path.abspath(__file__)),'siwave_edb.py'),D,R],timeout=300)
if 'closed' not in open(D+'/build.txt').read(): raise SystemExit('建模失败，看 '+D+'/build.txt')
RUN="import traceback\nf=open(r'@@\\siw.txt','w')\ndef w(s): f.write(str(s)+'\\n'); f.flush()\ntry:\n    oDoc=oApp.GetActiveProject()\n    w('import %s'%oDoc.ScrImportEDB(r'@@\\mb.aedb'))\n    oDoc=oApp.GetActiveProject()\n    w('saveas %s'%oDoc.ScrSaveProjectAs(r'@@\\mb'))\n    w('nets %s'%list(oDoc.ScrGetNetNameList()))\n    w('run %s'%oDoc.ScrRunDcSimulation(1))\n    for nm in ('DC IR Sim 1','DC IR Sim 0','DC IR Sim'):\n        r=oDoc.ScrExportDcSimReport(nm,'white',r'@@\\rep\\report.htm'); w('report %s %s'%(nm,r))\n        if r==0:\n            for tab in ('Vias','Sources','Pins','Circuit Elements','Current Sources','Voltage Sources','Loads','Probes','Power Tree'):\n                w('elem %s %s'%(tab,oDoc.ScrExportElementData(nm,r'@@\\rep\\el_%s.txt'%tab.replace(' ','_'),tab)))\n            break\n    oDoc.ScrSaveProject() if hasattr(oDoc,'ScrSaveProject') else None\nexcept Exception:\n    w(traceback.format_exc())\nf.close()\n"
open(D+'/run.py','w').write(RUN.replace('@@',D.replace('/','\\')));subprocess.run([R+'\\siwave.exe','-ng','-RunScriptAndExit',D+'/run.py'],timeout=900)
for f in('el_Current_Sources.txt',): print(open(D+'/rep/'+f).read())
L=[l.split('\t') for l in open(D+'/rep/el_Vias.txt').read().split('\n')[2:] if l.count('\t')>8];print('过孔',len(L),'超限',sum(r[7]=='Fail' for r in L),'最忙',sorted(((abs(float(r[5])),r[2],r[3],r[4],r[6]) for r in L if 'THT' not in r[1]),reverse=True)[:5])
