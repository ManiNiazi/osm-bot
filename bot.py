#!/usr/bin/env python3
"""OSM Manager bot — personal Telegram bot for Mani's Online Soccer Manager team.
Phase 1: team report, training requests, specialists requests.
Actions that need the OSM website are queued to actions.jsonl for Cooper to execute
in the browser and confirm back. Credit: Mani. N
"""
import json, os, threading, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

os.environ["NO_PROXY"] = "localhost,127.0.0.1"
os.environ["no_proxy"] = "localhost,127.0.0.1"

TOKEN = os.environ["BOT_TOKEN"]
ADMIN_ID = 8165561855
BASE = Path(__file__).parent
STATE_FILE = BASE / "team_state.json"
ACTIONS_FILE = BASE / "actions.jsonl"
API = f"https://api.telegram.org/bot{TOKEN}"

try:
    import httpx
    _client = httpx.Client(timeout=httpx.Timeout(70.0, connect=10.0),
                           limits=httpx.Limits(max_keepalive_connections=10))
except Exception:
    _client = None

_pool = ThreadPoolExecutor(max_workers=8)
_offset = 0


def api(method, **params):
    try:
        if _client is not None:
            r = _client.post(f"{API}/{method}", json=params)
            data = r.json()
        else:
            import subprocess
            r = subprocess.run(["curl", "-s", "-m", "70", "-X", "POST", f"{API}/{method}",
                                "-H", "Content-Type: application/json",
                                "-d", json.dumps(params)], capture_output=True, text=True)
            data = json.loads(r.stdout or "{}")
        if not data.get("ok"):
            print(f"api {method} failed: {data}", flush=True)
        return data
    except Exception as e:
        print(f"api {method} error: {e}", flush=True)
        return {}


def send(chat_id, text, markup=None):
    params = {"chat_id": chat_id, "text": text}
    if markup:
        params["reply_markup"] = markup
    api("sendMessage", **params)


ACCOUNTS_FILE = BASE / "accounts.json"
waiting_email = set()
waiting_code = {}
waiting_password = {}


def load_accounts():
    if ACCOUNTS_FILE.exists():
        return json.loads(ACCOUNTS_FILE.read_text())
    return {}


def save_account(user_id, email):
    accounts = load_accounts()
    accounts[str(user_id)] = {"email": email, "connected": False,
                              "at": datetime.now().isoformat(timespec="seconds")}
    ACCOUNTS_FILE.write_text(json.dumps(accounts, ensure_ascii=False, indent=2))


def menu():
    return {"inline_keyboard": [
        [{"text": "📊 گزارش تیم", "callback_data": "report"}],
        [{"text": "🏋️ تمرین بازیکنان", "callback_data": "training"},
         {"text": "🧑‍⚕️ متخصص‌ها", "callback_data": "specialists"}],
        [{"text": "🔄 به‌روزرسانی وضعیت", "callback_data": "refresh"},
         {"text": "🔗 اتصال حساب OSM", "callback_data": "connect"}],
    ]}


def load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"team": "پیکان (لیگ ایران)", "phase": "پیش‌فصل", "budget": "2.5M",
            "team_value": "35.4M", "next_match": "آبی‌پوشان (حدود ۳ روز دیگر)",
            "note": "ترکیب ناقص است: مهاجم نوک و نیمکت خالی‌اند.",
            "updated": "2026-12-30"}


def report_text():
    s = load_state()
    return (f"⚽ گزارش تیم {s['team']}\n\n"
            f"📅 وضعیت: {s['phase']}\n"
            f"💰 بودجه: {s['budget']} | ارزش تیم: {s['team_value']}\n"
            f"🏟 بازی بعدی: {s['next_match']}\n"
            f"⚠️ {s['note']}\n\n"
            f"🕐 آخرین به‌روزرسانی: {s['updated']}")


def queue_action(action, user_id):
    with open(ACTIONS_FILE, "a") as f:
        f.write(json.dumps({"action": action, "user_id": user_id,
                            "at": datetime.now().isoformat(timespec="seconds"),
                            "status": "pending"}, ensure_ascii=False) + "\n")


def handle_message(msg):
    chat_id = msg["chat"]["id"]
    user_id = msg["from"]["id"]
    text = msg.get("text", "")
    if user_id in waiting_password:
        if waiting_password[user_id] is None:
            waiting_password[user_id] = text.strip()
            send(chat_id, "🔒 حالا رمز حسابت رو بفرست:")
            return
        username = waiting_password.pop(user_id)
        send(chat_id, "⏳ دارم وارد حسابت می‌شم...")
        from osm_api import OsmApi
        osm = OsmApi()
        status, _ = osm.login_with_password(username, text.strip())
        if status == 200 and osm.access_token:
            accounts = load_accounts()
            accounts[str(user_id)] = {"email": username, "connected": True,
                                      "access_token": osm.access_token,
                                      "refresh_token": osm.refresh_token}
            ACCOUNTS_FILE.write_text(json.dumps(accounts, ensure_ascii=False, indent=2))
            send(chat_id, "✅ با رمز وارد شدم و حسابت وصل شد! حالا دکمه‌ها مستقیم و در لحظه انجام می‌شن.", menu())
        else:
            send(chat_id, f"❌ ورود با رمز ناموفق بود (خطای {status}). نام کاربری و رمز رو چک کن و دوباره از دکمه اتصال تلاش کن.", menu())
        return
    if user_id in waiting_email and "@" in text:
        waiting_email.discard(user_id)
        email = text.strip()
        save_account(user_id, email)
        send(chat_id, "⏳ دارم کد ورود رو به ایمیلت می‌فرستم...")
        from osm_api import OsmApi
        status, _ = OsmApi().request_code(email)
        if status == 200:
            waiting_code[user_id] = email
            send(chat_id, "📧 کد ورود به ایمیلت رفت (ممکنه چند دقیقه طول بکشه یا بره اسپم). کد رو همین‌جا بفرست؛ اگه نیومد بنویس: دوباره")
        else:
            send(chat_id, f"❌ ارسال کد ناموفق بود (خطای {status}). ایمیل رو چک کن و دوباره تلاش کن.", menu())
        return
    if user_id in waiting_code and text.strip() == "دوباره":
        from osm_api import OsmApi
        status, _ = OsmApi().request_code(waiting_code[user_id])
        send(chat_id, "📧 کد دوباره فرستاده شد؛ اسپم رو هم چک کن و کد رو بفرست:" if status == 200 else f"❌ ارسال دوباره ناموفق بود (خطای {status})")
        return
    if user_id in waiting_code:
        email = waiting_code.pop(user_id)
        from osm_api import OsmApi
        osm = OsmApi()
        status, _ = osm.login_with_code(email, text.strip())
        if status == 200 and osm.access_token:
            accounts = load_accounts()
            accounts[str(user_id)] = {"email": email, "connected": True,
                                      "access_token": osm.access_token,
                                      "refresh_token": osm.refresh_token}
            ACCOUNTS_FILE.write_text(json.dumps(accounts, ensure_ascii=False, indent=2))
            send(chat_id, "✅ حسابت وصل شد! حالا دکمه‌ها مستقیم و در لحظه روی حسابت انجام می‌شن.", menu())
        else:
            send(chat_id, f"❌ ورود ناموفق بود (خطای {status}). دوباره از دکمه اتصال تلاش کن.", menu())
        return
    if text.strip().lower() in ("/creator", "/credit"):
        send(chat_id, "🤖 این ربات و کدهای آن توسط Mani. N نوشته شده است.")
        return
    send(chat_id, "سلام مانی ⚽ مدیر تیم OSM در خدمته. چی کار کنیم؟", menu())


def handle_callback(cb):
    api("answerCallbackQuery", callback_query_id=cb["id"])
    chat_id = cb["message"]["chat"]["id"]
    user_id = cb["from"]["id"]
    data = cb.get("data", "")
    if data == "connect":
        send(chat_id, "🔗 چطور وصل بشم؟", {"inline_keyboard": [
            [{"text": "🔑 نام کاربری و رمز", "callback_data": "connect_password"}],
            [{"text": "📧 کد یکبارمصرف ایمیل", "callback_data": "connect_code"}],
        ]})
        return
    if data == "connect_password":
        waiting_password[user_id] = None
        send(chat_id, "🔑 نام کاربری یا ایمیل حسابت رو بفرست:")
        return
    if data == "connect_code":
        waiting_email.add(user_id)
        send(chat_id, "📧 ایمیل حسابی که باهاش OSM بازی می‌کنی رو بفرست:")
        return
    if data == "report":
        accounts = load_accounts()
        acc = accounts.get(str(user_id), {})
        if acc.get("connected"):
            send(chat_id, "⏳ دارم وضعیت تیمت رو زنده از سرور بازی می‌گیرم...")
            from osm_api import OsmApi
            status, data_resp = OsmApi(acc.get("access_token")).accounts()
            if status == 200:
                send(chat_id, f"⚽ حساب وصل است ✅\n{json.dumps(data_resp, ensure_ascii=False)[:3000]}", menu())
            else:
                send(chat_id, f"❌ گرفتن وضعیت ناموفق بود (خطای {status})؛ شاید لازم باشد دوباره وصل شوی.", menu())
        else:
            send(chat_id, report_text() + "\n\n🔗 برای گزارش زنده، اول حسابت رو وصل کن.", menu())
    elif data in ("training", "specialists", "refresh"):
        accounts = load_accounts()
        acc = accounts.get(str(user_id), {})
        if not acc.get("connected"):
            send(chat_id, "🔗 اول حسابت رو وصل کن تا مستقیم و در لحظه انجام بشه.", menu())
            return
        send(chat_id, "⏳ دارم مستقیم از سرور بازی انجامش می‌دم...")
        from osm_api import OsmApi
        osm = OsmApi(acc.get("access_token"))
        if data == "training":
            status, resp = osm.training_status()
            title = "🏋️ وضعیت تمرین"
        elif data == "specialists":
            status, resp = osm.specialists()
            title = "🧑‍⚕️ متخصص‌ها"
        else:
            status, resp = osm.event_notifications()
            title = "🔄 آخرین وضعیت و اعلان‌ها"
        if status == 200:
            send(chat_id, f"{title} ✅\n{json.dumps(resp, ensure_ascii=False)[:3000] if not isinstance(resp, str) else resp[:3000]}", menu())
        else:
            send(chat_id, f"{title}: سرور بازی خطای {status} داد.\n{str(resp)[:500]}", menu())


def main():
    global _offset
    print("OSM Bot is running...", flush=True)
    while True:
        data = api("getUpdates", offset=_offset, timeout=50,
                   allowed_updates=["message", "callback_query"])
        for upd in data.get("result", []):
            _offset = upd["update_id"] + 1
            print("update:", list(upd.keys()), flush=True)
            def run(fn, arg):
                try:
                    fn(arg)
                except Exception as e:
                    import traceback; traceback.print_exc()
            if "message" in upd:
                _pool.submit(run, handle_message, upd["message"])
            elif "callback_query" in upd:
                _pool.submit(run, handle_callback, upd["callback_query"])
        if not data.get("ok"):
            time.sleep(3)


if __name__ == "__main__":
    main()
