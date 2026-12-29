"""把 eda.py pull 的数据变成几何图形（毫米），并独立检查间距和连通。
python geom.py check --job 目录 [--cl 0.152]      板上现有铜的间距、断线、过孔间距
python geom.py draw  --job 目录 --out 图.png       四层铜皮图
python geom.py place --job 目录                    元件重叠、出板、到插座/芯片的距离"""
import argparse,json,math,os,sys
from collections import defaultdict
from shapely.geometry import LineString,Point,Polygon,box
from shapely.affinity import rotate,translate
from shapely.ops import unary_union
from shapely.strtree import STRtree
from shapely import make_valid
M=.0254;LN={1:'T',15:'G',16:'P',2:'B'};LID={v:k for k,v in LN.items()}      # T 正面 G 内层1 P 内层2 B 背面
def arc(x0,y0,x1,y1,deg,n=None):
    """两端点 + 圆心角（度，逆时针为正）→ 折线点（不含起点）"""
    a=math.radians(deg);c=math.dist((x0,y0),(x1,y1))
    if c<1e-9 or abs(a)<1e-4: return [(x1,y1)]
    h=c/2/math.tan(a/2);mx,my=(x0+x1)/2,(y0+y1)/2;ux,uy=(x1-x0)/c,(y1-y0)/c;cx,cy=mx-uy*h,my+ux*h;n=n or max(4,int(abs(a)/.15));dx,dy=x0-cx,y0-cy
    return [(cx+dx*math.cos(a*k/n)-dy*math.sin(a*k/n),cy+dx*math.sin(a*k/n)+dy*math.cos(a*k/n)) for k in range(1,n)]+[(x1,y1)]
def path(s,u):
    """立创多边形源数组 → 点列。u = 单位换算成毫米"""
    if s[0]=='R': x,y,w,h=s[1:5];return [(x*u,y*u),((x+w)*u,y*u),((x+w)*u,(y-h)*u),(x*u,(y-h)*u)]
    if s[0]=='CIRCLE': return [(c[0],c[1]) for c in Point(s[1]*u,s[2]*u).buffer(s[3]*u).exterior.coords]
    P=[(s[0],s[1])];i=2
    while i<len(s):
        if s[i]=='L': i+=1
        elif s[i] in('ARC','CARC'): P+=arc(*P[-1],s[i+2],s[i+3],s[i+1]);i+=4
        elif isinstance(s[i],str): raise ValueError('没见过的线段类型 %s'%s[i])
        else: P.append((s[i],s[i+1]));i+=2
    return [(x*u,y*u) for x,y in P]
def rings(s,u):
    g=Polygon()
    for q in (s if isinstance(s[0],list) else [s]):
        p=path(q,u)
        if len(p)>2: g=g.symmetric_difference(make_valid(Polygon(p)))                 # 多个环按奇偶规则
    return g
def parts(g): return [] if g.is_empty else [q for x in getattr(g,'geoms',[g]) for q in ([x] if x.geom_type=='Polygon' else parts(x) if hasattr(x,'geoms') else [])]
class Board:
    def __init__(s,job,tag='board'):
        d=s.d=json.load(open(os.path.join(job,'state',tag+'.json'),encoding='utf-8'));s.job=job;s.pads=[];s.copper=[];s.via=[]
        o=[rings(q,M) for w,q in d['outline'] if q];s.out=unary_union(o) if o else box(0,0,100,100);s.holes=[]
        for c in d['comps']:
            for i,(num,x,y,r,net,ly,sh,ho) in enumerate(c['pads']):
                k=c['ref']+'.'+num;x*=M;y*=M;g=s._pad(sh,x,y,r);th=ly==12
                s.pads.append(dict(k=k,net=net or 'NC:%s:%d'%(k,i),x=x,y=y,g=g,L='TGPB' if th else LN.get(ly,'T'),hole=(ho[1]*M if th and ho and not isinstance(ho[1],list) else 0)))
        for n,l,x0,y0,x1,y1,w in d['lines']:
            if l in LN: s.copper.append((n,LN[l],LineString([(x0*M,y0*M),(x1*M,y1*M)]).buffer(w*M/2),'线'))
        for n,l,x0,y0,x1,y1,a,w in d['arcs']:
            if l in LN: s.copper.append((n,LN[l],LineString([(x0*M,y0*M)]+[(p[0]*M,p[1]*M) for p in arc(x0,y0,x1,y1,a)]).buffer(w*M/2),'线'))
        for n,x,y,dd,h in d['vias']: s.via.append((n,x*M,y*M,dd*M,h*M))
        for n,l,q in d['fills']:
            if l in LN and q: s.copper+=[(n,LN[l],p,'填充') for p in parts(rings(q,M))]
        EDGE=.1016                                                                    # Gerber 里铺铜外沿另描一圈 0.2032 mm(8 mil) 的线，数据里看不到
        for n,l,F in d['poured']:                                                     # 铺铜结果的单位是 0.254 mm，和别处不同
            if l not in LN: continue
            for fill,lw,q in F:
                if not q: continue
                if fill is False: p=path(q[0] if isinstance(q[0],list) else q,.254);g=LineString(p).buffer((lw or 1)*.127) if len(p)>1 else Polygon()
                else:
                    g=rings(q,.254)
                    if g.is_empty:
                        p=path(q[0] if isinstance(q[0],list) else q,.254);g=LineString(p).buffer((lw or 1)*.127) if len(p)==2 else g
                    else: g=g.buffer((lw or 0)*.127 or EDGE)
                s.copper+=[(n,LN[l],p,'铺铜') for p in parts(g) if p.area>1e-4]
        F=[i for i,c in enumerate(s.copper) if c[3]=='填充']                              # 接口只给填充的外圈，挖空读不到：按 0.2 避让补回来（准确的以 Gerber 为准）
        ob=[(p['net'],l,p['g']) for p in s.pads for l in p['L']]+[(v[0],l,Point(v[1],v[2]).buffer(v[3]/2)) for v in s.via for l in 'TGPB']+[c[:3] for c in s.copper if c[3]!='填充'];t=STRtree([q[2] for q in ob]) if ob else None;s.lost=0
        for i in F:
            n,l,q,k=s.copper[i];cut=[ob[j][2].buffer(.2) for j in t.query(q) if ob[j][1]==l and ob[j][0]!=n and ob[j][2].intersects(q)]
            if cut: s.lost+=1;s.copper[i]=(n,l,q.difference(unary_union(cut)),k)
        s.layers=[l for l in 'TGPB' if any(c[1]==l for c in s.copper)] or ['T','B']
    def _pad(s,sh,x,y,r):
        if not sh: return Point(x,y).buffer(.3)
        t=sh[0]
        if t=='POLYGON': return rings(sh[1],M) if isinstance(sh[1],list) else Point(x,y).buffer(.3)   # 异形焊盘用的是板上绝对坐标
        w,h=sh[1]*M,sh[2]*M
        if t=='RECT': g=box(-w/2,-h/2,w/2,h/2)
        elif abs(w-h)<.01: g=Point(0,0).buffer(w/2)
        else: q=min(w,h)/2;g=(LineString([(-w/2+q,0),(w/2-q,0)]) if w>h else LineString([(0,-h/2+q),(0,h/2-q)])).buffer(q)
        return translate(rotate(g,r or 0,origin=(0,0)),x,y)
    def items(s):
        """(层, 网络, 图形, 名字)；通孔焊盘和过孔在每层各出现一次，用同一个组号连起来"""
        I=[]
        for i,p in enumerate(s.pads): I+=[(l,p['net'],p['g'],p['k'],('p',i)) for l in p['L']]
        for i,(n,x,y,d,h) in enumerate(s.via): I+=[(l,n,Point(x,y).buffer(d/2),'孔(%.2f,%.2f)'%(x,y),('v',i)) for l in 'TGPB']
        for i,(n,l,g,k) in enumerate(s.copper): I.append((l,n,g,'%s(%.1f,%.1f)'%(k,*g.representative_point().coords[0]),('c',i)))
        return I
    def check(s,cl=.152):
        I=s.items();bad=[];par=list(range(len(I)))
        def f(x):
            while par[x]!=x: par[x]=par[par[x]];x=par[x]
            return x
        first={}
        for i,q in enumerate(I):
            if q[4] in first: par[f(i)]=f(first[q[4]])
            first.setdefault(q[4],i)
        for l in 'TGPB':
            J=[(i,q) for i,q in enumerate(I) if q[0]==l]
            if not J: continue
            t=STRtree([q[2] for _,q in J])
            for a,(i,q) in enumerate(J):
                for b in t.query(q[2].buffer(cl)):
                    if b<=a: continue
                    j,r=J[b];d=q[2].distance(r[2])
                    if q[1]==r[1]:
                        if d<1e-3: par[f(i)]=f(j)
                    elif d<cl-1e-3 and not(q[4][0]=='p' and r[4][0]=='p'): bad.append((round(d,3),l,q[1],q[3],r[1],r[3]))
        vt=STRtree([Point(v[1],v[2]) for v in s.via]) if s.via else None
        for a,v in enumerate(s.via):
            for b in vt.query(Point(v[1],v[2]).buffer(1.2)):
                u=s.via[b]
                if b>a and (d:=math.dist(v[1:3],u[1:3])-(v[4]+u[4])/2)<.2: bad.append((round(d,2),'孔壁距',v[0],'(%.2f,%.2f)'%v[1:3],u[0],'(%.2f,%.2f)'%u[1:3]))
        N=defaultdict(lambda:defaultdict(set))
        for i,q in enumerate(I):
            if q[4][0]=='p' and not q[1].startswith('NC:'): N[q[1]][f(i)].add(q[3])
        return sorted(bad),{n:[sorted(x) for x in g.values()] for n,g in N.items() if len(g)>1},len(N)
def draw(b,out,only=None):
    import matplotlib;matplotlib.use('Agg');import matplotlib.pyplot as plt
    from matplotlib.path import Path;from matplotlib.patches import PathPatch
    plt.rcParams['font.sans-serif']=['Microsoft YaHei','SimHei'];L=only or b.layers;C=['#d64545','#e8743b','#5a9e32','#1a9c93','#3b82c4','#b83280','#d9a514']
    A=defaultdict(float)
    for n,l,g,k in b.copper: A[n]+=g.area
    big=[n for n,_ in sorted(A.items(),key=lambda q:-q[1]) if n!='GND'][:len(C)];col=lambda n:'#c3ccd6' if n=='GND' else C[big.index(n)] if n in big else '#34406b'
    x0,y0,x1,y1=b.out.bounds;fig,ax=plt.subplots(1,len(L),figsize=(11*len(L),11*(y1-y0)/(x1-x0)+1),squeeze=False)
    def dr(a,g,**k):
        for p in parts(g):
            v=[];c=[]
            for r in [p.exterior,*p.interiors]: q=list(r.coords);v+=q;c+=[Path.MOVETO]+[Path.LINETO]*(len(q)-2)+[Path.CLOSEPOLY]
            a.add_patch(PathPatch(Path(v,c),**k))
    for a,l in zip(ax[0],L):
        dr(a,b.out,fc='#f7f8fa',ec='#1f7a5c',lw=1.5)
        for n,k,g,_ in sorted((c for c in b.copper if c[1]==l),key=lambda c:c[0]!='GND'): dr(a,g,fc=col(n),ec='none')
        for p in b.pads:
            if l in p['L']: dr(a,p['g'],fc='#e0c070',ec='#444',lw=.3)
        for v in b.via: a.add_patch(plt.Circle(v[1:3],v[4]/2,fc='w',ec='#555',lw=.3))
        a.set_xlim(x0-1,x1+1);a.set_ylim(y0-1,y1+1);a.set_aspect('equal');a.axis('off');a.set_title(dict(T='正面',G='内层1',P='内层2',B='背面')[l])
    fig.legend(handles=[plt.Rectangle((0,0),1,1,fc=col(n)) for n in big+['GND']],labels=big+['GND'],loc='lower center',ncol=8,frameon=False);fig.savefig(out,dpi=80,bbox_inches='tight')
def place(b,gap=.15):
    C=[(c['ref'],c['layer'],box(*(c['bb'][k]*M for k in('minX','minY','maxX','maxY')))) for c in b.d['comps']];t=STRtree([c[2] for c in C]);o=[]
    for i,c in enumerate(C):
        for j in t.query(c[2].buffer(gap)):
            if j>i and C[j][1]==c[1] and (d:=c[2].distance(C[j][2]))<gap: o.append((round(d,2),c[0],C[j][0],'重叠' if c[2].intersection(C[j][2]).area>.01 else '太近'))
        if not b.out.contains(c[2]): o.append((0,c[0],'板边','出板（插座、Type-C 可能是故意的）'))
    return sorted(o,key=lambda q:(q[3],q[0]))
if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8');a=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter);a.add_argument('cmd',choices=['check','draw','place']);a.add_argument('--job',default='.');a.add_argument('--tag',default='board');a.add_argument('--cl',type=float,default=.152);a.add_argument('--out',default='copper.png');o=a.parse_intermixed_args();b=Board(o.job,o.tag)
    if o.cmd=='check':
        bad,op,n=b.check(o.cl);b.lost and print('有 %d 块填充的挖空读不到，已按避让估算；短路以 gerb.py check 为准'%b.lost);print('间距问题',len(bad));[print('  ',*q) for q in bad[:40]];print('没连通的网络',len(op),'/',n);[print('  ',k,' | '.join(','.join(x[:8]) for x in v)) for k,v in op.items()]
    elif o.cmd=='draw': draw(b,o.out);print(o.out)
    else: [print(*q) for q in place(b)]
