"""Execute tool function calls from Gemini."""
import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, Coroutine

from .internet_search import internet_search
from .knowledge_extract import extract_knowledge

logger = logging.getLogger(__name__)


def execute_tool_call(function_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
    """Execute a tool function call and return the result.

    Args:
        function_name: Name of the function to call
        arguments: Dictionary of arguments for the function

    Returns:
        Dictionary containing the function result
    """
    logger.info(f"Executing tool call: {function_name} with args: {arguments}")

    try:
        if function_name == "extract_knowledge":
            result = extract_knowledge(**arguments)
            return result
        elif function_name == "search_web":
            query = (arguments or {}).get("query")
            if not query or not isinstance(query, str):
                return {
                    "status": "error",
                    "message": "Missing search query",
                }

            max_results_raw = (arguments or {}).get("max_results", 5)
            try:
                max_results = int(max_results_raw)
            except (TypeError, ValueError):
                max_results = 5
            max_results = max(1, min(max_results, 10))

            logger.info(f"search_web: query={query[:160]!r}, max_results={max_results}")
            results = _run_async(internet_search(query=query, max_results=max_results))

            return {
                "status": "success",
                "results": [_serialize_search(r) for r in results],
                "result_count": len(results),
            }
        else:
            logger.warning(f"Unknown function: {function_name}")
            return {
                "status": "error",
                "message": f"Unknown function: {function_name}",
            }
    except Exception as exc:
        logger.error(f"Tool execution failed: {exc}", exc_info=True)
        return {
            "status": "error",
            "message": f"Tool execution failed: {str(exc)}",
        }


def _run_async(coro: Coroutine[Any, Any, Any]):
    """Run coroutine in current or dedicated loop."""
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    def _worker():
        new_loop = asyncio.new_event_loop()
        try:
            asyncio.set_event_loop(new_loop)
            return new_loop.run_until_complete(coro)
        finally:
            new_loop.close()

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(_worker)
        return future.result()


def _serialize_search(result: Any) -> Dict[str, Any]:
    """Serialize search results to dict."""
    if hasattr(result, "to_dict"):
        return result.to_dict()
    if isinstance(result, dict):
        return result
    return {"result": str(result)}
