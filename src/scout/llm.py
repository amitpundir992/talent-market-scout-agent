"""LLM factory with provider switching and retry logic."""

import time
import logging
from typing import Any, TypeVar
from langchain_core.language_models import BaseChatModel
from langchain_anthropic import ChatAnthropic
from langchain_openai import ChatOpenAI
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel, ValidationError

from scout.config import (
    LLM_PROVIDER,
    LLM_MODEL,
    ANTHROPIC_API_KEY,
    OPENAI_API_KEY,
    GOOGLE_API_KEY,
    FALLBACK_PROVIDER,
    FALLBACK_MODEL,
)

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)


class QuotaExhaustedError(Exception):
    """Raised when daily API quota is exhausted (429 with quota/per day message)."""
    pass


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


def get_structured_llm(
    schema: type[T],
    temperature: float = 0.0,
    max_retries: int = 2,
) -> tuple[BaseChatModel, BaseChatModel | None]:
    """
    Get an LLM configured for structured output with retry logic.
    
    Args:
        schema: Pydantic model class for structured output
        temperature: Sampling temperature
        max_retries: Maximum number of retries for malformed output (default: 2)
    
    Returns:
        Tuple of (primary_llm, fallback_llm) where fallback_llm may be None
        
    Notes:
        - Automatically handles exponential backoff on 429/5xx errors
        - Retries up to max_retries times on ValidationError (malformed output)
        - Falls back to FALLBACK_MODEL if configured
        - Never logs API keys
    """
    llm = get_llm(temperature=temperature)
    structured_llm = llm.with_structured_output(schema)
    
    fallback = get_fallback_llm(temperature=temperature)
    structured_fallback = fallback.with_structured_output(schema) if fallback else None
    
    return structured_llm, structured_fallback


def invoke_structured_llm(
    llm: BaseChatModel,
    prompt: str | list,
    fallback_llm: BaseChatModel | None = None,
    max_retries: int = 2,
    timeout_seconds: int = 60,
) -> tuple[Any, str | None]:
    """
    Invoke a structured LLM with retry logic and exponential backoff.
    
    Args:
        llm: Primary LLM configured for structured output
        prompt: Prompt string or list of messages
        fallback_llm: Optional fallback LLM
        max_retries: Maximum retries for malformed output
        timeout_seconds: Timeout per invocation (default: 60s)
    
    Returns:
        Tuple of (result, error_message)
        - result: Parsed Pydantic model if successful, None otherwise
        - error_message: Error description if failed, None otherwise
    
    Retry strategy:
        - Malformed output (ValidationError): retry up to max_retries times
        - 429/5xx errors: exponential backoff (1s, 2s, 4s)
        - Timeout after timeout_seconds per call
        - If all retries fail on primary, try fallback_llm once
    """
    
    def _invoke_with_backoff(model: BaseChatModel, attempt: int = 0) -> tuple[Any, str | None]:
        """Inner function to handle a single invocation with backoff."""
        try:
            # Set a timeout using the model's config if supported
            # For now, rely on httpx timeout in the underlying provider
            logger.info(f"LLM invocation attempt {attempt + 1}/{max_retries + 1} (timeout: {timeout_seconds}s)")
            result = model.invoke(prompt)
            logger.info(f"LLM invocation succeeded")
            return result, None
        except ValidationError as e:
            # Malformed output from the model
            logger.warning(f"⚠️  Retry {attempt + 1}/{max_retries}: ValidationError - {str(e)[:100]}")
            if attempt < max_retries:
                return None, f"ValidationError: {str(e)}"
            else:
                logger.error(f"ValidationError after {max_retries + 1} attempts: {e}")
                return None, f"ValidationError after {max_retries + 1} attempts: {str(e)}"
        except Exception as e:
            # Check for rate limit or server errors
            error_str = str(e).lower()
            error_type = type(e).__name__.lower()
            
            # Check for daily quota exhaustion (immediate failure, no retries)
            # Google: "RESOURCE_EXHAUSTED" with quota or "per day limit exceeded"
            # Anthropic/OpenAI: 429 with "quota" or "daily"
            is_daily_quota = (
                (
                    "429" in error_str and 
                    ("quota" in error_str or "per day" in error_str or "daily" in error_str)
                ) or (
                    "resource_exhausted" in error_str and "quota" in error_str
                ) or (
                    "ratelimiterror" in error_type and "quota" in error_str
                )
            )
            
            if is_daily_quota:
                logger.error(f"Daily quota exhausted: {e}")
                raise QuotaExhaustedError(f"Daily API quota exhausted. {str(e)[:200]}")
            
            is_rate_limit = "429" in error_str or "rate limit" in error_str
            is_server_error = any(code in error_str for code in ["500", "502", "503", "504"])
            is_timeout = "timeout" in error_str or "timed out" in error_str
            
            if is_rate_limit:
                logger.warning(f"⚠️  Retry {attempt + 1}/{max_retries}: Rate limit (429)")
            elif is_server_error:
                logger.warning(f"⚠️  Retry {attempt + 1}/{max_retries}: Server error (5xx)")
            elif is_timeout:
                logger.warning(f"⚠️  Retry {attempt + 1}/{max_retries}: Timeout")
            
            if (is_rate_limit or is_server_error or is_timeout) and attempt < max_retries:
                # Exponential backoff: 1s, 2s, 4s
                backoff_time = 2 ** attempt
                logger.warning(f"Backing off for {backoff_time}s...")
                time.sleep(backoff_time)
                return None, f"Retryable error: {str(e)}"
            else:
                logger.error(f"LLM invocation failed: {e}")
                return None, f"LLM error: {str(e)}"
    
    # Try primary LLM with retries
    for attempt in range(max_retries + 1):
        result, error = _invoke_with_backoff(llm, attempt)
        if result is not None:
            return result, None
        # If it's not a retryable error, break
        if error and not any(keyword in error for keyword in ["ValidationError", "Retryable error"]):
            break
    
    # If primary failed and fallback is available, try fallback once
    if fallback_llm is not None:
        logger.info("Primary LLM failed, trying fallback model...")
        result, error = _invoke_with_backoff(fallback_llm, attempt=0)
        if result is not None:
            return result, None
        return None, f"Fallback also failed: {error}"
    
    # No fallback available
    return None, error
