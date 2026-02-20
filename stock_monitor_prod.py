# ============================================================
# STOCK MONITOR – FULL PRODUCTION VERSION (2026 FINAL)
# With Baseline + EOD + Calendar + Alerts + Analytics
# ============================================================


#https://www.sex.com/en/videos/879345


import faulthandler
faulthandler.enable()

print("[BOOT] Loading Stock Monitor...")

# ===================== IMPORTS =====================

import yfinance as yf
import pandas as pd
import time
import os
import pytz
import threading
import traceback
import smtplib
import sys
import zipfile

import pandas_market_calendars as mcal

from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from twilio.rest import Client

# ===================== CONFIG =====================

STOCKS = {
    "VBR (Small-Cap)": "VBR",
    "VOO (SP500)": "VOO",
    "VXUS (Intl ETF)": "VXUS",
    "QQQ Nasdaq-100": "QQQ",
    "Citi Bank": "C",
    "CRWD": "CRWD",
    "GE": "GE",
    "GOOG": "GOOG",
    "LLY": "LLY",
    "Nvidia (NVDA)": "NVDA",
    "TSLA": "TSLA",
    "UNH": "UNH"
}

FETCH_INTERVAL_MINUTES = 30

FORCE_RUN_OUTSIDE_MARKET_HOURS = False
RUN_ON_WEEKENDS = False

SELL_THRESHOLD = 2.5  # %

BASE_DIR = r"C:\StockMonitor"

DATA_DIR = os.path.join(BASE_DIR, "data")
LOG_DIR = os.path.join(BASE_DIR, "logs")
ARCHIVE_DIR = os.path.join(BASE_DIR, "archive")
CLOUD_DIR = r"C:\StockMonitor\GoogleDriveBackup"

EXCEL_FILE = os.path.join(BASE_DIR, "Diverse_Stocks_Closing_Prices.xlsx")
HTML_FILE = os.path.join(DATA_DIR, "Stock_Dashboard.html")

RUN_LOG = os.path.join(LOG_DIR, "run.log")
HEARTBEAT_FILE = os.path.join(LOG_DIR, "heartbeat.txt")
CRASH_LOG = os.path.join(LOG_DIR, "crash.log")


# ===================== EMAIL =====================

EMAIL_ADDRESS = "dglanville@gmail.com"
EMAIL_PASSWORD = "tpib kryt avnz fgvi"
RECIPIENT_EMAIL = "dglanville@gmail.com"


# ===================== TWILIO =====================

TWILIO_SID = os.getenv("TWILIO_SID")
TWILIO_TOKEN = os.getenv("TWILIO_TOKEN")
TWILIO_FROM = os.getenv("TWILIO_FROM")
TWILIO_TO = os.getenv("TWILIO_TO")

sms_client = None

if all([TWILIO_SID, TWILIO_TOKEN, TWILIO_FROM, TWILIO_TO]):
    sms_client = Client(TWILIO_SID, TWILIO_TOKEN)
    print("[BOOT] Twilio enabled")
else:
    print("[BOOT] Twilio disabled")


# ===================== TIMEZONE =====================

EASTERN = pytz.timezone("US/Eastern")


# ===================== MARKET CALENDAR =====================

NYSE = mcal.get_calendar("NYSE")


# ===================== DIRECTORIES =====================

for d in [DATA_DIR, LOG_DIR, ARCHIVE_DIR, CLOUD_DIR]:
    os.makedirs(d, exist_ok=True)


# ===================== GLOBALS =====================

price_grid = {}

LAST_ACTIVITY = None
LAST_RUN_SLOT = None
CURRENT_DATE = None

NO_DATA_COUNT = 0
WEEKLY_DATA = {}

PREMARKET_CAPTURED = False
EOD_CAPTURED = False


# ===================== HELPERS =====================

def eastern_now():
    return datetime.now(EASTERN)


def log(msg):

    ts = eastern_now().strftime("%Y-%m-%d %I:%M:%S %p ET")
    line = f"[{ts}] {msg}"

    print(line)

    try:
        with open(RUN_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except:
        pass


def mark_alive():
    global LAST_ACTIVITY
    LAST_ACTIVITY = eastern_now()


# ===================== MARKET =====================

def get_market_schedule(date):

    sched = NYSE.schedule(date, date)

    if sched.empty:
        return None

    row = sched.iloc[0]

    return {
        "open": row["market_open"].tz_convert(EASTERN),
        "close": row["market_close"].tz_convert(EASTERN)
    }


def is_weekend(dt):
    return dt.weekday() >= 5


def is_market_open(dt):

    if not RUN_ON_WEEKENDS and is_weekend(dt):
        return False

    if FORCE_RUN_OUTSIDE_MARKET_HOURS:
        return True

    sched = get_market_schedule(dt.date())

    if not sched:
        return False

    return sched["open"].time() <= dt.time() <= sched["close"].time()


# ===================== SMS =====================

def send_sms(msg):

    if not sms_client:
        return

    try:

        sms_client.messages.create(
            body=msg,
            from_=TWILIO_FROM,
            to=TWILIO_TO
        )

        log("SMS sent")

    except Exception as e:
        log(f"SMS ERROR: {e}")


# ===================== SCHEDULER =====================

def get_slot(now):

    m = (now.minute // FETCH_INTERVAL_MINUTES) * FETCH_INTERVAL_MINUTES

    slot = now.replace(
        minute=m,
        second=0,
        microsecond=0
    )

    return slot.strftime("%Y%m%d-%H%M")


def should_run(now):

    global LAST_RUN_SLOT

    slot = get_slot(now)

    if now.minute % FETCH_INTERVAL_MINUTES != 0:
        return False

    if LAST_RUN_SLOT == slot:
        return False

    LAST_RUN_SLOT = slot
    return True


# ===================== HEARTBEAT =====================

def heartbeat_loop():

    while True:

        try:
            with open(HEARTBEAT_FILE, "w") as f:
                f.write(eastern_now().isoformat())
        except:
            pass

        time.sleep(300)


# ===================== WATCHDOG =====================

def watchdog_loop(timeout=60):

    global LAST_ACTIVITY

    while True:

        try:

            if LAST_ACTIVITY:

                diff = (eastern_now() - LAST_ACTIVITY).total_seconds() / 60

                if diff > timeout:
                    log("WATCHDOG: Restarting")
                    os._exit(2)

        except:
            pass

        time.sleep(120)


# ===================== SAFE FETCH =====================

def fetch_price(ticker, timeout=25):

    result = {"val": None}

    def worker():

        try:

            df = yf.download(
                ticker,
                period="5d",
                interval="1m",
                prepost=True,
                progress=False,
                threads=False
            )

            if df is None or df.empty:
                return

            closes = df["Close"].dropna()

            if closes.empty:
                return

            v = closes.iloc[-1]

            if isinstance(v, pd.Series):
                v = v.iloc[-1]

            result["val"] = round(float(v), 2)

        except:
            pass


    t = threading.Thread(target=worker, daemon=True)
    t.start()
    t.join(timeout)

    if t.is_alive():
        log(f"TIMEOUT {ticker}")
        return None

    return result["val"]


# ===================== SNAPSHOTS =====================

def capture_premarket_snapshot():

    global PREMARKET_CAPTURED

    if PREMARKET_CAPTURED:
        return

    now = eastern_now()

    if not (now.hour == 9 and now.minute < 5):
        return

    log("Capturing 9:00 AM baseline")

    slot = "09:00"

    for _, ticker in STOCKS.items():

        p = fetch_price(ticker)
        price_grid.setdefault(ticker, {})[slot] = p

        mark_alive()
        time.sleep(1)

    PREMARKET_CAPTURED = True

    log("9:00 AM baseline captured")


def capture_eod_snapshot():

    global EOD_CAPTURED

    if EOD_CAPTURED:
        return

    now = eastern_now()

    if not (now.hour == 16 and 30 <= now.minute < 35):
        return

    log("Capturing 4:30 PM final snapshot")

    slot = "16:30"

    for _, ticker in STOCKS.items():

        p = fetch_price(ticker)
        price_grid.setdefault(ticker, {})[slot] = p

        mark_alive()
        time.sleep(1)

    EOD_CAPTURED = True

    log("4:30 PM snapshot captured")


# ===================== ANALYTICS =====================

def moving_average(vals, n=5):

    if len(vals) < n:
        return None

    return round(sum(vals[-n:]) / n, 2)


def volatility(vals):

    if len(vals) < 3:
        return 0

    return round(pd.Series(vals).pct_change().std() * 100, 2)


def ai_trend(vals):

    if len(vals) < 4:
        return "Insufficient data"

    if vals[-1] > vals[-2] > vals[-3]:
        return "Strong upward momentum"

    if vals[-1] < vals[-2] < vals[-3]:
        return "Sustained downward pressure"

    return "Sideways"


# ===================== CLOUD =====================

def cloud_backup():

    name = f"backup_{eastern_now().strftime('%Y%m%d_%H%M')}.zip"
    path = os.path.join(CLOUD_DIR, name)

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:

        for folder in [DATA_DIR, LOG_DIR, ARCHIVE_DIR]:

            for root, _, files in os.walk(folder):

                for f in files:

                    full = os.path.join(root, f)
                    arc = os.path.relpath(full, BASE_DIR)

                    z.write(full, arc)

    log("Cloud backup created")


# ===================== EXCEL =====================
def update_excel(prices):
    today_col = eastern_now().strftime("%m/%d/%Y").lstrip("0").replace("/0", "/")

    if os.path.exists(EXCEL_FILE):
        df = pd.read_excel(EXCEL_FILE)
    else:
        df = pd.DataFrame({"Stock": list(STOCKS.keys())})

    if "Stock" not in df.columns:
        raise ValueError("Excel file missing 'Stock' column")

    df = df.set_index("Stock")

    for stock in STOCKS.keys():
        if stock not in df.index:
            df.loc[stock] = pd.NA

    if today_col not in df.columns:
        df[today_col] = pd.NA

    for stock, value in prices.items():
        df.at[stock, today_col] = value

    df_out = df.copy().reset_index()
    df_out.to_excel(EXCEL_FILE, index=False)
    
# ===================== HTML =====================

def render_html():

    times = sorted({
        t for stock in price_grid.values() for t in stock
    })

    html = f"""
<html><head><style>
body {{ font-family: Arial; }}
table {{ border-collapse: collapse; font-size:12px; }}
th,td {{ border:1px solid #ccc; padding:4px; text-align:center }}
th {{ background:#4CAF50; color:white }}
.up {{ background:#90EE90 }}
.down {{ background:#FFD700 }}
.sell {{ background:#FF9999; font-weight:bold }}
.hold {{ background:#ADD8E6; font-weight:bold }}
</style></head><body>

<h2>Stock Monitor</h2>
<p>Updated: {eastern_now()}</p>

<table>
<tr><th>Stock</th><th>Ticker</th>
"""

    for t in times:
        html += f"<th>{t}</th>"

    html += """
<th>MA</th>
<th>Vol</th>
<th>Trend</th>
<th>% Gain</th>
<th>Action</th>
</tr>
"""


    for name, ticker in STOCKS.items():

        data = price_grid.get(ticker, {})
        vals = [v for v in data.values() if v]

        ma = moving_average(vals)
        vol = volatility(vals)
        trend = ai_trend(vals)

        gain = None
        action = "HOLD"

        if len(vals) >= 2:

            start = vals[0]
            curr = vals[-1]

            if start and curr:

                gain = round(((curr - start) / start) * 100, 2)

                if gain >= SELL_THRESHOLD:
                    action = "SELL"


        html += f"<tr><td>{name}</td><td>{ticker}</td>"

        prev = None


        for t in times:

            v = data.get(t)
            cls = ""

            if v and prev:
                cls = "up" if v > prev else "down" if v < prev else ""

            html += f"<td class='{cls}'>{v if v else '-'}</td>"

            if v:
                prev = v


        if gain is None:

            g = "-"
            a = "-"
            acls = ""

        else:

            g = f"{gain}%"

            if action == "SELL":
                a = "SELL"
                acls = "sell"
            else:
                a = "HOLD"
                acls = "hold"


        html += f"""
<td>{ma if ma else "None"}</td>
<td>{vol}%</td>
<td>{trend}</td>
<td>{g}</td>
<td class="{acls}">{a}</td>
</tr>
"""


    html += "</table></body></html>"


    with open(HTML_FILE, "w", encoding="utf-8") as f:
        f.write(html)

    log("HTML generated")


# ===================== EMAIL =====================

def send_email():

    try:

        msg = MIMEMultipart()

        msg["From"] = EMAIL_ADDRESS
        msg["To"] = RECIPIENT_EMAIL
        msg["Subject"] = "Stock Monitor Update"

        with open(HTML_FILE, "r", encoding="utf-8") as f:
            content = f.read()

        msg.attach(MIMEText(content, "html"))

        with smtplib.SMTP("smtp.gmail.com", 587, timeout=30) as server:

            server.starttls()
            server.login(EMAIL_ADDRESS, EMAIL_PASSWORD)
            server.send_message(msg)

        log("Email sent")

    except Exception as e:
        log(f"EMAIL ERROR: {e}")


# ===================== WEEKLY =====================

def send_weekly_summary():

    if not WEEKLY_DATA:
        return

    body = "Weekly Summary\n\n"

    for s, v in WEEKLY_DATA.items():

        if len(v) >= 2 and v[0]:

            pct = ((v[-1] - v[0]) / v[0]) * 100

            body += f"{s}: {pct:.2f}%\n"

    send_sms("📊 Weekly summary sent")

    WEEKLY_DATA.clear()

    log("Weekly summary sent")


# ===================== CYCLE =====================

def run_cycle():

    global NO_DATA_COUNT, WEEKLY_DATA

    start = eastern_now()
    slot = start.strftime("%H:%M")

    log(f"Starting cycle {slot}")

    prices = {}
    no_data = True


    for name, ticker in STOCKS.items():

        p = fetch_price(ticker)

        if p:
            no_data = False

        price_grid.setdefault(ticker, {})[slot] = p
        prices[name] = p

        WEEKLY_DATA.setdefault(name, []).append(p)

        mark_alive()
        time.sleep(1)


    if no_data:
        NO_DATA_COUNT += 1
    else:
        NO_DATA_COUNT = 0


    if NO_DATA_COUNT >= 2:

        send_sms("⚠️ No stock data for 2 cycles")
        NO_DATA_COUNT = 0


    log("Prices fetched")

    update_excel(prices)
    render_html()
    send_email()

    mark_alive()

    log("Cycle complete")


# ===================== MAIN =====================

def run():

    global LAST_ACTIVITY, CURRENT_DATE
    global PREMARKET_CAPTURED, EOD_CAPTURED

    LAST_ACTIVITY = eastern_now()
    CURRENT_DATE = eastern_now().date()

    log("Stock Monitor started")

    send_sms("📱 Stock Monitor started")


    while True:

        try:

            now = eastern_now()

            # New day reset
            if now.date() != CURRENT_DATE:

                cloud_backup()

                CURRENT_DATE = now.date()

                PREMARKET_CAPTURED = False
                EOD_CAPTURED = False


            # Special snapshots
            capture_premarket_snapshot()
            capture_eod_snapshot()


            # Weekly summary
            if now.weekday() == 4 and now.hour == 16 and now.minute >= 30:
                send_weekly_summary()


            # Normal cycle
            if is_market_open(now) and should_run(now):
                run_cycle()


            mark_alive()
            time.sleep(5)

        except Exception:

            log("MAIN LOOP ERROR")

            with open(CRASH_LOG, "a") as f:
                f.write(f"\n[{eastern_now()}]\n{traceback.format_exc()}")

            time.sleep(30)


# ===================== ENTRY =====================

if __name__ == "__main__":

    print("[BOOT] Starting threads...")

    threading.Thread(target=heartbeat_loop, daemon=True).start()
    threading.Thread(target=watchdog_loop, daemon=True).start()

    try:
        run()

    except Exception as e:

        print("[FATAL] Startup crash:", e)

        with open(CRASH_LOG, "a") as f:
            f.write(f"\n[{eastern_now()}]\n{traceback.format_exc()}")

        sys.exit(1)
