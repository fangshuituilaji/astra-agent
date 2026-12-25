"""项目一级实体持久化、历史合组、项目 API 与侧栏交互防退化测试。"""

from __future__ import annotations

import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.model import ModelReply
from app.projects import ProjectStore
from app.sessions import (
    group_sessions_by_workspace,
    merge_projects_with_groups,
    normalize_workspace_key,
)
from tests.test_scroll_bottom import NODE_BIN, run_app_js_scenario


class ProjectStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.file = self.root / "projects.json"

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_empty_project_persists_across_reload_and_dedupes(self) -> None:
        ws = self.root / "empty-project"
        ws.mkdir()
        store = ProjectStore(self.file)
        first = store.add(str(ws))
        self.assertEqual(first["workspace_key"], normalize_workspace_key(str(ws)))
        self.assertTrue(first["created_at"])

        reloaded = ProjectStore(self.file)
        self.assertEqual(len(reloaded.list_projects()), 1)
        duplicate = reloaded.add(f"{ws}{os.sep}")
        self.assertEqual(duplicate["workspace_key"], first["workspace_key"])
        self.assertEqual(duplicate["created_at"], first["created_at"])
        self.assertEqual(len(reloaded.list_projects()), 1)
        raw = json.loads(self.file.read_text(encoding="utf-8"))
        self.assertEqual(len(raw["projects"]), 1)

    def test_normalization_reuses_windows_and_posix_rules(self) -> None:
        store = ProjectStore(self.file)
        store.add(r"C:\Work\teamA\app")
        store.add("c:/WORK/teama/app/")
        store.add("/tmp/Project")
        store.add("/tmp/project")
        keys = [item["workspace_key"] for item in store.list_projects()]
        self.assertEqual(len(keys), 3)
        self.assertIn(normalize_workspace_key(r"c:\work\teama\app"), keys)
        self.assertIn("/tmp/Project", keys)
        self.assertIn("/tmp/project", keys)

    def test_merge_union_keeps_legacy_groups_and_disambiguates_labels(self) -> None:
        persisted = [
            {
                "workspace_key": normalize_workspace_key("/work/teamA/app"),
                "workspace": "/work/teamA/app",
                "created_at": "2026-03-01T00:00:00.000+00:00",
            },
            {
                "workspace_key": normalize_workspace_key("/work/empty"),
                "workspace": "/work/empty",
                "created_at": "2026-04-01T00:00:00.000+00:00",
            },
            {
                "workspace_key": normalize_workspace_key("/other/teamC/app"),
                "workspace": "/other/teamC/app",
                "created_at": "2026-03-15T00:00:00.000+00:00",
            },
        ]
        summaries = [
            {
                "id": "sess_old",
                "title": "旧会话",
                "workspace": "/work/teamB/app",
                "created_at": "2026-01-01T00:00:00.000+00:00",
                "updated_at": "2026-01-02T00:00:00.000+00:00",
            },
            {
                "id": "sess_newer",
                "title": "同项目较新会话",
                "workspace": "/work/teamA/app",
                "created_at": "2026-02-01T00:00:00.000+00:00",
                "updated_at": "2026-03-05T00:00:00.000+00:00",
            },
            {
                "id": "sess_older",
                "title": "同项目较早会话",
                "workspace": "/work/teamA/app/",
                "created_at": "2026-01-15T00:00:00.000+00:00",
                "updated_at": "2026-03-03T00:00:00.000+00:00",
            },
        ]
        legacy = group_sessions_by_workspace(summaries)
        self.assertEqual(len(legacy), 2, "既有 group_sessions_by_workspace 行为保持会话分组")

        merged = merge_projects_with_groups(persisted, summaries)
        self.assertEqual(len(merged), 4)
        by_key = {item["workspace_key"]: item for item in merged}
        self.assertEqual(by_key[normalize_workspace_key("/work/empty")]["sessions"], [])
        group_a = by_key[normalize_workspace_key("/work/teamA/app")]
        self.assertEqual([s["id"] for s in group_a["sessions"]], ["sess_newer", "sess_older"])
        labels = {item["label"] for item in merged}
        self.assertIn("teamA/app", labels)
        self.assertIn("teamB/app", labels)
        self.assertIn("teamC/app", labels)
        self.assertNotIn("app", labels, "所有同名末级目录项目（含空项目）都必须消歧")
        history_only = by_key[normalize_workspace_key("/work/teamB/app")]
        self.assertFalse(history_only["persisted"])


class _ProjectModel:
    async def stream(self, messages, tools, on_reasoning_delta=None):
        return ModelReply(content="项目内回复。")

    async def summarize(self, text, max_chars):
        return "摘要。"


class ProjectApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name).resolve()
        self.home = self.root / "astra-home"
        self.ws_a = self.root / "proj-alpha"
        self.ws_b = self.root / "proj-beta"
        self.ws_a.mkdir()
        self.ws_b.mkdir()
        self.sessions_dir = self.home / "sessions"
        self.settings = Settings(
            api_key="test-secret-key-value",
            base_url="http://127.0.0.1:9/v1",
            model="deepseek-chat",
        )
        self._env_patcher = mock.patch.dict(
            os.environ,
            {"ASTRA_HOME": str(self.home), "MYAGENT_HOME": str(self.home)},
        )
        self._env_patcher.start()

    def tearDown(self) -> None:
        self._env_patcher.stop()
        self._tmp.cleanup()

    def make_app(self):
        return create_app(
            settings=self.settings,
            model=_ProjectModel(),
            default_workspace=self.ws_a,
        )

    def test_empty_project_survives_restart_and_state_exposes_fields(self) -> None:
        expected_a = os.path.realpath(str(self.ws_a))
        with TestClient(self.make_app()) as client:
            added = client.post("/api/projects", json={"workspace": str(self.ws_a)})
            self.assertEqual(added.status_code, 200, added.text)
            body = added.json()
            self.assertEqual(len(body["projects"]), 1)
            self.assertEqual(body["project"]["workspace"], expected_a)

            listed = client.get("/api/projects")
            self.assertEqual(listed.status_code, 200)
            self.assertEqual(len(listed.json()["projects"]), 1)
            self.assertTrue((self.home / "projects.json").is_file())

            state = client.get("/api/state").json()
            self.assertIn("projects", state)
            self.assertIn("active_project_key", state)
            self.assertEqual(len(state["projects"]), 1)
            self.assertEqual(state["projects"][0]["sessions"], [])

        with TestClient(self.make_app()) as restarted:
            state = restarted.get("/api/state").json()
            self.assertEqual(len(state["projects"]), 1)
            self.assertEqual(state["projects"][0]["workspace"], expected_a)
            self.assertEqual(state["projects"][0]["sessions"], [])

    def test_duplicate_add_and_windows_alias_only_keep_one_project(self) -> None:
        with TestClient(self.make_app()) as client:
            r1 = client.post("/api/projects", json={"workspace": str(self.ws_a)})
            r2 = client.post(
                "/api/projects",
                json={"workspace": f"{self.ws_a}{os.sep}./"},
            )
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r2.status_code, 200)
            self.assertEqual(len(r2.json()["projects"]), 1)
            key = normalize_workspace_key(os.path.realpath(str(self.ws_a)))
            self.assertEqual(
                r1.json()["project"]["workspace_key"],
                r2.json()["project"]["workspace_key"],
            )
            self.assertEqual(key, r1.json()["project"]["workspace_key"])

        store_keys = [p["workspace_key"] for p in ProjectStore(self.home / "projects.json").list_projects()]
        self.assertEqual(store_keys, [key])

    def test_select_project_creates_bound_draft_without_empty_file_and_first_message_groups(self):
        expected_b = os.path.realpath(str(self.ws_b))
        with TestClient(self.make_app()) as client:
            client.post("/api/projects", json={"workspace": str(self.ws_a)})
            client.post("/api/projects", json={"workspace": str(self.ws_b)})
            key_b = normalize_workspace_key(expected_b)
            selected = client.post(
                "/api/projects/select",
                json={"workspace_key": key_b},
            )
            self.assertEqual(selected.status_code, 200, selected.text)
            payload = selected.json()
            self.assertEqual(payload["active_project_key"], key_b)
            self.assertEqual(payload["session"]["workspace"], expected_b)
            self.assertEqual(payload["workspace"], expected_b)
            self.assertFalse(payload["session"]["has_content"])
            self.assertFalse(
                (self.sessions_dir / f"{payload['session']['id']}.json").exists()
            )

            again = client.post(
                "/api/projects/select",
                json={"workspace": str(self.ws_a)},
            )
            self.assertEqual(again.status_code, 200, again.text)
            self.assertEqual(
                again.json()["active_project_key"],
                normalize_workspace_key(os.path.realpath(str(self.ws_a))),
            )
            client.post("/api/projects/select", json={"workspace_key": key_b})

            submitted = client.post(
                "/api/tasks",
                json={"prompt": "在项目 B 发起首条消息", "workspace": expected_b},
            )
            self.assertEqual(submitted.status_code, 202, submitted.text)
            draft_id = submitted.json()["session"]["id"]
            for _ in range(200):
                time.sleep(0.01)
                sess_state = client.get("/api/state").json()
                if sess_state.get("task") and sess_state["task"]["status"] in {
                    "completed",
                    "failed",
                    "stopped",
                }:
                    break
            state = client.get("/api/state").json()
            group_b = next(
                item for item in state["projects"] if item["workspace_key"] == key_b
            )
            self.assertIn(draft_id, [s["id"] for s in group_b["sessions"]])
            self.assertEqual(group_b["sessions"][0]["workspace"], expected_b)

    def test_history_sessions_merge_into_projects_and_invalid_paths_return_400(self) -> None:
        with TestClient(self.make_app()) as client:
            created = client.post(
                "/api/tasks",
                json={"prompt": "历史项目会话", "workspace": str(self.ws_b)},
            )
            self.assertEqual(created.status_code, 202)
            state = client.get("/api/state").json()
            expected_b = os.path.realpath(str(self.ws_b))
            self.assertIn(
                normalize_workspace_key(expected_b),
                [item["workspace_key"] for item in state["projects"]],
            )

            # 旧会话所在目录未写入 projects.json，选择后自动作为项目上下文打开
            selected = client.post(
                "/api/projects/select",
                json={"workspace": str(self.ws_b)},
            )
            self.assertEqual(selected.status_code, 200, selected.text)
            self.assertEqual(selected.json()["session"]["workspace"], expected_b)

            for bad in ("", "   ", "relative/dir", str(self.root / "does-not-exist")):
                resp = client.post("/api/projects", json={"workspace": bad})
                self.assertEqual(resp.status_code, 400, resp.text)
                self.assertIn("工作目录", resp.json()["detail"])
            non_string = client.post("/api/projects", json={"workspace": 123})
            self.assertEqual(non_string.status_code, 400)
            self.assertIn("工作目录", non_string.json()["detail"])
            unknown_select = client.post(
                "/api/projects/select",
                json={"workspace_key": normalize_workspace_key(str(self.root / "unknown"))},
            )
            self.assertIn(unknown_select.status_code, (400, 404))
            self.assertTrue(unknown_select.json()["detail"])
            blank_select = client.post("/api/projects/select", json={})
            self.assertEqual(blank_select.status_code, 400)


@unittest.skipUnless(NODE_BIN, "未检测到 node，跳过前端项目交互测试")
class ProjectSidebarInteractionTests(unittest.TestCase):
    def _projects_state(self) -> dict:
        key_a = normalize_workspace_key("/work/proj-a")
        key_b = normalize_workspace_key("/work/proj-b")
        proj_b = {
            "workspace_key": key_b,
            "workspace": "/work/proj-b",
            "label": "proj-b",
            "created_at": "2026-05-02T00:00:00.000+00:00",
            "persisted": True,
            "sessions": [
                {
                    "id": "sess_b1",
                    "title": "B 历史会话",
                    "workspace": "/work/proj-b",
                    "updated_at": "2026-05-03T00:00:00.000+00:00",
                }
            ],
        }
        proj_a = {
            "workspace_key": key_a,
            "workspace": "/work/proj-a",
            "label": "proj-a",
            "created_at": "2026-05-01T00:00:00.000+00:00",
            "persisted": True,
            "sessions": [],
        }
        return {
            "workspace": "/work/proj-a",
            "default_workspace": "/work/proj-a",
            "active_project_key": key_a,
            "projects": [proj_b, proj_a],
            "workspace_groups": [proj_b],
            "sessions": proj_b["sessions"],
            "session": {
                "id": "draft_a",
                "title": "新任务",
                "has_content": False,
                "workspace": "/work/proj-a",
                "transcript": [],
            },
            "task": None,
            "running": False,
            "running_sessions": [],
        }

    def test_name_caret_and_project_new_session_are_separate_controls(self) -> None:
        run_app_js_scenario(
            r"""
            const initialProjects = [
              {
                workspace_key: "/work/proj-b", workspace: "/work/proj-b", label: "proj-b",
                persisted: true,
                sessions: [{ id: "sess_b1", title: "B 历史会话", workspace: "/work/proj-b", updated_at: "2026-05-03T00:00:00.000Z" }],
              },
              {
                workspace_key: "/work/proj-a", workspace: "/work/proj-a", label: "proj-a",
                persisted: true, sessions: [],
              },
            ];
            const groups = () => Array.from(h.doc.querySelectorAll(".ws-group"));
            const heads = () => Array.from(h.doc.querySelectorAll(".ws-group-head"));
            h.assert.strictEqual(heads().length, 2, "侧栏必须渲染 projects（含 0 会话空项目）");
            let groupA = groups()[1];
            const groupB = groups()[0];
            h.assert.strictEqual(groupA.dataset.workspaceKey, "/work/proj-a");
            const openA = groupA.querySelector(".ws-group-open");
            const caretA = groupA.querySelector(".ws-group-caret");
            const newA = groupA.querySelector(".ws-group-new");
            const newB = groupB.querySelector(".ws-group-new");
            for (const control of [openA, caretA, newA, newB]) {
              h.assert.ok(control && control.tagName === "BUTTON", "名称、箭头与新建会话必须是独立 button");
            }
            for (const btn of groupA.querySelectorAll("button")) {
              h.assert.strictEqual(btn.querySelectorAll("button").length, 0, "禁止嵌套 button");
            }
            h.assert.strictEqual(groupA.querySelector(".ws-group-count").textContent, "0");
            h.assert.ok(groupA.querySelector(".ws-group-empty"), "空项目必须有空态提示");
            h.assert.ok(groupA.querySelector(".ws-group-empty").textContent.includes("0 个会话"));
            h.assert.ok(heads()[1].classList.contains("current"), "active_project_key 对应项目高亮");
            h.assert.ok(!heads()[0].classList.contains("current"));

            let selectCalls = 0;
            let selectBody = null;
            let newSessionCalls = 0;
            let newSessionBody = null;
            h.setRoute("POST /api/projects/select", (url, options) => {
              selectCalls += 1;
              selectBody = JSON.parse(String(options.body || "{}"));
              const key = selectBody.workspace_key || "/work/proj-b";
              const ws = key === "/work/proj-b" ? "/work/proj-b" : "/work/proj-a";
              return {
                ok: true,
                ...h.makeBaseState({
                  active_project_key: key,
                  workspace: ws,
                  projects: initialProjects,
                  workspace_groups: [initialProjects[0]],
                  session: { id: "draft_sel_" + selectCalls, title: "新任务", has_content: false, workspace: ws, transcript: [] },
                }),
              };
            });
            h.setRoute("POST /api/session/new", (url, options) => {
              newSessionCalls += 1;
              newSessionBody = JSON.parse(String(options.body || "{}"));
              const ws = newSessionBody.workspace || "";
              return {
                ok: true,
                ...h.makeBaseState({
                  active_project_key: ws === "/work/proj-b" ? "/work/proj-b" : "/work/proj-a",
                  workspace: ws,
                  projects: initialProjects,
                  workspace_groups: [initialProjects[0]],
                  session: { id: "draft_new_" + newSessionCalls, title: "新任务", has_content: false, workspace: ws, transcript: [] },
                }),
              };
            });

            h.clickElement(caretA);
            h.assert.ok(groupA.classList.contains("collapsed"), "点击箭头只折叠项目");
            h.assert.strictEqual(selectCalls, 0, "折叠不得触发项目选择");
            h.assert.strictEqual(newSessionCalls, 0);
            h.clickElement(caretA);
            h.assert.ok(!groupA.classList.contains("collapsed"), "再次点击箭头展开项目");

            h.clickElement(caretA);
            h.clickElement(groupB.querySelector(".ws-group-name"));
            await h.flushMicrotasks();
            h.assert.strictEqual(selectCalls, 1, "点击项目名称区域必须调用项目选择接口");
            h.assert.strictEqual(selectBody.workspace_key, "/work/proj-b");
            groupA = groups()[1];
            h.assert.ok(groupA.classList.contains("collapsed"), "打开项目 B 不得改变项目 A 的折叠状态");
            h.assert.strictEqual(h.doc.getElementById("workspace").value, "/work/proj-b", "选择项目后当前工作目录切换到 B");

            const liveNewB = groups()[0].querySelector(".ws-group-new");
            h.clickElement(liveNewB);
            h.clickElement(liveNewB);
            await h.flushMicrotasks();
            h.assert.strictEqual(newSessionCalls, 1, "项目内新建会话连点只发送一次请求");
            h.assert.strictEqual(newSessionBody.workspace, "/work/proj-b", "项目内新建会话绑定该项目 workspace");
            h.assert.strictEqual(h.doc.getElementById("workspace").value, "/work/proj-b");

            h.clickElement(h.doc.getElementById("newTask"));
            h.clickElement(h.doc.getElementById("newTask"));
            await h.flushMicrotasks();
            h.assert.strictEqual(newSessionCalls, 2, "全局新建会话连点防重复");
            h.assert.strictEqual(newSessionBody.workspace, "/work/proj-b", "全局新建会话绑定当前选中项目 B");
            """,
            initial_state=self._projects_state(),
        )

    def test_add_project_posts_then_selects_and_recent_list_prioritizes_persisted(self) -> None:
        state = self._projects_state()
        run_app_js_scenario(
            r"""
            const order = [];
            const serverProjects = [
              { workspace_key: "/work/proj-a", workspace: "/work/proj-a", label: "proj-a", persisted: true, created_at: "2026-05-01T00:00:00Z", sessions: [] },
            ];
            let addCalls = 0;
            let selectCalls = 0;
            let releaseAdd = null;
            h.setRoute("POST /api/projects", (url, options) => {
              addCalls += 1;
              const body = JSON.parse(String(options.body || "{}"));
              const project = {
                workspace_key: body.workspace, workspace: body.workspace, label: "new-project",
                persisted: true, created_at: "2026-05-04T00:00:00Z", sessions: [],
              };
              return new Promise((resolve) => {
                releaseAdd = () => {
                  order.push("add");
                  if (!serverProjects.some((p) => p.workspace_key === project.workspace_key)) {
                    serverProjects.unshift(project);
                  }
                  resolve({ ok: true, project, projects: serverProjects.slice() });
                };
              });
            });
            h.setRoute("POST /api/projects/select", (url, options) => {
              selectCalls += 1;
              order.push("select");
              const body = JSON.parse(String(options.body || "{}"));
              const project = serverProjects.find((p) => p.workspace_key === body.workspace_key) || serverProjects[0];
              return {
                ok: true,
                ...h.makeBaseState({
                  active_project_key: project.workspace_key,
                  workspace: project.workspace,
                  projects: serverProjects.slice(),
                  workspace_groups: [],
                  session: { id: "draft_added", title: "新任务", has_content: false, workspace: project.workspace, transcript: [] },
                }),
              };
            });

            const input = h.doc.getElementById("workspace");
            input.value = "/work/new-project";
            const applyBtn = h.doc.getElementById("applyWorkspaceBtn");
            h.clickElement(applyBtn);
            h.clickElement(applyBtn);
            for (let i = 0; i < 4; i += 1) await Promise.resolve();
            h.assert.strictEqual(addCalls, 1, "添加路径连点不得重复 POST /api/projects");
            h.assert.strictEqual(typeof releaseAdd, "function", "添加项目请求已在途");
            releaseAdd();
            for (let i = 0; i < 10; i += 1) await Promise.resolve();
            await h.flushMicrotasks();
            h.assert.deepStrictEqual(order, ["add", "select"], "必须先 POST /api/projects 再选择项目");
            h.assert.strictEqual(selectCalls, 1);
            h.assert.strictEqual(input.value, "/work/new-project", "进入新项目草稿并绑定其工作目录");
            const rows = Array.from(h.doc.querySelectorAll(".ws-group"));
            h.assert.ok(rows.some((row) => row.dataset.workspaceKey === "/work/new-project"), "新项目立即出现在侧栏");

            h.localStorageStub.setItem("myagent.recent_workspaces", JSON.stringify([
              "/work/local-only", "/work/proj-a",
            ]));
            h.clickElement(h.doc.getElementById("workspaceChip"));
            const recentTitles = Array.from(h.doc.querySelectorAll("#workspaceRecentList .ws-item")).map((el) => el.title);
            h.assert.ok(recentTitles.includes("/work/local-only"), "localStorage 最近目录作为兼容补充保留");
            h.assert.ok(
              recentTitles.indexOf("/work/new-project") < recentTitles.indexOf("/work/local-only"),
              "持久化项目排在 localStorage 兼容记录之前",
            );
            h.assert.ok(
              recentTitles.indexOf("/work/proj-a") < recentTitles.indexOf("/work/local-only"),
              "所有持久化项目均优先于 localStorage 记录",
            );
            """,
            initial_state=state,
        )


if __name__ == "__main__":
    unittest.main()
