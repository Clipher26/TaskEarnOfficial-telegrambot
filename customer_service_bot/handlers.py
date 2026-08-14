from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from telegram import Update
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

from telegrambot.base_bot import BaseBotService
from services.task_service import TaskService
from services.notification_service import NotificationService
from models.notification import NotificationType, NotificationPriority
from models.user import User
from models.task_optimization import TaskDispute

logger = logging.getLogger(__name__)


class CustomerServiceBotService(BaseBotService):
    bot_name = "customer_service"
    description = "@TaskEarnCustomerService_bot - Support ticketing and automated FAQ responses"

    def register_handlers(self, application: Application) -> None:
        application.add_handler(CommandHandler("start", self.start_command))
        application.add_handler(CommandHandler("status", self.status_command))
        application.add_handler(CommandHandler("help", self.help_command))
        application.add_handler(CommandHandler("ticket", self.create_ticket_command))
        application.add_handler(CommandHandler("faq", self.faq_command))
        application.add_handler(CommandHandler("disputes", self.disputes_command))
        application.add_handler(CommandHandler("dispute", self.dispute_command))
        application.add_handler(CallbackQueryHandler(self.handle_callback))

    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        text = (
            "Welcome to TaskEarn Customer Support.\n"
            "How can we help you today?\n\n"
            "Commands:\n/ticket <issue> - Create support ticket\n/faq - Browse FAQ\n/status - Bot status\n/help - Help"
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
        await update.effective_chat.send_message(f"Customer Service Bot is running.\nDatabase: {db_status}")

    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        await update.effective_chat.send_message(
            "Support commands:\n/ticket <issue> - Create support ticket\n/faq - Browse FAQ"
        )

    async def create_ticket_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        issue = " ".join(context.args) if context.args else "General inquiry"
        try:
            async with self.get_db() as db:
                notification_svc = NotificationService(db)
                await notification_svc.send_notification(
                    user_id=update.effective_user.id,
                    notification_type=NotificationType.SYSTEM,
                    title="Support Ticket Created",
                    message=issue,
                    priority=NotificationPriority.HIGH,
                )
            await update.effective_chat.send_message(f"Ticket created: {issue}\nSupport team will respond shortly.")
        except Exception as exc:
            logger.exception("Failed to create ticket: %s", exc)
            await update.effective_chat.send_message("Failed to create ticket. Please try again later.")

    async def faq_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        faqs = [
            "Q: How do I deposit? A: Go to Wallet > Deposit in the app.",
            "Q: How do I withdraw? A: Go to Wallet > Withdrawal and follow instructions.",
            "Q: What is TCoin? A: TCoin is the platform currency used for tasks.",
            "Q: How do I create a task? A: Use /create in the Advertiser Portal.",
            "Q: How do I dispute a task? A: Go to the task details and click Dispute.",
        ]
        await update.effective_chat.send_message("\n\n".join(faqs))

    async def disputes_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        try:
            async with self.get_db() as db:
                user_result = await db.execute(select(User).where(User.telegram_id == update.effective_user.id))
                user = user_result.scalar_one_or_none()
                if not user:
                    await update.effective_chat.send_message("Account not linked.")
                    return
                result = await db.execute(select(TaskDispute).where(TaskDispute.user_id == user.id).order_by(TaskDispute.created_at.desc()).limit(10))
                disputes = result.scalars().all()
                if not disputes:
                    await update.effective_chat.send_message("No disputes found.")
                    return
                lines = [f"- {d.id}: {d.status} Reason: {d.reason[:50]}..." for d in disputes]
                await update.effective_chat.send_message("Disputes:\n" + "\n".join(lines))
        except Exception as exc:
            logger.exception("Failed to load disputes: %s", exc)
            await update.effective_chat.send_message("Failed to load disputes.")

    async def dispute_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        args = context.args or []
        if len(args) < 2:
            await update.effective_chat.send_message("Usage: /dispute <offer_id> <reason>")
            return
        offer_id = args[0]
        reason = " ".join(args[1:])
        try:
            async with self.get_db() as db:
                user_result = await db.execute(select(User).where(User.telegram_id == update.effective_user.id))
                user = user_result.scalar_one_or_none()
                if not user:
                    await update.effective_chat.send_message("Account not linked.")
                    return
                task_svc = TaskService(db)
                from schemas.task_optimization import TaskDisputeCreate
                payload = TaskDisputeCreate(offer_id=offer_id, reason=reason, evidence_urls=[])
                dispute = await task_svc.create_dispute(user.id, payload)
                await update.effective_chat.send_message(f"Dispute created: {dispute.id}\nReason: {reason}")
        except Exception as exc:
            logger.exception("Failed to create dispute: %s", exc)
            await update.effective_chat.send_message("Failed to create dispute.")

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.callback_query is not None:
            await update.callback_query.answer("Processing...")


service = CustomerServiceBotService()
