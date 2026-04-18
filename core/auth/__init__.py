"""Authentication handlers initialization."""

from core.auth.base import BaseOAuthHandler, OAuthResult
from core.auth.microsoft import MicrosoftOAuthHandler
from core.auth.google import GoogleOAuthHandler
from core.auth.slack import SlackOAuthHandler

__all__ = [
    "BaseOAuthHandler",
    "OAuthResult",
    "MicrosoftOAuthHandler",
    "GoogleOAuthHandler",
    "SlackOAuthHandler",
]