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

__version__ = "0.1.0"

__all__ = [
    "ChannelAdapter", "ChannelError", "ChannelConfigError", "ChannelNotFoundError",
    "ChannelUnavailableError", "ChannelRegistry", "UnavailableChannel", "PLANNED_CHANNELS",
    "ChannelConfigStore", "CONFIG_FILENAME", "MAX_BOTS", "TelegramAdapter", "MAX_PENDING_REQUESTS",
    "ChannelManager",
]
