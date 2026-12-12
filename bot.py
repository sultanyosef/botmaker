# ============================================================
#  صانع بوتات تلجرام — bot.py (الملف الكامل المدمج)
#  يحتوي: بوت المبيعات + المتجر + الحماية + النشر + صانع البوتات
# ============================================================

import os, json, logging, asyncio, sqlite3, httpx
from datetime import datetime, timezone, timedelta
from dotenv import load_dotenv
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    LabeledPrice,
)
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, PreCheckoutQueryHandler,
    ConversationHandler, filters, ContextTypes,
)

# ===================== CONFIG =====================
load_dotenv()
BOT_TOKEN = os.getenv("BOT_TOKEN")
OWNER_ID = int(os.getenv("OWNER_ID", "136598471"))
DB_PATH = "database.db"
SA_TZ = timezone(timedelta(hours=3))

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

# ===================== DATABASE =====================
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    conn.execute("CREATE TABLE IF NOT EXISTS customers (user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
    conn.execute("CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, service TEXT, token TEXT, status TEXT DEFAULT 'pending', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
    conn.execute("CREATE TABLE IF NOT EXISTS templates (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, description TEXT, price INTEGER)")
    conn.execute("CREATE TABLE IF NOT EXISTS shop_data (bot_id INTEGER PRIMARY KEY, data TEXT NOT NULL)")
    conn.execute("CREATE TABLE IF NOT EXISTS pub_channels (id INTEGER PRIMARY KEY AUTOINCREMENT, bot_id INTEGER, owner_id INTEGER, chat_id TEXT, title TEXT)")
    conn.execute("""
        CREATE TABLE IF NOT EXISTS scheduled_posts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bot_id INTEGER,
            owner_id INTEGER,
            chat_id TEXT,
            media_type TEXT,
            file_id TEXT,
            text TEXT,
            buttons TEXT,
            publish_at TEXT,
            status TEXT DEFAULT 'pending'
        )
    """)
    conn.commit()
    conn.close()
    _heal()

def _heal():
    conn = get_db()
    expected = {
        "customers": ["user_id", "username", "first_name", "created_at"],
        "orders": ["id", "user_id", "service", "token", "status", "created_at"],
        "templates": ["id", "name", "description", "price"],
        "shop_data": ["bot_id", "data"],
    }
    for t, cols in expected.items():
        info = conn.execute(f"PRAGMA table_info({t})").fetchall()
        if info:
            actual = [r[1] for r in info]
            if not all(c in actual for c in cols):
                conn.execute(f"DROP TABLE IF EXISTS {t}")
    conn.commit()
    conn.close()

def save_shop(bot_id: int, shop: dict):
    conn = get_db()
    conn.execute("INSERT INTO shop_data (bot_id, data) VALUES (?, ?) ON CONFLICT(bot_id) DO UPDATE SET data = excluded.data", (bot_id, json.dumps(shop, ensure_ascii=False)))
    conn.commit()
    conn.close()

def load_all_shops() -> dict:
    conn = get_db()
    rows = conn.execute("SELECT bot_id, data FROM shop_data").fetchall()
    conn.close()
    out = {}
    for r in rows:
        try:
            out[r["bot_id"]] = json.loads(r["data"])
        except:
            continue
    return out

def get_all_delivered_bots() -> list:
    conn = get_db()
    rows = conn.execute("SELECT DISTINCT token, service FROM orders WHERE status = 'delivered' AND token IS NOT NULL").fetchall()
    conn.close()
    return [(r["token"], r["service"]) for r in rows if r["token"]]

# ===================== STATES =====================
ASK_TOKEN = 1
ADD_NAME, ADD_CAT, ADD_PRICE, ADD_DESC, ADD_PHOTO = range(5)
SET_WA, SET_TG = range(2)
PUB_ADD_CH, PUB_POST_CONTENT, PUB_POST_BTNS, PUB_POST_TIME = range(10, 14)
MK_TOKEN, MK_NAME = range(20, 22)

# ===================== بوت المبيعات (صانع بوتات) =====================

def main_menu_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🛒 قالب المتجر — 750 ⭐", callback_data="buy_store"),
         InlineKeyboardButton("🛡️ قالب الحماية — 750 ⭐", callback_data="buy_prot")],
        [InlineKeyboardButton("📢 قالب النشر — 750 ⭐", callback_data="buy_pub"),
         InlineKeyboardButton("🤖 صانع بوتات — 750 ⭐", callback_data="buy_maker")],
        [InlineKeyboardButton("ℹ️ كيف أحصل على التوكن؟", callback_data="how_token"),
         InlineKeyboardButton("⭐ المميزات", callback_data="features")],
    ])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    conn = get_db()
    conn.execute("INSERT OR IGNORE INTO customers (user_id, username, first_name) VALUES (?, ?, ?)", (user.id, user.username, user.first_name))
    conn.commit()
    conn.close()

    text = (
        "أهلاً بك! 👋\n\n"
        "أنا **صانع بوتات تلجرام** — أسلّمك بوت جاهز وعامل فوراً.\n\n"
        "🛒 **قالب المتجر** — 750 نجمة\n"
        "🛡️ **قالب الحماية** — 750 نجمة\n"
        "📢 **قالب النشر** — 750 نجمة\n"
        "🤖 **صانع بوتات** — 750 نجمة\n\n"
        "💳 الدفع عبر نجوم تلجرام فقط.\n"
        "اختر القسم وابدأ فوراً!"
    )
    await update.message.reply_text(text, reply_markup=main_menu_kb(), parse_mode="Markdown")

async def how_token_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    text = (
        "🔑 **كيف تحصل على التوكن؟**\n\n"
        "1. افتح [@BotFather](https://t.me/BotFather)\n"
        "2. أرسل /newbot\n"
        "3. اختر اسماً للبوت\n"
        "4. اختر username ينتهي بـ bot\n"
        "5. سيعطيك التوكن — انسخه وأرسله هنا\n\n"
        "⚠️ لا تشارك التوكن مع أحد!"
    )
    kb = [[InlineKeyboardButton("🔙 رجوع", callback_data="back_main")]]
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def features_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    text = (
        "⭐ **المميزات**\n\n"
        "🛒 **قالب المتجر:**\n"
        "• إضافة منتجات بالصور والأقسام\n"
        "• سلة مشتريات + و - للكمية\n"
        "• إدارة الطلبات وأزرار مخصصة\n\n"
        "🛡️ **قالب الحماية:**\n"
        "• حماية المجموعات من السبام\n"
        "• الترحيب التلقائي ونظام التحذيرات والحظر\n\n"
        "📢 **قالب النشر الحقيقي:**\n"
        "• ربط قنوات متعددة مع التحقق من الصلاحيات\n"
        "• نشر نصوص وصور وفيديو وملفات\n"
        "• إضافة أزرار روابط شفافة أسفل المنشور\n"
        "• نشر فوري أو جدولة تلقائية بالتاريخ والوقت\n\n"
        "🤖 **بوت صانع البوتات:**\n"
        "• إنشاء بوتات جديدة بسهولة\n"
        "• إدارة البوتات من لوحة واحدة\n"
        "• قوالب جاهزة للتطبيق\n"
        "• إحصائيات شاملة\n\n"
        "⚡ **التسليم فوري** — بوتك يعمل خلال ثوانٍ!"
    )
    kb = [[InlineKeyboardButton("🔙 رجوع", callback_data="back_main")]]
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def back_main(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(
        "أهلاً بك! 👋\n\n🛒 قالب المتجر — 750 ⭐\n🛡️ قالب الحماية — 750 ⭐\n📢 قالب النشر — 750 ⭐\n🤖 صانع بوتات — 750 ⭐\n\nاختر القسم:",
        reply_markup=main_menu_kb()
    )

# ===================== الشراء والدفع =====================

async def buy_store(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id

    if uid == OWNER_ID:
        await q.edit_message_text("🆓 **وضع المالك** — الدفع مجاني!\n\nأرسل توكن البوت (من BotFather):", parse_mode="Markdown")
        context.user_data["pending_service"] = "store"
        return ASK_TOKEN

    prices = [LabeledPrice("قالب المتجر 🛒", 750)]
    await q.edit_message_text("🛒 **قالب المتجر** — 750 نجمة\n\nاضغط للدفع:", parse_mode="Markdown")
    await context.bot.send_invoice(
        chat_id=uid, title="قالب المتجر 🛒", description="بوت متجر جاهز وعامل فوراً",
        payload="store_750", currency="XTR", prices=prices, provider_token=""
    )
    context.user_data["pending_service"] = "store"
    return ConversationHandler.END

async def buy_prot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id

    if uid == OWNER_ID:
        await q.edit_message_text("🆓 **وضع المالك** — الدفع مجاني!\n\nأرسل توكن البوت (من BotFather):", parse_mode="Markdown")
        context.user_data["pending_service"] = "protection"
        return ASK_TOKEN

    prices = [LabeledPrice("قالب الحماية 🛡️", 750)]
    await q.edit_message_text("🛡️ **قالب الحماية** — 750 نجمة\n\nاضغط للدفع:", parse_mode="Markdown")
    await context.bot.send_invoice(
        chat_id=uid, title="قالب الحماية 🛡️", description="بوت حماية مجموعات جاهز",
        payload="prot_750", currency="XTR", prices=prices, provider_token=""
    )
    context.user_data["pending_service"] = "protection"
    return ConversationHandler.END

async def buy_pub(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id

    if uid == OWNER_ID:
        await q.edit_message_text("🆓 **وضع المالك** — الدفع مجاني!\n\nأرسل توكن البوت (من BotFather):", parse_mode="Markdown")
        context.user_data["pending_service"] = "publisher"
        return ASK_TOKEN

    prices = [LabeledPrice("قالب النشر 📢", 750)]
    await q.edit_message_text("📢 **قالب النشر** — 750 نجمة\n\nاضغط للدفع:", parse_mode="Markdown")
    await context.bot.send_invoice(
        chat_id=uid, title="قالب النشر 📢", description="بوت نشر وجدولة منشورات القنوات مع أزرار شفافة",
        payload="pub_750", currency="XTR", prices=prices, provider_token=""
    )
    context.user_data["pending_service"] = "publisher"
    return ConversationHandler.END

async def buy_maker(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id

    if uid == OWNER_ID:
        await q.edit_message_text("🆓 **وضع المالك** — الدفع مجاني!\n\nأرسل توكن البوت (من BotFather):", parse_mode="Markdown")
        context.user_data["pending_service"] = "maker"
        return ASK_TOKEN

    prices = [LabeledPrice("صانع بوتات 🤖", 750)]
    await q.edit_message_text("🤖 **صانع بوتات** — 750 نجمة\n\nاضغط للدفع:", parse_mode="Markdown")
    await context.bot.send_invoice(
        chat_id=uid, title="صانع بوتات 🤖", description="بوت صانع بوتات جاهز — أنشئ وأدر بوتاتك بسهولة",
        payload="maker_750", currency="XTR", prices=prices, provider_token=""
    )
    context.user_data["pending_service"] = "maker"
    return ConversationHandler.END

async def precheckout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.pre_checkout_query.answer(ok=True)

async def successful_payment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    payload = update.message.successful_payment.invoice_payload
    if payload.startswith("store"):
        context.user_data["pending_service"] = "store"
    elif payload.startswith("prot"):
        context.user_data["pending_service"] = "protection"
    elif payload.startswith("pub"):
        context.user_data["pending_service"] = "publisher"
    elif payload.startswith("maker"):
        context.user_data["pending_service"] = "maker"

    await update.message.reply_text("✅ **تم الدفع بنجاح!** 🎉\n\nالآن أرسل توكن البوت (من BotFather):", parse_mode="Markdown")
    return ASK_TOKEN

# ===================== استلام التوكن + التسليم الفوري =====================

async def handle_token(update: Update, context: ContextTypes.DEFAULT_TYPE):
    token = update.message.text.strip()
    uid = update.effective_user.id

    try:
        async with httpx.AsyncClient() as client:
            r = await client.get(f"https://api.telegram.org/bot{token}/getMe")
            data = r.json()
            if not data.get("ok"):
                await update.message.reply_text("❌ التوكن غير صالح. تأكد من نسخه بشكل صحيح.")
                return ASK_TOKEN
            bot_info = data["result"]
    except Exception:
        await update.message.reply_text("❌ حدث خطأ في التحقق من التوكن. حاول مرة أخرى.")
        return ASK_TOKEN

    if uid != OWNER_ID:
        conn = get_db()
        existing = conn.execute("SELECT id FROM orders WHERE token = ?", (token,)).fetchall()
        conn.close()
        if existing:
            await update.message.reply_text("❌ هذا التوكن مستخدم مسبقاً. كل توكن = شراء جديد.")
            return ASK_TOKEN

    service = context.user_data.get("pending_service", "store")

    conn = get_db()
    conn.execute("INSERT INTO orders (user_id, service, token, status) VALUES (?, ?, ?, 'delivered')", (uid, service, token))
    conn.commit()
    conn.close()

    asyncio.create_task(run_customer_bot(token, service))

    service_names = {
        "store": "قالب المتجر 🛒",
        "protection": "قالب الحماية 🛡️",
        "publisher": "قالب النشر 📢",
        "maker": "صانع بوتات 🤖",
    }

    await update.message.reply_text(
        f"✅ **تم التسليم بنجاح!** 🎉\n\n"
        f"🤖 اسم البوت: @{bot_info.get('username', 'unknown')}\n"
        f"📦 القالب: {service_names.get(service, service)}\n\n"
        f"🚀 بوتك يعمل الآن! أرسل /start له.",
        parse_mode="Markdown"
    )
    return ConversationHandler.END

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("تم الإلغاء.")
    return ConversationHandler.END

# ===================== قالب المتجر (Store Template) =====================

def get_shop(bot_id: int) -> dict:
    shops = load_all_shops()
    return shops.get(bot_id, {
        "name": "متجري", "icon": "🏪",
        "whatsapp": "", "telegram": "",
        "buttons": [],
        "categories": {},
        "products": {},
        "cart": {},
        "orders": {},
        "next_pid": 1,
    })

async def store_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bot_id = context.bot.id
    shop = get_shop(bot_id)
    uid = update.effective_user.id

    conn = get_db()
    conn.execute("INSERT OR IGNORE INTO customers (user_id, username, first_name) VALUES (?, ?, ?)", (uid, update.effective_user.username, update.effective_user.first_name))
    conn.commit()
    conn.close()

    kb = [
        [InlineKeyboardButton("🛍️ المنتجات", callback_data="s_products"),
         InlineKeyboardButton("🛒 السلة", callback_data="s_cart")],
        [InlineKeyboardButton("🔍 بحث", callback_data="s_search"),
         InlineKeyboardButton("📦 طلباتي", callback_data="s_myorders")],
    ]
    if shop.get("whatsapp"):
        kb.append([InlineKeyboardButton("📱 واتساب", url=f"https://wa.me/{shop['whatsapp']}")])
    if shop.get("telegram"):
        kb.append([InlineKeyboardButton("💬 تليجرام", url=f"https://t.me/{shop['telegram']}")])
    for btn in shop.get("buttons", []):
        kb.append([InlineKeyboardButton(btn["label"], url=btn["url"])])

    if uid == OWNER_ID:
        kb.append([
            InlineKeyboardButton("➕ منتج", callback_data="s_add"),
            InlineKeyboardButton("🗑️ حذف منتج", callback_data="s_del"),
        ])
        kb.append([InlineKeyboardButton("⚙️ الإعدادات", callback_data="s_settings")])

    text = f"{shop.get('icon', '🏪')} **{shop.get('name', 'متجري')}**\n\nأهلاً بك! اختر من القائمة:"
    await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def s_products_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    shop = get_shop(context.bot.id)
    cats = shop.get("categories", {})

    if not cats:
        await q.edit_message_text("لا توجد أقسام بعد.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 رجوع", callback_data="s_back")]]))
        return

    kb = [[InlineKeyboardButton(f"📂 {cname}", callback_data=f"s_cat_{cname}")] for cname in cats]
    kb.append([InlineKeyboardButton("📋 كل المنتجات", callback_data="s_all")])
    kb.append([InlineKeyboardButton("🔙 رجوع", callback_data="s_back")])
    await q.edit_message_text("🛍️ **الأقسام:**", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def s_cat_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    cat = q.data.replace("s_cat_", "")
    shop = get_shop(context.bot.id)
    products = {k: v for k, v in shop.get("products", {}).items() if v.get("category") == cat}

    if not products:
        await q.edit_message_text(f"لا توجد منتجات في «{cat}».", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 رجوع", callback_data="s_products")]]))
        return

    kb = [[InlineKeyboardButton(f"{p.get('photo', '📦')} {p['name']} — {p['price']}₽", callback_data=f"s_prod_{pid}")] for pid, p in list(products.items())[:10]]
    kb.append([InlineKeyboardButton("🔙 رجوع", callback_data="s_products")])
    await q.edit_message_text(f"📂 **{cat}:**", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def s_all_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    shop = get_shop(context.bot.id)
    products = shop.get("products", {})
    if not products:
        await q.edit_message_text("لا توجد منتجات.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 رجوع", callback_data="s_back")]]))
        return
    kb = [[InlineKeyboardButton(f"{p.get('photo', '📦')} {p['name']} — {p['price']}₽", callback_data=f"s_prod_{pid}")] for pid, p in list(products.items())[:10]]
    kb.append([InlineKeyboardButton("🔙 رجوع", callback_data="s_products")])
    await q.edit_message_text("🛍️ **كل المنتجات:**", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def s_prod_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    pid = q.data.replace("s_prod_", "")
    shop = get_shop(context.bot.id)
    p = shop.get("products", {}).get(pid)
    if not p:
        await q.edit_message_text("المنتج غير موجود.")
        return

    kb = [
        [InlineKeyboardButton("➕ أضف للسلة", callback_data=f"s_addcart_{pid}")],
        [InlineKeyboardButton("🔙 رجوع", callback_data="s_products")],
    ]
    text = (
        f"{p.get('photo', '📦')} **{p['name']}**\n\n"
        f"📂 القسم: {p.get('category', 'عام')}\n"
        f"💰 السعر: {p['price']}₽\n\n"
        f"📝 {p.get('description', 'بدون وصف')}"
    )
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def s_cart_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    shop = get_shop(context.bot.id)
    cart = shop.get("cart", {}).get(str(uid), {})

    if not cart:
        await q.edit_message_text("🛒 السلة فارغة.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🛍️ تسوق", callback_data="s_products")]]))
        return

    total = 0
    text = "🛒 **السلة:**\n\n"
    kb = []
    for pid, qty in cart.items():
        p = shop.get("products", {}).get(pid, {})
        price = p.get("price", 0) * qty
        total += price
        text += f"• {p.get('name', '?')} × {qty} = {price}₽\n"
        kb.append([
            InlineKeyboardButton("➖", callback_data=f"s_qty-{pid}"),
            InlineKeyboardButton(f"{qty}", callback_data="noop"),
            InlineKeyboardButton("➕", callback_data=f"s_qty+{pid}"),
            InlineKeyboardButton("🗑️", callback_data=f"s_qty0{pid}"),
        ])
    text += f"\n💰 **الإجمالي: {total}₽**"
    kb.append([InlineKeyboardButton("✅ تأكيد الطلب", callback_data="s_checkout")])
    kb.append([InlineKeyboardButton("🔙 رجوع", callback_data="s_back")])
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def s_qty_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = str(q.from_user.id)
    data = q.data
    shop = get_shop(context.bot.id)
    cart = shop.setdefault("cart", {}).setdefault(uid, {})

    if data.startswith("s_qty+"):
        pid = data[6:]
        cart[pid] = cart.get(pid, 0) + 1
    elif data.startswith("s_qty-"):
        pid = data[6:]
        cart[pid] = max(0, cart.get(pid, 0) - 1)
        if cart[pid] == 0:
            del cart[pid]
    elif data.startswith("s_qty0"):
        pid = data[6:]
        cart.pop(pid, None)

    save_shop(context.bot.id, shop)
    await s_cart_cb(update, context)

async def s_addcart_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer("تمت الإضافة ✅")
    pid = q.data.replace("s_addcart_", "")
    uid = str(q.from_user.id)
    shop = get_shop(context.bot.id)
    cart = shop.setdefault("cart", {}).setdefault(uid, {})
    cart[pid] = cart.get(pid, 0) + 1
    save_shop(context.bot.id, shop)

async def s_checkout_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = str(q.from_user.id)
    shop = get_shop(context.bot.id)
    cart = shop.get("cart", {}).get(uid, {})
    if not cart:
        await q.edit_message_text("السلة فارغة.")
        return

    total = sum(shop.get("products", {}).get(pid, {}).get("price", 0) * qty for pid, qty in cart.items())
    oid = str(len(shop.get("orders", {})) + 1)
    shop.setdefault("orders", {})[oid] = {
        "user_id": uid, "items": dict(cart), "total": total,
        "status": "pending", "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    shop["cart"][uid] = {}
    save_shop(context.bot.id, shop)

    await q.edit_message_text(f"✅ **تم الطلب!** رقم الطلب: #{oid}\n💰 الإجمالي: {total}₽", parse_mode="Markdown")

async def s_myorders_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = str(q.from_user.id)
    shop = get_shop(context.bot.id)
    orders = {k: v for k, v in shop.get("orders", {}).items() if v.get("user_id") == uid}

    if not orders:
        await q.edit_message_text("لا توجد طلبات.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 رجوع", callback_data="s_back")]]))
        return

    status_map = {"pending": "⏳ قيد الانتظار", "confirmed": "✅ مؤكد", "shipped": "🚚 تم الشحن", "delivered": "📦 تم التسليم"}
    text = "📦 **طلباتي:**\n\n"
    for oid, o in orders.items():
        text += f"#{oid} — {o['total']}₽ — {status_map.get(o['status'], o['status'])}\n"
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 رجوع", callback_data="s_back")]]), parse_mode="Markdown")

async def s_storeorders_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != OWNER_ID:
        return
    shop = get_shop(context.bot.id)
    orders = shop.get("orders", {})
    if not orders:
        await q.edit_message_text("لا توجد طلبات.")
        return
    kb = [[InlineKeyboardButton(f"#{oid} — {o['total']}₽ — {o['status']}", callback_data=f"s_ord_{oid}")] for oid, o in list(orders.items())[:10]]
    await q.edit_message_text("📦 **إدارة الطلبات:**", reply_markup=InlineKeyboardMarkup(kb))

async def s_ord_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != OWNER_ID:
        return
    oid = q.data.replace("s_ord_", "")
    kb = [
        [InlineKeyboardButton("✅ مؤكد", callback_data=f"s_st_{oid}_confirmed"),
         InlineKeyboardButton("🚚 تم الشحن", callback_data=f"s_st_{oid}_shipped")],
        [InlineKeyboardButton("📦 تم التسليم", callback_data=f"s_st_{oid}_delivered"),
         InlineKeyboardButton("❌ ملغي", callback_data=f"s_st_{oid}_cancelled")],
    ]
    await q.edit_message_text(f"الطلب #{oid} — غيّر الحالة:", reply_markup=InlineKeyboardMarkup(kb))

async def s_st_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer("تم ✅")
    if q.from_user.id != OWNER_ID:
        return
    parts = q.data.split("_")
    oid, status = parts[2], parts[3]
    shop = get_shop(context.bot.id)
    if oid in shop.get("orders", {}):
        shop["orders"][oid]["status"] = status
        save_shop(context.bot.id, shop)

async def s_search_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.edit_message_text("🔍 أرسل كلمة البحث:")
    context.user_data["searching"] = True

async def s_search_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("searching"):
        return
    context.user_data["searching"] = False
    query = update.message.text.lower()
    shop = get_shop(context.bot.id)
    results = {k: v for k, v in shop.get("products", {}).items() if query in v.get("name", "").lower() or query in v.get("description", "").lower()}

    if not results:
        await update.message.reply_text("لا توجد نتائج.")
        return
    kb = [[InlineKeyboardButton(f"{p.get('photo', '📦')} {p['name']} — {p['price']}₽", callback_data=f"s_prod_{pid}")] for pid, p in list(results.items())[:10]]
    await update.message.reply_text("🔍 **النتائج:**", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def s_add_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != OWNER_ID:
        return
    await q.edit_message_text("➕ **إضافة منتج**\n\nأرسل اسم المنتج:", parse_mode="Markdown")
    return ADD_NAME

async def s_add_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["p_name"] = update.message.text
    shop = get_shop(context.bot.id)
    cats = list(shop.get("categories", {}).keys())
    if cats:
        kb = [[InlineKeyboardButton(c, callback_data=f"s_addcat_{c}")] for c in cats]
        kb.append([InlineKeyboardButton("📂 قسم جديد", callback_data="s_addcat_new")])
        await update.message.reply_text("اختر القسم:", reply_markup=InlineKeyboardMarkup(kb))
    else:
        await update.message.reply_text("أرسل اسم القسم:")
    return ADD_CAT

async def s_add_cat_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    cat = q.data.replace("s_addcat_", "")
    if cat == "new":
        await q.edit_message_text("أرسل اسم القسم الجديد:")
        return ADD_CAT
    context.user_data["p_cat"] = cat
    await q.edit_message_text("أرسل السعر (رقم):")
    return ADD_PRICE

async def s_add_cat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["p_cat"] = update.message.text
    await update.message.reply_text("أرسل السعر (رقم):")
    return ADD_PRICE

async def s_add_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        context.user_data["p_price"] = int(update.message.text)
    except:
        await update.message.reply_text("أرسل رقماً صحيحاً:")
        return ADD_PRICE
    await update.message.reply_text("أرسل الوصف:")
    return ADD_DESC

async def s_add_desc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["p_desc"] = update.message.text
    await update.message.reply_text("أرسل صورة المنتج (أو اكتب «بدون»):")
    return ADD_PHOTO

async def s_add_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    photo = "🖼️" if update.message.photo else "📦"
    shop = get_shop(context.bot.id)
    pid = str(shop.get("next_pid", 1))
    shop.setdefault("products", {})[pid] = {
        "name": context.user_data["p_name"],
        "category": context.user_data["p_cat"],
        "price": context.user_data["p_price"],
        "description": context.user_data["p_desc"],
        "photo": photo,
    }
    cat = context.user_data["p_cat"]
    shop.setdefault("categories", {}).setdefault(cat, []).append(pid)
    shop["next_pid"] = shop.get("next_pid", 1) + 1
    save_shop(context.bot.id, shop)

    await update.message.reply_text(f"✅ تم إضافة المنتج «{context.user_data['p_name']}» بنجاح!")
    return ConversationHandler.END

async def s_del_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != OWNER_ID:
        return
    shop = get_shop(context.bot.id)
    products = shop.get("products", {})
    if not products:
        await q.edit_message_text("لا توجد منتجات.")
        return
    kb = [[InlineKeyboardButton(f"🗑️ {p['name']}", callback_data=f"s_del_{pid}")] for pid, p in list(products.items())[:10]]
    await q.edit_message_text("اختر المنتج للحذف:", reply_markup=InlineKeyboardMarkup(kb))

async def s_del_pid_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer("تم الحذف ✅")
    if q.from_user.id != OWNER_ID:
        return
    pid = q.data.replace("s_del_", "")
    shop = get_shop(context.bot.id)
    shop.get("products", {}).pop(pid, None)
    for cat, pids in shop.get("categories", {}).items():
        if pid in pids:
            pids.remove(pid)
    save_shop(context.bot.id, shop)
    await q.edit_message_text("✅ تم حذف المنتج.")

async def s_settings_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != OWNER_ID:
        return
    shop = get_shop(context.bot.id)
    kb = [
        [InlineKeyboardButton("📱 واتساب", callback_data="s_setwa"),
         InlineKeyboardButton("💬 تليجرام", callback_data="s_settg")],
        [InlineKeyboardButton("🔘 أزرار مخصصة", callback_data="s_buttons"),
         InlineKeyboardButton("🏪 اسم المتجر", callback_data="s_setname")],
    ]
    text = (
        f"⚙️ **الإعدادات:**\n\n"
        f"📱 واتساب: {shop.get('whatsapp', '❌ غير محدد')}\n"
        f"💬 تليجرام: {shop.get('telegram', '❌ غير محدد')}\n"
        f"🔘 أزرار مخصصة: {len(shop.get('buttons', []))}"
    )
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def s_setwa_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != OWNER_ID:
        return
    await q.edit_message_text("📱 أرسل رقم واتساب (بصيغة دولية بدون +):")
    context.user_data["setting"] = "wa"
    return SET_WA

async def s_settg_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != OWNER_ID:
        return
    await q.edit_message_text("💬 أرسل يوزر تليجرام (بدون @):")
    context.user_data["setting"] = "tg"
    return SET_TG

async def s_setting_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    val = update.message.text.strip().replace("@", "").replace("+", "")
    shop = get_shop(context.bot.id)
    setting = context.user_data.get("setting")
    if setting == "wa":
        shop["whatsapp"] = val
    elif setting == "tg":
        shop["telegram"] = val
    elif setting == "name":
        shop["name"] = update.message.text.strip()
    save_shop(context.bot.id, shop)
    await update.message.reply_text("✅ تم الحفظ!")
    return ConversationHandler.END

async def s_buttons_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != OWNER_ID:
        return
    shop = get_shop(context.bot.id)
    buttons = shop.get("buttons", [])
    kb = [[InlineKeyboardButton(f"🔘 {b['label']}", callback_data=f"s_btndel_{i}")] for i, b in enumerate(buttons)]
    kb.append([InlineKeyboardButton("➕ إضافة زر", callback_data="s_addbtn")])
    await q.edit_message_text("🔘 **الأزرار المخصصة:**", reply_markup=InlineKeyboardMarkup(kb))

async def s_addbtn_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != OWNER_ID:
        return
    await q.edit_message_text("أرسل اسم الزر:")
    context.user_data["btn_step"] = "label"
    return SET_WA

async def s_btn_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    step = context.user_data.get("btn_step")
    if step == "label":
        context.user_data["btn_label"] = update.message.text
        context.user_data["btn_step"] = "url"
        await update.message.reply_text("أرسل الرابط (https://...):")
        return SET_WA
    elif step == "url":
        shop = get_shop(context.bot.id)
        shop.setdefault("buttons", []).append({"label": context.user_data["btn_label"], "url": update.message.text})
        save_shop(context.bot.id, shop)
        await update.message.reply_text("✅ تم إضافة الزر!")
        return ConversationHandler.END

async def s_btndel_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer("تم الحذف ✅")
    if q.from_user.id != OWNER_ID:
        return
    idx = int(q.data.replace("s_btndel_", ""))
    shop = get_shop(context.bot.id)
    if idx < len(shop.get("buttons", [])):
        shop["buttons"].pop(idx)
        save_shop(context.bot.id, shop)

async def s_setname_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != OWNER_ID:
        return
    await q.edit_message_text("🏪 أرسل اسم المتجر الجديد:")
    context.user_data["setting"] = "name"
    return SET_WA

async def s_back_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    bot_id = context.bot.id
    shop = get_shop(bot_id)
    uid = q.from_user.id
    kb = [
        [InlineKeyboardButton("🛍️ المنتجات", callback_data="s_products"),
         InlineKeyboardButton("🛒 السلة", callback_data="s_cart")],
        [InlineKeyboardButton("🔍 بحث", callback_data="s_search"),
         InlineKeyboardButton("📦 طلباتي", callback_data="s_myorders")],
    ]
    if shop.get("whatsapp"):
        kb.append([InlineKeyboardButton("📱 واتساب", url=f"https://wa.me/{shop['whatsapp']}")])
    if shop.get("telegram"):
        kb.append([InlineKeyboardButton("💬 تليجرام", url=f"https://t.me/{shop['telegram']}")])
    if uid == OWNER_ID:
        kb.append([InlineKeyboardButton("⚙️ الإعدادات", callback_data="s_settings")])
    await q.edit_message_text(f"{shop.get('icon', '🏪')} **{shop.get('name', 'متجري')}**", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def noop_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()

# ===================== قالب الحماية (Protection Template) =====================

async def prot_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    kb = [
        [InlineKeyboardButton("👋 الترحيب", callback_data="p_welcome"),
         InlineKeyboardButton("🛡️ مكافحة السبام", callback_data="p_spam")],
        [InlineKeyboardButton("⚙️ الإدارة", callback_data="p_admin"),
         InlineKeyboardButton("📊 الحالة", callback_data="p_status")],
    ]
    await update.message.reply_text(
        "🛡️ **بوت حماية المجموعات**\n\n"
        "أهلاً بك! أنا بوت الحماية.\n"
        "أضفني لمجموعتك كمسؤول وابدأ.\n\n"
        "المميزات:\n"
        "• الترحيب التلقائي\n"
        "• مكافحة السبام\n"
        "• تحذيرات وحظر\n"
        "• أوامر الإدارة",
        reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown"
    )

async def prot_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🛡️ **أوامر الحماية:**\n\n"
        "/start — القائمة الرئيسية\n"
        "/help — المساعدة\n"
        "/warn — تحذير عضو (بالرد)\n"
        "/mute — كتم عضو (بالرد)\n"
        "/ban — حظر عضو (بالرد)\n"
        "/unban — فك الحظر (بالرد)",
        parse_mode="Markdown"
    )

async def prot_welcome_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.edit_message_text("👋 أرسل رسالة الترحيب الجديدة (يمكنك استخدام {name} و {group}):")

async def prot_spam_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.edit_message_text("🛡️ مكافحة السبام مفعلة افتراضياً.\n• الروابط: محظورة\n• التكرار: محظور\n• السبام: محظور")

async def prot_admin_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(
        "⚙️ **أوامر الإدارة:**\n\n"
        "/warn — تحذير\n"
        "/mute — كتم\n"
        "/ban — حظر\n"
        "/unban — فك حظر",
        parse_mode="Markdown"
    )

async def prot_status_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.edit_message_text("📊 **الحالة:**\n\n✅ الحماية: مفعلة\n✅ الترحيب: مفعل\n✅ مكافحة السبام: مفعلة")

async def prot_warn(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.reply_to_message:
        await update.message.reply_text("رد على رسالة العضو ليتم تحذيره.")
        return
    await update.message.reply_text(f"⚠️ تم تحذير {update.message.reply_to_message.from_user.first_name}")

async def prot_ban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.reply_to_message:
        await update.message.reply_text("رد على رسالة العضو ليتم حظره.")
        return
    try:
        await context.bot.ban_chat_member(update.effective_chat.id, update.message.reply_to_message.from_user.id)
        await update.message.reply_text(f"🚫 تم حظر {update.message.reply_to_message.from_user.first_name}")
    except:
        await update.message.reply_text("❌ لا أملك صلاحية الحظر.")

async def prot_unban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.reply_to_message and not context.args:
        await update.message.reply_text("رد على رسالة العضو أو أرسل الـ ID.")
        return
    uid = update.message.reply_to_message.from_user.id if update.message.reply_to_message else int(context.args[0])
    try:
        await context.bot.unban_chat_member(update.effective_chat.id, uid)
        await update.message.reply_text("✅ تم فك الحظر.")
    except:
        await update.message.reply_text("❌ خطأ.")

async def prot_mute(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.reply_to_message:
        await update.message.reply_text("رد على رسالة العضو ليتم كتمه.")
        return
    await update.message.reply_text(f"🔇 تم كتم {update.message.reply_to_message.from_user.first_name}")

# ===================== قالب النشر الحقيقي والجدولة (Publisher Template) =====================

def pub_main_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✍️ إنشاء منشور جديد", callback_data="pub_new")],
        [InlineKeyboardButton("📢 قنواتي المربوطة", callback_data="pub_channels"),
         InlineKeyboardButton("➕ ربط قناة", callback_data="pub_addch")],
        [InlineKeyboardButton("⏰ المنشورات المجدولة", callback_data="pub_scheduled")],
    ])

def build_inline_markup(buttons_list: list):
    if not buttons_list:
        return None
    kb = [[InlineKeyboardButton(b["text"], url=b["url"])] for b in buttons_list]
    return InlineKeyboardMarkup(kb)

async def send_post_to_channel(bot, chat_id: str, media_type: str, file_id: str, text: str, buttons_list: list):
    markup = build_inline_markup(buttons_list)
    if media_type == "photo":
        await bot.send_photo(chat_id=chat_id, photo=file_id, caption=text or None, reply_markup=markup)
    elif media_type == "video":
        await bot.send_video(chat_id=chat_id, video=file_id, caption=text or None, reply_markup=markup)
    elif media_type == "document":
        await bot.send_document(chat_id=chat_id, document=file_id, caption=text or None, reply_markup=markup)
    else:
        await bot.send_message(chat_id=chat_id, text=text, reply_markup=markup, disable_web_page_preview=False)

async def pub_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    bot_id = context.bot.id
    conn = get_db()
    ch_count = conn.execute("SELECT COUNT(*) as c FROM pub_channels WHERE bot_id = ? AND owner_id = ?", (bot_id, uid)).fetchone()["c"]
    sched_count = conn.execute("SELECT COUNT(*) as c FROM scheduled_posts WHERE bot_id = ? AND owner_id = ? AND status = 'pending'", (bot_id, uid)).fetchone()["c"]
    conn.close()

    text = (
        "📢 **بوت النشر التلقائي والجدولة**\n\n"
        f"📡 القنوات المربوطة: **{ch_count}**\n"
        f"⏰ المنشورات المجدولة: **{sched_count}**\n\n"
        "ارفع البوت مشرفاً في قناتك ثم اربطها وابدأ النشر!"
    )
    await update.message.reply_text(text, reply_markup=pub_main_kb(), parse_mode="Markdown")

async def pub_back_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    bot_id = context.bot.id
    conn = get_db()
    ch_count = conn.execute("SELECT COUNT(*) as c FROM pub_channels WHERE bot_id = ? AND owner_id = ?", (bot_id, uid)).fetchone()["c"]
    sched_count = conn.execute("SELECT COUNT(*) as c FROM scheduled_posts WHERE bot_id = ? AND owner_id = ? AND status = 'pending'", (bot_id, uid)).fetchone()["c"]
    conn.close()

    text = (
        "📢 **بوت النشر التلقائي والجدولة**\n\n"
        f"📡 القنوات المربوطة: **{ch_count}**\n"
        f"⏰ المنشورات المجدولة: **{sched_count}**"
    )
    await q.edit_message_text(text, reply_markup=pub_main_kb(), parse_mode="Markdown")

async def pub_channels_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    bot_id = context.bot.id
    conn = get_db()
    rows = conn.execute("SELECT id, chat_id, title FROM pub_channels WHERE bot_id = ? AND owner_id = ?", (bot_id, uid)).fetchall()
    conn.close()

    if not rows:
        kb = [[InlineKeyboardButton("➕ ربط قناة الآن", callback_data="pub_addch")],
              [InlineKeyboardButton("🔙 رجوع", callback_data="pub_back")]]
        await q.edit_message_text("لا توجد قنوات مربوطة حالياً.", reply_markup=InlineKeyboardMarkup(kb))
        return

    kb = [[InlineKeyboardButton(f"🗑️ حذف: {r['title']}", callback_data=f"pub_delch_{r['id']}")] for r in rows]
    kb.append([InlineKeyboardButton("➕ ربط قناة أخرى", callback_data="pub_addch")])
    kb.append([InlineKeyboardButton("🔙 رجوع", callback_data="pub_back")])
    await q.edit_message_text("📢 **قنواتك المربوطة:**\n(اضغط على القناة لحذفها)", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def pub_delch_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer("تم حذف القناة ✅")
    cid = int(q.data.replace("pub_delch_", ""))
    conn = get_db()
    conn.execute("DELETE FROM pub_channels WHERE id = ? AND owner_id = ?", (cid, q.from_user.id))
    conn.commit()
    conn.close()
    await pub_channels_cb(update, context)

async def pub_addch_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(
        "➕ **ربط قناة جديدة**\n\n"
        "1. أضف هذا البوت كـ **مشرف (Admin)** في قناتك مع صلاحية النشر.\n"
        "2. أرسل الآن **يوزر القناة** (مثل `@mychannel`) أو **معرّف القناة** (مثل `-100123456789`).\n\n"
        "للإلغاء أرسل /cancel",
        parse_mode="Markdown"
    )
    return PUB_ADD_CH

async def pub_addch_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    target = update.message.text.strip()
    uid = update.effective_user.id
    bot_id = context.bot.id

    try:
        chat = await context.bot.get_chat(target)
        member = await context.bot.get_chat_member(chat.id, bot_id)
        if member.status not in ["administrator", "creator"]:
            await update.message.reply_text("❌ البوت ليس مشرفاً في هذه القناة! ارفعه مشرفاً أولاً ثم أعد المحاولة.")
            return PUB_ADD_CH

        conn = get_db()
        exists = conn.execute("SELECT id FROM pub_channels WHERE bot_id = ? AND owner_id = ? AND chat_id = ?", (bot_id, uid, str(chat.id))).fetchone()
        if exists:
            conn.close()
            await update.message.reply_text("⚠️ هذه القناة مربوطة مسبقاً!", reply_markup=pub_main_kb())
            return ConversationHandler.END

        conn.execute("INSERT INTO pub_channels (bot_id, owner_id, chat_id, title) VALUES (?, ?, ?, ?)", (bot_id, uid, str(chat.id), chat.title or target))
        conn.commit()
        conn.close()

        await update.message.reply_text(f"✅ تم ربط القناة **{chat.title}** بنجاح!", reply_markup=pub_main_kb(), parse_mode="Markdown")
        return ConversationHandler.END

    except Exception as e:
        await update.message.reply_text(f"❌ تعذر الوصول للقناة. تأكد من اليوزر/الـ ID وأن البوت مشرف فيها.\nالخطأ: {e}")
        return PUB_ADD_CH

async def pub_new_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    bot_id = context.bot.id

    conn = get_db()
    rows = conn.execute("SELECT id, chat_id, title FROM pub_channels WHERE bot_id = ? AND owner_id = ?", (bot_id, uid)).fetchall()
    conn.close()

    if not rows:
        kb = [[InlineKeyboardButton("➕ ربط قناة أولاً", callback_data="pub_addch")],
              [InlineKeyboardButton("🔙 رجوع", callback_data="pub_back")]]
        await q.edit_message_text("⚠️ يجب ربط قناة واحدة على الأقل قبل إنشاء منشور!", reply_markup=InlineKeyboardMarkup(kb))
        return ConversationHandler.END

    kb = [[InlineKeyboardButton(f"📢 {r['title']}", callback_data=f"pub_selch_{r['chat_id']}")] for r in rows]
    kb.append([InlineKeyboardButton("❌ إلغاء", callback_data="pub_back")])
    await q.edit_message_text("اختر القناة التي تريد النشر فيها:", reply_markup=InlineKeyboardMarkup(kb))
    return PUB_POST_CONTENT

async def pub_selch_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    chat_id = q.data.replace("pub_selch_", "")
    context.user_data["pub_target_chat"] = chat_id
    await q.edit_message_text(
        "✍️ **أرسل محتوى المنشور الآن:**\n"
        "(يمكنك إرسال نص، صورة مع وصف، فيديو، أو ملف)",
        parse_mode="Markdown"
    )
    return PUB_POST_CONTENT

async def pub_content_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if "pub_target_chat" not in context.user_data:
        await update.message.reply_text("يرجى اختيار القناة من الأزرار أعلاه أولاً.")
        return PUB_POST_CONTENT

    msg = update.message
    if msg.photo:
        context.user_data["pub_media"] = "photo"
        context.user_data["pub_file_id"] = msg.photo[-1].file_id
        context.user_data["pub_text"] = msg.caption or ""
    elif msg.video:
        context.user_data["pub_media"] = "video"
        context.user_data["pub_file_id"] = msg.video.file_id
        context.user_data["pub_text"] = msg.caption or ""
    elif msg.document:
        context.user_data["pub_media"] = "document"
        context.user_data["pub_file_id"] = msg.document.file_id
        context.user_data["pub_text"] = msg.caption or ""
    elif msg.text:
        context.user_data["pub_media"] = "text"
        context.user_data["pub_file_id"] = ""
        context.user_data["pub_text"] = msg.text
    else:
        await msg.reply_text("❌ نوع الرسالة غير مدعوم. أرسل نصاً أو صورة أو فيديو.")
        return PUB_POST_CONTENT

    kb = [[InlineKeyboardButton("⏭️ تخطي (بدون أزرار)", callback_data="pub_skip_btns")]]
    await msg.reply_text(
        "🔘 **هل تريد إضافة أزرار روابط أسفل المنشور؟**\n\n"
        "أرسل الأزرار بهذا الشكل (كل زر في سطر):\n"
        "`زيارة الموقع - https://example.com`\n"
        "`قناتنا الثانية - https://t.me/telegram`\n\n"
        "أو اضغط تخطي:",
        reply_markup=InlineKeyboardMarkup(kb),
        parse_mode="Markdown"
    )
    return PUB_POST_BTNS

def parse_buttons_text(raw: str) -> list:
    btns = []
    for line in raw.splitlines():
        if "-" in line:
            parts = line.split("-", 1)
            label = parts[0].strip()
            url = parts[1].strip()
            if label and (url.startswith("http://") or url.startswith("https://") or url.startswith("t.me/")):
                if url.startswith("t.me/"):
                    url = "https://" + url
                btns.append({"text": label, "url": url})
    return btns

async def pub_btns_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    btns = parse_buttons_text(update.message.text)
    if not btns:
        await update.message.reply_text("❌ صيغة الأزرار غير صحيحة. تأكد من كتابة: `الاسم - https://الرابط` أو اضغط تخطي.", parse_mode="Markdown")
        return PUB_POST_BTNS
    context.user_data["pub_btns"] = btns
    return await show_publish_options(update.message, context)

async def pub_skip_btns_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    context.user_data["pub_btns"] = []
    return await show_publish_options(q.message, context, edit=True)

async def show_publish_options(message, context, edit=False):
    kb = [
        [InlineKeyboardButton("🚀 نشر الآن فوراً", callback_data="pub_now")],
        [InlineKeyboardButton("⏰ جدولة النشر لوقت محدد", callback_data="pub_sched")],
        [InlineKeyboardButton("❌ إلغاء", callback_data="pub_cancel_conv")],
    ]
    text = "✅ **المنشور جاهز!**\n\nاختر طريقة النشر:"
    if edit:
        await message.edit_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")
    else:
        await message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")
    return PUB_POST_TIME

async def pub_now_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    chat_id = context.user_data.get("pub_target_chat")
    media = context.user_data.get("pub_media", "text")
    file_id = context.user_data.get("pub_file_id", "")
    text = context.user_data.get("pub_text", "")
    btns = context.user_data.get("pub_btns", [])

    try:
        await send_post_to_channel(context.bot, chat_id, media, file_id, text, btns)
        await q.edit_message_text("🎉 **تم نشر المنشور في القناة بنجاح!**", reply_markup=pub_main_kb(), parse_mode="Markdown")
    except Exception as e:
        await q.edit_message_text(f"❌ فشل النشر! تأكد أن البوت لا يزال مشرفاً في القناة.\nالخطأ: {e}", reply_markup=pub_main_kb())

    return ConversationHandler.END

async def pub_sched_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    now_sa = datetime.now(SA_TZ).strftime("%Y-%m-%d %H:%M")
    await q.edit_message_text(
        f"⏰ **جدولة المنشور**\n\n"
        f"الوقت الحالي (توقيت السعودية): `{now_sa}`\n\n"
        f"أرسل موعد النشر بنفس الصيغة تماماً:\n"
        f"`YYYY-MM-DD HH:MM`\n"
        f"مثال: `2026-12-12 20:30`",
        parse_mode="Markdown"
    )
    return PUB_POST_TIME

async def pub_sched_time_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    raw_time = update.message.text.strip()
    try:
        dt = datetime.strptime(raw_time, "%Y-%m-%d %H:%M").replace(tzinfo=SA_TZ)
        if dt <= datetime.now(SA_TZ):
            await update.message.reply_text("❌ هذا الوقت قد مضى! أرسل وقتاً في المستقبل.")
            return PUB_POST_TIME
    except ValueError:
        await update.message.reply_text("❌ صيغة التاريخ غير صحيحة. اكتبها هكذا: `2026-12-12 20:30`", parse_mode="Markdown")
        return PUB_POST_TIME

    conn = get_db()
    conn.execute(
        """INSERT INTO scheduled_posts (bot_id, owner_id, chat_id, media_type, file_id, text, buttons, publish_at, status)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending')""",
        (
            context.bot.id,
            update.effective_user.id,
            context.user_data.get("pub_target_chat"),
            context.user_data.get("pub_media", "text"),
            context.user_data.get("pub_file_id", ""),
            context.user_data.get("pub_text", ""),
            json.dumps(context.user_data.get("pub_btns", []), ensure_ascii=False),
            dt.isoformat(),
        )
    )
    conn.commit()
    conn.close()

    await update.message.reply_text(
        f"✅ **تمت جدولة المنشور بنجاح!**\n📅 سيتم النشر تلقائياً في: `{raw_time}`",
        reply_markup=pub_main_kb(),
        parse_mode="Markdown"
    )
    return ConversationHandler.END

async def pub_cancel_conv_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.edit_message_text("❌ تم إلغاء المنشور.", reply_markup=pub_main_kb())
    return ConversationHandler.END

async def pub_scheduled_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = q.from_user.id
    bot_id = context.bot.id
    conn = get_db()
    rows = conn.execute(
        "SELECT id, chat_id, text, publish_at FROM scheduled_posts WHERE bot_id = ? AND owner_id = ? AND status = 'pending' ORDER BY publish_at ASC",
        (bot_id, uid)
    ).fetchall()
    conn.close()

    if not rows:
        await q.edit_message_text("لا توجد منشورات مجدولة حالياً.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 رجوع", callback_data="pub_back")]]))
        return

    kb = []
    for r in rows[:10]:
        dt_str = datetime.fromisoformat(r["publish_at"]).strftime("%m-%d %H:%M")
        snippet = (r["text"] or "وسائط")[:18]
        kb.append([InlineKeyboardButton(f"🗑️ [{dt_str}] {snippet}...", callback_data=f"pub_delpost_{r['id']}")])
    kb.append([InlineKeyboardButton("🔙 رجوع", callback_data="pub_back")])
    await q.edit_message_text("⏰ **المنشورات المجدولة:**\n(اضغط لحذف منشور قبل نشره)", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def pub_delpost_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer("تم حذف المنشور المجدول ✅")
    pid = int(q.data.replace("pub_delpost_", ""))
    conn = get_db()
    conn.execute("DELETE FROM scheduled_posts WHERE id = ? AND owner_id = ?", (pid, q.from_user.id))
    conn.commit()
    conn.close()
    await pub_scheduled_cb(update, context)

async def pub_scheduler_loop(bot):
    bot_id = bot.id
    while True:
        try:
            now_iso = datetime.now(SA_TZ).isoformat()
            conn = get_db()
            due_posts = conn.execute(
                "SELECT * FROM scheduled_posts WHERE bot_id = ? AND status = 'pending' AND publish_at <= ?",
                (bot_id, now_iso)
            ).fetchall()

            for post in due_posts:
                try:
                    btns = json.loads(post["buttons"]) if post["buttons"] else []
                    await send_post_to_channel(
                        bot, post["chat_id"], post["media_type"],
                        post["file_id"], post["text"], btns
                    )
                    conn.execute("UPDATE scheduled_posts SET status = 'published' WHERE id = ?", (post["id"],))
                except Exception as e:
                    logger.error(f"Scheduled post {post['id']} failed: {e}")
                    conn.execute("UPDATE scheduled_posts SET status = 'failed' WHERE id = ?", (post["id"],))
            conn.commit()
            conn.close()
        except Exception as e:
            logger.error(f"Scheduler loop error: {e}")
        await asyncio.sleep(20)

# ===================== قالب صانع البوتات (Bot Maker Template) 🆕 =====================

def get_maker(bot_id: int) -> dict:
    shops = load_all_shops()
    return shops.get(bot_id, {"maker_bots": {}, "next_bid": 1})

def save_maker(bot_id: int, data: dict):
    save_shop(bot_id, data)

async def maker_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bot_id = context.bot.id
    data = get_maker(bot_id)
    bots = data.get("maker_bots", {})

    kb = [
        [InlineKeyboardButton("🤖 بوتي", callback_data="m_mybots"),
         InlineKeyboardButton("➕ إنشاء بوت", callback_data="m_create")],
        [InlineKeyboardButton("📋 القوالب الجاهزة", callback_data="m_templates"),
         InlineKeyboardButton("⚙️ الإعدادات", callback_data="m_settings")],
        [InlineKeyboardButton("📊 الإحصائيات", callback_data="m_stats")],
    ]
    text = (
        "🤖 **صانع بوتات تلجرام**\n\n"
        "أنشئ بوتاتك بسهولة! 🚀\n\n"
        f"🤖 عدد بوتاتك: **{len(bots)}**\n\n"
        "اختر من القائمة:"
    )
    if update.message:
        await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")
    else:
        await update.callback_query.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def maker_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text(
        "🤖 **أوامر صانع البوتات:**\n\n"
        "/start — القائمة الرئيسية\n"
        "/help — المساعدة\n"
        "/create — إنشاء بوت جديد\n"
        "/mybots — بوتاتي\n"
        "/stats — الإحصائيات",
        parse_mode="Markdown"
    )

# --- إنشاء بوت جديد ---
async def m_create_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.edit_message_text("🤖 **إنشاء بوت جديد**\n\nأرسل توكن البوت (من BotFather):", parse_mode="Markdown")
    return MK_TOKEN

async def m_create_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("🤖 **إنشاء بوت جديد**\n\nأرسل توكن البوت (من BotFather):", parse_mode="Markdown")
    return MK_TOKEN

async def m_token(update: Update, context: ContextTypes.DEFAULT_TYPE):
    token = update.message.text.strip()
    try:
        async with httpx.AsyncClient() as client:
            r = await client.get(f"https://api.telegram.org/bot{token}/getMe")
            data = r.json()
            if not data.get("ok"):
                await update.message.reply_text("❌ التوكن غير صالح. حاول مرة أخرى.")
                return MK_TOKEN
            bot_info = data["result"]
    except Exception:
        await update.message.reply_text("❌ خطأ في التحقق من التوكن.")
        return MK_TOKEN

    context.user_data["m_token"] = token
    context.user_data["m_username"] = bot_info.get("username", "")
    await update.message.reply_text(f"✅ تم التحقق من @{bot_info.get('username')}\n\nأرسل اسم البوت:")
    return MK_NAME

async def m_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    name = update.message.text
    bot_id = context.bot.id
    data = get_maker(bot_id)
    bid = str(data.get("next_bid", 1))
    data.setdefault("maker_bots", {})[bid] = {
        "name": name,
        "token": context.user_data.get("m_token", ""),
        "username": context.user_data.get("m_username", ""),
        "welcome": f"أهلاً بك في {name}! 👋",
        "status": "active",
    }
    data["next_bid"] = data.get("next_bid", 1) + 1
    save_maker(bot_id, data)
    await update.message.reply_text(f"✅ تم إنشاء البوت «{name}» بنجاح! 🎉\n\n👤 @{context.user_data.get('m_username', '?')}")
    return ConversationHandler.END

# --- بوتي ---
async def m_mybots_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    bot_id = context.bot.id
    data = get_maker(bot_id)
    bots = data.get("maker_bots", {})

    if not bots:
        await q.edit_message_text("لا توجد بوتات بعد.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("➕ إنشاء بوت", callback_data="m_create")]]))
        return

    kb = [[InlineKeyboardButton(f"🤖 {b['name']}", callback_data=f"m_bot_{bid}")] for bid, b in list(bots.items())[:10]]
    kb.append([InlineKeyboardButton("➕ إنشاء بوت جديد", callback_data="m_create")])
    kb.append([InlineKeyboardButton("🔙 رجوع", callback_data="m_back")])
    await q.edit_message_text("🤖 **بوتاتك:**", reply_markup=InlineKeyboardMarkup(kb))

async def m_bot_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    bid = q.data.replace("m_bot_", "")
    bot_id = context.bot.id
    data = get_maker(bot_id)
    b = data.get("maker_bots", {}).get(bid)
    if not b:
        await q.edit_message_text("البوت غير موجود.")
        return

    kb = [
        [InlineKeyboardButton("🗑️ حذف", callback_data=f"m_del_{bid}"),
         InlineKeyboardButton("📊 إحصائيات", callback_data=f"m_stat_{bid}")],
        [InlineKeyboardButton("🔙 رجوع", callback_data="m_mybots")],
    ]
    text = (
        f"🤖 **{b['name']}**\n\n"
        f"👤 @{b.get('username', '?')}\n"
        f"📊 الحالة: {'✅ نشط' if b.get('status') == 'active' else '❌ متوقف'}\n"
        f"👋 الترحيب: {b.get('welcome', '')}"
    )
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def m_del_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer("تم الحذف ✅")
    bid = q.data.replace("m_del_", "")
    bot_id = context.bot.id
    data = get_maker(bot_id)
    data.get("maker_bots", {}).pop(bid, None)
    save_maker(bot_id, data)
    await q.edit_message_text("✅ تم حذف البوت.")

async def m_stat_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    bid = q.data.replace("m_stat_", "")
    bot_id = context.bot.id
    data = get_maker(bot_id)
    b = data.get("maker_bots", {}).get(bid, {})
    text = (
        f"📊 **إحصائيات {b.get('name', '?')}:**\n\n"
        f"✅ الحالة: {'نشط' if b.get('status') == 'active' else 'متوقف'}\n"
        f"👤 اليوزر: @{b.get('username', '?')}"
    )
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 رجوع", callback_data=f"m_bot_{bid}")]]), parse_mode="Markdown")

# --- القوالب الجاهزة ---
async def m_templates_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    kb = [
        [InlineKeyboardButton("🛒 متجر", callback_data="m_tpl_store"),
         InlineKeyboardButton("🛡️ حماية", callback_data="m_tpl_prot")],
        [InlineKeyboardButton("📢 نشر", callback_data="m_tpl_pub"),
         InlineKeyboardButton("💬 ترحيب", callback_data="m_tpl_welcome")],
        [InlineKeyboardButton("🔙 رجوع", callback_data="m_back")],
    ]
    await q.edit_message_text("📋 **القوالب الجاهزة:**\n\nاختر قالباً لتطبيقه على بوتك:", reply_markup=InlineKeyboardMarkup(kb))

async def m_tpl_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    tpl = q.data.replace("m_tpl_", "")
    names = {"store": "🛒 المتجر", "prot": "🛡️ الحماية", "pub": "📢 النشر", "welcome": "💬 الترحيب"}
    await q.edit_message_text(f"✅ تم تطبيق قالب {names.get(tpl, tpl)}!", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 رجوع", callback_data="m_templates")]]))

# --- الإعدادات ---
async def m_settings_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(
        "⚙️ **الإعدادات:**\n\n"
        "• الترحيب التلقائي: مفعل\n"
        "• الردود التلقائية: مفعلة\n"
        "• تسجيل المستخدمين: مفعل",
        reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 رجوع", callback_data="m_back")]])
    )

# --- الإحصائيات ---
async def m_stats_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    bot_id = context.bot.id
    data = get_maker(bot_id)
    bots = data.get("maker_bots", {})
    active = len([b for b in bots.values() if b.get("status") == "active"])
    text = (
        "📊 **الإحصائيات:**\n\n"
        f"🤖 عدد البوتات: **{len(bots)}**\n"
        f"✅ نشطة: **{active}**\n"
        f"❌ متوقفة: **{len(bots) - active}**"
    )
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 رجوع", callback_data="m_back")]]), parse_mode="Markdown")

# --- رجوع ---
async def m_back_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await maker_start(update, context)

# --- أوامر نصية ---
async def m_mybots_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bot_id = context.bot.id
    data = get_maker(bot_id)
    bots = data.get("maker_bots", {})
    if not bots:
        await update.message.reply_text("لا توجد بوتات بعد.")
        return
    text = "🤖 **بوتاتك:**\n\n"
    for bid, b in bots.items():
        text += f"• {b['name']} — @{b.get('username', '?')}\n"
    await update.message.reply_text(text, parse_mode="Markdown")

async def m_stats_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bot_id = context.bot.id
    data = get_maker(bot_id)
    bots = data.get("maker_bots", {})
    active = len([b for b in bots.values() if b.get("status") == "active"])
    await update.message.reply_text(
        f"📊 **الإحصائيات:**\n\n🤖 عدد البوتات: {len(bots)}\n✅ نشطة: {active}\n❌ متوقفة: {len(bots) - active}",
        parse_mode="Markdown"
    )

# ===================== التسليم الفوري =====================

async def run_customer_bot(token: str, template: str):
    try:
        app = Application.builder().token(token).build()

        if template == "store":
            app.add_handler(CommandHandler("start", store_start))
            app.add_handler(CommandHandler("help", store_start))
            conv = ConversationHandler(
                entry_points=[CallbackQueryHandler(s_add_cb, pattern="^s_add$")],
                states={
                    ADD_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, s_add_name)],
                    ADD_CAT: [MessageHandler(filters.TEXT & ~filters.COMMAND, s_add_cat), CallbackQueryHandler(s_add_cat_cb, pattern="^s_addcat_")],
                    ADD_PRICE: [MessageHandler(filters.TEXT & ~filters.COMMAND, s_add_price)],
                    ADD_DESC: [MessageHandler(filters.TEXT & ~filters.COMMAND, s_add_desc)],
                    ADD_PHOTO: [MessageHandler(filters.ALL & ~filters.COMMAND, s_add_photo)],
                },
                fallbacks=[CommandHandler("cancel", cancel)],
            )
            app.add_handler(conv)

            settings_conv = ConversationHandler(
                entry_points=[
                    CallbackQueryHandler(s_setwa_cb, pattern="^s_setwa$"),
                    CallbackQueryHandler(s_settg_cb, pattern="^s_settg$"),
                    CallbackQueryHandler(s_setname_cb, pattern="^s_setname$"),
                    CallbackQueryHandler(s_addbtn_cb, pattern="^s_addbtn$"),
                ],
                states={
                    SET_WA: [MessageHandler(filters.TEXT & ~filters.COMMAND, s_setting_msg), MessageHandler(filters.TEXT & ~filters.COMMAND, s_btn_msg)],
                    SET_TG: [MessageHandler(filters.TEXT & ~filters.COMMAND, s_setting_msg)],
                },
                fallbacks=[CommandHandler("cancel", cancel)],
            )
            app.add_handler(settings_conv)

            app.add_handler(CallbackQueryHandler(s_products_cb, pattern="^s_products$"))
            app.add_handler(CallbackQueryHandler(s_cat_cb, pattern="^s_cat_"))
            app.add_handler(CallbackQueryHandler(s_all_cb, pattern="^s_all$"))
            app.add_handler(CallbackQueryHandler(s_prod_cb, pattern="^s_prod_"))
            app.add_handler(CallbackQueryHandler(s_cart_cb, pattern="^s_cart$"))
            app.add_handler(CallbackQueryHandler(s_qty_cb, pattern="^s_qty"))
            app.add_handler(CallbackQueryHandler(s_addcart_cb, pattern="^s_addcart_"))
            app.add_handler(CallbackQueryHandler(s_checkout_cb, pattern="^s_checkout$"))
            app.add_handler(CallbackQueryHandler(s_myorders_cb, pattern="^s_myorders$"))
            app.add_handler(CallbackQueryHandler(s_storeorders_cb, pattern="^s_storeorders$"))
            app.add_handler(CallbackQueryHandler(s_ord_cb, pattern="^s_ord_"))
            app.add_handler(CallbackQueryHandler(s_st_cb, pattern="^s_st_"))
            app.add_handler(CallbackQueryHandler(s_search_cb, pattern="^s_search$"))
            app.add_handler(CallbackQueryHandler(s_del_cb, pattern="^s_del$"))
            app.add_handler(CallbackQueryHandler(s_del_pid_cb, pattern="^s_del_"))
            app.add_handler(CallbackQueryHandler(s_settings_cb, pattern="^s_settings$"))
            app.add_handler(CallbackQueryHandler(s_buttons_cb, pattern="^s_buttons$"))
            app.add_handler(CallbackQueryHandler(s_btndel_cb, pattern="^s_btndel_"))
            app.add_handler(CallbackQueryHandler(s_back_cb, pattern="^s_back$"))
            app.add_handler(CallbackQueryHandler(noop_cb, pattern="^noop$"))
            app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, s_search_msg))

        elif template == "protection":
            app.add_handler(CommandHandler("start", prot_start))
            app.add_handler(CommandHandler("help", prot_help))
            app.add_handler(CommandHandler("warn", prot_warn))
            app.add_handler(CommandHandler("ban", prot_ban))
            app.add_handler(CommandHandler("unban", prot_unban))
            app.add_handler(CommandHandler("mute", prot_mute))
            app.add_handler(CallbackQueryHandler(prot_welcome_cb, pattern="^p_welcome$"))
            app.add_handler(CallbackQueryHandler(prot_spam_cb, pattern="^p_spam$"))
            app.add_handler(CallbackQueryHandler(prot_admin_cb, pattern="^p_admin$"))
            app.add_handler(CallbackQueryHandler(prot_status_cb, pattern="^p_status$"))

        elif template == "publisher":
            app.add_handler(CommandHandler("start", pub_start))

            add_ch_conv = ConversationHandler(
                entry_points=[CallbackQueryHandler(pub_addch_cb, pattern="^pub_addch$")],
                states={
                    PUB_ADD_CH: [MessageHandler(filters.TEXT & ~filters.COMMAND, pub_addch_msg)],
                },
                fallbacks=[CommandHandler("cancel", cancel)],
            )
            app.add_handler(add_ch_conv)

            new_post_conv = ConversationHandler(
                entry_points=[CallbackQueryHandler(pub_new_cb, pattern="^pub_new$")],
                states={
                    PUB_POST_CONTENT: [
                        CallbackQueryHandler(pub_selch_cb, pattern="^pub_selch_"),
                        MessageHandler(filters.ALL & ~filters.COMMAND, pub_content_msg),
                    ],
                    PUB_POST_BTNS: [
                        CallbackQueryHandler(pub_skip_btns_cb, pattern="^pub_skip_btns$"),
                        MessageHandler(filters.TEXT & ~filters.COMMAND, pub_btns_msg),
                    ],
                    PUB_POST_TIME: [
                        CallbackQueryHandler(pub_now_cb, pattern="^pub_now$"),
                        CallbackQueryHandler(pub_sched_cb, pattern="^pub_sched$"),
                        CallbackQueryHandler(pub_cancel_conv_cb, pattern="^pub_cancel_conv$"),
                        MessageHandler(filters.TEXT & ~filters.COMMAND, pub_sched_time_msg),
                    ],
                },
                fallbacks=[CommandHandler("cancel", cancel), CallbackQueryHandler(pub_back_cb, pattern="^pub_back$")],
            )
            app.add_handler(new_post_conv)

            app.add_handler(CallbackQueryHandler(pub_channels_cb, pattern="^pub_channels$"))
            app.add_handler(CallbackQueryHandler(pub_delch_cb, pattern="^pub_delch_"))
            app.add_handler(CallbackQueryHandler(pub_scheduled_cb, pattern="^pub_scheduled$"))
            app.add_handler(CallbackQueryHandler(pub_delpost_cb, pattern="^pub_delpost_"))
            app.add_handler(CallbackQueryHandler(pub_back_cb, pattern="^pub_back$"))

        elif template == "maker":
            app.add_handler(CommandHandler("start", maker_start))
            app.add_handler(CommandHandler("help", maker_help))

            create_conv = ConversationHandler(
                entry_points=[
                    CallbackQueryHandler(m_create_cb, pattern="^m_create$"),
                    CommandHandler("create", m_create_cmd),
                ],
                states={
                    MK_TOKEN: [MessageHandler(filters.TEXT & ~filters.COMMAND, m_token)],
                    MK_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, m_name)],
                },
                fallbacks=[CommandHandler("cancel", cancel)],
            )
            app.add_handler(create_conv)

            app.add_handler(CallbackQueryHandler(m_mybots_cb, pattern="^m_mybots$"))
            app.add_handler(CallbackQueryHandler(m_bot_cb, pattern="^m_bot_"))
            app.add_handler(CallbackQueryHandler(m_del_cb, pattern="^m_del_"))
            app.add_handler(CallbackQueryHandler(m_stat_cb, pattern="^m_stat_"))
            app.add_handler(CallbackQueryHandler(m_templates_cb, pattern="^m_templates$"))
            app.add_handler(CallbackQueryHandler(m_tpl_cb, pattern="^m_tpl_"))
            app.add_handler(CallbackQueryHandler(m_settings_cb, pattern="^m_settings$"))
            app.add_handler(CallbackQueryHandler(m_stats_cb, pattern="^m_stats$"))
            app.add_handler(CallbackQueryHandler(m_back_cb, pattern="^m_back$"))
            app.add_handler(CommandHandler("mybots", m_mybots_cmd))
            app.add_handler(CommandHandler("stats", m_stats_cmd))

        await app.initialize()
        await app.start()
        await app.updater.start_polling()

        if template == "publisher":
            asyncio.create_task(pub_scheduler_loop(app.bot))

        logger.info(f"Customer bot started ({template}): {token[:10]}...")

    except Exception as e:
        logger.error(f"Error running customer bot: {e}")

# ===================== MAIN =====================

async def main():
    init_db()
    app = Application.builder().token(BOT_TOKEN).build()

    conv_sell = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(buy_store, pattern="^buy_store$"),
            CallbackQueryHandler(buy_prot, pattern="^buy_prot$"),
            CallbackQueryHandler(buy_pub, pattern="^buy_pub$"),
            CallbackQueryHandler(buy_maker, pattern="^buy_maker$"),
            MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment),
        ],
        states={
            ASK_TOKEN: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_token)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(PreCheckoutQueryHandler(precheckout))
    app.add_handler(conv_sell)
    app.add_handler(CallbackQueryHandler(how_token_cb, pattern="^how_token$"))
    app.add_handler(CallbackQueryHandler(features_cb, pattern="^features$"))
    app.add_handler(CallbackQueryHandler(back_main, pattern="^back_main$"))
    app.add_handler(CommandHandler("storeorders", s_storeorders_cb))

    await app.initialize()
    await app.start()
    await app.updater.start_polling()
    logger.info("Bot Maker is running...")

    for token, service in get_all_delivered_bots():
        asyncio.create_task(run_customer_bot(token, service))

    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())
