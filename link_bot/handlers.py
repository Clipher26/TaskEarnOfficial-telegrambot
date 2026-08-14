from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update
from telegram import Update
from telegram.ext import Application, CommandHandler, ContextTypes
from jose import jwt

from telegrambot.base_bot import BaseBotService
from core.config import settings
from models.user import User

logger = logging.getLogger(__name__)


class LinkBotService(BaseBotService):
    bot_name = "link"
    description = "LinkBot - Link your TaskEarn account to Telegram"

    def register_handlers(self, application: Application) -> None:
        application.add_handler(CommandHandler("start", self.start_command))

    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return

        user = update.effective_user
        args = context.args or []
        token = args[0] if args else None

        if not token:
            await update.effective_chat.send_message(
                "Welcome to TaskEarn Link Bot.\n"
                "Please sign up on the web app to get your linking code."
            )
            return

        try:
            payload = jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
            user_id = payload.get("sub")
            if not user_id:
                raise ValueError("Invalid token payload")
        except Exception as exc:
            logger.warning("Invalid link token from user %s: %s", user.id, exc)
            await update.effective_chat.send_message("Invalid or expired linking code.")
            return

        try:
            async with self.get_db() as db:
                await db.execute(
                    update(User).where(User.id == user_id).values(
                        telegram_id=user.id,
                        telegram_username=user.username or user.first_name,
                    )
                )
                await db.commit()
            await update.effective_chat.send_message(
                f"Welcome {user.first_name}!\n"
                "Your TaskEarn account has been linked to Telegram successfully."
            )
        except Exception as exc:
            logger.exception("Failed to link account: %s", exc)
            await update.effective_chat.send_message("Failed to link account. Please try again.")


service = LinkBotService()
