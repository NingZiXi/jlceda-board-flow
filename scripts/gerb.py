"""Gerber（立创导出的 RS-274X）→ 图形，毫米。用来核对工厂真正拿到的东西。
规则检查 0 问题之后仍要跑这个：编辑器读回的数据会漏掉填充的挖空，也不带铺铜外沿的描边。
先 python eda.py pull；python eda.py gerber 1 2 15 16 --out 目录/gb（双面板只要 1 2）
python gerb.py check --job 目录 --gb 目录/gb                     所有铜层合起来查短路、断路
python gerb.py neck  --job 目录 --gb 目录/gb J17.1 L1.2 [更多成对焊盘]   两脚之间最窄处能过多宽"""
import argparse,glob,math,os,re,sys
from shapely.geometry import LineString,Point,Polygon,box
from shapely.affinity import rotate,translate
from shapely.ops import unary_union
def objects(fn):
    """按出现顺序给出 (极性 True=有铜, 种类, 图形)"""
    ap={};mac={};reg=None;cur=None;x=y=0.;d=None;mode=1;dark=True;out=[];t=open(fn,encoding='utf-8',errors='ignore').read()
    for name,body in re.findall(r'%AM([^*%]+)\*(.*?)%',t,re.S): mac[name]=body
    for l in t.split('\n'):
        l=l.strip()
        m=re.match(r'%ADD(\d+)([A-Za-z_]\w*),?([-\d.X]*)\*%',l)
        if m: ap[int(m[1])]=(m[2],[float(v) for v in m[3].split('X') if v],mac.get(m[2]));continue
        if l.startswith('%LP'): dark=l[3]=='D';continue
        if l.startswith('G36'): reg=[];cur=None;continue
        if l.startswith('G37'):
            q=Polygon()
            for c in reg:
                if len(c)>2: q=q.symmetric_difference(Polygon(c).buffer(0))
            out.append((dark,'区域',q));reg=None;continue
        m=re.match(r'(?:G54)?D(\d\d+)\*$',l)
        if m: d=ap[int(m[1])];continue
        m=re.match(r'(?:G0?([123]))?(?:X(-?\d+))?(?:Y(-?\d+))?(?:I(-?\d+))?(?:J(-?\d+))?D0([123])\*',l)
        if not m or l.startswith(('G04','%')): continue
        if m[1]: mode=int(m[1])
        nx=int(m[2])/1e6 if m[2] else x;ny=int(m[3])/1e6 if m[3] else y;P=[(nx,ny)]
        if mode>1 and m[6]=='1':
            cx,cy=x+int(m[4] or 0)/1e6,y+int(m[5] or 0)/1e6;r=math.dist((x,y),(cx,cy));a=math.atan2(y-cy,x-cx);b=math.atan2(ny-cy,nx-cx)
            if mode==3 and b<=a+1e-9: b+=2*math.pi
            if mode==2 and b>=a-1e-9: b-=2*math.pi
            P=[(cx+r*math.cos(a+(b-a)*k/24),cy+r*math.sin(a+(b-a)*k/24)) for k in range(1,25)]
        if reg is not None:
            if m[6]=='2': cur=[(nx,ny)];reg.append(cur)
            elif cur is not None: cur+=P
        elif m[6]=='1' and d: out.append((dark,'线',LineString([(x,y)]+P).buffer(max(d[1][0],.001)/2)))
        elif m[6]=='3' and d: out.append((dark,'焊盘',translate(shape(d),nx,ny)))
        x,y=nx,ny
    return out
def shape(d):
    k,v,body=d
    if not v:                                                   # 自定义光圈：只认外形(4)和圆(1)
        g=Polygon()
        for q in (body or '').split('*'):
            p=[z.strip() for z in q.replace('\n','').split(',') if z.strip()]
            if p[:1]==['4']: n=int(p[2]);c=[float(z) for z in p[3:3+2*(n+1)]];g=g.union(Polygon(list(zip(c[::2],c[1::2]))).buffer(0))
            elif p[:1]==['1']: g=g.union(Point(float(p[3]),float(p[4])).buffer(float(p[2])/2))
        if g.is_empty: raise ValueError('读不懂的光圈 %s: %s'%(k,(body or '')[:80]))
        return g
    if k=='C': return Point(0,0).buffer(v[0]/2)
    w,h=v[0],(v[1] if len(v)>1 else v[0]);g=box(-w/2,-h/2,w/2,h/2)
    if k=='O': r=min(w,h)/2;return (LineString([(-w/2+r,0),(w/2-r,0)]) if w>h else LineString([(0,-h/2+r),(0,h/2-r)])).buffer(r) if abs(w-h)>1e-6 else Point(0,0).buffer(r)
    return rotate(g,v[2],origin=(0,0)) if len(v)>2 else g
def image(fn):
    """最终图形：深色叠加、清除色扣掉"""
    g=Polygon();buf=[];pol=True
    for dark,k,q in objects(fn)+[(None,'',Polygon())]:
        if dark!=pol: u=unary_union(buf);g=g.union(u) if pol else g.difference(u);buf=[];pol=dark
        buf.append(q)
    return g

EXT={'T':'*.GTL','B':'*.GBL','G':'*.G1','P':'*.G2'}
class Fab:
    def __init__(s,b,gb):
        from geom import parts,STRtree
        s.b=b;s.P=[];s.L=[]
        for l,e in EXT.items():
            f=glob.glob(os.path.join(gb,e))
            if f: q=parts(image(f[0]).buffer(.005).buffer(-.005));s.P+=q;s.L+=[l]*len(q)
        s.t=STRtree(s.P);s.parts=parts
    def nodes(s):
        """每个焊盘/过孔碰到哪些铜块：(名字, 网络, 图形, 所在层)"""
        return [(p['k'],p['net'],p['g'],p['L']) for p in s.b.pads]+[('孔(%.2f,%.2f)'%(x,y),n or 'NC',Point(x,y).buffer(d/2),'TGPB') for n,x,y,d,h in s.b.via]
    def check(s):
        par=list(range(len(s.P)))
        def f(x):
            while par[x]!=x: par[x]=par[par[x]];x=par[x]
            return x
        on={}
        for i,(k,n,g,L) in enumerate(s.nodes()):
            c=[int(j) for j in s.t.query(g) if s.L[j] in L and s.P[j].intersection(g).area>.2*g.area];on[i]=c
            for j in c[1:]: par[f(j)]=f(c[0])
        N=s.nodes();own={};net={};lost=[]
        for i,(k,n,g,L) in enumerate(N):
            if n.startswith('NC'): continue
            if not on[i]: lost.append(k);continue
            r=f(on[i][0]);own.setdefault(r,{}).setdefault(n,[]).append(k)
            if k[0]!='孔': net.setdefault(n,{}).setdefault(r,[]).append(k)
        return [{n:v[:5] for n,v in q.items()} for q in own.values() if len(q)>1],{n:list(v.values()) for n,v in net.items() if len(v)>1},lost
    def neck(s,a,c,W=(.1,.15,.2,.25,.3,.4,.5,.6,.8,1,1.3,1.6,2,2.5,3,4,5,6)):
        """把同网络的铜各收缩 w/2，看两个脚还连不连。返回仍能走通的最大宽度。"""
        N=s.nodes();net=next(n for k,n,_,_ in N if k==a);M=[q for q in N if q[1]==net];best=0
        S={int(j) for k,n,g,L in M for j in s.t.query(g) if s.L[j] in L and s.P[j].intersection(g).area>.2*g.area}
        for w in W:
            E=[(s.L[j],p) for j in S for p in s.parts(s.P[j].buffer(-w/2).buffer(w/2*.98))];par=list(range(len(E)+len(M)))
            def f(x):
                while par[x]!=x: x=par[x]
                return x
            for i,(k,n,g,L) in enumerate(M):
                for j,(l,p) in enumerate(E):
                    if l in L and p.intersects(g): par[f(j)]=f(len(E)+i)
            r={k:f(len(E)+i) for i,(k,_,_,_) in enumerate(M)}
            if r[a]!=r[c]: break
            best=w
        return net,best
if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8');sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)));from geom import Board
    q=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter);q.add_argument('cmd',choices=['check','neck']);q.add_argument('pins',nargs='*');q.add_argument('--job',default='.');q.add_argument('--gb',required=True);o=q.parse_intermixed_args();F=Fab(Board(o.job),o.gb);print('铜层',''.join(sorted(set(F.L))),'铜块',len(F.P))
    if o.cmd=='check': a,b,c=F.check();print('短路',a or '无');print('断路',b or '无');print('没有铜的脚',c or '无')
    else:
        for i in range(0,len(o.pins),2): print(o.pins[i],'→',o.pins[i+1],'网络 %s，最窄处能过 %.2f mm'%F.neck(o.pins[i],o.pins[i+1]))
