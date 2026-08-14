from __future__ import annotations

import logging
from typing import Dict, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from telegram import Update
from telegram.ext import Application

from telegrambot.config import telegram_settings
from telegrambot.base_bot import get_bot_service
from core.database import get_db
from models.user import User

logger = logging.getLogger(__name__)

router = APIRouter()

_bot_registry: Dict[str, Application] = {}


def register_bot(bot_name: str, application: Application) -> None:
    _bot_registry[bot_name] = application


def get_bot_application(bot_name: str) -> Optional[Application]:
    return _bot_registry.get(bot_name)


def _verify_secret_token(bot_name: str, secret_token: Optional[str]) -> bool:
    expected = telegram_settings.get_secret_token(bot_name)
    if not expected:
        return True
    if not secret_token:
        return False
    return secret_token == expected


@router.post("/api/v1/telegram/webhook/{bot_name}")
async def telegram_webhook(bot_name: str, request: Request) -> dict:
    secret_token = request.headers.get("X-Telegram-Bot-Api-Secret-Token")

    if not _verify_secret_token(bot_name, secret_token):
        logger.warning("Unauthorized webhook attempt for bot: %s", bot_name)
        raise HTTPException(status_code=403, detail="Invalid secret token")

    application = get_bot_application(bot_name)
    if application is None:
        logger.error("No bot registered for name: %s", bot_name)
        raise HTTPException(status_code=404, detail="Bot not registered")

    try:
        body = await request.json()
        update = Update.de_json(body, application.bot)
        await application.process_update(update)
        return {"ok": True}
    except Exception as exc:  # noqa: BLE001
        logger.exception("Failed to process update for bot %s: %s", bot_name, exc)
        raise HTTPException(status_code=500, detail="Internal server error") from exc


@router.get("/api/v1/telegram/webhook/{bot_name}")
async def telegram_webhook_get(bot_name: str) -> dict:
    return {"bot": bot_name, "status": "active"}


@router.post("/api/v1/telegram/notify/user")
async def notify_user(user_id: str, message: str, db: AsyncSession = Depends(get_db)):
    noreply = get_bot_service("noreply")
    if not noreply:
        raise HTTPException(status_code=503, detail="Noreply bot not available")

    result = await db.execute(select(User).where(User.id == user_id))
    user = result.scalar_one_or_none()
    if not user or not user.telegram_id:
        raise HTTPException(status_code=404, detail="User not found or Telegram not linked")

    await noreply.send_user_message(str(user.id), message)
    return {"success": True}


@router.post("/api/v1/telegram/notify/admin-broadcast")
async def admin_broadcast(message: str, admin_secret: str = ""):
    if admin_secret != telegram_settings.get_secret_token("admin"):
        raise HTTPException(status_code=403, detail="Invalid admin secret")

    noreply = get_bot_service("noreply")
    if not noreply:
        raise HTTPException(status_code=503, detail="Noreply bot not available")

    return {"success": True, "message": "Broadcast endpoint placeholder"}
