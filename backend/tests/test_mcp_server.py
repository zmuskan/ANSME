import asyncio
import unittest
from unittest.mock import AsyncMock, patch

from app import mcp_server
from app.core.rate_limit import SlidingWindowLimiter
from mcp.server.mcpserver.exceptions import ToolError


def _call(name, arguments):
    return asyncio.run(mcp_server.server.call_tool(name, arguments)).model_dump()


A = {"title": "A", "price": 100, "price_currency": "INR", "rating": 4.5}
B = {"title": "B", "price": 100, "price_currency": "INR", "rating": 3.0}


class McpServerTests(unittest.TestCase):
    def setUp(self):
        mcp_server._analyze_limiter = SlidingWindowLimiter("t_an", limit=10, window_seconds=60)
        mcp_server._compare_limiter = SlidingWindowLimiter("t_cmp", limit=60, window_seconds=60)

    def test_lists_exactly_the_two_tools_with_schemas(self):
        tools = asyncio.run(mcp_server.server.list_tools())
        self.assertEqual({t.name for t in tools}, {"analyze_product_url", "compare_products"})
        analyze = next(t for t in tools if t.name == "analyze_product_url")
        self.assertEqual(analyze.input_schema["required"], ["url"])

    def test_compare_uses_the_deterministic_engine(self):
        result = _call("compare_products", {"product_a": A, "product_b": B})
        self.assertFalse(result["is_error"])
        self.assertEqual(result["structured_content"]["winner"], "A")

    def test_compare_rejects_unknown_context_fields(self):
        with self.assertRaisesRegex(ToolError, "Invalid input at context"):
            _call("compare_products",
                  {"product_a": A, "product_b": B, "context": {"budget": 1, "hack": True}})

    def test_analyze_validates_input_before_fetching(self):
        with patch.object(mcp_server, "_process_url", new=AsyncMock()) as process:
            for args in (
                {"url": "https://example.com/p", "budget": -5},
                {"url": "https://example.com/p", "budget_currency": "rupees"},
                {"url": "https://example.com/p", "requirements": "x" * 5000},
            ):
                with self.assertRaises(ToolError, msg=str(args)):
                    _call("analyze_product_url", args)
            process.assert_not_called()

    def test_analyze_refuses_private_addresses(self):
        result = _call("analyze_product_url", {"url": "http://127.0.0.1/admin"})
        self.assertEqual(result["structured_content"]["status"], "error")
        self.assertIn("non-public", result["structured_content"]["error"])
        result = _call("analyze_product_url", {"url": "ftp://example.com/x"})
        self.assertEqual(result["structured_content"]["status"], "error")

    def test_analyze_passes_budget_currency_flag(self):
        fake = AsyncMock(return_value={"status": "success"})
        with patch.object(mcp_server, "_process_url", new=fake):
            _call("analyze_product_url", {"url": "https://example.com/p", "budget": 500})
            _call("analyze_product_url",
                  {"url": "https://example.com/p", "budget": 500, "budget_currency": "USD"})
        self.assertFalse(fake.call_args_list[0].args[5])
        self.assertTrue(fake.call_args_list[1].args[5])
        self.assertEqual(fake.call_args_list[1].args[4], "USD")

    def test_rate_limit_becomes_a_tool_error(self):
        mcp_server._compare_limiter = SlidingWindowLimiter("t_cmp2", limit=1, window_seconds=60)
        self.assertFalse(_call("compare_products", {"product_a": A, "product_b": B})["is_error"])
        with self.assertRaisesRegex(ToolError, "Rate limit"):
            _call("compare_products", {"product_a": A, "product_b": B})


if __name__ == "__main__":
    unittest.main()
