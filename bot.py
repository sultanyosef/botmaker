# ===================== bot.py =====================
# صانع بوتات تلجرام — 7 قوالب جاهزة
# ===================== IMPORTS =====================
import os
import sqlite3
import asyncio
import logging
from datetime import datetime
from dotenv import load_dotenv
import httpx
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice
)
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, PreCheckoutQueryHandler, filters, ContextTypes
)

load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
OWNER_ID = int(os.getenv("OWNER_ID", "136598471"))

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

# ===================== DATABASE =====================
DB_PATH = "database.db"

def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def _heal(conn, table, cols):
    existing = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
    for col, typ in cols.items():
        if col not in existing:
            try:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
            except:
                pass

def init_db():
    conn = get_db()
    conn.execute("""CREATE TABLE IF NOT EXISTS customers (
        user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT,
        lang TEXT DEFAULT 'ar', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS orders (
        id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER,
        template_key TEXT, token TEXT, status TEXT DEFAULT 'pending',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS templates (
        id INTEGER PRIMARY KEY AUTOINCREMENT, template_key TEXT UNIQUE,
        name_ar TEXT, name_en TEXT, price_stars INTEGER, emoji TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS shop_data (
        id INTEGER PRIMARY KEY AUTOINCREMENT, bot_id INTEGER,
        data_type TEXT, data_key TEXT, data_value TEXT)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS delivered_bots (
        id INTEGER PRIMARY KEY AUTOINCREMENT, owner_id INTEGER,
        bot_token TEXT, bot_username TEXT, template_key TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS scammers (
        id INTEGER PRIMARY KEY AUTOINCREMENT, bot_id INTEGER,
        reported_username TEXT, reporter_id INTEGER,
        reason TEXT, status TEXT DEFAULT 'pending',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS suspicious_links (
        id INTEGER PRIMARY KEY AUTOINCREMENT, bot_id INTEGER,
        link TEXT, report_count INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS user_ratings (
        id INTEGER PRIMARY KEY AUTOINCREMENT, bot_id INTEGER,
        rater_id INTEGER, rated_username TEXT, rating INTEGER,
        comment TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS warnings (
        id INTEGER PRIMARY KEY AUTOINCREMENT, bot_id INTEGER,
        user_id INTEGER, chat_id INTEGER, warn_count INTEGER DEFAULT 0)""")
    _heal(conn, "templates", {"template_key": "TEXT", "price_stars": "INTEGER", "emoji": "TEXT", "name_ar": "TEXT", "name_en": "TEXT"})
    _heal(conn, "customers", {"lang": "TEXT"})
    _heal(conn, "orders", {"template_key": "TEXT", "token": "TEXT", "status": "TEXT"})
    templates = [
        ("store", "قالب المتجر", "Store Bot", 750, "🛒"),
        ("protection", "قالب الحماية", "Protection Bot", 750, "🛡️"),
        ("publisher", "النشر التلقائي", "Auto Publisher", 750, "📢"),
        ("library", "مكتبة الملفات", "File Library", 750, "📚"),
        ("ads", "الإعلانات المدفوعة", "Paid Ads", 1000, "💰"),
        ("quran", "بوت القرآن الكريم", "Quran Bot", 200, "☪️"),
        ("anti", "مكافحة النصب", "Anti-Scam", 1000, "🚫"),
    ]
    for t in templates:
        conn.execute("INSERT OR IGNORE INTO templates (template_key,name_ar,name_en,price_stars,emoji) VALUES (?,?,?,?,?)", t)
    conn.commit(); conn.close()

def save_shop(bot_id, data_type, data_key, data_value):
    conn = get_db()
    existing = conn.execute("SELECT id FROM shop_data WHERE bot_id=? AND data_type=? AND data_key=?", (bot_id, data_type, data_key)).fetchone()
    if existing:
        conn.execute("UPDATE shop_data SET data_value=? WHERE id=?", (data_value, existing["id"]))
    else:
        conn.execute("INSERT INTO shop_data (bot_id,data_type,data_key,data_value) VALUES (?,?,?,?)", (bot_id, data_type, data_key, data_value))
    conn.commit(); conn.close()

def load_all_shops():
    conn = get_db()
    rows = conn.execute("SELECT * FROM shop_data").fetchall()
    conn.close()
    return rows

def get_all_delivered_bots():
    conn = get_db()
    rows = conn.execute("SELECT * FROM delivered_bots").fetchall()
    conn.close()
    return rows

# ===================== LANGUAGE SYSTEM =====================
TEXTS = {
    "select_lang": {"ar": "🌐 اختر اللغة:", "en": "🌐 Select Language:"},
    "lang_changed": {"ar": "✅ تم تغيير اللغة", "en": "✅ Language changed"},
    "welcome": {
        "ar": "👋 أهلاً! أنا صانع بوتات تلجرام.\nاختر القالب اللي تريده:",
        "en": "👋 Welcome! I'm Telegram Bot Maker.\nChoose your template:"
    },
    "how_token": {
        "ar": "🔑 كيف تحصل على التوكن؟\n\n1. افتح @BotFather\n2. أرسل /newbot\n3. اختر اسم البوت\n4. اختر يوزر البوت\n5. انسخ التوكن وأرسله هنا",
        "en": "🔑 How to get a token?\n\n1. Open @BotFather\n2. Send /newbot\n3. Choose bot name\n4. Choose bot username\n5. Copy token and send it here"
    },
    "features": {
        "ar": "⭐ المميزات:\n\n🛒 المتجر — منتجات + سلة + طلبات\n🛡️ الحماية — مجموعات + تحذيرات\n📢 النشر — قنوات + جدولة\n📚 المكتبة — ملفات + بحث\n💰 الإعلانات — بيع مساحات\n☪️ القرآن — آيات + ترجمة + نطق\n🚫 مكافحة النصب — كشف + حماية",
        "en": "⭐ Features:\n\n🛒 Store — products + cart + orders\n🛡️ Protection — groups + warnings\n📢 Publisher — channels + scheduling\n📚 Library — files + search\n💰 Ads — ad spaces\n☪️ Quran — verses + translation + transliteration\n🚫 Anti-Scam — detection + protection"
    },
    "send_token": {
        "ar": "🔑 أرسل توكن البوت:\n(من @BotFather)",
        "en": "🔑 Send your bot token:\n(From @BotFather)"
    },
    "token_valid": {"ar": "✅ التوكن صحيح! جاري التسليم...", "en": "✅ Token valid! Delivering..."},
    "token_invalid": {"ar": "❌ توكن غير صحيح. حاول مرة أخرى.", "en": "❌ Invalid token. Try again."},
    "token_duplicate": {"ar": "⚠️ هذا التوكن مستخدم مسبقاً. أرسل توكن جديد.", "en": "⚠️ This token is already used. Send a new one."},
    "delivering": {"ar": "🚀 جاري تشغيل البوت...", "en": "🚀 Starting bot..."},
    "delivered": {
        "ar": "✅ تم التسليم! بوتك جاهز 🎉\n\n🤖 @{bot_username}\n📦 القالب: {template}\n\nأرسل /start للبوت وابدأ!",
        "en": "✅ Delivered! Your bot is ready 🎉\n\n🤖 @{bot_username}\n📦 Template: {template}\n\nSend /start to your bot!"
    },
    "payment": {"ar": "💳 الدفع عبر نجوم تلجرام", "en": "💳 Pay with Telegram Stars"},
    "owner_free": {"ar": "🆓 الدفع مجاني لك!", "en": "🆓 Free for you!"},
    "back": {"ar": "🔙 رجوع", "en": "🔙 Back"},
}

def t(key, lang="ar"):
    return TEXTS.get(key, {}).get(lang, TEXTS.get(key, {}).get("ar", key))

def get_lang(uid):
    conn = get_db()
    row = conn.execute("SELECT lang FROM customers WHERE user_id=?", (uid,)).fetchone()
    conn.close()
    return row["lang"] if row and row["lang"] else "ar"

def set_lang(uid, lang):
    conn = get_db()
    conn.execute("INSERT OR IGNORE INTO customers (user_id,lang) VALUES (?,?)", (uid, lang))
    conn.execute("UPDATE customers SET lang=? WHERE user_id=?", (lang, uid))
    conn.commit(); conn.close()

def has_lang(uid):
    conn = get_db()
    row = conn.execute("SELECT lang FROM customers WHERE user_id=?", (uid,)).fetchone()
    conn.close()
    return row is not None and row["lang"] is not None

def lang_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🇸🇦 العربية", callback_data="lang_ar"),
         InlineKeyboardButton("🇬🇧 English", callback_data="lang_en")]
    ])

# ===================== SALES BOT =====================

def main_kb(lang):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🛒 المتجر — 750⭐" if lang=="ar" else "🛒 Store — 750⭐", callback_data="buy_store")],
        [InlineKeyboardButton("🛡️ الحماية — 750⭐" if lang=="ar" else "🛡️ Protection — 750⭐", callback_data="buy_prot")],
        [InlineKeyboardButton("📢 النشر — 750⭐" if lang=="ar" else "📢 Publisher — 750⭐", callback_data="buy_pub")],
        [InlineKeyboardButton("📚 المكتبة — 750⭐" if lang=="ar" else "📚 Library — 750⭐", callback_data="buy_lib")],
        [InlineKeyboardButton("💰 الإعلانات — 1000⭐" if lang=="ar" else "💰 Ads — 1000⭐", callback_data="buy_ads")],
        [InlineKeyboardButton("☪️ القرآن — 200⭐" if lang=="ar" else "☪️ Quran — 200⭐", callback_data="buy_quran")],
        [InlineKeyboardButton("🚫 مكافحة النصب — 1000⭐" if lang=="ar" else "🚫 Anti-Scam — 1000⭐", callback_data="buy_anti")],
        [InlineKeyboardButton("🔑 كيف أحصل على التوكن؟" if lang=="ar" else "🔑 How to get token?", callback_data="how_token"),
         InlineKeyboardButton("⭐ المميزات" if lang=="ar" else "⭐ Features", callback_data="features")],
        [InlineKeyboardButton("📢 قناة البوت" if lang=="ar" else "📢 Bot Channel", url="https://t.me/+65HDb1GFTR00MmM0")],
        [InlineKeyboardButton("🌐 " + ("تغيير اللغة" if lang=="ar" else "Change Language"), callback_data="change_lang")],
    ])

PRICES = {"store": 750, "protection": 750, "publisher": 750, "library": 750, "ads": 1000, "quran": 200, "anti": 1000}
NAMES = {
    "store": ("🛒 قالب المتجر", "🛒 Store Bot"),
    "protection": ("🛡️ قالب الحماية", "🛡️ Protection Bot"),
    "publisher": ("📢 النشر التلقائي", "📢 Auto Publisher"),
    "library": ("📚 مكتبة الملفات", "📚 File Library"),
    "ads": ("💰 الإعلانات المدفوعة", "💰 Paid Ads"),
    "quran": ("☪️ بوت القرآن الكريم", "☪️ Quran Bot"),
    "anti": ("🚫 مكافحة النصب", "🚫 Anti-Scam"),
}

async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    conn = get_db()
    conn.execute("INSERT OR IGNORE INTO customers (user_id,username,first_name) VALUES (?,?,?)",
                 (uid, update.effective_user.username, update.effective_user.first_name))
    conn.commit(); conn.close()
    if not has_lang(uid):
        await update.message.reply_text(t("select_lang"), reply_markup=lang_kb())
        return
    lang = get_lang(uid)
    await update.message.reply_text(t("welcome", lang), reply_markup=main_kb(lang))

async def lang_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    lang = q.data.replace("lang_", "")
    set_lang(q.from_user.id, lang)
    await q.answer(t("lang_changed", lang))
    await q.edit_message_text(t("welcome", lang), reply_markup=main_kb(lang))

async def change_lang_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    await q.edit_message_text(t("select_lang"), reply_markup=lang_kb())

async def how_token_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    kb = [[InlineKeyboardButton(t("back", lang), callback_data="back_main")]]
    await q.edit_message_text(t("how_token", lang), reply_markup=InlineKeyboardMarkup(kb))

async def features_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    kb = [[InlineKeyboardButton(t("back", lang), callback_data="back_main")]]
    await q.edit_message_text(t("features", lang), reply_markup=InlineKeyboardMarkup(kb))

async def back_main_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    await q.edit_message_text(t("welcome", lang), reply_markup=main_kb(lang))

async def buy_store_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _buy_cb(update, context, "store")

async def buy_prot_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _buy_cb(update, context, "protection")

async def buy_pub_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _buy_cb(update, context, "publisher")

async def buy_lib_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _buy_cb(update, context, "library")

async def buy_ads_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _buy_cb(update, context, "ads")

async def buy_quran_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _buy_cb(update, context, "quran")

async def buy_anti_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await _buy_cb(update, context, "anti")

async def _buy_cb(update: Update, context: ContextTypes.DEFAULT_TYPE, template_key):
    q = update.callback_query
    uid = q.from_user.id
    lang = get_lang(uid)
    price = PRICES[template_key]
    name = NAMES[template_key][0] if lang == "ar" else NAMES[template_key][1]

    if uid == OWNER_ID:
        context.user_data["pending_service"] = template_key
        await q.answer()
        kb = [[InlineKeyboardButton(t("back", lang), callback_data="back_main")]]
        await q.edit_message_text(f"🆓 {name}\n\n{t('send_token', lang)}", reply_markup=InlineKeyboardMarkup(kb))
        return

    context.user_data["pending_service"] = template_key
    await q.answer()
    prices = [LabeledPrice(f"{name}", price)]
    await context.bot.send_invoice(
        chat_id=uid,
        title=name,
        description=f"{name} — {price} ⭐",
        payload=f"buy_{template_key}_{uid}",
        currency="XTR",
        prices=prices,
    )

async def pre_checkout_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.pre_checkout_query
    await query.answer(ok=True)

async def successful_payment_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    lang = get_lang(uid)
    payload = update.message.successful_payment.invoice_payload
    template_key = payload.replace("buy_", "").replace(f"_{uid}", "")
    context.user_data["pending_service"] = template_key
    await update.message.reply_text(t("send_token", lang))

async def handle_token(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if "pending_service" not in context.user_data:
        return
    token = update.message.text.strip()
    uid = update.effective_user.id
    lang = get_lang(uid)
    template_key = context.user_data["pending_service"]

    try:
        async with httpx.AsyncClient(timeout=10) as client:
            r = await client.get(f"https://api.telegram.org/bot{token}/getMe")
            data = r.json()
            if not data.get("ok"):
                await update.message.reply_text(t("token_invalid", lang))
                return
            bot_username = data["result"]["username"]
            bot_id = data["result"]["id"]
    except:
        await update.message.reply_text(t("token_invalid", lang))
        return

    if uid != OWNER_ID:
        conn = get_db()
        existing = conn.execute("SELECT id FROM delivered_bots WHERE bot_token=?", (token,)).fetchone()
        conn.close()
        if existing:
            await update.message.reply_text(t("token_duplicate", lang))
            return

    conn = get_db()
    conn.execute("INSERT INTO orders (user_id,template_key,token,status) VALUES (?,?,?,?)",
                 (uid, template_key, token, "delivered"))
    conn.execute("INSERT INTO delivered_bots (owner_id,bot_token,bot_username,template_key) VALUES (?,?,?,?)",
                 (uid, token, bot_username, template_key))
    conn.commit(); conn.close()

    del context.user_data["pending_service"]
    name = NAMES[template_key][0] if lang == "ar" else NAMES[template_key][1]
    await update.message.reply_text(t("delivering", lang))

    asyncio.create_task(run_customer_bot(token, template_key))

    await update.message.reply_text(
        t("delivered", lang).format(bot_username=bot_username, template=name)
    )

# ===================== CUSTOMER BOT RUNNER =====================
async def run_customer_bot(token, template):
    app = Application.builder().token(token).build()

    if template == "store":
        app.add_handler(CommandHandler("start", store_start))
        app.add_handler(CommandHandler("help", store_start))
        app.add_handler(CommandHandler("addproduct", store_addproduct_cmd))
        app.add_handler(CommandHandler("products", store_products_cmd))
        app.add_handler(CommandHandler("cart", store_cart_cmd))
        app.add_handler(CommandHandler("myorders", store_myorders_cmd))
        app.add_handler(CommandHandler("storeorders", store_storeorders_cmd))
        app.add_handler(CommandHandler("deleteproduct", store_delete_cmd))
        app.add_handler(CommandHandler("settings", store_settings_cmd))
        app.add_handler(CommandHandler("setwhatsapp", store_setwhatsapp))
        app.add_handler(CommandHandler("settelegram", store_settelegram))
        app.add_handler(CommandHandler("addbutton", store_addbutton))
        app.add_handler(CommandHandler("buttons", store_buttons))
        app.add_handler(CallbackQueryHandler(store_lang_cb, pattern="^(lang_|s_lang_)"))
        app.add_handler(CallbackQueryHandler(store_changelang, pattern="^s_changelang$"))
        app.add_handler(CallbackQueryHandler(store_products_cb, pattern="^s_products$"))
        app.add_handler(CallbackQueryHandler(store_product_cb, pattern="^s_product_"))
        app.add_handler(CallbackQueryHandler(store_cart_cb, pattern="^s_cart$"))
        app.add_handler(CallbackQueryHandler(store_addcart_cb, pattern="^s_addcart_"))
        app.add_handler(CallbackQueryHandler(store_qty_cb, pattern="^s_qty_"))
        app.add_handler(CallbackQueryHandler(store_removecart_cb, pattern="^s_remove_"))
        app.add_handler(CallbackQueryHandler(store_checkout_cb, pattern="^s_checkout$"))
        app.add_handler(CallbackQueryHandler(store_search_cb, pattern="^s_search$"))
        app.add_handler(CallbackQueryHandler(store_myorders_cb, pattern="^s_myorders$"))
        app.add_handler(CallbackQueryHandler(store_order_status_cb, pattern="^s_orderstatus_"))
        app.add_handler(CallbackQueryHandler(store_setstatus_cb, pattern="^s_setstatus_"))
        app.add_handler(CallbackQueryHandler(store_wa_cb, pattern="^s_wa$"))
        app.add_handler(CallbackQueryHandler(store_tg_cb, pattern="^s_tg$"))
        app.add_handler(CallbackQueryHandler(store_custom_btn_cb, pattern="^s_custom_"))
        app.add_handler(CallbackQueryHandler(store_back_cb, pattern="^s_back$"))
        app.add_handler(CallbackQueryHandler(store_category_cb, pattern="^s_cat_"))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, store_handle_msg))
        app.add_handler(MessageHandler(filters.PHOTO, store_handle_photo))

    elif template == "protection":
        app.add_handler(CommandHandler("start", prot_start))
        app.add_handler(CommandHandler("help", prot_start))
        app.add_handler(CommandHandler("warn", prot_warn))
        app.add_handler(CommandHandler("ban", prot_ban))
        app.add_handler(CommandHandler("unban", prot_unban))
        app.add_handler(CommandHandler("mute", prot_mute))
        app.add_handler(CommandHandler("unmute", prot_unmute))
        app.add_handler(CommandHandler("rules", prot_rules))
        app.add_handler(CommandHandler("setrules", prot_setrules))
        app.add_handler(CommandHandler("welcome", prot_welcome))
        app.add_handler(CommandHandler("setwelcome", prot_setwelcome))
        app.add_handler(CommandHandler("settings", prot_settings))
        app.add_handler(CallbackQueryHandler(prot_lang_cb, pattern="^(lang_|p_lang_)"))
        app.add_handler(CallbackQueryHandler(prot_settings_cb, pattern="^p_settings$"))
        app.add_handler(CallbackQueryHandler(prot_antiflood_cb, pattern="^p_antiflood$"))
        app.add_handler(CallbackQueryHandler(prot_antilink_cb, pattern="^p_antilink$"))
        app.add_handler(CallbackQueryHandler(prot_back_cb, pattern="^p_back$"))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, prot_scan_msg))

    elif template == "publisher":
        app.add_handler(CommandHandler("start", pub_start))
        app.add_handler(CommandHandler("help", pub_start))
        app.add_handler(CommandHandler("addchannel", pub_addchannel))
        app.add_handler(CommandHandler("channels", pub_channels))
        app.add_handler(CommandHandler("removechannel", pub_removechannel))
        app.add_handler(CommandHandler("post", pub_post))
        app.add_handler(CommandHandler("schedule", pub_schedule))
        app.add_handler(CommandHandler("stats", pub_stats))
        app.add_handler(CallbackQueryHandler(pub_lang_cb, pattern="^(lang_|u_lang_)"))
        app.add_handler(CallbackQueryHandler(pub_back_cb, pattern="^u_back$"))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, pub_handle_msg))

    elif template == "library":
        app.add_handler(CommandHandler("start", lib_start))
        app.add_handler(CommandHandler("help", lib_start))
        app.add_handler(CommandHandler("addfile", lib_addfile))
        app.add_handler(CommandHandler("files", lib_files))
        app.add_handler(CommandHandler("search", lib_search))
        app.add_handler(CommandHandler("deletefile", lib_deletefile))
        app.add_handler(CallbackQueryHandler(lib_lang_cb, pattern="^(lang_|l_lang_)"))
        app.add_handler(CallbackQueryHandler(lib_file_cb, pattern="^l_file_"))
        app.add_handler(CallbackQueryHandler(lib_category_cb, pattern="^l_cat_"))
        app.add_handler(CallbackQueryHandler(lib_back_cb, pattern="^l_back$"))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, lib_handle_msg))
        app.add_handler(MessageHandler(filters.Document.ALL, lib_handle_doc))

    elif template == "ads":
        app.add_handler(CommandHandler("start", ads_start))
        app.add_handler(CommandHandler("help", ads_start))
        app.add_handler(CommandHandler("addchannel", ads_addchannel))
        app.add_handler(CommandHandler("channels", ads_channels))
        app.add_handler(CommandHandler("price", ads_price))
        app.add_handler(CommandHandler("buyad", ads_buyad))
        app.add_handler(CommandHandler("myads", ads_myads))
        app.add_handler(CommandHandler("approve", ads_approve))
        app.add_handler(CallbackQueryHandler(ads_lang_cb, pattern="^(lang_|d_lang_)"))
        app.add_handler(CallbackQueryHandler(ads_back_cb, pattern="^d_back$"))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, ads_handle_msg))

    elif template == "quran":
        app.add_handler(CommandHandler("start", quran_start))
        app.add_handler(CommandHandler("help", quran_start))
        app.add_handler(CallbackQueryHandler(quran_lang_cb, pattern="^(q_lang_|lang_)"))
        app.add_handler(CallbackQueryHandler(quran_changelang, pattern="^q_changelang$"))
        app.add_handler(CallbackQueryHandler(quran_surahs_cb, pattern="^q_surahs$"))
        app.add_handler(CallbackQueryHandler(quran_page_cb, pattern="^q_page_"))
        app.add_handler(CallbackQueryHandler(quran_surah_cb, pattern="^q_surah_"))
        app.add_handler(CallbackQueryHandler(quran_next_cb, pattern="^q_next_"))
        app.add_handler(CallbackQueryHandler(quran_prev_cb, pattern="^q_prev_"))
        app.add_handler(CallbackQueryHandler(quran_jump_cb, pattern="^q_jump$"))
        app.add_handler(CallbackQueryHandler(quran_search_cb, pattern="^q_search$"))
        app.add_handler(CallbackQueryHandler(quran_show_cb, pattern="^q_show_"))
        app.add_handler(CallbackQueryHandler(quran_juzamma_cb, pattern="^q_juzamma$"))
        app.add_handler(CallbackQueryHandler(quran_juz_cb, pattern="^q_juz$"))
        app.add_handler(CallbackQueryHandler(quran_back_cb, pattern="^q_back$"))
        app.add_handler(CallbackQueryHandler(noop_cb, pattern="^noop$"))
        app.add_handler(CallbackQueryHandler(quran_ayah_audio, pattern=r"^q_audio_"))
        app.add_handler(CallbackQueryHandler(quran_surah_audio, pattern=r"^q_suraudio_"))
        app.add_handler(CallbackQueryHandler(quran_pick_reciter, pattern=r"^q_rec_"))
        app.add_handler(CallbackQueryHandler(quran_audio_menu, pattern=r"^q_audio_menu$"))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, quran_handle_msg))

    elif template == "anti":
        init_anti_db()
        app.add_handler(CommandHandler("start", anti_start))
        app.add_handler(CommandHandler("help", anti_start))
        app.add_handler(CommandHandler("warn", anti_warn_cmd))
        app.add_handler(CallbackQueryHandler(anti_lang_cb, pattern="^(a_lang_|lang_)"))
        app.add_handler(CallbackQueryHandler(anti_changelang, pattern="^a_changelang$"))
        app.add_handler(CallbackQueryHandler(anti_report_cb, pattern="^a_report$"))
        app.add_handler(CallbackQueryHandler(anti_check_cb, pattern="^a_check$"))
        app.add_handler(CallbackQueryHandler(anti_links_cb, pattern="^a_links$"))
        app.add_handler(CallbackQueryHandler(anti_ratings_cb, pattern="^a_ratings$"))
        app.add_handler(CallbackQueryHandler(anti_tips_cb, pattern="^a_tips$"))
        app.add_handler(CallbackQueryHandler(anti_database_cb, pattern="^a_database$"))
        app.add_handler(CallbackQueryHandler(anti_admin_cb, pattern="^a_admin$"))
        app.add_handler(CallbackQueryHandler(anti_pending_cb, pattern="^a_pending$"))
        app.add_handler(CallbackQueryHandler(anti_approve_cb, pattern="^a_ok_|^a_no_"))
        app.add_handler(CallbackQueryHandler(anti_delreport_cb, pattern="^a_delreport$"))
        app.add_handler(CallbackQueryHandler(anti_rm_cb, pattern="^a_rm_"))
        app.add_handler(CallbackQueryHandler(anti_back_cb, pattern="^a_back$"))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, anti_handle_msg))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, anti_scan_msg))

    await app.initialize()
    await app.start()
    await app.updater.start_polling()
    logger.info(f"Customer bot started: {template}")

# ===================== NOOP =====================
async def noop_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()

# ===================== STORE TEMPLATE =====================

STORE_TEXTS = {
    "welcome": {"ar": "🛒 **أهلاً بك في متجرنا!**\n\nاختر من القائمة:", "en": "🛒 **Welcome to our store!**\n\nChoose from menu:"},
    "products": {"ar": "📦 المنتجات:", "en": "📦 Products:"},
    "cart": {"ar": "🛒 السلة:", "en": "🛒 Cart:"},
    "cart_empty": {"ar": "🛒 السلة فارغة.", "en": "🛒 Cart is empty."},
    "add_product": {"ar": "📝 أرسل اسم المنتج:", "en": "📝 Send product name:"},
    "add_category": {"ar": "📂 أرسل القسم:", "en": "📂 Send category:"},
    "add_price": {"ar": "💰 أرسل السعر:", "en": "💰 Send price:"},
    "add_desc": {"ar": "📄 أرسل الوصف:", "en": "📄 Send description:"},
    "add_photo": {"ar": "📷 أرسل صورة المنتج (أو /skip):", "en": "📷 Send product photo (or /skip):"},
    "product_added": {"ar": "✅ تم إضافة المنتج!", "en": "✅ Product added!"},
    "myorders": {"ar": "📋 طلباتي:", "en": "📋 My orders:"},
    "storeorders": {"ar": "🏪 طلبات المتجر:", "en": "🏪 Store orders:"},
    "no_orders": {"ar": "لا توجد طلبات.", "en": "No orders."},
    "search": {"ar": "🔍 أرسل كلمة للبحث:", "en": "🔍 Send keyword to search:"},
    "wa": {"ar": "📱 واتساب", "en": "📱 WhatsApp"},
    "tg": {"ar": "📨 تلجرام", "en": "📨 Telegram"},
    "setwa": {"ar": "📱 أرسل رقم الواتساب (مثال: 966501234567):", "en": "📱 Send WhatsApp number (e.g. 966501234567):"},
    "settg": {"ar": "📨 أرسل يوزر التلجرام (بدون @):", "en": "📨 Send Telegram username (no @):"},
    "addbtn_label": {"ar": "🔘 أرسل اسم الزر:", "en": "🔘 Send button label:"},
    "addbtn_url": {"ar": "🔗 أرسل الرابط:", "en": "🔗 Send URL:"},
    "btn_added": {"ar": "✅ تم إضافة الزر!", "en": "✅ Button added!"},
    "buttons": {"ar": "🔘 الأزرار المخصصة:", "en": "🔘 Custom buttons:"},
    "no_buttons": {"ar": "لا توجد أزرار مخصصة.", "en": "No custom buttons."},
    "deleted": {"ar": "🗑️ تم الحذف.", "en": "🗑️ Deleted."},
    "settings": {"ar": "⚙️ الإعدادات:", "en": "⚙️ Settings:"},
    "checkout": {"ar": "✅ تم تأكيد الطلب!", "en": "✅ Order confirmed!"},
    "addcart": {"ar": "✅ تمت الإضافة للسلة", "en": "✅ Added to cart"},
    "quantity": {"ar": "الكمية:", "en": "Quantity:"},
    "total": {"ar": "المجموع:", "en": "Total:"},
    "back": {"ar": "🔙 رجوع", "en": "🔙 Back"},
    "send_token": {"ar": "🔑 أرسل التوكن:", "en": "🔑 Send token:"},
}

def st(key, lang="ar"):
    return STORE_TEXTS.get(key, {}).get(lang, key)

def store_kb(lang, bot_id):
    kb = [
        [InlineKeyboardButton("📦 المنتجات" if lang=="ar" else "📦 Products", callback_data="s_products"),
         InlineKeyboardButton("🛒 السلة" if lang=="ar" else "🛒 Cart", callback_data="s_cart")],
        [InlineKeyboardButton("🔍 بحث" if lang=="ar" else "🔍 Search", callback_data="s_search"),
         InlineKeyboardButton("📋 طلباتي" if lang=="ar" else "📋 My Orders", callback_data="s_myorders")],
    ]
    conn = get_db()
    wa = conn.execute("SELECT data_value FROM shop_data WHERE bot_id=? AND data_type='contact' AND data_key='whatsapp'", (bot_id,)).fetchone()
    tg = conn.execute("SELECT data_value FROM shop_data WHERE bot_id=? AND data_type='contact' AND data_key='telegram'", (bot_id,)).fetchone()
    customs = conn.execute("SELECT data_key,data_value FROM shop_data WHERE bot_id=? AND data_type='custom_button'", (bot_id,)).fetchall()
    conn.close()
    contact_row = []
    if wa: contact_row.append(InlineKeyboardButton(f"📱 {st('wa',lang)}", url=f"https://wa.me/{wa['data_value']}"))
    if tg: contact_row.append(InlineKeyboardButton(f"📨 {st('tg',lang)}", url=f"https://t.me/{tg['data_value']}"))
    if contact_row: kb.append(contact_row)
    for c in customs:
        kb.append([InlineKeyboardButton(c["data_key"], url=c["data_value"])])
    kb.append([InlineKeyboardButton("🌐 " + ("تغيير اللغة" if lang=="ar" else "Change Language"), callback_data="s_changelang")])
    return InlineKeyboardMarkup(kb)

async def store_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    bot_id = context.bot.id
    conn = get_db()
    conn.execute("INSERT OR IGNORE INTO customers (user_id,username,first_name) VALUES (?,?,?)",
                 (uid, update.effective_user.username, update.effective_user.first_name))
    conn.commit(); conn.close()
    if not has_lang(uid):
        await update.message.reply_text("🌐 اختر اللغة / Select Language:", reply_markup=lang_kb())
        return
    lang = get_lang(uid)
    await update.message.reply_text(st("welcome", lang), reply_markup=store_kb(lang, bot_id), parse_mode="Markdown")

async def store_lang_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    lang = q.data.replace("s_lang_", "").replace("lang_", "")
    set_lang(q.from_user.id, lang)
    await q.answer("✅")
    await q.edit_message_text(st("welcome", lang), reply_markup=store_kb(lang, context.bot.id), parse_mode="Markdown")

async def store_changelang(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    await q.edit_message_text("🌐 اختر اللغة / Select Language:", reply_markup=lang_kb())

async def store_products_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    bot_id = context.bot.id
    conn = get_db()
    products = conn.execute("SELECT * FROM shop_data WHERE bot_id=? AND data_type='product'", (bot_id,)).fetchall()
    categories = set()
    for p in products:
        cat = p["data_key"].split("|")[1] if "|" in p["data_key"] else "عام"
        categories.add(cat)
    conn.close()
    kb = []
    for cat in categories:
        kb.append([InlineKeyboardButton(f"📂 {cat}", callback_data=f"s_cat_{cat}")])
    kb.append([InlineKeyboardButton("📦 الكل" if lang=="ar" else "📦 All", callback_data="s_cat_all")])
    kb.append([InlineKeyboardButton(st("back", lang), callback_data="s_back")])
    await q.edit_message_text(st("products", lang), reply_markup=InlineKeyboardMarkup(kb))

async def store_category_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    cat = q.data.replace("s_cat_", "")
    bot_id = context.bot.id
    conn = get_db()
    if cat == "all":
        products = conn.execute("SELECT * FROM shop_data WHERE bot_id=? AND data_type='product'", (bot_id,)).fetchall()
    else:
        products = conn.execute("SELECT * FROM shop_data WHERE bot_id=? AND data_type='product' AND data_key LIKE ?", (bot_id, f"%|{cat}|%")).fetchall()
    conn.close()
    kb = []
    for p in products:
        parts = p["data_key"].split("|")
        name = parts[0] if parts else p["data_value"][:20]
        price = parts[3] if len(parts) > 3 else "?"
        kb.append([InlineKeyboardButton(f"{name} — {price}⭐", callback_data=f"s_product_{p['id']}")])
    kb.append([InlineKeyboardButton(st("back", lang), callback_data="s_products")])
    text = f"📂 **{cat}**" if cat != "all" else st("products", lang)
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def store_product_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    pid = int(q.data.replace("s_product_", ""))
    bot_id = context.bot.id
    conn = get_db()
    p = conn.execute("SELECT * FROM shop_data WHERE id=?", (pid,)).fetchone()
    conn.close()
    if not p:
        await q.edit_message_text("❌"); return
    parts = p["data_key"].split("|")
    name = parts[0] if parts else ""
    cat = parts[1] if len(parts) > 1 else ""
    desc = parts[2] if len(parts) > 2 else ""
    price = parts[3] if len(parts) > 3 else "0"
    kb = [
        [InlineKeyboardButton(f"🛒 {'إضافة للسلة' if lang=='ar' else 'Add to Cart'} ({price}⭐)", callback_data=f"s_addcart_{pid}")],
        [InlineKeyboardButton(st("back", lang), callback_data="s_products")],
    ]
    text = f"📦 **{name}**\n📂 {cat}\n💰 {price} ⭐\n\n{desc}"
    photo = p["data_value"] if p["data_value"] and p["data_value"].startswith("http") else None
    if photo:
        await context.bot.send_photo(chat_id=q.message.chat_id, photo=photo, caption=text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")
    else:
        await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def store_addcart_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer("✅")
    lang = get_lang(q.from_user.id)
    pid = q.data.replace("s_addcart_", "")
    if "cart" not in context.user_data:
        context.user_data["cart"] = {}
    context.user_data["cart"][pid] = context.user_data["cart"].get(pid, 0) + 1
    await q.message.reply_text(st("addcart", lang))

async def store_cart_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    cart = context.user_data.get("cart", {})
    if not cart:
        kb = [[InlineKeyboardButton(st("back", lang), callback_data="s_back")]]
        await q.edit_message_text(st("cart_empty", lang), reply_markup=InlineKeyboardMarkup(kb))
        return
    conn = get_db()
    text = st("cart", lang) + "\n\n"
    kb = []
    total = 0
    for pid, qty in cart.items():
        p = conn.execute("SELECT * FROM shop_data WHERE id=?", (int(pid),)).fetchone()
        if not p: continue
        parts = p["data_key"].split("|")
        name = parts[0]
        price = int(parts[3]) if len(parts) > 3 else 0
        total += price * qty
        text += f"• {name} × {qty} = {price*qty}⭐\n"
        kb.append([
            InlineKeyboardButton("➖", callback_data=f"s_qty_{pid}_-1"),
            InlineKeyboardButton(f"{qty}", callback_data="noop"),
            InlineKeyboardButton("➕", callback_data=f"s_qty_{pid}_1"),
            InlineKeyboardButton("🗑️", callback_data=f"s_remove_{pid}")
        ])
    conn.close()
    text += f"\n**{st('total', lang)}** {total} ⭐"
    kb.append([InlineKeyboardButton(f"✅ {'تأكيد الطلب' if lang=='ar' else 'Checkout'}", callback_data="s_checkout")])
    kb.append([InlineKeyboardButton(st("back", lang), callback_data="s_back")])
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def store_qty_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    parts = q.data.replace("s_qty_", "").split("_")
    pid, delta = parts[0], int(parts[1])
    cart = context.user_data.get("cart", {})
    if pid in cart:
        cart[pid] = max(0, cart[pid] + delta)
        if cart[pid] == 0:
            del cart[pid]
    context.user_data["cart"] = cart
    await store_cart_cb(update, context)

async def store_removecart_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer("🗑️")
    pid = q.data.replace("s_remove_", "")
    cart = context.user_data.get("cart", {})
    cart.pop(pid, None)
    context.user_data["cart"] = cart
    await store_cart_cb(update, context)

async def store_checkout_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    context.user_data.pop("cart", None)
    kb = [[InlineKeyboardButton(st("back", lang), callback_data="s_back")]]
    await q.edit_message_text(st("checkout", lang), reply_markup=InlineKeyboardMarkup(kb))

async def store_search_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    kb = [[InlineKeyboardButton(st("back", lang), callback_data="s_back")]]
    await q.edit_message_text(st("search", lang), reply_markup=InlineKeyboardMarkup(kb))
    context.user_data["s_searching"] = True

async def store_myorders_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    kb = [[InlineKeyboardButton(st("back", lang), callback_data="s_back")]]
    await q.edit_message_text(st("myorders", lang) + "\n\n" + st("no_orders", lang), reply_markup=InlineKeyboardMarkup(kb))

async def store_order_status_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()

async def store_setstatus_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer("✅")

async def store_wa_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer("📱")

async def store_tg_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer("📨")

async def store_custom_btn_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()

async def store_back_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    await q.edit_message_text(st("welcome", lang), reply_markup=store_kb(lang, context.bot.id), parse_mode="Markdown")

async def store_addproduct_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID: return
    lang = get_lang(update.effective_user.id)
    await update.message.reply_text(st("add_product", lang))
    context.user_data["s_adding"] = "name"

async def store_products_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(update.effective_user.id)
    bot_id = context.bot.id
    conn = get_db()
    products = conn.execute("SELECT * FROM shop_data WHERE bot_id=? AND data_type='product'", (bot_id,)).fetchall()
    conn.close()
    if not products:
        await update.message.reply_text(st("no_orders", lang)); return
    text = st("products", lang) + "\n\n"
    for p in products:
        parts = p["data_key"].split("|")
        text += f"• {parts[0]} — {parts[3] if len(parts)>3 else '?'}⭐\n"
    await update.message.reply_text(text)

async def store_cart_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    class FakeQ:
        callback_query = type('', (), {'data': 's_cart', 'answer': lambda s: None, 'edit_message_text': lambda s, **k: None, 'from_user': update.effective_user, 'message': update.message})()
    await store_cart_cb(FakeQ.callback_query, context)

async def store_myorders_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(st("myorders", get_lang(update.effective_user.id)))

async def store_storeorders_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID: return
    await update.message.reply_text(st("storeorders", get_lang(update.effective_user.id)))

async def store_delete_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID: return
    await update.message.reply_text(st("deleted", get_lang(update.effective_user.id)))

async def store_settings_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID: return
    lang = get_lang(update.effective_user.id)
    kb = [
        [InlineKeyboardButton("📱 واتساب", callback_data="s_wa"), InlineKeyboardButton("📨 تلجرام", callback_data="s_tg")],
        [InlineKeyboardButton("🔘 أزرار مخصصة", callback_data="s_custom_0")],
    ]
    await update.message.reply_text(st("settings", lang), reply_markup=InlineKeyboardMarkup(kb))

async def store_setwhatsapp(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID: return
    lang = get_lang(update.effective_user.id)
    if context.args:
        save_shop(context.bot.id, "contact", "whatsapp", context.args[0])
        await update.message.reply_text("✅")
    else:
        await update.message.reply_text(st("setwa", lang))
        context.user_data["s_setwa"] = True

async def store_settelegram(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID: return
    lang = get_lang(update.effective_user.id)
    if context.args:
        save_shop(context.bot.id, "contact", "telegram", context.args[0])
        await update.message.reply_text("✅")
    else:
        await update.message.reply_text(st("settg", lang))
        context.user_data["s_settg"] = True

async def store_addbutton(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID: return
    lang = get_lang(update.effective_user.id)
    await update.message.reply_text(st("addbtn_label", lang))
    context.user_data["s_addbtn"] = "label"

async def store_buttons(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.effective_user.id != OWNER_ID: return
    lang = get_lang(update.effective_user.id)
    conn = get_db()
    buttons = conn.execute("SELECT * FROM shop_data WHERE bot_id=? AND data_type='custom_button'", (context.bot.id,)).fetchall()
    conn.close()
    if not buttons:
        await update.message.reply_text(st("no_buttons", lang)); return
    text = st("buttons", lang) + "\n\n"
    for b in buttons:
        text += f"• {b['data_key']} → {b['data_value']}\n"
    await update.message.reply_text(text)

async def store_handle_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    lang = get_lang(uid)
    text = update.message.text.strip()

    if context.user_data.get("s_adding"):
        step = context.user_data["s_adding"]
        if step == "name":
            context.user_data["s_product"] = {"name": text}
            context.user_data["s_adding"] = "category"
            await update.message.reply_text(st("add_category", lang))
        elif step == "category":
            context.user_data["s_product"]["category"] = text
            context.user_data["s_adding"] = "price"
            await update.message.reply_text(st("add_price", lang))
        elif step == "price":
            context.user_data["s_product"]["price"] = text
            context.user_data["s_adding"] = "desc"
            await update.message.reply_text(st("add_desc", lang))
        elif step == "desc":
            context.user_data["s_product"]["desc"] = text
            context.user_data["s_adding"] = "photo"
            await update.message.reply_text(st("add_photo", lang))
        return

    if context.user_data.get("s_setwa"):
        save_shop(context.bot.id, "contact", "whatsapp", text)
        context.user_data.pop("s_setwa", None)
        await update.message.reply_text("✅")
        return

    if context.user_data.get("s_settg"):
        save_shop(context.bot.id, "contact", "telegram", text)
        context.user_data.pop("s_settg", None)
        await update.message.reply_text("✅")
        return

    if context.user_data.get("s_addbtn"):
        step = context.user_data["s_addbtn"]
        if step == "label":
            context.user_data["s_btn_label"] = text
            context.user_data["s_addbtn"] = "url"
            await update.message.reply_text(st("addbtn_url", lang))
        elif step == "url":
            save_shop(context.bot.id, "custom_button", context.user_data["s_btn_label"], text)
            context.user_data.pop("s_addbtn", None)
            context.user_data.pop("s_btn_label", None)
            await update.message.reply_text(st("btn_added", lang))
        return

    if context.user_data.get("s_searching"):
        context.user_data.pop("s_searching", None)
        bot_id = context.bot.id
        conn = get_db()
        products = conn.execute("SELECT * FROM shop_data WHERE bot_id=? AND data_type='product' AND data_key LIKE ?", (bot_id, f"%{text}%")).fetchall()
        conn.close()
        if not products:
            await update.message.reply_text("❌")
            return
        result = "🔍 **النتائج:**\n\n"
        for p in products:
            parts = p["data_key"].split("|")
            result += f"• {parts[0]} — {parts[3] if len(parts)>3 else '?'}⭐\n"
        await update.message.reply_text(result, parse_mode="Markdown")

async def store_handle_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get("s_adding") == "photo":
        photo = update.message.photo[-1]
        file = await photo.get_file()
        url = file.file_path
        p = context.user_data.get("s_product", {})
        name = p.get("name", "")
        cat = p.get("category", "عام")
        desc = p.get("desc", "")
        price = p.get("price", "0")
        bot_id = context.bot.id
        key = f"{name}|{cat}|{desc}|{price}"
        save_shop(bot_id, "product", key, url)
        context.user_data.pop("s_adding", None)
        context.user_data.pop("s_product", None)
        await update.message.reply_text(st("product_added", get_lang(update.effective_user.id)))

# ===================== PROTECTION TEMPLATE =====================

async def prot_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not has_lang(uid):
        await update.effective_message.reply_text("🌐", reply_markup=lang_kb()); return
    lang = get_lang(uid)
    if lang == "ar":
        text = "🛡️ **بوت الحماية**\n\nأهلاً! أنا هنا لحماية مجموعتك.\n\n• تحذيرات • حظر • كتم\n• قواعد • ترحيب • مضاد للفيضان"
    else:
        text = "🛡️ **Protection Bot**\n\nWelcome! I protect your group.\n\n• Warnings • Ban • Mute\n• Rules • Welcome • Anti-flood"
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("⚙️ الإعدادات" if lang=="ar" else "⚙️ Settings", callback_data="p_settings")],
        [InlineKeyboardButton("🌐", callback_data="lang_ar")],
    ])
    await update.effective_message.reply_text(text, reply_markup=kb, parse_mode="Markdown")

async def prot_lang_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    lang = q.data.replace("p_lang_", "").replace("lang_", "")
    set_lang(q.from_user.id, lang)
    await q.answer("✅")
    if lang == "ar":
        text = "🛡️ **بوت الحماية**\n\nأهلاً! أنا هنا لحماية مجموعتك.\n\n• تحذيرات • حظر • كتم\n• قواعد • ترحيب • مضاد للفيضان"
    else:
        text = "🛡️ **Protection Bot**\n\nWelcome! I protect your group.\n\n• Warnings • Ban • Mute\n• Rules • Welcome • Anti-flood"
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("⚙️ الإعدادات" if lang=="ar" else "⚙️ Settings", callback_data="p_settings")],
        [InlineKeyboardButton("🌐", callback_data="lang_ar")],
    ])
    await q.edit_message_text(text, reply_markup=kb, parse_mode="Markdown")

async def prot_settings_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    kb = [
        [InlineKeyboardButton("🚫 مضاد الفيضان", callback_data="p_antiflood"),
         InlineKeyboardButton("🔗 مضاد الروابط", callback_data="p_antilink")],
        [InlineKeyboardButton(st("back", lang), callback_data="p_back")],
    ]
    text = "⚙️ **الإعدادات:**" if lang=="ar" else "⚙️ **Settings:**"
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def prot_antiflood_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer("✅")

async def prot_antilink_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer("✅")

async def prot_back_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    if lang == "ar":
        text = "🛡️ **بوت الحماية**\n\nأهلاً! أنا هنا لحماية مجموعتك.\n\n• تحذيرات • حظر • كتم\n• قواعد • ترحيب • مضاد للفيضان"
    else:
        text = "🛡️ **Protection Bot**\n\nWelcome! I protect your group.\n\n• Warnings • Ban • Mute\n• Rules • Welcome • Anti-flood"
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("⚙️ الإعدادات" if lang=="ar" else "⚙️ Settings", callback_data="p_settings")],
        [InlineKeyboardButton("🌐", callback_data="lang_ar")],
    ])
    await q.edit_message_text(text, reply_markup=kb, parse_mode="Markdown")

async def prot_warn(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.reply_to_message: return
    target = update.message.reply_to_message.from_user
    conn = get_db()
    w = conn.execute("SELECT warn_count FROM warnings WHERE bot_id=? AND user_id=? AND chat_id=?",
                     (context.bot.id, target.id, update.effective_chat.id)).fetchone()
    new_count = (w["warn_count"] + 1) if w else 1
    if w:
        conn.execute("UPDATE warnings SET warn_count=? WHERE id=?", (new_count, w["id"]))
    else:
        conn.execute("INSERT INTO warnings (bot_id,user_id,chat_id,warn_count) VALUES (?,?,?,?)",
                     (context.bot.id, target.id, update.effective_chat.id, 1))
    conn.commit(); conn.close()
    await update.message.reply_text(f"⚠️ {target.first_name} — تحذير {new_count}/3")
    if new_count >= 3:
        try:
            await context.bot.ban_chat_member(update.effective_chat.id, target.id)
            await update.message.reply_text(f"🚫 تم حظر {target.first_name}")
        except: pass

async def prot_ban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.reply_to_message: return
    try:
        await context.bot.ban_chat_member(update.effective_chat.id, update.message.reply_to_message.from_user.id)
        await update.message.reply_text("🚫")
    except: pass

async def prot_unban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args: return
    try:
        await context.bot.unban_chat_member(update.effective_chat.id, int(context.args[0]))
        await update.message.reply_text("✅")
    except: pass

async def prot_mute(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.reply_to_message: return
    try:
        from telegram import ChatPermissions
        await context.bot.restrict_chat_member(update.effective_chat.id, update.message.reply_to_message.from_user.id, ChatPermissions(can_send_messages=False))
        await update.message.reply_text("🔇")
    except: pass

async def prot_unmute(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.reply_to_message: return
    try:
        from telegram import ChatPermissions
        await context.bot.restrict_chat_member(update.effective_chat.id, update.message.reply_to_message.from_user.id, ChatPermissions(can_send_messages=True))
        await update.message.reply_text("🔊")
    except: pass

async def prot_rules(update: Update, context: ContextTypes.DEFAULT_TYPE):
    conn = get_db()
    r = conn.execute("SELECT data_value FROM shop_data WHERE bot_id=? AND data_type='group' AND data_key='rules'", (context.bot.id,)).fetchone()
    conn.close()
    text = r["data_value"] if r else "📋 لا توجد قواعد."
    await update.message.reply_text(text)

async def prot_setrules(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args: return
    rules = " ".join(context.args)
    save_shop(context.bot.id, "group", "rules", rules)
    await update.message.reply_text("✅")

async def prot_welcome(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("👋 الترحيب مفعّل.")

async def prot_setwelcome(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args: return
    save_shop(context.bot.id, "group", "welcome", " ".join(context.args))
    await update.message.reply_text("✅")

async def prot_settings(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("⚙️")

async def prot_scan_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text: return
    text = update.message.text.lower()
    suspicious = ["http://", "https://", "t.me/", "bit.ly", "tinyurl"]
    for s in suspicious:
        if s in text:
            try:
                await update.message.delete()
                await update.message.reply_text("⚠️ تم حذف رابط مشبوه.")
            except: pass
            break

# ===================== PUBLISHER TEMPLATE =====================

async def pub_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(update.effective_user.id)
    if lang == "ar":
        text = "📢 **بوت النشر التلقائي**\n\nأهلاً! أرسل رسائلي لقنواتك تلقائياً.\n\n/addchannel — إضافة قناة\n/channels — القنوات\n/post — نشر\n/stats — إحصائيات"
    else:
        text = "📢 **Auto Publisher Bot**\n\nWelcome! I auto-post to your channels.\n\n/addchannel — Add channel\n/channels — Channels\n/post — Post\n/stats — Stats"
    await update.effective_message.reply_text(text, parse_mode="Markdown")

async def pub_lang_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    lang = q.data.replace("u_lang_", "").replace("lang_", "")
    set_lang(q.from_user.id, lang)
    await q.answer("✅")
    if lang == "ar":
        text = "📢 **بوت النشر التلقائي**\n\nأهلاً! أرسل رسائلي لقنواتك تلقائياً.\n\n/addchannel — إضافة قناة\n/channels — القنوات\n/post — نشر\n/stats — إحصائيات"
    else:
        text = "📢 **Auto Publisher Bot**\n\nWelcome! I auto-post to your channels.\n\n/addchannel — Add channel\n/channels — Channels\n/post — Post\n/stats — Stats"
    await q.edit_message_text(text, parse_mode="Markdown")

async def pub_addchannel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args: return
    save_shop(context.bot.id, "channel", context.args[0], "active")
    await update.message.reply_text(f"✅ {context.args[0]}")

async def pub_channels(update: Update, context: ContextTypes.DEFAULT_TYPE):
    conn = get_db()
    chs = conn.execute("SELECT * FROM shop_data WHERE bot_id=? AND data_type='channel'", (context.bot.id,)).fetchall()
    conn.close()
    if not chs:
        await update.message.reply_text("لا توجد قنوات."); return
    text = "📢 **القنوات:**\n\n"
    for c in chs:
        text += f"• {c['data_key']}\n"
    await update.message.reply_text(text, parse_mode="Markdown")

async def pub_removechannel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args: return
    conn = get_db()
    conn.execute("DELETE FROM shop_data WHERE bot_id=? AND data_type='channel' AND data_key=?", (context.bot.id, context.args[0]))
    conn.commit(); conn.close()
    await update.message.reply_text("🗑️")

async def pub_post(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args: return
    msg = " ".join(context.args)
    conn = get_db()
    chs = conn.execute("SELECT data_key FROM shop_data WHERE bot_id=? AND data_type='channel'", (context.bot.id,)).fetchall()
    conn.close()
    count = 0
    for c in chs:
        try:
            await context.bot.send_message(chat_id=c["data_key"], text=msg)
            count += 1
        except: pass
    await update.message.reply_text(f"✅ تم النشر في {count} قناة")

async def pub_schedule(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("⏰")

async def pub_stats(update: Update, context: ContextTypes.DEFAULT_TYPE):
    conn = get_db()
    count = conn.execute("SELECT COUNT(*) as c FROM shop_data WHERE bot_id=? AND data_type='channel'", (context.bot.id,)).fetchone()["c"]
    conn.close()
    await update.message.reply_text(f"📊 القنوات: {count}")

async def pub_back_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await pub_start(update, context)

async def pub_handle_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    pass

# ===================== LIBRARY TEMPLATE =====================

async def lib_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(update.effective_user.id)
    if lang == "ar":
        text = "📚 **مكتبة الملفات**\n\nأهلاً! تصفح الملفات.\n\n/addfile — إضافة ملف\n/files — الملفات\n/search — بحث"
    else:
        text = "📚 **File Library**\n\nWelcome! Browse files.\n\n/addfile — Add file\n/files — Files\n/search — Search"
    await update.effective_message.reply_text(text, parse_mode="Markdown")

async def lib_lang_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    lang = q.data.replace("l_lang_", "").replace("lang_", "")
    set_lang(q.from_user.id, lang)
    await q.answer("✅")
    if lang == "ar":
        text = "📚 **مكتبة الملفات**\n\nأهلاً! تصفح الملفات.\n\n/addfile — إضافة ملف\n/files — الملفات\n/search — بحث"
    else:
        text = "📚 **File Library**\n\nWelcome! Browse files.\n\n/addfile — Add file\n/files — Files\n/search — Search"
    await q.edit_message_text(text, parse_mode="Markdown")

async def lib_addfile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("📎 أرسل الملف:")

async def lib_files(update: Update, context: ContextTypes.DEFAULT_TYPE):
    conn = get_db()
    files = conn.execute("SELECT * FROM shop_data WHERE bot_id=? AND data_type='file'", (context.bot.id,)).fetchall()
    conn.close()
    if not files:
        await update.message.reply_text("لا توجد ملفات."); return
    text = "📚 **الملفات:**\n\n"
    kb = []
    for f in files:
        text += f"• {f['data_key']}\n"
        kb.append([InlineKeyboardButton(f["data_key"], callback_data=f"l_file_{f['id']}")])
    await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def lib_search(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args: return
    query = " ".join(context.args)
    conn = get_db()
    files = conn.execute("SELECT * FROM shop_data WHERE bot_id=? AND data_type='file' AND data_key LIKE ?", (context.bot.id, f"%{query}%")).fetchall()
    conn.close()
    if not files:
        await update.message.reply_text("❌"); return
    text = "🔍 **النتائج:**\n\n"
    for f in files:
        text += f"• {f['data_key']}\n"
    await update.message.reply_text(text, parse_mode="Markdown")

async def lib_deletefile(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args: return
    conn = get_db()
    conn.execute("DELETE FROM shop_data WHERE bot_id=? AND data_type='file' AND data_key=?", (context.bot.id, context.args[0]))
    conn.commit(); conn.close()
    await update.message.reply_text("🗑️")

async def lib_file_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    fid = int(q.data.replace("l_file_", ""))
    conn = get_db()
    f = conn.execute("SELECT * FROM shop_data WHERE id=?", (fid,)).fetchone()
    conn.close()
    if f:
        try:
            await context.bot.send_document(chat_id=q.message.chat_id, document=f["data_value"], caption=f["data_key"])
        except:
            await q.message.reply_text(f"📎 {f['data_key']}")

async def lib_category_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()

async def lib_back_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    await lib_start(update, context)

async def lib_handle_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    pass

async def lib_handle_doc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    doc = update.message.document
    file = await doc.get_file()
    save_shop(context.bot.id, "file", doc.file_name or "file", file.file_path)
    await update.message.reply_text(f"✅ {doc.file_name}")

# ===================== ADS TEMPLATE =====================

async def ads_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(update.effective_user.id)
    if lang == "ar":
        text = "💰 **الإعلانات المدفوعة**\n\nأهلاً! اشترِ إعلانك في القنوات.\n\n/addchannel — إضافة قناة\n/buyad — شراء إعلان\n/myads — إعلاناتي"
    else:
        text = "💰 **Paid Ads**\n\nWelcome! Buy your ad in channels.\n\n/addchannel — Add channel\n/buyad — Buy ad\n/myads — My ads"
    await update.effective_message.reply_text(text, parse_mode="Markdown")

async def ads_lang_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    lang = q.data.replace("d_lang_", "").replace("lang_", "")
    set_lang(q.from_user.id, lang)
    await q.answer("✅")
    if lang == "ar":
        text = "💰 **الإعلانات المدفوعة**\n\nأهلاً! اشترِ إعلانك في القنوات.\n\n/addchannel — إضافة قناة\n/buyad — شراء إعلان\n/myads — إعلاناتي"
    else:
        text = "💰 **Paid Ads**\n\nWelcome! Buy your ad in channels.\n\n/addchannel — Add channel\n/buyad — Buy ad\n/myads — My ads"
    await q.edit_message_text(text, parse_mode="Markdown")

async def ads_addchannel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args: return
    save_shop(context.bot.id, "ad_channel", context.args[0], "active")
    await update.message.reply_text(f"✅ {context.args[0]}")

async def ads_channels(update: Update, context: ContextTypes.DEFAULT_TYPE):
    conn = get_db()
    chs = conn.execute("SELECT * FROM shop_data WHERE bot_id=? AND data_type='ad_channel'", (context.bot.id,)).fetchall()
    conn.close()
    if not chs:
        await update.message.reply_text("لا توجد قنوات."); return
    text = "💰 **القنوات:**\n\n"
    for c in chs:
        text += f"• {c['data_key']}\n"
    await update.message.reply_text(text, parse_mode="Markdown")

async def ads_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("💰 الأسعار:\n• يوم: 50⭐\n• أسبوع: 300⭐\n• شهر: 1000⭐")

async def ads_buyad(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("📝 أرسل نص الإعلان:")

async def ads_myads(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("📋 إعلاناتي:")

async def ads_approve(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.args: return
    await update.message.reply_text(f"✅ {context.args[0]}")

async def ads_back_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    await ads_start(update, context)

async def ads_handle_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    pass

# ===================== QURAN AUDIO =====================
RECITERS = {
    "alafasy": "ar.alafasy",
    "abdulbasit": "ar.abdulbasitmurattal",
    "maher": "ar.mahermuaiqly",
    "saood": "ar.saoodshuraym",
}
RECITERS_NAMES = {
    "alafasy": "مشاري العفاسي 🎙️",
    "abdulbasit": "عبد الباسط 🎙️",
    "maher": "ماهر المعيقلي 🎙️",
    "saood": "سعد الغامدي 🎙️",
}
RECITERS_FOLDERS = {
    "alafasy": "Alafasy_128kbps",
    "abdulbasit": "Abdul_Basit_Murattal_192kbps",
    "maher": "MaherAlMuaiqly128kbps",
    "saood": "Saood_ash-Shuraym_128kbps",
}

def quran_audio_kb(lang, surah=1, ayah=1, gnum=1):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔊 استمع للآية" if lang=="ar" else "🔊 Listen Ayah",
            callback_data=f"q_audio_{surah}_{ayah}_{gnum}")],
        [InlineKeyboardButton("🎧 استمع للسورة" if lang=="ar" else "🎧 Listen Surah",
            callback_data=f"q_suraudio_{surah}")],
        [InlineKeyboardButton("🎙️ العفاسي", callback_data="q_rec_alafasy"),
         InlineKeyboardButton("🎙️ عبد الباسط", callback_data="q_rec_abdulbasit")],
        [InlineKeyboardButton("🎙️ ماهر المعيقلي", callback_data="q_rec_maher"),
         InlineKeyboardButton("🎙️ سعد الغامدي", callback_data="q_rec_saood")],
        [InlineKeyboardButton("🔙", callback_data="q_back")],
    ])

async def quran_ayah_audio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    parts = q.data.split("_")
    surah, ayah, gnum = int(parts[2]), int(parts[3]), int(parts[4])
    rec = context.user_data.get("reciter", "alafasy")
    url = f"https://cdn.islamic.network/quran/audio/128/{RECITERS[rec]}/{gnum}.mp3"
    await q.message.reply_audio(audio=url, caption=f"🔊 الآية {surah}:{ayah}\n🎙️ {RECITERS_NAMES[rec]}")

async def quran_surah_audio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    surah = int(q.data.split("_")[2])
    rec = context.user_data.get("reciter", "alafasy")
    folder = RECITERS_FOLDERS.get(rec, "Alafasy_128kbps")
    url = f"https://everyayah.com/data/{folder}/{surah:03d}001.mp3"
    await q.message.reply_audio(audio=url, caption=f"🎧 سورة {surah}\n🎙️ {RECITERS_NAMES[rec]}")

async def quran_pick_reciter(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    key = q.data.replace("q_rec_", "")
    context.user_data["reciter"] = key
    await q.edit_message_text(
        f"✅ القارئ: {RECITERS_NAMES[key]}\n🎧 اختر آية أو سورة للاستماع",
        reply_markup=quran_audio_kb("ar")
    )

async def quran_audio_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.message.reply_text("🎵 اختر ما تريد:", reply_markup=quran_audio_kb("ar"))

# ===================== QURAN TEMPLATE =====================

QURAN_API = "https://api.alquran.cloud/v1"

SURAHS = [
    (1,"الفاتحة","Al-Fatihah","The Opening",7),(2,"البقرة","Al-Baqarah","The Cow",286),
    (3,"آل عمران","Aal-Imran","Family of Imran",200),(4,"النساء","An-Nisa","The Women",176),
    (5,"المائدة","Al-Ma'idah","The Table",120),(6,"الأنعام","Al-An'am","The Cattle",165),
    (7,"الأعراف","Al-A'raf","The Heights",206),(8,"الأنفال","Al-Anfal","Spoils of War",75),
    (9,"التوبة","At-Tawbah","The Repentance",129),(10,"يونس","Yunus","Jonah",109),
    (11,"هود","Hud","Hud",123),(12,"يوسف","Yusuf","Joseph",111),
    (13,"الرعد","Ar-Ra'd","The Thunder",43),(14,"إبراهيم","Ibrahim","Abraham",52),
    (15,"الحجر","Al-Hijr","The Rocky Tract",99),(16,"النحل","An-Nahl","The Bee",128),
    (17,"الإسراء","Al-Isra","The Night Journey",111),(18,"الكهف","Al-Kahf","The Cave",110),
    (19,"مريم","Maryam","Mary",98),(20,"طه","Ta-Ha","Ta-Ha",135),
    (21,"الأنبياء","Al-Anbiya","The Prophets",112),(22,"الحج","Al-Hajj","The Pilgrimage",78),
    (23,"المؤمنون","Al-Mu'minun","The Believers",118),(24,"النور","An-Nur","The Light",64),
    (25,"الفرقان","Al-Furqan","The Criterion",77),(26,"الشعراء","Ash-Shu'ara","The Poets",227),
    (27,"النمل","An-Naml","The Ant",93),(28,"القصص","Al-Qasas","The Stories",88),
    (29,"العنكبوت","Al-'Ankabut","The Spider",69),(30,"الروم","Ar-Rum","The Romans",60),
    (31,"لقمان","Luqman","Luqman",34),(32,"السجدة","As-Sajdah","The Prostration",30),
    (33,"الأحزاب","Al-Ahzab","The Combined Forces",73),(34,"سبأ","Saba","Sheba",54),
    (35,"فاطر","Fatir","Originator",45),(36,"يس","Ya-Sin","Ya Sin",83),
    (37,"الصافات","As-Saffat","Those Who Set The Ranks",182),(38,"ص","Sad","The Letter Sad",88),
    (39,"الزمر","Az-Zumar","The Troops",75),(40,"غافر","Ghafir","The Forgiver",85),
    (41,"فصلت","Fussilat","Explained in Detail",54),(42,"الشورى","Ash-Shura","The Consultation",53),
    (43,"الزخرف","Az-Zukhruf","The Ornaments of Gold",89),(44,"الدخان","Ad-Dukhan","The Smoke",59),
    (45,"الجاثية","Al-Jathiyah","The Crouching",37),(46,"الأحقاف","Al-Ahqaf","Wind-Curved Sandhills",35),
    (47,"محمد","Muhammad","Muhammad",38),(48,"الفتح","Al-Fath","The Victory",29),
    (49,"الحجرات","Al-Hujurat","The Rooms",18),(50,"ق","Qaf","The Letter Qaf",45),
    (51,"الذاريات","Adh-Dhariyat","The Winnowing Winds",60),(52,"الطور","At-Tur","The Mount",49),
    (53,"النجم","An-Najm","The Star",62),(54,"القمر","Al-Qamar","The Moon",55),
    (55,"الرحمن","Ar-Rahman","The Beneficent",78),(56,"الواقعة","Al-Waqi'ah","The Inevitable",96),
    (57,"الحديد","Al-Hadid","The Iron",29),(58,"المجادلة","Al-Mujadila","The Pleading Woman",22),
    (59,"الحشر","Al-Hashr","The Exile",24),(60,"الممتحنة","Al-Mumtahanah","She to be Examined",13),
    (61,"الصف","As-Saff","The Ranks",14),(62,"الجمعة","Al-Jumu'ah","The Congregation",11),
    (63,"المنافقون","Al-Munafiqun","The Hypocrites",11),(64,"التغابن","At-Taghabun","Mutual Disillusion",18),
    (65,"الطلاق","At-Talaq","The Divorce",12),(66,"التحريم","At-Tahrim","The Prohibition",12),
    (67,"الملك","Al-Mulk","The Sovereignty",30),(68,"القلم","Al-Qalam","The Pen",52),
    (69,"الحاقة","Al-Haqqah","The Reality",52),(70,"المعارج","Al-Ma'arij","The Ascending Stairways",44),
    (71,"نوح","Nuh","Noah",28),(72,"الجن","Al-Jinn","The Jinn",28),
    (73,"المزمل","Al-Muzzammil","The Enshrouded One",20),(74,"المدثر","Al-Muddaththir","The Cloaked One",56),
    (75,"القيامة","Al-Qiyamah","The Resurrection",40),(76,"الإنسان","Al-Insan","The Man",31),
    (77,"المرسلات","Al-Mursalat","The Emissaries",50),(78,"النبأ","An-Naba","The Tidings",40),
    (79,"النازعات","An-Nazi'at","Those Who Drag Forth",46),(80,"عبس","'Abasa","He Frowned",42),
    (81,"التكوير","At-Takwir","The Overthrowing",29),(82,"الإنفطار","Al-Infitar","The Cleaving",19),
    (83,"المطففين","Al-Mutaffifin","Defrauding",36),(84,"الإنشقاق","Al-Inshiqaq","The Sundering",25),
    (85,"البروج","Al-Buruj","Mansions of the Stars",22),(86,"الطارق","At-Tariq","The Nightcomer",17),
    (87,"الأعلى","Al-A'la","The Most High",19),(88,"الغاشية","Al-Ghashiyah","The Overwhelming",26),
    (89,"الفجر","Al-Fajr","The Dawn",30),(90,"البلد","Al-Balad","The City",20),
    (91,"الشمس","Ash-Shams","The Sun",15),(92,"الليل","Al-Layl","The Night",21),
    (93,"الضحى","Ad-Duha","The Morning Hours",11),(94,"الشرح","Ash-Sharh","The Relief",8),
    (95,"التين","At-Tin","The Fig",8),(96,"العلق","Al-'Alaq","The Clot",19),
    (97,"القدر","Al-Qadr","The Power",5),(98,"البينة","Al-Bayyinah","The Proof",8),
    (99,"الزلزلة","Az-Zalzalah","The Earthquake",8),(100,"العاديات","Al-'Adiyat","The Courser",11),
    (101,"القارعة","Al-Qari'ah","The Calamity",11),(102,"التكاثر","At-Takathur","The Rivalry",8),
    (103,"العصر","Al-'Asr","The Declining Day",3),(104,"الهمزة","Al-Humazah","The Traducer",9),
    (105,"الفيل","Al-Fil","The Elephant",5),(106,"قريش","Quraysh","Quraysh",4),
    (107,"الماعون","Al-Ma'un","Small Kindnesses",7),(108,"الكوثر","Al-Kawthar","The Abundance",3),
    (109,"الكافرون","Al-Kafirun","The Disbelievers",6),(110,"النصر","An-Nasr","The Victory",3),
    (111,"المسد","Al-Masad","The Palm Fiber",5),(112,"الإخلاص","Al-Ikhlas","The Sincerity",4),
    (113,"الفلق","Al-Falaq","The Daybreak",5),(114,"الناس","An-Nas","Mankind",6),
]

async def quran_fetch_ayah(surah, ayah):
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            r1 = await client.get(f"{QURAN_API}/ayah/{surah}:{ayah}/quran-uthmani")
            r2 = await client.get(f"{QURAN_API}/ayah/{surah}:{ayah}/en.sahih")
            r3 = await client.get(f"{QURAN_API}/ayah/{surah}:{ayah}/en.transliteration")
            arabic = r1.json().get("data",{}).get("text","") if r1.status_code==200 else ""
            trans = r2.json().get("data",{}).get("text","") if r2.status_code==200 else ""
            translit = r3.json().get("data",{}).get("text","") if r3.status_code==200 else ""
            return arabic, trans, translit
    except:
        return "", "", ""

def quran_ayah_display(arabic, trans, translit, surah, ayah, lang):
    info = SURAHS[surah-1] if surah <= 114 else (surah,"","","",0)
    if lang == "ar":
        text = f"📖 **{info[1]}** — الآية {ayah}\n\n"
    else:
        text = f"📖 **{info[2]}** ({info[3]}) — Verse {ayah}\n\n"
    text += f"**العربي:**\n{arabic}\n\n"
    text += f"**Translation:**\n{trans}\n\n"
    text += f"**Pronunciation:**\n{translit}\n\n"
    text += f"🔗 {surah}:{ayah}"
    return text

def quran_main_kb(lang, surah=1, ayah=1):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📖 السور" if lang=="ar" else "📖 Surahs", callback_data="q_surahs"),
         InlineKeyboardButton("🔍 بحث" if lang=="ar" else "🔍 Search", callback_data="q_search")],
        [InlineKeyboardButton("⏪ السابق" if lang=="ar" else "⏪ Prev", callback_data=f"q_prev_{surah}_{ayah}"),
         InlineKeyboardButton(f"{surah}:{ayah}", callback_data="q_jump"),
         InlineKeyboardButton("التالي ⏩" if lang=="ar" else "Next ⏩", callback_data=f"q_next_{surah}_{ayah}")],
        [InlineKeyboardButton("⚡ جزء عم" if lang=="ar" else "⚡ Juz Amma", callback_data="q_juzamma"),
         InlineKeyboardButton("🌙 الأجزاء" if lang=="ar" else "🌙 Juz", callback_data="q_juz")],
        [InlineKeyboardButton("🎵 الصوت" if lang=="ar" else "🎵 Audio", callback_data="q_audio_menu")],
    ])

async def quran_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    conn = get_db()
    conn.execute("INSERT OR IGNORE INTO customers (user_id,username,first_name) VALUES (?,?,?)",
                 (uid, update.effective_user.username, update.effective_user.first_name))
    conn.commit(); conn.close()
    if not has_lang(uid):
        await update.effective_message.reply_text("🌐 اختر اللغة / Select Language:", reply_markup=lang_kb())
        return
    lang = get_lang(uid)
    text = "📖 **القرآن الكريم**\n\nمرحباً! اختر من القائمة:" if lang=="ar" else "📖 **The Holy Quran**\n\nWelcome! Choose from menu:"
    await update.effective_message.reply_text(text, reply_markup=quran_main_kb(lang), parse_mode="Markdown")

async def quran_lang_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    lang = q.data.replace("q_lang_", "").replace("lang_", "")
    set_lang(q.from_user.id, lang)
    await q.answer("✅")
    text = "📖 **القرآن الكريم**\n\nمرحباً! اختر من القائمة:" if lang=="ar" else "📖 **The Holy Quran**\n\nWelcome! Choose from menu:"
    await q.edit_message_text(text, reply_markup=quran_main_kb(lang), parse_mode="Markdown")

async def quran_changelang(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    await q.edit_message_text("🌐 اختر اللغة / Select Language:", reply_markup=lang_kb())

async def quran_surahs_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    pages = context.user_data.get("q_page", 0)
    start = pages * 20; end = start + 20
    items = SURAHS[start:end]
    kb = []
    for num, ar, en, trans, ayat in items:
        label = f"{num}. {ar} ({ayat})" if lang=="ar" else f"{num}. {en} ({ayat})"
        kb.append([InlineKeyboardButton(label, callback_data=f"q_surah_{num}")])
    nav = []
    if pages > 0: nav.append(InlineKeyboardButton("◀️", callback_data=f"q_page_{pages-1}"))
    nav.append(InlineKeyboardButton(f"{pages+1}/6", callback_data="noop"))
    if end < len(SURAHS): nav.append(InlineKeyboardButton("▶️", callback_data=f"q_page_{pages+1}"))
    kb.append(nav)
    kb.append([InlineKeyboardButton("🔙", callback_data="q_back")])
    text = "📖 **السور:**" if lang=="ar" else "📖 **Surahs:**"
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def quran_page_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    context.user_data["q_page"] = int(q.data.replace("q_page_", ""))
    await quran_surahs_cb(update, context)

async def quran_surah_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    surah = int(q.data.replace("q_surah_", ""))
    lang = get_lang(q.from_user.id)
    context.user_data["q_surah"] = surah
    context.user_data["q_ayah"] = 1
    arabic, trans, translit = await quran_fetch_ayah(surah, 1)
    if not arabic:
        await q.edit_message_text("⚠️"); return
    text = quran_ayah_display(arabic, trans, translit, surah, 1, lang)
    await q.edit_message_text(text, reply_markup=quran_main_kb(lang, surah, 1), parse_mode="Markdown")

async def quran_next_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    parts = q.data.split("_")
    surah = int(parts[2]); ayah = int(parts[3])
    info = SURAHS[surah-1] if surah <= 114 else (surah,"","","",0)
    ayah += 1
    if ayah > info[4]:
        if surah < 114: surah += 1; ayah = 1
        else: ayah = info[4]
    lang = get_lang(q.from_user.id)
    arabic, trans, translit = await quran_fetch_ayah(surah, ayah)
    if not arabic: await q.edit_message_text("⚠️"); return
    text = quran_ayah_display(arabic, trans, translit, surah, ayah, lang)
    await q.edit_message_text(text, reply_markup=quran_main_kb(lang, surah, ayah), parse_mode="Markdown")

async def quran_prev_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    parts = q.data.split("_")
    surah = int(parts[2]); ayah = int(parts[3])
    ayah -= 1
    if ayah < 1:
        if surah > 1:
            surah -= 1
            ayah = SURAHS[surah-1][4]
        else: ayah = 1
    lang = get_lang(q.from_user.id)
    arabic, trans, translit = await quran_fetch_ayah(surah, ayah)
    if not arabic: await q.edit_message_text("⚠️"); return
    text = quran_ayah_display(arabic, trans, translit, surah, ayah, lang)
    await q.edit_message_text(text, reply_markup=quran_main_kb(lang, surah, ayah), parse_mode="Markdown")

async def quran_jump_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    text = "📝 أرسل رقم السورة:الآية (مثال: 2:255)" if lang=="ar" else "📝 Send surah:ayah (e.g. 2:255)"
    await q.edit_message_text(text)
    context.user_data["q_jumping"] = True

async def quran_search_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    text = "🔍 أرسل كلمة للبحث:" if lang=="ar" else "🔍 Send keyword to search:"
    await q.edit_message_text(text)
    context.user_data["q_searching"] = True

async def quran_show_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    parts = q.data.split("_")
    surah = int(parts[2]); ayah = int(parts[3])
    lang = get_lang(q.from_user.id)
    arabic, trans, translit = await quran_fetch_ayah(surah, ayah)
    if not arabic: await q.edit_message_text("⚠️"); return
    text = quran_ayah_display(arabic, trans, translit, surah, ayah, lang)
    await q.edit_message_text(text, reply_markup=quran_main_kb(lang, surah, ayah), parse_mode="Markdown")

async def quran_juzamma_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    juzamma = [s for s in SURAHS if s[0] >= 78]
    kb = []
    for num, ar, en, trans, ayat in juzamma:
        label = f"{num}. {ar} ({ayat})" if lang=="ar" else f"{num}. {en} ({ayat})"
        kb.append([InlineKeyboardButton(label, callback_data=f"q_surah_{num}")])
    kb.append([InlineKeyboardButton("🔙", callback_data="q_back")])
    text = "⚡ **جزء عم:**" if lang=="ar" else "⚡ **Juz Amma:**"
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def quran_juz_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    starts = [1,2,2,3,4,5,6,7,8,9,11,12,15,17,18,21,23,25,27,29,33,36,39,41,45,51,58,67,78,87]
    kb = []
    for i in range(1, 31):
        kb.append([InlineKeyboardButton(f"🌙 الجزء {i}" if lang=="ar" else f"🌙 Juz {i}", callback_data=f"q_surah_{starts[i-1]}")])
    kb.append([InlineKeyboardButton("🔙", callback_data="q_back")])
    text = "🌙 **الأجزاء:**" if lang=="ar" else "🌙 **Juz:**"
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def quran_back_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    text = "📖 **القرآن الكريم**\n\nمرحباً! اختر من القائمة:" if lang=="ar" else "📖 **The Holy Quran**\n\nWelcome! Choose from menu:"
    await q.edit_message_text(text, reply_markup=quran_main_kb(lang), parse_mode="Markdown")

async def quran_handle_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get("q_jumping"):
        context.user_data["q_jumping"] = False
        lang = get_lang(update.effective_user.id)
        try:
            surah, ayah = map(int, update.message.text.strip().split(":"))
            info = SURAHS[surah-1]
            if ayah < 1 or ayah > info[4]: raise ValueError
        except:
            await update.message.reply_text("❌"); return
        arabic, trans, translit = await quran_fetch_ayah(surah, ayah)
        if not arabic: await update.message.reply_text("⚠️"); return
        text = quran_ayah_display(arabic, trans, translit, surah, ayah, lang)
        await update.message.reply_text(text, reply_markup=quran_main_kb(lang, surah, ayah), parse_mode="Markdown")
        return

    if context.user_data.get("q_searching"):
        context.user_data["q_searching"] = False
        lang = get_lang(update.effective_user.id)
        query = update.message.text.strip()
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                r = await client.get(f"{QURAN_API}/search/{query}/all/en")
                data = r.json()
                matches = data.get("data",{}).get("matches",[])[:10]
        except:
            matches = []
        if not matches:
            await update.message.reply_text("❌"); return
        text = "🔍 **النتائج:**\n\n"
        kb = []
        for m in matches:
            s = m.get("surah",{})
            sn = s.get("number",0); an = m.get("numberInSurah",1)
            text += f"• {sn}:{an} — {s.get('name','')}\n"
            kb.append([InlineKeyboardButton(f"{sn}:{an}", callback_data=f"q_show_{sn}_{an}")])
        kb.append([InlineKeyboardButton("🔙", callback_data="q_back")])
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

# ===================== ANTI-SCAM TEMPLATE =====================

def init_anti_db():
    conn = get_db()
    conn.execute("""CREATE TABLE IF NOT EXISTS scammers (
        id INTEGER PRIMARY KEY AUTOINCREMENT, bot_id INTEGER,
        reported_username TEXT, reporter_id INTEGER,
        reason TEXT, status TEXT DEFAULT 'pending',
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS suspicious_links (
        id INTEGER PRIMARY KEY AUTOINCREMENT, bot_id INTEGER,
        link TEXT, report_count INTEGER DEFAULT 1,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS user_ratings (
        id INTEGER PRIMARY KEY AUTOINCREMENT, bot_id INTEGER,
        rater_id INTEGER, rated_username TEXT, rating INTEGER,
        comment TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS warnings (
        id INTEGER PRIMARY KEY AUTOINCREMENT, bot_id INTEGER,
        user_id INTEGER, chat_id INTEGER, warn_count INTEGER DEFAULT 0)""")
    conn.commit(); conn.close()

SUSPICIOUS_PATTERNS = [
    "bit.ly", "tinyurl", "t.me/joinchat", "t.me/+",
    "free money", "اربح", "مجاني", "خصم", "هدية",
    "click here", "اضغط هنا", "حساب موثق", "مليونير",
    "استثمار", "ربح سريع", "دخل إضافي",
    "telegram.me", "wa.me", "gov-sa", "paypal-verify",
    "bank-saudi", "stc-pay", "أبشر", "نفاذ",
]

def is_suspicious(text):
    text_lower = text.lower()
    return [p for p in SUSPICIOUS_PATTERNS if p.lower() in text_lower]

def anti_kb(lang, uid):
    kb = [
        [InlineKeyboardButton("🚨 بلاغ عن نصاب" if lang=="ar" else "🚨 Report Scammer", callback_data="a_report"),
         InlineKeyboardButton("🔍 فحص مستخدم" if lang=="ar" else "🔍 Check User", callback_data="a_check")],
        [InlineKeyboardButton("⚠️ روابط مشبوهة" if lang=="ar" else "⚠️ Suspicious Links", callback_data="a_links"),
         InlineKeyboardButton("📊 التقييمات" if lang=="ar" else "📊 Ratings", callback_data="a_ratings")],
        [InlineKeyboardButton("🛡️ نصائح الأمان" if lang=="ar" else "🛡️ Safety Tips", callback_data="a_tips"),
         InlineKeyboardButton("📋 قاعدة البيانات" if lang=="ar" else "📋 Database", callback_data="a_database")],
    ]
    if uid == OWNER_ID:
        kb.append([InlineKeyboardButton("👑 لوحة الإدارة" if lang=="ar" else "👑 Admin Panel", callback_data="a_admin")])
    kb.append([InlineKeyboardButton("🌐 " + ("تغيير اللغة" if lang=="ar" else "Change Language"), callback_data="a_changelang")])
    return InlineKeyboardMarkup(kb)

async def anti_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    init_anti_db()
    if not has_lang(uid):
        await update.effective_message.reply_text("🌐", reply_markup=lang_kb()); return
    lang = get_lang(uid)
    if lang == "ar":
        text = "🚫 **مكافحة النصب والاحتيال**\n\nمرحباً! أنا هنا لحمايتك.\n\n• بلاغ عن نصاب\n• فحص أي مستخدم\n• كشف الروابط المشبوهة\n• نصائح أمان"
    else:
        text = "🚫 **Anti-Scam Protection**\n\nWelcome! I protect you.\n\n• Report scammers\n• Check any user\n• Detect suspicious links\n• Safety tips"
    await update.effective_message.reply_text(text, reply_markup=anti_kb(lang, uid), parse_mode="Markdown")

async def anti_lang_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    lang = q.data.replace("a_lang_", "").replace("lang_", "")
    set_lang(q.from_user.id, lang)
    await q.answer("✅")
    if lang == "ar":
        text = "🚫 **مكافحة النصب والاحتيال**\n\nمرحباً! أنا هنا لحمايتك.\n\n• بلاغ عن نصاب\n• فحص أي مستخدم\n• كشف الروابط المشبوهة\n• نصائح أمان"
    else:
        text = "🚫 **Anti-Scam Protection**\n\nWelcome! I protect you.\n\n• Report scammers\n• Check any user\n• Detect suspicious links\n• Safety tips"
    await q.edit_message_text(text, reply_markup=anti_kb(lang, q.from_user.id), parse_mode="Markdown")

async def anti_changelang(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    await q.edit_message_text("🌐", reply_markup=lang_kb())

async def anti_report_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    text = "🚨 **بلاغ عن نصاب**\n\nأرسل:\n1. يوزر النصاب (بدون @)\n2. سبب البلاغ\n\nمثال: `احتيال — طلب مبالغ`" if lang=="ar" else "🚨 **Report Scammer**\n\nSend:\n1. Username (no @)\n2. Reason\n\nExample: `Fraud — asked money`"
    kb = [[InlineKeyboardButton("🔙", callback_data="a_back")]]
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")
    context.user_data["a_reporting"] = True

async def anti_check_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    text = "🔍 أرسل يوزر المستخدم (بدون @):" if lang=="ar" else "🔍 Send username (no @):"
    kb = [[InlineKeyboardButton("🔙", callback_data="a_back")]]
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb))
    context.user_data["a_checking"] = True

async def anti_links_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    conn = get_db()
    links = conn.execute("SELECT * FROM suspicious_links WHERE bot_id=? ORDER BY report_count DESC LIMIT 10", (context.bot.id,)).fetchall()
    conn.close()
    kb = [[InlineKeyboardButton("🔙", callback_data="a_back")]]
    if not links:
        text = "⚠️ لا توجد روابط مشبوهة." if lang=="ar" else "⚠️ No suspicious links."
    else:
        text = "⚠️ **الروابط المشبوهة:**\n\n" if lang=="ar" else "⚠️ **Suspicious Links:**\n\n"
        for l in links:
            text += f"🔗 {l['link']} ({l['report_count']}x)\n"
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def anti_ratings_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    text = "📊 لتقييم مستخدم أرسل:\n`قيّم @username 5 تعليق`" if lang=="ar" else "📊 To rate a user send:\n`rate @username 5 comment`"
    kb = [[InlineKeyboardButton("🔙", callback_data="a_back")]]
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def anti_tips_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    kb = [[InlineKeyboardButton("🔙", callback_data="a_back")]]
    if lang == "ar":
        text = ("🛡️ **نصائح الأمان:**\n\n"
                "1️⃣ لا تشارك كلمة المرور أو التوكن\n"
                "2️⃣ لا تضغط على روابط مشبوهة\n"
                "3️⃣ تحقق من المُرسِل قبل التعامل\n"
                "4️⃣ لا ترسل أموالاً لغرباء\n"
                "5️⃣ الإغراءات الكبيرة = نصب غالباً\n"
                "6️⃣ استخدم البوت لفحص أي شخص\n"
                "7️⃣ أبلغ فوراً عن أي محاولة نصب\n"
                "8️⃣ لا تصدق الوعود السريعة للربح")
    else:
        text = ("🛡️ **Safety Tips:**\n\n"
                "1️⃣ Never share passwords or tokens\n"
                "2️⃣ Don't click suspicious links\n"
                "3️⃣ Verify sender before dealing\n"
                "4️⃣ Never send money to strangers\n"
                "5️⃣ Big offers = usually scams\n"
                "6️⃣ Use this bot to check anyone\n"
                "7️⃣ Report scam attempts immediately\n"
                "8️⃣ Don't believe quick-profit promises")
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def anti_database_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    conn = get_db()
    total = conn.execute("SELECT COUNT(*) as c FROM scammers WHERE bot_id=?", (context.bot.id,)).fetchone()["c"]
    links = conn.execute("SELECT COUNT(*) as c FROM suspicious_links WHERE bot_id=?", (context.bot.id,)).fetchone()["c"]
    conn.close()
    kb = [[InlineKeyboardButton("🔙", callback_data="a_back")]]
    if lang == "ar":
        text = f"📋 **قاعدة البيانات:**\n\n👤 النصابون: **{total}**\n🔗 الروابط المشبوهة: **{links}**"
    else:
        text = f"📋 **Database:**\n\n👤 Scammers: **{total}**\n🔗 Suspicious links: **{links}**"
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def anti_admin_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    if q.from_user.id != OWNER_ID: return
    lang = get_lang(q.from_user.id)
    conn = get_db()
    pending = conn.execute("SELECT COUNT(*) as c FROM scammers WHERE bot_id=? AND status='pending'", (context.bot.id,)).fetchone()["c"]
    total = conn.execute("SELECT COUNT(*) as c FROM scammers WHERE bot_id=?", (context.bot.id,)).fetchone()["c"]
    conn.close()
    kb = [
        [InlineKeyboardButton(f"⏳ المعلقة ({pending})" if lang=="ar" else f"⏳ Pending ({pending})", callback_data="a_pending"),
         InlineKeyboardButton("✅ اعتماد" if lang=="ar" else "✅ Approve", callback_data="a_approve")],
        [InlineKeyboardButton("🗑️ حذف بلاغ" if lang=="ar" else "🗑️ Delete", callback_data="a_delreport")],
        [InlineKeyboardButton("🔙", callback_data="a_back")],
    ]
    text = f"👑 **لوحة الإدارة:**\n\n📊 إجمالي: {total}\n⏳ معلق: {pending}" if lang=="ar" else f"👑 **Admin Panel:**\n\n📊 Total: {total}\n⏳ Pending: {pending}"
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def anti_pending_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    if q.from_user.id != OWNER_ID: return
    lang = get_lang(q.from_user.id)
    conn = get_db()
    rows = conn.execute("SELECT * FROM scammers WHERE bot_id=? AND status='pending' ORDER BY created_at DESC LIMIT 10", (context.bot.id,)).fetchall()
    conn.close()
    kb = []
    if not rows:
        text = "✅ لا توجد بلاغات معلقة." if lang=="ar" else "✅ No pending reports."
    else:
        text = "⏳ **البلاغات المعلقة:**\n\n" if lang=="ar" else "⏳ **Pending:**\n\n"
        for r in rows:
            text += f"• @{r['reported_username']} — {r['reason']}\n"
            kb.append([InlineKeyboardButton(f"✅ @{r['reported_username']}", callback_data=f"a_ok_{r['id']}"),
                       InlineKeyboardButton("🗑️", callback_data=f"a_no_{r['id']}")])
    kb.append([InlineKeyboardButton("🔙", callback_data="a_admin")])
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def anti_approve_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    if q.from_user.id != OWNER_ID: return
    if q.data.startswith("a_ok_"):
        rid = int(q.data.replace("a_ok_", ""))
        conn = get_db()
        conn.execute("UPDATE scammers SET status='confirmed' WHERE id=?", (rid,))
        conn.commit(); conn.close()
        await q.answer("✅")
    elif q.data.startswith("a_no_"):
        rid = int(q.data.replace("a_no_", ""))
        conn = get_db()
        conn.execute("DELETE FROM scammers WHERE id=?", (rid,))
        conn.commit(); conn.close()
        await q.answer("🗑️")
    await anti_pending_cb(update, context)

async def anti_delreport_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    if q.from_user.id != OWNER_ID: return
    lang = get_lang(q.from_user.id)
    conn = get_db()
    rows = conn.execute("SELECT * FROM scammers WHERE bot_id=? ORDER BY created_at DESC LIMIT 10", (context.bot.id,)).fetchall()
    conn.close()
    kb = [[InlineKeyboardButton(f"🗑️ @{r['reported_username']}", callback_data=f"a_rm_{r['id']}")] for r in rows]
    kb.append([InlineKeyboardButton("🔙", callback_data="a_admin")])
    text = "🗑️ اختر البلاغ للحذف:" if lang=="ar" else "🗑️ Select to delete:"
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb))

async def anti_rm_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer("✅")
    if q.from_user.id != OWNER_ID: return
    rid = int(q.data.replace("a_rm_", ""))
    conn = get_db()
    conn.execute("DELETE FROM scammers WHERE id=?", (rid,))
    conn.commit(); conn.close()
    await anti_delreport_cb(update, context)

async def anti_back_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    uid = q.from_user.id
    lang = get_lang(uid)
    if lang == "ar":
        text = "🚫 **مكافحة النصب والاحتيال**\n\nمرحباً! أنا هنا لحمايتك.\n\n• بلاغ عن نصاب\n• فحص أي مستخدم\n• كشف الروابط المشبوهة\n• نصائح أمان"
    else:
        text = "🚫 **Anti-Scam Protection**\n\nWelcome! I protect you.\n\n• Report scammers\n• Check any user\n• Detect suspicious links\n• Safety tips"
    await q.edit_message_text(text, reply_markup=anti_kb(lang, uid), parse_mode="Markdown")

async def anti_warn_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.reply_to_message: return
    target = update.message.reply_to_message.from_user
    conn = get_db()
    w = conn.execute("SELECT warn_count FROM warnings WHERE bot_id=? AND user_id=? AND chat_id=?",
                     (context.bot.id, target.id, update.effective_chat.id)).fetchone()
    new_count = (w["warn_count"] + 1) if w else 1
    if w:
        conn.execute("UPDATE warnings SET warn_count=? WHERE id=?", (new_count, w["id"]))
    else:
        conn.execute("INSERT INTO warnings (bot_id,user_id,chat_id,warn_count) VALUES (?,?,?,?)",
                     (context.bot.id, target.id, update.effective_chat.id, 1))
    conn.commit(); conn.close()
    await update.message.reply_text(f"⚠️ {target.first_name} — تحذير {new_count}/3")
    if new_count >= 3:
        try:
            await context.bot.ban_chat_member(update.effective_chat.id, target.id)
            await update.message.reply_text(f"🚫 تم حظر {target.first_name}")
        except: pass

async def anti_handle_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if context.user_data.get("a_reporting"):
        context.user_data["a_reporting"] = False
        lang = get_lang(update.effective_user.id)
        text = update.message.text.strip()
        parts = text.split(" ", 1)
        username = parts[0].replace("@", "")
        reason = parts[1] if len(parts) > 1 else ("غير محدد" if lang=="ar" else "Not specified")
        conn = get_db()
        conn.execute("INSERT INTO scammers (bot_id,reported_username,reporter_id,reason) VALUES (?,?,?,?)",
                     (context.bot.id, username, update.effective_user.id, reason))
        conn.commit(); conn.close()
        msg = f"✅ **تم البلاغ!**\n\n👤 @{username}\n📝 {reason}" if lang=="ar" else f"✅ **Report submitted!**\n\n👤 @{username}\n📝 {reason}"
        await update.message.reply_text(msg, reply_markup=anti_kb(lang, update.effective_user.id), parse_mode="Markdown")
        return

    if context.user_data.get("a_checking"):
        context.user_data["a_checking"] = False
        lang = get_lang(update.effective_user.id)
        username = update.message.text.strip().replace("@", "")
        conn = get_db()
        reports = conn.execute("SELECT * FROM scammers WHERE bot_id=? AND reported_username=?", (context.bot.id, username)).fetchall()
        conn.close()
        if lang == "ar":
            text = f"🔍 **فحص: @{username}**\n\n"
            if reports:
                text += f"⚠️ **تم الإبلاغ عنه {len(reports)} مرة!**\n\n"
                for r in reports[:3]: text += f"• {r['reason']}\n"
                text += "\n🔴 **مشتبه فيه!**"
            else:
                text += "✅ **آمن — لا توجد بلاغات.**"
        else:
            text = f"🔍 **Check: @{username}**\n\n"
            if reports:
                text += f"⚠️ **Reported {len(reports)} times!**\n\n"
                for r in reports[:3]: text += f"• {r['reason']}\n"
                text += "\n🔴 **SUSPICIOUS!**"
            else:
                text += "✅ **Safe — no reports.**"
        await update.message.reply_text(text, reply_markup=anti_kb(lang, update.effective_user.id), parse_mode="Markdown")
        return

async def anti_scan_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message or not update.message.text: return
    text = update.message.text
    found = is_suspicious(text)
    if not found: return
    lang = get_lang(update.effective_user.id)
    uid = update.effective_user.id
    username = update.effective_user.username or str(uid)
    conn = get_db()
    for f in found:
        existing = conn.execute("SELECT id,report_count FROM suspicious_links WHERE bot_id=? AND link=?", (context.bot.id, f)).fetchone()
        if existing:
            conn.execute("UPDATE suspicious_links SET report_count=report_count+1 WHERE id=?", (existing["id"],))
        else:
            conn.execute("INSERT INTO suspicious_links (bot_id,link) VALUES (?,?)", (context.bot.id, f))
    w = conn.execute("SELECT warn_count FROM warnings WHERE bot_id=? AND user_id=? AND chat_id=?",
                     (context.bot.id, uid, update.effective_chat.id)).fetchone()
    new_count = (w["warn_count"] + 1) if w else 1
    if w:
        conn.execute("UPDATE warnings SET warn_count=? WHERE id=?", (new_count, w["id"]))
    else:
        conn.execute("INSERT INTO warnings (bot_id,user_id,chat_id,warn_count) VALUES (?,?,?,1)",
                     (context.bot.id, uid, update.effective_chat.id))
    conn.commit(); conn.close()
    if lang == "ar":
        msg = f"⚠️ **تحذير!** @{username}\n\n🚨 محتوى مشبوه!\n📋 {', '.join(found)}\n\nالتحذيرات: {new_count}/3"
    else:
        msg = f"⚠️ **Warning!** @{username}\n\n🚨 Suspicious content!\n📋 {', '.join(found)}\n\nWarnings: {new_count}/3"
    await update.message.reply_text(msg, parse_mode="Markdown")
    if new_count >= 3:
        try:
            await context.bot.ban_chat_member(update.effective_chat.id, uid)
            await update.message.reply_text(f"🚫 @{username}")
        except: pass

# ===================== MAIN =====================
async def main():
    init_db()
    app = Application.builder().token(BOT_TOKEN).build()

    # بوت المبيعات
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CommandHandler("help", start_cmd))

    # اللغة
    app.add_handler(CallbackQueryHandler(lang_cb, pattern="^lang_"))
    app.add_handler(CallbackQueryHandler(change_lang_cb, pattern="^change_lang$"))
    app.add_handler(CallbackQueryHandler(how_token_cb, pattern="^how_token$"))
    app.add_handler(CallbackQueryHandler(features_cb, pattern="^features$"))
    app.add_handler(CallbackQueryHandler(back_main_cb, pattern="^back_main$"))

    # أزرار الشراء
    app.add_handler(CallbackQueryHandler(buy_store_cb, pattern="^buy_store$"))
    app.add_handler(CallbackQueryHandler(buy_prot_cb, pattern="^buy_prot$"))
    app.add_handler(CallbackQueryHandler(buy_pub_cb, pattern="^buy_pub$"))
    app.add_handler(CallbackQueryHandler(buy_lib_cb, pattern="^buy_lib$"))
    app.add_handler(CallbackQueryHandler(buy_ads_cb, pattern="^buy_ads$"))
    app.add_handler(CallbackQueryHandler(buy_quran_cb, pattern="^buy_quran$"))
    app.add_handler(CallbackQueryHandler(buy_anti_cb, pattern="^buy_anti$"))

    # الدفع
    app.add_handler(PreCheckoutQueryHandler(pre_checkout_cb))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment_cb))

    # التوكن
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_token))

    # noop
    app.add_handler(CallbackQueryHandler(noop_cb, pattern="^noop$"))

    logger.info("Bot started!")
    await app.initialize()
    await app.start()
    await app.updater.start_polling()

    # Keep running
    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())
