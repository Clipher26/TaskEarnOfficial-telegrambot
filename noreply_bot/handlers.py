from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from telegram import Update
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

from telegrambot.base_bot import BaseBotService
from services.notification_service import NotificationService
from models.notification import NotificationType, NotificationPriority
from models.user import User
from models.user import User

logger = logging.getLogger(__name__)


class NoreplyBotService(BaseBotService):
    bot_name = "noreply"
    description = "@TaskEarnNoreply_bot - System notifications and transaction alerts"

    def register_handlers(self, application: Application) -> None:
        application.add_handler(CommandHandler("start", self.start_command))
        application.add_handler(CommandHandler("status", self.status_command))
        application.add_handler(CommandHandler("help", self.help_command))
        application.add_handler(CommandHandler("alerts", self.alerts_command))
        application.add_handler(CallbackQueryHandler(self.handle_callback))

    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        user = update.effective_user
        args = context.args or []
        deep_link = args[0] if args else None
        linked = False
        if deep_link:
            try:
                async with self.get_db() as db:
                    from jose import jwt
                    from core.config import settings
                    payload = jwt.decode(deep_link, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
                    user_id = payload.get("sub")
                    if user_id:
                        from sqlalchemy import update
                        await db.execute(
                            update(User).where(User.id == user_id).values(
                                telegram_id=user.id,
                                telegram_username=user.username or user.first_name,
                            )
                        )
                        await db.commit()
                        linked = True
            except Exception as exc:
                logger.warning("Deep-link failed for user %s: %s", user.id, exc)
        text = (
            "Welcome to TaskEarn Notifications Bot.\n"
            "You will receive system alerts here.\n\n"
            "Commands:\n/status - Bot status\n/help - Help\n/alerts - Recent alerts"
        )
        if linked:
            text = "Account linked successfully!\n\n" + text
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
        await update.effective_chat.send_message(f"Bot is running.\nDatabase: {db_status}")

    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        await update.effective_chat.send_message(
            "This bot delivers system notifications.\n"
            "Commands: /start, /status, /help, /alerts"
        )

    async def alerts_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        try:
            async with self.get_db() as db:
                notification_svc = NotificationService(db)
                notifications, total = await notification_svc.get_user_notifications(
                    user_id=update.effective_user.id,
                    limit=5,
                )
                if not notifications:
                    await update.effective_chat.send_message("No recent alerts.")
                    return
                lines = []
                for n in notifications:
                    lines.append(f"- [{n.type.value}] {n.title}: {n.message}")
                await update.effective_chat.send_message("\n".join(lines))
        except Exception as exc:
            logger.exception("Failed to fetch alerts: %s", exc)
            await update.effective_chat.send_message("Failed to load alerts.")

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.callback_query is not None:
            await update.callback_query.answer("Notification acknowledged.")

    async def send_deposit_alert(self, chat_id: int, user_id: str, amount: float, currency: str) -> None:
        text = f"Deposit received: {amount} {currency} for user {user_id}"
        await self.send_message(chat_id, text)

    async def send_withdrawal_alert(self, chat_id: int, user_id: str, amount: float, currency: str) -> None:
        text = f"Withdrawal request: {amount} {currency} for user {user_id}"
        await self.send_message(chat_id, text)

    async def send_system_alert(self, chat_id: int, message: str) -> None:
        await self.send_message(chat_id, f"System Alert: {message}")

    async def send_user_message(self, user_id: str, text: str) -> None:
        async with self.get_db() as db:
            result = await db.execute(select(User).where(User.id == user_id))
            user = result.scalar_one_or_none()
            if not user or not user.telegram_id:
                logger.warning("Cannot send message to user %s: telegram_id not set", user_id)
                return
            await self.send_message(chat_id=user.telegram_id, text=text)


service = NoreplyBotService()
