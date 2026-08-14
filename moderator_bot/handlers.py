from __future__ import annotations

import logging
import re
from typing import Optional, List

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, CallbackQueryHandler, ContextTypes, filters

from telegrambot.base_bot import BaseBotService
from services.security_service import SecurityService
from models.offerwall import OfferwallConversion

logger = logging.getLogger(__name__)

SPAM_PATTERNS: List[str] = [
    r"https?://(?:www\.)?(?:bit\.ly|tinyurl\.com|t\.me/\w+)",
    r"(?i)buy\s+followers?",
    r"(?i)make\s+money\s+fast",
]


class ModeratorBotService(BaseBotService):
    bot_name = "moderator"
    description = "@TaskEarnModerator_bot - Anti-spam group protection and link filtering"

    def register_handlers(self, application: Application) -> None:
        application.add_handler(CommandHandler("start", self.start_command))
        application.add_handler(CommandHandler("status", self.status_command))
        application.add_handler(CommandHandler("help", self.help_command))
        application.add_handler(CommandHandler("filter", self.filter_command))
        application.add_handler(CommandHandler("blacklist", self.blacklist_command))
        application.add_handler(CommandHandler("fraud", self.fraud_command))
        application.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, self.filter_message))
        application.add_handler(CallbackQueryHandler(self.handle_callback))

    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        text = (
            "Moderator Bot active.\n"
            "Protecting groups from spam and malicious links.\n\n"
            "Commands:\n/filter - Manage filters\n/blacklist - View blacklist\n/status - Bot status\n/help - Help"
        )
        await update.effective_chat.send_message(text)

    async def status_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        try:
            async with self.get_db() as db:
                security_svc = SecurityService(db)
                stats = await security_svc.get_security_stats()
                db_status = f"connected\nBlocked VPN: {stats['blocked_vpn_users']}\nBlocked emulators: {stats['blocked_emulators']}"
        except Exception as exc:
            logger.exception("DB check failed: %s", exc)
            db_status = "error"
        await update.effective_chat.send_message(f"Moderator Bot is running.\nDatabase: {db_status}")

    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        await update.effective_chat.send_message(
            "Moderation commands:\n/filter - Manage filters\n/blacklist - View blacklist\nAutomatically filters spam links."
        )

    async def filter_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        await update.effective_chat.send_message(f"Active spam filters: {len(SPAM_PATTERNS)}")

    async def blacklist_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        try:
            async with self.get_db() as db:
                security_svc = SecurityService(db)
                entries = await security_svc.get_blacklist(limit=10)
                if not entries:
                    await update.effective_chat.send_message("Blacklist is empty.")
                    return
                lines = [f"- User {e.user_id}: {e.reason or 'No reason'}" for e in entries]
                await update.effective_chat.send_message("Blacklist:\n" + "\n".join(lines))
        except Exception as exc:
            logger.exception("Failed to fetch blacklist: %s", exc)
            await update.effective_chat.send_message("Failed to load blacklist.")

    async def fraud_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        offer_id = context.args[0] if context.args else None
        if not offer_id:
            await update.effective_chat.send_message("Usage: /fraud <offer_id>")
            return
        try:
            async with self.get_db() as db:
                result = await db.execute(select(OfferwallConversion).where(OfferwallConversion.offer_id == offer_id))
                conversions = result.scalars().all()
                if not conversions:
                    await update.effective_chat.send_message(f"No conversions found for offer {offer_id}.")
                    return
                ip_count = len(set(c.ip_address for c in conversions if c.ip_address))
                user_count = len(set(c.user_id for c in conversions if c.user_id))
                await update.effective_chat.send_message(f"Offer {offer_id}:\nConversions: {len(conversions)}\nUnique IPs: {ip_count}\nUnique Users: {user_count}")
        except Exception as exc:
            logger.exception("Failed to check fraud: %s", exc)
            await update.effective_chat.send_message("Failed to check fraud.")

    async def filter_message(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_message is None or update.effective_message.text is None:
            return
        text = update.effective_message.text
        for pattern in SPAM_PATTERNS:
            if re.search(pattern, text):
                user_id = update.effective_message.from_user.id if update.effective_message.from_user else "unknown"
                logger.info("Spam detected from user %s", user_id)
                try:
                    await update.effective_message.delete()
                except Exception:
                    pass
                return

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.callback_query is not None:
            await update.callback_query.answer("Action recorded.")


service = ModeratorBotService()
