#!/usr/bin/env python3
"""مدیر تیم | OSM Manager — Telegram bot that manages Mani's Online Soccer
Manager team instantly, inside the bot, via the game's own web API.
Credit: Mani. N
"""
import json, os, threading, time, traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

os.environ["NO_PROXY"] = "localhost,127.0.0.1"
os.environ["no_proxy"] = "localhost,127.0.0.1"

TOKEN = os.environ["BOT_TOKEN"]
BASE = Path(__file__).parent
ACCOUNTS_FILE = BASE / "accounts.json"
OFFSET_FILE = BASE / "offset.txt"
API = f"https://api.telegram.org/bot{TOKEN}"

import httpx
_client = httpx.Client(timeout=httpx.Timeout(70.0, connect=10.0),
                       limits=httpx.Limits(max_keepalive_connections=10))
_pool = ThreadPoolExecutor(max_workers=8)
_lock = threading.Lock()

# per-user conversation state: {user_id: ("email"|"code", email_or_None)}
state = {}


def tg(method, **params):
    try:
        r = _client.post(f"{API}/{method}", json=params)
        data = r.json()
        if not data.get("ok"):
            print(f"tg {method} failed: {data}", flush=True)
        return data
    except Exception as e:
        print(f"tg {method} error: {e}", flush=True)
        return {}


def send(chat_id, text, markup=None):
    for i in range(0, max(len(text), 1), 3500):
        params = {"chat_id": chat_id, "text": text[i:i + 3500]}
        if markup and i + 3500 >= len(text):
            params["reply_markup"] = markup
        tg("sendMessage", **params)


def load_accounts():
    if ACCOUNTS_FILE.exists():
        try:
            return json.loads(ACCOUNTS_FILE.read_text())
        except Exception:
            return {}
    return {}


def save_accounts(accounts):
    with _lock:
        ACCOUNTS_FILE.write_text(json.dumps(accounts, ensure_ascii=False, indent=2))


def menu(connected):
    rows = [
        [{"text": "📊 گزارش تیم", "callback_data": "report"},
         {"text": "👥 بازیکنان", "callback_data": "players"}],
        [{"text": "💰 امور مالی", "callback_data": "finances"},
         {"text": "🔔 اعلان‌ها", "callback_data": "notifs"}],
        [{"text": "🔁 نقل‌وانتقالات", "callback_data": "transfers"},
         {"text": "🎯 تاکتیک", "callback_data": "tactics"}],
        [{"text": "⚽ چیدن خودکار ترکیب", "callback_data": "autofill"}],
    ]
    rows.append([{"text": "🔗 اتصال حساب OSM" if not connected else "🔄 اتصال دوباره حساب",
                  "callback_data": "connect"}])
    return {"inline_keyboard": rows}


def is_connected(user_id):
    return bool(load_accounts().get(str(user_id), {}).get("connected"))


def get_osm(user_id):
    """OsmApi with a valid token; refreshes once if the access token died.
    Returns (osm, league, team) or (None, None, None) with reason in osm."""
    from osm_api import OsmApi
    acc = load_accounts().get(str(user_id), {})
    if not acc.get("connected"):
        return None, None, None
    osm = OsmApi(acc.get("access_token"), acc.get("refresh_token"))
    league, team, status, _ = osm.league_team()
    if status in (401, 403) and acc.get("refresh_token"):
        rstatus, _ = osm.refresh()
        if rstatus == 200 and osm.access_token:
            accounts = load_accounts()
            accounts[str(user_id)].update(
                access_token=osm.access_token, refresh_token=osm.refresh_token)
            save_accounts(accounts)
            league, team, status, _ = osm.league_team()
    if status != 200:
        return ("error", status), None, None
    return osm, league, team


def pretty(data, limit=2800):
    if isinstance(data, str):
        return data[:limit]
    return json.dumps(data, ensure_ascii=False, indent=1)[:limit]


def handle_message(msg):
    chat_id = msg["chat"]["id"]
    user_id = msg["from"]["id"]
    text = (msg.get("text") or "").strip()
    st = state.get(user_id)

    if text.lower() in ("/creator", "/credit"):
        send(chat_id, "🤖 این ربات و کدهای آن توسط Mani. N نوشته شده است.")
        return
    if text.startswith("/start") or text.startswith("/menu"):
        state.pop(user_id, None)
        send(chat_id, "سلام مانی ⚽ مدیر تیم OSM در خدمته.\n"
                      + ("حسابت وصله ✅ چی کار کنیم؟" if is_connected(user_id)
                         else "اول حسابت رو وصل کن تا همه‌چیز مستقیم و در لحظه انجام بشه."),
             menu(is_connected(user_id)))
        return

    if st and st[0] == "email":
        if "@" not in text:
            send(chat_id, "📧 این ایمیل به نظر نمیاد. ایمیل حسابت رو درست بفرست، یا /start بزن برای برگشت به منو.")
            return
        email = text
        send(chat_id, "⏳ دارم کد ورود رو به ایمیلت می‌فرستم...")
        from osm_api import OsmApi
        status, resp = OsmApi().request_code(email)
        if status == 200:
            state[user_id] = ("code", email)
            send(chat_id, "📧 کد ورود به ایمیلت رفت. کد رو همین‌جا بفرست.\n"
                          "اگه نیومد، اسپم رو چک کن؛ برای ارسال دوباره بنویس: دوباره")
        else:
            state.pop(user_id, None)
            send(chat_id, f"❌ ارسال کد ناموفق بود (خطای {status}).\n{pretty(resp, 400)}",
                 menu(is_connected(user_id)))
        return

    if st and st[0] == "code":
        email = st[1]
        if text == "دوباره":
            from osm_api import OsmApi
            status, _ = OsmApi().request_code(email)
            send(chat_id, "📧 کد دوباره فرستاده شد؛ کد جدید رو بفرست:"
                 if status == 200 else f"❌ ارسال دوباره ناموفق بود (خطای {status})")
            return
        code = "".join(ch for ch in text if ch.isdigit())
        if not code:
            send(chat_id, "🔢 کد رو به‌صورت عدد بفرست، یا بنویس «دوباره» تا کد جدید بیاد.")
            return
        send(chat_id, "⏳ دارم وارد حسابت می‌شم...")
        from osm_api import OsmApi
        osm = OsmApi()
        status, resp = osm.login_with_code(email, code)
        if status == 200 and osm.access_token:
            accounts = load_accounts()
            accounts[str(user_id)] = {
                "email": email, "connected": True,
                "access_token": osm.access_token,
                "refresh_token": osm.refresh_token,
                "at": datetime.now().isoformat(timespec="seconds")}
            save_accounts(accounts)
            state.pop(user_id, None)
            league, team, lstatus, _ = osm.league_team()
            extra = (f"\n⚽ تیمت پیدا شد (لیگ {league}، تیم {team})."
                     if league else "\n⚠️ حسابت وصله ولی تیم فعالی پیدا نشد.")
            send(chat_id, "✅ حسابت وصل شد!" + extra +
                 "\nحالا همه دکمه‌ها مستقیم و در لحظه روی حسابت انجام می‌شن.",
                 menu(True))
        else:
            send(chat_id, f"❌ ورود ناموفق بود (خطای {status}).\n{pretty(resp, 500)}\n\n"
                          "کد اشتباه یا منقضی شده؟ بنویس «دوباره» تا کد جدید بیاد، "
                          "یا /start بزن برای برگشت به منو.")
        return

    send(chat_id, "سلام مانی ⚽ مدیر تیم OSM در خدمته. چی کار کنیم؟",
         menu(is_connected(user_id)))


def need_connect(chat_id, user_id):
    send(chat_id, "🔗 اول حسابت رو وصل کن تا مستقیم و در لحظه انجام بشه.",
         menu(False))


def handle_callback(cb):
    tg("answerCallbackQuery", callback_query_id=cb["id"])
    chat_id = cb["message"]["chat"]["id"]
    user_id = cb["from"]["id"]
    data = cb.get("data", "")

    if data == "connect":
        state[user_id] = ("email", None)
        send(chat_id, "📧 ایمیل حسابی که باهاش OSM بازی می‌کنی رو بفرست:")
        return

    if not is_connected(user_id):
        need_connect(chat_id, user_id)
        return

    send(chat_id, "⏳ دارم مستقیم از سرور بازی می‌گیرم...")
    osm, league, team = get_osm(user_id)
    if osm is None:
        need_connect(chat_id, user_id)
        return
    if isinstance(osm, tuple):
        send(chat_id, f"❌ سرور بازی خطای {osm[1]} داد؛ شاید لازم باشد دوباره وصل شوی.",
             menu(True))
        return
    if not league:
        send(chat_id, "⚠️ حسابت وصله ولی تیم فعالی پیدا نشد؛ اول توی بازی یه تیم بگیر.",
             menu(True))
        return

    if data == "report":
        status, resp = osm.accounts()
        title = "📊 گزارش حساب و تیم"
    elif data == "players":
        status, resp = osm.players(league, team)
        title = "👥 بازیکنان تیم"
    elif data == "finances":
        status, resp = osm.finances(league, team)
        title = "💰 امور مالی"
    elif data == "notifs":
        status, resp = osm.event_notifications(league)
        title = "🔔 اعلان‌های لیگ"
    elif data == "transfers":
        status, resp = osm.transfers(league)
        title = "🔁 نقل‌وانتقالات لیگ"
    elif data == "tactics":
        status, resp = osm.tactics(league, team)
        title = "🎯 تاکتیک فعلی"
    elif data == "autofill":
        status, resp = osm.autofill_lineup(league, team)
        title = "⚽ چیدن خودکار ترکیب"
        if status == 200:
            send(chat_id, "✅ ترکیب به‌صورت خودکار چیده شد.", menu(True))
            return
    else:
        return

    if status == 200:
        send(chat_id, f"{title} ✅\n{pretty(resp)}", menu(True))
    else:
        send(chat_id, f"{title}: سرور بازی خطای {status} داد.\n{pretty(resp, 600)}",
             menu(True))


def main():
    offset = 0
    if OFFSET_FILE.exists():
        try:
            offset = int(OFFSET_FILE.read_text().strip() or 0)
        except Exception:
            offset = 0
    print("OSM Bot is running...", flush=True)
    while True:
        data = tg("getUpdates", offset=offset, timeout=50,
                  allowed_updates=["message", "callback_query"])
        if not data.get("ok"):
            time.sleep(3)
            continue
        for upd in data.get("result", []):
            offset = upd["update_id"] + 1
            OFFSET_FILE.write_text(str(offset))

            def run(fn, arg):
                try:
                    fn(arg)
                except Exception:
                    traceback.print_exc()
            if "message" in upd:
                _pool.submit(run, handle_message, upd["message"])
            elif "callback_query" in upd:
                _pool.submit(run, handle_callback, upd["callback_query"])


if __name__ == "__main__":
    main()
