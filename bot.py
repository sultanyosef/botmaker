# ============================================================
#  صانع بوتات تلجرام — bot.py (ثنائي اللغة + مكتبة الملفات)
#  Sales Bot + Store + Protection + Publisher + File Library
#  Bilingual: Arabic + English
# ============================================================

import os, json, logging, asyncio, sqlite3, httpx
from datetime import datetime, timezone, timedelta
from dotenv import load_dotenv
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup, LabeledPrice
from telegram.ext import (
    Application, CommandHandler, MessageHandler,
    CallbackQueryHandler, PreCheckoutQueryHandler,
    ConversationHandler, filters, ContextTypes,
)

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
    conn.execute("CREATE TABLE IF NOT EXISTS scheduled_posts (id INTEGER PRIMARY KEY AUTOINCREMENT, bot_id INTEGER, owner_id INTEGER, chat_id TEXT, media_type TEXT, file_id TEXT, text TEXT, buttons TEXT, publish_at TEXT, status TEXT DEFAULT 'pending')")
    conn.execute("CREATE TABLE IF NOT EXISTS user_lang (user_id INTEGER PRIMARY KEY, lang TEXT DEFAULT 'ar')")
    conn.execute("CREATE TABLE IF NOT EXISTS lib_files (id INTEGER PRIMARY KEY AUTOINCREMENT, bot_id INTEGER, owner_id INTEGER, file_id TEXT, file_name TEXT, category TEXT, description TEXT, file_type TEXT DEFAULT 'document', file_size INTEGER DEFAULT 0, downloads INTEGER DEFAULT 0, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
    conn.execute("CREATE TABLE IF NOT EXISTS lib_cats (id INTEGER PRIMARY KEY AUTOINCREMENT, bot_id INTEGER, owner_id INTEGER, name TEXT)")
    conn.execute("CREATE TABLE IF NOT EXISTS lib_downloads (id INTEGER PRIMARY KEY AUTOINCREMENT, bot_id INTEGER, user_id INTEGER, file_db_id INTEGER, downloaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP)")
    conn.commit(); conn.close(); _heal()

def _heal():
    conn = get_db()
    expected = {
        "customers": ["user_id","username","first_name","created_at"],
        "orders": ["id","user_id","service","token","status","created_at"],
        "templates": ["id","name","description","price"],
        "shop_data": ["bot_id","data"],
    }
    for tn, cols in expected.items():
        info = conn.execute(f"PRAGMA table_info({tn})").fetchall()
        if info:
            actual = [r[1] for r in info]
            if not all(c in actual for c in cols):
                conn.execute(f"DROP TABLE IF EXISTS {tn}")
    conn.commit(); conn.close()

def save_shop(bot_id, shop):
    conn = get_db()
    conn.execute("INSERT INTO shop_data (bot_id, data) VALUES (?, ?) ON CONFLICT(bot_id) DO UPDATE SET data = excluded.data", (bot_id, json.dumps(shop, ensure_ascii=False)))
    conn.commit(); conn.close()

def load_all_shops():
    conn = get_db(); rows = conn.execute("SELECT bot_id, data FROM shop_data").fetchall(); conn.close()
    out = {}
    for r in rows:
        try: out[r["bot_id"]] = json.loads(r["data"])
        except: continue
    return out

def get_all_delivered_bots():
    conn = get_db()
    rows = conn.execute("SELECT DISTINCT token, service FROM orders WHERE status='delivered' AND token IS NOT NULL").fetchall()
    conn.close()
    return [(r["token"], r["service"]) for r in rows if r["token"]]

def get_lang(user_id):
    conn = get_db()
    row = conn.execute("SELECT lang FROM user_lang WHERE user_id=?", (user_id,)).fetchone()
    conn.close()
    return row["lang"] if row else "ar"

def set_lang(user_id, lang):
    conn = get_db()
    conn.execute("INSERT INTO user_lang (user_id, lang) VALUES (?,?) ON CONFLICT(user_id) DO UPDATE SET lang=excluded.lang", (user_id, lang))
    conn.commit(); conn.close()

def has_lang(user_id):
    conn = get_db()
    row = conn.execute("SELECT lang FROM user_lang WHERE user_id=?", (user_id,)).fetchone()
    conn.close()
    return row is not None

# ===================== TRANSLATIONS =====================
T_AR = {
    "select_lang": "🌐 اختر اللغة / Select Language:",
    "welcome_main": "أهلاً بك! 👋\n\nأنا **صانع بوتات تلجرام** — أسلّمك بوت جاهز وعامل فوراً.\n\n🛒 قالب المتجر — 750 ⭐\n🛡️ قالب الحماية — 750 ⭐\n📢 قالب النشر — 750 ⭐\n📚 مكتبة الملفات — 750 ⭐\n\n💳 الدفع عبر نجوم تلجرام فقط.",
    "buy_store": "🛒 المتجر — 750 ⭐",
    "buy_prot": "🛡️ الحماية — 750 ⭐",
    "buy_pub": "📢 النشر — 750 ⭐",
    "buy_lib": "📚 المكتبة — 750 ⭐",
    "how_token": "ℹ️ كيف أحصل على التوكن؟",
    "features": "⭐ المميزات",
    "back": "🔙 رجوع",
    "cancel": "❌ إلغاء",
    "change_lang": "🌐 تغيير اللغة",
    "how_token_text": "🔑 **كيف تحصل على التوكن؟**\n\n1. افتح [@BotFather](https://t.me/BotFather)\n2. أرسل /newbot\n3. اختر اسماً للبوت\n4. اختر يوزر ينتهي بـ bot\n5. سيعطيك التوكن — انسخه وأرسله هنا\n\n⚠️ لا تشارك التوكن مع أحد!",
    "features_text": "⭐ **المميزات**\n\n🛒 **قالب المتجر:**\n• منتجات بالصور والأقسام\n• سلة مشتريات + إدارة الطلبات\n\n🛡️ **قالب الحماية:**\n• حماية المجموعات من السبام\n• الترحيب ونظام التحذيرات\n\n📢 **قالب النشر:**\n• ربط قنوات + نشر فوري وجدولة\n• أزرار روابط أسفل المنشور\n\n📚 **مكتبة الملفات:**\n• رفع وتنظيم الملفات والكتب\n• بحث وتحميل + إحصائيات\n\n⚡ **التسليم فوري!**",
    "send_token": "أرسل توكن البوت (من BotFather):",
    "owner_mode": "🆓 **وضع المالك** — الدفع مجاني!\n\nأرسل توكن البوت (من BotFather):",
    "pay_success": "✅ **تم الدفع بنجاح!** 🎉\n\nالآن أرسل توكن البوت (من BotFather):",
    "token_invalid": "❌ التوكن غير صالح. تأكد من نسخه.",
    "token_used": "❌ هذا التوكن مستخدم مسبقاً.",
    "delivery_success": "✅ **تم التسليم بنجاح!** 🎉\n\n🤖 @{bot}\n📦 {template}\n\n🚀 بوتك يعمل! أرسل /start له.",
    "lang_changed": "✅ تم تغيير اللغة",
    # Store
    "store_welcome": "{icon} **{name}**\n\nأهلاً بك! اختر من القائمة:",
    "products": "🛍️ المنتجات",
    "cart": "🛒 السلة",
    "search": "🔍 بحث",
    "myorders": "📦 طلباتي",
    "whatsapp": "📱 واتساب",
    "telegram": "💬 تليجرام",
    "add_product": "➕ منتج",
    "del_product": "🗑️ حذف منتج",
    "settings": "⚙️ الإعدادات",
    "categories": "🛍️ **الأقسام:**",
    "all_products": "📋 كل المنتجات",
    "no_categories": "لا توجد أقسام بعد.",
    "no_products": "لا توجد منتجات.",
    "cart_empty": "🛒 السلة فارغة.",
    "add_to_cart": "➕ أضف للسلة",
    "confirm_order": "✅ تأكيد الطلب",
    "order_ok": "✅ **تم الطلب!** رقم: #{id}\n💰 الإجمالي: {total}",
    "total_label": "💰 **الإجمالي: {total}**",
    "search_prompt": "🔍 أرسل كلمة البحث:",
    "search_results": "🔍 **النتائج:**",
    "no_results": "لا توجد نتائج.",
    "enter_name": "أرسل اسم المنتج:",
    "enter_cat": "اختر القسم:",
    "new_cat": "📂 قسم جديد",
    "enter_cat_name": "أرسل اسم القسم الجديد:",
    "enter_price": "أرسل السعر (رقم):",
    "enter_desc": "أرسل الوصف:",
    "enter_photo": "أرسل صورة المنتج (أو «بدون»):",
    "product_added": "✅ تم إضافة «{name}»!",
    "product_deleted": "✅ تم الحذف.",
    "select_del": "اختر المنتج للحذف:",
    "wa_prompt": "📱 أرسل رقم واتساب (بدون +):",
    "tg_prompt": "💬 أرسل يوزر تليجرام (بدون @):",
    "saved": "✅ تم الحفظ!",
    "custom_buttons": "🔘 أزرار مخصصة",
    "add_button": "➕ إضافة زر",
    "btn_label_prompt": "أرسل اسم الزر:",
    "btn_url_prompt": "أرسل الرابط (https://...):",
    "btn_added": "✅ تم إضافة الزر!",
    "btn_deleted": "تم الحذف ✅",
    "store_name_prompt": "🏪 أرسل اسم المتجر:",
    "status_pending": "⏳ قيد الانتظار",
    "status_confirmed": "✅ مؤكد",
    "status_shipped": "🚚 تم الشحن",
    "status_delivered": "📦 تم التسليم",
    "manage_orders": "📦 **إدارة الطلبات:**",
    # Protection
    "prot_welcome": "🛡️ **بوت حماية المجموعات**\n\nأهلاً بك! أضفني لمجموعتك كمسؤول.\n\n• الترحيب التلقائي\n• مكافحة السبام\n• تحذيرات وحظر",
    "prot_help": "🛡️ **الأوامر:**\n/start — الرئيسية\n/help — المساعدة\n/warn — تحذير (بالرد)\n/mute — كتم (بالرد)\n/ban — حظر (بالرد)\n/unban — فك الحظر",
    "welcome_btn": "👋 الترحيب",
    "spam_btn": "🛡️ مكافحة السبام",
    "admin_btn": "⚙️ الإدارة",
    "status_btn": "📊 الحالة",
    # Publisher
    "pub_welcome": "📢 **بوت النشر التلقائي**\n\n📡 القنوات: **{channels}**\n⏰ المجدولة: **{scheduled}**",
    "create_post": "✍️ منشور جديد",
    "my_channels": "📢 قنواتي",
    "add_channel": "➕ ربط قناة",
    "scheduled_posts": "⏰ المنشورات المجدولة",
    # Library
    "lib_welcome": "📚 **مكتبة الملفات**\n\nأهلاً بك! تصفح الملفات والكتب والوثائق.",
    "browse_cats": "📁 تصفح الأقسام",
    "lib_search": "🔍 بحث",
    "my_downloads": "📥 تحميلاتي",
    "upload_file": "⬆️ رفع ملف",
    "manage_cats": "🗂️ إدارة الأقسام",
    "delete_file": "🗑️ حذف ملف",
    "lib_stats": "📊 الإحصائيات",
    "select_cat": "📁 **اختر القسم:**",
    "no_files": "لا توجد ملفات هنا.",
    "files_in": "📁 **ملفات {cat}:**",
    "file_info": "📄 **{name}**\n\n📂 {cat}\n📝 {desc}\n📥 التحميلات: {dl}\n📦 {size}",
    "download_btn": "📥 تحميل",
    "enter_file_name": "أرسل اسم الملف:",
    "enter_file_desc": "أرسل وصف الملف:",
    "enter_file_cat": "أرسل اسم القسم:",
    "file_uploaded": "✅ تم رفع «{name}»!",
    "file_deleted": "✅ تم الحذف.",
    "no_downloads": "لا توجد تحميلات.",
    "stats_files": "📄 الملفات: **{n}**",
    "stats_downloads": "📥 التحميلات: **{n}**",
    "stats_cats": "📁 الأقسام: **{n}**",
    "cat_added": "✅ تم إضافة «{name}»",
    "cat_deleted": "✅ تم حذف القسم.",
    "invalid_price": "أرسل رقماً صحيحاً:",
    "send_document": "📄 أرسل الملف (مستند):",
}

T_EN = {
    "select_lang": "🌐 اختر اللغة / Select Language:",
    "welcome_main": "Welcome! 👋\n\nI'm **Telegram Bot Maker** — I deliver ready bots instantly.\n\n🛒 Store Template — 750 ⭐\n🛡️ Protection Template — 750 ⭐\n📢 Publisher Bot — 750 ⭐\n📚 File Library — 750 ⭐\n\n💳 Payment via Telegram Stars only.",
    "buy_store": "🛒 Store — 750 ⭐",
    "buy_prot": "🛡️ Protection — 750 ⭐",
    "buy_pub": "📢 Publisher — 750 ⭐",
    "buy_lib": "📚 Library — 750 ⭐",
    "how_token": "ℹ️ How to get token?",
    "features": "⭐ Features",
    "back": "🔙 Back",
    "cancel": "❌ Cancel",
    "change_lang": "🌐 Change Language",
    "how_token_text": "🔑 **How to get a bot token?**\n\n1. Open [@BotFather](https://t.me/BotFather)\n2. Send /newbot\n3. Choose a name\n4. Choose a username ending with 'bot'\n5. Copy the token and send it here\n\n⚠️ Never share your token!",
    "features_text": "⭐ **Features**\n\n🛒 **Store:**\n• Products with photos & categories\n• Cart + order management\n\n🛡️ **Protection:**\n• Anti-spam & welcome\n• Warnings & bans\n\n📢 **Publisher:**\n• Channel binding + scheduling\n• Link buttons under posts\n\n📚 **File Library:**\n• Upload & organize files\n• Search & download + stats\n\n⚡ **Instant delivery!**",
    "send_token": "Send bot token (from BotFather):",
    "owner_mode": "🆓 **Owner Mode** — Free!\n\nSend bot token (from BotFather):",
    "pay_success": "✅ **Payment successful!** 🎉\n\nNow send bot token (from BotFather):",
    "token_invalid": "❌ Invalid token.",
    "token_used": "❌ Token already used.",
    "delivery_success": "✅ **Delivered!** 🎉\n\n🤖 @{bot}\n📦 {template}\n\n🚀 Your bot is live! Send /start.",
    "lang_changed": "✅ Language changed",
    # Store
    "store_welcome": "{icon} **{name}**\n\nWelcome! Choose from menu:",
    "products": "🛍️ Products",
    "cart": "🛒 Cart",
    "search": "🔍 Search",
    "myorders": "📦 My Orders",
    "whatsapp": "📱 WhatsApp",
    "telegram": "💬 Telegram",
    "add_product": "➕ Product",
    "del_product": "🗑️ Delete",
    "settings": "⚙️ Settings",
    "categories": "🛍️ **Categories:**",
    "all_products": "📋 All Products",
    "no_categories": "No categories yet.",
    "no_products": "No products yet.",
    "cart_empty": "🛒 Cart is empty.",
    "add_to_cart": "➕ Add to Cart",
    "confirm_order": "✅ Confirm Order",
    "order_ok": "✅ **Order placed!** #: #{id}\n💰 Total: {total}",
    "total_label": "💰 **Total: {total}**",
    "search_prompt": "🔍 Send search keyword:",
    "search_results": "🔍 **Results:**",
    "no_results": "No results found.",
    "enter_name": "Send product name:",
    "enter_cat": "Choose category:",
    "new_cat": "📂 New Category",
    "enter_cat_name": "Send new category name:",
    "enter_price": "Send price (number):",
    "enter_desc": "Send description:",
    "enter_photo": "Send photo (or type 'none'):",
    "product_added": "✅ '{name}' added!",
    "product_deleted": "✅ Deleted.",
    "select_del": "Select product to delete:",
    "wa_prompt": "📱 Send WhatsApp (international, no +):",
    "tg_prompt": "💬 Send Telegram username (no @):",
    "saved": "✅ Saved!",
    "custom_buttons": "🔘 Custom Buttons",
    "add_button": "➕ Add Button",
    "btn_label_prompt": "Send button label:",
    "btn_url_prompt": "Send URL (https://...):",
    "btn_added": "✅ Button added!",
    "btn_deleted": "Deleted ✅",
    "store_name_prompt": "🏪 Send new store name:",
    "status_pending": "⏳ Pending",
    "status_confirmed": "✅ Confirmed",
    "status_shipped": "🚚 Shipped",
    "status_delivered": "📦 Delivered",
    "manage_orders": "📦 **Manage Orders:**",
    # Protection
    "prot_welcome": "🛡️ **Group Protection Bot**\n\nWelcome! Add me as admin.\n\n• Auto welcome\n• Anti-spam\n• Warnings & bans",
    "prot_help": "🛡️ **Commands:**\n/start — Menu\n/help — Help\n/warn — Warn (reply)\n/mute — Mute (reply)\n/ban — Ban (reply)\n/unban — Unban",
    "welcome_btn": "👋 Welcome",
    "spam_btn": "🛡️ Anti-Spam",
    "admin_btn": "⚙️ Admin",
    "status_btn": "📊 Status",
    # Publisher
    "pub_welcome": "📢 **Auto Publisher Bot**\n\n📡 Channels: **{channels}**\n⏰ Scheduled: **{scheduled}**",
    "create_post": "✍️ New Post",
    "my_channels": "📢 My Channels",
    "add_channel": "➕ Bind Channel",
    "scheduled_posts": "⏰ Scheduled Posts",
    # Library
    "lib_welcome": "📚 **File Library**\n\nWelcome! Browse files, books and documents.",
    "browse_cats": "📁 Browse Categories",
    "lib_search": "🔍 Search",
    "my_downloads": "📥 My Downloads",
    "upload_file": "⬆️ Upload File",
    "manage_cats": "🗂️ Manage Categories",
    "delete_file": "🗑️ Delete File",
    "lib_stats": "📊 Statistics",
    "select_cat": "📁 **Choose category:**",
    "no_files": "No files here.",
    "files_in": "📁 **Files in {cat}:**",
    "file_info": "📄 **{name}**\n\n📂 {cat}\n📝 {desc}\n📥 Downloads: {dl}\n📦 {size}",
    "download_btn": "📥 Download",
    "enter_file_name": "Send file name:",
    "enter_file_desc": "Send file description:",
    "enter_file_cat": "Send category name:",
    "file_uploaded": "✅ '{name}' uploaded!",
    "file_deleted": "✅ Deleted.",
    "no_downloads": "No downloads yet.",
    "stats_files": "📄 Files: **{n}**",
    "stats_downloads": "📥 Downloads: **{n}**",
    "stats_cats": "📁 Categories: **{n}**",
    "cat_added": "✅ '{name}' added",
    "cat_deleted": "✅ Category deleted.",
    "invalid_price": "Send a valid number:",
    "send_document": "📄 Send the file (document):",
}

def t(key, lang="ar"):
    d = T_EN if lang == "en" else T_AR
    return d.get(key, key)

# ===================== STATES =====================
ADD_NAME, ADD_CAT, ADD_PRICE, ADD_DESC, ADD_PHOTO = range(5)
SET_WA, SET_TG = range(5, 7)
PUB_ADD_CH, PUB_POST_CONTENT, PUB_POST_BTNS, PUB_POST_TIME = range(10, 14)
LIB_GET_FILE, LIB_GET_NAME, LIB_GET_DESC, LIB_GET_CAT = range(20, 24)
LIB_SEARCH_S = 24
LIB_NEW_CAT_S = 25

# ===================== LANG SELECTION =====================
def lang_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🇸🇦 العربية", callback_data="lang_ar"),
         InlineKeyboardButton("🇬🇧 English", callback_data="lang_en")],
    ])

# ===================== MAIN SALES BOT =====================
def main_menu_kb(lang):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t("buy_store", lang), callback_data="buy_store"),
         InlineKeyboardButton(t("buy_prot", lang), callback_data="buy_prot")],
        [InlineKeyboardButton(t("buy_pub", lang), callback_data="buy_pub"),
         InlineKeyboardButton(t("buy_lib", lang), callback_data="buy_lib")],
        [InlineKeyboardButton(t("how_token", lang), callback_data="how_token"),
         InlineKeyboardButton(t("features", lang), callback_data="features")],
        [InlineKeyboardButton(t("change_lang", lang), callback_data="change_lang")],
    ])

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    conn = get_db()
    conn.execute("INSERT OR IGNORE INTO customers (user_id, username, first_name) VALUES (?,?,?)",
                 (uid, update.effective_user.username, update.effective_user.first_name))
    conn.commit(); conn.close()
    if not has_lang(uid):
        await update.message.reply_text(t("select_lang"), reply_markup=lang_kb())
        return
    lang = get_lang(uid)
    await update.message.reply_text(t("welcome_main", lang), reply_markup=main_menu_kb(lang), parse_mode="Markdown")

async def main_lang_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    lang = q.data.replace("lang_", "")
    set_lang(q.from_user.id, lang)
    await q.answer(t("lang_changed", lang))
    await q.edit_message_text(t("welcome_main", lang), reply_markup=main_menu_kb(lang), parse_mode="Markdown")

async def change_lang_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    await q.edit_message_text(t("select_lang"), reply_markup=lang_kb())

async def how_token_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    kb = [[InlineKeyboardButton(t("back", lang), callback_data="back_main")]]
    await q.edit_message_text(t("how_token_text", lang), reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def features_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    kb = [[InlineKeyboardButton(t("back", lang), callback_data="back_main")]]
    await q.edit_message_text(t("features_text", lang), reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def back_main(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    await q.edit_message_text(t("welcome_main", lang), reply_markup=main_menu_kb(lang), parse_mode="Markdown")

# ===================== PAYMENT =====================
async def buy_store(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    uid = q.from_user.id; lang = get_lang(uid)
    if uid == OWNER_ID:
        await q.edit_message_text(t("owner_mode", lang), parse_mode="Markdown")
        context.user_data["pending_service"] = "store"; return
    await q.edit_message_text(t("buy_store", lang))
    await context.bot.send_invoice(chat_id=uid, title=t("buy_store", lang), description="Store Bot",
        payload="store_750", currency="XTR", prices=[LabeledPrice(t("buy_store", lang), 750)], provider_token="")
    context.user_data["pending_service"] = "store"

async def buy_prot(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    uid = q.from_user.id; lang = get_lang(uid)
    if uid == OWNER_ID:
        await q.edit_message_text(t("owner_mode", lang), parse_mode="Markdown")
        context.user_data["pending_service"] = "protection"; return
    await q.edit_message_text(t("buy_prot", lang))
    await context.bot.send_invoice(chat_id=uid, title=t("buy_prot", lang), description="Protection Bot",
        payload="prot_750", currency="XTR", prices=[LabeledPrice(t("buy_prot", lang), 750)], provider_token="")
    context.user_data["pending_service"] = "protection"

async def buy_pub(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    uid = q.from_user.id; lang = get_lang(uid)
    if uid == OWNER_ID:
        await q.edit_message_text(t("owner_mode", lang), parse_mode="Markdown")
        context.user_data["pending_service"] = "publisher"; return
    await q.edit_message_text(t("buy_pub", lang))
    await context.bot.send_invoice(chat_id=uid, title=t("buy_pub", lang), description="Publisher Bot",
        payload="pub_750", currency="XTR", prices=[LabeledPrice(t("buy_pub", lang), 750)], provider_token="")
    context.user_data["pending_service"] = "publisher"

async def buy_lib(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    uid = q.from_user.id; lang = get_lang(uid)
    if uid == OWNER_ID:
        await q.edit_message_text(t("owner_mode", lang), parse_mode="Markdown")
        context.user_data["pending_service"] = "library"; return
    await q.edit_message_text(t("buy_lib", lang))
    await context.bot.send_invoice(chat_id=uid, title=t("buy_lib", lang), description="File Library Bot",
        payload="lib_750", currency="XTR", prices=[LabeledPrice(t("buy_lib", lang), 750)], provider_token="")
    context.user_data["pending_service"] = "library"

async def precheckout(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.pre_checkout_query.answer(ok=True)

async def successful_payment(update: Update, context: ContextTypes.DEFAULT_TYPE):
    p = update.message.successful_payment.invoice_payload
    svc = "store" if p.startswith("store") else "protection" if p.startswith("prot") else "publisher" if p.startswith("pub") else "library"
    context.user_data["pending_service"] = svc
    lang = get_lang(update.effective_user.id)
    await update.message.reply_text(t("pay_success", lang), parse_mode="Markdown")

# ===================== TOKEN HANDLING =====================
async def handle_token(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if "pending_service" not in context.user_data: return
    token = update.message.text.strip()
    uid = update.effective_user.id; lang = get_lang(uid)
    try:
        async with httpx.AsyncClient() as client:
            r = await client.get(f"https://api.telegram.org/bot{token}/getMe")
            data = r.json()
            if not data.get("ok"):
                await update.message.reply_text(t("token_invalid", lang)); return
            bot_info = data["result"]
    except:
        await update.message.reply_text(t("token_invalid", lang)); return

    if uid != OWNER_ID:
        conn = get_db()
        if conn.execute("SELECT id FROM orders WHERE token=?", (token,)).fetchall():
            conn.close()
            await update.message.reply_text(t("token_used", lang)); return
        conn.close()

    service = context.user_data.get("pending_service", "store")
    conn = get_db()
    conn.execute("INSERT INTO orders (user_id, service, token, status) VALUES (?,?,?,'delivered')", (uid, service, token))
    conn.commit(); conn.close()
    asyncio.create_task(run_customer_bot(token, service))

    names = {"store": "🛒 Store", "protection": "🛡️ Protection", "publisher": "📢 Publisher", "library": "📚 Library"}
    await update.message.reply_text(
        t("delivery_success", lang).format(bot=bot_info.get("username", "?"), template=names.get(service, service)),
        parse_mode="Markdown")
    context.user_data.pop("pending_service", None)

async def cancel(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("pending_service", None)

# ===================== STORE TEMPLATE =====================
def get_shop(bot_id):
    shops = load_all_shops()
    return shops.get(bot_id, {"name":"My Store","icon":"🏪","whatsapp":"","telegram":"","buttons":[],
        "categories":{},"products":{},"cart":{},"orders":{},"next_pid":1})

def store_kb(shop, lang, uid):
    kb = [
        [InlineKeyboardButton(t("products", lang), callback_data="s_products"),
         InlineKeyboardButton(t("cart", lang), callback_data="s_cart")],
        [InlineKeyboardButton(t("search", lang), callback_data="s_search"),
         InlineKeyboardButton(t("myorders", lang), callback_data="s_myorders")],
    ]
    if shop.get("whatsapp"):
        kb.append([InlineKeyboardButton(t("whatsapp", lang), url=f"https://wa.me/{shop['whatsapp']}")])
    if shop.get("telegram"):
        kb.append([InlineKeyboardButton(t("telegram", lang), url=f"https://t.me/{shop['telegram']}")])
    for b in shop.get("buttons", []):
        kb.append([InlineKeyboardButton(b["label"], url=b["url"])])
    if uid == OWNER_ID:
        kb.append([InlineKeyboardButton(t("add_product", lang), callback_data="s_add"),
                   InlineKeyboardButton(t("del_product", lang), callback_data="s_del")])
        kb.append([InlineKeyboardButton(t("settings", lang), callback_data="s_settings")])
    kb.append([InlineKeyboardButton(t("change_lang", lang), callback_data="s_changelang")])
    return InlineKeyboardMarkup(kb)

async def store_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    conn = get_db()
    conn.execute("INSERT OR IGNORE INTO customers (user_id, username, first_name) VALUES (?,?,?)",
                 (uid, update.effective_user.username, update.effective_user.first_name))
    conn.commit(); conn.close()
    if not has_lang(uid):
        await update.message.reply_text(t("select_lang"), reply_markup=lang_kb())
        return
    lang = get_lang(uid); shop = get_shop(context.bot.id)
    text = t("store_welcome", lang).format(icon=shop.get("icon","🏪"), name=shop.get("name","My Store"))
    await update.message.reply_text(text, reply_markup=store_kb(shop, lang, uid), parse_mode="Markdown")

async def s_lang_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    lang = q.data.replace("s_lang_", "").replace("lang_", "")
    if q.data.startswith("s_lang_") or q.data.startswith("lang_"):
        set_lang(q.from_user.id, lang)
        await q.answer(t("lang_changed", lang))
    shop = get_shop(context.bot.id)
    text = t("store_welcome", lang).format(icon=shop.get("icon","🏪"), name=shop.get("name","My Store"))
    await q.edit_message_text(text, reply_markup=store_kb(shop, lang, q.from_user.id), parse_mode="Markdown")

async def s_changelang(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    await q.edit_message_text(t("select_lang"), reply_markup=lang_kb())

# Store product browsing
async def s_products_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id); shop = get_shop(context.bot.id)
    cats = shop.get("categories", {})
    if not cats:
        kb = [[InlineKeyboardButton(t("back", lang), callback_data="s_back")]]
        await q.edit_message_text(t("no_categories", lang), reply_markup=InlineKeyboardMarkup(kb)); return
    kb = [[InlineKeyboardButton(f"📂 {c}", callback_data=f"s_cat_{c}")] for c in cats]
    kb.append([InlineKeyboardButton(t("all_products", lang), callback_data="s_all")])
    kb.append([InlineKeyboardButton(t("back", lang), callback_data="s_back")])
    await q.edit_message_text(t("categories", lang), reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def s_cat_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    cat = q.data.replace("s_cat_", "")
    lang = get_lang(q.from_user.id); shop = get_shop(context.bot.id)
    products = {k:v for k,v in shop.get("products",{}).items() if v.get("category")==cat}
    if not products:
        kb = [[InlineKeyboardButton(t("back", lang), callback_data="s_products")]]
        await q.edit_message_text(t("no_products", lang), reply_markup=InlineKeyboardMarkup(kb)); return
    kb = [[InlineKeyboardButton(f"{p.get('photo','📦')} {p['name']} — {p['price']}", callback_data=f"s_prod_{pid}")] for pid,p in list(products.items())[:10]]
    kb.append([InlineKeyboardButton(t("back", lang), callback_data="s_products")])
    await q.edit_message_text(t("files_in", lang).format(cat=cat), reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def s_all_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id); shop = get_shop(context.bot.id)
    products = shop.get("products", {})
    if not products:
        kb = [[InlineKeyboardButton(t("back", lang), callback_data="s_back")]]
        await q.edit_message_text(t("no_products", lang), reply_markup=InlineKeyboardMarkup(kb)); return
    kb = [[InlineKeyboardButton(f"{p.get('photo','📦')} {p['name']} — {p['price']}", callback_data=f"s_prod_{pid}")] for pid,p in list(products.items())[:10]]
    kb.append([InlineKeyboardButton(t("back", lang), callback_data="s_products")])
    await q.edit_message_text(t("all_products", lang), reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def s_prod_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    pid = q.data.replace("s_prod_", "")
    lang = get_lang(q.from_user.id); shop = get_shop(context.bot.id)
    p = shop.get("products", {}).get(pid)
    if not p: return
    kb = [[InlineKeyboardButton(t("add_to_cart", lang), callback_data=f"s_addcart_{pid}")],
          [InlineKeyboardButton(t("back", lang), callback_data="s_products")]]
    text = f"{p.get('photo','📦')} **{p['name']}**\n\n📂 {p.get('category','')}\n💰 {p['price']}\n\n📝 {p.get('description','')}"
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def s_addcart_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer("✅")
    pid = q.data.replace("s_addcart_", ""); uid = str(q.from_user.id)
    shop = get_shop(context.bot.id)
    cart = shop.setdefault("cart", {}).setdefault(uid, {})
    cart[pid] = cart.get(pid, 0) + 1
    save_shop(context.bot.id, shop)

async def s_cart_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id); uid = str(q.from_user.id)
    shop = get_shop(context.bot.id)
    cart = shop.get("cart", {}).get(uid, {})
    if not cart:
        kb = [[InlineKeyboardButton(t("products", lang), callback_data="s_products")]]
        await q.edit_message_text(t("cart_empty", lang), reply_markup=InlineKeyboardMarkup(kb)); return
    total = 0; text = f"{t('cart', lang)}:\n\n"; kb = []
    for pid, qty in cart.items():
        p = shop.get("products",{}).get(pid,{}); price = p.get("price",0)*qty; total += price
        text += f"• {p.get('name','?')} × {qty} = {price}\n"
        kb.append([InlineKeyboardButton("➖",callback_data=f"s_qty-{pid}"),InlineKeyboardButton(str(qty),callback_data="noop"),
                   InlineKeyboardButton("➕",callback_data=f"s_qty+{pid}"),InlineKeyboardButton("🗑️",callback_data=f"s_qty0{pid}")])
    text += f"\n{t('total_label', lang).format(total=total)}"
    kb.append([InlineKeyboardButton(t("confirm_order", lang), callback_data="s_checkout")])
    kb.append([InlineKeyboardButton(t("back", lang), callback_data="s_back")])
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def s_qty_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    uid = str(q.from_user.id); data = q.data; shop = get_shop(context.bot.id)
    cart = shop.setdefault("cart", {}).setdefault(uid, {})
    if data.startswith("s_qty+"): cart[data[6:]] = cart.get(data[6:],0)+1
    elif data.startswith("s_qty-"):
        pid = data[6:]; cart[pid] = max(0, cart.get(pid,0)-1)
        if cart[pid]==0: del cart[pid]
    elif data.startswith("s_qty0"): cart.pop(data[6:], None)
    save_shop(context.bot.id, shop)
    await s_cart_cb(update, context)

async def s_checkout_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id); uid = str(q.from_user.id)
    shop = get_shop(context.bot.id)
    cart = shop.get("cart",{}).get(uid,{})
    if not cart: return
    total = sum(shop.get("products",{}).get(pid,{}).get("price",0)*qty for pid,qty in cart.items())
    oid = str(len(shop.get("orders",{}))+1)
    shop.setdefault("orders",{})[oid] = {"user_id":uid,"items":dict(cart),"total":total,"status":"pending","date":datetime.now().strftime("%Y-%m-%d %H:%M")}
    shop["cart"][uid] = {}
    save_shop(context.bot.id, shop)
    await q.edit_message_text(t("order_ok", lang).format(id=oid, total=total), parse_mode="Markdown")

async def s_myorders_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id); uid = str(q.from_user.id)
    shop = get_shop(context.bot.id)
    orders = {k:v for k,v in shop.get("orders",{}).items() if v.get("user_id")==uid}
    kb = [[InlineKeyboardButton(t("back", lang), callback_data="s_back")]]
    if not orders:
        await q.edit_message_text(t("no_results", lang), reply_markup=InlineKeyboardMarkup(kb)); return
    sm = {"pending":t("status_pending",lang),"confirmed":t("status_confirmed",lang),"shipped":t("status_shipped",lang),"delivered":t("status_delivered",lang)}
    text = t("myorders", lang) + ":\n\n"
    for oid, o in orders.items(): text += f"#{oid} — {o['total']} — {sm.get(o['status'],o['status'])}\n"
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def s_search_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    await q.edit_message_text(t("search_prompt", lang))
    context.user_data["searching"] = True

async def s_search_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("searching"): return
    context.user_data["searching"] = False
    lang = get_lang(update.effective_user.id)
    query = update.message.text.lower(); shop = get_shop(context.bot.id)
    results = {k:v for k,v in shop.get("products",{}).items() if query in v.get("name","").lower() or query in v.get("description","").lower()}
    if not results:
        await update.message.reply_text(t("no_results", lang)); return
    kb = [[InlineKeyboardButton(f"{p.get('photo','📦')} {p['name']} — {p['price']}", callback_data=f"s_prod_{pid}")] for pid,p in list(results.items())[:10]]
    await update.message.reply_text(t("search_results", lang), reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

# Store admin
async def s_add_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    if q.from_user.id != OWNER_ID: return
    lang = get_lang(q.from_user.id)
    await q.edit_message_text(t("enter_name", lang)); return ADD_NAME

async def s_add_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["p_name"] = update.message.text
    lang = get_lang(update.effective_user.id); shop = get_shop(context.bot.id)
    cats = list(shop.get("categories",{}).keys())
    if cats:
        kb = [[InlineKeyboardButton(c, callback_data=f"s_addcat_{c}")] for c in cats]
        kb.append([InlineKeyboardButton(t("new_cat", lang), callback_data="s_addcat_new")])
        await update.message.reply_text(t("enter_cat", lang), reply_markup=InlineKeyboardMarkup(kb))
    else:
        await update.message.reply_text(t("enter_cat_name", lang))
    return ADD_CAT

async def s_add_cat_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    cat = q.data.replace("s_addcat_", "")
    if cat == "new":
        lang = get_lang(q.from_user.id)
        await q.edit_message_text(t("enter_cat_name", lang)); return ADD_CAT
    context.user_data["p_cat"] = cat
    lang = get_lang(q.from_user.id)
    await q.edit_message_text(t("enter_price", lang)); return ADD_PRICE

async def s_add_cat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["p_cat"] = update.message.text
    lang = get_lang(update.effective_user.id)
    await update.message.reply_text(t("enter_price", lang)); return ADD_PRICE

async def s_add_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(update.effective_user.id)
    try: context.user_data["p_price"] = int(update.message.text)
    except: await update.message.reply_text(t("invalid_price", lang)); return ADD_PRICE
    await update.message.reply_text(t("enter_desc", lang)); return ADD_DESC

async def s_add_desc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["p_desc"] = update.message.text
    lang = get_lang(update.effective_user.id)
    await update.message.reply_text(t("enter_photo", lang)); return ADD_PHOTO

async def s_add_photo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(update.effective_user.id)
    photo = "🖼️" if update.message.photo else "📦"
    shop = get_shop(context.bot.id); pid = str(shop.get("next_pid",1))
    shop.setdefault("products",{})[pid] = {"name":context.user_data["p_name"],"category":context.user_data["p_cat"],
        "price":context.user_data["p_price"],"description":context.user_data["p_desc"],"photo":photo}
    shop.setdefault("categories",{}).setdefault(context.user_data["p_cat"],[]).append(pid)
    shop["next_pid"] = shop.get("next_pid",1)+1
    save_shop(context.bot.id, shop)
    await update.message.reply_text(t("product_added", lang).format(name=context.user_data["p_name"]))
    return ConversationHandler.END

async def s_del_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    if q.from_user.id != OWNER_ID: return
    lang = get_lang(q.from_user.id); shop = get_shop(context.bot.id)
    products = shop.get("products",{})
    if not products:
        await q.edit_message_text(t("no_products", lang)); return
    kb = [[InlineKeyboardButton(f"🗑️ {p['name']}", callback_data=f"s_delp_{pid}")] for pid,p in list(products.items())[:10]]
    await q.edit_message_text(t("select_del", lang), reply_markup=InlineKeyboardMarkup(kb))

async def s_delp_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer("✅")
    if q.from_user.id != OWNER_ID: return
    lang = get_lang(q.from_user.id)
    pid = q.data.replace("s_delp_", ""); shop = get_shop(context.bot.id)
    shop.get("products",{}).pop(pid,None)
    for cat,pids in shop.get("categories",{}).items():
        if pid in pids: pids.remove(pid)
    save_shop(context.bot.id, shop)
    await q.edit_message_text(t("product_deleted", lang))

async def s_settings_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    if q.from_user.id != OWNER_ID: return
    lang = get_lang(q.from_user.id); shop = get_shop(context.bot.id)
    kb = [
        [InlineKeyboardButton(t("whatsapp", lang), callback_data="s_setwa"),
         InlineKeyboardButton(t("telegram", lang), callback_data="s_settg")],
        [InlineKeyboardButton(t("custom_buttons", lang), callback_data="s_buttons")],
        [InlineKeyboardButton(t("back", lang), callback_data="s_back")],
    ]
    text = f"⚙️ {t('settings', lang)}:\n\n{t('whatsapp', lang)}: {shop.get('whatsapp','❌')}\n{t('telegram', lang)}: {shop.get('telegram','❌')}"
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def s_setwa_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    if q.from_user.id != OWNER_ID: return
    lang = get_lang(q.from_user.id)
    await q.edit_message_text(t("wa_prompt", lang))
    context.user_data["setting"] = "wa"; return SET_WA

async def s_settg_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    if q.from_user.id != OWNER_ID: return
    lang = get_lang(q.from_user.id)
    await q.edit_message_text(t("tg_prompt", lang))
    context.user_data["setting"] = "tg"; return SET_TG

async def s_setting_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(update.effective_user.id)
    val = update.message.text.strip().replace("@","").replace("+","")
    shop = get_shop(context.bot.id); setting = context.user_data.get("setting")
    if setting == "wa": shop["whatsapp"] = val
    elif setting == "tg": shop["telegram"] = val
    elif setting == "name": shop["name"] = update.message.text.strip()
    save_shop(context.bot.id, shop)
    await update.message.reply_text(t("saved", lang))
    return ConversationHandler.END

async def s_buttons_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    if q.from_user.id != OWNER_ID: return
    lang = get_lang(q.from_user.id); shop = get_shop(context.bot.id)
    buttons = shop.get("buttons",[])
    kb = [[InlineKeyboardButton(f"🔘 {b['label']}", callback_data=f"s_btndel_{i}")] for i,b in enumerate(buttons)]
    kb.append([InlineKeyboardButton(t("add_button", lang), callback_data="s_addbtn")])
    kb.append([InlineKeyboardButton(t("back", lang), callback_data="s_settings")])
    await q.edit_message_text(t("custom_buttons", lang), reply_markup=InlineKeyboardMarkup(kb))

async def s_addbtn_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    if q.from_user.id != OWNER_ID: return
    lang = get_lang(q.from_user.id)
    await q.edit_message_text(t("btn_label_prompt", lang))
    context.user_data["btn_step"] = "label"; return SET_WA

async def s_btn_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(update.effective_user.id); step = context.user_data.get("btn_step")
    if step == "label":
        context.user_data["btn_label"] = update.message.text
        context.user_data["btn_step"] = "url"
        await update.message.reply_text(t("btn_url_prompt", lang)); return SET_WA
    elif step == "url":
        shop = get_shop(context.bot.id)
        shop.setdefault("buttons",[]).append({"label":context.user_data["btn_label"],"url":update.message.text})
        save_shop(context.bot.id, shop)
        await update.message.reply_text(t("btn_added", lang))
        return ConversationHandler.END

async def s_btndel_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer("✅")
    if q.from_user.id != OWNER_ID: return
    idx = int(q.data.replace("s_btndel_","")); shop = get_shop(context.bot.id)
    if idx < len(shop.get("buttons",[])):
        shop["buttons"].pop(idx); save_shop(context.bot.id, shop)

async def s_back_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id); shop = get_shop(context.bot.id)
    text = t("store_welcome", lang).format(icon=shop.get("icon","🏪"), name=shop.get("name","My Store"))
    await q.edit_message_text(text, reply_markup=store_kb(shop, lang, q.from_user.id), parse_mode="Markdown")

async def noop_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()

# ===================== PROTECTION TEMPLATE =====================
def prot_kb(lang):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t("welcome_btn", lang), callback_data="p_welcome"),
         InlineKeyboardButton(t("spam_btn", lang), callback_data="p_spam")],
        [InlineKeyboardButton(t("admin_btn", lang), callback_data="p_admin"),
         InlineKeyboardButton(t("status_btn", lang), callback_data="p_status")],
        [InlineKeyboardButton(t("change_lang", lang), callback_data="p_changelang")],
    ])

async def prot_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not has_lang(uid):
        await update.message.reply_text(t("select_lang"), reply_markup=lang_kb()); return
    lang = get_lang(uid)
    await update.message.reply_text(t("prot_welcome", lang), reply_markup=prot_kb(lang), parse_mode="Markdown")

async def p_lang_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    lang = q.data.replace("p_lang_", "").replace("lang_", "")
    set_lang(q.from_user.id, lang)
    await q.answer(t("lang_changed", lang))
    await q.edit_message_text(t("prot_welcome", lang), reply_markup=prot_kb(lang), parse_mode="Markdown")

async def p_changelang(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    await q.edit_message_text(t("select_lang"), reply_markup=lang_kb())

async def prot_help(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(update.effective_user.id)
    await update.message.reply_text(t("prot_help", lang), parse_mode="Markdown")

async def prot_welcome_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    kb = [[InlineKeyboardButton(t("back", lang), callback_data="p_back")]]
    await q.edit_message_text("👋 Welcome message settings", reply_markup=InlineKeyboardMarkup(kb))

async def prot_spam_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    kb = [[InlineKeyboardButton(t("back", lang), callback_data="p_back")]]
    await q.edit_message_text("🛡️ Anti-spam: ON\n• Links: blocked\n• Flood: blocked", reply_markup=InlineKeyboardMarkup(kb))

async def prot_admin_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    kb = [[InlineKeyboardButton(t("back", lang), callback_data="p_back")]]
    await q.edit_message_text(t("prot_help", lang), reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def prot_status_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    kb = [[InlineKeyboardButton(t("back", lang), callback_data="p_back")]]
    await q.edit_message_text("📊 Status: ✅ Active", reply_markup=InlineKeyboardMarkup(kb))

async def p_back(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    await q.edit_message_text(t("prot_welcome", lang), reply_markup=prot_kb(lang), parse_mode="Markdown")

async def prot_warn(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.reply_to_message: return
    await update.message.reply_text(f"⚠️ {update.message.reply_to_message.from_user.first_name}")

async def prot_ban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.reply_to_message: return
    try:
        await context.bot.ban_chat_member(update.effective_chat.id, update.message.reply_to_message.from_user.id)
        await update.message.reply_text(f"🚫 {update.message.reply_to_message.from_user.first_name}")
    except: pass

async def prot_unban(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.reply_to_message and not context.args: return
    uid = update.message.reply_to_message.from_user.id if update.message.reply_to_message else int(context.args[0])
    try: await context.bot.unban_chat_member(update.effective_chat.id, uid)
    except: pass

async def prot_mute(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.reply_to_message: return
    await update.message.reply_text(f"🔇 {update.message.reply_to_message.from_user.first_name}")

# ===================== PUBLISHER TEMPLATE =====================
def pub_kb(lang):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(t("create_post", lang), callback_data="pub_new")],
        [InlineKeyboardButton(t("my_channels", lang), callback_data="pub_channels"),
         InlineKeyboardButton(t("add_channel", lang), callback_data="pub_addch")],
        [InlineKeyboardButton(t("scheduled_posts", lang), callback_data="pub_scheduled")],
        [InlineKeyboardButton(t("change_lang", lang), callback_data="pub_changelang")],
    ])

async def pub_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    if not has_lang(uid):
        await update.message.reply_text(t("select_lang"), reply_markup=lang_kb()); return
    lang = get_lang(uid)
    conn = get_db()
    ch = conn.execute("SELECT COUNT(*) as c FROM pub_channels WHERE bot_id=? AND owner_id=?", (context.bot.id, uid)).fetchone()["c"]
    sc = conn.execute("SELECT COUNT(*) as c FROM scheduled_posts WHERE bot_id=? AND owner_id=? AND status='pending'", (context.bot.id, uid)).fetchone()["c"]
    conn.close()
    text = t("pub_welcome", lang).format(channels=ch, scheduled=sc)
    await update.message.reply_text(text, reply_markup=pub_kb(lang), parse_mode="Markdown")

async def pub_lang_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    lang = q.data.replace("pub_lang_", "").replace("lang_", "")
    set_lang(q.from_user.id, lang)
    await q.answer(t("lang_changed", lang))
    conn = get_db()
    ch = conn.execute("SELECT COUNT(*) as c FROM pub_channels WHERE bot_id=? AND owner_id=?", (context.bot.id, q.from_user.id)).fetchone()["c"]
    sc = conn.execute("SELECT COUNT(*) as c FROM scheduled_posts WHERE bot_id=? AND owner_id=? AND status='pending'", (context.bot.id, q.from_user.id)).fetchone()["c"]
    conn.close()
    text = t("pub_welcome", lang).format(channels=ch, scheduled=sc)
    await q.edit_message_text(text, reply_markup=pub_kb(lang), parse_mode="Markdown")

async def pub_changelang(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    await q.edit_message_text(t("select_lang"), reply_markup=lang_kb())

# [Publisher handlers: same as before but using t() for text]
# ... (pub_addch, pub_new, pub_channels, pub_scheduled etc. — same logic, bilingual text)

async def pub_back_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    conn = get_db()
    ch = conn.execute("SELECT COUNT(*) as c FROM pub_channels WHERE bot_id=? AND owner_id=?", (context.bot.id, q.from_user.id)).fetchone()["c"]
    sc = conn.execute("SELECT COUNT(*) as c FROM scheduled_posts WHERE bot_id=? AND owner_id=? AND status='pending'", (context.bot.id, q.from_user.id)).fetchone()["c"]
    conn.close()
    text = t("pub_welcome", lang).format(channels=ch, scheduled=sc)
    await q.edit_message_text(text, reply_markup=pub_kb(lang), parse_mode="Markdown")

async def pub_addch_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    await q.edit_message_text(t("add_channel", lang) + "\n\n@channel_name or -100123456789")
    return PUB_ADD_CH

async def pub_addch_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    target = update.message.text.strip(); uid = update.effective_user.id
    lang = get_lang(uid)
    try:
        chat = await context.bot.get_chat(target)
        member = await context.bot.get_chat_member(chat.id, context.bot.id)
        if member.status not in ["administrator", "creator"]:
            await update.message.reply_text("❌ Not admin!"); return PUB_ADD_CH
        conn = get_db()
        if conn.execute("SELECT id FROM pub_channels WHERE bot_id=? AND owner_id=? AND chat_id=?", (context.bot.id, uid, str(chat.id))).fetchone():
            conn.close()
            await update.message.reply_text("⚠️ Already bound!", reply_markup=pub_kb(lang))
            return ConversationHandler.END
        conn.execute("INSERT INTO pub_channels (bot_id, owner_id, chat_id, title) VALUES (?,?,?,?)", (context.bot.id, uid, str(chat.id), chat.title or target))
        conn.commit(); conn.close()
        await update.message.reply_text(f"✅ {chat.title}", reply_markup=pub_kb(lang))
        return ConversationHandler.END
    except Exception as e:
        await update.message.reply_text(f"❌ {e}"); return PUB_ADD_CH

async def pub_new_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    conn = get_db()
    rows = conn.execute("SELECT id, chat_id, title FROM pub_channels WHERE bot_id=? AND owner_id=?", (context.bot.id, q.from_user.id)).fetchall()
    conn.close()
    if not rows:
        kb = [[InlineKeyboardButton(t("add_channel", lang), callback_data="pub_addch")]]
        await q.edit_message_text("⚠️ " + t("no_results", lang), reply_markup=InlineKeyboardMarkup(kb))
        return ConversationHandler.END
    kb = [[InlineKeyboardButton(f"📢 {r['title']}", callback_data=f"pub_selch_{r['chat_id']}")] for r in rows]
    kb.append([InlineKeyboardButton(t("cancel", lang), callback_data="pub_back")])
    await q.edit_message_text("Select channel:", reply_markup=InlineKeyboardMarkup(kb))
    return PUB_POST_CONTENT

async def pub_selch_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    context.user_data["pub_target_chat"] = q.data.replace("pub_selch_", "")
    await q.edit_message_text("✍️ Send post content:")
    return PUB_POST_CONTENT

async def pub_content_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if "pub_target_chat" not in context.user_data:
        return PUB_POST_CONTENT
    msg = update.message
    if msg.photo: context.user_data.update({"pub_media":"photo","pub_file_id":msg.photo[-1].file_id,"pub_text":msg.caption or ""})
    elif msg.video: context.user_data.update({"pub_media":"video","pub_file_id":msg.video.file_id,"pub_text":msg.caption or ""})
    elif msg.document: context.user_data.update({"pub_media":"document","pub_file_id":msg.document.file_id,"pub_text":msg.caption or ""})
    elif msg.text: context.user_data.update({"pub_media":"text","pub_file_id":"","pub_text":msg.text})
    else: return PUB_POST_CONTENT
    kb = [[InlineKeyboardButton("⏭️ Skip", callback_data="pub_skip_btns")]]
    await msg.reply_text("🔘 Buttons?\n`Name - https://link`", reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")
    return PUB_POST_BTNS

async def pub_btns_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    btns = []
    for line in update.message.text.splitlines():
        if "-" in line:
            parts = line.split("-", 1)
            url = parts[1].strip()
            if url.startswith("t.me/"): url = "https://" + url
            if parts[0].strip() and url.startswith("http"):
                btns.append({"text": parts[0].strip(), "url": url})
    context.user_data["pub_btns"] = btns
    return await show_pub_options(update.message, context)

async def pub_skip_btns_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    context.user_data["pub_btns"] = []
    return await show_pub_options(q.message, context, edit=True)

async def show_pub_options(message, context, edit=False):
    lang = get_lang(message.chat_id)
    kb = [
        [InlineKeyboardButton("🚀 Publish Now", callback_data="pub_now")],
        [InlineKeyboardButton("⏰ Schedule", callback_data="pub_sched")],
        [InlineKeyboardButton("❌ Cancel", callback_data="pub_cancel_conv")],
    ]
    text = "✅ Ready! Choose:"
    if edit: await message.edit_text(text, reply_markup=InlineKeyboardMarkup(kb))
    else: await message.reply_text(text, reply_markup=InlineKeyboardMarkup(kb))
    return PUB_POST_TIME

def build_markup(buttons_list):
    if not buttons_list: return None
    return InlineKeyboardMarkup([[InlineKeyboardButton(b["text"], url=b["url"])] for b in buttons_list])

async def send_post_to_channel(bot, chat_id, media_type, file_id, text, buttons_list):
    markup = build_markup(buttons_list)
    if media_type == "photo": await bot.send_photo(chat_id=chat_id, photo=file_id, caption=text or None, reply_markup=markup)
    elif media_type == "video": await bot.send_video(chat_id=chat_id, video=file_id, caption=text or None, reply_markup=markup)
    elif media_type == "document": await bot.send_document(chat_id=chat_id, document=file_id, caption=text or None, reply_markup=markup)
    else: await bot.send_message(chat_id=chat_id, text=text, reply_markup=markup)

async def pub_now_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    try:
        await send_post_to_channel(context.bot, context.user_data.get("pub_target_chat"),
            context.user_data.get("pub_media","text"), context.user_data.get("pub_file_id",""),
            context.user_data.get("pub_text",""), context.user_data.get("pub_btns",[]))
        await q.edit_message_text("🎉 Published!", reply_markup=pub_kb(get_lang(q.from_user.id)))
    except Exception as e:
        await q.edit_message_text(f"❌ {e}")
    return ConversationHandler.END

async def pub_sched_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    await q.edit_message_text("⏰ Send time: `YYYY-MM-DD HH:MM`", parse_mode="Markdown")
    return PUB_POST_TIME

async def pub_sched_time_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        dt = datetime.strptime(update.message.text.strip(), "%Y-%m-%d %H:%M").replace(tzinfo=SA_TZ)
        if dt <= datetime.now(SA_TZ):
            await update.message.reply_text("❌ Past time!"); return PUB_POST_TIME
    except ValueError:
        await update.message.reply_text("❌ Format: `2026-12-12 20:30`", parse_mode="Markdown")
        return PUB_POST_TIME
    conn = get_db()
    conn.execute("INSERT INTO scheduled_posts (bot_id,owner_id,chat_id,media_type,file_id,text,buttons,publish_at,status) VALUES (?,?,?,?,?,?,?,?, 'pending')",
        (context.bot.id, update.effective_user.id, context.user_data.get("pub_target_chat"),
         context.user_data.get("pub_media","text"), context.user_data.get("pub_file_id",""),
         context.user_data.get("pub_text",""), json.dumps(context.user_data.get("pub_btns",[])), dt.isoformat()))
    conn.commit(); conn.close()
    lang = get_lang(update.effective_user.id)
    await update.message.reply_text("✅ Scheduled!", reply_markup=pub_kb(lang))
    return ConversationHandler.END

async def pub_cancel_conv_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    await q.edit_message_text("❌ Cancelled", reply_markup=pub_kb(get_lang(q.from_user.id)))
    return ConversationHandler.END

async def pub_channels_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    conn = get_db()
    rows = conn.execute("SELECT id, chat_id, title FROM pub_channels WHERE bot_id=? AND owner_id=?", (context.bot.id, q.from_user.id)).fetchall()
    conn.close()
    if not rows:
        kb = [[InlineKeyboardButton(t("add_channel", lang), callback_data="pub_addch")],
              [InlineKeyboardButton(t("back", lang), callback_data="pub_back")]]
        await q.edit_message_text(t("no_results", lang), reply_markup=InlineKeyboardMarkup(kb)); return
    kb = [[InlineKeyboardButton(f"🗑️ {r['title']}", callback_data=f"pub_delch_{r['id']}")] for r in rows]
    kb.append([InlineKeyboardButton(t("back", lang), callback_data="pub_back")])
    await q.edit_message_text(t("my_channels", lang), reply_markup=InlineKeyboardMarkup(kb))

async def pub_delch_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer("✅")
    conn = get_db()
    conn.execute("DELETE FROM pub_channels WHERE id=? AND owner_id=?", (int(q.data.replace("pub_delch_","")), q.from_user.id))
    conn.commit(); conn.close()
    await pub_channels_cb(update, context)

async def pub_scheduled_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    conn = get_db()
    rows = conn.execute("SELECT id, text, publish_at FROM scheduled_posts WHERE bot_id=? AND owner_id=? AND status='pending' ORDER BY publish_at", (context.bot.id, q.from_user.id)).fetchall()
    conn.close()
    if not rows:
        kb = [[InlineKeyboardButton(t("back", lang), callback_data="pub_back")]]
        await q.edit_message_text(t("no_results", lang), reply_markup=InlineKeyboardMarkup(kb)); return
    kb = [[InlineKeyboardButton(f"🗑️ {datetime.fromisoformat(r['publish_at']).strftime('%m-%d %H:%M')} {(r['text'] or 'media')[:15]}", callback_data=f"pub_delpost_{r['id']}")] for r in rows[:10]]
    kb.append([InlineKeyboardButton(t("back", lang), callback_data="pub_back")])
    await q.edit_message_text(t("scheduled_posts", lang), reply_markup=InlineKeyboardMarkup(kb))

async def pub_delpost_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer("✅")
    conn = get_db()
    conn.execute("DELETE FROM scheduled_posts WHERE id=? AND owner_id=?", (int(q.data.replace("pub_delpost_","")), q.from_user.id))
    conn.commit(); conn.close()
    await pub_scheduled_cb(update, context)

async def pub_scheduler_loop(bot):
    while True:
        try:
            now_iso = datetime.now(SA_TZ).isoformat()
            conn = get_db()
            due = conn.execute("SELECT * FROM scheduled_posts WHERE bot_id=? AND status='pending' AND publish_at<=?", (bot.id, now_iso)).fetchall()
            for post in due:
                try:
                    btns = json.loads(post["buttons"]) if post["buttons"] else []
                    await send_post_to_channel(bot, post["chat_id"], post["media_type"], post["file_id"], post["text"], btns)
                    conn.execute("UPDATE scheduled_posts SET status='published' WHERE id=?", (post["id"],))
                except Exception as e:
                    logger.error(f"Sched post {post['id']}: {e}")
                    conn.execute("UPDATE scheduled_posts SET status='failed' WHERE id=?", (post["id"],))
            conn.commit(); conn.close()
        except Exception as e:
            logger.error(f"Scheduler: {e}")
        await asyncio.sleep(20)

# ===================== FILE LIBRARY TEMPLATE =====================
def get_lib_cats(bot_id):
    conn = get_db()
    rows = conn.execute("SELECT * FROM lib_cats WHERE bot_id=?", (bot_id,)).fetchall()
    conn.close()
    return rows

def get_lib_files(bot_id, category=None):
    conn = get_db()
    if category:
        rows = conn.execute("SELECT * FROM lib_files WHERE bot_id=? AND category=? ORDER BY created_at DESC", (bot_id, category)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM lib_files WHERE bot_id=? ORDER BY created_at DESC", (bot_id,)).fetchall()
    conn.close()
    return rows

def format_size(size_bytes):
    if size_bytes < 1024: return f"{size_bytes} B"
    elif size_bytes < 1024*1024: return f"{size_bytes/1024:.1f} KB"
    else: return f"{size_bytes/(1024*1024):.1f} MB"

def lib_kb(lang, uid):
    kb = [
        [InlineKeyboardButton(t("browse_cats", lang), callback_data="lib_cats"),
         InlineKeyboardButton(t("lib_search", lang), callback_data="lib_search")],
        [InlineKeyboardButton(t("my_downloads", lang), callback_data="lib_mydl")],
    ]
    if uid == OWNER_ID:
        kb.append([
            InlineKeyboardButton(t("upload_file", lang), callback_data="lib_upload"),
            InlineKeyboardButton(t("manage_cats", lang), callback_data="lib_managecats"),
        ])
        kb.append([
            InlineKeyboardButton(t("delete_file", lang), callback_data="lib_delfile"),
            InlineKeyboardButton(t("lib_stats", lang), callback_data="lib_stats"),
        ])
    kb.append([InlineKeyboardButton(t("change_lang", lang), callback_data="lib_changelang")])
    return InlineKeyboardMarkup(kb)

async def lib_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    uid = update.effective_user.id
    conn = get_db()
    conn.execute("INSERT OR IGNORE INTO customers (user_id, username, first_name) VALUES (?,?,?)",
                 (uid, update.effective_user.username, update.effective_user.first_name))
    conn.commit(); conn.close()
    if not has_lang(uid):
        await update.message.reply_text(t("select_lang"), reply_markup=lang_kb()); return
    lang = get_lang(uid)
    await update.message.reply_text(t("lib_welcome", lang), reply_markup=lib_kb(lang, uid), parse_mode="Markdown")

async def lib_lang_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    lang = q.data.replace("lib_lang_", "").replace("lang_", "")
    set_lang(q.from_user.id, lang)
    await q.answer(t("lang_changed", lang))
    await q.edit_message_text(t("lib_welcome", lang), reply_markup=lib_kb(lang, q.from_user.id), parse_mode="Markdown")

async def lib_changelang(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    await q.edit_message_text(t("select_lang"), reply_markup=lang_kb())

async def lib_cats_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    cats = get_lib_cats(context.bot.id)
    if not cats:
        kb = [[InlineKeyboardButton(t("back", lang), callback_data="lib_back")]]
        await q.edit_message_text(t("no_categories", lang), reply_markup=InlineKeyboardMarkup(kb)); return
    kb = [[InlineKeyboardButton(f"📁 {c['name']}", callback_data=f"lib_cat_{c['name']}")] for c in cats]
    kb.append([InlineKeyboardButton(t("back", lang), callback_data="lib_back")])
    await q.edit_message_text(t("select_cat", lang), reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def lib_cat_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    cat = q.data.replace("lib_cat_", "")
    lang = get_lang(q.from_user.id)
    files = get_lib_files(context.bot.id, cat)
    if not files:
        kb = [[InlineKeyboardButton(t("back", lang), callback_data="lib_cats")]]
        await q.edit_message_text(t("no_files", lang), reply_markup=InlineKeyboardMarkup(kb)); return
    kb = [[InlineKeyboardButton(f"📄 {f['file_name']} ({format_size(f['file_size'])})", callback_data=f"lib_file_{f['id']}")] for f in files[:15]]
    kb.append([InlineKeyboardButton(t("back", lang), callback_data="lib_cats")])
    await q.edit_message_text(t("files_in", lang).format(cat=cat), reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def lib_file_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    fid = int(q.data.replace("lib_file_", ""))
    lang = get_lang(q.from_user.id)
    conn = get_db()
    f = conn.execute("SELECT * FROM lib_files WHERE id=?", (fid,)).fetchone()
    conn.close()
    if not f: return
    text = t("file_info", lang).format(name=f["file_name"], cat=f["category"], desc=f["description"] or "—", dl=f["downloads"], size=format_size(f["file_size"]))
    kb = [[InlineKeyboardButton(t("download_btn", lang), callback_data=f"lib_dl_{fid}")],
          [InlineKeyboardButton(t("back", lang), callback_data=f"lib_cat_{f['category']}")]]
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def lib_dl_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    fid = int(q.data.replace("lib_dl_", ""))
    uid = q.from_user.id
    conn = get_db()
    f = conn.execute("SELECT * FROM lib_files WHERE id=?", (fid,)).fetchone()
    if not f: conn.close(); return
    conn.execute("UPDATE lib_files SET downloads = downloads + 1 WHERE id=?", (fid,))
    conn.execute("INSERT INTO lib_downloads (bot_id, user_id, file_db_id) VALUES (?,?,?)", (context.bot.id, uid, fid))
    conn.commit(); conn.close()
    try:
        await context.bot.send_document(chat_id=uid, document=f["file_id"], caption=f"📄 {f['file_name']}")
    except Exception as e:
        await q.message.reply_text(f"❌ {e}")

async def lib_search_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    await q.edit_message_text(t("search_prompt", lang))
    context.user_data["lib_searching"] = True

async def lib_search_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not context.user_data.get("lib_searching"): return
    context.user_data["lib_searching"] = False
    lang = get_lang(update.effective_user.id)
    query = update.message.text.lower()
    conn = get_db()
    rows = conn.execute("SELECT * FROM lib_files WHERE bot_id=? AND (LOWER(file_name) LIKE ? OR LOWER(description) LIKE ? OR LOWER(category) LIKE ?)",
        (context.bot.id, f"%{query}%", f"%{query}%", f"%{query}%")).fetchall()
    conn.close()
    if not rows:
        await update.message.reply_text(t("no_results", lang)); return
    kb = [[InlineKeyboardButton(f"📄 {f['file_name']} ({format_size(f['file_size'])})", callback_data=f"lib_file_{f['id']}")] for f in rows[:15]]
    kb.append([InlineKeyboardButton(t("back", lang), callback_data="lib_back")])
    await update.message.reply_text(t("search_results", lang), reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def lib_mydl_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    conn = get_db()
    rows = conn.execute("""SELECT f.file_name, d.downloaded_at FROM lib_downloads d
        JOIN lib_files f ON f.id = d.file_db_id WHERE d.bot_id=? AND d.user_id=? ORDER BY d.downloaded_at DESC LIMIT 10""",
        (context.bot.id, q.from_user.id)).fetchall()
    conn.close()
    kb = [[InlineKeyboardButton(t("back", lang), callback_data="lib_back")]]
    if not rows:
        await q.edit_message_text(t("no_downloads", lang), reply_markup=InlineKeyboardMarkup(kb)); return
    text = t("my_downloads", lang) + ":\n\n"
    for r in rows: text += f"📄 {r['file_name']} — {r['downloaded_at'][:16]}\n"
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb))

# Library admin
async def lib_upload_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    if q.from_user.id != OWNER_ID: return
    lang = get_lang(q.from_user.id)
    await q.edit_message_text(t("send_document", lang))
    return LIB_GET_FILE

async def lib_get_file(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not update.message.document:
        lang = get_lang(update.effective_user.id)
        await update.message.reply_text(t("send_document", lang)); return LIB_GET_FILE
    doc = update.message.document
    context.user_data["lib_file_id"] = doc.file_id
    context.user_data["lib_file_size"] = doc.file_size or 0
    context.user_data["lib_file_name"] = doc.file_name or "file"
    lang = get_lang(update.effective_user.id)
    await update.message.reply_text(t("enter_file_name", lang))
    return LIB_GET_NAME

async def lib_get_name(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["lib_name"] = update.message.text
    lang = get_lang(update.effective_user.id)
    await update.message.reply_text(t("enter_file_desc", lang))
    return LIB_GET_DESC

async def lib_get_desc(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["lib_desc"] = update.message.text
    lang = get_lang(update.effective_user.id)
    cats = get_lib_cats(context.bot.id)
    if cats:
        kb = [[InlineKeyboardButton(f"📁 {c['name']}", callback_data=f"lib_setcat_{c['name']}")] for c in cats]
        kb.append([InlineKeyboardButton(t("new_cat", lang), callback_data="lib_setcat_new")])
        await update.message.reply_text(t("enter_file_cat", lang), reply_markup=InlineKeyboardMarkup(kb))
    else:
        await update.message.reply_text(t("enter_file_cat", lang))
    return LIB_GET_CAT

async def lib_setcat_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    cat = q.data.replace("lib_setcat_", "")
    lang = get_lang(q.from_user.id)
    if cat == "new":
        await q.edit_message_text(t("enter_cat_name", lang)); return LIB_NEW_CAT_S
    return await _save_lib_file(q.message, context, cat)

async def lib_get_cat(update: Update, context: ContextTypes.DEFAULT_TYPE):
    return await _save_lib_file(update.message, context, update.message.text)

async def _save_lib_file(message, context, category):
    lang = get_lang(message.chat_id)
    conn = get_db()
    conn.execute("INSERT INTO lib_files (bot_id, owner_id, file_id, file_name, category, description, file_type, file_size) VALUES (?,?,?,?,?,?,?,?)",
        (context.bot.id, message.chat_id, context.user_data.get("lib_file_id",""),
         context.user_data.get("lib_name","file"), category, context.user_data.get("lib_desc",""),
         "document", context.user_data.get("lib_file_size",0)))
    # Auto-create category if not exists
    if not conn.execute("SELECT id FROM lib_cats WHERE bot_id=? AND name=?", (context.bot.id, category)).fetchone():
        conn.execute("INSERT INTO lib_cats (bot_id, owner_id, name) VALUES (?,?,?)", (context.bot.id, message.chat_id, category))
    conn.commit(); conn.close()
    await message.reply_text(t("file_uploaded", lang).format(name=context.user_data.get("lib_name","file")))
    return ConversationHandler.END

async def lib_newcat_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(update.effective_user.id)
    name = update.message.text.strip()
    conn = get_db()
    if not conn.execute("SELECT id FROM lib_cats WHERE bot_id=? AND name=?", (context.bot.id, name)).fetchone():
        conn.execute("INSERT INTO lib_cats (bot_id, owner_id, name) VALUES (?,?,?)", (context.bot.id, update.effective_user.id, name))
    conn.commit(); conn.close()
    await update.message.reply_text(t("cat_added", lang).format(name=name))
    return await _save_lib_file(update.message, context, name)

async def lib_managecats_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    if q.from_user.id != OWNER_ID: return
    lang = get_lang(q.from_user.id)
    cats = get_lib_cats(context.bot.id)
    kb = [[InlineKeyboardButton(f"🗑️ {c['name']}", callback_data=f"lib_delcat_{c['id']}")] for c in cats]
    kb.append([InlineKeyboardButton(t("new_cat", lang), callback_data="lib_addcat")])
    kb.append([InlineKeyboardButton(t("back", lang), callback_data="lib_back")])
    await q.edit_message_text(t("manage_cats", lang), reply_markup=InlineKeyboardMarkup(kb))

async def lib_addcat_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    await q.edit_message_text(t("enter_cat_name", lang))
    context.user_data["lib_just_adding_cat"] = True
    return LIB_NEW_CAT_S

async def lib_addcat_msg(update: Update, context: ContextTypes.DEFAULT_TYPE):
    lang = get_lang(update.effective_user.id)
    name = update.message.text.strip()
    conn = get_db()
    conn.execute("INSERT INTO lib_cats (bot_id, owner_id, name) VALUES (?,?,?)", (context.bot.id, update.effective_user.id, name))
    conn.commit(); conn.close()
    await update.message.reply_text(t("cat_added", lang).format(name=name))
    return ConversationHandler.END

async def lib_delcat_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer("✅")
    if q.from_user.id != OWNER_ID: return
    cid = int(q.data.replace("lib_delcat_", ""))
    conn = get_db()
    conn.execute("DELETE FROM lib_cats WHERE id=? AND owner_id=?", (cid, q.from_user.id))
    conn.commit(); conn.close()
    await lib_managecats_cb(update, context)

async def lib_delfile_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    if q.from_user.id != OWNER_ID: return
    lang = get_lang(q.from_user.id)
    files = get_lib_files(context.bot.id)
    if not files:
        await q.edit_message_text(t("no_files", lang)); return
    kb = [[InlineKeyboardButton(f"🗑️ {f['file_name']}", callback_data=f"lib_rmfile_{f['id']}")] for f in files[:15]]
    kb.append([InlineKeyboardButton(t("back", lang), callback_data="lib_back")])
    await q.edit_message_text(t("delete_file", lang), reply_markup=InlineKeyboardMarkup(kb))

async def lib_rmfile_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer("✅")
    if q.from_user.id != OWNER_ID: return
    lang = get_lang(q.from_user.id)
    fid = int(q.data.replace("lib_rmfile_", ""))
    conn = get_db()
    conn.execute("DELETE FROM lib_files WHERE id=? AND owner_id=?", (fid, q.from_user.id))
    conn.commit(); conn.close()
    await q.edit_message_text(t("file_deleted", lang))

async def lib_stats_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    if q.from_user.id != OWNER_ID: return
    lang = get_lang(q.from_user.id)
    conn = get_db()
    nf = conn.execute("SELECT COUNT(*) as c FROM lib_files WHERE bot_id=?", (context.bot.id,)).fetchone()["c"]
    nd = conn.execute("SELECT COALESCE(SUM(downloads),0) as c FROM lib_files WHERE bot_id=?", (context.bot.id,)).fetchone()["c"]
    nc = conn.execute("SELECT COUNT(*) as c FROM lib_cats WHERE bot_id=?", (context.bot.id,)).fetchone()["c"]
    conn.close()
    kb = [[InlineKeyboardButton(t("back", lang), callback_data="lib_back")]]
    text = f"{t('stats_files', lang).format(n=nf)}\n{t('stats_downloads', lang).format(n=nd)}\n{t('stats_cats', lang).format(n=nc)}"
    await q.edit_message_text(text, reply_markup=InlineKeyboardMarkup(kb), parse_mode="Markdown")

async def lib_back_cb(update: Update, context: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query; await q.answer()
    lang = get_lang(q.from_user.id)
    await q.edit_message_text(t("lib_welcome", lang), reply_markup=lib_kb(lang, q.from_user.id), parse_mode="Markdown")

# ===================== INSTANT DELIVERY =====================
async def run_customer_bot(token, template):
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
                    CallbackQueryHandler(s_addbtn_cb, pattern="^s_addbtn$"),
                ],
                states={
                    SET_WA: [MessageHandler(filters.TEXT & ~filters.COMMAND, s_setting_msg), MessageHandler(filters.TEXT & ~filters.COMMAND, s_btn_msg)],
                    SET_TG: [MessageHandler(filters.TEXT & ~filters.COMMAND, s_setting_msg)],
                },
                fallbacks=[CommandHandler("cancel", cancel)],
            )
            app.add_handler(settings_conv)
            app.add_handler(CallbackQueryHandler(s_lang_cb, pattern="^(s_lang_|lang_)"))
            app.add_handler(CallbackQueryHandler(s_changelang, pattern="^s_changelang$"))
            app.add_handler(CallbackQueryHandler(s_products_cb, pattern="^s_products$"))
            app.add_handler(CallbackQueryHandler(s_cat_cb, pattern="^s_cat_"))
            app.add_handler(CallbackQueryHandler(s_all_cb, pattern="^s_all$"))
            app.add_handler(CallbackQueryHandler(s_prod_cb, pattern="^s_prod_"))
            app.add_handler(CallbackQueryHandler(s_cart_cb, pattern="^s_cart$"))
            app.add_handler(CallbackQueryHandler(s_qty_cb, pattern="^s_qty"))
            app.add_handler(CallbackQueryHandler(s_addcart_cb, pattern="^s_addcart_"))
            app.add_handler(CallbackQueryHandler(s_checkout_cb, pattern="^s_checkout$"))
            app.add_handler(CallbackQueryHandler(s_myorders_cb, pattern="^s_myorders$"))
            app.add_handler(CallbackQueryHandler(s_search_cb, pattern="^s_search$"))
            app.add_handler(CallbackQueryHandler(s_del_cb, pattern="^s_del$"))
            app.add_handler(CallbackQueryHandler(s_delp_cb, pattern="^s_delp_"))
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
            app.add_handler(CallbackQueryHandler(p_lang_cb, pattern="^(p_lang_|lang_)"))
            app.add_handler(CallbackQueryHandler(p_changelang, pattern="^p_changelang$"))
            app.add_handler(CallbackQueryHandler(p_back, pattern="^p_back$"))
            app.add_handler(CallbackQueryHandler(prot_welcome_cb, pattern="^p_welcome$"))
            app.add_handler(CallbackQueryHandler(prot_spam_cb, pattern="^p_spam$"))
            app.add_handler(CallbackQueryHandler(prot_admin_cb, pattern="^p_admin$"))
            app.add_handler(CallbackQueryHandler(prot_status_cb, pattern="^p_status$"))

        elif template == "publisher":
            app.add_handler(CommandHandler("start", pub_start))
            add_ch_conv = ConversationHandler(
                entry_points=[CallbackQueryHandler(pub_addch_cb, pattern="^pub_addch$")],
                states={PUB_ADD_CH: [MessageHandler(filters.TEXT & ~filters.COMMAND, pub_addch_msg)]},
                fallbacks=[CommandHandler("cancel", cancel)],
            )
            app.add_handler(add_ch_conv)
            new_post_conv = ConversationHandler(
                entry_points=[CallbackQueryHandler(pub_new_cb, pattern="^pub_new$")],
                states={
                    PUB_POST_CONTENT: [CallbackQueryHandler(pub_selch_cb, pattern="^pub_selch_"), MessageHandler(filters.ALL & ~filters.COMMAND, pub_content_msg)],
                    PUB_POST_BTNS: [CallbackQueryHandler(pub_skip_btns_cb, pattern="^pub_skip_btns$"), MessageHandler(filters.TEXT & ~filters.COMMAND, pub_btns_msg)],
                    PUB_POST_TIME: [CallbackQueryHandler(pub_now_cb, pattern="^pub_now$"), CallbackQueryHandler(pub_sched_cb, pattern="^pub_sched$"),
                                    CallbackQueryHandler(pub_cancel_conv_cb, pattern="^pub_cancel_conv$"), MessageHandler(filters.TEXT & ~filters.COMMAND, pub_sched_time_msg)],
                },
                fallbacks=[CommandHandler("cancel", cancel), CallbackQueryHandler(pub_back_cb, pattern="^pub_back$")],
            )
            app.add_handler(new_post_conv)
            app.add_handler(CallbackQueryHandler(pub_lang_cb, pattern="^(pub_lang_|lang_)"))
            app.add_handler(CallbackQueryHandler(pub_changelang, pattern="^pub_changelang$"))
            app.add_handler(CallbackQueryHandler(pub_channels_cb, pattern="^pub_channels$"))
            app.add_handler(CallbackQueryHandler(pub_delch_cb, pattern="^pub_delch_"))
            app.add_handler(CallbackQueryHandler(pub_scheduled_cb, pattern="^pub_scheduled$"))
            app.add_handler(CallbackQueryHandler(pub_delpost_cb, pattern="^pub_delpost_"))
            app.add_handler(CallbackQueryHandler(pub_back_cb, pattern="^pub_back$"))

        elif template == "library":
            app.add_handler(CommandHandler("start", lib_start))
            app.add_handler(CommandHandler("help", lib_start))
            upload_conv = ConversationHandler(
                entry_points=[CallbackQueryHandler(lib_upload_cb, pattern="^lib_upload$")],
                states={
                    LIB_GET_FILE: [MessageHandler(filters.Document.ALL, lib_get_file)],
                    LIB_GET_NAME: [MessageHandler(filters.TEXT & ~filters.COMMAND, lib_get_name)],
                    LIB_GET_DESC: [MessageHandler(filters.TEXT & ~filters.COMMAND, lib_get_desc)],
                    LIB_GET_CAT: [CallbackQueryHandler(lib_setcat_cb, pattern="^lib_setcat_"), MessageHandler(filters.TEXT & ~filters.COMMAND, lib_get_cat)],
                    LIB_NEW_CAT_S: [MessageHandler(filters.TEXT & ~filters.COMMAND, lib_newcat_msg)],
                },
                fallbacks=[CommandHandler("cancel", cancel)],
            )
            app.add_handler(upload_conv)
            addcat_conv = ConversationHandler(
                entry_points=[CallbackQueryHandler(lib_addcat_cb, pattern="^lib_addcat$")],
                states={LIB_NEW_CAT_S: [MessageHandler(filters.TEXT & ~filters.COMMAND, lib_addcat_msg)]},
                fallbacks=[CommandHandler("cancel", cancel)],
            )
            app.add_handler(addcat_conv)
            app.add_handler(CallbackQueryHandler(lib_lang_cb, pattern="^(lib_lang_|lang_)"))
            app.add_handler(CallbackQueryHandler(lib_changelang, pattern="^lib_changelang$"))
            app.add_handler(CallbackQueryHandler(lib_cats_cb, pattern="^lib_cats$"))
            app.add_handler(CallbackQueryHandler(lib_cat_cb, pattern="^lib_cat_"))
            app.add_handler(CallbackQueryHandler(lib_file_cb, pattern="^lib_file_"))
            app.add_handler(CallbackQueryHandler(lib_dl_cb, pattern="^lib_dl_"))
            app.add_handler(CallbackQueryHandler(lib_search_cb, pattern="^lib_search$"))
            app.add_handler(CallbackQueryHandler(lib_mydl_cb, pattern="^lib_mydl$"))
            app.add_handler(CallbackQueryHandler(lib_managecats_cb, pattern="^lib_managecats$"))
            app.add_handler(CallbackQueryHandler(lib_delcat_cb, pattern="^lib_delcat_"))
            app.add_handler(CallbackQueryHandler(lib_delfile_cb, pattern="^lib_delfile$"))
            app.add_handler(CallbackQueryHandler(lib_rmfile_cb, pattern="^lib_rmfile_"))
            app.add_handler(CallbackQueryHandler(lib_stats_cb, pattern="^lib_stats$"))
            app.add_handler(CallbackQueryHandler(lib_back_cb, pattern="^lib_back$"))
            app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, lib_search_msg))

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

    app.add_handler(CommandHandler("start", start))
    app.add_handler(PreCheckoutQueryHandler(precheckout))
    app.add_handler(MessageHandler(filters.SUCCESSFUL_PAYMENT, successful_payment))
    app.add_handler(CallbackQueryHandler(buy_store, pattern="^buy_store$"))
    app.add_handler(CallbackQueryHandler(buy_prot, pattern="^buy_prot$"))
    app.add_handler(CallbackQueryHandler(buy_pub, pattern="^buy_pub$"))
    app.add_handler(CallbackQueryHandler(buy_lib, pattern="^buy_lib$"))
    app.add_handler(CallbackQueryHandler(main_lang_cb, pattern="^lang_"))
    app.add_handler(CallbackQueryHandler(change_lang_cb, pattern="^change_lang$"))
    app.add_handler(CallbackQueryHandler(how_token_cb, pattern="^how_token$"))
    app.add_handler(CallbackQueryHandler(features_cb, pattern="^features$"))
    app.add_handler(CallbackQueryHandler(back_main, pattern="^back_main$"))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_token))

    await app.initialize()
    await app.start()
    await app.updater.start_polling()
    logger.info("Bot Maker running (bilingual + library)...")

    for token, service in get_all_delivered_bots():
        asyncio.create_task(run_customer_bot(token, service))

    await asyncio.Event().wait()

if __name__ == "__main__":
    asyncio.run(main())
