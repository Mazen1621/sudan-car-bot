"""
bot_enhanced.py — Sudan Car Finder Bot
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
Sources:
  1. محرك بحث السودان  (Firebase)
  2. Facebook scraper
  3. Supabase — مفقود/موجود app (local SQLite)

Powered by 1621 Security Group
"""

import logging
import asyncio
from typing import List, Dict

from telegram import (
    Update,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    ForceReply,
)
from telegram.constants import ChatAction
from telegram.ext import (
    Application,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    CallbackQueryHandler,
    filters,
)
from telegram.request import HTTPXRequest

from scraper import search_by_chassis, search_by_plate
from fb_scraper import search_by_chassis_facebook, search_by_plate_facebook
from supabase_scraper import (
    search_supabase_by_chassis,
    search_supabase_by_plate,
    start_background_sync,
    get_db_stats,
)

# ─────────────────────────────────────────────────────────
# CONFIG
# ─────────────────────────────────────────────────────────

import os
TELEGRAM_BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("bot")

ASK_VIN, ASK_PLATE = range(2)

# ─────────────────────────────────────────────────────────
# KEYBOARDS
# ─────────────────────────────────────────────────────────

def kb_main() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("🔍 ابدأ البحث", callback_data="start_search"),
        InlineKeyboardButton("ℹ️ مساعدة",      callback_data="help"),
    ]])

def kb_after() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("🔍 بحث جديد",   callback_data="start_search"),
        InlineKeyboardButton("📊 إحصائيات",    callback_data="stats"),
    ]])

def kb_help() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("🔍 ابدأ البحث",  callback_data="start_search"),
        InlineKeyboardButton("🏠 الرئيسية",    callback_data="main_menu"),
    ]])

# ─────────────────────────────────────────────────────────
# HELPERS
# ─────────────────────────────────────────────────────────

def fmt_date(ts: str) -> str:
    if not ts:
        return "غير متوفر"
    return ts.strip().split("T")[0]

async def safe_edit(query, text: str, keyboard=None):
    try:
        await query.edit_message_text(
            text=text,
            reply_markup=keyboard,
            parse_mode="HTML",
            disable_web_page_preview=True,
        )
    except Exception as e:
        if "not modified" not in str(e).lower():
            await query.message.reply_text(
                text=text,
                reply_markup=keyboard,
                parse_mode="HTML",
                disable_web_page_preview=True,
            )

# ─────────────────────────────────────────────────────────
# SEARCH
# ─────────────────────────────────────────────────────────

async def search_all(vin: str, plate: str) -> Dict[str, List[Dict]]:
    results: Dict[str, List[Dict]] = {
        "firebase_chassis": [],
        "firebase_plate":   [],
        "facebook_chassis": [],
        "facebook_plate":   [],
        "supabase_chassis": [],
        "supabase_plate":   [],
    }

    # Source 1: Firebase
    try:
        results["firebase_chassis"] = search_by_chassis(vin)
        results["firebase_plate"]   = search_by_plate(plate)
    except Exception as e:
        log.error("Firebase error: %s", e)

    # Source 2: Facebook — fix #7: wrap in timeout so it never blocks the bot
    try:
        loop = asyncio.get_event_loop()
        fb_chassis, fb_plate = await asyncio.wait_for(
            asyncio.gather(
                loop.run_in_executor(None, search_by_chassis_facebook, vin),
                loop.run_in_executor(None, search_by_plate_facebook, plate),
            ),
            timeout=15.0
        )
        results["facebook_chassis"] = fb_chassis or []
        results["facebook_plate"]   = fb_plate   or []
    except asyncio.TimeoutError:
        log.warning("Facebook timed out — skipping")
    except Exception as e:
        log.error("Facebook error: %s", e)

    # Source 3: Supabase local DB — instant, no network
    try:
        results["supabase_chassis"] = search_supabase_by_chassis(vin)
        results["supabase_plate"]   = search_supabase_by_plate(plate)
    except Exception as e:
        log.error("Supabase error: %s", e)

    return results

# ─────────────────────────────────────────────────────────
# FORMATTERS
# ─────────────────────────────────────────────────────────

def _ediv() -> str:
    return "═" * 34 + "\n"

def _fmt_firebase(i: int, doc: dict) -> str:
    """
    Firebase fields: brand, model, owner_phone, finder_phone,
                     tracking_number, timestamp
    Fix #5: show date
    Fix #9: show finder_phone as "من وجدها"
    """
    brand = doc.get("brand", "")
    model = doc.get("model", "")
    lines = [f"   <b>{i}. 🚗 {brand} {model}</b>\n"]

    # owner = person who reported car missing
    if doc.get("owner_phone"):
        lines.append(f"       📞 <b>صاحب السيارة:</b> <code>{doc['owner_phone']}</code>\n")

    # finder = person who found it
    if doc.get("finder_phone"):
        lines.append(f"       📞 <b>من وجدها:</b> <code>{doc['finder_phone']}</code>\n")
    elif doc.get("finder_info"):
        lines.append(f"       👤 <b>الباحث:</b> {doc['finder_info']}\n")

    if doc.get("tracking_number"):
        lines.append(f"       🔢 <b>رقم التتبع:</b> {doc['tracking_number']}\n")

    if doc.get("timestamp"):
        lines.append(f"       📅 <b>التاريخ:</b> {fmt_date(str(doc['timestamp']))}\n")

    return "".join(lines)

def _fmt_facebook(i: int, doc: dict) -> str:
    lines = [f"   <b>{i}. 📘 منشور فيسبوك</b>\n"]
    if doc.get("timestamp"):
        lines.append(f"       📅 {fmt_date(str(doc['timestamp']))}\n")
    if doc.get("facebook_post"):
        lines.append(f"       📄 {doc['facebook_post'][:120]}...\n")
    return "".join(lines)

def _fmt_supabase(i: int, doc: dict) -> str:
    sec   = doc.get("source_section", "؟")
    emoji = "🔴" if sec == "مفقود" else "🟢"
    parts = [doc.get("make",""), doc.get("model",""), doc.get("year","")]
    car   = " ".join(p for p in parts if p)
    lines = [f"   <b>{i}. {emoji} {sec}"]
    if car:
        lines.append(f" — {car}")
    lines.append("</b>\n")

    if doc.get("color"):
        lines.append(f"       🎨 <b>اللون:</b> {doc['color']}\n")
    if doc.get("city"):
        lines.append(f"       📍 <b>المدينة:</b> {doc['city']}\n")
    if doc.get("plate"):
        lines.append(f"       🔢 <b>اللوحة:</b> {doc['plate']}\n")
    if doc.get("vin"):
        lines.append(f"       🔑 <b>الشاسي:</b> {doc['vin']}\n")
    if doc.get("phone"):
        lines.append(f"       📞 <b>الهاتف:</b> <code>{doc['phone']}</code>\n")
    if doc.get("created_at"):
        lines.append(f"       📅 <b>التاريخ:</b> {fmt_date(str(doc['created_at']))}\n")
    if doc.get("description"):
        lines.append(f"       📄 {doc['description'][:100]}\n")
    return "".join(lines)

def format_results(results: Dict, vin: str, plate: str) -> str:
    parts = []
    parts.append("🔍 <b>نتائج البحث</b>\n\n")

    # ── Source 1: محرك بحث السودان ────────────────────────
    fc = results["firebase_chassis"]
    fp = results["firebase_plate"]
    parts.append("🌐 <b>محرك بحث السودان</b>\n")
    parts.append(f"شاسي: <code>{vin}</code>\n")
    if fc:
        for i, d in enumerate(fc[:3], 1):
            parts.append(_fmt_firebase(i, d))
    else:
        parts.append("   لا توجد نتائج\n")
    parts.append(f"\nلوحة: <code>{plate}</code>\n")
    if fp:
        for i, d in enumerate(fp[:3], 1):
            parts.append(_fmt_firebase(i, d))
    else:
        parts.append("   لا توجد نتائج\n")
    parts.append(_ediv())

    # ── Source 2: Facebook ────────────────────────────────
    xc = results["facebook_chassis"]
    xp = results["facebook_plate"]
    parts.append("📘 <b>مجموعة فيسبوك</b>\n")
    parts.append(f"شاسي: <code>{vin}</code>\n")
    if xc:
        for i, d in enumerate(xc[:3], 1):
            parts.append(_fmt_facebook(i, d))
    else:
        parts.append("   لا توجد نتائج\n")
    parts.append(f"\nلوحة: <code>{plate}</code>\n")
    if xp:
        for i, d in enumerate(xp[:3], 1):
            parts.append(_fmt_facebook(i, d))
    else:
        parts.append("   لا توجد نتائج\n")
    parts.append(_ediv())

    # ── Source 3: Supabase ────────────────────────────────
    sc = results["supabase_chassis"]
    sp = results["supabase_plate"]
    parts.append("📱 <b>Supabase — تطبيق مفقود / موجود</b>\n")
    parts.append(f"شاسي: <code>{vin}</code>\n")
    if sc:
        for i, d in enumerate(sc[:3], 1):
            parts.append(_fmt_supabase(i, d))
    else:
        parts.append("   لا توجد نتائج\n")
    parts.append(f"\nلوحة: <code>{plate}</code>\n")
    if sp:
        for i, d in enumerate(sp[:3], 1):
            parts.append(_fmt_supabase(i, d))
    else:
        parts.append("   لا توجد نتائج\n")
    parts.append(_ediv())

    # ── Summary — fix #6 ──────────────────────────────────
    total = sum(len(v) for v in results.values())
    if total == 0:
        parts.append(
            "😔 <b>لم يتم العثور على أي نتائج</b>\n\n"
            "💡 تأكد من:\n"
            "• إدخال آخر 6 أرقام من الشاسي\n"
            "• كتابة رقم اللوحة بدون مسافات\n"
        )
    else:
        parts.append(f"✅ <b>إجمالي النتائج: {total}</b>\n")

    parts.append("\n<i>⚙️ Powered by 1621 Security Group</i>")
    return "".join(parts)

# ─────────────────────────────────────────────────────────
# HANDLERS
# ─────────────────────────────────────────────────────────

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if query:
        await query.answer()
    user = update.effective_user
    # fix #4: removed example text from step 1
    text = (
        f"👋 أهلاً {user.mention_html()}!\n\n"
        "🚗 <b>بوت البحث عن السيارات المفقودة في السودان</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "🔍 يبحث في <b>3 مصادر</b> في آن واحد:\n"
        "  🌐 محرك بحث السودان\n"
        "  📘 مجموعة فيسبوك\n"
        "  📱 تطبيق مفقود / موجود\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "📝 <b>الخطوة الأولى:</b> أدخل آخر 6 أرقام من الشاسي\n\n"
        "<i>⚙️ Powered by 1621 Security Group</i>"
    )
    ctx.user_data.clear()
    if query:
        await safe_edit(query, text, kb_main())
    else:
        await update.message.reply_html(text, reply_markup=kb_main())
    return ASK_VIN


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query:
        await query.answer()
    text = (
        "📖 <b>كيفية الاستخدام</b>\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n\n"
        "1️⃣ اضغط <b>ابدأ البحث</b> أو أرسل /start\n"
        "2️⃣ أدخل آخر 6 أرقام من الشاسي\n"
        "3️⃣ أدخل رقم اللوحة\n"
        "4️⃣ تظهر النتائج من جميع المصادر\n\n"
        "━━━━━━━━━━━━━━━━━━━━━━\n"
        "🔍 <b>المصادر:</b>\n"
        "  🌐 محرك بحث السودان\n"
        "  📘 مجموعة فيسبوك\n"
        "  📱 Supabase (~130,000 سجل)\n\n"
        "📱 <b>تطبيق مفقود/موجود:</b>\n"
        "  • يُحدَّث كل 10 دقائق تلقائياً\n"
        "  • البحث فوري من قاعدة بيانات محلية\n\n"
        "<i>⚙️ Powered by 1621 Security Group</i>"
    )
    if query:
        await safe_edit(query, text, kb_help())
    else:
        await update.message.reply_html(text, reply_markup=kb_help())


async def cmd_stats(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    if query:
        await query.answer()
    try:
        s = get_db_stats()
        text = (
            "📊 <b>إحصائيات قاعدة البيانات</b>\n"
            "━━━━━━━━━━━━━━━━━━━━━━\n\n"
            "📱 <b>Supabase — مفقود / موجود:</b>\n"
            f"   🔴 مفقود:    <b>{s['missing']:,}</b>\n"
            f"   🟢 موجود:    <b>{s['found']:,}</b>\n"
            f"   📦 الإجمالي: <b>{s['total']:,}</b>\n\n"
            f"🕐 آخر تحديث: <code>{s['last_sync']}</code>\n"
            "🔄 كل 10 دقائق\n\n"
            "<i>⚙️ Powered by 1621 Security Group</i>"
        )
    except Exception as e:
        text = f"❌ خطأ: {e}"
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton("🔍 ابدأ البحث", callback_data="start_search")
    ]])
    if query:
        await safe_edit(query, text, kb)
    else:
        await update.message.reply_html(text, reply_markup=kb)


async def receive_vin(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    vin = update.message.text.strip()
    if not vin:
        await update.message.reply_text("⚠️ يرجى إدخال رقم الشاسي.")
        return ASK_VIN
    ctx.user_data["vin"] = vin
    # fix #4: removed "مثال: ABC123"
    await update.message.reply_html(
        f"✅ الشاسي: <code>{vin}</code>\n\n"
        "📝 <b>الخطوة الثانية:</b> أدخل رقم اللوحة",
        reply_markup=ForceReply(selective=True),
    )
    return ASK_PLATE


async def receive_plate(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    plate = update.message.text.strip()
    if not plate:
        await update.message.reply_text("⚠️ يرجى إدخال رقم اللوحة.")
        return ASK_PLATE

    vin = ctx.user_data.get("vin", "")

    await ctx.bot.send_chat_action(
        chat_id=update.effective_chat.id,
        action=ChatAction.TYPING
    )

    # fix #8: no مفقود/موجود mention, added Supabase label
    wait_msg = await update.message.reply_html(
        "⏳ <b>جاري البحث في جميع المصادر...</b>\n"
        "  🌐 محرك بحث السودان\n"
        "  📘 Facebook\n"
        "  📱 Supabase\n\n"
        "يرجى الانتظار..."
    )

    try:
        results  = await search_all(vin, plate)
        response = format_results(results, vin, plate)
        await wait_msg.delete()
        await update.message.reply_html(
            response,
            reply_markup=kb_after(),
            disable_web_page_preview=True,
        )
    except Exception as e:
        log.error("Search failed: %s", e)
        await wait_msg.edit_text(
            "❌ حدث خطأ أثناء البحث. حاول مرة أخرى.",
            reply_markup=kb_main(),
        )

    return ConversationHandler.END


async def cancel(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    if query:
        await query.answer()
    ctx.user_data.clear()
    text = "🚫 تم الإلغاء."
    if query:
        await safe_edit(query, text, kb_main())
    else:
        await update.message.reply_html(text, reply_markup=kb_main())
    return ConversationHandler.END


async def button_handler(update: Update, ctx: ContextTypes.DEFAULT_TYPE) -> int:
    query = update.callback_query
    await query.answer()
    if query.data in ("start_search", "new_search", "main_menu"):
        return await cmd_start(update, ctx)
    if query.data == "help":
        await cmd_help(update, ctx)
        return ASK_VIN
    if query.data == "stats":
        await cmd_stats(update, ctx)
        return ConversationHandler.END
    return ASK_VIN

# ─────────────────────────────────────────────────────────
# MAIN
# ─────────────────────────────────────────────────────────

def main() -> None:
    start_background_sync()
    request_config = HTTPXRequest(
        read_timeout=30.0,
        write_timeout=30.0,
        connect_timeout=30.0,
        pool_timeout=30.0
    )

    app = Application.builder().token(TELEGRAM_BOT_TOKEN).request(request_config).build()

    conv = ConversationHandler(
        entry_points=[
            CommandHandler("start",         cmd_start),
            CallbackQueryHandler(cmd_start, pattern="^(start_search|new_search|main_menu)$"),
        ],
        states={
            ASK_VIN: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_vin),
                CallbackQueryHandler(button_handler),
            ],
            ASK_PLATE: [
                MessageHandler(filters.TEXT & ~filters.COMMAND, receive_plate),
                CallbackQueryHandler(button_handler),
            ],
        },
        fallbacks=[
            CommandHandler("cancel", cancel),
            CallbackQueryHandler(cancel, pattern="^cancel$"),
        ],
    )

    app.add_handler(conv)
    app.add_handler(CommandHandler("help",  cmd_help))
    app.add_handler(CommandHandler("stats", cmd_stats))
    app.add_handler(CallbackQueryHandler(cmd_help,  pattern="^help$"))
    app.add_handler(CallbackQueryHandler(cmd_stats, pattern="^stats$"))

    log.info("Bot started — 1621 Security Group")
    # fix #7: increased all timeouts to prevent freeze on slow connection
    app.run_polling(allowed_updates=Update.ALL_TYPES)

if __name__ == "__main__":
    main()
