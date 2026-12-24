"""KAI unified channels layer: adapters, registry, config store and lifecycle."""
from .base import (
    ChannelAdapter,
    ChannelConfigError,
    ChannelError,
    ChannelNotFoundError,
    ChannelUnavailableError,
)
from .manager import ChannelManager
from .registry import PLANNED_CHANNELS, ChannelRegistry, UnavailableChannel
from .store import CONFIG_FILENAME, MAX_BOTS, ChannelConfigStore
from .telegram import MAX_PENDING_REQUESTS, TelegramAdapter
from .extra import (DiscordAdapter, EmailAdapter, ExtraChannelAdapter, HomeAssistantAdapter,
                    SignalAdapter, SlackAdapter, WhatsAppAdapter, EXTRA_ADAPTERS)
from .config_secure import SecureConfigStore

__version__ = "0.1.0"

__all__ = [
    "ChannelAdapter", "ChannelError", "ChannelConfigError", "ChannelNotFoundError",
    "ChannelUnavailableError", "ChannelRegistry", "UnavailableChannel", "PLANNED_CHANNELS",
    "ChannelConfigStore", "CONFIG_FILENAME", "MAX_BOTS", "TelegramAdapter", "MAX_PENDING_REQUESTS",
    "ChannelManager", "SecureConfigStore", "ExtraChannelAdapter", "DiscordAdapter", "SlackAdapter",
    "WhatsAppAdapter", "SignalAdapter", "EmailAdapter", "HomeAssistantAdapter", "EXTRA_ADAPTERS",
]
