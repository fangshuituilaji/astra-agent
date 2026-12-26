from __future__ import annotations

import asyncio
import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.agent import AgentRunner
from app.config import load_settings, load_user_config
from app.desktop import save_workspace
from app.magpie import (
    discover_magpie_gateway,
    normalize_openai_base_url,
    parse_magpie_models,
)
from app.main import create_app
from app.model import (
    EndpointConfig,
    ModelReply,
    OpenAICompatClient,
    _build_auxiliary_kwargs,
    _extract_usage_metrics,
    build_session_cache_headers,
)
from app.model_manager import ModelManager
from app.model_manager import ModelSelection
from app.schemas import TaskState
from app.sessions import SessionStore
from app.tasks import TaskManager
from app.tools.registry import build_default_registry


class _RecordedGatewayServer:
    def __init__(self, models: list[dict[str, Any]] | None = None) -> None:
        self.models = models or [
            {
                "id": "deepseek/deepseek-flash",
                "type": "model",
                "owned_by": "deepseek",
                "display_name": "DeepSeek-V4.1-Flash",
                "magpie_label": "DeepSeek-V4.1-Flash · DeepSeek",
                "reasoning": True,
                "reasoning_levels": ["none", "low", "high", "max"],
                "tool_call": True,
            },
            {
                "id": "kimi/k3.1-pro",
                "type": "model",
                "owned_by": "kimi",
                "display_name": "Kimi K3.1 Pro",
                "magpie_label": "Kimi K3.1 Pro · Kimi Code",
                "reasoning": True,
                "reasoning_levels": ["low", "high", "max"],
                "tool_call": True,
            },
            {
                "id": "auto/step-5",
                "type": "model",
                "owned_by": "science",
                "display_name": "Step 5",
                "magpie_label": "Step 5 · routing group",
                "reasoning": True,
                "reasoning_levels": ["low", "medium", "high", "xhigh", "max"],
                "tool_call": True,
            },
        ]
        self.requests: list[dict[str, Any]] = []
        self.request_headers: list[dict[str, str]] = []
        self.reject_prompt_cache_key: bool = False
        self.reject_stream_options: bool = False
        self.reject_user: bool = False
        self.reject_images: bool = False
        self.fail_title: bool = False
        self.title_delay: float = 0.0
        self.title_started = threading.Event()
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> tuple[str, int]:
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:
                if self.path.rstrip("/").endswith("/models"):
                    self._send_json({"object": "list", "data": owner.models})
                    return
                self.send_error(404)

            def do_POST(self) -> None:
                if not self.path.rstrip("/").endswith("/chat/completions"):
                    self.send_error(404)
                    return
                length = int(self.headers.get("content-length", "0"))
                body = json.loads(self.rfile.read(length) or b"{}")
                owner.requests.append(body)
                owner.request_headers.append(
                    {k.lower(): v for k, v in self.headers.items()}
                )
                if owner.reject_prompt_cache_key and "prompt_cache_key" in body:
                    self._send_error_json(400, "unknown field: prompt_cache_key")
                    return
                if owner.reject_stream_options and "stream_options" in body:
                    self._send_error_json(400, "unknown field: stream_options")
                    return
                if owner.reject_user and "user" in body:
                    self._send_error_json(400, "unknown field: user")
                    return
                if owner.reject_images and any(
                    isinstance(m.get("content"), list)
                    and any(
                        isinstance(part, dict) and part.get("type") == "image_url"
                        for part in m["content"]
                    )
                    for m in body.get("messages") or []
                ):
                    self._send_error_json(400, "invalid image input")
                    return

                messages = body.get("messages") or []
                system_text = "\n".join(
                    str(m.get("content") or "")
                    for m in messages
                    if m.get("role") == "system"
                )
                req_model = str(body.get("model") or "")
                if "思考摘要器" in system_text:
                    self._send_json(
                        {
                            "id": "sum-1",
                            "object": "chat.completion",
                            "created": 0,
                            "model": req_model,
                            "choices": [
                                {
                                    "index": 0,
                                    "message": {
                                        "role": "assistant",
                                        "content": f"由 {req_model} 总结的思考摘要。",
                                    },
                                    "finish_reason": "stop",
                                }
                            ],
                        }
                    )
                    return
                if "会话标题生成器" in system_text:
                    owner.title_started.set()
                    if owner.title_delay > 0:
                        time.sleep(owner.title_delay)
                    if owner.fail_title:
                        self._send_error_json(503, "title endpoint unavailable")
                        return
                    self._send_json(
                        {
                            "id": "title-1",
                            "object": "chat.completion",
                            "created": 0,
                            "model": req_model,
                            "choices": [
                                {
                                    "index": 0,
                                    "message": {
                                        "role": "assistant",
                                        "content": "多模型流式验证",
                                    },
                                    "finish_reason": "stop",
                                }
                            ],
                        }
                    )
                    return

                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                reasoning = "我先分析当前工作目录和任务目标，确认每一步需要的检查项。" * 18
                for idx in range(0, len(reasoning), 60):
                    chunk = {
                        "id": "stream-1",
                        "object": "chat.completion.chunk",
                        "created": 0,
                        "model": req_model,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"reasoning_content": reasoning[idx:idx + 60]},
                                "finish_reason": None,
                            }
                        ],
                    }
                    self.wfile.write(
                        f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8")
                    )
                    self.wfile.flush()

                reply_text = f"这是来自 {req_model} 的流式回复，分三段推送完成。"
                for idx in range(0, len(reply_text), 8):
                    chunk = {
                        "id": "stream-1",
                        "object": "chat.completion.chunk",
                        "created": 0,
                        "model": req_model,
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"content": reply_text[idx:idx + 8]},
                                "finish_reason": None,
                            }
                        ],
                    }
                    self.wfile.write(
                        f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n".encode("utf-8")
                    )
                    self.wfile.flush()

                done_chunk = {
                    "id": "stream-1",
                    "object": "chat.completion.chunk",
                    "created": 0,
                    "model": req_model,
                    "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                    "usage": {
                        "prompt_tokens": 2000,
                        "completion_tokens": 50,
                        "total_tokens": 2050,
                        "prompt_tokens_details": {"cached_tokens": 1800},
                    },
                }
                self.wfile.write(
                    f"data: {json.dumps(done_chunk, ensure_ascii=False)}\n\n".encode("utf-8")
                )
                self.wfile.write(b"data: [DONE]\n\n")
                self.wfile.flush()

            def _send_json(self, payload: dict[str, Any]) -> None:
                raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _send_error_json(self, status: int, message: str) -> None:
                raw = json.dumps(
                    {"error": {"message": message, "type": "invalid_request_error"}},
                    ensure_ascii=False,
                ).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, format: str, *args: Any) -> None:
                return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = int(self._server.server_address[1])
        self._thread = threading.Thread(
            target=self._server.serve_forever, daemon=True
        )
        self._thread.start()
        return f"127.0.0.1:{port}", port

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2)


class MagpieDiscoveryTests(unittest.TestCase):
    def test_legacy_summary_selection_migrates_to_compaction_only(self):
        selection = ModelSelection.from_dict(
            {
                "main_source": "magpie",
                "main_model": "kimi/k3.1-pro",
                "reasoning_effort": "high",
                "summary_mode": "custom",
                "summary_source": "magpie",
                "summary_model": "auto/step-5",
            }
        )
        self.assertIsNotNone(selection)
        assert selection is not None
        serialized = selection.to_dict()
        self.assertEqual(serialized["main_model"], "kimi/k3.1-pro")
        self.assertEqual(serialized["reasoning_effort"], "high")
        self.assertEqual(
            (
                serialized["compaction_mode"],
                serialized["compaction_source"],
                serialized["compaction_model"],
            ),
            ("custom", "magpie", "auto/step-5"),
        )
        self.assertEqual(
            (
                serialized["title_mode"],
                serialized["title_source"],
                serialized["title_model"],
            ),
            ("follow", None, None),
        )
        self.assertFalse(any(key.startswith("summary_") for key in serialized))

    def test_dual_auxiliary_selection_round_trip_keeps_custom_groups_independent(self):
        payload = {
            "main_source": "magpie",
            "main_model": "kimi/k3.1-pro",
            "reasoning_effort": "max",
            "compaction_mode": "custom",
            "compaction_source": "magpie",
            "compaction_model": "auto/step-5",
            "title_mode": "custom",
            "title_source": "direct",
            "title_model": "deepseek-chat",
            "summary_mode": "follow",
            "summary_model": "must-not-win",
        }
        selection = ModelSelection.from_dict(payload)
        self.assertEqual(selection.to_dict(), {key: value for key, value in payload.items() if not key.startswith("summary_")})

    def test_normalize_openai_base_url(self):
        self.assertEqual(
            normalize_openai_base_url("127.0.0.1:3425"),
            ("http://127.0.0.1:3425/v1", "127.0.0.1:3425"),
        )
        self.assertEqual(
            normalize_openai_base_url("http://127.0.0.1:3425/v1/"),
            ("http://127.0.0.1:3425/v1", "127.0.0.1:3425"),
        )
        self.assertEqual(
            normalize_openai_base_url("https://gateway.local/proxy"),
            ("https://gateway.local/proxy/v1", "gateway.local"),
        )

    def test_discover_from_gateway_file_and_override(self):
        with tempfile.TemporaryDirectory() as tmp:
            gw_file = Path(tmp) / "gateway.json"
            gw_file.write_text(
                json.dumps({"addr": "127.0.0.1:3425", "version": "0.1.6109"}),
                encoding="utf-8",
            )
            info = discover_magpie_gateway(gateway_file=gw_file)
            self.assertIsNotNone(info)
            assert info is not None
            self.assertEqual(info.base_url, "http://127.0.0.1:3425/v1")
            self.assertEqual(info.addr, "127.0.0.1:3425")
            self.assertEqual(info.version, "0.1.6109")

            override = discover_magpie_gateway(
                base_url_override="http://127.0.0.1:4444",
                gateway_file=gw_file,
            )
            assert override is not None
            self.assertEqual(override.base_url, "http://127.0.0.1:4444/v1")
            self.assertEqual(override.source, "env")

    def test_parse_magpie_models_filters_non_chat_models(self):
        parsed = parse_magpie_models(
            {
                "data": [
                    {
                        "id": "deepseek/deepseek-flash",
                        "type": "model",
                        "owned_by": "deepseek",
                        "display_name": "DeepSeek-V4.1-Flash",
                        "magpie_label": "DeepSeek-V4.1-Flash · DeepSeek",
                        "reasoning": True,
                        "reasoning_levels": ["none", "low", "high", "max"],
                    },
                    {
                        "id": "openai/text-embedding-3-large",
                        "type": "embedding",
                        "display_name": "Embedding",
                    },
                    {
                        "id": "vendor/image-gen",
                        "type": "model",
                        "modalities": {"input": ["text"], "output": ["image"]},
                    },
                ]
            }
        )
        self.assertEqual([item.id for item in parsed], ["deepseek/deepseek-flash"])
        self.assertEqual(parsed[0].reasoning_levels, ("none", "low", "high", "max"))

    def test_auxiliary_kwargs_adapts_reasoning_models(self):
        deepseek_magpie = EndpointConfig(
            base_url="http://127.0.0.1:3425/v1",
            api_key="magpie",
            model="deepseek/deepseek-flash",
            source="magpie",
            owned_by="deepseek",
            reasoning=True,
            reasoning_levels=("none", "low", "high", "max"),
        )
        kwargs_none = _build_auxiliary_kwargs(deepseek_magpie, [], compact_max_tokens=120)
        self.assertEqual(kwargs_none["reasoning_effort"], "none")
        self.assertEqual(kwargs_none["extra_body"], {"thinking": {"type": "disabled"}})
        self.assertEqual(kwargs_none["max_tokens"], 120)

        kimi_magpie = EndpointConfig(
            base_url="http://127.0.0.1:3425/v1",
            api_key="magpie",
            model="kimi/k3.1-pro",
            source="magpie",
            owned_by="kimi",
            reasoning=True,
            reasoning_levels=("low", "high", "max"),
        )
        kwargs_low = _build_auxiliary_kwargs(kimi_magpie, [], compact_max_tokens=120)
        self.assertEqual(kwargs_low["reasoning_effort"], "low")
        self.assertNotIn("extra_body", kwargs_low)
        self.assertGreaterEqual(kwargs_low["max_tokens"], 1024)


class MagpieRoutingAndStreamingApiTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.workspace = self.root / "ws"
        self.workspace.mkdir()
        self.config_file = self.root / "config.json"
        self.sessions_dir = self.root / "sessions"
        self.gateway = _RecordedGatewayServer()
        self.addr, _ = self.gateway.start()
        self.gateway_file = self.root / "gateway.json"
        self.gateway_file.write_text(
            json.dumps({"addr": self.addr, "version": "0.1.6109"}),
            encoding="utf-8",
        )
        self.settings = load_settings(
            {
                "MAGPIE_ENABLED": "true",
                "MAGPIE_GATEWAY_FILE": str(self.gateway_file),
            }
        )

    def tearDown(self):
        self.gateway.stop()
        self._tmp.cleanup()

    def test_magpie_models_selection_persists_and_routes_main_and_compaction_independently(self):
        app = create_app(
            settings=self.settings,
            sessions_dir=self.sessions_dir,
            config_file=self.config_file,
        )
        with TestClient(app) as client:
            models_resp = client.get("/api/models")
            self.assertEqual(models_resp.status_code, 200)
            payload = models_resp.json()
            self.assertTrue(payload["magpie"]["connected"])
            self.assertEqual(payload["magpie"]["model_count"], 3)
            self.assertEqual(payload["model"], "deepseek/deepseek-flash")
            self.assertTrue(payload["compaction_follows_main"])

            patch_resp = client.patch(
                "/api/models/selection",
                json={
                    "main_source": "magpie",
                    "main_model": "kimi/k3.1-pro",
                    "compaction_mode": "custom",
                    "compaction_source": "magpie",
                    "compaction_model": "auto/step-5",
                },
            )
            self.assertEqual(patch_resp.status_code, 200)
            updated = patch_resp.json()
            self.assertEqual(updated["model"], "kimi/k3.1-pro")
            self.assertEqual(updated["compaction_model"], "auto/step-5")
            self.assertFalse(updated["compaction_follows_main"])

            save_workspace(self.config_file, self.workspace)
            saved_cfg = load_user_config(self.config_file)
            self.assertEqual(saved_cfg["workspace"], str(self.workspace.resolve()))
            self.assertEqual(saved_cfg["model_selection"]["main_model"], "kimi/k3.1-pro")
            self.assertEqual(saved_cfg["model_selection"]["compaction_model"], "auto/step-5")

            task_resp = client.post(
                "/api/tasks",
                json={"prompt": "请验证多模型与流式输出", "workspace": str(self.workspace)},
            )
            self.assertEqual(task_resp.status_code, 202)
            task_id = task_resp.json()["task_id"]

            events: list[dict[str, Any]] = []
            with client.stream("GET", f"/api/tasks/{task_id}/events") as stream:
                for line in stream.iter_lines():
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line[len("data: "):])
                    events.append(event)
                    if event["type"] in ("task.completed", "task.failed", "task.stopped"):
                        break

            event_types = [e["type"] for e in events]
            self.assertIn("model.message.started", event_types)
            self.assertIn("model.message.delta", event_types)
            self.assertIn("model.message", event_types)
            self.assertIn("model.thinking.finished", event_types)
            self.assertNotIn("model.thinking.summary", event_types)
            self.assertEqual(event_types[-1], "task.completed")

            deltas = [e["data"]["delta"] for e in events if e["type"] == "model.message.delta"]
            self.assertGreaterEqual(len(deltas), 2)
            final_msg = next(e for e in events if e["type"] == "model.message")
            self.assertEqual("".join(deltas), final_msg["data"]["content"])
            self.assertIn("kimi/k3.1-pro", final_msg["data"]["content"])

            stream_reqs = [r for r in self.gateway.requests if r.get("stream")]
            summary_reqs = [
                request
                for request in self.gateway.requests
                if not request.get("stream")
                and any(
                    "思考摘要器" in str(message.get("content", ""))
                    for message in request.get("messages", [])
                )
            ]
            self.assertTrue(stream_reqs)
            self.assertEqual(stream_reqs[0]["model"], "kimi/k3.1-pro")
            self.assertFalse(summary_reqs)

        app_restarted = create_app(
            settings=self.settings,
            sessions_dir=self.sessions_dir,
            config_file=self.config_file,
        )
        with TestClient(app_restarted) as client:
            state = client.get("/api/state").json()
            self.assertEqual(state["model"], "kimi/k3.1-pro")
            self.assertEqual(state["compaction_model"], "auto/step-5")
            self.assertFalse(state["compaction_follows_main"])

            follow_resp = client.patch(
                "/api/models/selection",
                json={"compaction_mode": "follow"},
            )
            self.assertEqual(follow_resp.status_code, 200)
            self.assertTrue(follow_resp.json()["compaction_follows_main"])
            self.assertEqual(follow_resp.json()["compaction_model"], "kimi/k3.1-pro")

            bad_resp = client.patch(
                "/api/models/selection",
                json={"main_source": "magpie", "main_model": "unknown/model"},
            )
            self.assertEqual(bad_resp.status_code, 422)

    def test_auto_title_requests_use_title_endpoint_not_compaction_endpoint(self):
        title_gateway = _RecordedGatewayServer()
        self.addCleanup(title_gateway.stop)
        title_addr, _ = title_gateway.start()
        settings = load_settings(
            {
                "MAGPIE_ENABLED": "true",
                "MAGPIE_GATEWAY_FILE": str(self.gateway_file),
                "DEEPSEEK_API_KEY": "direct-title-key",
                "DEEPSEEK_BASE_URL": f"http://{title_addr}/v1",
                "DEEPSEEK_MODEL": "deepseek-chat",
            }
        )
        app = create_app(
            settings=settings,
            sessions_dir=self.sessions_dir,
            config_file=self.config_file,
        )
        long_prompt = "甲" * 1000 + "不应进入标题请求的尾部"
        with TestClient(app) as client:
            selection = client.patch(
                "/api/models/selection",
                json={
                    "main_source": "magpie",
                    "main_model": "kimi/k3.1-pro",
                    "compaction_mode": "custom",
                    "compaction_source": "magpie",
                    "compaction_model": "auto/step-5",
                    "title_mode": "custom",
                    "title_source": "direct",
                    "title_model": "deepseek-chat",
                },
            )
            self.assertEqual(selection.status_code, 200)
            self.assertEqual(selection.json()["compaction_model"], "auto/step-5")
            self.assertEqual(selection.json()["title_model"], "deepseek-chat")

            created = client.post(
                "/api/tasks",
                json={"prompt": long_prompt, "workspace": str(self.workspace)},
            )
            self.assertEqual(created.status_code, 202)
            task_id = created.json()["task_id"]
            session_id = created.json()["session"]["id"]
            events: list[dict[str, Any]] = []
            with client.stream("GET", f"/api/tasks/{task_id}/events") as stream:
                for line in stream.iter_lines():
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line[len("data: "):])
                    events.append(event)
                    if event["type"] in ("task.completed", "task.failed", "task.stopped"):
                        break

            self.assertEqual(events[-1]["type"], "task.completed")
            self.assertIn("session.title_updated", [event["type"] for event in events])
            title_requests = [
                request
                for request in title_gateway.requests
                if any(
                    "会话标题生成器" in str(message.get("content", ""))
                    for message in request.get("messages", [])
                )
            ]
            self.assertEqual(len(title_requests), 1)
            title_request = title_requests[0]
            self.assertEqual(title_request["model"], "deepseek-chat")
            self.assertEqual(title_request["messages"][-1]["content"], "甲" * 1000)
            self.assertEqual(title_request["max_tokens"], 48)
            self.assertEqual(title_request.get("thinking"), {"type": "disabled"})
            self.assertNotIn("reasoning_effort", title_request)
            self.assertNotIn("tools", title_request)
            self.assertNotIn("prompt_cache_key", title_request)
            self.assertNotIn("user", title_request)

            magpie_titles = [
                request
                for request in self.gateway.requests
                if any(
                    "会话标题生成器" in str(message.get("content", ""))
                    for message in request.get("messages", [])
                )
            ]
            self.assertEqual(magpie_titles, [])
            compaction_requests = [
                request
                for request in self.gateway.requests
                if any(
                    "思考摘要器" in str(message.get("content", ""))
                    for message in request.get("messages", [])
                )
            ]
            self.assertEqual(compaction_requests, [])
            main_request = next(
                request for request in self.gateway.requests if request.get("stream")
            )
            self.assertEqual(main_request["model"], "kimi/k3.1-pro")
            self.assertIn("prompt_cache_key", main_request)
            stored = SessionStore(self.sessions_dir).load_record(session_id)
            assert stored is not None
            self.assertEqual(stored["title"], "多模型流式验证")
            self.assertEqual(stored["title_source"], "auto")

            follow = client.patch(
                "/api/models/selection", json={"title_mode": "follow"}
            )
            self.assertEqual(follow.status_code, 200)
            self.assertEqual(follow.json()["title_model"], "kimi/k3.1-pro")
            self.assertEqual(follow.json()["compaction_model"], "auto/step-5")
            created_follow = client.post(
                "/api/tasks",
                json={
                    "prompt": "跟随主模型的新会话",
                    "workspace": str(self.workspace),
                    "new_session": True,
                },
            )
            self.assertEqual(created_follow.status_code, 202)
            follow_task_id = created_follow.json()["task_id"]
            with client.stream("GET", f"/api/tasks/{follow_task_id}/events") as stream:
                for line in stream.iter_lines():
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line[len("data: "):])
                    if event["type"] in ("task.completed", "task.failed", "task.stopped"):
                        self.assertEqual(event["type"], "task.completed")
                        break
            follow_titles = [
                request
                for request in self.gateway.requests
                if any(
                    "会话标题生成器" in str(message.get("content", ""))
                    for message in request.get("messages", [])
                )
            ]
            self.assertEqual(len(follow_titles), 1)
            self.assertEqual(follow_titles[0]["model"], "kimi/k3.1-pro")
            self.assertNotIn("tools", follow_titles[0])
            self.assertNotIn("prompt_cache_key", follow_titles[0])

    def test_title_endpoint_failure_falls_back_without_blocking_main_task(self):
        title_gateway = _RecordedGatewayServer()
        self.addCleanup(title_gateway.stop)
        title_addr, _ = title_gateway.start()
        title_gateway.fail_title = True
        settings = load_settings(
            {
                "MAGPIE_ENABLED": "true",
                "MAGPIE_GATEWAY_FILE": str(self.gateway_file),
                "DEEPSEEK_API_KEY": "direct-title-key",
                "DEEPSEEK_BASE_URL": f"http://{title_addr}/v1",
                "DEEPSEEK_MODEL": "deepseek-chat",
            }
        )
        app = create_app(
            settings=settings,
            sessions_dir=self.sessions_dir,
            config_file=self.config_file,
        )
        with TestClient(app) as client:
            selection = client.patch(
                "/api/models/selection",
                json={
                    "main_source": "magpie",
                    "main_model": "kimi/k3.1-pro",
                    "compaction_mode": "custom",
                    "compaction_source": "magpie",
                    "compaction_model": "auto/step-5",
                    "title_mode": "custom",
                    "title_source": "direct",
                    "title_model": "deepseek-chat",
                },
            )
            self.assertEqual(selection.status_code, 200)
            created = client.post(
                "/api/tasks",
                json={"prompt": "标题失败仍应完成主任务", "workspace": str(self.workspace)},
            )
            self.assertEqual(created.status_code, 202)
            task_id = created.json()["task_id"]
            session_id = created.json()["session"]["id"]
            with client.stream("GET", f"/api/tasks/{task_id}/events") as stream:
                for line in stream.iter_lines():
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line[len("data: "):])
                    if event["type"] in ("task.completed", "task.failed", "task.stopped"):
                        self.assertEqual(event["type"], "task.completed")
                        break

            self.assertTrue(title_gateway.title_started.wait(timeout=2))
            title_requests = [
                request
                for request in title_gateway.requests
                if any(
                    "会话标题生成器" in str(message.get("content", ""))
                    for message in request.get("messages", [])
                )
            ]
            self.assertTrue(title_requests)
            self.assertTrue(all(request["model"] == "deepseek-chat" for request in title_requests))
            self.assertEqual(
                [
                    request
                    for request in self.gateway.requests
                    if any(
                        "会话标题生成器" in str(message.get("content", ""))
                        for message in request.get("messages", [])
                    )
                ],
                [],
            )
            stored = SessionStore(self.sessions_dir).load_record(session_id)
            assert stored is not None
            self.assertEqual(stored["title_source"], "fallback")
            self.assertIn("标题失败仍应完成主任务", stored["title"])

    def test_models_payload_and_patch_keep_compaction_and_title_independent(self):
        app = create_app(
            settings=self.settings,
            sessions_dir=self.sessions_dir,
            config_file=self.config_file,
        )
        with TestClient(app) as client:
            initial = client.get("/api/models").json()
            self.assertTrue(initial["compaction_follows_main"])
            self.assertTrue(initial["title_follows_main"])
            self.assertEqual(initial["compaction_model"], initial["model"])
            self.assertEqual(initial["title_model"], initial["model"])

            first = client.patch(
                "/api/models/selection",
                json={
                    "main_source": "magpie",
                    "main_model": "kimi/k3.1-pro",
                    "reasoning_effort": "max",
                    "compaction_mode": "custom",
                    "compaction_source": "magpie",
                    "compaction_model": "auto/step-5",
                },
            )
            self.assertEqual(first.status_code, 200)
            payload = first.json()
            self.assertEqual(payload["model"], "kimi/k3.1-pro")
            self.assertEqual(payload["reasoning_effort"], "max")
            self.assertEqual(payload["compaction_model"], "auto/step-5")
            self.assertFalse(payload["compaction_follows_main"])
            self.assertEqual(payload["title_model"], "kimi/k3.1-pro")
            self.assertTrue(payload["title_follows_main"])

            second = client.patch(
                "/api/models/selection",
                json={
                    "title_mode": "custom",
                    "title_source": "magpie",
                    "title_model": "deepseek/deepseek-flash",
                },
            )
            self.assertEqual(second.status_code, 200)
            payload = second.json()
            self.assertEqual(payload["model"], "kimi/k3.1-pro")
            self.assertEqual(payload["reasoning_effort"], "max")
            self.assertEqual(payload["compaction_model"], "auto/step-5")
            self.assertFalse(payload["compaction_follows_main"])
            self.assertEqual(payload["title_model"], "deepseek/deepseek-flash")
            self.assertFalse(payload["title_follows_main"])
            self.assertFalse(any(key.startswith("summary_") for key in payload))
            self.assertFalse(any(key.startswith("summary_") for key in payload["selection"]))
            saved_selection = load_user_config(self.config_file)["model_selection"]
            self.assertEqual(saved_selection["compaction_model"], "auto/step-5")
            self.assertEqual(saved_selection["title_model"], "deepseek/deepseek-flash")
            self.assertEqual(saved_selection["main_model"], "kimi/k3.1-pro")
            self.assertEqual(saved_selection["reasoning_effort"], "max")

            follow_compaction = client.patch(
                "/api/models/selection",
                json={"compaction_mode": "follow"},
            )
            self.assertEqual(follow_compaction.status_code, 200)
            follow_compaction_payload = follow_compaction.json()
            self.assertEqual(follow_compaction_payload["compaction_model"], "kimi/k3.1-pro")
            self.assertEqual(follow_compaction_payload["title_model"], "deepseek/deepseek-flash")
            self.assertFalse(follow_compaction_payload["title_follows_main"])

            follow_title = client.patch(
                "/api/models/selection",
                json={"title_mode": "follow"},
            )
            self.assertEqual(follow_title.status_code, 200)
            self.assertEqual(follow_title.json()["compaction_model"], "kimi/k3.1-pro")
            self.assertEqual(follow_title.json()["title_model"], "kimi/k3.1-pro")

            for patch, field in (
                (
                    {
                        "compaction_mode": "custom",
                        "compaction_source": "magpie",
                        "compaction_model": "unknown/compaction",
                    },
                    "压缩模型",
                ),
                (
                    {
                        "title_mode": "custom",
                        "title_source": "magpie",
                        "title_model": "unknown/title",
                    },
                    "标题模型",
                ),
                ({"compaction_mode": "sideways"}, "compaction_mode"),
                ({"title_mode": "sideways"}, "title_mode"),
            ):
                response = client.patch("/api/models/selection", json=patch)
                self.assertEqual(response.status_code, 422)
                self.assertIn(field, response.json()["detail"])

            unchanged = client.get("/api/models").json()
            self.assertEqual(unchanged["compaction_model"], "kimi/k3.1-pro")
            self.assertEqual(unchanged["title_model"], "kimi/k3.1-pro")
            self.assertTrue(unchanged["compaction_follows_main"])
            self.assertTrue(unchanged["title_follows_main"])

    def test_build_client_constructs_independent_compaction_and_title_endpoints(self):
        app = create_app(
            settings=self.settings,
            sessions_dir=self.sessions_dir,
            config_file=self.config_file,
        )
        with TestClient(app) as client:
            response = client.patch(
                "/api/models/selection",
                json={
                    "main_source": "magpie",
                    "main_model": "kimi/k3.1-pro",
                    "compaction_mode": "custom",
                    "compaction_source": "magpie",
                    "compaction_model": "auto/step-5",
                    "title_mode": "custom",
                    "title_source": "magpie",
                    "title_model": "deepseek/deepseek-flash",
                },
            )
            self.assertEqual(response.status_code, 200)

        manager = ModelManager(settings=self.settings, config_file=self.config_file)
        self.addCleanup(lambda: asyncio.run(manager.aclose()))
        asyncio.run(manager.refresh())
        compaction_selection = manager.compute_updated_selection(
            manager.selection,
            compaction_mode="custom",
            compaction_source="magpie",
            compaction_model="auto/step-5",
            persist_default=False,
        )
        title_selection = manager.compute_updated_selection(
            manager.selection,
            title_mode="custom",
            title_source="magpie",
            title_model="deepseek/deepseek-flash",
            persist_default=False,
        )
        client = manager.build_client()
        self.assertEqual(client._main_endpoint.model, "kimi/k3.1-pro")
        self.assertEqual(client._compaction_endpoint.model, "auto/step-5")
        self.assertEqual(client._title_endpoint.model, "deepseek/deepseek-flash")
        self.assertNotEqual(client._compaction_endpoint.model, client._title_endpoint.model)
        self.assertIs(manager.build_client(compaction_selection), manager.build_client(compaction_selection))
        title_follow_selection = manager.compute_updated_selection(
            manager.selection,
            title_mode="follow",
            persist_default=False,
        )
        self.assertIsNot(
            manager.build_client(title_follow_selection),
            manager.build_client(compaction_selection),
        )

        follow = manager.compute_updated_selection(
            manager.selection,
            compaction_mode="follow",
            title_mode="follow",
            persist_default=False,
        )
        follow_client = manager.build_client(follow)
        self.assertEqual(follow_client._compaction_endpoint.model, "kimi/k3.1-pro")
        self.assertEqual(follow_client._title_endpoint.model, "kimi/k3.1-pro")

    def test_model_switch_is_blocked_while_task_running(self):
        class BlockingModel:
            def __init__(self) -> None:
                self.started = threading.Event()

            async def stream(self, messages, tools, on_reasoning_delta=None, on_content_delta=None):
                self.started.set()
                await asyncio.Event().wait()

            async def summarize(self, text, max_chars):
                return "摘要"

        blocking = BlockingModel()
        app = create_app(
            settings=self.settings,
            model=blocking,
            sessions_dir=self.sessions_dir,
            config_file=self.config_file,
        )
        with TestClient(app) as client:
            resp = client.post(
                "/api/tasks",
                json={"prompt": "阻塞任务", "workspace": str(self.workspace)},
            )
            self.assertEqual(resp.status_code, 202)
            task_id = resp.json()["task_id"]
            self.assertTrue(blocking.started.wait(timeout=3))

            conflict = client.patch(
                "/api/models/selection",
                json={"main_source": "magpie", "main_model": "kimi/k3.1-pro"},
            )
            self.assertEqual(conflict.status_code, 409)
            self.assertIn("运行中", conflict.json()["detail"])

            client.post(f"/api/tasks/{task_id}/stop")
            deadline = time.time() + 4.0
            while time.time() < deadline:
                state = client.get("/api/state").json()
                if not state["running"]:
                    break
                time.sleep(0.02)

    def test_magpie_takes_default_precedence_over_direct_env_when_unsaved(self):
        both_settings = load_settings(
            {
                "MAGPIE_ENABLED": "true",
                "MAGPIE_GATEWAY_FILE": str(self.gateway_file),
                "DEEPSEEK_API_KEY": "test-key",
                "DEEPSEEK_BASE_URL": "http://127.0.0.1:9/v1",
                "DEEPSEEK_MODEL": "deepseek-flash",
            }
        )
        app = create_app(
            settings=both_settings,
            sessions_dir=self.sessions_dir,
            config_file=self.config_file,
        )
        with TestClient(app) as client:
            state = client.get("/api/state").json()
            self.assertTrue(state["magpie"]["connected"])
            self.assertEqual(state["model_source"], "magpie")
            self.assertEqual(state["model"], "deepseek/deepseek-flash")
            self.assertEqual(state["reasoning_effort"], "high")
            self.assertEqual(
                state["reasoning_levels"], ["none", "low", "high", "max"]
            )
            self.assertEqual(len(state["models"]), 4)

    def test_per_model_effort_switching_persistence_validation_and_forwarding(self):
        app = create_app(
            settings=self.settings,
            sessions_dir=self.sessions_dir,
            config_file=self.config_file,
        )
        with TestClient(app) as client:
            r1 = client.patch(
                "/api/models/selection",
                json={
                    "main_source": "magpie",
                    "main_model": "auto/step-5",
                    "reasoning_effort": "xhigh",
                },
            )
            self.assertEqual(r1.status_code, 200)
            p1 = r1.json()
            self.assertEqual(p1["model"], "auto/step-5")
            self.assertEqual(p1["reasoning_effort"], "xhigh")
            self.assertEqual(
                p1["reasoning_levels"], ["low", "medium", "high", "xhigh", "max"]
            )

            task1 = client.post(
                "/api/tasks",
                json={"prompt": "验证 xhigh 档位", "workspace": str(self.workspace)},
            )
            self.assertEqual(task1.status_code, 202)
            with client.stream("GET", f"/api/tasks/{task1.json()['task_id']}/events") as stream:
                for line in stream.iter_lines():
                    if line.startswith("data: ") and '"task.completed"' in line:
                        break
            stream_reqs = [r for r in self.gateway.requests if r.get("stream")]
            self.assertEqual(stream_reqs[-1]["model"], "auto/step-5")
            self.assertEqual(stream_reqs[-1]["reasoning_effort"], "xhigh")

            r2 = client.patch(
                "/api/models/selection",
                json={
                    "main_source": "magpie",
                    "main_model": "deepseek/deepseek-flash",
                    "reasoning_effort": "none",
                },
            )
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(r2.json()["reasoning_effort"], "none")

            task2 = client.post(
                "/api/tasks",
                json={"prompt": "验证 none 档位", "workspace": str(self.workspace)},
            )
            self.assertEqual(task2.status_code, 202)
            with client.stream("GET", f"/api/tasks/{task2.json()['task_id']}/events") as stream:
                for line in stream.iter_lines():
                    if line.startswith("data: ") and '"task.completed"' in line:
                        break
            stream_reqs = [r for r in self.gateway.requests if r.get("stream")]
            self.assertEqual(stream_reqs[-1]["model"], "deepseek/deepseek-flash")
            self.assertEqual(stream_reqs[-1]["reasoning_effort"], "none")
            self.assertEqual(stream_reqs[-1]["thinking"], {"type": "disabled"})

            r3 = client.patch(
                "/api/models/selection",
                json={"main_source": "magpie", "main_model": "auto/step-5"},
            )
            self.assertEqual(r3.status_code, 200)
            self.assertEqual(r3.json()["reasoning_effort"], "xhigh")

            bad = client.patch(
                "/api/models/selection",
                json={
                    "main_source": "magpie",
                    "main_model": "kimi/k3.1-pro",
                    "reasoning_effort": "medium",
                },
            )
            self.assertEqual(bad.status_code, 422)

        app_restarted = create_app(
            settings=self.settings,
            sessions_dir=self.sessions_dir,
            config_file=self.config_file,
        )
        with TestClient(app_restarted) as client:
            state = client.get("/api/state").json()
            self.assertEqual(state["model"], "auto/step-5")
            self.assertEqual(state["reasoning_effort"], "xhigh")
            self.assertEqual(
                state["model_efforts"].get("magpie::deepseek/deepseek-flash"),
                "none",
            )
            self.assertEqual(
                state["model_efforts"].get("magpie::auto/step-5"),
                "xhigh",
            )

    def test_magpie_offline_falls_back_to_direct_env(self):
        missing_gw = self.root / "missing-gateway.json"
        fallback_settings = load_settings(
            {
                "MAGPIE_ENABLED": "true",
                "MAGPIE_GATEWAY_FILE": str(missing_gw),
                "DEEPSEEK_API_KEY": "test-key",
                "DEEPSEEK_BASE_URL": "http://127.0.0.1:9/v1",
                "DEEPSEEK_MODEL": "deepseek-flash",
            }
        )
        app = create_app(
            settings=fallback_settings,
            sessions_dir=self.sessions_dir,
            config_file=self.config_file,
        )
        with TestClient(app) as client:
            state = client.get("/api/state").json()
            self.assertFalse(state["magpie"]["connected"])
            self.assertIsNone(state["config_error"])
            self.assertEqual(state["model"], "deepseek-flash")
            self.assertEqual(state["model_source"], "direct")


class StreamingInterruptTests(unittest.IsolatedAsyncioTestCase):
    async def test_compute_updated_selection_keeps_each_auxiliary_group_independent(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gateway = _RecordedGatewayServer()
            addr, _ = gateway.start()
            try:
                gateway_file = root / "gateway.json"
                gateway_file.write_text(json.dumps({"addr": addr}), encoding="utf-8")
                settings = load_settings(
                    {
                        "MAGPIE_ENABLED": "true",
                        "MAGPIE_GATEWAY_FILE": str(gateway_file),
                    }
                )
                manager = ModelManager(settings=settings, config_file=root / "config.json")
                await manager.refresh()
                base = manager.compute_updated_selection(
                    manager.selection,
                    main_source="magpie",
                    main_model="kimi/k3.1-pro",
                    reasoning_effort="max",
                    compaction_mode="custom",
                    compaction_source="magpie",
                    compaction_model="auto/step-5",
                    persist_default=False,
                )
                self.assertEqual(base.compaction_model, "auto/step-5")
                self.assertEqual(base.title_mode, "follow")

                with_title = manager.compute_updated_selection(
                    base,
                    title_mode="custom",
                    title_source="magpie",
                    title_model="deepseek/deepseek-flash",
                    persist_default=False,
                )
                self.assertEqual(with_title.main_model, base.main_model)
                self.assertEqual(with_title.reasoning_effort, base.reasoning_effort)
                self.assertEqual(with_title.compaction_model, "auto/step-5")
                self.assertEqual(with_title.title_model, "deepseek/deepseek-flash")

                compaction_follow = manager.compute_updated_selection(
                    with_title,
                    compaction_mode="follow",
                    persist_default=False,
                )
                self.assertEqual(compaction_follow.compaction_mode, "follow")
                self.assertIsNone(compaction_follow.compaction_model)
                self.assertEqual(compaction_follow.title_model, "deepseek/deepseek-flash")

                for patch, expected in (
                    (
                        {
                            "compaction_mode": "custom",
                            "compaction_source": "magpie",
                            "compaction_model": "unknown/compaction",
                        },
                        "压缩模型",
                    ),
                    (
                        {
                            "title_mode": "custom",
                            "title_source": "magpie",
                            "title_model": "unknown/title",
                        },
                        "标题模型",
                    ),
                    ({"compaction_mode": "sideways"}, "compaction_mode"),
                    ({"title_mode": "sideways"}, "title_mode"),
                    ({"compaction_mode": "custom"}, "compaction_model"),
                    ({"title_mode": "custom"}, "title_model"),
                ):
                    with self.assertRaises(ValueError) as caught:
                        manager.compute_updated_selection(
                            with_title,
                            **patch,
                            persist_default=False,
                        )
                    self.assertIn(expected, str(caught.exception))
            finally:
                await manager.aclose()
                gateway.stop()

    async def test_partial_stream_is_preserved_when_stopped(self):
        class SlowStreamModel:
            def __init__(self) -> None:
                self.first_chunk_sent = asyncio.Event()

            async def stream(
                self,
                messages,
                tools,
                on_reasoning_delta=None,
                on_content_delta=None,
            ):
                if on_content_delta is not None:
                    await on_content_delta("前半段已流式输出，")
                    self.first_chunk_sent.set()
                await asyncio.Event().wait()
                return ModelReply(content="")

            async def summarize(self, text, max_chars):
                return "摘要"

        with tempfile.TemporaryDirectory() as tmp:
            manager = TaskManager()
            task = manager.create_task("长输出停止测试", tmp)
            model = SlowStreamModel()
            runner = AgentRunner(
                task=task,
                session=manager.session,
                model=model,
                registry=build_default_registry(),
            )
            running = asyncio.create_task(runner.run())
            await asyncio.wait_for(model.first_chunk_sent.wait(), timeout=2)
            task.request_stop()
            await asyncio.wait_for(running, timeout=3)

            self.assertEqual(task.state, TaskState.STOPPED)
            types = [e.type for e in task.events]
            self.assertIn("model.message.started", types)
            self.assertIn("model.message.delta", types)
            self.assertIn("model.message", types)
            assistants = [
                item for item in manager.session.transcript if item["kind"] == "assistant"
            ]
            self.assertEqual(len(assistants), 1)
            self.assertIn("前半段已流式输出", assistants[0]["content"])


class PromptCacheAffinityTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.gateway = _RecordedGatewayServer()
        self.addr, self.port = self.gateway.start()
        self.base_url = f"http://{self.addr}/v1"

    def tearDown(self):
        self.gateway.stop()

    def test_session_cache_headers_and_usage_extraction(self):
        self.assertEqual(build_session_cache_headers(""), {})
        headers = build_session_cache_headers("myagent-abc123")
        self.assertEqual(
            headers,
            {
                "session_id": "myagent-abc123",
                "x-session-id": "myagent-abc123",
                "x-session-affinity": "myagent-abc123",
                "x-conversation-id": "myagent-abc123",
                "x-prompt-cache-key": "myagent-abc123",
            },
        )
        openai_usage = _extract_usage_metrics(
            {
                "prompt_tokens": 2000,
                "completion_tokens": 100,
                "total_tokens": 2100,
                "prompt_tokens_details": {"cached_tokens": 1600},
            }
        )
        self.assertIsNotNone(openai_usage)
        assert openai_usage is not None
        self.assertEqual(openai_usage["cached_tokens"], 1600)
        self.assertAlmostEqual(openai_usage["cache_hit_rate"], 0.8)

        stepfun_usage = _extract_usage_metrics(
            {
                "prompt_tokens": 1500,
                "completion_tokens": 150,
                "cached_tokens": 1280,
                "total_tokens": 1650,
            }
        )
        self.assertIsNotNone(stepfun_usage)
        assert stepfun_usage is not None
        self.assertEqual(stepfun_usage["cached_tokens"], 1280)
        self.assertAlmostEqual(stepfun_usage["cache_hit_rate"], round(1280 / 1500, 4))

        deepseek_usage = _extract_usage_metrics(
            {
                "prompt_tokens": 1000,
                "completion_tokens": 50,
                "prompt_cache_hit_tokens": 850,
            }
        )
        self.assertIsNotNone(deepseek_usage)
        assert deepseek_usage is not None
        self.assertEqual(deepseek_usage["cached_tokens"], 850)
        self.assertAlmostEqual(deepseek_usage["cache_hit_rate"], 0.85)

    def test_tool_registry_definitions_are_cached_and_canonical(self):
        registry = build_default_registry()
        first = registry.definitions()
        second = registry.definitions()
        self.assertEqual(json.dumps(first, ensure_ascii=False), json.dumps(second, ensure_ascii=False))
        first[0]["function"]["name"] = "mutated"
        third = registry.definitions()
        self.assertEqual(json.dumps(second, ensure_ascii=False), json.dumps(third, ensure_ascii=False))

    async def test_multi_turn_session_sends_consistent_cache_key_and_headers_without_polluting_aux(self):
        endpoint = EndpointConfig(
            base_url=self.base_url,
            api_key="magpie",
            model="auto/step-5",
            source="magpie",
            owned_by="science",
            reasoning=True,
            reasoning_levels=("low", "medium", "high", "xhigh", "max"),
        )
        client = OpenAICompatClient(main_endpoint=endpoint, reasoning_effort="high")
        registry = build_default_registry()

        with tempfile.TemporaryDirectory() as tmp:
            manager = TaskManager()
            session_id_1 = manager.session.id
            expected_key_1 = f"myagent-{session_id_1}"

            for prompt in ("第一轮任务", "第二轮追问"):
                task = manager.create_task(prompt, tmp)
                runner = AgentRunner(
                    task=task,
                    session=manager.session,
                    model=client,
                    registry=registry,
                )
                await runner.run()
                self.assertEqual(task.state, TaskState.COMPLETED)

            manager.reset_session()
            session_id_2 = manager.session.id
            expected_key_2 = f"myagent-{session_id_2}"
            self.assertNotEqual(expected_key_1, expected_key_2)

            task3 = manager.create_task("新会话首轮", tmp)
            runner3 = AgentRunner(
                task=task3,
                session=manager.session,
                model=client,
                registry=registry,
            )
            await runner3.run()
            self.assertEqual(task3.state, TaskState.COMPLETED)

        main_pairs = [
            (body, hdrs)
            for body, hdrs in zip(self.gateway.requests, self.gateway.request_headers)
            if body.get("stream") is True
        ]
        aux_pairs = [
            (body, hdrs)
            for body, hdrs in zip(self.gateway.requests, self.gateway.request_headers)
            if body.get("stream") is not True
        ]
        self.assertEqual(len(main_pairs), 3)
        self.assertGreaterEqual(len(aux_pairs), 1)

        for body, hdrs in main_pairs[:2]:
            self.assertEqual(body.get("prompt_cache_key"), expected_key_1)
            self.assertEqual(body.get("user"), expected_key_1)
            self.assertEqual(hdrs.get("session_id"), expected_key_1)
            self.assertEqual(hdrs.get("x-session-id"), expected_key_1)
            self.assertEqual(hdrs.get("x-session-affinity"), expected_key_1)
            self.assertEqual(hdrs.get("x-conversation-id"), expected_key_1)
            self.assertEqual(hdrs.get("x-prompt-cache-key"), expected_key_1)

        self.assertEqual(
            json.dumps(main_pairs[0][0]["tools"], ensure_ascii=False),
            json.dumps(main_pairs[1][0]["tools"], ensure_ascii=False),
        )
        prefix_len = len(main_pairs[0][0]["messages"])
        self.assertEqual(
            json.dumps(main_pairs[0][0]["messages"], ensure_ascii=False),
            json.dumps(main_pairs[1][0]["messages"][:prefix_len], ensure_ascii=False),
        )

        self.assertEqual(main_pairs[2][0].get("prompt_cache_key"), expected_key_2)
        self.assertEqual(main_pairs[2][0].get("user"), expected_key_2)
        self.assertEqual(main_pairs[2][1].get("x-session-affinity"), expected_key_2)
        self.assertEqual(main_pairs[2][1].get("x-prompt-cache-key"), expected_key_2)

        for body, hdrs in aux_pairs:
            self.assertNotIn("prompt_cache_key", body)
            self.assertNotIn("user", body)
            self.assertNotIn("x-session-affinity", hdrs)
            self.assertNotIn("x-prompt-cache-key", hdrs)

    async def test_bad_request_on_prompt_cache_key_and_stream_options_falls_back_cleanly(self):
        self.gateway.reject_prompt_cache_key = True
        self.gateway.reject_stream_options = True
        endpoint = EndpointConfig(
            base_url=self.base_url,
            api_key="test-key",
            model="deepseek-flash",
            source="direct",
            owned_by="deepseek",
            reasoning=True,
            reasoning_levels=("none", "low", "high", "max"),
        )
        client = OpenAICompatClient(main_endpoint=endpoint, reasoning_effort="low")
        reply = await client.stream(
            [{"role": "user", "content": "测试兼容回退"}],
            [],
            cache_key="myagent-fallback-1",
        )
        self.assertIn("流式回复", reply.content or "")
        self.assertIsNotNone(reply.usage)
        assert reply.usage is not None
        self.assertEqual(reply.usage["cached_tokens"], 1800)
        self.assertEqual(len(self.gateway.requests), 3)
        self.assertIn("prompt_cache_key", self.gateway.requests[0])
        self.assertNotIn("prompt_cache_key", self.gateway.requests[1])
        self.assertIn("stream_options", self.gateway.requests[1])
        self.assertNotIn("prompt_cache_key", self.gateway.requests[2])
        self.assertNotIn("stream_options", self.gateway.requests[2])
        self.assertEqual(self.gateway.requests[2].get("user"), "myagent-fallback-1")
        self.assertEqual(
            self.gateway.request_headers[2].get("x-session-affinity"),
            "myagent-fallback-1",
        )

    async def test_bad_request_on_image_input_falls_back_by_stripping_images(self):
        self.gateway.reject_images = True
        endpoint = EndpointConfig(
            base_url=self.base_url,
            api_key="test-key",
            model="deepseek-flash",
            source="direct",
            owned_by="deepseek",
            reasoning=True,
            reasoning_levels=("none", "low", "high", "max"),
        )
        client = OpenAICompatClient(main_endpoint=endpoint, reasoning_effort="low")
        messages = [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "看图"},
                    {
                        "type": "image_url",
                        "image_url": {"url": "data:image/png;base64,AAAA"},
                    },
                ],
            },
            {"role": "assistant", "content": "好"},
            {"role": "user", "content": "继续"},
        ]
        reply = await client.stream(messages, [])
        self.assertIn("流式回复", reply.content or "")
        self.assertGreaterEqual(len(self.gateway.requests), 2)
        first_messages = self.gateway.requests[0]["messages"]
        second_messages = self.gateway.requests[-1]["messages"]
        self.assertTrue(
            any(
                isinstance(m.get("content"), list)
                and any(
                    isinstance(part, dict) and part.get("type") == "image_url"
                    for part in m["content"]
                )
                for m in first_messages
            )
        )
        self.assertFalse(
            any(
                isinstance(m.get("content"), list)
                and any(
                    isinstance(part, dict) and part.get("type") == "image_url"
                    for part in m["content"]
                )
                for m in second_messages
            )
        )
        self.assertTrue(
            any(
                "图片内容无法被当前模型解析" in str(m.get("content"))
                for m in second_messages
            )
        )

    async def test_bad_request_on_user_field_falls_back_cleanly(self):
        self.gateway.reject_user = True
        endpoint = EndpointConfig(
            base_url=self.base_url,
            api_key="test-key",
            model="auto/step-5",
            source="magpie",
            owned_by="science",
            reasoning=True,
            reasoning_levels=("low", "medium", "high", "xhigh", "max"),
        )
        client = OpenAICompatClient(main_endpoint=endpoint, reasoning_effort="max")
        reply = await client.stream(
            [{"role": "user", "content": "测试 user 剥离回退"}],
            [],
            cache_key="myagent-user-fallback",
        )
        self.assertIn("流式回复", reply.content or "")
        self.assertEqual(len(self.gateway.requests), 2)
        self.assertIn("user", self.gateway.requests[0])
        self.assertNotIn("user", self.gateway.requests[1])
        self.assertEqual(self.gateway.requests[1].get("prompt_cache_key"), "myagent-user-fallback")
        self.assertEqual(
            self.gateway.request_headers[1].get("x-prompt-cache-key"),
            "myagent-user-fallback",
        )

    async def test_model_manager_reuses_client_and_sorts_available_models_deterministically(self):
        unordered_gw = _RecordedGatewayServer(
            models=[
                {
                    "id": "zeta/model-b",
                    "type": "model",
                    "owned_by": "zeta",
                    "display_name": "Model B",
                    "reasoning": True,
                    "reasoning_levels": ["low", "high"],
                },
                {
                    "id": "alpha/model-a",
                    "type": "model",
                    "owned_by": "alpha",
                    "display_name": "Model A",
                    "reasoning": True,
                    "reasoning_levels": ["high"],
                },
            ]
        )
        addr, _ = unordered_gw.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                gw_file = root / "gateway.json"
                gw_file.write_text(json.dumps({"addr": addr}), encoding="utf-8")
                settings = load_settings(
                    {
                        "MAGPIE_ENABLED": "true",
                        "MAGPIE_GATEWAY_FILE": str(gw_file),
                        "DEEPSEEK_API_KEY": "test-key",
                        "DEEPSEEK_BASE_URL": "http://127.0.0.1:9/v1",
                        "DEEPSEEK_MODEL": "deepseek-flash",
                    }
                )
                mm = ModelManager(settings=settings, config_file=root / "config.json")
                await mm.refresh()

                described = mm.describe_available_models()
                self.assertEqual(
                    [(item["source"], item["id"]) for item in described],
                    [
                        ("magpie", "alpha/model-a"),
                        ("magpie", "zeta/model-b"),
                        ("direct", "deepseek-flash"),
                    ],
                )

                client1 = mm.build_client()
                client2 = mm.build_client()
                self.assertIs(client1, client2)

                mm.update_selection(main_source="magpie", main_model="alpha/model-a")
                client3 = mm.build_client()
                self.assertIsNot(client1, client3)

                await mm.aclose()
        finally:
            unordered_gw.stop()

    async def test_session_freezes_system_prompt_across_model_catalog_changes_and_reload(self):
        class CaptureModel:
            def __init__(self) -> None:
                self.system_prompts: list[str] = []

            async def stream(
                self,
                messages,
                tools,
                on_reasoning_delta=None,
                on_content_delta=None,
                *,
                cache_key=None,
            ):
                self.system_prompts.append(str(messages[0]["content"]))
                return ModelReply(content="ok", reasoning_content="")

            async def summarize(self, text: str, max_chars: int) -> str:
                return "摘要"

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ws1 = root / "ws1"
            ws2 = root / "ws2"
            ws1.mkdir()
            ws2.mkdir()
            sessions_dir = root / "sessions"
            registry = build_default_registry()

            manager = TaskManager(store=SessionStore(sessions_dir))
            session_id = manager.session.id
            model = CaptureModel()

            task1 = manager.create_task("第一轮", str(ws1))
            await AgentRunner(
                task=task1,
                session=manager.session,
                model=model,
                registry=registry,
                available_models=[{"id": "science/step-5", "display_name": "Step 5", "reasoning_levels": ["high", "max"]}],
            ).run()
            self.assertIn("science/step-5", model.system_prompts[0])

            manager2 = TaskManager(store=SessionStore(sessions_dir))
            manager2.select_session(session_id)
            task2 = manager2.create_task("第二轮", str(ws1))
            await AgentRunner(
                task=task2,
                session=manager2.session,
                model=model,
                registry=registry,
                available_models=[{"id": "other/new-model", "display_name": "New", "reasoning_levels": ["low"]}],
            ).run()
            self.assertEqual(model.system_prompts[0], model.system_prompts[1])

            task3 = manager2.create_task("第三轮换目录", str(ws2))
            await AgentRunner(
                task=task3,
                session=manager2.session,
                model=model,
                registry=registry,
                available_models=[{"id": "other/new-model", "display_name": "New", "reasoning_levels": ["low"]}],
            ).run()
            self.assertNotEqual(model.system_prompts[1], model.system_prompts[2])
            self.assertIn(str(ws2), model.system_prompts[2])
            self.assertIn("other/new-model", model.system_prompts[2])


if __name__ == "__main__":
    unittest.main()
