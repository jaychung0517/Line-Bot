from final import *
print('S 參數鄰域（V1 減半、open1）：年化/回落/PFm'); 
half=lambda s:np.where(s,.5,1.)
t={}
for w in (40,60,90,120,180):
    for k in (1.5,2,2.5,3,3.5):
        r,_=mk(base*half(shock(k,w)),0,None,'open1'); s=stats(r[I],dt[I]); t.setdefault(f'w{w}',{})[f'k{k}']=f"{s['cagr']:.1f}/{s['mdd']:.1f}/{s['pf_m']:.2f}"
print(pd.DataFrame(t).T.to_string())
for th in (.17,.34,.5,.67,.84): 
    r,_=mk(base*half(Sens>=th),0,None,'open1'); s=stats(r[I],dt[I]); print('6票門檻≥',th,f"{s['cagr']:.1f}/{s['mdd']:.1f}/{s['pf_m']:.2f}")
print('月初視窗鄰域（V3 0.5x、open1）'); g=bB&~Sm; t={}
for a in (0,1,2,3):
    for b in (2,3,4,5,6):
        r,_=mk(base*half(Sm),.5,g,'open1',w=tomw(a,b)); s=stats(r[I],dt[I]); t.setdefault(f'月底{a}日',{})[f'月初{b}日']=f"{s['cagr']:.1f}/{s['mdd']:.1f}/{s['pf_m']:.2f}"
print(pd.DataFrame(t).T.to_string())
r,_=mk(base*half(Sm),.5,bB,'open1'); s=stats(r[I],dt[I]); print('V3 不看急跌閘',f"{s['cagr']:.1f}/{s['mdd']:.1f}/{s['pf_m']:.2f}")
r,_=mk(base*half(Sm),1.,bB,'open1'); s=stats(r[I],dt[I]); print('V4 不看急跌閘',f"{s['cagr']:.1f}/{s['mdd']:.1f}/{s['pf_m']:.2f}")
r,_=mk(base,.5,bB,'open1'); s=stats(r[I],dt[I]); print('現行+月初0.5 無閘',f"{s['cagr']:.1f}/{s['mdd']:.1f}/{s['pf_m']:.2f}")
r,_=mk(base,.5,bB&~Sm,'open1'); s=stats(r[I],dt[I]); print('現行+月初0.5 有閘',f"{s['cagr']:.1f}/{s['mdd']:.1f}/{s['pf_m']:.2f}")
print('S 判斷以外：B EMA/底部參數變動下 V1、V3 相對現行 (open1)')
for n_ in (50,60,70):
    for dd in (20,25,30):
        e=baseline(c,n=n_,dd=dd); b=b_state(c,n_); o=[]
        for x in ((e,0,None),(e*half(Sm),0,None),(e*half(Sm),.5,b&~Sm)): s=stats(mk(*x,'open1')[0][I],dt[I]); o.append(f"{s['cagr']:.1f}/{s['mdd']:.1f}/{s['pf_m']:.2f}")
        print(f'EMA{n_} 底{dd}',o)
