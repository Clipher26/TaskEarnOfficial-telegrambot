from __future__ import annotations

import logging
import os
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from telegram import Update
from telegram.ext import (
    Application,
    CommandHandler,
    CallbackQueryHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

from telegrambot.base_bot import BaseBotService
from services.security_service import SecurityService
from services.fintech_service import FintechService
from services.leaderboard_service import get_leaderboard, resolve_handles
from models.user import User
from models.wallet import (
    WalletWithdrawalRequest,
    WalletDepositRequest,
    TransactionStatus,
    UserWallet,
)
from models.admin import AdminUser, AdminRole, AuditAction
from models.gamification import UserGamification, VipTier
from models.signal import TradingSignal, SignalDirection, SignalStatus
from models.p2p import P2PEscrowOrder
from models.earnflip import EarnflipSubmission
from core.config import settings
import httpx

logger = logging.getLogger(__name__)

BACKEND_URL = os.getenv("BACKEND_URL", "http://localhost:8000")

DEPOSIT_ID, WITHDRAWAL_ID, REJECT_REASON, USER_ID, CURRENCY, AMOUNT, REASON, SIGNAL_SYMBOL, SIGNAL_DIRECTION, SIGNAL_ENTRY, SIGNAL_TP1, SIGNAL_TP2, SIGNAL_SL, SIGNAL_REASON, ADMIN_EMAIL, ADMIN_PASSWORD, ADMIN_ROLE, VIP_TIER, VIP_LEVEL, VIP_MULTIPLIER, VIP_FEE_RATE, EARNFLIP_ID, EARNFLIP_APPROVED, EARNFLIP_NOTE = range(24)


class AdminBotService(BaseBotService):
    bot_name = "admin"
    description = "@TaskEarnAdmin_bot - Full admin dashboard with user, deposit, withdrawal, signal, and VIP management"

    def register_handlers(self, application: Application) -> None:
        application.add_handler(CommandHandler("start", self.start_command))
        application.add_handler(CommandHandler("help", self.help_command))
        application.add_handler(CommandHandler("stats", self.stats_command))
        application.add_handler(CommandHandler("deposits", self.deposits_command))
        application.add_handler(CommandHandler("withdrawals", self.withdrawals_command))
        application.add_handler(CommandHandler("users", self.users_command))
        application.add_handler(CommandHandler("user", self.user_detail_command))
        application.add_handler(CommandHandler("block", self.block_user_command))
        application.add_handler(CommandHandler("unblock", self.unblock_user_command))
        application.add_handler(CommandHandler("balance", self.balance_command))
        application.add_handler(CommandHandler("unlock_withdrawal", self.unlock_withdrawal_command))
        application.add_handler(CommandHandler("audit", self.audit_command))
        application.add_handler(CommandHandler("commissions", self.commissions_command))
        application.add_handler(CommandHandler("admins", self.admins_command))
        application.add_handler(CommandHandler("create_admin", self.create_admin_command))
        application.add_handler(CommandHandler("rates", self.rates_command))
        application.add_handler(CommandHandler("signals", self.signals_command))
        application.add_handler(CommandHandler("create_signal", self.create_signal_command))
        application.add_handler(CommandHandler("trades", self.trades_command))
        application.add_handler(CommandHandler("vip", self.vip_command))
        application.add_handler(CommandHandler("earnflip", self.earnflip_command))
        application.add_handler(CallbackQueryHandler(self.handle_callback))

    async def _api_get(self, path: str, token: str) -> dict | list | None:
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.get(
                    f"{BACKEND_URL}{path}",
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=10.0,
                )
                if resp.status_code == 200:
                    return resp.json()
                return None
        except Exception as exc:
            logger.error("API GET %s failed: %s", path, exc)
            return None

    async def _api_post(self, path: str, payload: dict, token: str) -> dict | None:
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.post(
                    f"{BACKEND_URL}{path}",
                    json=payload,
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=10.0,
                )
                if resp.status_code in (200, 201):
                    return resp.json()
                return None
        except Exception as exc:
            logger.error("API POST %s failed: %s", path, exc)
            return None

    async def _api_patch(self, path: str, payload: dict, token: str) -> dict | None:
        try:
            async with httpx.AsyncClient() as client:
                resp = await client.patch(
                    f"{BACKEND_URL}{path}",
                    json=payload,
                    headers={"Authorization": f"Bearer {token}"},
                    timeout=10.0,
                )
                if resp.status_code == 200:
                    return resp.json()
                return None
        except Exception as exc:
            logger.error("API PATCH %s failed: %s", path, exc)
            return None

    async def _get_admin_token(self, update: Update) -> str | None:
        admin_id = getattr(update.effective_user, "id", None)
        if not admin_id:
            return None
        async with self.get_db() as db:
            result = await db.execute(select(AdminUser).where(AdminUser.email == f"telegram_{admin_id}@taskearn.local"))
            admin = result.scalar_one_or_none()
            if not admin:
                admin = AdminUser(
                    email=f"telegram_{admin_id}@taskearn.local",
                    hashed_password="telegram_bot",
                    role=AdminRole.SUPER_ADMIN,
                )
                db.add(admin)
                await db.commit()
                await db.refresh(admin)
            from jose import jwt
            from datetime import datetime, timedelta
            token = jwt.encode(
                {
                    "sub": str(admin.id),
                    "role": "ADMIN",
                    "exp": datetime.utcnow() + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
                },
                settings.JWT_SECRET_KEY,
                algorithm=settings.JWT_ALGORITHM,
            )
            return token

    async def start_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        text = (
            "TaskEarn Admin Bot\n"
            "Full admin dashboard in Telegram\n\n"
            "Commands:\n"
            "/stats - Dashboard stats\n"
            "/deposits - Pending deposits\n"
            "/withdrawals - Pending withdrawals\n"
            "/users - List users\n"
            "/user <id> - User details\n"
            "/block <id> - Block user\n"
            "/unblock <id> - Unblock user\n"
            "/balance <user_id> <currency> <amount> <reason> - Adjust balance\n"
            "/unlock_withdrawal <user_id> - Unlock withdrawal method\n"
            "/audit - Audit logs\n"
            "/commissions - Referral commissions\n"
            "/admins - List admins\n"
            "/create_admin <email> <password> <role>\n"
            "/rates - View/update rates\n"
            "/signals - List signals\n"
            "/create_signal - Create signal\n"
            "/trades - Trade metrics\n"
            "/vip - VIP users\n"
            "/earnflip - Verify earnflip\n"
            "/help - This menu"
        )
        await update.effective_chat.send_message(text)

    async def help_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        await self.start_command(update, context)

    async def stats_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        token = await self._get_admin_token(update)
        if not token:
            await update.effective_chat.send_message("Admin access required.")
            return
        data = await self._api_get("/admin/dashboard/stats", token)
        if not data:
            await update.effective_chat.send_message("Failed to fetch stats.")
            return
        lines = [
            f"Users: {data.get('total_users', 0)} (active: {data.get('active_users', 0)})",
            f"Pending deposits: {data.get('pending_deposits_count', 0)}",
            f"Pending withdrawals: {data.get('pending_withdrawals_count', 0)}",
            f"Volume USDT: {data.get('total_usdt_volume', 0):.2f}",
            f"Volume NGN: {data.get('total_ngn_volume', 0):.2f}",
            f"Volume TCoin: {data.get('total_tcoin_volume', 0):.2f}",
            f"Pending disputes: {data.get('pending_disputes', 0)}",
            f"Fees earned: {data.get('total_fees_earned', 0):.2f} USDT",
        ]
        await update.effective_chat.send_message("\n".join(lines))

    async def deposits_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        token = await self._get_admin_token(update)
        if not token:
            await update.effective_chat.send_message("Admin access required.")
            return
        data = await self._api_get("/admin/deposits/pending", token)
        if not data or len(data) == 0:
            await update.effective_chat.send_message("No pending deposits.")
            return
        lines = []
        for d in data[:10]:
            lines.append(f"ID: {d['deposit_id']}\nUser: {d['user_email']}\nAmount: {d['amount_ngn']} {d['currency']}\nBank: {d['bank_name']} | {d['account_number']}\nProof: {d['proof_url']}")
        await update.effective_chat.send_message("\n---\n".join(lines))

    async def withdrawals_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        token = await self._get_admin_token(update)
        if not token:
            await update.effective_chat.send_message("Admin access required.")
            return
        data = await self._api_get("/admin/withdrawals/pending", token)
        if not data or len(data) == 0:
            await update.effective_chat.send_message("No pending withdrawals.")
            return
        lines = []
        for w in data[:10]:
            lines.append(f"ID: {w['withdrawal_id']}\nUser: {w['user_email']}\nAmount: {w['amount']} {w['currency']}\nMethod: {w['method']}\nAddress: {w['destination_address']}\nFlags: {', '.join(w.get('risk_flags', []))}")
        await update.effective_chat.send_message("\n---\n".join(lines))

    async def users_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        token = await self._get_admin_token(update)
        if not token:
            await update.effective_chat.send_message("Admin access required.")
            return
        search = " ".join(context.args) if context.args else ""
        data = await self._api_get(f"/admin/users?search={search}&limit=20", token)
        if not data or len(data) == 0:
            await update.effective_chat.send_message("No users found.")
            return
        lines = []
        for u in data[:20]:
            lines.append(f"ID: {u['user_id']}\nEmail: {u['email']}\nStatus: {u['status']}\nBalances: USDT={u['usdt_balance']:.2f}, TCoin={u['tcoin_balance']:.2f}, NGN={u['ngn_balance']:.2f}")
        await update.effective_chat.send_message("\n---\n".join(lines))

    async def user_detail_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        if not context.args:
            await update.effective_chat.send_message("Usage: /user <user_id>")
            return
        token = await self._get_admin_token(update)
        if not token:
            await update.effective_chat.send_message("Admin access required.")
            return
        data = await self._api_get(f"/admin/users/{context.args[0]}", token)
        if not data:
            await update.effective_chat.send_message("User not found.")
            return
        lines = [
            f"ID: {data['user_id']}",
            f"Email: {data['email']}",
            f"Telegram: {data.get('telegram_username', 'N/A')}",
            f"Role: {data['role']}",
            f"Status: {data['status']}",
            f"2FA: {data['is_2fa_enabled']}",
            f"USDT: {data['usdt_balance']:.2f}",
            f"TCoin: {data['tcoin_balance']:.2f}",
            f"NGN: {data['ngn_balance']:.2f}",
        ]
        await update.effective_chat.send_message("\n".join(lines))

    async def block_user_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        if not context.args:
            await update.effective_chat.send_message("Usage: /block <user_id>")
            return
        token = await self._get_admin_token(update)
        if not token:
            await update.effective_chat.send_message("Admin access required.")
            return
        result = await self._api_patch("/admin/users/status", {"user_id": context.args[0], "status": "BANNED"}, token)
        if result:
            await update.effective_chat.send_message(f"User {context.args[0]} blocked.")
        else:
            await update.effective_chat.send_message("Failed to block user.")

    async def unblock_user_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        if not context.args:
            await update.effective_chat.send_message("Usage: /unblock <user_id>")
            return
        token = await self._get_admin_token(update)
        if not token:
            await update.effective_chat.send_message("Admin access required.")
            return
        result = await self._api_patch("/admin/users/status", {"user_id": context.args[0], "status": "ACTIVE"}, token)
        if result:
            await update.effective_chat.send_message(f"User {context.args[0]} unblocked.")
        else:
            await update.effective_chat.send_message("Failed to unblock user.")

    async def balance_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        if len(context.args) < 4:
            await update.effective_chat.send_message("Usage: /balance <user_id> <currency> <amount> <reason>")
            return
        user_id = context.args[0]
        currency = context.args[1].upper()
        try:
            amount = float(context.args[2])
        except ValueError:
            await update.effective_chat.send_message("Amount must be a number.")
            return
        reason = " ".join(context.args[3:])
        token = await self._get_admin_token(update)
        if not token:
            await update.effective_chat.send_message("Admin access required.")
            return
        result = await self._api_post(
            "/admin/users/adjust-balance",
            {"user_id": user_id, "currency": currency, "amount": amount, "reason": reason},
            token,
        )
        if result:
            await update.effective_chat.send_message(f"Balance adjusted for user {user_id}: {amount} {currency}")
        else:
            await update.effective_chat.send_message("Failed to adjust balance.")

    async def unlock_withdrawal_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        if not context.args:
            await update.effective_chat.send_message("Usage: /unlock_withdrawal <user_id>")
            return
        token = await self._get_admin_token(update)
        if not token:
            await update.effective_chat.send_message("Admin access required.")
            return
        result = await self._api_patch(f"/admin/users/{context.args[0]}/withdrawal-method/unlock", {}, token)
        if result:
            await update.effective_chat.send_message(f"Withdrawal method unlocked for user {context.args[0]}.")
        else:
            await update.effective_chat.send_message("Failed to unlock withdrawal method.")

    async def audit_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        token = await self._get_admin_token(update)
        if not token:
            await update.effective_chat.send_message("Admin access required.")
            return
        data = await self._api_get("/admin/audit-logs?limit=20", token)
        if not data or len(data) == 0:
            await update.effective_chat.send_message("No audit logs found.")
            return
        lines = []
        for log in data[:20]:
            lines.append(f"[{log['created_at']}] {log['admin_email']} | {log['action']} | {log.get('details', '')}")
        await update.effective_chat.send_message("\n".join(lines))

    async def commissions_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        token = await self._get_admin_token(update)
        if not token:
            await update.effective_chat.send_message("Admin access required.")
            return
        data = await self._api_get("/admin/referral/commissions?limit=20", token)
        if not data or len(data) == 0:
            await update.effective_chat.send_message("No referral commissions found.")
            return
        lines = []
        for c in data[:20]:
            lines.append(f"User: {c['user_email']} | Referrer: {c['referrer_email']} | Amount: {c['amount_usdt']:.2f} USDT | {c['fee_type']}")
        await update.effective_chat.send_message("\n".join(lines))

    async def admins_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        token = await self._get_admin_token(update)
        if not token:
            await update.effective_chat.send_message("Admin access required.")
            return
        data = await self._api_get("/admin/admins", token)
        if not data or len(data) == 0:
            await update.effective_chat.send_message("No admins found.")
            return
        lines = []
        for a in data:
            lines.append(f"ID: {a['id']} | Email: {a['email']} | Role: {a['role']} | Active: {a['is_active']}")
        await update.effective_chat.send_message("\n".join(lines))

    async def create_admin_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        if len(context.args) < 3:
            await update.effective_chat.send_message("Usage: /create_admin <email> <password> <role>")
            return
        token = await self._get_admin_token(update)
        if not token:
            await update.effective_chat.send_message("Admin access required.")
            return
        email = context.args[0]
        password = context.args[1]
        role = context.args[2].upper()
        if role not in ("SUPER_ADMIN", "FINANCE_MANAGER", "MODERATOR"):
            await update.effective_chat.send_message("Role must be SUPER_ADMIN, FINANCE_MANAGER, or MODERATOR")
            return
        result = await self._api_post("/admin/admins", {"email": email, "password": password, "role": role}, token)
        if result:
            await update.effective_chat.send_message(f"Admin {email} created with role {role}.")
        else:
            await update.effective_chat.send_message("Failed to create admin.")

    async def rates_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        token = await self._get_admin_token(update)
        if not token:
            await update.effective_chat.send_message("Admin access required.")
            return
        data = await self._api_get("/admin/rates", token)
        if not data:
            await update.effective_chat.send_message("Failed to fetch rates.")
            return
        lines = [
            f"TCOIN/USDT: {data.get('tcoin_to_usdt_rate', 'N/A')}",
            f"Trade fee rate: {data.get('fee_rate_trade', 'N/A')}",
            f"EarnPoly fee rate: {data.get('fee_rate_earnpoly', 'N/A')}",
        ]
        await update.effective_chat.send_message("\n".join(lines))

    async def signals_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        token = await self._get_admin_token(update)
        if not token:
            await update.effective_chat.send_message("Admin access required.")
            return
        data = await self._api_get("/admin/signals?limit=20", token)
        if not data or len(data) == 0:
            await update.effective_chat.send_message("No signals found.")
            return
        lines = []
        for s in data[:20]:
            lines.append(f"ID: {s['id']} | {s['symbol']} | {s['direction']} | Entry: {s['entry_price']} | Status: {s['status']}")
        await update.effective_chat.send_message("\n".join(lines))

    async def create_signal_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        if len(context.args) < 4:
            await update.effective_chat.send_message("Usage: /create_signal <symbol> <direction> <entry_price> [tp1] [tp2] [stop_loss] [reason]")
            return
        token = await self._get_admin_token(update)
        if not token:
            await update.effective_chat.send_message("Admin access required.")
            return
        symbol = context.args[0].upper()
        direction = context.args[1].upper()
        try:
            entry_price = float(context.args[2])
            tp1 = float(context.args[3]) if len(context.args) > 3 else None
            tp2 = float(context.args[4]) if len(context.args) > 4 else None
            stop_loss = float(context.args[5]) if len(context.args) > 5 else None
        except ValueError:
            await update.effective_chat.send_message("Prices must be numbers.")
            return
        reason = context.args[6] if len(context.args) > 6 else ""
        payload = {
            "symbol": symbol,
            "direction": direction,
            "entry_price": entry_price,
            "tp1": tp1,
            "tp2": tp2,
            "stop_loss": stop_loss,
            "indicator_reason": reason,
        }
        result = await self._api_post("/admin/signals", payload, token)
        if result:
            await update.effective_chat.send_message(f"Signal created: {symbol} {direction} @ {entry_price}")
        else:
            await update.effective_chat.send_message("Failed to create signal.")

    async def trades_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        token = await self._get_admin_token(update)
        if not token:
            await update.effective_chat.send_message("Admin access required.")
            return
        data = await self._api_get("/admin/trades/metrics", token)
        if not data:
            await update.effective_chat.send_message("Failed to fetch trade metrics.")
            return
        lines = [
            f"Total trades: {data.get('total_trades', 0)}",
            f"Open trades: {data.get('open_trades', 0)}",
            f"Closed trades: {data.get('closed_trades', 0)}",
            f"Total volume: {data.get('total_volume_usdt', 0):.2f} USDT",
            f"Active bots: {data.get('active_bots', 0)}",
        ]
        await update.effective_chat.send_message("\n".join(lines))

    async def vip_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        token = await self._get_admin_token(update)
        if not token:
            await update.effective_chat.send_message("Admin access required.")
            return
        data = await self._api_get("/admin/vip/users?limit=20", token)
        if not data or len(data) == 0:
            await update.effective_chat.send_message("No VIP users found.")
            return
        lines = []
        for v in data[:20]:
            lines.append(f"ID: {v['user_id']} | Email: {v['email']} | Tier: {v['vip_tier']} | Level: {v['vip_level']} | Multiplier: {v['task_multiplier']}")
        await update.effective_chat.send_message("\n".join(lines))

    async def earnflip_command(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.effective_chat is None:
            return
        if len(context.args) < 2:
            await update.effective_chat.send_message("Usage: /earnflip <submission_id> <approve|reject> [note]")
            return
        token = await self._get_admin_token(update)
        if not token:
            await update.effective_chat.send_message("Admin access required.")
            return
        submission_id = context.args[0]
        approved = context.args[1].lower() == "approve"
        note = " ".join(context.args[2:]) if len(context.args) > 2 else ""
        result = await self._api_post(
            "/admin/earnflip/verify",
            {"submission_id": submission_id, "approved": approved, "note": note},
            token,
        )
        if result:
            status = "approved" if approved else "rejected"
            await update.effective_chat.send_message(f"Earnflip submission {submission_id} {status}.")
        else:
            await update.effective_chat.send_message("Failed to verify earnflip submission.")

    async def handle_callback(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        if update.callback_query is not None:
            await update.callback_query.answer("Action confirmed.")


service = AdminBotService()
