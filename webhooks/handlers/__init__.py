"""Webhook handlers module initialization."""

from webhooks.handlers.microsoft import MicrosoftWebhookHandler
from webhooks.handlers.google import GoogleWebhookHandler
from webhooks.handlers.slack import SlackWebhookHandler

__all__ = [
    "MicrosoftWebhookHandler",
    "GoogleWebhookHandler",
    "SlackWebhookHandler",
]