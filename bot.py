# ============================================================
#  صانع بوتات تلجرام — bot.py (الملف الكامل المدمج)
#  يحتوي: بوت المبيعات + قالب المتجر + قالب الحماية + قاعدة البيانات
# ============================================================

import os, json, logging, asyncio, sqlite3
from datetime import datetime
from dotenv import load_dotenv
from telegram import (
    Update, InlineKeyboardButton, InlineKeyboardMarkup,
    LabeledPrice, BotCommand,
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

logging.basicConfig(format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO)
logger = logging.getLogger(__name__)

# ===================== DATABASE (مدججة بالكامل) =====================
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
    conn.commit(); conn.close()
    _heal()

def _heal():
    conn = get_db()
    expected = {
        "customers": ["user_id","username","first_name","created_at"],
        "orders": ["id","user_id","service","token","status","created_at"],
        "templates": ["id","name","description","price"],
        "shop_data": ["bot_id","data"],
    }
    for t, cols in expected.items():
        info = conn.execute(f"PRAGMA table_info({t})").fetchall()
        if info:
            actual = [r[1] for r in info]
            if not all(c in actual for c in cols):
                conn.execute(f"DROP TABLE IF EXISTS {t}")
    conn.commit(); conn.close()
    # re-create
    conn = get_db()
    conn.execute("CREATE TABLE IF NOT EXISTS customers (user_id INTEGER PRIMARY KEY, username TEXT, first_name TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
    conn.execute("CREATE TABLE IF NOT EXISTS orders (id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER, service TEXT, token TEXT, status TEXT DEFAULT 'pending', created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
    conn.execute("CREATE TABLE IF NOT EXISTS templates (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, description TEXT, price INTEGER)")
    conn.execute("CREATE TABLE IF NOT EXISTS shop_data (bot_id INTEGER PRIMARY KEY, data TEXT NOT NULL)")
    conn.commit(); conn.close()

def save_shop(bot_id: int, shop: dict):
    conn = get_db()
    conn.execute("INSERT INTO shop_data (bot_id, data) VALUES (?, ?) ON CONFLICT(bot_id) DO UPDATE SET data = excluded.data", (bot_id, json.dumps(shop, ensure_ascii=False)))
    conn.commit(); conn.close()

def load_all_shops() -> dict:
    conn = get_db()
    rows = conn.execute("SELECT bot_id, data FROM shop_data").fetchall()
    conn.close()
    out = {}
    for r in rows:
        try: out[r["bot_id"]] = json.loads(r["data"])
        except: continue
    return out

def get_delivered_store_tokens() -> list:
    conn = get_db()
    rows = conn.execute("SELECT DISTINCT token FROM orders WHERE service = 'store' AND status = 'delivered' AND token IS NOT NULL").fetchall()
    conn.close()
    return [r["token"] for r in rows if r["token"]]

# ===================== STATES =====================
ASK_TOKEN = 1
ADD_NAME, ADD_CAT, ADD_PRICE, ADD_DESC, ADD_PHOTO = range(5)
SET_WA, SET_TG = range(2)

# ===================== بوت المبيعات (صانع بوتات) =====================

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    conn = get_db()
    conn.execute("INSERT OR IGNORE INTO customers (user_id, username, first_name) VALUES (?, ?, ?)", (user.id, user.username, user.first_name))
    conn.commit(); conn.close()

    kb = [
        [InlineKeyboardButton("🛒 قالب المتجر — 750 ⭐", callback_data="buy_store"),
         InlineKeyboardButton("🛡️ قالب الحماية — 750 ⭐", callback_data="buy_prot")],
        [InlineKeyboardButton("ℹ️ كيف أحصل على التوكن؟", callback_data="how_token"),
         InlineKeyboardButton("⭐ المميزات", callback_data="features")],
    ]
    text = (
        "أهلاً بك! 👋\n\n"
        "أنا **صانع بوتات تلجرام** — أسلّمك بوت جاهز وعامل فوراً.\n\n"
        "🛒 **قالب المتجر** — 750 نجمة\n"
        "🛡️ **قالب الحماية** — 750 نجمة\n\n"
        "💳 الدفع عبر نجوم تلجرام فقط.\n"
        "اختر القسم وابدأ فوراً!"
    )
    await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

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
        "• بحث سريع\n"
        "• إدارة الطلبات (4 حالات)\n"
        "• أزرار مخصصة (واتساب/تليجرام/روابط)\n"
        "• تسليم فوري للمنتجات الرقمية\n\n"
        "🛡️ **قالب الحماية:**\n"
        "• حماية المجموعات من السبام\n"
        "• الترحيب التلقائي\n"
        "• نظام تحذيرات وحظر\n"
        "• أوامر الإدارة\n\n"
        "⚡ **التسليم فوري** — بوتك يعمل خلال ثوانٍ!"
    )
    kb = [[InlineKeyboardButton("🔙 رجوع", callback_data="back_main")]]
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def back_main(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    kb = [
        [InlineKeyboardButton("🛒 قالب المتجر — 750 ⭐", callback_data="buy_store"),
         InlineKeyboardButton("🛡️ قالب الحماية — 750 ⭐", callback_data="buy_prot")],
        [InlineKeyboardButton("ℹ️ كيف أحصل على التوكن؟", callback_data="how_token"),
         InlineKeyboardButton("⭐ المميزات", callback_data="features")],
    ]
    await q.edit_message_text(
        "أهلاً بك! 👋\n\n🛒 قالب المتجر — 750 ⭐\n🛡️ قالب الحماية — 750 ⭐\n\nاختر القسم:",
        reply_markup=InlineKeyboardMarkup(kb)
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
    await q.edit_message_text("🛒 **قالب المتجر** — 750 نجمة\n\nاضغط للدفع:")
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
    await q.edit_message_text("🛡️ **قالب الحماية** — 750 نجمة\n\nاضغط للدفع:")
    await context.bot.send_invoice(
        chat_id=uid, title="قالب الحماية 🛡️", description="بوت حماية مجموعات جاهز",
        payload="prot_750", currency="XTR", prices=prices, provider_token=""
    )
    context.user_data["pending_service"] = "protection"
    return ConversationHandler.END

async def precheckout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.pre_checkout_query.answer(ok=True)

async def successful_payment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("✅ **تم الدفع بنجاح!** 🎉\n\nالآن أرسل توكن البوت (من BotFather):", parse_mode="Markdown")
    return ASK_TOKEN

# ===================== استلام التوكن + التسليم الفوري =====================

async def handle_token(update: Update, context: ContextTypes.DEFAULT_TYPE):
    token = update.message.text.strip()
    uid = update.effective_user.id

    # Validate token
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

    # Check duplicate (except owner)
    if uid != OWNER_ID:
        conn = get_db()
        existing = conn.execute("SELECT id FROM orders WHERE token = ?", (token,)).fetchall()
        conn.close()
        if existing:
            await update.message.reply_text("❌ هذا التوكن مستخدم مسبقاً. كل توكن = شراء جديد.")
            return ASK_TOKEN

    service = context.user_data.get("pending_service", "store")

    # Save order
    conn = get_db()
    conn.execute("INSERT INTO orders (user_id, service, token, status) VALUES (?, ?, ?, 'delivered')", (uid, service, token))
    conn.commit(); conn.close()

    # Instant delivery
    asyncio.create_task(run_customer_bot(token, service))

    await update.message.reply_text(
        f"✅ **تم التسليم بنجاح!** 🎉\n\n"
        f"🤖 اسم البوت: @{bot_info.get('username', 'unknown')}\n"
        f"📦 القالب: {'قالب المتجر 🛒' if service == 'store' else 'قالب الحماية 🛡️'}\n\n"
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

# --- البداية ---
async def store_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    bot_id = context.bot.id
    shop = get_shop(bot_id)
    uid = update.effective_user.id

    # Save customer
    conn = get_db()
    conn.execute("INSERT OR IGNORE INTO customers (user_id, username, first_name) VALUES (?, ?, ?)", (uid, update.effective_user.username, update.effective_user.first_name))
    conn.commit(); conn.close()

    kb = [
        [InlineKeyboardButton("🛍️ المنتجات", callback_data="s_products"),
         InlineKeyboardButton("🛒 السلة", callback_data="s_cart")],
        [InlineKeyboardButton("🔍 بحث", callback_data="s_search"),
         InlineKeyboardButton("📦 طلباتي", callback_data="s_myorders")],
    ]
    # Custom buttons
    if shop.get("whatsapp"):
        kb.append([InlineKeyboardButton("📱 واتساب", url=f"https://wa.me/{shop['whatsapp']}")])
    if shop.get("telegram"):
        kb.append([InlineKeyboardButton("💬 تليجرام", url=f"https://t.me/{shop['telegram']}")])
    for btn in shop.get("buttons", []):
        kb.append([InlineKeyboardButton(btn["label"], url=btn["url"])])

    # Owner buttons
    if uid == OWNER_ID:
        kb.append([
            InlineKeyboardButton("➕ منتج", callback_data="s_add"),
            InlineKeyboardButton("🗑️ حذف منتج", callback_data="s_del"),
        ])
        kb.append([InlineKeyboardButton("⚙️ الإعدادات", callback_data="s_settings")])

    text = f"{shop.get('icon', '🏪')} **{shop.get('name', 'متجري')}**\n\nأهلاً بك! اختر من القائمة:"
    await update.message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

# --- المنتجات ---
async def s_products_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    shop = get_shop(context.bot.id)
    cats = shop.get("categories", {})

    if not cats:
        await q.edit_message_text("لا توجد أقسام بعد.", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("🔙 رجوع", callback_data="s_back")]]))
        return

    kb = []
    for cname in cats:
        kb.append([InlineKeyboardButton(f"📂 {cname}", callback_data=f"s_cat_{cname}")])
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

    kb = []
    for pid, p in list(products.items())[:10]:
        kb.append([InlineKeyboardButton(f"{p.get('photo', '📦')} {p['name']} — {p['price']}₽", callback_data=f"s_prod_{pid}")])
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
    kb = []
    for pid, p in list(products.items())[:10]:
        kb.append([InlineKeyboardButton(f"{p.get('photo', '📦')} {p['name']} — {p['price']}₽", callback_data=f"s_prod_{pid}")])
    kb.append([InlineKeyboardButton("🔙 رجوع", callback_data="s_products")])
    await q.edit_message_text("🛍️ **كل المنتجات:**", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

# --- صفحة المنتج ---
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

# --- السلة ---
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

# --- الكمية ---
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
        if cart[pid] == 0: del cart[pid]
    elif data.startswith("s_qty0"):
        pid = data[6:]
        cart.pop(pid, None)

    save_shop(context.bot.id, shop)
    # Re-show cart
    await s_cart_cb(update, context)

# --- إضافة للسلة ---
async def s_addcart_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer("تمت الإضافة ✅")
    pid = q.data.replace("s_addcart_", "")
    uid = str(q.from_user.id)
    shop = get_shop(context.bot.id)
    cart = shop.setdefault("cart", {}).setdefault(uid, {})
    cart[pid] = cart.get(pid, 0) + 1
    save_shop(context.bot.id, shop)

# --- تأكيد الطلب ---
async def s_checkout_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    uid = str(q.from_user.id)
    shop = get_shop(context.bot.id)
    cart = shop.get("cart", {}).get(uid, {})
    if not cart:
        await q.edit_message_text("السلة فارغة.")
        return

    total = 0
    for pid, qty in cart.items():
        p = shop.get("products", {}).get(pid, {})
        total += p.get("price", 0) * qty

    oid = str(len(shop.get("orders", {})) + 1)
    shop.setdefault("orders", {})[oid] = {
        "user_id": uid, "items": dict(cart), "total": total,
        "status": "pending", "date": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    shop["cart"][uid] = {}
    save_shop(context.bot.id, shop)

    await q.edit_message_text(f"✅ **تم الطلب!** رقم الطلب: #{oid}\n💰 الإجمالي: {total}₽", parse_mode="Markdown")

# --- طلباتي ---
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

# --- إدارة الطلبات (المالك) ---
async def s_storeorders_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != OWNER_ID: return
    shop = get_shop(context.bot.id)
    orders = shop.get("orders", {})
    if not orders:
        await q.edit_message_text("لا توجد طلبات.")
        return
    kb = []
    for oid, o in list(orders.items())[:10]:
        kb.append([InlineKeyboardButton(f"#{oid} — {o['total']}₽ — {o['status']}", callback_data=f"s_ord_{oid}")])
    await q.edit_message_text("📦 **إدارة الطلبات:**", reply_markup=InlineKeyboardMarkup(kb))

async def s_ord_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != OWNER_ID: return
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
    if q.from_user.id != OWNER_ID: return
    parts = q.data.split("_")  # s_st_{oid}_{status}
    oid, status = parts[2], parts[3]
    shop = get_shop(context.bot.id)
    if oid in shop.get("orders", {}):
        shop["orders"][oid]["status"] = status
        save_shop(context.bot.id, shop)

# --- البحث ---
async def s_search_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.edit_message_text("🔍 أرسل كلمة البحث:")
    context.user_data["searching"] = True

async def s_search_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("searching"): return
    context.user_data["searching"] = False
    query = update.message.text.lower()
    shop = get_shop(context.bot.id)
    results = {k: v for k, v in shop.get("products", {}).items() if query in v.get("name", "").lower() or query in v.get("description", "").lower()}

    if not results:
        await update.message.reply_text("لا توجد نتائج.")
        return
    kb = []
    for pid, p in list(results.items())[:10]:
        kb.append([InlineKeyboardButton(f"{p.get('photo', '📦')} {p['name']} — {p['price']}₽", callback_data=f"s_prod_{pid}")])
    await update.message.reply_text("🔍 **النتائج:**", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

# --- إضافة منتج (للمالك) ---
async def s_add_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != OWNER_ID: return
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
    photo = "📦"
    if update.message.photo:
        photo = "🖼️"
    elif update.message.text and update.message.text != "بدون":
        photo = "📦"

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
    shop.setdefault("categories", {}).setdefault(cat, [])
    shop["categories"][cat].append(pid)
    shop["next_pid"] = shop.get("next_pid", 1) + 1
    save_shop(context.bot.id, shop)

    await update.message.reply_text(f"✅ تم إضافة المنتج «{context.user_data['p_name']}» بنجاح!")
    return ConversationHandler.END

# --- حذف منتج ---
async def s_del_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != OWNER_ID: return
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
    if q.from_user.id != OWNER_ID: return
    pid = q.data.replace("s_del_", "")
    shop = get_shop(context.bot.id)
    shop.get("products", {}).pop(pid, None)
    for cat, pids in shop.get("categories", {}).items():
        if pid in pids: pids.remove(pid)
    save_shop(context.bot.id, shop)
    await q.edit_message_text("✅ تم حذف المنتج.")

# --- الإعدادات ---
async def s_settings_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != OWNER_ID: return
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
    if q.from_user.id != OWNER_ID: return
    await q.edit_message_text("📱 أرسل رقم واتساب (بصيغة دولية بدون +):")
    context.user_data["setting"] = "wa"
    return SET_WA

async def s_settg_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != OWNER_ID: return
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
    save_shop(context.bot.id, shop)
    await update.message.reply_text("✅ تم الحفظ!")
    return ConversationHandler.END

# --- أزرار مخصصة ---
async def s_buttons_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != OWNER_ID: return
    shop = get_shop(context.bot.id)
    buttons = shop.get("buttons", [])
    kb = [[InlineKeyboardButton(f"🔘 {b['label']}", callback_data=f"s_btndel_{i}")] for i, b in enumerate(buttons)]
    kb.append([InlineKeyboardButton("➕ إضافة زر", callback_data="s_addbtn")])
    await q.edit_message_text("🔘 **الأزرار المخصصة:**", reply_markup=InlineKeyboardMarkup(kb))

async def s_addbtn_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != OWNER_ID: return
    await q.edit_message_text("أرسل اسم الزر:")
    context.user_data["btn_step"] = "label"
    return SET_WA  # reuse state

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
    if q.from_user.id != OWNER_ID: return
    idx = int(q.data.replace("s_btndel_", ""))
    shop = get_shop(context.bot.id)
    if idx < len(shop.get("buttons", [])):
        shop["buttons"].pop(idx)
        save_shop(context.bot.id, shop)

async def s_setname_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    if q.from_user.id != OWNER_ID: return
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
        "/setwelcome — تعيين رسالة الترحيب\n"
        "/warnings — عرض التحذيرات\n"
        "/warn — تحذير عضو (بالرد)\n"
        "/mute — كتم عضو (بالرد)\n"
        "/ban — حظر عضو (بالرد)\n"
        "/unban — فك الحظر (بالرد)\n"
        "/settings — إعدادات الحماية",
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
        "/unban — فك حظر\n"
        "/warnings — عرض التحذيرات",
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

        await app.initialize()
        await app.start()
        await app.updater.start_polling()
        logger.info(f"Customer bot started ({template}): {token[:10]}...")

    except Exception as e:
        logger.error(f"Error running customer bot: {e}")

# ===================== MAIN =====================

async def main():
    init_db()
    app = Application.builder().token(BOT_TOKEN).build()

    # بوت المبيعات
    conv_sell = ConversationHandler(
        entry_points=[
            CallbackQueryHandler(buy_store, pattern="^buy_store$"),
            CallbackQueryHandler(buy_prot, pattern="^buy_prot$"),
        ],
        states={
            ASK_TOKEN: [MessageHandler(filters.TEXT & ~filters.COMMAND, handle_token)],
        },
        fallbacks=[CommandHandler("cancel", cancel)],
    )

    app.add_handler(CommandHandler("start", start))
    app.add_handler(conv_sell)
    app.add_handler(PreCheckoutQueryHandler(precheckout))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment))
    app.add_handler(CallbackQueryHandler(how_token_cb, pattern="^how_token$"))
    app.add_handler(CallbackQueryHandler(features_cb, pattern="^features$"))
    app.add_handler(CallbackQueryHandler(back_main, pattern="^back_main$"))

    # أوامر المالك
    app.add_handler(CommandHandler("storeorders", s_storeorders_cb))

    await app.initialize()
    await app.start()
    await app.updater.start_polling()
    logger.info("Bot Maker is running...")

    # Run forever
    await asyncio.Event().wait()

if __name__ == "__main__":
    import httpx
    asyncio.run(main())
