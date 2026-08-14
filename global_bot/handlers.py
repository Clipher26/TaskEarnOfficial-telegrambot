from __future__ import annotations

import logging
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from telegram import Update
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ContextTypes

from telegrambot.base_bot import BaseBotService
from services.task_service import TaskService
from services.taskearn_official_offerwall import TaskEarnOfficialOfferwallService
from models.user import User
from models.signal import TradingSignal
from models.p2p import P2PEscrowOrder
from models.tournament import MiniTournament
from models.wallet import UserWallet
from models.offerwall import OfferwallOffer

logger = logging.getLogger(__name__)


class GlobalBotService(BaseBotService):
    bot_name = "global"
    description = "@TaskEarnGlobal_bot - Main community portal and task offerwall quick-links"

    def register_handlers(self, application: Application) -> None:
        application.add_handler(CommandHandler("start", self.start_command))
        application.add_handler(CommandHandler("status", self.status_command))
        application.add_handler(CommandHandler("help", self.help_command))
        application.add_handler(CommandHandler("tasks", self.tasks_command))
        application.add_handler(CommandHandler("offerwall", self.offerwall_command))
        application.add_handler(CommandHandler("wallet", self.wallet_command))
        application.add_handler(CommandHandler("signals", self.signals_command))
        application.add_handler(CommandHandler("trades", self.trades_command))
        application.add_handler(CommandHandler("quests", self.quests_command))
        application.add_handler(CommandHandler("tournaments", self.tournaments_command))
        application.add_handler(CommandHandler("p2p", self.p2p_command))
        application.add_handler(CommandHandler("offers", self.offers_command))
        application.add_handler(CommandHandler("publicoffers", self.public_offers_command))
        application.add_handler(CommandHandler("completeoffer", self.complete_offer_command))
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
            "Welcome to TaskEarn Global.\n"
            "Your main community portal.\n\n"
            "Commands:\n/tasks - View available tasks\n/offerwall - Open offerwall\n/status - Bot status\n/help - Help"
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
        await update.effective_chat.send_message(f"Global Bot is running.\nDatabase: {db_status}")

    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        await update.effective_chat.send_message(
            "Community commands:\n/tasks - View available tasks\n/offerwall - Open offerwall"
        )

    async def tasks_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        try:
            async with self.get_db() as db:
                from models.task_optimization import OfferwallOffer
                result = await db.execute(select(OfferwallOffer).limit(5))
                offers = result.scalars().all()
                if not offers:
                    await update.effective_chat.send_message("No active tasks available.")
                    return
                lines = [f"- {o.title} (payout: {o.payout_usd} USD)" for o in offers]
                await update.effective_chat.send_message("Available tasks:\n" + "\n".join(lines))
        except Exception as exc:
            logger.exception("Failed to fetch tasks: %s", exc)
            await update.effective_chat.send_message("Failed to load tasks.")

    async def trades_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        try:
            async with self.get_db() as db:
                user_result = await db.execute(select(User).where(User.telegram_id == update.effective_user.id))
                user = user_result.scalar_one_or_none()
                if not user:
                    await update.effective_chat.send_message("Account not linked.")
                    return
                result = await db.execute(select(P2PEscrowOrder).where(P2PEscrowOrder.seller_id == user.id).order_by(P2PEscrowOrder.created_at.desc()).limit(10))
                trades = result.scalars().all()
                if not trades:
                    await update.effective_chat.send_message("No trades found.")
                    return
                lines = [f"Order {t.id}: {t.status} {t.amount_crypto} {t.fiat_currency} {t.amount_fiat}" for t in trades]
                await update.effective_chat.send_message("Trades:\n" + "\n".join(lines))
        except Exception as exc:
            logger.exception("Failed to load trades: %s", exc)
            await update.effective_chat.send_message("Failed to load trades.")

    async def quests_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        try:
            async with self.get_db() as db:
                result = await db.execute(select(OfferwallOffer).limit(10))
                offers = result.scalars().all()
                if not offers:
                    await update.effective_chat.send_message("No quests available.")
                    return
                lines = [f"- {o.title} (payout: {float(o.payout_usd)} USD)" for o in offers]
                await update.effective_chat.send_message("Quests:\n" + "\n".join(lines))
        except Exception as exc:
            logger.exception("Failed to load quests: %s", exc)
            await update.effective_chat.send_message("Failed to load quests.")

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
                lines = [f"- {t.title} ({t.status}) Entry: {float(t.entry_fee_tcoin)} TCoin Prize: {float(t.prize_pool_tcoin)} TCoin" for t in tournaments]
                await update.effective_chat.send_message("Tournaments:\n" + "\n".join(lines))
        except Exception as exc:
            logger.exception("Failed to load tournaments: %s", exc)
            await update.effective_chat.send_message("Failed to load tournaments.")

    async def p2p_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        try:
            async with self.get_db() as db:
                user_result = await db.execute(select(User).where(User.telegram_id == update.effective_user.id))
                user = user_result.scalar_one_or_none()
                if not user:
                    await update.effective_chat.send_message("Account not linked.")
                    return
                result = await db.execute(select(P2PEscrowOrder).where(P2PEscrowOrder.seller_id == user.id).order_by(P2PEscrowOrder.created_at.desc()).limit(10))
                orders = result.scalars().all()
                if not orders:
                    await update.effective_chat.send_message("No P2P orders found.")
                    return
                lines = [f"Order {o.id}: {o.status} {o.amount_crypto} {o.fiat_currency} {o.amount_fiat}" for o in orders]
                await update.effective_chat.send_message("P2P Orders:\n" + "\n".join(lines))
        except Exception as exc:
            logger.exception("Failed to load p2p orders: %s", exc)
            await update.effective_chat.send_message("Failed to load P2P orders.")

    async def offers_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        await self.public_offers_command(update, context)

    async def public_offers_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        try:
            async with self.get_db() as db:
                service = TaskEarnOfficialOfferwallService(db)
                offers = await service.get_official_offers(country="ALL")
                if not offers:
                    await update.effective_chat.send_message("No public offers available.")
                    return
                lines = [f"- {o['title']} ({o['category']}) Payout: {o['payout_usd']} USD TCoin: {o['tcoin_reward']}" for o in offers[:20]]
                await update.effective_chat.send_message("Public Offers:\n" + "\n".join(lines))
        except Exception as exc:
            logger.exception("Failed to load public offers: %s", exc)
            await update.effective_chat.send_message("Failed to load public offers.")

    async def complete_offer_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None or update.effective_user is None:
            return
        offer_id = context.args[0] if context.args else None
        if not offer_id:
            await update.effective_chat.send_message("Usage: /completeoffer <offer_id>")
            return
        try:
            async with self.get_db() as db:
                user_result = await db.execute(select(User).where(User.telegram_id == update.effective_user.id))
                user = user_result.scalar_one_or_none()
                if not user:
                    await update.effective_chat.send_message("Account not linked.")
                    return
                service = TaskEarnOfficialOfferwallService(db)
                from schemas.offerwall import ConversionCreateRequest
                payload = ConversionCreateRequest(offer_id=offer_id, ip_address="", user_agent="", user_id=str(user.id))
                conversion = await service.complete_offer(user.id, payload)
                await update.effective_chat.send_message(f"Offer completed! Payout: {conversion.payout_usd} USD TCoin: {conversion.tcoin_awarded}")
        except Exception as exc:
            logger.exception("Failed to complete offer: %s", exc)
            await update.effective_chat.send_message("Failed to complete offer.")

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.callback_query is not None:
            await update.callback_query.answer("Loading...")


service = GlobalBotService()
