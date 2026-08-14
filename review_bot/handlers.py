from __future__ import annotations

import logging
from typing import Optional
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from telegram import Update
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

from telegrambot.base_bot import BaseBotService
from services.security_service import SecurityService
from models.user import User
from models.security import ProofValidation

logger = logging.getLogger(__name__)


class ReviewBotService(BaseBotService):
    bot_name = "review"
    description = "@TaskEarnReview_bot - Peer-to-peer proof review and rating interface"

    def register_handlers(self, application: Application) -> None:
        application.add_handler(CommandHandler("start", self.start_command))
        application.add_handler(CommandHandler("status", self.status_command))
        application.add_handler(CommandHandler("help", self.help_command))
        application.add_handler(CommandHandler("review", self.review_command))
        application.add_handler(CommandHandler("proofs", self.proofs_command))
        application.add_handler(CommandHandler("rate", self.rate_command))
        application.add_handler(CallbackQueryHandler(self.handle_callback))

    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        text = (
            "Welcome to TaskEarn Review Portal.\n"
            "Review proofs and rate peers.\n\n"
            "Commands:\n/review <proof_id> - Review proof\n/rate <user_id> <stars> - Rate user\n/status - Bot status\n/help - Help"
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
        await update.effective_chat.send_message(f"Review Bot is running.\nDatabase: {db_status}")

    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        await update.effective_chat.send_message(
            "Review commands:\n/review <proof_id> - Review proof\n/rate <user_id> <stars> - Rate user"
        )

    async def review_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        proof_id = context.args[0] if context.args else None
        if not proof_id:
            await update.effective_chat.send_message("Usage: /review <proof_id>")
            return
        try:
            async with self.get_db() as db:
                result = await db.execute(select(ProofValidation).where(ProofValidation.id == UUID(proof_id)))
                validation = result.scalar_one_or_none()
                if validation:
                    await update.effective_chat.send_message(
                        f"Proof {proof_id}:\nStatus: {validation.ai_status.value}\nRisk score: {validation.ai_risk_score}\nFeedback: {validation.ai_feedback}"
                    )
                else:
                    await update.effective_chat.send_message(f"No validation found for proof {proof_id}.")
        except Exception as exc:
            logger.exception("Failed to load proof: %s", exc)
            await update.effective_chat.send_message("Failed to load proof.")

    async def proofs_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        try:
            async with self.get_db() as db:
                result = await db.execute(select(ProofValidation).order_by(ProofValidation.created_at.desc()).limit(10))
                validations = result.scalars().all()
                if not validations:
                    await update.effective_chat.send_message("No proofs found.")
                    return
                lines = [f"- {v.id}: {v.ai_status.value} Score: {v.ai_risk_score}" for v in validations]
                await update.effective_chat.send_message("Proofs:\n" + "\n".join(lines))
        except Exception as exc:
            logger.exception("Failed to load proofs: %s", exc)
            await update.effective_chat.send_message("Failed to load proofs.")

    async def rate_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        args = context.args or []
        if len(args) < 2:
            await update.effective_chat.send_message("Usage: /rate <user_id> <stars>")
            return
        try:
            stars = int(args[1])
            if not 1 <= stars <= 5:
                raise ValueError
        except ValueError:
            await update.effective_chat.send_message("Stars must be 1-5.")
            return
        logger.info("Rating by user %s for user %s: %s stars", update.effective_user.id, args[0], stars)
        await update.effective_chat.send_message(f"Rating {stars} stars recorded for user {args[0]}.")

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.callback_query is not None:
            await update.callback_query.answer("Review submitted.")


service = ReviewBotService()
