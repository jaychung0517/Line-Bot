import json,time,urllib.request,sys
S=sys.argv[1]; out={}
for y in range(1990,2000):
    for m in range(1,13):
        if y==1999 and m>3: break
        for k in range(6):
            try:
                u=f'https://www.twse.com.tw/exchangeReport/FMTQIK?response=json&date={y}{m:02d}01'
                b=json.load(urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'Mozilla/5.0'}),timeout=20))
                if b.get('stat')!='OK': raise RuntimeError(b.get('stat'))
                for r in b['data']:
                    a=r[0].split('/'); out[f'{int(a[0])+1911}-{a[1]}-{a[2]}']=float(r[4].replace(',',''))
                break
            except Exception as e: print(y,m,repr(e)[:80],flush=True); time.sleep(6)
        time.sleep(1.8)
    json.dump(out,open(S+'/raw/twse90.json','w')); print(y,len(out),flush=True)
