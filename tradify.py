
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
import csv, json, math, os, threading, urllib.request, urllib.parse, datetime, time
from pathlib import Path

APP = "Tradify v3.0"
CONFIG = Path.home() / ".tradify_config.json"

def http_json(url, timeout=12, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers=headers or {"User-Agent":"Tradify/3.0"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))

def ema(xs, period):
    if not xs: return []
    k = 2/(period+1); out=[xs[0]]
    for x in xs[1:]: out.append(x*k + out[-1]*(1-k))
    return out

def indicators(bars, rp=14, fp=9, sp=21):
    c=[b["close"] for b in bars]
    if len(c) < max(rp+2, sp+2, 30): raise ValueError("حداقل ۳۰ کندل و تاریخچه کافی لازم است.")
    gains=[]; losses=[]
    for i in range(1,len(c)):
        d=c[i]-c[i-1]; gains.append(max(d,0)); losses.append(max(-d,0))
    ag=sum(gains[:rp])/rp; al=sum(losses[:rp])/rp
    rv=100 if al==0 else 100-100/(1+ag/al)
    for i in range(rp,len(gains)):
        ag=(ag*(rp-1)+gains[i])/rp; al=(al*(rp-1)+losses[i])/rp
        rv=100 if al==0 else 100-100/(1+ag/al)
    ef=ema(c,fp); es=ema(c,sp); mfast=ema(c,12); mslow=ema(c,26)
    mac=[a-b for a,b in zip(mfast,mslow)]; sig=ema(mac,9)
    trs=[]
    for i,b in enumerate(bars):
        trs.append(max(b["high"]-b["low"], abs(b["high"]-bars[i-1]["close"]), abs(b["low"]-bars[i-1]["close"])) if i else b["high"]-b["low"])
    atr=sum(trs[-14:])/min(14,len(trs))
    score=(1 if rv>55 else -1 if rv<45 else 0)+(1 if mac[-1]>sig[-1] else -1 if mac[-1]<sig[-1] else 0)+(1 if ef[-1]>es[-1] else -1 if ef[-1]<es[-1] else 0)
    return {"rsi":rv,"ema_fast":ef[-1],"ema_slow":es[-1],"macd":mac[-1]-sig[-1],"atr":atr,
            "score":round(50+score*16.67),"direction":"صعودی" if score>=2 else "نزولی" if score<=-2 else "خنثی",
            "price":c[-1], "fast_series":ef, "slow_series":es}

def aggregate(bars, minutes):
    if minutes <= 1: return bars[:]
    out=[]; current=None; bucket=None
    for b in bars:
        key=int(b["timestamp"]//(minutes*60))
        if key != bucket:
            if current: out.append(current)
            current={"timestamp":key*minutes*60,"time":b["time"],"open":b["open"],"high":b["high"],"low":b["low"],"close":b["close"],"volume":b.get("volume",0)}
            bucket=key
        else:
            current["high"]=max(current["high"],b["high"]); current["low"]=min(current["low"],b["low"])
            current["close"]=b["close"]; current["volume"]+=b.get("volume",0)
    if current: out.append(current)
    return out

class Tradify:
    def __init__(self, root):
        self.root=root; self.root.title(APP+" | پنل تحلیل بازار"); self.root.geometry("1180x780"); self.root.minsize(900,620)
        self.bars=[]; self.latest=None; self.live_on=False; self.after_id=None; self.sim_result={}
        self.cfg={"symbol":"BTCUSDT","interval":"15m","rsi":14,"fast":9,"slow":21,"fee":0.1,"poll":30}
        try: self.cfg.update(json.loads(CONFIG.read_text(encoding="utf-8")))
        except: pass
        self.style=ttk.Style(); self.style.theme_use("clam")
        self.style.configure(".",font=("Tahoma",10)); self.style.configure("TFrame",background="#101827")
        self.style.configure("TLabel",background="#101827",foreground="#e8efff")
        self.style.configure("TButton",padding=7); self.style.configure("Head.TLabel",font=("Tahoma",19,"bold"),foreground="#78adff")
        root.configure(bg="#101827")
        top=ttk.Frame(root,padding=14); top.pack(fill="x")
        ttk.Label(top,text="TRADIFY v3.0",style="Head.TLabel").pack(side="left")
        ttk.Label(top,text="تحلیل چندبازه‌ای • داده بازار • بک‌تست • هشدار").pack(side="right")
        self.nb=ttk.Notebook(root); self.nb.pack(fill="both",expand=True,padx=12,pady=8)
        self.frames={}
        for key,title in [("dash","داشبورد"),("data","داده بازار"),("multi","چندتایم‌فریم"),("back","بک‌تست"),("alerts","هشدار و تلگرام"),("ai","هوش مصنوعی محلی"),("settings","تنظیمات")]:
            f=ttk.Frame(self.nb,padding=12); self.nb.add(f,text=title); self.frames[key]=f
        self._dash(); self._data(); self._multi(); self._back(); self._alerts(); self._ai(); self._settings()
        self.status=tk.StringVar(value="آماده | فایل CSV وارد کنید یا داده عمومی رمزارز را دریافت کنید")
        ttk.Label(root,textvariable=self.status,anchor="w").pack(fill="x",padx=15,pady=5)
        root.protocol("WM_DELETE_WINDOW",self.close)

    def _dash(self):
        f=self.frames["dash"]; bar=ttk.Frame(f);bar.pack(fill="x")
        self.symbol=tk.StringVar(value=self.cfg["symbol"]);self.interval=tk.StringVar(value=self.cfg["interval"])
        ttk.Label(bar,text="نماد Binance").pack(side="left");ttk.Entry(bar,textvariable=self.symbol,width=14).pack(side="left",padx=5)
        ttk.Label(bar,text="بازه").pack(side="left");ttk.Combobox(bar,textvariable=self.interval,values=["1m","3m","5m","15m","30m","1h","2h","4h","6h","12h","1d","1w","1M"],width=8,state="readonly").pack(side="left",padx=5)
        ttk.Button(bar,text="تحلیل",command=self.analyze).pack(side="left",padx=4)
        self.metric_vars={}
        grid=ttk.Frame(f);grid.pack(fill="x",pady=16)
        for i,(k,label) in enumerate([("direction","جهت بازار"),("score","امتیاز جهت‌دار"),("rsi","RSI"),("price","آخرین قیمت"),("ema","EMA کوتاه / بلند"),("macd","MACD"),("atr","ATR")]):
            box=ttk.LabelFrame(grid,text=label,padding=12);box.grid(row=i//4,column=i%4,sticky="nsew",padx=4,pady=4)
            v=tk.StringVar(value="—");self.metric_vars[k]=v;ttk.Label(box,textvariable=v,font=("Tahoma",13,"bold")).pack()
        for i in range(4):grid.columnconfigure(i,weight=1)
        self.explain=tk.Text(f,height=8,bg="#17243a",fg="#e8efff",wrap="word");self.explain.pack(fill="both",expand=True)
        self.explain.insert("end","این نرم‌افزار ابزار تحلیل و شبیه‌سازی است و سفارش واقعی ثبت نمی‌کند. امتیاز جهت‌دار احتمال موفقیت نیست.")

    def _data(self):
        f=self.frames["data"]
        ttk.Label(f,text="داده واقعی از CSV یا کندل عمومی Binance برای رمزارزها",font=("Tahoma",12,"bold")).pack(anchor="w",pady=7)
        ttk.Button(f,text="بارگذاری CSV",command=self.load_csv).pack(anchor="w",pady=4)
        ttk.Label(f,text="CSV: ستون‌های time, open, high, low, close و volume اختیاری؛ ردیف‌ها مرتب‌سازی می‌شوند.").pack(anchor="w",pady=4)
        ttk.Separator(f).pack(fill="x",pady=10)
        ttk.Label(f,text="دریافت کندل عمومی Binance (بدون کلید API؛ فقط نمادهای پشتیبانی‌شده)",font=("Tahoma",11,"bold")).pack(anchor="w",pady=5)
        row=ttk.Frame(f);row.pack(anchor="w")
        ttk.Button(row,text="دریافت ۵۰۰ کندل",command=self.fetch_market).pack(side="left",padx=3)
        ttk.Button(row,text="شروع پایش دوره‌ای",command=self.start_live).pack(side="left",padx=3)
        ttk.Button(row,text="توقف پایش",command=self.stop_live).pack(side="left",padx=3)
        self.data_info=tk.StringVar(value="هنوز داده‌ای بارگذاری نشده است.");ttk.Label(f,textvariable=self.data_info).pack(anchor="w",pady=12)
        ttk.Label(f,text="توجه: Binance فقط داده بازار رمزارزهای فهرست‌شده را ارائه می‌کند؛ برای طلا و فارکس باید ارائه‌دهنده داده جداگانه انتخاب شود.").pack(anchor="w")

    def _multi(self):
        f=self.frames["multi"];cols=("tf","n","rsi","macd","ema","score","dir")
        self.tree=ttk.Treeview(f,columns=cols,show="headings",height=17)
        for c,t in zip(cols,["بازه","کندل","RSI","MACD","EMA","امتیاز","جهت"]):self.tree.heading(c,text=t);self.tree.column(c,width=125,anchor="center")
        self.tree.pack(fill="both",expand=True);ttk.Button(f,text="محاسبه بازه‌ها",command=self.multi_calc).pack(anchor="e",pady=8)
        ttk.Label(f,text="بازه‌های پایین‌تر از تایم‌فریم منبع قابل بازسازی نیستند؛ بازه‌های بالاتر از همان داده تجمیع می‌شوند.").pack(anchor="w")

    def _back(self):
        f=self.frames["back"]
        ttk.Label(f,text="شبیه‌سازی EMA crossover روی داده تاریخی",font=("Tahoma",12,"bold")).pack(anchor="w")
        ttk.Label(f,text="مدل ساده آموزشی؛ هزینه رفت‌وبرگشت از بازده کسر می‌شود.").pack(anchor="w",pady=5)
        ttk.Button(f,text="اجرای بک‌تست",command=self.backtest).pack(anchor="w",pady=6)
        self.back_text=tk.Text(f,bg="#17243a",fg="#e8efff",height=16,wrap="word");self.back_text.pack(fill="both",expand=True,pady=8)
        ttk.Button(f,text="خروجی گزارش CSV",command=self.export_report).pack(anchor="e")

    def _alerts(self):
        f=self.frames["alerts"]
        ttk.Label(f,text="هشدارهای درون‌برنامه‌ای و ارسال اختیاری تلگرام",font=("Tahoma",12,"bold")).pack(anchor="w")
        ttk.Label(f,text="برای تلگرام، متغیرهای محیطی TRADIFY_TELEGRAM_TOKEN و TRADIFY_TELEGRAM_CHAT_ID را در ویندوز تنظیم کنید؛ توکن را داخل برنامه یا فایل عمومی ذخیره نکنید.").pack(anchor="w",pady=8)
        ttk.Button(f,text="ارسال پیام آزمایشی تلگرام",command=self.telegram_test).pack(anchor="w",pady=5)
        self.alert_log=tk.Text(f,bg="#17243a",fg="#e8efff",height=15);self.alert_log.pack(fill="both",expand=True,pady=8)

    def _ai(self):
        f=self.frames["ai"]
        ttk.Label(f,text="هوش مصنوعی محلی با Ollama (بدون هزینه API)",font=("Tahoma",12,"bold")).pack(anchor="w")
        ttk.Label(f,text="پس از نصب Ollama و دریافت مدل llama3.2، تحلیل عددی آخرین وضعیت برای توضیح فارسی به مدل محلی ارسال می‌شود. دریافت مدل به اینترنت و فضای دیسک نیاز دارد.").pack(anchor="w",pady=8)
        ttk.Button(f,text="توضیح آخرین تحلیل با Ollama",command=self.ask_ai).pack(anchor="w",pady=5)
        self.ai_out=tk.Text(f,bg="#17243a",fg="#e8efff",height=18,wrap="word");self.ai_out.pack(fill="both",expand=True,pady=8)

    def _settings(self):
        f=self.frames["settings"];self.vars={}
        for key,label in [("rsi","دوره RSI"),("fast","EMA کوتاه"),("slow","EMA بلند"),("fee","هزینه رفت‌وبرگشت تقریبی (%)"),("poll","فاصله پایش (ثانیه)")]:
            row=ttk.Frame(f);row.pack(anchor="w",pady=7);ttk.Label(row,text=label,width=30).pack(side="left")
            v=tk.StringVar(value=str(self.cfg[key]));self.vars[key]=v;ttk.Entry(row,textvariable=v,width=12).pack(side="left")
        ttk.Button(f,text="ذخیره تنظیمات",command=self.save_settings).pack(anchor="w",pady=10)

    def save_settings(self):
        try:
            c={"symbol":self.symbol.get().upper().strip(),"interval":self.interval.get(),
               "rsi":int(self.vars["rsi"].get()),"fast":int(self.vars["fast"].get()),"slow":int(self.vars["slow"].get()),
               "fee":float(self.vars["fee"].get()),"poll":max(10,int(self.vars["poll"].get()))}
            if c["rsi"]<2 or c["fast"]<2 or c["slow"]<=c["fast"]:raise ValueError()
            self.cfg=c;CONFIG.write_text(json.dumps(c,ensure_ascii=False,indent=2),encoding="utf-8");self.status.set("تنظیمات ذخیره شد")
        except Exception:messagebox.showerror("خطا","مقادیر نامعتبر هستند؛ EMA بلند باید از EMA کوتاه بیشتر باشد.")

    def load_csv(self):
        p=filedialog.askopenfilename(filetypes=[("CSV","*.csv")])
        if not p:return
        try:
            with open(p,encoding="utf-8-sig",newline="") as f:
                sample=f.read(2048);f.seek(0)
                try:dialect=csv.Sniffer().sniff(sample,delimiters=",;\t")
                except:dialect=csv.excel
                reader=csv.DictReader(f,dialect=dialect); rows=[]
                for row in reader:
                    d={str(k).strip().lower():v for k,v in row.items() if k}
                    tm=d.get("time",d.get("date",""))
                    dt=datetime.datetime.fromisoformat(tm.replace("Z","+00:00"))
                    ts=dt.timestamp()
                    rows.append({"time":tm,"timestamp":ts,"open":float(d["open"]),"high":float(d["high"]),"low":float(d["low"]),"close":float(d["close"]),"volume":float(d.get("volume") or 0)})
            rows.sort(key=lambda x:x["timestamp"])
            if len(rows)<30:raise ValueError("حداقل ۳۰ کندل معتبر لازم است.")
            self.bars=rows;self.data_info.set(f"{len(rows)} کندل از {Path(p).name} بارگذاری شد.");self.status.set("CSV بارگذاری شد");self.analyze();self.multi_calc()
        except Exception as e:messagebox.showerror("خطای CSV",str(e))

    def fetch_market(self):
        symbol=self.symbol.get().upper().strip(); interval=self.interval.get()
        def work():
            try:
                q=urllib.parse.urlencode({"symbol":symbol,"interval":interval,"limit":500})
                data=http_json("https://api.binance.com/api/v3/klines?"+q,timeout=15)
                rows=[{"timestamp":x[0]/1000,"time":datetime.datetime.fromtimestamp(x[0]/1000).isoformat(),"open":float(x[1]),"high":float(x[2]),"low":float(x[3]),"close":float(x[4]),"volume":float(x[5])} for x in data]
                self.root.after(0,lambda:self._market_loaded(rows,symbol,interval))
            except Exception as e:self.root.after(0,lambda:messagebox.showerror("دریافت داده ناموفق",str(e)))
        threading.Thread(target=work,daemon=True).start();self.status.set("در حال دریافت داده عمومی بازار…")

    def _market_loaded(self,rows,symbol,interval):
        self.bars=rows;self.data_info.set(f"{len(rows)} کندل {symbol} / {interval} از Binance دریافت شد.")
        self.status.set("داده بازار دریافت شد");self.analyze();self.multi_calc()

    def start_live(self):
        self.live_on=True;self.fetch_market();self._schedule_live()

    def _schedule_live(self):
        if self.live_on:
            self.after_id=self.root.after(max(10,int(self.cfg["poll"]))*1000,self._live_tick)

    def _live_tick(self):
        if self.live_on:self.fetch_market();self._schedule_live()

    def stop_live(self):
        self.live_on=False
        if self.after_id:
            try:self.root.after_cancel(self.after_id)
            except:pass
        self.status.set("پایش دوره‌ای متوقف شد")

    def analyze(self):
        if len(self.bars)<30: self.status.set("ابتدا داده وارد کنید");return
        try:r=indicators(self.bars,self.cfg["rsi"],self.cfg["fast"],self.cfg["slow"])
        except Exception as e:messagebox.showwarning("داده ناکافی",str(e));return
        self.latest=r
        vals={"direction":r["direction"],"score":str(r["score"])+"/100","rsi":f'{r["rsi"]:.2f}',"price":f'{r["price"]:.6f}',
              "ema":f'{r["ema_fast"]:.5f} / {r["ema_slow"]:.5f}',"macd":f'{r["macd"]:.6f}',"atr":f'{r["atr"]:.6f}'}
        for k,v in vals.items():self.metric_vars[k].set(v)
        self.explain.delete("1.0","end")
        self.explain.insert("end",f'نماد: {self.symbol.get()} | جهت: {r["direction"]} | امتیاز: {r["score"]}/100\nRSI={r["rsi"]:.2f} | MACD={r["macd"]:.6f} | ATR={r["atr"]:.6f}\nاین امتیاز صرفاً برآیند سه شرط ساده RSI/MACD/EMA است و احتمال سود یا توصیه معامله نیست.')
        self.status.set(f'تحلیل انجام شد | {len(self.bars)} کندل')

    def multi_calc(self):
        if len(self.bars)<30:return
        for i in self.tree.get_children():self.tree.delete(i)
        base={"1m":1,"3m":3,"5m":5,"15m":15,"30m":30,"1h":60,"2h":120,"4h":240,"6h":360,"12h":720,"1d":1440,"1w":10080,"1M":43200}.get(self.interval.get(),15)
        for name,m in [("M1",1),("M5",5),("M15",15),("M30",30),("H1",60),("H4",240),("D1",1440),("W1",10080),("MN1",43200)]:
            if m<base:
                self.tree.insert("","end",values=(name,"—","—","—","—","—","بازه منبع کوچک‌تر لازم است"));continue
            b=aggregate(self.bars,m//base if m%base==0 else max(1,round(m/base))) if m>base else self.bars
            if len(b)<30:self.tree.insert("","end",values=(name,len(b),"—","—","—","—","تاریخچه ناکافی"));continue
            try:r=indicators(b,self.cfg["rsi"],self.cfg["fast"],self.cfg["slow"])
            except:self.tree.insert("","end",values=(name,len(b),"—","—","—","—","تاریخچه ناکافی"));continue
            self.tree.insert("","end",values=(name,len(b),f'{r["rsi"]:.1f}',f'{r["macd"]:.5f}',r["direction"],r["score"],r["direction"]))

    def backtest(self):
        if len(self.bars)<60:messagebox.showinfo("داده ناکافی","برای بک‌تست حداقل ۶۰ کندل لازم است.");return
        c=[b["close"] for b in self.bars];f=ema(c,self.cfg["fast"]);s=ema(c,self.cfg["slow"])
        pos=0;entry=0;trades=[];fee=self.cfg["fee"]/100
        for i in range(1,len(c)):
            sig=1 if f[i]>s[i] else -1
            if pos==0:pos=sig;entry=c[i]
            elif sig!=pos:trades.append(pos*(c[i]-entry)/entry-fee);pos=sig;entry=c[i]
        if pos:trades.append(pos*(c[-1]-entry)/entry-fee)
        total=1
        for x in trades:total*=1+x
        wins=sum(x>0 for x in trades);gross=(total-1)*100
        self.sim_result={"trades":len(trades),"wins":wins,"return_pct":gross}
        self.back_text.delete("1.0","end")
        self.back_text.insert("end",f"معاملات: {len(trades)}\nمعاملات مثبت: {wins}\nدرصد معاملات مثبت: {wins/len(trades)*100:.1f}%\nبازده مرکب تقریبی پس از هزینه فرضی: {gross:.2f}%\n\nمحدودیت‌ها: بک‌تست ساده EMA، بدون مدل کامل اسپرد، لغزش، funding، محدودیت نقدشوندگی، اندازه موقعیت و اجرای بروکر. نتیجه تاریخی تضمین آینده نیست.")

    def export_report(self):
        if not self.latest:messagebox.showinfo("گزارش","ابتدا تحلیل انجام دهید.");return
        p=filedialog.asksaveasfilename(defaultextension=".csv",filetypes=[("CSV","*.csv")],initialfile="Tradify_Report.csv")
        if not p:return
        with open(p,"w",newline="",encoding="utf-8-sig") as f:
            w=csv.writer(f);w.writerow(["field","value"]);w.writerow(["symbol",self.symbol.get()]);w.writerow(["direction",self.latest["direction"]]);w.writerow(["score",self.latest["score"]]);w.writerow(["rsi",self.latest["rsi"]]);w.writerow(["price",self.latest["price"]])
            for k,v in self.sim_result.items():w.writerow(["backtest_"+k,v])
        self.status.set("گزارش ذخیره شد")

    def telegram_test(self):
        token=os.getenv("TRADIFY_TELEGRAM_TOKEN");chat=os.getenv("TRADIFY_TELEGRAM_CHAT_ID")
        if not token or not chat:messagebox.showinfo("تنظیمات تلگرام","متغیرهای محیطی TRADIFY_TELEGRAM_TOKEN و TRADIFY_TELEGRAM_CHAT_ID را در ویندوز تعریف کنید.");return
        def work():
            try:
                body=urllib.parse.urlencode({"chat_id":chat,"text":"Tradify v3.0: پیام آزمایشی اتصال"}).encode()
                data=http_json("https://api.telegram.org/bot"+token+"/sendMessage",data=body,headers={"Content-Type":"application/x-www-form-urlencoded"})
                self.root.after(0,lambda:self.alert_log.insert("end","پیام آزمایشی تلگرام ارسال شد.\n"))
            except Exception as e:self.root.after(0,lambda:messagebox.showerror("تلگرام",str(e)))
        threading.Thread(target=work,daemon=True).start()

    def ask_ai(self):
        if not self.latest:self.analyze()
        if not self.latest:return
        r=self.latest
        prompt=f"به فارسی، فقط تحلیل آموزشی و بی‌طرفانه بنویس. هیچ توصیه خرید یا فروش نده. داده‌ها: جهت {r['direction']}، امتیاز قاعده‌محور {r['score']}/100، RSI {r['rsi']:.2f}، MACD {r['macd']:.6f}، ATR {r['atr']:.6f}، قیمت {r['price']}. محدودیت‌های این شاخص‌ها را هم توضیح بده."
        def work():
            try:
                body=json.dumps({"model":"llama3.2","prompt":prompt,"stream":False}).encode()
                result=http_json("http://127.0.0.1:11434/api/generate",timeout=120,data=body,headers={"Content-Type":"application/json"})
                txt=result.get("response","پاسخی دریافت نشد.")
                self.root.after(0,lambda:(self.ai_out.delete("1.0","end"),self.ai_out.insert("end",txt)))
            except Exception as e:self.root.after(0,lambda:messagebox.showerror("Ollama در دسترس نیست","Ollama را نصب و مدل llama3.2 را دریافت کنید.\nollama pull llama3.2\n"+str(e)))
        threading.Thread(target=work,daemon=True).start()

    def close(self):
        self.stop_live();self.root.destroy()

if __name__=="__main__":
    root=tk.Tk();Tradify(root);root.mainloop()
