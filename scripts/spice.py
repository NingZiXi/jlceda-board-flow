"""LTspice 批处理 + 读波形。run(名字, 网表, 时长) → {'time':..., 'v(节点)':..., 'i(器件)':...}（节点名全小写）
写网表的坑：只能用英文字符；电流表达式防除零；开关类元件给迟滞。"""
import os,re,shutil,subprocess
import numpy as np
LT=os.environ.get('LTSPICE') or shutil.which('LTspice') or next((p for p in('D:/LTspice/LTspice.exe','C:/Program Files/ADI/LTspice/LTspice.exe') if os.path.exists(p)),'LTspice')
def run(name,body,tstop,step=None,extra=''):
    open(name+'.cir','w',encoding='ascii').write('* %s\n%s\n.options plotwinsize=0 numdgt=7\n.tran 0 %g 0 %g\n%s\n.end\n'%(name,body,tstop,step or tstop/4000,extra))
    subprocess.run([LT,'-b',name+'.cir'],timeout=110)
    if not os.path.exists(name+'.raw'): raise RuntimeError(open(name+'.log','rb').read().replace(b'\0',b'')[-800:].decode('utf-8','replace'))
    return raw(name+'.raw')
def raw(f):
    b=open(f,'rb').read();k='Binary:\n'.encode('utf-16-le');i=b.index(k);h=b[:i].decode('utf-16-le','replace');nv=int(re.search(r'No. Variables:\s*(\d+)',h)[1]);np_=int(re.search(r'No. Points:\s*(\d+)',h)[1])
    nm=[l.split('\t')[-2].lower() for l in h[h.index('Variables:\n')+11:].split('\n') if l.count('\t')>=2][:nv]
    dbl='double' in h.lower();w=8 if dbl else 4;rs=8+w*(nv-1);d=np.frombuffer(b[i+len(k):],np.uint8)[:rs*np_].reshape(np_,rs)
    r={'time':np.abs(d[:,:8].copy().view('<f8').ravel())};v=d[:,8:].copy().view('<f8' if dbl else '<f4')      # 第一列永远是双精度
    for j,n in enumerate(nm[1:]): r[n]=v[:,j]
    return r
