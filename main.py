# Tradify Android - first mobile port of the supplied Windows source
import json, urllib.request, urllib.parse, datetime, threading
from kivy.app import App
from kivy.lang import Builder
from kivy.clock import Clock
from kivy.metrics import dp
from kivy.properties import StringProperty
from kivy.uix.boxlayout import BoxLayout

APP_NAME = "Tradify v3.0"

def http_json(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "Tradify/3.0 Android"})
    with urllib.request.urlopen(req, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))

def ema(values, period):
    if not values: return []
    k = 2 / (period + 1)
    out = [values[0]]
    for value in values[1:]: out.append(value * k + out[-1] * (1-k))
    return out

def indicators(bars, rp=14, fp=9, sp=21):
    closes = [b["close"] for b in bars]
    if len(closes) < max(rp+2, sp+2, 30):
        raise ValueError("حداقل ۳۰ کندل برای تحلیل لازم است.")
    gains, losses = [], []
    for i in range(1, len(closes)):
        d = closes[i] - closes[i-1]
        gains.append(max(d, 0)); losses.append(max(-d, 0))
    avg_gain = sum(gains[:rp]) / rp
    avg_loss = sum(losses[:rp]) / rp
    rsi = 100 if avg_loss == 0 else 100 - 100/(1 + avg_gain/avg_loss)
    for i in range(rp, len(gains)):
        avg_gain = (avg_gain*(rp-1) + gains[i])/rp
        avg_loss = (avg_loss*(rp-1) + losses[i])/rp
        rsi = 100 if avg_loss == 0 else 100 - 100/(1 + avg_gain/avg_loss)
    fast, slow = ema(closes, fp), ema(closes, sp)
    macd_line = [a-b for a,b in zip(ema(closes,12), ema(closes,26))]
    signal = ema(macd_line, 9)
    trs=[]
    for i,b in enumerate(bars):
        prev = closes[i-1] if i else closes[0]
        trs.append(max(b['high']-b['low'], abs(b['high']-prev), abs(b['low']-prev)))
    atr = sum(trs[-14:]) / min(14, len(trs))
    score = (1 if rsi>55 else -1 if rsi<45 else 0) + (1 if macd_line[-1]>signal[-1] else -1 if macd_line[-1]<signal[-1] else 0) + (1 if fast[-1]>slow[-1] else -1 if fast[-1]<slow[-1] else 0)
    return {"rsi":rsi,"ema_fast":fast[-1],"ema_slow":slow[-1],"macd":macd_line[-1]-signal[-1],"atr":atr,"score":round(50+score*16.67),"direction":"صعودی" if score>=2 else "نزولی" if score<=-2 else "خنثی","price":closes[-1]}

KV = r'''
<TradifyPanel>:
    orientation: 'vertical'
    padding: dp(12)
    spacing: dp(9)
    canvas.before:
        Color:
            rgba: (0.055, 0.085, 0.14, 1)
        Rectangle:
            pos: self.pos
            size: self.size
    Label:
        text: '[b]TRADIFY v3.0[/b]  |  پنل تحلیل بازار'
        markup: True
        font_size: '21sp'
        size_hint_y: None
        height: dp(46)
        color: (0.48,0.68,1,1)
    TextInput:
        id: symbol
        text: 'BTCUSDT'
        hint_text: 'نماد، مانند BTCUSDT'
        multiline: False
        size_hint_y: None
        height: dp(46)
        font_size: '17sp'
    Spinner:
        id: interval
        text: '15m'
        values: ['1m','3m','5m','15m','30m','1h','2h','4h','6h','12h','1d','1w','1M']
        size_hint_y: None
        height: dp(46)
    Button:
        text: 'دریافت داده و تحلیل'
        size_hint_y: None
        height: dp(48)
        on_release: root.fetch_market()
    Button:
        text: 'بک‌تست ساده EMA'
        size_hint_y: None
        height: dp(44)
        on_release: root.backtest()
    Label:
        text: root.status
        size_hint_y: None
        height: dp(34)
        color: (0.65,0.83,1,1)
    ScrollView:
        do_scroll_x: False
        Label:
            text: root.output
            size_hint_y: None
            height: self.texture_size[1] + dp(28)
            text_size: self.width - dp(12), None
            halign: 'right'
            valign: 'top'
            color: (0.92,0.95,1,1)
            font_size: '16sp'
    Label:
        text: 'ابزار تحلیلی/آموزشی؛ سفارش واقعی ثبت نمی‌کند.'
        size_hint_y: None
        height: dp(30)
        font_size: '12sp'
        color: (0.7,0.73,0.8,1)
'''

class TradifyPanel(BoxLayout):
    status = StringProperty('آماده')
    output = StringProperty('نماد و تایم‌فریم را انتخاب کن و «دریافت داده و تحلیل» را بزن.')
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bars=[]
    def fetch_market(self):
        symbol=self.ids.symbol.text.strip().upper()
        interval=self.ids.interval.text
        if not symbol or not symbol.replace('USDT','').isalnum():
            self.status='نماد را بررسی کن.'; return
        self.status='در حال دریافت داده از Binance…'
        def worker():
            try:
                query=urllib.parse.urlencode({'symbol':symbol,'interval':interval,'limit':500})
                raw=http_json('https://api.binance.com/api/v3/klines?'+query)
                bars=[]
                for x in raw:
                    bars.append({'timestamp':x[0]/1000,'time':datetime.datetime.fromtimestamp(x[0]/1000).isoformat(),'open':float(x[1]),'high':float(x[2]),'low':float(x[3]),'close':float(x[4]),'volume':float(x[5])})
                Clock.schedule_once(lambda dt:self._loaded(bars),0)
            except Exception as exc:
                msg=str(exc)
                Clock.schedule_once(lambda dt:setattr(self,'status','خطای دریافت: '+msg[:150]),0)
        threading.Thread(target=worker,daemon=True).start()
    def _loaded(self,bars):
        self.bars=bars
        self.status=f'{len(bars)} کندل دریافت شد'
        self.analyze()
    def analyze(self):
        try:
            r=indicators(self.bars)
            self.output=(f"نماد: {self.ids.symbol.text.upper()}\nتایم‌فریم: {self.ids.interval.text}\n\n"
                f"جهت ترکیبی: {r['direction']}\nامتیاز شاخص‌ها: {r['score']}/100\n"
                f"RSI(14): {r['rsi']:.2f}\nقیمت آخر: {r['price']:.8g}\n"
                f"EMA(9): {r['ema_fast']:.8g}\nEMA(21): {r['ema_slow']:.8g}\n"
                f"MACD اختلاف: {r['macd']:.8g}\nATR(14): {r['atr']:.8g}\n\n"
                'توجه: امتیاز، احتمال سود نیست و سیگنال قطعی خرید/فروش محسوب نمی‌شود.')
            self.status='تحلیل انجام شد'
        except Exception as exc: self.status=str(exc)
    def backtest(self):
        if len(self.bars)<60:
            self.status='اول داده دریافت کن؛ برای بک‌تست حداقل ۶۰ کندل لازم است.'; return
        closes=[b['close'] for b in self.bars]
        f,s=ema(closes,9),ema(closes,21)
        position=0; entry=0; returns=[]
        for i in range(1,len(closes)):
            signal=1 if f[i]>s[i] else -1
            if position==0: position=signal; entry=closes[i]
            elif signal!=position:
                returns.append(position*(closes[i]-entry)/entry-0.001)
                position=signal; entry=closes[i]
        if position: returns.append(position*(closes[-1]-entry)/entry-0.001)
        equity=1.0
        for ret in returns: equity*=1+ret
        wins=sum(x>0 for x in returns)
        self.output += (f"\n\nبک‌تست نمونه EMA(9/21)\nتعداد معاملات: {len(returns)}\n"
            f"معاملات مثبت: {wins}\nبازده مرکب تقریبی: {(equity-1)*100:.2f}%\n"
            'کارمزد فرضی هر معامله: ۰٫۱٪؛ این بک‌تست ساده و غیرتضمینی است.')
        self.status='بک‌تست تمام شد'

class TradifyAndroidApp(App):
    def build(self):
        Builder.load_string(KV)
        self.title=APP_NAME
        return TradifyPanel()

if __name__ == '__main__':
    TradifyAndroidApp().run()
