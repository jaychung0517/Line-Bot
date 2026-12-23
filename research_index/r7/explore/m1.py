from lab import *
L=Lab('m1_source'); L.add('base',base)
tr=X['tr']*c[0]; c50=X['c50']
for nm,x in (('TR',tr),('0050',c50)):
    b=b_state(x); L.add(nm+' B only',assemble(b)); L.add(nm+' B+bull',assemble(b,bl=x>ema(x,200)))
    L.add(nm+' all',baseline(x)); L.add(nm+' bottom only',np.where(bottom(x,25)&bB,2.,i_expo(bB,bull,vol20)))
L.show(); L.wf(); L.save()
L=Lab('m2_span'); 
for n_ in (30,40,50,60,70,80,100,120,150,200): L.add(f'EMA{n_}',assemble(b_state(c,n_)))
bs={n_:b_state(c,n_) for n_ in (30,40,50,60,70,80,90,100,120,150)}
def ens(sp,th=0.0):
    return np.mean([assemble(bs[q]) for q in sp],axis=0)
for sp in ((40,60,80),(50,60,70),(40,60,90),(30,60,120),(40,60,80,100,120)): L.add('ens'+str(sp),ens(sp))
L.show(); L.wf(); L.save()
L=Lab('m3_band')
for d in (0,.01,.02,.03,.04):
    for u in (0,.01,.02,.03): L.add(f'dn{d} up{u}',assemble(b_state(c,60,d,u)))
L.show(); L.wf(); L.save()
