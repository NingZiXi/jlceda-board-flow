"""siwave.py 的第二步：把 geo.json/case.json 建成 Ansys 数据库。由带 pythonnet 的 Python 运行，不单独用。"""
import json,math,os,shutil,sys,traceback
D=sys.argv[1];R=sys.argv[2]
os.environ.update(EDB_SA='1',PATH=R+';'+os.environ['PATH']);os.add_dll_directory(R);sys.path.insert(0,R)
import pythonnet
try: pythonnet.load('netfx')
except Exception: pass
import clr
LOG=open(D+'/build.txt','w')
def w(s): LOG.write(str(s)+'\n'); LOG.flush()
try:
    clr.AddReference('Ansys.Ansoft.Edb'); clr.AddReference('Ansys.Ansoft.SimSetupData')
    import Ansys.Ansoft.Edb as E
    from System.Collections.Generic import List
    from System import String
    Cell=E.Cell; Prim=E.Cell.Primitive; Geo=E.Geometry; Defn=E.Definition; V=E.Utility.Value; Term=E.Cell.Terminal
    E.Database.SetRunAsStandAlone(os.environ.get('EDB_SA')=='1')
    G=json.load(open((D+'/geo.json')))
    P=(D+'/mb.aedb')
    if os.path.exists(P): shutil.rmtree(P)
    db=E.Database.Create(P); w('db null? %s'%db.IsNull())
    cell=Cell.Cell.Create(db,Cell.CellType.CircuitCell,'mb'); L=cell.GetLayout()
    SIG=5.025e7   # copper at 60C
    cu=Defn.MaterialDef.Create(db,'copper60'); cu.SetProperty(Defn.MaterialPropertyId.Conductivity,V(SIG))
    fr=Defn.MaterialDef.Create(db,'fr4'); fr.SetProperty(Defn.MaterialPropertyId.Permittivity,V(4.4))
    Z=0.0;ls=List[Cell.Layer]()
    lc=Cell.LayerCollection(); lc.SetMode(Cell.LayerCollectionMode.Laminate)
    zs=[('BOTTOM',35e-6,1),('D3',0.2104e-3,0),('IN2',15.2e-6,1),('D2',1.065e-3,0),('IN1',15.2e-6,1),('D1',0.2104e-3,0),('TOP',35e-6,1)]
    tmp=[]
    for nm,t,sig in zs: tmp.append((nm,t,Z,sig)); Z+=t
    for nm,t,z0,sig in reversed(tmp): ls.Add(Cell.StackupLayer(nm,Cell.LayerType.SignalLayer if sig else Cell.LayerType.DielectricLayer,V(t),V(z0),'copper60' if sig else 'fr4'))
    w('addlayers %s'%lc.AddLayers(ls)); w('setlc %s'%L.SetLayerCollection(lc))
    LCo=L.GetLayerCollection(); LAY={}
    for l in LCo.Layers(Cell.LayerTypeSet.AllLayerSet):
        LAY[l.GetName()]=l; w('layer %s lower %s thick %s'%(l.GetName(),l.Clone().GetLowerElevation() if hasattr(l,'GetLowerElevation') else '?',l.GetThickness() if hasattr(l,'GetThickness') else '?'))
    MERGE={}
    NET={}
    for n in G['nets']:
        if n not in MERGE: NET[n]=Cell.Net.Create(L,n)
    for a,b in MERGE.items(): NET[a]=NET[b]
    def pt(p): return Geo.PointData(V(p[0]),V(p[1]))
    def pl(ring,closed=True):
        l=List[Geo.PointData]()
        for p in ring: l.Add(pt(p))
        return Geo.PolygonData(l,closed)
    np_=0;bad=0
    for q in G['paths']:
        r=Prim.Path.Create(L,q['layer'],NET[q['net']],V(q['w']),Prim.PathEndCapStyle.Round,Prim.PathEndCapStyle.Round,Prim.PathCornerStyle.RoundCorner,pl(q['pts'],False))
        if r.IsNull(): bad+=1
        else: np_+=1
    w('paths %d bad %d'%(np_,bad)); npo=0;bad=0
    for q in G['polys']:
        pd=pl(q['outer'])
        for h in q['holes']: pd.AddHole(pl(h))
        r=Prim.Polygon.Create(L,q['layer'],NET[q['net']],pd)
        if r.IsNull(): bad+=1
        else: npo+=1
    w('polys %d bad %d'%(npo,bad))
    PT=Defn.PadGeometryType; DEFS={}
    def pdef(kind,geo,sx,sy,hole):
        k='%s_%s_%d_%d_%d'%(kind,geo,round(sx*1e6),round(sy*1e6),round(hole*1e6))
        if k in DEFS: return DEFS[k]
        d=Defn.PadstackDef.Create(db,k); dd=Defn.PadstackDefData.Create(); names=List[String](); [names.Add(x) for x in ('TOP','IN1','IN2','BOTTOM')]; dd.AddLayers(names)
        if geo=='circle': gt,pa=PT.Circle,[sx]
        elif geo=='rect': gt,pa=PT.Rectangle,[sx,sy]
        else: gt,pa=PT.Oval,[sx,sy,min(sx,sy)/2]
        lv=List[V]()
        for a in pa: lv.Add(V(a))
        for ly in ('TOP','IN1','IN2','BOTTOM'): dd.SetPadParameters(ly,Defn.PadType.RegularPad,gt,lv,V(0),V(0),V(0))
        if hole>0:
            hv=List[V](); hv.Add(V(hole)); dd.SetHoleParameters(PT.Circle,hv,V(0),V(0),V(0))
            r=hole/2; t=min(20e-6,r); dd.SetHolePlatingPercentage(V(100*(1-((r-t)/r)**2))); dd.SetMaterial('copper60')
        d.SetData(dd); DEFS[k]=d; return d
    nv=0
    for i,v in enumerate(G['vias']):
        r=Prim.PadstackInstance.Create(L,NET[v['net']],'via%d'%i,pdef('VIA','circle',v['d'],v['d'],v['hole']),pt(v['xy']),V(0),LAY['TOP'],LAY['BOTTOM'],None,None)
        if not r.IsNull(): nv+=1
    w('vias %d / %d'%(nv,len(G['vias'])))
    PIN={}
    for p in G['pads']:
        kind='THT' if p['layer']=='ALL' else 'SMD'
        a=LAY['TOP'] if kind=='THT' else LAY[p['layer']]; b=LAY['BOTTOM'] if kind=='THT' else LAY[p['layer']]
        r=Prim.PadstackInstance.Create(L,NET[p['net']],p['name'],pdef(kind,p['geo'],p['sx'],p['sy'],p['hole']),pt(p['xy']),V(math.radians(p['rot'])),a,b,None,None)
        if r.IsNull(): w('pad fail '+p['name']); continue
        r.SetIsLayoutPin(True); PIN.setdefault(p['name'],[]).append(r)
    w('pads %d / %d, defs %d'%(sum(len(v) for v in PIN.values()),len(G['pads']),len(DEFS)))
    B=Term.BoundaryType; H=E.Cell.Hierarchy; NPG=[0]
    def grp(names):
        l=List[Prim.PadstackInstance]()
        for n in names:
            for r in PIN[n]: l.Add(r)
        NPG[0]+=1; g=H.PinGroup.Create(L,'pg%d'%NPG[0],l)
        if g.IsNull(): raise Exception('pingroup null '+str(names))
        return g,PIN[names[0]][0].GetNet()
    def pair(name,pos,neg,kind,val):
        gp,np1=grp(pos); gn,nn=grp(neg)
        tp=Term.PinGroupTerminal.Create(L,np1,name,gp,False); tn=Term.PinGroupTerminal.Create(L,nn,name+'_ref',gn,False)
        for t in (tp,tn):
            t.SetBoundaryType(kind); t.SetIsCircuitPort(True)
        if kind==B.RlcBoundary:
            tp.SetRlcBoundaryParameters(E.Utility.Rlc(V(val),True,V(0),False,V(0),False,False))
        else:
            tp.SetSourceAmplitude(V(val)); tn.SetSourceAmplitude(V(val))
            tp.SetImpedance(V(1e-6 if kind==B.kVoltageSource else 5e6)); tn.SetImpedance(V(1e-6 if kind==B.kVoltageSource else 5e6))
        tp.SetReferenceTerminal(tn); w('term %s ok'%name)
    C=json.load(open((D+'/case.json')))
    for a in C['V']: pair(a[0],a[1],a[2],B.kVoltageSource,a[3])
    for a in C['I']: pair(a[0],a[1],a[2],B.kCurrentSource,a[3])
    db.Save(); w('saved'); db.Close(); w('closed')
except Exception:
    w(traceback.format_exc())
LOG.close()

