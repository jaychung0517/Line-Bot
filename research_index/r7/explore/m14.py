from lab import *
ym=pd.Series(D.date).str[:7]; pos=ym.groupby(ym).cumcount().to_numpy(); rev=ym.groupby(ym).cumcount(ascending=False).to_numpy()
def tom(a,b):
    """要在 倒數第 a 日～月初第 b 日 的當日報酬中持有 → 於前一日收盤已持有。回傳 h[t]=T 收盤後應持有(下一日屬視窗)。日曆已知"""
    w=(rev<a)|(pos<b); return np.r_[w[1:],False]
W0=weights(base)
def shift1(x): return np.r_[x[1:],x[-1:]]
# close1 引擎：T 決定、T+1 收盤成交；日曆已知，所以把日曆提前一日 → 決定列 t 對應 t+1 收盤成交
def cal(a,b): return shift1(tom(a,b))
L=Lab('m14_tom'); L.add('base',base)
for a,b in ((1,3),(1,4),(0,3),(0,5),(1,5),(3,3)):
    h=cal(a,b)
    for add in (0.5,1.0):
        W=W0.copy(); W[:,4]=np.where(h&bB,add,0); L.add(f'TX+{add} TOM(-{a},+{b}) B in',W)
    W=W0.copy(); W[:,4]=np.where(h&bB&bull,1.,0); L.add(f'TX+1 TOM(-{a},+{b}) B&bull',W)
    e=np.where(h&bB,np.maximum(base,2.),base); L.add(f'ETF→2x TOM(-{a},+{b})',e)
    # 用 TOM 取代 I
    b0=np.where(bot&bB,2.,bB*1.); W=weights(b0); W[:,4]=np.where(h&bB,1.,0); L.add(f'B+底+TX1 TOM(-{a},+{b})',W)
L.show(); L.wf(); L.save()
L=Lab('m16_overnight'); L.add('base',base)
def on_overlay(e,add,cond,cost=0.00014,fill='close1'):
    """收盤買、次日開盤賣的期貨加碼：每日毛報酬 add×Ron_tx − 2×cost×add"""
    r,t=run(D,e,fill); k=np.r_[False,cond[:-1]][S:]; return r+np.where(k,add*(D.Ron[S:,4]-2*cost),0)
for nm,cond in (('B in',bB),('B&bull',bB&bull),('TOM only',bB&tom(1,3)),('B&vol>15',bB&(vol20>15)),('VIX>20&B',bB&(X['vix']>20))):
    for add in (.5,1.):
        r=on_overlay(base,add,cond); st=stats(r[I],dt[I]); f=stats(r,dt); L.rows.append({'v':f'overnight+{add} {nm}',**st,'pf_t':np.nan,'tpy':250,'cagr_all':f['cagr'],'mdd_all':f['mdd'],'mar_all':f['mar']}); L.R.append(r); L.lab.append(nm+str(add))
L.show(); L.wf(); L.save()
