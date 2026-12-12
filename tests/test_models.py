"""Magpie 网关对接、多模型独立路由、配置持久化与 AI 文本流式输出测试。"""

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
from app.config import Settings, load_settings, load_user_config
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
)
from app.schemas import TaskState
from app.tasks import TaskManager
from app.tools.registry import build_default_registry


class _RecordedGatewayServer:
    """记录所有 /v1/models 与 /v1/chat/completions 请求的本地假 Magpie 网关。"""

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
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def start(self) -> tuple[str, int]:
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                if self.path.rstrip("/").endswith("/models"):
                    self._send_json({"object": "list", "data": owner.models})
                    return
                self.send_error(404)

            def do_POST(self) -> None:  # noqa: N802
                if not self.path.rstrip("/").endswith("/chat/completions"):
                    self.send_error(404)
                    return
                length = int(self.headers.get("content-length", "0"))
                body = json.loads(self.rfile.read(length) or b"{}")
                owner.requests.append(body)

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

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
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

    def test_magpie_models_selection_persists_and_routes_main_and_summary_independently(self):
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
            self.assertTrue(payload["summary_follows_main"])

            # 独立切换主模型为 kimi/k3.1-pro，思考摘要模型为 auto/step-5
            patch_resp = client.patch(
                "/api/models/selection",
                json={
                    "main_source": "magpie",
                    "main_model": "kimi/k3.1-pro",
                    "summary_mode": "custom",
                    "summary_source": "magpie",
                    "summary_model": "auto/step-5",
                },
            )
            self.assertEqual(patch_resp.status_code, 200)
            updated = patch_resp.json()
            self.assertEqual(updated["model"], "kimi/k3.1-pro")
            self.assertEqual(updated["summary_model"], "auto/step-5")
            self.assertFalse(updated["summary_follows_main"])

            # 桌面保存工作目录不会覆盖模型选择
            save_workspace(self.config_file, self.workspace)
            saved_cfg = load_user_config(self.config_file)
            self.assertEqual(saved_cfg["workspace"], str(self.workspace.resolve()))
            self.assertEqual(saved_cfg["model_selection"]["main_model"], "kimi/k3.1-pro")
            self.assertEqual(saved_cfg["model_selection"]["summary_model"], "auto/step-5")

            # 提交任务并订阅 SSE，校验流式文本事件与独立模型路由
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
            self.assertIn("model.thinking.summary", event_types)
            self.assertEqual(event_types[-1], "task.completed")

            deltas = [e["data"]["delta"] for e in events if e["type"] == "model.message.delta"]
            self.assertGreaterEqual(len(deltas), 2)
            final_msg = next(e for e in events if e["type"] == "model.message")
            self.assertEqual("".join(deltas), final_msg["data"]["content"])
            self.assertIn("kimi/k3.1-pro", final_msg["data"]["content"])

            summary_events = [e for e in events if e["type"] == "model.thinking.summary"]
            self.assertTrue(
                any("auto/step-5" in e["data"]["summary"] for e in summary_events)
            )

            # 校验实际发往网关的请求模型拆分正确
            stream_reqs = [r for r in self.gateway.requests if r.get("stream")]
            summary_reqs = [
                r
                for r in self.gateway.requests
                if not r.get("stream")
                and any("思考摘要器" in str(m.get("content", "")) for m in r.get("messages", []))
            ]
            self.assertTrue(stream_reqs)
            self.assertTrue(summary_reqs)
            self.assertEqual(stream_reqs[0]["model"], "kimi/k3.1-pro")
            self.assertTrue(all(r["model"] == "auto/step-5" for r in summary_reqs))

        # 模拟重启服务，确认持久化选择自动恢复
        app_restarted = create_app(
            settings=self.settings,
            sessions_dir=self.sessions_dir,
            config_file=self.config_file,
        )
        with TestClient(app_restarted) as client:
            state = client.get("/api/state").json()
            self.assertEqual(state["model"], "kimi/k3.1-pro")
            self.assertEqual(state["summary_model"], "auto/step-5")
            self.assertFalse(state["summary_follows_main"])

            # 切回“跟随主模型”
            follow_resp = client.patch(
                "/api/models/selection",
                json={"summary_mode": "follow"},
            )
            self.assertEqual(follow_resp.status_code, 200)
            self.assertTrue(follow_resp.json()["summary_follows_main"])
            self.assertEqual(follow_resp.json()["summary_model"], "kimi/k3.1-pro")

            # 不存在的模型返回 422
            bad_resp = client.patch(
                "/api/models/selection",
                json={"main_source": "magpie", "main_model": "unknown/model"},
            )
            self.assertEqual(bad_resp.status_code, 422)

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
            # 1) 切到 auto/step-5 并设置为 xhigh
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

            # 提交任务验证实际发送的 reasoning_effort == xhigh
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

            # 2) 切到 deepseek/deepseek-flash 并设置为 none（关闭思考）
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

            # 3) 切回 auto/step-5（不传 effort），自动恢复该模型记忆的 xhigh
            r3 = client.patch(
                "/api/models/selection",
                json={"main_source": "magpie", "main_model": "auto/step-5"},
            )
            self.assertEqual(r3.status_code, 200)
            self.assertEqual(r3.json()["reasoning_effort"], "xhigh")

            # 4) 不支持的 effort（如 kimi/k3.1-pro 不支持 medium）返回 422
            bad = client.patch(
                "/api/models/selection",
                json={
                    "main_source": "magpie",
                    "main_model": "kimi/k3.1-pro",
                    "reasoning_effort": "medium",
                },
            )
            self.assertEqual(bad.status_code, 422)

        # 5) 模拟重启，验证当前 effort 与按模型记忆均持久化恢复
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


if __name__ == "__main__":
    unittest.main()
