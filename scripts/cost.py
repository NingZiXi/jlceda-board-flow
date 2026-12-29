"""元件成本：python cost.py 元件清单.xlsx --out 成本.xlsx [--sets 1,5]
价格来自 elec-price-hunter 技能（立创商城人民币含税价）。同时给"用掉多少钱"和"按起订量实付多少钱"，并列出断货和没价格的。"""
import argparse,json,math,os,subprocess,sys
import openpyxl
def main():
    sys.stdout.reconfigure(encoding='utf-8');q=argparse.ArgumentParser(description=__doc__);q.add_argument('bom');q.add_argument('--out');q.add_argument('--sets',default='1,5');o=q.parse_args();S=[int(x) for x in o.sets.split(',')]
    W=list(openpyxl.load_workbook(o.bom).active.iter_rows(values_only=True));H=list(W[0]);ix={k:H.index(k) for k in('Quantity','Designator','Manufacturer Part','Comment','Supplier Part')};R=[r for r in W[1:] if r[ix['Supplier Part']]]
    eph=os.path.expanduser('~/.claude/skills/elec-price-hunter/scripts/eph.py')
    def ask(ids): return {d['query']:d for d in json.loads(subprocess.run([sys.executable,'-X','utf8',eph,'part',*ids,'--sources','lceda','--qty','1'],capture_output=True,encoding='utf-8').stdout)}
    D=ask([r[ix['Supplier Part']] for r in R]);again=[k for k,d in D.items() if not d['records']]
    if again: D.update(ask(again) if len(again)>1 else {again[0]:next(iter(ask(again+[R[0][ix['Supplier Part']]]).values()))})      # 偶尔有一两个网络失败，重查一次
    T={s:[0,0] for s in S};G=[]
    for r in R:
        c=r[ix['Supplier Part']];n=r[ix['Quantity']];x=[z for z in D[c]['records'] if z.get('price_breaks')]
        if not x: print('没价格',c,r[ix['Manufacturer Part']],D[c].get('errors'));continue
        x=x[0];row=[c,r[ix['Manufacturer Part']] or r[ix['Comment']],n,r[ix['Designator']],x['stock']]
        if (x['stock'] or 0)<n*max(S): print('库存不够',c,row[1],x['stock'],'要',n*max(S))
        for s in S:
            b=max(n*s,x['moq'] or 1);m=x['multiple'] or 1;b=math.ceil(b/m)*m;u=[t['price'] for t in x['price_breaks'] if t['qty']<=b];u=u[-1] if u else x['price_breaks'][0]['price'];T[s][0]+=n*u;T[s][1]+=b*u;row+=[b,u,n*u,b*u]
        G.append(row)
    for s in S: print('做 %d 套：每块用掉 %.2f 元，实际付款 %.2f 元'%(s,*T[s]))
    for g in sorted(G,key=lambda g:-g[7])[:8]: print('  最贵',g[1],'x%d'%g[2],'%.2f 元'%g[7])
    if o.out:
        w=openpyxl.Workbook();a=w.active;a.append(['立创编号','型号','每块用量','位号','库存']+[t for s in S for t in('%d 套：下单数'%s,'单价','一块板成本','下单金额')]);[a.append(g) for g in sorted(G,key=lambda g:-g[7])];w.save(o.out);print(o.out)
main()
