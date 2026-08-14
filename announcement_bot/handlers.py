from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, text
from telegram import Update
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

from telegrambot.base_bot import BaseBotService
from services.notification_service import NotificationService
from models.notification import NotificationType, NotificationPriority
from models.user import User

logger = logging.getLogger(__name__)


class AnnouncementBotService(BaseBotService):
    bot_name = "announcement"
    description = "@TaskEarnAnnouncementBt_bot - Global platform news broadcast dispatcher"

    def register_handlers(self, application: Application) -> None:
        application.add_handler(CommandHandler("start", self.start_command))
        application.add_handler(CommandHandler("status", self.status_command))
        application.add_handler(CommandHandler("help", self.help_command))
        application.add_handler(CommandHandler("broadcast", self.broadcast_command))
        application.add_handler(CallbackQueryHandler(self.handle_callback))

    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        text = (
            "Welcome to TaskEarn Announcements.\n"
            "You will receive platform news here.\n\n"
            "Commands:\n/status - Bot status\n/help - Help\n/broadcast <message> - Send broadcast"
        )
        await update.effective_chat.send_message(text)

    async def status_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        try:
            async with self.get_db() as db:
                result = await db.execute(select(User).limit(1))
                user = result.scalar_one_or_none()
                db_status = "connected" if user is not None else "connected (empty)"
        except Exception as exc:
            logger.exception("DB check failed: %s", exc)
            db_status = "error"
        await update.effective_chat.send_message(f"Announcement Bot is running.\nDatabase: {db_status}")

    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        await update.effective_chat.send_message(
            "This bot delivers platform announcements.\nCommands: /start, /status, /help, /broadcast"
        )

    async def broadcast_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        message = " ".join(context.args) if context.args else "No message provided."
        try:
            async with self.get_db() as db:
                notification_svc = NotificationService(db)
                count = await notification_svc.send_broadcast(
                    notification_type=NotificationType.ADMIN_BROADCAST,
                    title="Platform Announcement",
                    message=message,
                    priority=NotificationPriority.HIGH,
                )
            await update.effective_chat.send_message(f"Broadcast sent to {count} users.")
        except Exception as exc:
            logger.exception("Failed to broadcast: %s", exc)
            await update.effective_chat.send_message("Failed to send broadcast.")

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.callback_query is not None:
            await update.callback_query.answer("Received.")


service = AnnouncementBotService()
