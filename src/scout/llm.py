"""LLM factory with provider switching and retry logic."""

from typing import Any
from langchain_core.language_models import BaseChatModel
from langchain_anthropic import ChatAnthropic
from langchain_openai import ChatOpenAI
from langchain_google_genai import ChatGoogleGenerativeAI

from scout.config import (
    LLM_PROVIDER,
    LLM_MODEL,
    ANTHROPIC_API_KEY,
    OPENAI_API_KEY,
    GOOGLE_API_KEY,
    FALLBACK_PROVIDER,
    FALLBACK_MODEL,
)


def get_llm(temperature: float = 0.0, **kwargs: Any) -> BaseChatModel:
    """
    Get the configured LLM instance.
    
    Args:
        temperature: Sampling temperature (0.0 for deterministic)
        **kwargs: Additional provider-specific arguments
    
    Returns:
        Configured ChatModel instance
    
    Raises:
        ValueError: If provider is unsupported or API key is missing
    """
    
    if LLM_PROVIDER == "anthropic":
        if not ANTHROPIC_API_KEY:
            raise ValueError("ANTHROPIC_API_KEY is not set")
        return ChatAnthropic(
            model=LLM_MODEL,
            api_key=ANTHROPIC_API_KEY,
            temperature=temperature,
            **kwargs,
        )
    
    elif LLM_PROVIDER == "openai":
        if not OPENAI_API_KEY:
            raise ValueError("OPENAI_API_KEY is not set")
        return ChatOpenAI(
            model=LLM_MODEL,
            api_key=OPENAI_API_KEY,
            temperature=temperature,
            **kwargs,
        )
    
    elif LLM_PROVIDER == "google":
        if not GOOGLE_API_KEY:
            raise ValueError("GOOGLE_API_KEY is not set")
        return ChatGoogleGenerativeAI(
            model=LLM_MODEL,
            google_api_key=GOOGLE_API_KEY,
            temperature=temperature,
            **kwargs,
        )
    
    else:
        raise ValueError(f"Unsupported LLM_PROVIDER: {LLM_PROVIDER}")


def get_fallback_llm(temperature: float = 0.0, **kwargs: Any) -> BaseChatModel | None:
    """
    Get the fallback LLM instance if configured.
    
    Args:
        temperature: Sampling temperature
        **kwargs: Additional provider-specific arguments
    
    Returns:
        Fallback ChatModel instance or None if not configured
    """
    
    if not FALLBACK_PROVIDER or not FALLBACK_MODEL:
        return None
    
    if FALLBACK_PROVIDER == "anthropic":
        if not ANTHROPIC_API_KEY:
            return None
        return ChatAnthropic(
            model=FALLBACK_MODEL,
            api_key=ANTHROPIC_API_KEY,
            temperature=temperature,
            **kwargs,
        )
    
    elif FALLBACK_PROVIDER == "openai":
        if not OPENAI_API_KEY:
            return None
        return ChatOpenAI(
            model=FALLBACK_MODEL,
            api_key=OPENAI_API_KEY,
            temperature=temperature,
            **kwargs,
        )
    
    elif FALLBACK_PROVIDER == "google":
        if not GOOGLE_API_KEY:
            return None
        return ChatGoogleGenerativeAI(
            model=FALLBACK_MODEL,
            google_api_key=GOOGLE_API_KEY,
            temperature=temperature,
            **kwargs,
        )
    
    return None


def get_structured_llm(schema: type, temperature: float = 0.0) -> BaseChatModel:
    """
    Get an LLM configured for structured output.
    
    Args:
        schema: Pydantic model class for structured output
        temperature: Sampling temperature
    
    Returns:
        ChatModel with structured output enabled
    """
    llm = get_llm(temperature=temperature)
    return llm.with_structured_output(schema)
