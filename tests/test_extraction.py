"""Offline tests: no API requests or credentials."""
import asyncio
import importlib
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "kg_extractor"))
# The CI regression suite runs without installing the external SDK.
sdk = types.ModuleType("openai")
sdk.OpenAI = sdk.AsyncOpenAI = object
sdk.APIStatusError = type("APIStatusError", (Exception,), {})
sdk.RateLimitError = type("RateLimitError", (sdk.APIStatusError,), {})
with patch.dict(sys.modules, {"openai": sdk}):
    client = importlib.import_module("llm_client")
    spec = importlib.util.spec_from_file_location("_mao_pipeline_test", ROOT / "kg_extractor" / "kg_extractor.py")
    pipeline = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pipeline)
    from validation import ExtractionError, validate_result
    from graph_store import GraphStore
sys.path.pop(0)


def response(content, finish="stop"):
    return types.SimpleNamespace(choices=[types.SimpleNamespace(
        finish_reason=finish, message=types.SimpleNamespace(content=content))])


class ValidationTests(unittest.TestCase):
    def test_empty_is_success(self):
        self.assertEqual(validate_result({"nodes": [], "edges": []})["edges"], [])

    def test_invalid_shape(self):
        for result in ({}, {"nodes": {}, "edges": []}, None):
            with self.assertRaises(ExtractionError):
                validate_result(result)

    def test_invalid_edge(self):
        nodes = [{"id": "a", "type": "person", "name": "甲"}]
        for edge in (
            {"source": "a", "target": "b", "type": "met_with", "evidence": "证据"},
            {"source": "a", "target": "a", "type": "unknown", "evidence": "证据"},
            {"source": "a", "target": "a", "type": "met_with", "evidence": ""},
        ):
            with self.assertRaises(ExtractionError):
                validate_result({"nodes": nodes, "edges": [edge]})


class ClientTests(unittest.IsolatedAsyncioTestCase):
    async def test_invalid_json_retries_then_raises(self):
        api = AsyncMock(return_value=response("not json"))
        fake = types.SimpleNamespace(chat=types.SimpleNamespace(
            completions=types.SimpleNamespace(create=api)))
        with patch.object(client, "_get_async_client", return_value=fake), \
                patch.object(client, "MAX_RETRIES", 1), \
                patch.object(client.asyncio, "sleep", new=AsyncMock()):
            with self.assertRaises(ExtractionError):
                await client.extract_knowledge_graph_async("1935年", "示例", asyncio.Semaphore(1))
        self.assertEqual(api.await_count, 2)

    async def test_truncated_response_not_success(self):
        api = AsyncMock(return_value=response('{"nodes":[],"edges":[]}', "length"))
        fake = types.SimpleNamespace(chat=types.SimpleNamespace(
            completions=types.SimpleNamespace(create=api)))
        with patch.object(client, "_get_async_client", return_value=fake), \
                patch.object(client, "MAX_RETRIES", 0):
            with self.assertRaises(ExtractionError):
                await client.extract_knowledge_graph_async("1935年", "示例", asyncio.Semaphore(1))

    async def test_retry_then_valid_empty(self):
        api = AsyncMock(side_effect=[response("{}"), response('{"nodes":[],"edges":[]}')])
        fake = types.SimpleNamespace(chat=types.SimpleNamespace(
            completions=types.SimpleNamespace(create=api)))
        with patch.object(client, "_get_async_client", return_value=fake), \
                patch.object(client, "MAX_RETRIES", 1), \
                patch.object(client.asyncio, "sleep", new=AsyncMock()):
            result = await client.extract_knowledge_graph_async("1935年", "示例", asyncio.Semaphore(1))
        self.assertEqual(result, {"nodes": [], "edges": []})


class PipelineTests(unittest.IsolatedAsyncioTestCase):
    async def test_failure_not_checkpointed_and_retried(self):
        entries = [{"id": x, "year": 1935, "content": "足够长的年谱模拟文本用于测试"}
                   for x in ("bad", "good")]
        with tempfile.TemporaryDirectory() as root:
            store = GraphStore(*(str(Path(root) / x) for x in ("n.jsonl", "e.jsonl", "cp.json")))
            mock = AsyncMock(side_effect=[ExtractionError("bad"), {"nodes": [], "edges": []}])
            with patch.object(pipeline, "extract_knowledge_graph_async", mock):
                stats = await pipeline.process_entries_async(entries, store, set(), 1)
            self.assertEqual(stats["failed_ids"], ["bad"])
            self.assertEqual(store.load_checkpoint(), {"good"})
            with patch.object(pipeline, "extract_knowledge_graph_async",
                              AsyncMock(return_value={"nodes": [], "edges": []})):
                stats = await pipeline.process_entries_async(entries, store, store.load_checkpoint(), 1)
            self.assertEqual(stats["processed"], 1)
            self.assertEqual(store.load_checkpoint(), {"bad", "good"})


if __name__ == "__main__":
    unittest.main()
