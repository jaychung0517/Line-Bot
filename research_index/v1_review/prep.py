from mydata import *; import mysig,vec
def get():
    x=load(); s=mysig.signals(x.close.tolist()); i0=int(np.searchsorted(x.date.values,'2000-01-04')); d=x.date.values[i0:]
    return x,s,i0,d,x[['R5','R2']].values[i0:],x[['N5','N2']].values[i0:],x[['sus5','sus2']].values.any(1)[i0:]
def segs(m):
    q=np.flatnonzero(np.diff(np.r_[0,m.astype(int),0])); return list(zip(q[::2],q[1::2]))
