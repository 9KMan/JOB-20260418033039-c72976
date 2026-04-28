from typing import Optional, Dict, Any
from datetime import datetime, timedelta
import json
import logging

logger = logging.getLogger(__name__)


class TokenStore:
    def __init__(self, db_session=None):
        self.db_session = db_session

    async def store_tokens(
        self,
        user_id: str,
        provider: str,
        access_token: str,
        refresh_token: Optional[str] = None,
        expires_in: int = 3600,
        scope: Optional[str] = None,
    ) -> None:
        from ..db.postgres import Token
        from datetime import datetime, timedelta

        expires_at = datetime.utcnow() + timedelta(seconds=expires_in)

        token = Token(
            user_id=user_id,
            provider=provider,
            access_token=access_token,
            refresh_token=refresh_token,
            expires_at=expires_at,
            scope=scope,
        )

        if self.db_session:
            self.db_session.add(token)
            await self.db_session.commit()
        else:
            logger.warning("No DB session, token not persisted")

    async def get_valid_token(self, user_id: str, provider: str) -> Optional[str]:
        if not self.db_session:
            return None

        from ..db.postgres import Token

        token = await self.db_session.execute(
            Token.query.filter_by(user_id=user_id, provider=provider).order_by(Token.expires_at.desc())
        )
        token = token.scalar_one_or_none()

        if not token:
            return None

        if token.expires_at <= datetime.utcnow():
            return None

        return token.access_token

    async def refresh_token_if_needed(self, user_id: str, provider: str) -> Optional[str]:
        if not self.db_session:
            return None

        from ..db.postgres import Token

        token = await self.db_session.execute(
            Token.query.filter_by(user_id=user_id, provider=provider).order_by(Token.expires_at.desc())
        )
        token = token.scalar_one_or_none()

        if not token or not token.refresh_token:
            return None

        logger.info(f"Token for {provider} needs refresh")
        return None

    async def delete_tokens(self, user_id: str, provider: str) -> None:
        if not self.db_session:
            return

        from ..db.postgres import Token

        await self.db_session.execute(
            Token.query.filter_by(user_id=user_id, provider=provider).delete()
        )
        await self.db_session.commit()