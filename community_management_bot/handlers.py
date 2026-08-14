from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from telegram import Update
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

from telegrambot.base_bot import BaseBotService
from services.leaderboard_service import get_leaderboard, resolve_handles
from services.task_service import TaskService
from models.user import User
from models.tournament import MiniTournament

logger = logging.getLogger(__name__)


class CommunityManagementBotService(BaseBotService):
    bot_name = "community_management"
    description = "@TaskEarnCommenityManagement_bot - Group engagement tracking, quiz events, and leaderboard"

    def register_handlers(self, application: Application) -> None:
        application.add_handler(CommandHandler("start", self.start_command))
        application.add_handler(CommandHandler("status", self.status_command))
        application.add_handler(CommandHandler("help", self.help_command))
        application.add_handler(CommandHandler("quiz", self.quiz_command))
        application.add_handler(CommandHandler("leaderboard", self.leaderboard_command))
        application.add_handler(CommandHandler("tournaments", self.tournaments_command))
        application.add_handler(CallbackQueryHandler(self.handle_callback))

    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        text = (
            "Welcome to TaskEarn Community Management.\n"
            "Track engagement, join quizzes, and view leaderboards.\n\n"
            "Commands:\n/quiz - Join quiz event\n/leaderboard - View rankings\n/status - Bot status\n/help - Help"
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
        await update.effective_chat.send_message(f"Community Management Bot is running.\nDatabase: {db_status}")

    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        await update.effective_chat.send_message(
            "Community commands:\n/quiz - Join quiz event\n/leaderboard - View rankings"
        )

    async def quiz_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        await update.effective_chat.send_message("Active quiz: What is the platform currency? (A) USDT (B) TCoin")

    async def leaderboard_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        try:
            async with self.get_db() as db:
                entries = await get_leaderboard("global", limit=10)
                entries = await resolve_handles(entries, db)
                if not entries:
                    await update.effective_chat.send_message("Leaderboard is empty.")
                    return
                lines = [f"{i+1}. @{e.get('handle') or 'Unknown'} - {e['score']:.0f}" for i, e in enumerate(entries)]
                await update.effective_chat.send_message("Leaderboard:\n" + "\n".join(lines))
        except Exception as exc:
            logger.exception("Failed to load leaderboard: %s", exc)
            await update.effective_chat.send_message("Failed to load leaderboard.")

    async def tournaments_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        try:
            async with self.get_db() as db:
                result = await db.execute(select(MiniTournament).where(MiniTournament.status.in_(["ACTIVE", "UPCOMING"])).order_by(MiniTournament.created_at.desc()).limit(10))
                tournaments = result.scalars().all()
                if not tournaments:
                    await update.effective_chat.send_message("No active tournaments.")
                    return
                lines = [f"- {t.title} ({t.status}) Entry: {float(t.entry_fee_tcoin)} TCoin Prize: {float(t.prize_pool_tcoin)} TCoin Players: {t.current_players}/{t.max_players}" for t in tournaments]
                await update.effective_chat.send_message("Tournaments:\n" + "\n".join(lines))
        except Exception as exc:
            logger.exception("Failed to load tournaments: %s", exc)
            await update.effective_chat.send_message("Failed to load tournaments.")

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.callback_query is not None:
            await update.callback_query.answer("Event updated.")


service = CommunityManagementBotService()
