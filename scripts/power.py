"""用板上真实铜皮算直流压降和发热（有限差分）。先 eda.py pull。
python power.py dc --job 目录 dc.json
   {"temp":60, "rails":[{"from":["J1.2"], "to":[["Q1",["Q1.9"],22.5]]}, ...]}   每一段网络写一条：从哪些脚进、到哪些脚出、几安
   串联的保险/MOS/采样电阻把一条路分成几段，各写一条；地回路也写一条，from 写电池负极
python power.py heat --job 目录 heat.json [--img 图.png]
   {"ambient":45, "parts":{"U2":{"w":1.06,"rjc":10,"pins":["9"]}}}   w 发热瓦数，rjc 结到焊盘热阻，pins 主要导热的脚（不写=全部）
可选 "stack":[[层,铜厚um],...] "gap":[介质厚mm,...]，默认按嘉立创 1.6mm：4 层 35/15.2/15.2/35、0.21/1.065/0.21，双层 35/35、1.53"""
import argparse,json,math,os,sys
import numpy as np,cv2
from scipy.sparse import coo_matrix,diags
from scipy.sparse.linalg import spsolve
from scipy.sparse.csgraph import connected_components
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from geom import *
class Grid:
    def __init__(s,b,h,cfg={}):
        s.b=b;s.h=h;x0,y0,x1,y1=b.out.bounds;s.o=(x0,y0);s.nx,s.ny=int((x1-x0)/h)+1,int((y1-y0)/h)+1
        four=any(l in b.layers for l in 'GP');st=cfg.get('stack') or ([['T',35],['G',15.2],['P',15.2],['B',35]] if four else [['T',35],['B',35]])
        s.L=[l for l,_ in st];s.t=[t*1e-6 for _,t in st];s.gap=[g*1e-3 for g in cfg.get('gap') or ([.2104,1.065,.2104] if four else [1.53])]
        s.vias=[(n,x,y,h_,Point(x,y).buffer(d/2)) for n,x,y,d,h_ in b.via]+[(p['net'],p['x'],p['y'],p['hole'] or .6*min(p['g'].bounds[2]-p['g'].bounds[0],p['g'].bounds[3]-p['g'].bounds[1]),p['g']) for p in b.pads if len(p['L'])==4]
    def ras(s,g,M=None):
        M=np.zeros((s.ny,s.nx),np.uint8) if M is None else M
        for p in parts(g): 
            t=np.zeros_like(M);cv2.fillPoly(t,[np.round((np.array(r.coords)-s.o)/s.h*64).astype(np.int32) for r in (p.exterior,*p.interiors)],1,8,6);M|=t
        return M
    def mask(s,net=None):
        o=[]
        for l in s.L:
            M=np.zeros((s.ny,s.nx),np.uint8)
            for n,k,g,_ in s.b.copper:
                if k==l and net in(None,n): s.ras(g,M)
            for p in s.b.pads:
                if l in p['L'] and net in(None,p['net']): s.ras(p['g'],M)
            for n,x,y,h,g in s.vias:
                if net in(None,n): s.ras(g,M)
            o.append(M.astype(bool))
        return np.array(o)
def wall(h): r=h/2;return math.pi*(r*r-(r-20e-6)**2)          # 孔壁铜 20um
def dc(b,cfg):
    s=Grid(b,cfg.get('h',.15),cfg);rho=1.724e-8*(1+.00393*(cfg.get('temp',60)-20));RS=[rho/t for t in s.t];net_of={p['k']:p['net'] for p in b.pads};out=[]
    for r in cfg['rails']:
        net=net_of[r['from'][0]];M=s.mask(net);N=int(M.sum());ix=-np.ones(M.shape,int);ix[M]=np.arange(N);I=[];J=[];W=[]
        def add(a,c,g): a=np.atleast_1d(a);I.append(a);J.append(np.atleast_1d(c));W.append(np.full(len(a),g))
        for l in range(len(s.L)):
            for a,c in((ix[l][:,:-1],ix[l][:,1:]),(ix[l][:-1],ix[l][1:])): k=(a>=0)&(c>=0);add(a[k],c[k],1/RS[l])
        VI=[]
        for n,x,y,h,g in s.vias:
            if n!=net: continue
            m=s.ras(g)>0
            for l in range(len(s.L)-1):
                a,c=ix[l][m],ix[l+1][m];k=(a>=0)&(c>=0)
                if k.any(): q=wall(h*1e-3)/(rho*s.gap[l])/k.sum();add(a[k],c[k],q);VI.append((x,y,a[k],c[k],q))
        n=N;T={}
        for p in b.pads:
            if p['net']!=net: continue
            m=s.ras(p['g'])>0;q=np.unique(np.concatenate([ix[i][m] for i,l in enumerate(s.L) if l in p['L']]));q=q[q>=0]
            if len(q): add(np.full(len(q),n),q,1e5/len(q));T.setdefault(p['k'],[]).append(n);n+=1
        src=n;n+=1
        for k in r['from']: [add(src,t,1e6) for t in T[k]]
        a,c,w=map(np.concatenate,(I,J,W));K=coo_matrix((np.r_[w,w,-w,-w],(np.r_[a,c,a,c],np.r_[a,c,c,a])),shape=(n,n)).tocsr();lab=connected_components(K)[1];keep=np.flatnonzero(lab==lab[src]);keep=keep[keep!=src];rhs=np.zeros(n)
        for nm,ps,i in r['to']:
            t=[q for k in ps for q in T[k]]
            if any(lab[q]!=lab[src] for q in t): raise SystemExit('%s 到 %s 不通'%(r['from'],nm))
            for q in t: rhs[q]-=i/len(t)
        v=np.zeros(n);v[keep]=spsolve(K[keep][:,keep].tocsc(),rhs[keep]);G=np.full(M.shape,np.nan);G[M]=v[:N];jm=[]
        for l in range(len(s.L)):
            jx=np.nan_to_num(np.diff(G[l],axis=1))/RS[l]/s.h;jy=np.nan_to_num(np.diff(G[l],axis=0))/RS[l]/s.h;j=np.hypot(jx[:-1],jy[:,:-1])[M[l][:-1,:-1]];jm.append(round(float(np.percentile(j,99.9)),1) if len(j) else 0)
        vi=sorted(((abs(float((v[a]-v[c]).sum()*q)),x,y) for x,y,a,c,q in VI),reverse=True)[:3]
        out.append(dict(net=net,drop={nm:round(-1e3*float(np.mean([v[q] for k in ps for q in T[k]])),1) for nm,ps,i in r['to']},loss=round(sum(-i*float(np.mean([v[q] for k in ps for q in T[k]])) for nm,ps,i in r['to']),3),j=dict(zip(s.L,jm)),via=[(round(i,2),round(x,1),round(y,1)) for i,x,y in vi]))
    return out
def heat(b,cfg):
    s=Grid(b,cfg.get('h',.5),cfg);H=s.h*1e-3;A=H*H;f=Grid(b,s.h/4,cfg);F=f.mask();n4=4;Y,X=s.ny-1,s.nx-1;cg=lambda m:m[:Y*n4,:X*n4].reshape(Y,n4,X,n4).mean((1,3));CV=[cg(m.astype(float)) for m in F];IN=cg((f.ras(b.out)>0).astype(float))>.5
    nl=len(s.L);tt=sum(s.gap);tf=[(s.gap[max(l-1,0)]*(l>0)+(s.gap[l]*(l<nl-1) if l<nl-1 else 0))/2 for l in range(nl)];kcu,kf,kz=385,.35,.3;C=X*Y;ix=lambda l:l*C+np.arange(C).reshape(Y,X);I=[];J=[];W=[]
    def add(a,c,g): I.append(np.ravel(a));J.append(np.ravel(c));W.append(np.broadcast_to(g,np.shape(a)).ravel())
    for l in range(nl):
        k=(kf*tf[l]+kcu*s.t[l]*CV[l]**1.5)*IN+1e-12;i=ix(l)                               # 覆盖率取 1.5 次方：缝隙会打断热流
        add(i[:,:-1],i[:,1:],2*k[:,:-1]*k[:,1:]/(k[:,:-1]+k[:,1:]));add(i[:-1],i[1:],2*k[:-1]*k[1:]/(k[:-1]+k[1:]))
    gz=[np.where(IN,kz*A/g,0) for g in s.gap]
    for n,x,y,h,g in s.vias:
        a,c=int((x-s.o[0])/s.h),int((y-s.o[1])/s.h)
        if 0<=a<X and 0<=c<Y:
            for l in range(nl-1): gz[l][c,a]+=kcu*wall(h*1e-3)/s.gap[l]
    for l in range(nl-1): add(ix(l),ix(l+1),gz[l])
    nm=list(cfg['parts']);n=nl*C+len(nm);q=np.zeros(n);Ta=cfg['ambient'];cov={}
    for j,c in enumerate(nm):
        P=cfg['parts'][c];ps=[p for p in b.pads if p['k'].split('.')[0]==c and (not P.get('pins') or p['k'].split('.')[1] in P['pins'])]
        if not ps: raise SystemExit('没有这个元件或脚 '+c)
        m=np.zeros((f.ny,f.nx),np.uint8);[f.ras(p['g'],m) for p in ps];w=cg(m.astype(float)).ravel();k=np.flatnonzero(w>.05);cov[c]=k;add(np.full(len(k),nl*C+j),k,w[k]/w[k].sum()/P.get('rjc',20));q[nl*C+j]=P['w']
    a,c,w=map(np.concatenate,(I,J,W));K=coo_matrix((np.r_[w,w,-w,-w],(np.r_[a,c,a,c],np.r_[a,c,c,a])),shape=(n,n)).tocsr();t=np.full(n,Ta+30.);Lc=b.out.area/b.out.length*1e-3
    for _ in range(30):                                                                       # 自然对流 + 辐射随温度变，迭代
        d=np.full(n,1e-12)
        for l,c0 in((0,1.32),(nl-1,.59)):
            T=t[l*C:(l+1)*C];dT=max(float((T-Ta)[IN.ravel()].mean()),.5);hc=c0*(dT/Lc)**.25;hr=.9*5.67e-8*((T+273)**2+(Ta+273)**2)*(T+Ta+546);d[l*C:(l+1)*C]=np.where(IN.ravel(),cfg.get('enclosed',.85)*(hc+hr)*A,1e-9)
        t2=spsolve((K+diags(d)).tocsc(),q+d*Ta);e=abs(t2-t).max();t=t2
        if e<.05: break
    return np.where(IN,t[:C].reshape(Y,X),np.nan),{c:(round(float(t[nl*C+j]),1),round(float(t[cov[c]].mean()),1)) for j,c in enumerate(nm)},sum(p['w'] for p in cfg['parts'].values())
if __name__=='__main__':
    sys.stdout.reconfigure(encoding='utf-8');q=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter);q.add_argument('cmd',choices=['dc','heat']);q.add_argument('cfg');q.add_argument('--job',default='.');q.add_argument('--img');o=q.parse_intermixed_args();b=Board(o.job);c=json.load(open(o.cfg,encoding='utf-8'))
    if o.cmd=='dc':
        for r in dc(b,c): print(r['net'],'压降 mV',r['drop'],'| 铜损 W',r['loss'],'| 每层最大 A/mm',r['j'],'| 最忙过孔 (A,x,y)',r['via'])
    else:
        top,P,w=heat(b,c);print('总功率 %.2f W，板面平均 %.0f℃，最高 %.0f℃'%(w,np.nanmean(top),np.nanmax(top)));[print('  ',k,'芯片 %.0f℃，焊盘 %.0f℃'%v) for k,v in P.items()]
        if o.img:
            import matplotlib;matplotlib.use('Agg');import matplotlib.pyplot as plt;x0,y0,x1,y1=b.out.bounds;plt.figure(figsize=(9,8));plt.imshow(top,origin='lower',extent=(x0,x1,y0,y1),cmap='OrRd');plt.colorbar(label='℃');plt.savefig(o.img,dpi=90,bbox_inches='tight')
