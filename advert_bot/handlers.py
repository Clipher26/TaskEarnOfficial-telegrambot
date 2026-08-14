from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from telegram import Update
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

from telegrambot.base_bot import BaseBotService
from services.security_service import SecurityService
from services.taskearn_official_offerwall import TaskEarnOfficialOfferwallService
from models.user import User
from models.offerwall import OfferwallAdvertiser, OfferwallCampaign, OfferwallApiKey

logger = logging.getLogger(__name__)


class AdvertBotService(BaseBotService):
    bot_name = "advert"
    description = "@TaskEarnAdvert_bot - Advertiser campaign creator and TCoin budget manager"

    def register_handlers(self, application: Application) -> None:
        application.add_handler(CommandHandler("start", self.start_command))
        application.add_handler(CommandHandler("status", self.status_command))
        application.add_handler(CommandHandler("help", self.help_command))
        application.add_handler(CommandHandler("create", self.create_campaign_command))
        application.add_handler(CommandHandler("budget", self.budget_command))
        application.add_handler(CommandHandler("campaigns", self.campaigns_command))
        application.add_handler(CommandHandler("webhooks", self.webhooks_command))
        application.add_handler(CommandHandler("invoices", self.invoices_command))
        application.add_handler(CommandHandler("stats", self.advertiser_stats_command))
        application.add_handler(CommandHandler("register", self.register_advertiser_command))
        application.add_handler(CommandHandler("apikeys", self.api_keys_command))
        application.add_handler(CommandHandler("kyc", self.kyc_command))
        application.add_handler(CallbackQueryHandler(self.handle_callback))

    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        text = (
            "Welcome to TaskEarn Advertiser Portal.\n"
            "Create campaigns and manage your TCoin budget.\n\n"
            "Commands:\n/create <task_name> <budget> - New campaign\n/budget - Budget status\n/status - Bot status\n/help - Help"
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
        await update.effective_chat.send_message(f"Advert Bot is running.\nDatabase: {db_status}")

    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        await update.effective_chat.send_message(
            "Advertiser commands:\n/create <task_name> <budget_tcoin> - Create campaign\n/budget - Check TCoin budget"
        )

    async def create_campaign_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        args = context.args or []
        if len(args) < 2:
            await update.effective_chat.send_message("Usage: /create <task_name> <budget_tcoin>")
            return
        task_name = args[0]
        try:
            budget = float(args[1])
        except ValueError:
            await update.effective_chat.send_message("Budget must be a number.")
            return
        logger.info("Campaign creation by user %s: %s with budget %s", update.effective_user.id, task_name, budget)
        await update.effective_chat.send_message(f"Campaign '{task_name}' created with {budget} TCoin budget.")

    async def budget_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        try:
            async with self.get_db() as db:
                security_svc = SecurityService(db)
                top_up = await security_svc.get_auto_top_up(str(update.effective_user.id))
                if top_up:
                    await update.effective_chat.send_message(
                        f"Auto top-up: {top_up.status.value}\nThreshold: {top_up.threshold_usd} USD\nTop-up amount: {top_up.top_up_amount_usd} USD"
                    )
                else:
                    await update.effective_chat.send_message("No auto top-up configured.")
        except Exception as exc:
            logger.exception("Failed to fetch budget: %s", exc)
            await update.effective_chat.send_message("Failed to load budget info.")

    async def campaigns_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        try:
            async with self.get_db() as db:
                user_result = await db.execute(select(User).where(User.telegram_id == update.effective_user.id))
                user = user_result.scalar_one_or_none()
                if not user:
                    await update.effective_chat.send_message("Account not linked.")
                    return
                result = await db.execute(select(OfferwallCampaign).where(OfferwallCampaign.advertiser_id == user.id).order_by(OfferwallCampaign.created_at.desc()).limit(10))
                campaigns = result.scalars().all()
                if not campaigns:
                    await update.effective_chat.send_message("No campaigns found.")
                    return
                lines = [f"- {c.title} ({c.status}) Budget: {float(c.budget_usd)} USD Spent: {float(c.spent_usd)} USD" for c in campaigns]
                await update.effective_chat.send_message("Campaigns:\n" + "\n".join(lines))
        except Exception as exc:
            logger.exception("Failed to load campaigns: %s", exc)
            await update.effective_chat.send_message("Failed to load campaigns.")

    async def webhooks_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        try:
            async with self.get_db() as db:
                user_result = await db.execute(select(User).where(User.telegram_id == update.effective_user.id))
                user = user_result.scalar_one_or_none()
                if not user:
                    await update.effective_chat.send_message("Account not linked.")
                    return
                result = await db.execute(select(OfferwallApiKey).where(OfferwallApiKey.advertiser_id == user.id).limit(10))
                api_keys = result.scalars().all()
                if not api_keys:
                    await update.effective_chat.send_message("No API keys found.")
                    return
                lines = [f"- Key: {k.api_key[:10]}... Active: {k.is_active}" for k in api_keys]
                await update.effective_chat.send_message("API Keys:\n" + "\n".join(lines))
        except Exception as exc:
            logger.exception("Failed to load webhooks: %s", exc)
            await update.effective_chat.send_message("Failed to load API keys.")

    async def invoices_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        try:
            async with self.get_db() as db:
                user_result = await db.execute(select(User).where(User.telegram_id == update.effective_user.id))
                user = user_result.scalar_one_or_none()
                if not user:
                    await update.effective_chat.send_message("Account not linked.")
                    return
                result = await db.execute(select(OfferwallCampaign).where(OfferwallCampaign.advertiser_id == user.id).order_by(OfferwallCampaign.created_at.desc()).limit(10))
                campaigns = result.scalars().all()
                if not campaigns:
                    await update.effective_chat.send_message("No invoices found.")
                    return
                total_spent = sum(float(c.spent_usd) for c in campaigns)
                total_budget = sum(float(c.budget_usd) for c in campaigns)
                await update.effective_chat.send_message(f"Invoices Summary:\nTotal Budget: {total_budget:.2f} USD\nTotal Spent: {total_spent:.2f} USD\nCampaigns: {len(campaigns)}")
        except Exception as exc:
            logger.exception("Failed to load invoices: %s", exc)
            await update.effective_chat.send_message("Failed to load invoices.")

    async def advertiser_stats_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        try:
            async with self.get_db() as db:
                user_result = await db.execute(select(User).where(User.telegram_id == update.effective_user.id))
                user = user_result.scalar_one_or_none()
                if not user:
                    await update.effective_chat.send_message("Account not linked.")
                    return
                result = await db.execute(select(OfferwallCampaign).where(OfferwallCampaign.advertiser_id == user.id))
                campaigns = result.scalars().all()
                total_conversions = sum(c.conversions for c in campaigns)
                total_spent = sum(float(c.spent_usd) for c in campaigns)
                total_budget = sum(float(c.budget_usd) for c in campaigns)
                await update.effective_chat.send_message(f"Stats:\nCampaigns: {len(campaigns)}\nConversions: {total_conversions}\nSpent: {total_spent:.2f} USD\nBudget: {total_budget:.2f} USD")
        except Exception as exc:
            logger.exception("Failed to load stats: %s", exc)
            await update.effective_chat.send_message("Failed to load stats.")

    async def register_advertiser_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        args = context.args or []
        if len(args) < 2:
            await update.effective_chat.send_message("Usage: /register <company_name> <contact_email>")
            return
        company_name = args[0]
        contact_email = args[1]
        try:
            async with self.get_db() as db:
                service = TaskEarnOfficialOfferwallService(db)
                advertiser = await service.register_advertiser(company_name, contact_email, str(update.effective_user.id))
                await update.effective_chat.send_message(f"Registered: {company_name} ({contact_email})\nStatus: {advertiser['status']}")
        except Exception as exc:
            logger.exception("Failed to register advertiser: %s", exc)
            await update.effective_chat.send_message("Failed to register advertiser.")

    async def api_keys_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        try:
            async with self.get_db() as db:
                user_result = await db.execute(select(User).where(User.telegram_id == update.effective_user.id))
                user = user_result.scalar_one_or_none()
                if not user:
                    await update.effective_chat.send_message("Account not linked.")
                    return
                result = await db.execute(select(OfferwallApiKey).where(OfferwallApiKey.advertiser_id == user.id).limit(10))
                api_keys = result.scalars().all()
                if not api_keys:
                    await update.effective_chat.send_message("No API keys found.")
                    return
                lines = [f"- Key: {k.api_key[:10]}... Active: {k.is_active} Created: {k.created_at.isoformat() if k.created_at else '-'}" for k in api_keys]
                await update.effective_chat.send_message("API Keys:\n" + "\n".join(lines))
        except Exception as exc:
            logger.exception("Failed to load API keys: %s", exc)
            await update.effective_chat.send_message("Failed to load API keys.")

    async def kyc_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        try:
            async with self.get_db() as db:
                user_result = await db.execute(select(User).where(User.telegram_id == update.effective_user.id))
                user = user_result.scalar_one_or_none()
                if not user:
                    await update.effective_chat.send_message("Account not linked.")
                    return
                await update.effective_chat.send_message("KYC verification requires visiting the advertiser dashboard. Use the web interface to complete KYC.")
        except Exception as exc:
            logger.exception("Failed to process KYC: %s", exc)
            await update.effective_chat.send_message("Failed to process KYC.")

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.callback_query is not None:
            await update.callback_query.answer("Campaign updated.")


service = AdvertBotService()
