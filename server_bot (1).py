# -*- coding: utf-8 -*-
"""
STARS BOT - aiogram 3 + SQLite
To'lov: qo'lda (chek -> admin tasdiqlaydi). Yetkazish: qo'lda ("Bajarildi" tugmasi).

Colab:
    !pip install -q aiogram
    (BOT_TOKEN va ADMIN_IDS ni pastda yozing)
    !python bot.py
"""
import aiohttp
import asyncio
import html
import logging
import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone

from aiogram import BaseMiddleware, Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (CallbackQuery, FSInputFile, InlineKeyboardButton,
                           InlineKeyboardMarkup, Message, WebAppInfo)

# ===================== SOZLAMALAR =====================
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()]
DB_PATH = os.getenv("DB_PATH", "bot.db")
# ======================================================

logging.basicConfig(level=logging.INFO)
TZ = timezone(timedelta(hours=5))  # Toshkent vaqti
BOT_USERNAME = ""
WEBAPP_URL = os.getenv("WEBAPP_URL", "")
SMM_API_URL = os.getenv("SMM_API_URL", "").strip()   # masalan https://panel.uz/api/v2
SMM_API_KEY = os.getenv("SMM_API_KEY", "").strip()
CORE_API_URL = os.getenv("CORE_API_URL", "https://coresmm.uz/api/v1").rstrip("/")
CORE_API_KEY = os.getenv("CORE_API_KEY", "").strip()   # Core Stars hamkorlik API (raqamlar)
CORE_MARKUP = float(os.getenv("CORE_MARKUP", "25"))     # foyda foizi
CORE_SERVER = os.getenv("CORE_SERVER", "1")

DEFAULT_SETTINGS = {
    "card_number": "0000 0000 0000 0000",
    "card_owner": "Karta egasi",
    "channel": "",
    "group": "",
    "chat": "",
    "support": "@admin",
    "ref_percent": "5",
    "min_topup": "5000",
    "force_channels": "",
}
SETTING_LABELS = {
    "card_number": "💳 Karta raqam",
    "card_owner": "👤 Karta egasi",
    "channel": "📢 Rasmiy kanal",
    "group": "🛒 Savdo guruhi",
    "chat": "💬 Ommaviy chat",
    "support": "🆘 Support",
    "ref_percent": "🔗 Referal foizi (%)",
    "min_topup": "💵 Minimal to'ldirish (so'm)",
    "force_channels": "📋 Majburiy kanallar",
}

# kategoriya: (nomi, foydalanuvchidan so'raladigan narsa yoki None)
CATS = {
    "stars": ("⭐ Stars olish", "Stars oluvchi @username ni yuboring:"),
    "premium": ("💎 Premium olish", "Premium oluvchi @username ni yuboring:"),
    "gift": ("🎁 Gift olish", "Gift oluvchi @username ni yuboring:"),
    "number": ("📱 Raqam olish", None),
    "chstars": ("📢 Kanal postiga Stars", "Post havolasini yuboring:"),
    "smm": ("🚀 Nakrutka", "Havolani yuboring:"),
}

# Namuna narxlar - admin paneldan o'zgartirasiz
SEED = [
    ("stars", "50 ⭐", 11000), ("stars", "100 ⭐", 22000),
    ("stars", "250 ⭐", 55000), ("stars", "500 ⭐", 110000),
    ("stars", "1000 ⭐", 220000),
    # Premium: TopSMM xizmatlari (sovg'a, avtomatik). Narxlar vaqtinchalik:
    # 1 ₽ = 150 so'm deb hisoblab +15% foyda. Haqiqiy kursga qarab o'zgartiring!
    ("premium", "3 oy", 239000, 1442, 1),
    ("premium", "6 oy", 313000, 1443, 1),
    ("premium", "12 oy", 571000, 1444, 1),
    # Gift: TopSMM xizmatlari (avtomatik). Narx: 1 ₽ = 150 so'm, +25%.
    ("gift", "💝 Lentali yurak", 4000, 1945, 1),
    ("gift", "🧸 Ayiqcha", 4000, 1946, 1),
    ("gift", "🎁 Sovg'a", 6500, 1947, 1),
    ("gift", "🌹 Atirgul", 6500, 1948, 1),
    ("gift", "🎂 Tort", 12500, 1949, 1),
    ("gift", "💐 Guldasta", 12500, 1950, 1),
    ("gift", "🚀 Raketa", 13000, 1951, 1),
    ("gift", "🏆 Kubok", 13000, 1952, 1),
    ("gift", "💍 Uzuk", 25000, 1953, 1),
    ("gift", "💎 Olmos", 25000, 1954, 1),
    ("number", "🇺🇿 O'zbekiston", 15000), ("number", "🇷🇺 Rossiya", 20000),
    ("number", "🇺🇸 AQSh", 25000),
    ("chstars", "10 ⭐", 2000), ("chstars", "50 ⭐", 10000),
    ("chstars", "100 ⭐", 20000),
    ("smm", "👁 1000 ko'rish", 5000), ("smm", "👍 1000 layk", 8000),
    ("smm", "👥 1000 obunachi", 30000),
]

# ===================== BAZA =====================
db = sqlite3.connect(DB_PATH, check_same_thread=False)
db.row_factory = sqlite3.Row


def fetch(sql, args=()):
    return db.execute(sql, args).fetchall()


def one(sql, args=()):
    return db.execute(sql, args).fetchone()


def run(sql, args=()):
    cur = db.execute(sql, args)
    db.commit()
    return cur


def S(key):
    r = one("SELECT value FROM settings WHERE key=?", (key,))
    return r["value"] if r else ""


def set_S(key, val):
    run("INSERT INTO settings VALUES(?,?) ON CONFLICT(key) "
        "DO UPDATE SET value=excluded.value", (key, val))


def init_db():
    db.executescript("""
    CREATE TABLE IF NOT EXISTS users(
        id INTEGER PRIMARY KEY, username TEXT, full_name TEXT,
        balance INTEGER DEFAULT 0, spent INTEGER DEFAULT 0,
        banned INTEGER DEFAULT 0, referrer INTEGER,
        ref_count INTEGER DEFAULT 0, joined TEXT);
    CREATE TABLE IF NOT EXISTS payments(
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
        amount INTEGER, file_id TEXT, status TEXT DEFAULT 'pending',
        created TEXT);
    CREATE TABLE IF NOT EXISTS orders(
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, cat TEXT,
        product TEXT, target TEXT, price INTEGER,
        status TEXT DEFAULT 'pending', created TEXT);
    CREATE TABLE IF NOT EXISTS products(
        id INTEGER PRIMARY KEY AUTOINCREMENT, cat TEXT, name TEXT,
        price INTEGER, active INTEGER DEFAULT 1);
    CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
    """)
    for sql in ("ALTER TABLE products ADD COLUMN smm_service INTEGER DEFAULT 0",
                "ALTER TABLE products ADD COLUMN smm_qty INTEGER DEFAULT 0",
                "ALTER TABLE orders ADD COLUMN smm_order TEXT",
                "ALTER TABLE orders ADD COLUMN smm_note TEXT"):
        try:
            db.execute(sql)
        except sqlite3.OperationalError:
            pass  # ustun allaqachon bor
    for k, v in DEFAULT_SETTINGS.items():
        db.execute("INSERT OR IGNORE INTO settings VALUES(?,?)", (k, v))
    if not db.execute("SELECT 1 FROM products").fetchone():
        db.executemany(
            "INSERT INTO products(cat,name,price,smm_service,smm_qty) "
            "VALUES(?,?,?,?,?)", [(t + (0, 0))[:5] for t in SEED])
    db.commit()


# ===================== YORDAMCHILAR =====================
def now():
    return datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S")


def today():
    return datetime.now(TZ).strftime("%Y-%m-%d")


def money(n):
    return f"{int(n):,}".replace(",", " ") + " so'm"


def esc(s):
    return html.escape(str(s or ""))


def btn_style(text, style=None):
    """Tugma rangi: primary=ko'k, success=yashil, danger=qizil."""
    if style:
        return style
    if text.startswith(("❌", "🗑", "🚫")):
        return "danger"
    if text.startswith("✅"):
        return "success"
    return "primary"


def kb(rows):
    out = []
    for row in rows:
        line = []
        for it in row:
            t, d = it[0], it[1]
            st = btn_style(t, it[2] if len(it) > 2 else None)
            if d.startswith("webapp:"):
                name = d.split(":", 1)[1]
                if WEBAPP_URL:
                    line.append(InlineKeyboardButton(
                        text=t, style=st,
                        web_app=WebAppInfo(url=WEBAPP_URL + "/?tab=" + name)))
                else:
                    back = "shop" if name == "shop" else "cat:" + name
                    line.append(InlineKeyboardButton(
                        text=t, callback_data=back, style=st))
                continue
            line.append(InlineKeyboardButton(
                text=t, callback_data=d, style=st))
        out.append(line)
    return InlineKeyboardMarkup(inline_keyboard=out)


BACK_MENU = kb([[("🏠 Asosiy menyu", "menu")]])
CANCEL_KB = kb([[("❌ Bekor qilish", "cancel")]])


def main_kb():
    return kb([
        [("🛒 Do'kon — barcha xizmatlar bir joyda", "webapp:shop", "success")],
        [("📱 Raqam olish", "cat:number"), ("⭐ Stars olish", "cat:stars")],
        [("💎 Premium olish", "cat:premium"), ("🎁 Gift olish", "cat:gift")],
        [("📢 Kanal postiga Stars", "cat:chstars")],
        [("👤 Profil", "profile"), ("🚀 Nakrutka", "webapp:smm", "success")],
        [("🏆 Top", "top"), ("🆘 Qo'llab-quvvatlash", "support")],
        [("💳 Hisobni to'ldirish", "topup")],
        [("🔗 Hamkorlik", "ref")],
    ])


def admin_kb():
    return kb([
        [("📊 Statistika", "a:stats")],
        [("💳 To'lovlar", "a:pays"), ("📦 Buyurtmalar", "a:orders")],
        [("👤 Foydalanuvchi", "a:user"), ("📢 E'lon yuborish", "a:bc")],
        [("💰 Narxlar", "a:prices"), ("⚙️ Sozlamalar", "a:settings")],
        [("💾 Backup", "a:backup"), ("🏠 Asosiy menyu", "menu")],
    ])


def welcome(user):
    return (f"Assalomu alaykum, <b>{esc(user.first_name)}</b>! 👋\n\n"
            "⭐ Telegram Stars\n💎 Telegram Premium\n🎁 Telegram Gift\n"
            "📱 Virtual raqamlar\n📢 Kanal postiga Stars\n🚀 Nakrutka\n\n"
            "⚡ Tezkor • 🛡 Ishonchli • 💯 Qulay\n\n"
            "Quyidagi menyudan keraklisini tanlang 👇")


async def send(event, text, markup=None):
    if isinstance(event, CallbackQuery):
        await event.message.answer(text, reply_markup=markup)
        await event.answer()
    else:
        await event.answer(text, reply_markup=markup)


async def show(cb: CallbackQuery, text, markup=None):
    try:
        await cb.message.edit_text(text, reply_markup=markup)
    except TelegramBadRequest as e:
        if "not modified" not in str(e):
            await cb.message.answer(text, reply_markup=markup)
    await cb.answer()


async def notify_admins(bot, text, markup=None):
    for a in ADMIN_IDS:
        try:
            await bot.send_message(a, text, reply_markup=markup)
        except Exception as e:
            logging.warning("admin xabar: %s", e)


def order_text(o):
    u = one("SELECT * FROM users WHERE id=?", (o["user_id"],))
    st = {"pending": "⏳ Kutilmoqda", "done": "✅ Bajarildi",
          "cancel": "❌ Bekor qilindi"}[o["status"]]
    return (f"📦 <b>Buyurtma #{o['id']}</b>  {st}\n"
            f"👤 {esc(u['full_name'])} (<code>{u['id']}</code>)\n"
            f"🛍 {esc(CATS[o['cat']][0])}: {esc(o['product'])}\n"
            f"🎯 {esc(o['target'])}\n💵 {money(o['price'])}\n🕒 {o['created']}"
            + (f"\n🔗 Panel: <code>{esc(o['smm_order'])}</code>"
               if o["smm_order"] else "")
            + (f"\n⚠️ {esc(o['smm_note'])}"
               if (o["smm_note"] or "").startswith("XATO") else ""))


def order_kb(oid):
    return kb([[("✅ Bajarildi", f"o_ok:{oid}"),
                ("❌ Bekor (pul qaytadi)", f"o_no:{oid}")]])


# ===================== SMM PANEL (nakrutka API) =====================
_tasks = set()


def spawn(coro):
    t = asyncio.create_task(coro)
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)


def smm_on():
    return bool(SMM_API_URL and SMM_API_KEY)


async def smm_call(action, **params):
    """Standart SMM API v2: POST, key + action. Xato ham HTTP 200 bilan keladi."""
    if not smm_on():
        return {"error": "SMM API sozlanmagan"}
    data = {"key": SMM_API_KEY, "action": action}
    data.update({k: str(v) for k, v in params.items()})
    try:
        async with aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=30)) as ses:
            # redirect o'chiq: kalit POST ichida, boshqa hostga ketmasin
            async with ses.post(SMM_API_URL, data=data,
                                allow_redirects=False) as r:
                return await r.json(content_type=None)
    except Exception as e:
        return {"error": f"ulanish xatosi: {type(e).__name__}", "unsure": True}


async def smm_dispatch(bot, oid, p):
    """Buyurtmani panelga bir marta yuboradi. QAYTA URINMAYDI (ikki marta
    pul yechilmasligi uchun). Xato bo'lsa admin qo'lda hal qiladi."""
    if not smm_on():
        return
    if not p["smm_service"] or not p["smm_qty"]:
        return  # bu mahsulot panelga ulanmagan - qo'lda
    o = one("SELECT * FROM orders WHERE id=?", (oid,))
    r = await smm_call("add", service=p["smm_service"], link=o["target"],
                       quantity=p["smm_qty"])
    if isinstance(r, dict) and r.get("order"):
        run("UPDATE orders SET smm_order=?, smm_note='yuborildi' WHERE id=?",
            (str(r["order"]), oid))
        return
    err = r.get("error") if isinstance(r, dict) else str(r)
    unsure = isinstance(r, dict) and r.get("unsure")
    run("UPDATE orders SET smm_note=? WHERE id=?",
        (("XATO: " + str(err))[:200], oid))
    warn = (" Buyurtma panelga tushgan bo'lishi mumkin, panelni tekshiring!"
            if unsure else "")
    await notify_admins(
        bot, f"⚠️ Buyurtma #{oid} panelga yuborilmadi: "
             f"<code>{esc(err)}</code>.{warn}\nQo'lda hal qiling.")


def cancel_refund(oid):
    if run("UPDATE orders SET status='cancel' WHERE id=? AND "
           "status='pending'", (oid,)).rowcount == 0:
        return None
    o = one("SELECT * FROM orders WHERE id=?", (oid,))
    run("UPDATE users SET balance=balance+?, spent=MAX(spent-?,0) "
        "WHERE id=?", (o["price"], o["price"], o["user_id"]))
    return o


async def smm_poller(bot):
    """Har daqiqada panel buyurtmalari holatini tekshiradi."""
    while True:
        await asyncio.sleep(60)
        try:
            rows = fetch("SELECT * FROM orders WHERE status='pending' "
                         "AND smm_order IS NOT NULL")
            for o in rows:
                r = await smm_call("status", order=o["smm_order"])
                if not isinstance(r, dict) or r.get("error"):
                    continue
                st = str(r.get("status", "")).lower()
                oid = o["id"]
                if st == "completed":
                    if run("UPDATE orders SET status='done' WHERE id=? AND "
                           "status='pending'", (oid,)).rowcount:
                        try:
                            await bot.send_message(
                                o["user_id"],
                                f"✅ Buyurtma <b>#{oid}</b> bajarildi!\n"
                                f"🛍 {esc(o['product'])}\nRahmat! 🙌")
                        except Exception:
                            pass
                elif st in ("canceled", "cancelled", "refunded", "fail",
                            "failed"):
                    if cancel_refund(oid):
                        try:
                            await bot.send_message(
                                o["user_id"],
                                f"❌ Buyurtma <b>#{oid}</b> bajarilmadi.\n"
                                f"💰 {money(o['price'])} balansingizga "
                                "qaytarildi.")
                        except Exception:
                            pass
                elif st == "partial" and o["smm_note"] != "partial":
                    run("UPDATE orders SET smm_note='partial' WHERE id=?",
                        (oid,))
                    await notify_admins(
                        bot, f"⚠️ Buyurtma #{oid} panelda <b>qisman</b> "
                             "bajarildi. Qaror qiling:",
                        order_kb(oid))
                await asyncio.sleep(0.5)
        except Exception as e:
            logging.warning("smm_poller: %s", e)


# ===================== CORE (virtual raqamlar) =====================
def core_on():
    return bool(CORE_API_KEY)


async def core_call(method, path, params=None, body=None):
    """(status, data) qaytaradi. status 0 = ulanish xatosi (natija noma'lum)."""
    try:
        async with aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=30)) as ses:
            async with ses.request(
                    method, CORE_API_URL + path, params=params, json=body,
                    headers={"X-Api-Key": CORE_API_KEY},
                    allow_redirects=False) as r:
                try:
                    data = await r.json(content_type=None)
                except Exception:
                    data = {"raw": (await r.text())[:300]}
                return r.status, data
    except Exception as e:
        return 0, {"error": f"ulanish xatosi: {type(e).__name__}"}


def _first(d, keys, default=None):
    if isinstance(d, dict):
        for k in keys:
            if d.get(k) not in (None, ""):
                return d[k]
    return default


def _unwrap(data):
    if isinstance(data, dict) and isinstance(data.get("data"), dict):
        return data["data"]
    return data


def _as_list(data):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in ("countries", "data", "items", "result", "results"):
            v = data.get(k)
            if isinstance(v, list):
                return v
            if isinstance(v, dict):
                return _as_list(v)
        vals = list(data.values())
        if vals and all(isinstance(v, dict) for v in vals):
            return [dict(v, _key=k) for k, v in data.items()]
    return []


def core_sell(cost):
    return int(round(cost * (1 + CORE_MARKUP / 100) / 100.0)) * 100


_core_cache = {"t": 0, "items": []}


async def core_countries():
    if _core_cache["items"] and time.time() - _core_cache["t"] < 60:
        return _core_cache["items"]
    st, data = await core_call("GET", "/countries",
                               params={"server": CORE_SERVER})
    items = []
    if st == 200:
        for c in _as_list(data):
            key = _first(c, ("code", "id", "country_id", "country_code",
                             "iso", "_key", "country"))
            name = _first(c, ("name", "title", "country_name", "country"), key)
            try:
                cost = float(_first(c, ("price", "cost", "amount")))
            except (TypeError, ValueError):
                continue
            stock = _first(c, ("count", "available", "stock", "quantity",
                               "qty"))
            try:
                n = int(stock) if stock is not None else 1
            except (TypeError, ValueError):
                n = 1
            if key is None or n <= 0 or len(f"cy:{key}".encode()) > 60:
                continue
            items.append({"key": str(key), "name": str(name), "cost": cost,
                          "sell": core_sell(cost), "stock": n})
        items.sort(key=lambda x: x["sell"])
        _core_cache.update(t=time.time(), items=items)
    return items


async def core_wait_code(bot, oid, uid, nid):
    """Kod kelguncha ~10 daqiqa, har 7 soniyada so'raydi."""
    for _ in range(90):
        await asyncio.sleep(7)
        st, data = await core_call("GET", f"/numbers/{nid}")
        d = _unwrap(data)
        if st != 200 or not isinstance(d, dict):
            continue
        code = _first(d, ("code", "sms", "otp", "sms_code"))
        if code:
            if run("UPDATE orders SET status='done', smm_note=? WHERE id=? "
                   "AND status='pending'", (f"kod: {code}", oid)).rowcount:
                try:
                    await bot.send_message(
                        uid, f"✅ Kod keldi: <code>{esc(code)}</code>\n"
                             f"Buyurtma #{oid}")
                except Exception:
                    pass
            return
        status = str(_first(d, ("status", "state"), "")).lower()
        if status in ("canceled", "cancelled", "expired", "failed",
                      "refunded"):
            if cancel_refund(oid):
                try:
                    await bot.send_message(
                        uid, f"❌ Buyurtma #{oid} bekor bo'ldi, pul balansingizga "
                             "qaytarildi.")
                except Exception:
                    pass
            return
    try:
        await bot.send_message(
            uid, f"⌛ Buyurtma #{oid}: kod hali kelmadi. Admin tekshiradi.")
    except Exception:
        pass
    o = one("SELECT * FROM orders WHERE id=?", (oid,))
    await notify_admins(bot, "⚠️ Raqam: 10 daqiqada kod kelmadi.\n"
                        + order_text(o), order_kb(oid))


async def send_payment(bot, chat_id, p):
    u = one("SELECT * FROM users WHERE id=?", (p["user_id"],))
    cap = (f"💳 <b>To'lov #{p['id']}</b>\n"
           f"👤 {esc(u['full_name'])} (<code>{u['id']}</code>)\n"
           f"💵 {money(p['amount'])}\n🕒 {p['created']}")
    markup = kb([[("✅ Tasdiqlash", f"pay_ok:{p['id']}"),
                  ("❌ Rad etish", f"pay_no:{p['id']}")]])
    try:
        await bot.send_photo(chat_id, p["file_id"], caption=cap,
                             reply_markup=markup)
    except Exception as e:
        logging.warning("to'lov xabar: %s", e)


def user_card(uid):
    u = one("SELECT * FROM users WHERE id=?", (uid,))
    if not u:
        return None, None
    n = one("SELECT COUNT(*) c FROM orders WHERE user_id=?", (uid,))["c"]
    uname = f"@{u['username']}" if u["username"] else "—"
    ban_txt = "ha" if u["banned"] else "yo'q"
    text = (f"👤 <b>{esc(u['full_name'])}</b> {esc(uname)}\n"
            f"🆔 <code>{uid}</code>\n💰 Balans: {money(u['balance'])}\n"
            f"💸 Xarajat: {money(u['spent'])}\n📦 Buyurtmalar: {n}\n"
            f"👥 Referallar: {u['ref_count']}\n🚫 Ban: {ban_txt}")
    ban_btn = "✅ Unban" if u["banned"] else "🚫 Ban"
    markup = kb([
        [("➕ Balans", f"a:bp:{uid}"), ("➖ Balans", f"a:bm:{uid}")],
        [(ban_btn, f"a:ban:{uid}")],
        [("⬅️ Admin panel", "a:menu")],
    ])
    return text, markup


# ===================== MIDDLEWARE =====================
sub_cache = {}


async def not_subscribed(bot, uid):
    chans = [c.strip() for c in S("force_channels").split(",") if c.strip()]
    if not chans or sub_cache.get(uid, 0) > time.time():
        return []
    missing = []
    for ch in chans:
        ch = ch if ch.startswith("@") else "@" + ch
        try:
            m = await bot.get_chat_member(ch, uid)
            if m.status in ("left", "kicked"):
                missing.append(ch)
        except Exception:
            pass  # bot kanalda admin emas - o'tkazib yuboramiz
    if not missing:
        sub_cache[uid] = time.time() + 120
    return missing


def join_kb(missing):
    rows = [[InlineKeyboardButton(
        text=f"➕ {ch}", url=f"https://t.me/{ch.lstrip('@')}")]
        for ch in missing]
    rows.append([InlineKeyboardButton(text="✅ Tekshirish",
                                      callback_data="checksub")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


class Guard(BaseMiddleware):
    async def __call__(self, handler, event, data):
        u = event.from_user
        if not u:
            return await handler(event, data)
        row = one("SELECT * FROM users WHERE id=?", (u.id,))
        if row is None:
            run("INSERT INTO users(id,username,full_name,joined) "
                "VALUES(?,?,?,?)", (u.id, u.username, u.full_name, now()))
            row = one("SELECT * FROM users WHERE id=?", (u.id,))
            if (isinstance(event, Message) and event.text
                    and event.text.startswith("/start ref_")):
                try:
                    rid = int(event.text.split("ref_", 1)[1].strip())
                except ValueError:
                    rid = 0
                if rid and rid != u.id and one(
                        "SELECT 1 FROM users WHERE id=?", (rid,)):
                    run("UPDATE users SET referrer=? WHERE id=?", (rid, u.id))
                    run("UPDATE users SET ref_count=ref_count+1 WHERE id=?",
                        (rid,))
                    try:
                        await data["bot"].send_message(
                            rid, "🎉 Sizning havolangiz orqali yangi "
                                 "foydalanuvchi qo'shildi!")
                    except Exception:
                        pass
        elif row["username"] != u.username or row["full_name"] != u.full_name:
            run("UPDATE users SET username=?, full_name=? WHERE id=?",
                (u.username, u.full_name, u.id))

        if u.id in ADMIN_IDS:
            return await handler(event, data)

        if row["banned"]:
            if isinstance(event, CallbackQuery):
                await event.answer("🚫 Siz bloklangansiz.", show_alert=True)
            else:
                await event.answer("🚫 Siz bloklangansiz.")
            return

        is_check = isinstance(event, CallbackQuery) and event.data == "checksub"
        if not is_check:
            missing = await not_subscribed(data["bot"], u.id)
            if missing:
                text = "❗ Botdan foydalanish uchun kanallarga obuna bo'ling:"
                if isinstance(event, CallbackQuery):
                    await event.message.answer(text, reply_markup=join_kb(missing))
                    await event.answer()
                else:
                    await event.answer(text, reply_markup=join_kb(missing))
                return
        return await handler(event, data)


# ===================== HOLATLAR =====================
class Buy(StatesGroup):
    target = State()
    confirm = State()


class TopUp(StatesGroup):
    amount = State()
    receipt = State()


class AdminS(StatesGroup):
    bc = State()
    bc_confirm = State()
    setting = State()
    price = State()
    padd = State()
    lookup = State()
    balance = State()
    smm = State()


common = Router()
admin = Router()
user = Router()
admin.message.filter(F.from_user.id.in_(ADMIN_IDS))
admin.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))


# ===================== UMUMIY =====================
@common.message(CommandStart())
async def cmd_start(m: Message, state: FSMContext):
    await state.clear()
    await m.answer(welcome(m.from_user), reply_markup=main_kb())


@common.message(Command("cancel"))
async def cmd_cancel(m: Message, state: FSMContext):
    await state.clear()
    await m.answer("Bekor qilindi.", reply_markup=BACK_MENU)


@common.message(Command("admin"))
async def cmd_admin(m: Message, state: FSMContext):
    if m.from_user.id not in ADMIN_IDS:
        return
    await state.clear()
    await m.answer("🛠 <b>ADMIN PANEL</b>", reply_markup=admin_kb())


# ===================== FOYDALANUVCHI =====================
@user.callback_query(F.data == "checksub")
async def checksub(cb: CallbackQuery):
    missing = await not_subscribed(cb.bot, cb.from_user.id)
    if missing:
        return await cb.answer("Hali obuna bo'lmadingiz!", show_alert=True)
    await show(cb, welcome(cb.from_user), main_kb())


@user.callback_query(F.data.in_({"menu", "cancel"}))
async def menu(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await show(cb, welcome(cb.from_user), main_kb())


@user.callback_query(F.data == "shop")
async def shop(cb: CallbackQuery):
    rows = [[(CATS[c][0], f"cat:{c}")] for c in CATS]
    rows.append([("⬅️ Orqaga", "menu")])
    await show(cb, "🛒 <b>Do'kon</b>\n\nXizmatni tanlang:", kb(rows))


@user.callback_query(F.data.startswith("cat:"))
async def cat(cb: CallbackQuery):
    c = cb.data.split(":")[1]
    if c == "number" and core_on():
        items = await core_countries()
        if not items:
            return await cb.answer("Hozircha raqam yo'q", show_alert=True)
        rows = [[(f"{it['name']} — {money(it['sell'])}", f"cn:{it['key']}")]
                for it in items[:40]]
        rows.append([("⬅️ Orqaga", "shop")])
        return await show(cb, "📱 <b>Raqam olish</b>\n\nDavlatni tanlang:",
                          kb(rows))
    items = fetch("SELECT * FROM products WHERE cat=? AND active=1 "
                  "ORDER BY price", (c,))
    if not items:
        return await cb.answer("Hozircha mahsulot yo'q", show_alert=True)
    rows = [[(f"{p['name']} — {money(p['price'])}", f"buy:{p['id']}")]
            for p in items]
    rows.append([("⬅️ Orqaga", "shop")])
    await show(cb, f"<b>{CATS[c][0]}</b>\n\nKeraklisini tanlang:", kb(rows))


@user.callback_query(F.data.startswith("buy:"))
async def buy(cb: CallbackQuery, state: FSMContext):
    p = one("SELECT * FROM products WHERE id=? AND active=1",
            (int(cb.data[4:]),))
    if not p:
        return await cb.answer("Mahsulot topilmadi", show_alert=True)
    bal = one("SELECT balance FROM users WHERE id=?",
              (cb.from_user.id,))["balance"]
    if bal < p["price"]:
        return await show(
            cb, f"❌ Balans yetarli emas.\n\n💰 Balansingiz: {money(bal)}\n"
                f"🛍 Narxi: {money(p['price'])}",
            kb([[("💳 Hisobni to'ldirish", "topup")],
                [("⬅️ Orqaga", f"cat:{p['cat']}")]]))
    await state.update_data(pid=p["id"])
    ask = CATS[p["cat"]][1]
    if ask:
        await state.set_state(Buy.target)
        await show(cb, f"🛍 <b>{esc(p['name'])}</b> — {money(p['price'])}\n\n"
                       f"{ask}", CANCEL_KB)
    else:
        await state.update_data(target="-")
        await ask_confirm(cb, state)


async def ask_confirm(event, state: FSMContext):
    d = await state.get_data()
    p = one("SELECT * FROM products WHERE id=?", (d["pid"],))
    await state.set_state(Buy.confirm)
    text = (f"🧾 <b>Buyurtmani tasdiqlang</b>\n\n🛍 {esc(p['name'])}\n"
            f"🎯 {esc(d.get('target'))}\n💵 {money(p['price'])}")
    await send(event, text, kb([[("✅ Tasdiqlash", "ok"),
                                 ("❌ Bekor qilish", "cancel")]]))


@user.message(Buy.target, F.text)
async def got_target(m: Message, state: FSMContext):
    await state.update_data(target=m.text.strip()[:200])
    await ask_confirm(m, state)


@user.callback_query(Buy.confirm, F.data == "ok")
async def confirm(cb: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    p = one("SELECT * FROM products WHERE id=?", (d.get("pid", 0),))
    if not p:
        return await show(cb, "❌ Mahsulot topilmadi.", BACK_MENU)
    cur = run("UPDATE users SET balance=balance-?, spent=spent+? "
              "WHERE id=? AND balance>=?",
              (p["price"], p["price"], cb.from_user.id, p["price"]))
    if cur.rowcount == 0:
        return await show(cb, "❌ Balans yetarli emas.",
                          kb([[("💳 Hisobni to'ldirish", "topup")]]))
    oid = run("INSERT INTO orders(user_id,cat,product,target,price,created) "
              "VALUES(?,?,?,?,?,?)",
              (cb.from_user.id, p["cat"], p["name"], d.get("target", "-"),
               p["price"], now())).lastrowid
    await show(cb, f"✅ Buyurtma <b>#{oid}</b> qabul qilindi!\n\n"
                   "Tez orada bajariladi. Natijani shu botda xabar qilamiz.",
               BACK_MENU)
    o = one("SELECT * FROM orders WHERE id=?", (oid,))
    await notify_admins(cb.bot, order_text(o), order_kb(oid))
    spawn(smm_dispatch(cb.bot, oid, p))


async def _core_item(key):
    return next((x for x in await core_countries() if x["key"] == key), None)


@user.callback_query(F.data.startswith("cn:"))
async def core_pick(cb: CallbackQuery):
    it = await _core_item(cb.data[3:])
    if not it:
        return await cb.answer("Bu davlat hozir mavjud emas", show_alert=True)
    bal = one("SELECT balance FROM users WHERE id=?",
              (cb.from_user.id,))["balance"]
    if bal < it["sell"]:
        return await show(
            cb, f"❌ Balans yetarli emas.\n\n💰 Balansingiz: {money(bal)}\n"
                f"📱 Narxi: {money(it['sell'])}",
            kb([[("💳 Hisobni to'ldirish", "topup")],
                [("⬅️ Orqaga", "cat:number")]]))
    await show(cb, f"🧾 <b>Raqam olish</b>\n\n🌍 {esc(it['name'])}\n"
                   f"💵 {money(it['sell'])}\n\nTasdiqlasangiz raqam beriladi, "
                   "kod shu botga keladi.",
               kb([[("✅ Tasdiqlash", f"cy:{it['key']}"),
                    ("❌ Bekor qilish", "cat:number")]]))


@user.callback_query(F.data.startswith("cy:"))
async def core_buy(cb: CallbackQuery):
    it = await _core_item(cb.data[3:])
    if not it:
        return await cb.answer("Bu davlat hozir mavjud emas", show_alert=True)
    uid = cb.from_user.id
    if run("UPDATE users SET balance=balance-?, spent=spent+? "
           "WHERE id=? AND balance>=?",
           (it["sell"], it["sell"], uid, it["sell"])).rowcount == 0:
        return await show(cb, "❌ Balans yetarli emas.",
                          kb([[("💳 Hisobni to'ldirish", "topup")]]))
    oid = run("INSERT INTO orders(user_id,cat,product,target,price,created) "
              "VALUES(?,?,?,?,?,?)",
              (uid, "number", it["name"], "-", it["sell"], now())).lastrowid
    await show(cb, "⏳ Raqam olinmoqda, kuting...", BACK_MENU)
    st, data = await core_call("POST", "/numbers", body={
        "country": it["key"], "server": int(CORE_SERVER)})
    d = _unwrap(data)
    raw = esc(str(data)[:400])
    ok = st in (200, 201) and isinstance(d, dict) and not d.get("error")
    if ok:
        nid = _first(d, ("id", "number_id", "order_id"))
        phone = _first(d, ("number", "phone", "phone_number", "msisdn"))
        if nid and phone:
            run("UPDATE orders SET target=?, smm_note=? WHERE id=?",
                (str(phone), f"core:{nid}", oid))
            await cb.message.answer(
                f"✅ Raqamingiz: <code>{esc(phone)}</code>\n\n"
                "Uni Telegramga kiriting, kod shu yerga keladi (10 daqiqagacha "
                f"kuting).\nBuyurtma #{oid}", reply_markup=BACK_MENU)
            spawn(core_wait_code(cb.bot, oid, uid, nid))
            return
        # sotib olindi, lekin javobni tushunmadik - admin hal qiladi
        await cb.message.answer(
            f"✅ Buyurtma #{oid} qabul qilindi. Admin raqamni yuboradi.",
            reply_markup=BACK_MENU)
        o = one("SELECT * FROM orders WHERE id=?", (oid,))
        return await notify_admins(
            cb.bot, f"⚠️ Core javobi tushunarsiz, qo'lda hal qiling:\n"
                    f"<code>{raw}</code>\n" + order_text(o), order_kb(oid))
    if st == 0:
        # ulanish xatosi: raqam olinganmi - noma'lum, pulni qaytarmaymiz
        await cb.message.answer(
            f"⏳ Buyurtma #{oid} tekshirilmoqda. Admin xabar beradi.",
            reply_markup=BACK_MENU)
        o = one("SELECT * FROM orders WHERE id=?", (oid,))
        return await notify_admins(
            cb.bot, "⚠️ Core bilan ulanishda xato, raqam olinganmi - "
                    "noma'lum. Core hisobini tekshiring:\n" + order_text(o),
            order_kb(oid))
    # aniq rad etildi: pulni qaytaramiz
    cancel_refund(oid)
    await cb.message.answer(
        "❌ Hozir raqam berib bo'lmadi, pulingiz qaytarildi. Keyinroq urinib "
        "ko'ring.", reply_markup=BACK_MENU)
    await notify_admins(cb.bot, f"⚠️ Core raqam bermadi (HTTP {st}):\n"
                                f"<code>{raw}</code>")


@user.callback_query(F.data == "profile")
async def profile(cb: CallbackQuery):
    u = one("SELECT * FROM users WHERE id=?", (cb.from_user.id,))
    n = one("SELECT COUNT(*) c FROM orders WHERE user_id=?", (u["id"],))["c"]
    await show(
        cb, f"👤 <b>Profil</b>\n\n🆔 ID: <code>{u['id']}</code>\n"
            f"💰 Balans: <b>{money(u['balance'])}</b>\n📦 Buyurtmalar: {n}\n"
            f"👥 Referallar: {u['ref_count']}\n"
            f"💸 Jami xarajat: {money(u['spent'])}",
        kb([[("💳 Hisobni to'ldirish", "topup"),
             ("📦 Buyurtmalarim", "myorders")],
            [("⬅️ Orqaga", "menu")]]))


@user.callback_query(F.data == "myorders")
async def myorders(cb: CallbackQuery):
    rows = fetch("SELECT * FROM orders WHERE user_id=? ORDER BY id DESC "
                 "LIMIT 10", (cb.from_user.id,))
    icons = {"pending": "⏳", "done": "✅", "cancel": "❌"}
    if rows:
        text = "📦 <b>Oxirgi buyurtmalar</b>\n\n" + "\n".join(
            f"{icons[o['status']]} #{o['id']} • {esc(o['product'])} • "
            f"{money(o['price'])}" for o in rows)
    else:
        text = "Sizda hali buyurtma yo'q."
    await show(cb, text, kb([[("⬅️ Orqaga", "profile")]]))


@user.callback_query(F.data == "top")
async def top(cb: CallbackQuery):
    rows = fetch("SELECT full_name, spent FROM users WHERE spent>0 "
                 "ORDER BY spent DESC LIMIT 10")
    medals = ["🥇", "🥈", "🥉"] + ["🔹"] * 7
    if rows:
        text = "🏆 <b>TOP xaridorlar</b>\n\n" + "\n".join(
            f"{medals[i]} {esc(r['full_name'])} — {money(r['spent'])}"
            for i, r in enumerate(rows))
    else:
        text = "🏆 Hozircha reyting bo'sh."
    await show(cb, text, kb([[("⬅️ Orqaga", "menu")]]))


@user.callback_query(F.data == "support")
async def support(cb: CallbackQuery):
    lines = ["🆘 <b>Qo'llab-quvvatlash</b>\n"]
    for key in ("support", "channel", "group", "chat"):
        if S(key):
            lines.append(f"{SETTING_LABELS[key]}: {esc(S(key))}")
    await show(cb, "\n".join(lines), kb([[("⬅️ Orqaga", "menu")]]))


@user.callback_query(F.data == "ref")
async def ref(cb: CallbackQuery):
    u = one("SELECT * FROM users WHERE id=?", (cb.from_user.id,))
    link = f"https://t.me/{BOT_USERNAME}?start=ref_{u['id']}"
    await show(
        cb, "🔗 <b>Hamkorlik dasturi</b>\n\n"
            f"Do'stlaringizni taklif qiling va ularning har bir to'ldirishidan "
            f"<b>{S('ref_percent')}%</b> bonus oling!\n\n"
            f"👥 Takliflar: {u['ref_count']}\n\n"
            f"Sizning havolangiz:\n<code>{link}</code>",
        kb([[("⬅️ Orqaga", "menu")]]))


# ----- Hisobni to'ldirish -----
@user.callback_query(F.data == "topup")
async def topup(cb: CallbackQuery, state: FSMContext):
    await state.set_state(TopUp.amount)
    mn = int(S("min_topup") or 0)
    await show(cb, "💳 <b>Hisobni to'ldirish</b>\n\n"
                   "Necha so'm kiritmoqchisiz?\n"
                   f"(Minimal: {money(mn)})\n\nSummani raqamda yuboring:",
               CANCEL_KB)


@user.message(TopUp.amount, F.text)
async def topup_amount(m: Message, state: FSMContext):
    digits = "".join(ch for ch in m.text if ch.isdigit())
    mn = int(S("min_topup") or 0)
    if not digits or int(digits) < mn:
        return await m.answer(
            f"❗ Summani raqamda yuboring (minimal {money(mn)}).")
    amount = int(digits)
    await state.update_data(amount=amount)
    await state.set_state(TopUp.receipt)
    await m.answer(
        f"💳 Karta: <code>{esc(S('card_number'))}</code>\n"
        f"👤 Egasi: {esc(S('card_owner'))}\n"
        f"💵 Summa: <b>{money(amount)}</b>\n\n"
        "1) Shu kartaga aynan shu summani o'tkazing\n"
        "2) To'lov <b>chek rasmini</b> (skrinshot) shu yerga yuboring 👇",
        reply_markup=CANCEL_KB)


@user.message(TopUp.receipt, F.photo)
async def topup_receipt(m: Message, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    pid = run("INSERT INTO payments(user_id,amount,file_id,created) "
              "VALUES(?,?,?,?)",
              (m.from_user.id, d["amount"], m.photo[-1].file_id,
               now())).lastrowid
    await m.answer("✅ Chek yuborildi. Admin tekshirgach balansingizga "
                   "tushadi.", reply_markup=BACK_MENU)
    p = one("SELECT * FROM payments WHERE id=?", (pid,))
    for a in ADMIN_IDS:
        await send_payment(m.bot, a, p)


@user.message(TopUp.receipt)
async def topup_bad(m: Message):
    await m.answer("❗ Iltimos, chek rasmini yuboring.")


# ===================== ADMIN: TO'LOV / BUYURTMA =====================
@admin.callback_query(F.data.startswith("pay_ok:"))
async def pay_ok(cb: CallbackQuery):
    pid = int(cb.data.split(":")[1])
    if run("UPDATE payments SET status='ok' WHERE id=? AND "
           "status='pending'", (pid,)).rowcount == 0:
        return await cb.answer("Allaqachon ko'rib chiqilgan",
                               show_alert=True)
    p = one("SELECT * FROM payments WHERE id=?", (pid,))
    run("UPDATE users SET balance=balance+? WHERE id=?",
        (p["amount"], p["user_id"]))
    u = one("SELECT * FROM users WHERE id=?", (p["user_id"],))
    if u["referrer"]:
        bonus = p["amount"] * int(S("ref_percent") or 0) // 100
        if bonus > 0:
            run("UPDATE users SET balance=balance+? WHERE id=?",
                (bonus, u["referrer"]))
            try:
                await cb.bot.send_message(
                    u["referrer"], f"🎁 Referal bonusi: +{money(bonus)}")
            except Exception:
                pass
    try:
        await cb.message.edit_caption(
            caption=cb.message.html_text + "\n\n✅ <b>Tasdiqlandi</b>",
            reply_markup=None)
    except TelegramBadRequest:
        pass
    try:
        await cb.bot.send_message(
            p["user_id"], f"✅ Hisobingiz <b>{money(p['amount'])}</b> ga "
                          "to'ldirildi!")
    except Exception:
        pass
    await cb.answer("Tasdiqlandi")


@admin.callback_query(F.data.startswith("pay_no:"))
async def pay_no(cb: CallbackQuery):
    pid = int(cb.data.split(":")[1])
    if run("UPDATE payments SET status='no' WHERE id=? AND "
           "status='pending'", (pid,)).rowcount == 0:
        return await cb.answer("Allaqachon ko'rib chiqilgan",
                               show_alert=True)
    p = one("SELECT * FROM payments WHERE id=?", (pid,))
    try:
        await cb.message.edit_caption(
            caption=cb.message.html_text + "\n\n❌ <b>Rad etildi</b>",
            reply_markup=None)
    except TelegramBadRequest:
        pass
    try:
        await cb.bot.send_message(
            p["user_id"], "❌ To'lovingiz rad etildi. Savol bo'lsa "
                          "support bilan bog'laning.")
    except Exception:
        pass
    await cb.answer("Rad etildi")


@admin.callback_query(F.data.startswith("o_ok:"))
async def order_ok(cb: CallbackQuery):
    oid = int(cb.data.split(":")[1])
    if run("UPDATE orders SET status='done' WHERE id=? AND "
           "status='pending'", (oid,)).rowcount == 0:
        return await cb.answer("Allaqachon ko'rib chiqilgan",
                               show_alert=True)
    o = one("SELECT * FROM orders WHERE id=?", (oid,))
    await cb.message.edit_text(order_text(o), reply_markup=None)
    try:
        await cb.bot.send_message(
            o["user_id"], f"✅ Buyurtma <b>#{oid}</b> bajarildi!\n"
                          f"🛍 {esc(o['product'])}\nRahmat! 🙌")
    except Exception:
        pass
    await cb.answer("Bajarildi")


@admin.callback_query(F.data.startswith("o_no:"))
async def order_no(cb: CallbackQuery):
    oid = int(cb.data.split(":")[1])
    if run("UPDATE orders SET status='cancel' WHERE id=? AND "
           "status='pending'", (oid,)).rowcount == 0:
        return await cb.answer("Allaqachon ko'rib chiqilgan",
                               show_alert=True)
    o = one("SELECT * FROM orders WHERE id=?", (oid,))
    run("UPDATE users SET balance=balance+?, spent=MAX(spent-?,0) "
        "WHERE id=?", (o["price"], o["price"], o["user_id"]))
    await cb.message.edit_text(order_text(o), reply_markup=None)
    try:
        await cb.bot.send_message(
            o["user_id"], f"❌ Buyurtma <b>#{oid}</b> bekor qilindi.\n"
                          f"💰 {money(o['price'])} balansingizga qaytarildi.")
    except Exception:
        pass
    await cb.answer("Bekor qilindi, pul qaytarildi")


# ===================== ADMIN PANEL =====================
@admin.callback_query(F.data == "a:menu")
async def a_menu(cb: CallbackQuery, state: FSMContext):
    await state.clear()
    await show(cb, "🛠 <b>ADMIN PANEL</b>", admin_kb())


@admin.callback_query(F.data == "a:stats")
async def a_stats(cb: CallbackQuery):
    t = today() + "%"

    def c(sql, args=()):
        return one(sql, args)[0]

    users_total = c("SELECT COUNT(*) FROM users")
    users_today = c("SELECT COUNT(*) FROM users WHERE joined LIKE ?", (t,))
    orders_wait = c("SELECT COUNT(*) FROM orders WHERE status='pending'")
    pays_wait = c("SELECT COUNT(*) FROM payments WHERE status='pending'")
    sale_today = c("SELECT COALESCE(SUM(price),0) FROM orders "
                   "WHERE status!='cancel' AND created LIKE ?", (t,))
    sale_all = c("SELECT COALESCE(SUM(price),0) FROM orders "
                 "WHERE status!='cancel'")
    balances = c("SELECT COALESCE(SUM(balance),0) FROM users")
    text = (
        "📊 <b>STATISTIKA</b>\n\n"
        f"👥 Jami foydalanuvchilar: {users_total}\n"
        f"👤 Bugun qo'shilgan: {users_today}\n\n"
        f"📦 Kutilayotgan buyurtmalar: {orders_wait}\n"
        f"💳 Kutilayotgan to'lovlar: {pays_wait}\n\n"
        "💰 <b>MOLIYA</b>\n"
        f"📈 Bugungi sotuv: {money(sale_today)}\n"
        f"📈 Jami sotuv: {money(sale_all)}\n"
        f"👛 Foydalanuvchilar balansi: {money(balances)}\n\n"
        f"⏰ {now()}")
    await show(cb, text, kb([[("🔄 Yangilash", "a:stats")],
                             [("⬅️ Admin panel", "a:menu")]]))


@admin.callback_query(F.data == "a:pays")
async def a_pays(cb: CallbackQuery):
    rows = fetch("SELECT * FROM payments WHERE status='pending' "
                 "ORDER BY id LIMIT 15")
    if not rows:
        return await cb.answer("Kutilayotgan to'lov yo'q", show_alert=True)
    await cb.answer()
    for p in rows:
        await send_payment(cb.bot, cb.from_user.id, p)


@admin.callback_query(F.data == "a:orders")
async def a_orders(cb: CallbackQuery):
    rows = fetch("SELECT * FROM orders WHERE status='pending' "
                 "ORDER BY id LIMIT 15")
    if not rows:
        return await cb.answer("Kutilayotgan buyurtma yo'q", show_alert=True)
    await cb.answer()
    for o in rows:
        await cb.message.answer(order_text(o), reply_markup=order_kb(o["id"]))


# ----- foydalanuvchi boshqarish -----
@admin.callback_query(F.data == "a:user")
async def a_user(cb: CallbackQuery, state: FSMContext):
    await state.set_state(AdminS.lookup)
    await show(cb, "👤 Foydalanuvchi ID sini yuboring:\n(Bekor: /cancel)")


@admin.message(AdminS.lookup, F.text)
async def lookup(m: Message, state: FSMContext):
    if not m.text.strip().isdigit():
        return await m.answer("❗ ID raqam bo'lishi kerak.")
    text, markup = user_card(int(m.text.strip()))
    if not text:
        return await m.answer("❗ Bunday foydalanuvchi topilmadi.")
    await state.clear()
    await m.answer(text, reply_markup=markup)


@admin.callback_query(F.data.startswith("a:ban:"))
async def a_ban(cb: CallbackQuery):
    uid = int(cb.data.split(":")[2])
    run("UPDATE users SET banned=1-banned WHERE id=?", (uid,))
    text, markup = user_card(uid)
    await show(cb, text, markup)


@admin.callback_query(F.data.startswith(("a:bp:", "a:bm:")))
async def a_bal(cb: CallbackQuery, state: FSMContext):
    _, kind, uid = cb.data.split(":")
    await state.set_state(AdminS.balance)
    await state.update_data(uid=int(uid), plus=(kind == "bp"))
    await cb.message.answer("💵 Summani yuboring (so'm):\n(Bekor: /cancel)")
    await cb.answer()


@admin.message(AdminS.balance, F.text)
async def bal_amount(m: Message, state: FSMContext):
    digits = "".join(ch for ch in m.text if ch.isdigit())
    if not digits:
        return await m.answer("❗ Summani raqamda yuboring.")
    d = await state.get_data()
    await state.clear()
    amt = int(digits)
    if d["plus"]:
        run("UPDATE users SET balance=balance+? WHERE id=?", (amt, d["uid"]))
        try:
            await m.bot.send_message(
                d["uid"], f"💰 Hisobingizga <b>{money(amt)}</b> qo'shildi.")
        except Exception:
            pass
    else:
        run("UPDATE users SET balance=MAX(balance-?,0) WHERE id=?",
            (amt, d["uid"]))
    text, markup = user_card(d["uid"])
    await m.answer("✅ Bajarildi\n\n" + text, reply_markup=markup)


# ----- e'lon -----
@admin.callback_query(F.data == "a:bc")
async def a_bc(cb: CallbackQuery, state: FSMContext):
    await state.set_state(AdminS.bc)
    await show(cb, "📢 Hammaga yuboriladigan xabarni yuboring "
                   "(matn, rasm, video...).\nBekor: /cancel")


@admin.message(AdminS.bc)
async def bc_got(m: Message, state: FSMContext):
    await state.update_data(chat=m.chat.id, mid=m.message_id)
    await state.set_state(AdminS.bc_confirm)
    n = one("SELECT COUNT(*) c FROM users WHERE banned=0")["c"]
    await m.answer(f"Yuqoridagi xabar <b>{n}</b> ta foydalanuvchiga "
                   "yuboriladi.",
                   reply_markup=kb([[("✅ Yuborish", "a:bcgo"),
                                     ("❌ Bekor", "a:menu")]]))


@admin.callback_query(AdminS.bc_confirm, F.data == "a:bcgo")
async def bc_go(cb: CallbackQuery, state: FSMContext):
    d = await state.get_data()
    await state.clear()
    await cb.answer("Yuborilmoqda...")
    ids = [r["id"] for r in fetch("SELECT id FROM users WHERE banned=0")]
    ok = bad = 0
    for uid in ids:
        for _ in range(2):
            try:
                await cb.bot.copy_message(uid, d["chat"], d["mid"])
                ok += 1
                break
            except TelegramRetryAfter as e:
                await asyncio.sleep(e.retry_after)
            except Exception:
                bad += 1
                break
        await asyncio.sleep(0.05)
    await cb.message.answer(f"✅ Yuborildi: {ok}\n❌ Xato: {bad}",
                            reply_markup=kb([[("⬅️ Admin panel", "a:menu")]]))


# ----- narxlar / mahsulotlar -----
@admin.callback_query(F.data == "a:prices")
async def a_prices(cb: CallbackQuery):
    rows = [[(CATS[c][0], f"a:pc:{c}")] for c in CATS]
    rows.append([("⬅️ Admin panel", "a:menu")])
    await show(cb, "💰 <b>Narxlar</b>\n\nKategoriyani tanlang:", kb(rows))


@admin.callback_query(F.data.startswith("a:pc:"))
async def a_pcat(cb: CallbackQuery):
    c = cb.data.split(":")[2]
    items = fetch("SELECT * FROM products WHERE cat=? ORDER BY price", (c,))
    rows = [[(f"{'✅' if p['active'] else '🚫'} {p['name']} — "
              f"{money(p['price'])}", f"a:p:{p['id']}")] for p in items]
    rows.append([("➕ Mahsulot qo'shish", f"a:padd:{c}")])
    rows.append([("⬅️ Orqaga", "a:prices")])
    await show(cb, f"<b>{CATS[c][0]}</b>", kb(rows))


@admin.callback_query(F.data.startswith("a:p:"))
async def a_product(cb: CallbackQuery):
    p = one("SELECT * FROM products WHERE id=?", (int(cb.data.split(":")[2]),))
    if not p:
        return await cb.answer("Topilmadi", show_alert=True)
    st = "✅ yoqilgan" if p["active"] else "🚫 o'chirilgan"
    info = ""
    rows = [[("✏️ Narxni o'zgartirish", f"a:pe:{p['id']}")]]
    if p["cat"] != "number":
        if p["smm_service"]:
            info = (f"\n🔗 Panel: xizmat <code>{p['smm_service']}</code> "
                    f"× {p['smm_qty']}")
        else:
            info = "\n🔗 Panel: ulanmagan (qo'lda bajariladi)"
        rows.append([("🔗 SMM xizmat ulash", f"a:ps:{p['id']}")])
    rows += [[("👁 Yoqish / O'chirish", f"a:pt:{p['id']}")],
             [("🗑 Butunlay o'chirish", f"a:pd:{p['id']}")],
             [("⬅️ Orqaga", f"a:pc:{p['cat']}")]]
    await show(
        cb, f"<b>{esc(p['name'])}</b>\n💵 {money(p['price'])}\n"
            f"Holati: {st}{info}", kb(rows))


@admin.callback_query(F.data.startswith("a:pt:"))
async def a_ptoggle(cb: CallbackQuery):
    pid = int(cb.data.split(":")[2])
    run("UPDATE products SET active=1-active WHERE id=?", (pid,))
    cb.data = f"a:p:{pid}"
    await a_product(cb)


@admin.callback_query(F.data.startswith("a:pd:"))
async def a_pdelete(cb: CallbackQuery):
    p = one("SELECT * FROM products WHERE id=?", (int(cb.data.split(":")[2]),))
    if p:
        run("DELETE FROM products WHERE id=?", (p["id"],))
        cb.data = f"a:pc:{p['cat']}"
        await a_pcat(cb)


@admin.callback_query(F.data.startswith("a:pe:"))
async def a_pedit(cb: CallbackQuery, state: FSMContext):
    await state.set_state(AdminS.price)
    await state.update_data(pid=int(cb.data.split(":")[2]))
    await cb.message.answer("✏️ Yangi narxni yuboring (so'm):\n(Bekor: /cancel)")
    await cb.answer()


@admin.message(AdminS.price, F.text)
async def price_val(m: Message, state: FSMContext):
    digits = "".join(ch for ch in m.text if ch.isdigit())
    if not digits:
        return await m.answer("❗ Narxni raqamda yuboring.")
    d = await state.get_data()
    await state.clear()
    run("UPDATE products SET price=? WHERE id=?", (int(digits), d["pid"]))
    p = one("SELECT * FROM products WHERE id=?", (d["pid"],))
    await m.answer(f"✅ Saqlandi: {esc(p['name'])} — {money(p['price'])}",
                   reply_markup=kb([[("⬅️ Narxlar", f"a:pc:{p['cat']}")]]))


@admin.callback_query(F.data.startswith("a:padd:"))
async def a_padd(cb: CallbackQuery, state: FSMContext):
    await state.set_state(AdminS.padd)
    await state.update_data(cat=cb.data.split(":")[2])
    await cb.message.answer(
        "➕ Mahsulotni shu ko'rinishda yuboring:\n<code>Nomi | narx</code>\n"
        "Masalan: <code>100 ⭐ | 22000</code>\n(Bekor: /cancel)")
    await cb.answer()


@admin.message(AdminS.padd, F.text)
async def padd_val(m: Message, state: FSMContext):
    if "|" not in m.text:
        return await m.answer("❗ Format: Nomi | narx")
    name, price = m.text.rsplit("|", 1)
    digits = "".join(ch for ch in price if ch.isdigit())
    if not name.strip() or not digits:
        return await m.answer("❗ Format: Nomi | narx")
    d = await state.get_data()
    await state.clear()
    run("INSERT INTO products(cat,name,price) VALUES(?,?,?)",
        (d["cat"], name.strip(), int(digits)))
    await m.answer("✅ Qo'shildi",
                   reply_markup=kb([[("⬅️ Narxlar", f"a:pc:{d['cat']}")]]))


# ----- SMM panel ulash -----
@admin.callback_query(F.data.startswith("a:ps:"))
async def a_psmm(cb: CallbackQuery, state: FSMContext):
    await state.set_state(AdminS.smm)
    await state.update_data(pid=int(cb.data.split(":")[2]))
    await cb.message.answer(
        "🔗 Panel xizmat ID va miqdorni yuboring:\n"
        "<code>xizmat_ID | miqdor</code>\n"
        "Masalan: <code>1706 | 1000</code>\n"
        "Ulashni o'chirish: <code>0</code>\n(Bekor: /cancel)")
    await cb.answer()


@admin.message(AdminS.smm, F.text)
async def psmm_val(m: Message, state: FSMContext):
    v = m.text.strip()
    d = await state.get_data()
    if v == "0":
        sid = qty = 0
    else:
        try:
            a, b = v.split("|")
            sid, qty = int(a.strip()), int(b.strip())
        except ValueError:
            return await m.answer("❗ Format: xizmat_ID | miqdor")
        if sid <= 0 or qty <= 0:
            return await m.answer("❗ Format: xizmat_ID | miqdor")
    await state.clear()
    run("UPDATE products SET smm_service=?, smm_qty=? WHERE id=?",
        (sid, qty, d["pid"]))
    await m.answer("✅ Saqlandi",
                   reply_markup=kb([[("⬅️ Mahsulot", f"a:p:{d['pid']}")]]))


@admin.message(Command("core"))
async def cmd_core(m: Message):
    """/core - Core API ni tekshirish (javob shaklini ko'rsatadi)."""
    if not core_on():
        return await m.answer("❗ CORE_API_KEY sozlanmagan (.env).")
    out = []
    for path, params in (("/servers", None),
                         ("/countries", {"server": CORE_SERVER})):
        st, data = await core_call("GET", path, params=params)
        out.append(f"<b>GET {path}</b> → {st}\n"
                   f"<code>{esc(json.dumps(data, ensure_ascii=False)[:800])}"
                   "</code>")
    _core_cache["t"] = 0
    items = await core_countries()
    out.append(f"Tanilgan davlatlar: <b>{len(items)}</b>"
               + (f"\nEng arzoni: {esc(items[0]['name'])} — "
                  f"{money(items[0]['cost'])} (sotish {money(items[0]['sell'])})"
                  if items else ""))
    await m.answer("\n\n".join(out))


@admin.message(Command("smm"))
async def cmd_smm(m: Message, command: CommandObject):
    """/smm - panel balansi;  /smm so'z - xizmatlarni qidirish."""
    if not smm_on():
        return await m.answer("❗ SMM_API_URL / SMM_API_KEY sozlanmagan (.env).")
    q = (command.args or "").strip().lower()
    if not q:
        r = await smm_call("balance")
        if not isinstance(r, dict) or r.get("error"):
            err = r.get("error") if isinstance(r, dict) else r
            return await m.answer(f"❗ {esc(err)}")
        return await m.answer(
            f"💰 Panel balansi: <b>{esc(r.get('balance'))} "
            f"{esc(r.get('currency', ''))}</b>\n\n"
            "Xizmat qidirish: <code>/smm telegram ko'rish</code>")
    r = await smm_call("services")
    if not isinstance(r, list):
        err = r.get("error") if isinstance(r, dict) else r
        return await m.answer(f"❗ {esc(err)}")
    words = q.split()
    hits = [x for x in r if all(
        w in f"{x.get('name', '')} {x.get('category', '')}".lower()
        for w in words)]
    if not hits:
        return await m.answer("Hech narsa topilmadi.")
    lines = [f"<code>{x.get('service')}</code> • "
             f"{esc(str(x.get('name', ''))[:60])} • "
             f"{esc(x.get('rate'))}/1000 • {x.get('min')}–{x.get('max')}"
             for x in hits[:15]]
    await m.answer(f"🔎 Topildi: {len(hits)} (15 tasi ko'rsatildi)\n\n"
                   + "\n".join(lines))


# ----- bot sozlamalari -----
@admin.callback_query(F.data == "a:settings")
async def a_settings(cb: CallbackQuery):
    lines = ["⚙️ <b>BOT SOZLAMALARI</b>\n"]
    for k, label in SETTING_LABELS.items():
        lines.append(f"{label}: <code>{esc(S(k)) or '—'}</code>")
    rows = [[(label, f"a:s:{k}")] for k, label in SETTING_LABELS.items()]
    rows.append([("⬅️ Admin panel", "a:menu")])
    await show(cb, "\n".join(lines), kb(rows))


@admin.callback_query(F.data.startswith("a:s:"))
async def a_sedit(cb: CallbackQuery, state: FSMContext):
    key = cb.data.split(":")[2]
    await state.set_state(AdminS.setting)
    await state.update_data(key=key)
    hint = ""
    if key == "force_channels":
        hint = ("\nMasalan: <code>@kanal1,@kanal2</code>\n"
                "Bot shu kanallarda admin bo'lishi shart.")
    await cb.message.answer(
        f"{SETTING_LABELS[key]}\nHozirgi: <code>{esc(S(key)) or '—'}</code>\n\n"
        f"Yangi qiymatni yuboring (o'chirish uchun <code>-</code>).{hint}\n"
        "(Bekor: /cancel)")
    await cb.answer()


@admin.message(AdminS.setting, F.text)
async def setting_val(m: Message, state: FSMContext):
    d = await state.get_data()
    v = m.text.strip()
    if d["key"] in ("ref_percent", "min_topup") and not v.isdigit():
        return await m.answer("❗ Faqat raqam yuboring.")
    set_S(d["key"], "" if v == "-" else v)
    sub_cache.clear()
    await state.clear()
    await m.answer("✅ Saqlandi",
                   reply_markup=kb([[("⚙️ Sozlamalar", "a:settings")],
                                    [("🛠 Admin panel", "a:menu")]]))


@admin.callback_query(F.data == "a:backup")
async def a_backup(cb: CallbackQuery):
    dst = sqlite3.connect("backup.db")
    db.backup(dst)
    dst.close()
    await cb.message.answer_document(
        FSInputFile("backup.db"), caption=f"💾 Backup {now()}")
    await cb.answer()


# ===================== MINI APP SERVER =====================
import hashlib
import hmac
import json
from urllib.parse import parse_qsl
from aiohttp import web
from aiogram.fsm.storage.base import StorageKey

PORT = int(os.getenv("PORT", "8080"))

MINI_HTML = r'''<!doctype html><html lang="uz"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<script src="https://telegram.org/js/telegram-web-app.js"></script>
<style>
*{box-sizing:border-box;margin:0;padding:0}
body{font:15px system-ui,sans-serif;color:#fff;min-height:100vh;padding:14px 14px 60px;background:radial-gradient(circle at 15% 0,#8b5cf666,transparent 55%),radial-gradient(circle at 95% 55%,#06d6e066,transparent 50%),#121830}
.g{background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.2);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);border-radius:20px}
#me{display:flex;align-items:center;gap:12px;padding:18px;background:linear-gradient(135deg,rgba(47,107,255,.85),rgba(20,150,170,.8))}
#av{width:52px;height:52px;border-radius:50%;background:rgba(255,255,255,.25);display:grid;place-items:center;font-size:22px;font-weight:700}
#me b{display:block;font-size:17px}#me small{opacity:.8}
#bal{margin-left:auto;text-align:right}#bal span{font-size:12px;opacity:.8}#bal strong{display:block;font-size:22px}
.row{display:flex;gap:10px;margin:12px 0}
.btn{flex:1;padding:15px;border:0;border-radius:18px;color:#fff;font-size:16px;font-weight:700;background:rgba(80,110,255,.85)}
.btn.p{background:rgba(125,95,255,.95)}
#tabs{display:flex;gap:8px;overflow-x:auto;padding:4px 0 10px;scrollbar-width:none}
.tab{flex:none;padding:10px 16px;border-radius:30px;border:1px solid rgba(255,255,255,.25);background:rgba(255,255,255,.1);color:#fff;font-weight:600}
.tab.on{background:linear-gradient(90deg,#2f8bff,#22d3ee);border-color:transparent}
#hero{padding:20px;margin:6px 0 14px;background:linear-gradient(135deg,rgba(25,140,200,.85),rgba(120,90,190,.8))}
#hero h2{font-size:22px;margin:8px 0}#hero p{opacity:.85}
.pill{display:inline-block;padding:5px 12px;border-radius:20px;background:rgba(255,255,255,.18);font-size:13px}
#q{width:100%;padding:15px 16px;border-radius:18px;border:1px solid rgba(255,255,255,.25);background:rgba(255,255,255,.12);color:#fff;font-size:16px;margin-bottom:14px;outline:0}
#q::placeholder{color:rgba(255,255,255,.55)}
#list{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.card{padding:16px;min-height:96px;display:flex;flex-direction:column;justify-content:space-between;gap:10px}
.card b{font-size:16px}.card span{opacity:.85}
#sh{position:fixed;inset:0;background:rgba(0,0,0,.55);display:none;align-items:flex-end;z-index:5}
#sh.on{display:flex}
#box{width:100%;padding:22px 18px calc(22px + env(safe-area-inset-bottom));background:#1b2347;border-radius:24px 24px 0 0;display:grid;gap:12px}
#box input{padding:14px;border-radius:14px;border:1px solid rgba(255,255,255,.25);background:rgba(255,255,255,.1);color:#fff;font-size:16px;outline:0}
</style></head><body>
<div id="me" class="g"><div id="av"></div><div><b id="nm"></b><small id="un"></small></div><div id="bal"><span>Balans</span><strong id="bv"></strong></div></div>
<div class="row"><button class="btn p" onclick="topup()">💳 Balansni to'ldirish</button><button class="btn" onclick="prof()">👤 Profil</button></div>
<div id="tabs"></div>
<div id="hero" class="g"></div>
<input id="q" placeholder="Qidirish..." oninput="draw()">
<div id="list"></div>
<div id="sh" onclick="if(event.target==this)shut()"><div id="box"></div></div>
<script>
const tg=Telegram.WebApp;tg.ready();tg.expand();
let D,tab;const $=s=>document.getElementById(s);
const mny=n=>String(n).replace(/\B(?=(\d{3})+$)/g,' ')+" so'm";
async function api(p,b){const r=await fetch(p,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({initData:tg.initData,...b})});return r.json()}
function shut(){$('sh').classList.remove('on')}
function sheet(h){$('box').innerHTML=h;$('sh').classList.add('on')}
function head(){$('av').textContent=(D.name||'?')[0];$('nm').textContent=D.name;$('un').textContent=D.username?'@'+D.username:'';$('bv').textContent=mny(D.balance)}
function draw(){
 $('tabs').innerHTML=D.cats.map(c=>`<button class="tab ${c.key==tab?'on':''}" onclick="tab='${c.key}';draw()">${c.title}</button>`).join('');
 const c=D.cats.find(x=>x.key==tab),q=$('q').value.toLowerCase();
 const ps=D.products.filter(p=>p.cat==tab&&p.name.toLowerCase().includes(q));
 $('hero').innerHTML=`<span class="pill">● Tezkor xizmat</span><h2>${c.title}</h2><p>${ps.length} ta xizmat mavjud</p>`;
 $('list').innerHTML=ps.map(p=>`<div class="card g" onclick="buy(${p.id})"><b>${p.name}</b><span>${mny(p.price)}</span></div>`).join('')||'<p>Topilmadi</p>';
}
function buy(id){const p=D.products.find(x=>x.id==id),c=D.cats.find(x=>x.key==p.cat);
 sheet(`<b>${p.name}</b><span>${mny(p.price)}</span>${c.ask?`<input id="t" placeholder="${c.ask}">`:''}<button class="btn" onclick="ok(${id})">✅ Sotib olish</button>`)}
async function ok(id){const t=$('t');const r=await api('/api/buy',{pid:id,target:t?t.value:''});
 if(r.error)return tg.showAlert(r.error);D.balance=r.balance;head();shut();tg.showAlert('✅ Buyurtma #'+r.id+' qabul qilindi')}
function topup(){sheet(`<b>Hisobni to'ldirish</b><input id="a" type="number" inputmode="numeric" placeholder="Summa (so'm)"><button class="btn p" onclick="go()">Davom etish</button>`)}
async function go(){const r=await api('/api/topup',{amount:+$('a').value});if(r.error)return tg.showAlert(r.error);tg.showAlert("Karta ma'lumoti botga yuborildi. Chekni botga yuboring.",()=>tg.close())}
function prof(){sheet(`<b>👤 ${D.name}</b><span>💰 Balans: ${mny(D.balance)}</span><span>💸 Xarajat: ${mny(D.spent)}</span><span>📦 Buyurtmalar: ${D.orders}</span><span>👥 Referallar: ${D.refs}</span>`)}
(async()=>{D=await api('/api/init',{});if(D.error)return document.body.textContent=D.error;
 const t=new URLSearchParams(location.search).get('tab');tab=D.cats.some(c=>c.key==t)?t:D.cats[0].key;head();draw()})();
</script></body></html>'''


def check_init(init_data):
    try:
        data = dict(parse_qsl(init_data, keep_blank_values=True))
        h = data.pop("hash", "")
        s = "\n".join(k + "=" + v for k, v in sorted(data.items()))
        key = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        good = hmac.new(key, s.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(good, h):
            return None
        if time.time() - int(data.get("auth_date", 0)) > 86400:
            return None
        return json.loads(data["user"])
    except Exception:
        return None


def web_user(body):
    u = check_init(body.get("initData", ""))
    if not u:
        return None
    row = one("SELECT * FROM users WHERE id=?", (u["id"],))
    if row is None:
        run("INSERT INTO users(id,username,full_name,joined) VALUES(?,?,?,?)",
            (u["id"], u.get("username"), u.get("first_name", ""), now()))
        row = one("SELECT * FROM users WHERE id=?", (u["id"],))
    return None if row["banned"] else row


def jerr(text):
    return web.json_response({"error": text})


async def index(request):
    return web.Response(text=MINI_HTML, content_type="text/html", charset="utf-8")


async def api_init(request):
    u = web_user(await request.json())
    if not u:
        return jerr("Ruxsat yo'q")
    n = one("SELECT COUNT(*) c FROM orders WHERE user_id=?", (u["id"],))["c"]
    prods = [{"id": p["id"], "cat": p["cat"], "name": p["name"], "price": p["price"]}
             for p in fetch("SELECT * FROM products WHERE active=1 ORDER BY price")
             if not (core_on() and p["cat"] == "number")]
    cats = [{"key": k, "title": v[0], "ask": v[1]} for k, v in CATS.items()
            if not (core_on() and k == "number")]
    return web.json_response({
        "name": u["full_name"], "username": u["username"], "balance": u["balance"],
        "spent": u["spent"], "orders": n, "refs": u["ref_count"],
        "cats": cats, "products": prods})


async def api_buy(request):
    body = await request.json()
    u = web_user(body)
    if not u:
        return jerr("Ruxsat yo'q")
    p = one("SELECT * FROM products WHERE id=? AND active=1", (int(body.get("pid") or 0),))
    if not p or (core_on() and p["cat"] == "number"):
        return jerr("Mahsulot topilmadi")
    target = str(body.get("target") or "").strip()[:200]
    if CATS[p["cat"]][1] and not target:
        return jerr("Ma'lumotni kiriting")
    cur = run("UPDATE users SET balance=balance-?, spent=spent+? WHERE id=? AND balance>=?",
              (p["price"], p["price"], u["id"], p["price"]))
    if cur.rowcount == 0:
        return jerr("Balans yetarli emas")
    oid = run("INSERT INTO orders(user_id,cat,product,target,price,created) VALUES(?,?,?,?,?,?)",
              (u["id"], p["cat"], p["name"], target or "-", p["price"], now())).lastrowid
    o = one("SELECT * FROM orders WHERE id=?", (oid,))
    bot = request.app["bot"]
    await notify_admins(bot, order_text(o), order_kb(oid))
    spawn(smm_dispatch(bot, oid, p))
    try:
        await bot.send_message(u["id"], "✅ Buyurtma <b>#%d</b> qabul qilindi." % oid)
    except Exception:
        pass
    bal = one("SELECT balance FROM users WHERE id=?", (u["id"],))["balance"]
    return web.json_response({"ok": True, "id": oid, "balance": bal})


async def api_topup(request):
    body = await request.json()
    u = web_user(body)
    if not u:
        return jerr("Ruxsat yo'q")
    mn = int(S("min_topup") or 0)
    try:
        amount = int(body.get("amount") or 0)
    except (TypeError, ValueError):
        amount = 0
    if amount < mn:
        return jerr("Minimal summa: " + money(mn))
    bot = request.app["bot"]
    ctx = FSMContext(request.app["storage"], StorageKey(bot.id, u["id"], u["id"]))
    await ctx.set_state(TopUp.receipt)
    await ctx.update_data(amount=amount)
    await bot.send_message(
        u["id"],
        "💳 Karta: <code>%s</code>\n👤 Egasi: %s\n💵 Summa: <b>%s</b>\n\n"
        "1) Shu kartaga aynan shu summani o'tkazing\n"
        "2) To'lov <b>chek rasmini</b> (skrinshot) shu yerga yuboring 👇"
        % (esc(S("card_number")), esc(S("card_owner")), money(amount)),
        reply_markup=CANCEL_KB)
    return web.json_response({"ok": True})


async def start_web(bot, dp):
    app = web.Application()
    app["bot"] = bot
    app["storage"] = dp.storage
    app.router.add_get("/", index)
    app.router.add_post("/api/init", api_init)
    app.router.add_post("/api/buy", api_buy)
    app.router.add_post("/api/topup", api_topup)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", PORT).start()
    print("Web server ishga tushdi")


# ===================== ISHGA TUSHIRISH =====================
async def main():
    global BOT_USERNAME
    init_db()
    bot = Bot(BOT_TOKEN,
              default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    guard = Guard()
    dp.message.outer_middleware(guard)
    dp.callback_query.outer_middleware(guard)
    dp.include_router(common)
    dp.include_router(admin)
    dp.include_router(user)
    BOT_USERNAME = (await bot.get_me()).username
    if smm_on():
        spawn(smm_poller(bot))
        print("✅ SMM panel ulangan")
    if "start_web" in globals():
        await start_web(bot, dp)
    await bot.delete_webhook(drop_pending_updates=True)
    print(f"✅ Bot ishga tushdi: @{BOT_USERNAME}")
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
