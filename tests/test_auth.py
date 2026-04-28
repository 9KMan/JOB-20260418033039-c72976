import pytest
from unittest.mock import MagicMock, AsyncMock, patch
from pnconnect.auth.oauth import OAuthManager
from pnconnect.auth.tokens import TokenStore


class TestOAuthManager:
    @pytest.fixture
    def oauth_manager(self):
        return OAuthManager()

    def test_init(self, oauth_manager):
        assert oauth_manager.pending_auth == {}


class TestTokenStore:
    @pytest.fixture
    def token_store(self):
        return TokenStore(db_session=None)

    @pytest.mark.asyncio
    async def test_store_tokens_no_db(self, token_store):
        await token_store.store_tokens(
            user_id="user1",
            provider="microsoft",
            access_token="test_token",
            refresh_token="refresh_token"
        )

    @pytest.mark.asyncio
    async def test_get_valid_token_no_db(self, token_store):
        result = await token_store.get_valid_token("user1", "microsoft")
        assert result is None

    @pytest.mark.asyncio
    async def test_delete_tokens_no_db(self, token_store):
        await token_store.delete_tokens("user1", "microsoft")


if __name__ == "__main__":
    pytest.main([__file__, "-v"])