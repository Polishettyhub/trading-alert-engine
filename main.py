"""
Trading Alert Engine — FastAPI Webhook Server
Receives TradingView alerts → Formats → Sends to Telegram
"""

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import JSONResponse
import httpx
import json
import logging
from datetime import datetime
import os
from dotenv import load_dotenv

load_dotenv()

# ============================================================
# CONFIG — Set these in your .env file
# ============================================================
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN")   # From @BotFather
TELEGRAM_CHAT_ID   = os.getenv("TELEGRAM_CHAT_ID")     # Your chat/channel ID
WEBHOOK_SECRET     = os.getenv("WEBHOOK_SECRET", "")   # Optional security key

# ============================================================
# SETUP
# ============================================================
app = FastAPI(title="Trading Alert Engine", version="1.0.0")
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ============================================================
# TELEGRAM FORMATTER
# ============================================================
def format_telegram_message(data: dict) -> str:
    """Format alert data into a clean Telegram message"""

    signal    = data.get("signal", "").upper()
    ticker    = data.get("ticker", "UNKNOWN")
    timeframe = data.get("timeframe", "?")
    entry     = data.get("entry", 0)
    sl        = data.get("stop_loss", 0)
    sl_pct    = data.get("sl_pct", 0)
    t1        = data.get("target1", 0)
    t1_pct    = data.get("t1_pct", 0)
    t2        = data.get("target2", 0)
    t2_pct    = data.get("t2_pct", 0)
    t3        = data.get("target3", 0)
    t3_pct    = data.get("t3_pct", 0)
    rrr1      = data.get("rrr1", 1)
    rrr2      = data.get("rrr2", 2)
    rrr3      = data.get("rrr3", 3)
    now       = datetime.now().strftime("%I:%M %p")

    # Signal emoji
    if signal == "BUY":
        signal_emoji = "🟢"
        signal_label = "**BUY**"
        sl_arrow     = "🔻"
    else:
        signal_emoji = "🔴"
        signal_label = "**SELL**"
        sl_arrow     = "🔺"

    # Build message (mirrors your screenshot style)
    msg = f"""
{signal_emoji} {signal_label} | `{ticker}` | {timeframe}m

💰 *Entry Price:*   `${entry:,.2f}`

{sl_arrow} *Stop Loss:*     `${sl:,.2f}` ({sl_pct:+.2f}%)

🎯 *Target 1:*     `${t1:,.2f}` ({t1_pct:+.2f}%) | RRR: {rrr1}
🎯 *Target 2:*     `${t2:,.2f}` ({t2_pct:+.2f}%) | RRR: {rrr2}
🎯 *Target 3:*     `${t3:,.2f}` ({t3_pct:+.2f}%) | RRR: {rrr3}

⏰ {now}
    """.strip()

    return msg


def format_options_hint(data: dict) -> str:
    """Add options suggestion based on signal"""
    signal = data.get("signal", "").upper()
    ticker = data.get("ticker", "")

    if signal == "BUY":
        return f"\n\n📋 *Options Idea:* Consider `{ticker}` CALL options\n➡️ Look for ATM or 1 strike ITM\n➡️ Expiry: Same day (0DTE) or next day"
    else:
        return f"\n\n📋 *Options Idea:* Consider `{ticker}` PUT options\n➡️ Look for ATM or 1 strike ITM\n➡️ Expiry: Same day (0DTE) or next day"


# ============================================================
# SEND TO TELEGRAM
# ============================================================
async def send_telegram(message: str):
    """Send message to Telegram bot"""
    if not TELEGRAM_BOT_TOKEN or not TELEGRAM_CHAT_ID:
        logger.error("Telegram credentials not configured!")
        return False

    url  = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/sendMessage"
    data = {
        "chat_id":    TELEGRAM_CHAT_ID,
        "text":       message,
        "parse_mode": "Markdown"
    }

    async with httpx.AsyncClient() as client:
        try:
            resp = await client.post(url, json=data, timeout=10)
            resp.raise_for_status()
            logger.info(f"✅ Telegram alert sent successfully")
            return True
        except Exception as e:
            logger.error(f"❌ Telegram send failed: {e}")
            return False


# ============================================================
# ALERT LOG (simple in-memory, swap for DB later)
# ============================================================
alert_log = []

def log_alert(data: dict, status: str):
    alert_log.append({
        "timestamp": datetime.now().isoformat(),
        "ticker":    data.get("ticker"),
        "signal":    data.get("signal"),
        "entry":     data.get("entry"),
        "status":    status
    })
    # Keep last 100 alerts
    if len(alert_log) > 100:
        alert_log.pop(0)


# ============================================================
# ROUTES
# ============================================================
@app.get("/")
async def root():
    return {"status": "Trading Alert Engine is running 🚀"}


@app.get("/health")
async def health():
    return {
        "status":       "healthy",
        "telegram":     bool(TELEGRAM_BOT_TOKEN),
        "alerts_today": len(alert_log)
    }


@app.get("/alerts")
async def get_alerts():
    """View last 100 alerts received"""
    return {"alerts": alert_log[-20:]}  # last 20


@app.post("/webhook")
async def receive_alert(request: Request):
    """
    TradingView sends alerts here.
    Set this URL in TradingView: https://YOUR_DOMAIN/webhook
    """
    # Optional: validate secret key
    secret = request.headers.get("X-Webhook-Secret", "")
    if WEBHOOK_SECRET and secret != WEBHOOK_SECRET:
        raise HTTPException(status_code=401, detail="Invalid webhook secret")

    # Parse body
    try:
        body = await request.body()
        data = json.loads(body)
        logger.info(f"📩 Alert received: {data}")
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Invalid JSON payload")

    # Validate required fields
    required = ["signal", "ticker", "entry", "stop_loss"]
    missing  = [f for f in required if f not in data]
    if missing:
        raise HTTPException(status_code=422, detail=f"Missing fields: {missing}")

    # Format & send
    message = format_telegram_message(data)

    # Add options hint for day trading
    message += format_options_hint(data)

    success = await send_telegram(message)
    log_alert(data, "sent" if success else "failed")

    return JSONResponse({
        "status":  "ok" if success else "telegram_failed",
        "ticker":  data.get("ticker"),
        "signal":  data.get("signal"),
        "sent_at": datetime.now().isoformat()
    })


# ============================================================
# RUN
# ============================================================
if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
