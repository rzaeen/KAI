"""KAI model providers."""
from .anthropic import AnthropicProvider
from .factory import build_provider, build_providers
from .ollama import OllamaProvider
from .openai_compat import OpenAICompatProvider
from .store import ProviderConfig, ProviderStore

__version__ = "0.1.0"
__all__ = [
    "AnthropicProvider", "OpenAICompatProvider", "OllamaProvider",
    "ProviderConfig", "ProviderStore", "build_provider", "build_providers",
]
