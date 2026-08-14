from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from typing import Any, AsyncGenerator, Dict, Optional

from sqlalchemy.ext.asyncio import AsyncSession
from telegram import Update
from telegram.ext import Application, ApplicationBuilder

from telegrambot.config import telegram_settings
from core.database import AsyncSessionLocal

logger = logging.getLogger(__name__)


class BaseBotService(ABC):
    bot_name: str = ""
    description: str = ""

    def __init__(self, db_session: Optional[AsyncSession] = None) -> None:
        self.db_session = db_session
        self.application: Optional[Application] = None

    @abstractmethod
    def register_handlers(self, application: Application) -> None:
        raise NotImplementedError

    async def initialize(self) -> Application:
        token = telegram_settings.get_token(self.bot_name)
        if not token:
            raise ValueError(f"Token not configured for bot: {self.bot_name}")

        application = (
            ApplicationBuilder()
            .token(token)
            .concurrent_updates(True)
            .build()
        )

        self.register_handlers(application)
        await application.initialize()

        self.application = application
        logger.info("Bot initialized: %s", self.bot_name)
        return application

    async def process_update(self, update: Update) -> None:
        if self.application is None:
            raise RuntimeError(f"Bot {self.bot_name} not initialized")
        await self.application.process_update(update)

    async def send_message(self, chat_id: int, text: str, **kwargs: Any) -> None:
        if self.application is None:
            raise RuntimeError(f"Bot {self.bot_name} not initialized")
        await self.application.bot.send_message(chat_id=chat_id, text=text, **kwargs)

    async def shutdown(self) -> None:
        if self.application is not None:
            await self.application.shutdown()
            logger.info("Bot shut down: %s", self.bot_name)

    async def get_db(self) -> AsyncGenerator[AsyncSession, None]:
        async with AsyncSessionLocal() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise
            finally:
                await session.close()


_bot_instances: Dict[str, BaseBotService] = {}


def register_bot_service(service: BaseBotService) -> None:
    _bot_instances[service.bot_name] = service


def get_bot_service(bot_name: str) -> Optional[BaseBotService]:
    return _bot_instances.get(bot_name)
