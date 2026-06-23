import time
import logging
import functools
from functools import wraps
from typing import Callable, Any, Optional, Union, Dict
import requests
from openai import OpenAI

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def log_execution_time(func: Optional[Callable] = None, *,
                       log_args: bool = False,
                       log_return: bool = False) -> Callable:
    """
    Decorator that logs the execution time of the decorated function.

    Args:
        func: The function to be decorated (automatically passed by Python)
        log_args: Whether to log function arguments
        log_return: Whether to log function return value (truncated to 200 chars)

    Returns:
        The wrapped function with execution time logging
    """

    def decorator(func: Callable) -> Callable:
        @wraps(func)
        def wrapper(*args, **kwargs) -> Any:
            # Log function call with arguments if enabled
            func_args = []
            if log_args:
                # Format arguments for logging (truncate long values)
                str_args = [repr(a) for a in args[1:]]  # Skip 'self' for methods
                str_kwargs = [f"{k}={repr(v)}" for k, v in kwargs.items()]
                func_args = ", ".join(str_args + str_kwargs)
                if len(func_args) > 200:  # Truncate long argument lists
                    func_args = func_args[:197] + "..."

                logger.debug(f"Calling {func.__qualname__}({func_args})")

            start_time = time.perf_counter()
            try:
                result = func(*args, **kwargs)
                return result
            except Exception as e:
                logger.error(f"Error in {func.__qualname__}: {str(e)}")
                raise
            finally:
                end_time = time.perf_counter()
                execution_time_ms = (end_time - start_time) * 1000

                # Log return value if enabled
                return_info = ""
                if log_return and 'result' in locals():
                    return_str = str(result)
                    if len(return_str) > 200:
                        return_str = return_str[:197] + "..."
                    return_info = f" | Returned: {return_str}"

                logger.info(
                    f"{func.__qualname__} executed in {execution_time_ms:.2f}ms"
                    f"{return_info}"
                )

        return wrapper

    # Handle the case when decorator is used with or without parameters
    if func is None:
        return decorator
    return decorator(func)


# Monkey patch requests to log all HTTP requests
def log_http_request(original_request):
    @functools.wraps(original_request)
    def wrapper(session, method, url, **kwargs):
        start_time = time.perf_counter()
        response = None
        error = None
        try:
            response = original_request(session, method, url, **kwargs)
            return response
        except Exception as e:
            error = e
            raise
        finally:
            end_time = time.perf_counter()
            execution_time_ms = (end_time - start_time) * 1000

            # Log request details
            http_method = method.upper() if hasattr(method, 'upper') else str(method).upper()
            url_short = str(url).split('?')[0]  # Remove query params for brevity

            if response is not None:
                status_code = getattr(response, 'status_code', 'N/A')
                logger.info(
                    f"HTTP {http_method} {url_short} - {status_code} "
                    f"({execution_time_ms:.2f}ms)"
                )
            else:
                logger.error(
                    f"HTTP {http_method} {url_short} - FAILED: {error} "
                    f"({execution_time_ms:.2f}ms)"
                )

    return wrapper


# Monkey patch the requests library to log all requests
requests.Session.request = log_http_request(requests.Session.request)


# Monkey patch OpenAI client to log API calls
def log_openai_request(original_create):
    @functools.wraps(original_create)
    def wrapper(self, *args, **kwargs):
        model = kwargs.get('model', 'unknown')
        messages = kwargs.get('messages', [])

        # Log the request
        logger.debug(
            f"OpenAI API Request - Model: {model}, "
            f"Messages: {len(messages)}"
        )

        start_time = time.perf_counter()
        try:
            response = original_create(self, *args, **kwargs)
            return response
        finally:
            end_time = time.perf_counter()
            execution_time_ms = (end_time - start_time) * 1000

            # Log the response
            if 'response' in locals():
                usage = getattr(response, 'usage', {})
                prompt_tokens = getattr(usage, 'prompt_tokens', 'N/A')
                completion_tokens = getattr(usage, 'completion_tokens', 'N/A')

                logger.info(
                    f"OpenAI API Response - Model: {model}, "
                    f"Time: {execution_time_ms:.2f}ms, "
                    f"Tokens: {prompt_tokens}(p)+{completion_tokens}(c)"
                )

    return wrapper


def patch_openai_client():
    """Safely patch the OpenAI client to log API calls."""
    try:
        client = OpenAI()
        if hasattr(client, 'chat') and hasattr(client.chat, 'completions'):
            client.chat.completions.create = log_openai_request(client.chat.completions.create)
            logger.info("Successfully patched OpenAI client for logging")
        else:
            logger.warning("OpenAI client doesn't have expected chat.completions interface")
    except Exception as e:
        logger.error(f"Failed to patch OpenAI client: {str(e)}")


# We'll patch the client when it's first used instead of at import time
_patched = False


def ensure_openai_client_patched(client):
    """Ensure the OpenAI client is patched for logging."""
    global _patched
    if _patched:
        return client

    try:
        if hasattr(client, 'chat') and hasattr(client.chat, 'completions'):
            client.chat.completions.create = log_openai_request(client.chat.completions.create)
            logger.info("Successfully patched OpenAI client for logging")
            _patched = True
        else:
            logger.warning("OpenAI client doesn't have expected chat.completions interface")
    except Exception as e:
        logger.error(f"Failed to patch OpenAI client: {str(e)}")

    return client
