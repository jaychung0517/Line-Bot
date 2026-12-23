from ov import *
mo=pd.Series(D.date).str[5:7].astype(int).to_numpy(); L=Lab('m23_calendar'); L.add('base',base)
nxt=np.r_[pd.to_datetime(D.date[1:]).values,np.datetime64('NaT')]; gap=((nxt-pd.to_datetime(D.date).values)/np.timedelta64(1,'D')); gap=np.nan_to_num(gap,nan=1)
win=(mo>=11)|(mo<=4)
L.add('I 只在11–4月',np.where(win|(base>=2),base,np.minimum(base,1))); L.add('5–10月上限1x',np.where(win,base,np.minimum(base,1)))
L.add('8月上限0x',np.where(mo==8,0,base)); L.add('12月 2x',np.where((mo==12)&bB,2.,base))
for g_ in (6,8):
    lng=np.zeros(n,bool)
    for i in np.flatnonzero(gap>=g_): lng[max(0,i-2):i]=True       # 長假前（close1：提早兩日決定）
    L.add(f'長假≥{g_}日前 降到0.5x',np.where(lng,base*.5,base)); L.add(f'長假≥{g_}日前 全出',np.where(lng,0,base))
for nm,x in (('ETF→2x TOM(-1,+3) 閘S',(1,3)),('ETF→2x TOM(-1,+4) 閘S',(1,4)),('ETF→2x TOM(0,+5) 閘S',(0,5))):
    w=tomw(*x); h=np.r_[w[2:],False,False]
    for cn,e in (('現行',base),('S全',np.where(Sm,0,base)),('B+底+S全',np.where(~Sm&bB,np.where(bot,2.,1.),0))): L.add(cn+' '+nm,np.where(h&bB&~Sm,np.maximum(e,2.),e))
# 週頻 B
wk=pd.to_datetime(D.date).isocalendar(); wid=(wk.year.astype(int)*100+wk.week.astype(int)).to_numpy(); last=np.r_[wid[1:]!=wid[:-1],True]
def weekly(e): 
    o=e.copy(); 
    for i in range(1,n):
        if not last[i]: o[i]=o[i-1]
    return o
L.add('只在週五調整',weekly(base)); L.add('只在週五調整但B出場即時',np.where(bB,np.where(weekly(base)==0,0,weekly(base)),0))
L.show(); L.wf(); L.save()
# 逐年重訓的嶺迴歸：預測未來 10 日報酬 → 倍數
e20,e60,e200=ema(c,20),ema(c,60),ema(c,200); rr=np.r_[0,c[1:]/c[:-1]-1]; vix=X['vix']; spx=X['spx']
F=np.column_stack([c/e20-1,c/e60-1,c/e200-1,e20/e60-1,vol20/100,rvol(c,60)/100,vix/100,vix/pd.Series(vix).rolling(60,min_periods=5).mean().to_numpy()-1,
  spx/ema(spx,60)-1,spx/ema(spx,200)-1,c/pd.Series(c).rolling(252,min_periods=1).max().to_numpy()-1,pd.Series(rr).rolling(5).sum().to_numpy(),pd.Series(rr).rolling(20).sum().to_numpy(),
  pd.Series(c).pct_change(120).to_numpy(),pd.Series(X['basis']).fillna(0).to_numpy()*10,tomw(1,3).astype(float)]); F=np.nan_to_num(F)
y_all=pd.Series(D.date).str[:4].astype(int).to_numpy(); H=10; fr=np.r_[c[H:]/c[:-H]-1,np.zeros(H)]
L=Lab('m24_ridge'); L.add('base',base)
for lam in (10,100,1000):
    z=np.zeros(n)
    for y in range(2004,2027):
        tr=np.flatnonzero(y_all<y)[252:-H]; te=y_all==y; mu,sdv=F[tr].mean(0),F[tr].std(0)+1e-9; A=(F[tr]-mu)/sdv; b=fr[tr]-fr[tr].mean()
        w=np.linalg.solve(A.T@A+lam*np.eye(A.shape[1])*10,A.T@b); ph=A@w; z[te]=((F[te]-mu)/sdv@w)/ph.std()
    z=pd.Series(z).ewm(span=5).mean().to_numpy()
    print('lam',lam,'IC(未來10日)',np.corrcoef(z[y_all>=2006],fr[y_all>=2006])[0,1].round(3), 'B內',np.corrcoef(z[(y_all>=2006)&bB],fr[(y_all>=2006)&bB])[0,1].round(3))
    q=np.round(np.clip(1+z,0,2)*2)/2
    L.add(f'ridge{lam} 單獨 0–2x',q); L.add(f'ridge{lam} B內加碼',np.where(bB,np.maximum(base,np.where(z>.5,2,0)),0)); L.add(f'ridge{lam} B內減碼',np.where(bB&(z<-.5),base*.5,base)); L.add(f'ridge{lam} B外提早回',np.where(~bB&(z>1),1.,base))
L.show(); L.wf(); L.save()
