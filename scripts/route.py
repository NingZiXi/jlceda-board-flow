"""手工走线工具：路径由人（Claude）逐条写，脚本只负责换算、检查、画图、写入，不寻路。
每个模块写一个走线文件（纯 python），可用的函数：
  R('网络',线宽,'T','U1.3',(12.5,8),'B',(20,8),'P','R3.1')   依次经过这些点；单独的 T/G/P/B 表示在当前点打过孔换层
  V('GND',(x,y),...)            过孔           Z('VBAT','T',[(x,y),...])   电源填充（正反面用），直边即可，直角自动切 45°
点可以写成 '位号.脚' 或 (x,y)，毫米，y 向上。
python route.py check  --job 目录 a.py b.py ...       间距、断线（和板上已有焊盘合起来算；不含板上旧线）
python route.py draw   --job 目录 --out 图.png a.py ...
python route.py put    --job 目录 a.py ... [--apply]  先备份，删旧线/弧/过孔/填充，再写入并逐项读回；不加 --apply 只统计"""
import argparse,json,math,os,sys
from collections import defaultdict
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from geom import *
RT=2.5        # 拐角圆弧最大半径（毫米）；放不下时自动缩小
class Route:
    def __init__(s,b,via=(.5,.3)):
        s.b=b;s.seg=[];s.via=[];s.zone=[];s.d,s.h=via;s.at=defaultdict(list);[s.at[p['k']].append((p['x'],p['y'])) for p in b.pads]
    def env(s): return dict(R=s.R,V=s.V,Z=s.Z,math=math)
    def pt(s,a,ref=None):
        if not isinstance(a,str): return tuple(a)
        if a not in s.at: raise KeyError('没有焊盘 '+a)
        return min(s.at[a],key=lambda q:math.dist(q,ref)) if ref else s.at[a][0]
    def R(s,net,w,L,*pts):
        cur=None
        for a in pts:
            if a in('T','G','P','B'): s.via.append((net,*cur,s.d,s.h));L=a;continue
            q=s.pt(a,cur)
            if cur and math.dist(cur,q)>1e-6: s.seg.append((net,L,cur,q,w))
            cur=q
    def V(s,net,*ps): s.via+=[(net,*s.pt(p),s.d,s.h) for p in ps]
    def Z(s,net,L,pts,c=.8): s.zone.append((net,L,cham(pts,c)))
    def load(s,files):
        for f in files: exec(compile(open(f,encoding='utf-8').read(),f,'exec'),s.env())
    def fills(s,cl=.2):
        """填充自动避让别的网络；先画的优先"""
        O=[]
        for n,L,p in s.zone:
            g=Polygon(p).buffer(0).intersection(s.b.out.buffer(-.4));cut=[q['g'].buffer(cl,join_style=2) for q in s.b.pads if L in q['L'] and q['net']!=n]+[LineString([a,c]).buffer(w/2+cl) for m,l,a,c,w in s.seg if l==L and m!=n]+[Point(v[1],v[2]).buffer(v[3]/2+cl) for v in s.via if v[0]!=n]+[q.buffer(cl,join_style=2) for m,l,q in O if l==L and m!=n]
            h=g.difference(unary_union(cut));h=h.buffer(-.12,join_style=2).buffer(.12,join_style=2,mitre_limit=1.5).intersection(h)      # 去毛刺；和原图求交，防止尖角越界
            O+=[(n,L,q) for q in parts(h) if q.area>.3]
        return O
    def board(s):
        import copy;b=copy.copy(s.b);b.via=s.via;LN_,AR=s.arcs();b.copper=[(n,l,LineString([a,c]).buffer(w/2),'线') for n,l,a,c,w in LN_]+[(n,l,LineString([a]+arc(*a,*c,g)).buffer(w/2),'线') for n,l,a,c,g,w in AR]+[(n,l,q,'填充') for n,l,q in s.fills()];b.layers=[l for l in 'TGPB' if any(c[1]==l for c in b.copper)] or ['T'];return b
    def arcs(s):
        """两段线的拐角换成圆弧，走向不变。分叉、过孔、焊盘处不动，碰到别的网络就缩小半径。"""
        K=lambda p:(round(p[0],3),round(p[1],3));U={}
        for n,l,a,c,w in s.seg:
            a,c=K(a),K(c)
            if a!=c: k=(n,l,min(a,c),max(a,c));U[k]=max(w,U.get(k,0))
        S=[(*k,w) for k,w in U.items()];J=defaultdict(list);[J[q[0],q[1],e].append(i) for i,q in enumerate(S) for e in q[2:4]]
        vp=defaultdict(list);[vp[v[0]].append(K(v[1:3])) for v in s.via];pg=defaultdict(list);[pg[p['net']].append(p) for p in s.b.pads];C={}
        for k,v in J.items():
            n,l,pt=k
            if len(v)!=2 or any(math.dist(pt,q)<.03 for q in vp[n]) or any(l in p['L'] and p['g'].contains(Point(pt)) for p in pg[n]) or abs(S[v[0]][4]-S[v[1]][4])>.001: continue
            p,q=[S[i][3] if S[i][2]==pt else S[i][2] for i in v];u=(p[0]-pt[0],p[1]-pt[1]);w=(q[0]-pt[0],q[1]-pt[1]);lu,lw=math.hypot(*u),math.hypot(*w);bend=math.pi-math.acos(max(-1,min(1,(u[0]*w[0]+u[1]*w[1])/lu/lw)))
            if math.radians(2)<bend<math.radians(150): C[k]=(p,q,lu,lw,bend)
        ob=[(p['net'],l,p['g']) for p in s.b.pads for l in p['L']]+[(v[0],l,Point(v[1],v[2]).buffer(v[3]/2)) for v in s.via for l in 'TGPB']+[(n,l,LineString([a,c]).buffer(w/2)) for n,l,a,c,w in S];T=STRtree([o[2] for o in ob]);cut=defaultdict(dict);AR=[]
        for k,(p,q,lu,lw,bend) in C.items():
            n,l,pt=k;w=S[J[k][0]][4];t=min(RT*math.tan(bend/2),lu/2 if (n,l,p) in C else lu-.02,lw/2 if (n,l,q) in C else lw-.02)
            for o in(p,q):                                                                  # 线中间接了支线：不能切到支线后面
                L_=LineString([pt,o])
                for e in [e[2] for e in J if e[0]==n and e[1]==l]+vp[n]:
                    if math.dist(e,pt)>.01 and math.dist(e,o)>.01 and L_.distance(Point(e))<.03: t=min(t,math.dist(e,pt)-.02)
            while t>.05:
                a=(pt[0]+(p[0]-pt[0])/lu*t,pt[1]+(p[1]-pt[1])/lu*t);c=(pt[0]+(q[0]-pt[0])/lw*t,pt[1]+(q[1]-pt[1])/lw*t);sg=1 if (pt[0]-a[0])*(c[1]-pt[1])-(pt[1]-a[1])*(c[0]-pt[0])>0 else -1;g=sg*math.degrees(bend);G=LineString([a]+arc(*a,*c,g)).buffer(w/2)
                if not any(ob[i][0]!=n and ob[i][1]==l and ob[i][2].distance(G)<.155 for i in T.query(G.buffer(.16))): break
                t*=.8
            if t>.05: AR.append((n,l,a,c,g,w));cut[k]={p:a,q:c}
        LN_=[]
        for n,l,a,c,w in S:
            a2=cut.get((n,l,a),{}).get(c,a);c2=cut.get((n,l,c),{}).get(a,c)
            if math.dist(a2,c2)>.004: LN_.append((n,l,a2,c2,w))
        return LN_,AR
def cham(pts,c):
    """直角切 45°"""
    o=[];n=len(pts)
    for i in range(n):
        a,b,d=pts[i-1],pts[i],pts[(i+1)%n];u=(a[0]-b[0],a[1]-b[1]);v=(d[0]-b[0],d[1]-b[1]);lu,lv=math.hypot(*u),math.hypot(*v)
        if abs(u[0]*v[0]+u[1]*v[1])<.02*lu*lv: k=min(c,.42*lu,.42*lv);o+=[(b[0]+u[0]/lu*k,b[1]+u[1]/lu*k),(b[0]+v[0]/lv*k,b[1]+v[1]/lv*k)]
        else: o.append(tuple(b))
    return o
def put(job,r,apply):
    from eda import Eda,backup,pull,reopen,drc
    Q=1/M;LN_,AR=r.arcs();A=[[n,LID[l],a[0]*Q,a[1]*Q,c[0]*Q,c[1]*Q,w*Q] for n,l,a,c,w in LN_];C=[[n,LID[l],a[0]*Q,a[1]*Q,c[0]*Q,c[1]*Q,g,w*Q] for n,l,a,c,g,w in AR];VV=[[n,x*Q,y*Q,h*Q,d*Q] for n,x,y,d,h in sorted(set(r.via))]
    F=[[n,LID[l],[[round(p[0][0]*Q,2),round(p[0][1]*Q,2),'L']+[round(t*Q,2) for q in p[1:] for t in q] for p in [list(e.coords) for e in (g.exterior,*g.interiors)]]] for n,l,g in r.fills()]
    print('直线',len(A),'圆弧',len(C),'过孔',len(VV),'填充',len(F))
    if not apply: print('没有写入。确认后加 --apply');return
    e=Eda(job);print('备份',backup(e));e.open(e.c['pcb'])
    # 只删铜层上的线、弧、带网络的填充和过孔；封装自带的过孔（芯片散热孔）通常没有网络或叠在焊盘上，留着
    print('删旧',e.inv("""const o={};for(const [k,f] of [['Line',x=>[1,2,15,16].includes(x.getState_Layer())],['Arc',x=>[1,2,15,16].includes(x.getState_Layer())],['Fill',x=>[1,2,15,16].includes(x.getState_Layer())&&x.getState_Net()],['Via',x=>x.getState_Net()&&!%s.some(p=>Math.hypot(p[0]-x.getState_X(),p[1]-x.getState_Y())<p[2])]]){const i=(await eda['pcb_Primitive'+k].getAll()).filter(f).map(x=>x.getState_PrimitiveId());o[k]=i.length;if(i.length)await eda['pcb_Primitive'+k].delete(i)}return o"""%json.dumps([[p['x']*Q,p['y']*Q,min(p['g'].bounds[2]-p['g'].bounds[0],p['g'].bounds[3]-p['g'].bounds[1])*Q/2] for p in r.b.pads if p['g'].area>4 and p['L']=='T']),110000))
    def go(X,js,k):
        n=0
        for i in range(0,len(X),100):
            q=e.inv("const A=%s;let n=0;const e=[];for(const a of A){try{const q=await %s;if(q)n++;else e.push(a.slice(0,4))}catch(x){e.push([a.slice(0,4),String(x.message||x)])}}return [n,e]"%(json.dumps(X[i:i+100]),js),110000);n+=q[0]
            if q[1]: print('写不进',k,q[1][:5])
        print(k,n,'/',len(X),flush=True)
    go(A,"eda.pcb_PrimitiveLine.create(a[0],a[1],a[2],a[3],a[4],a[5],a[6],false)",'直线');go(C,"eda.pcb_PrimitiveArc.create(a[0],a[1],a[2],a[3],a[4],a[5],a[6],a[7])",'圆弧');go(VV,"eda.pcb_PrimitiveVia.create(a[0],a[1],a[2],a[3],a[4])",'过孔')
    go(F,"eda.pcb_PrimitiveFill.create(a[1],eda.pcb_MathPolygon.createComplexPolygon(a[2]),a[0],0,0,false)",'填充')
    print('重算铺铜',e.inv("return (await eda.pcb_PrimitivePour.rebuildAllCopperRegions()).length",110000));reopen(e,True);d,_=pull(e,'board');print('读回',d['n']);print('规则检查',drc(e,False)[0] or '0 问题')
if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8');q=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter);q.add_argument('cmd',choices=['check','draw','put']);q.add_argument('files',nargs='+');q.add_argument('--job',default='.');q.add_argument('--cl',type=float,default=.152);q.add_argument('--out',default='route.png');q.add_argument('--apply',action='store_true');o=q.parse_intermixed_args()
    r=Route(Board(o.job));r.load(o.files)
    if o.cmd=='put': put(o.job,r,o.apply)
    else:
        b=r.board()
        if o.cmd=='draw': draw(b,o.out);print(o.out)
        else: bad,op,n=b.check(o.cl);print('间距问题',len(bad));[print('  ',*x) for x in bad[:60]];print('没连通',len(op),'/',n,'（铺铜和内层地不算在内，GND 会显示断开）');[print('  ',k,' | '.join(','.join(x[:6]) for x in v)) for k,v in op.items() if k!='GND']
