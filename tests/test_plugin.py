from __future__ import annotations

import importlib.util
import json
import struct
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
PLUGIN = ROOT / "plugins" / "botnest"


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def load_proxy():
    path = PLUGIN / "scripts" / "botnest_mcp_proxy.py"
    spec = importlib.util.spec_from_file_location("botnest_mcp_proxy", path)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        raise AssertionError(f"{path} is not a valid PNG")
    return struct.unpack(">II", data[16:24])


class PluginPackageTests(unittest.TestCase):
    def test_canonical_config_is_the_metadata_source_of_truth(self):
        config = load_json(ROOT / "botnest.plugin.json")
        manifest = load_json(PLUGIN / ".codex-plugin" / "plugin.json")
        self.assertEqual(manifest["name"], config["name"])
        self.assertEqual(manifest["version"], config["version"])
        self.assertEqual(manifest["description"], config["description"])
        self.assertEqual(manifest["license"], config["license"])

    def test_repository_contains_exactly_one_plugin(self):
        plugin_names = sorted(path.name for path in (ROOT / "plugins").iterdir() if path.is_dir())
        self.assertEqual(plugin_names, ["botnest"])

    def test_manifest_is_production_ready(self):
        config = load_json(ROOT / "botnest.plugin.json")
        manifest = load_json(PLUGIN / ".codex-plugin" / "plugin.json")
        self.assertEqual(manifest["name"], "botnest")
        self.assertRegex(manifest["version"], r"^\d+\.\d+\.\d+$")
        self.assertEqual(manifest["skills"], "./skills/")
        self.assertEqual(manifest["mcpServers"], "./.mcp.json")
        self.assertEqual(
            manifest["repository"],
            "https://github.com/botnest-app/botnest-plugin",
        )
        interface = manifest["interface"]
        self.assertLessEqual(len(interface["defaultPrompt"]), 3)
        self.assertTrue(all(len(prompt) <= 128 for prompt in interface["defaultPrompt"]))
        self.assertEqual(interface["websiteURL"], "https://botnest.app/")
        self.assertEqual(
            interface["privacyPolicyURL"],
            "https://botnest.app/legal/privacy/",
        )
        self.assertEqual(
            interface["termsOfServiceURL"],
            "https://botnest.app/legal/offer/",
        )
        self.assertEqual(
            config["legal"]["support_url"],
            "https://botnest.app/support/",
        )

    def test_marketplace_is_standalone(self):
        marketplace = load_json(ROOT / ".agents" / "plugins" / "marketplace.json")
        self.assertEqual(marketplace["name"], "botnest")
        self.assertEqual(marketplace["interface"]["displayName"], "botnest")
        self.assertEqual(len(marketplace["plugins"]), 1)
        entry = marketplace["plugins"][0]
        self.assertEqual(entry["name"], "botnest")
        self.assertEqual(entry["source"]["path"], "./plugins/botnest")
        self.assertEqual(entry["policy"]["installation"], "AVAILABLE")
        self.assertEqual(entry["policy"]["authentication"], "ON_INSTALL")

    def test_brand_assets_are_valid_square_pngs(self):
        assets = {
            "assets/logo.png": 256,
            "assets/logo-dark.png": 256,
            "assets/icon.png": 48,
            "assets/icon-dark.png": 48,
        }
        for relative_path, minimum_size in assets.items():
            path = PLUGIN / relative_path
            width, height = png_size(path)
            self.assertEqual(width, height)
            self.assertGreaterEqual(width, minimum_size)
            self.assertLessEqual(width, 4096)
            self.assertLessEqual(path.stat().st_size, 5 * 1024 * 1024)

    def test_bundle_has_no_stage_or_lmn_tools_references(self):
        forbidden = ("stage.botnest.app", "codex-lmn-tools", "LMN Tools")
        for path in PLUGIN.rglob("*"):
            if not path.is_file() or path.suffix in {
                ".png",
                ".jpg",
                ".jpeg",
                ".webp",
                ".pyc",
            }:
                continue
            text = path.read_text(encoding="utf-8")
            for value in forbidden:
                self.assertNotIn(value, text, f"{value!r} found in {path}")

    def test_retired_platforms_are_absent_from_current_sources(self):
        ignored_parts = {".git", "dist", "__pycache__"}
        retired_names = ("al" + "ice", "gr" + "ok")
        for path in ROOT.rglob("*"):
            if (
                not path.is_file()
                or any(part in ignored_parts for part in path.parts)
                or path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".pyc"}
            ):
                continue
            text = path.read_text(encoding="utf-8").lower()
            for retired_name in retired_names:
                self.assertNotIn(
                    retired_name,
                    text,
                    f"retired platform reference found in {path}",
                )

    def test_skill_frontmatter_and_core_safety_rules(self):
        skill = (PLUGIN / "skills" / "create-telegram-bot" / "SKILL.md").read_text(
            encoding="utf-8"
        )
        self.assertTrue(skill.startswith("---\nname: create-telegram-bot\n"))
        self.assertIn("Never ask the user to paste a Telegram bot token", skill)
        self.assertIn("explicitly asks to publish", skill)
        self.assertIn("get_telegram_bot_diagnostics", skill)
        self.assertIn("avatar_base64", skill)
        self.assertIn("avatar_path", skill)
        self.assertIn("## Telegram administration", skill)
        self.assertIn("`telegram_member`", skill)
        self.assertIn("`telegram_chat`", skill)
        self.assertIn("`telegram_message`", skill)
        self.assertIn("`telegram_topic`", skill)
        self.assertIn("`join_request`", skill)
        self.assertIn("Use `kick`", skill)
        self.assertIn("`${message.photo_file_id}`", skill)
        self.assertNotIn("return to Codex", skill)
        self.assertNotIn("The local bridge exchanges", skill)

    def test_store_skill_archive_has_one_top_level_skill(self):
        build_script = ROOT / "scripts" / "build_package.py"
        module_spec = importlib.util.spec_from_file_location(
            "build_package", build_script
        )
        module = importlib.util.module_from_spec(module_spec)
        assert module_spec and module_spec.loader
        module_spec.loader.exec_module(module)
        with TemporaryDirectory() as directory:
            output = Path(directory) / "create-telegram-bot-skill.zip"
            skill = PLUGIN / "skills" / "create-telegram-bot"
            module.write_archive(output, skill, [skill / "SKILL.md"])
            with ZipFile(output) as archive:
                self.assertEqual(
                    archive.namelist(),
                    ["create-telegram-bot/SKILL.md"],
                )

    def test_submission_json_has_complete_disclosed_reviewer_cases(self):
        submission = load_json(ROOT / "chatgpt-app-submission.json")
        self.assertEqual(
            submission["$schema"],
            "https://developers.openai.com/apps-sdk/schemas/chatgpt-app-submission.v1.json",
        )
        self.assertEqual(len(submission["test_cases"]), 9)
        self.assertEqual(len(submission["negative_test_cases"]), 3)
        serialized = json.dumps(submission)
        self.assertIn("Review Sandbox", serialized)
        self.assertIn("telegram_published=false", serialized)
        covered = {name.strip() for case in submission["test_cases"] for name in case["tools_triggered"].split(",")}
        self.assertEqual(covered, set(submission["tools"]))
        self.assertFalse(any("\u0400" <= char <= "\u04ff" for char in serialized))
        self.assertNotIn("OPENAI_REVIEW_PASSWORD", serialized)
        self.assertNotIn("bot_token", serialized.lower())


class McpBridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proxy = load_proxy()

    def test_sticker_resource_is_fixed_and_requires_connection(self):
        from unittest.mock import patch

        def rpc(method, **params):
            return self.proxy.dispatch(dict(jsonrpc="2.0", id=1, method=method, params=params))

        self.assertIn("resources", rpc("initialize")["result"]["capabilities"])
        tool = next(t for t in rpc("tools/list")["result"]["tools"] if t["name"] == "preview_asset")
        uri = tool["_meta"]["ui"]["resourceUri"]
        view, = rpc("resources/list")["result"]["resources"]
        self.assertEqual(view["uri"], uri)
        self.assertEqual(view["mimeType"], "text/html;profile=mcp-app")
        with patch.object(self.proxy, "_access_or_authorization", return_value=(None, None, True)):
            self.assertEqual(rpc("resources/read", uri=uri)["error"]["code"], -32001)
            self.assertEqual(rpc("resources/read", uri="file:///test")["error"]["code"], -32002)
        with patch.object(self.proxy, "_access_or_authorization", return_value=("ok", None, None)), patch.object(
            self.proxy, "_post_mcp", return_value={"result": {"contents": [view]}}
        ):
            self.assertEqual(rpc("resources/read", uri=uri)["result"]["contents"], [view])
            view["uri"] = "file:///test"
            self.assertIn("error", rpc("resources/read", uri=uri))

    def test_bridge_targets_production(self):
        expected_version = load_json(ROOT / "botnest.plugin.json")["version"]
        self.assertEqual(self.proxy.BASE_URL, "https://botnest.app")
        self.assertEqual(self.proxy.MCP_URL, "https://botnest.app/mcp")
        self.assertEqual(self.proxy.PLUGIN_VERSION, expected_version)
        self.assertEqual(
            self.proxy.USER_AGENT,
            f"BotNest-Plugin/{expected_version}",
        )

    def test_bridge_has_explicit_nested_argument_schemas(self):
        tools = {tool["name"]: tool for tool in self.proxy.REMOTE_TOOLS}
        flow = tools["prepare_telegram_bot"]["inputSchema"]["properties"]["flow"]
        self.assertIn("blocks", flow["properties"])
        item = flow["properties"]["blocks"]["items"]["properties"]
        self.assertEqual(item["kind"]["type"], "string")
        self.assertEqual(item["config"]["type"], "object")
        self.assertIn("asset_path", tools["upload_asset"]["inputSchema"]["properties"])
        profile = tools["update_telegram_bot_profile"]["inputSchema"]["properties"]
        self.assertEqual(profile["commands"]["items"]["required"], ["command", "description"])
        self.assertIn("type", profile["menu_button"]["required"])
        self.assertIn("avatar_path", profile)

    def test_mcp_manifest_uses_the_production_bridge(self):
        config = load_json(PLUGIN / ".mcp.json")
        self.assertEqual(list(config["mcpServers"]), ["botnest"])
        server = config["mcpServers"]["botnest"]
        self.assertEqual(server["command"], "python3")
        self.assertEqual(server["args"], ["./scripts/botnest_mcp_proxy.py"])
        self.assertNotIn("url", server)

    def test_every_tool_has_review_annotations_and_output_schema(self):
        response = self.proxy.dispatch(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
        )
        tools = response["result"]["tools"]
        expected_annotations = {
            "connect_botnest": (False, False, True),
            "get_flow_builder_context": (True, False, False),
            "prepare_telegram_bot": (False, False, False),
            "get_bot_creation_status": (True, False, False),
            "list_bots": (True, False, False),
            "get_telegram_bot_diagnostics": (True, False, False),
            "publish_telegram_bot": (False, False, True),
            "update_telegram_bot": (False, True, True),
            "get_telegram_bot_profile": (False, False, False),
            "update_telegram_bot_profile": (False, True, True),
            "get_bot_dashboard": (True, False, True),
            "update_bot_dashboard": (False, True, True),
            "get_block_schema": (True, False, True),
            "validate_flow": (True, False, True),
            "list_assets": (True, False, True),
            "upload_asset": (False, True, True),
            "preview_asset": (True, False, True),
        }
        for tool in load_json(PLUGIN / "assets" / "agent-tools.json"):
            annotation = tool["annotations"]
            expected_annotations[tool["name"]] = tuple(
                annotation[name] for name in ("readOnlyHint", "destructiveHint", "openWorldHint")
            )
        self.assertEqual({tool["name"] for tool in tools}, set(expected_annotations))
        for tool in tools:
            self.assertEqual(tool["inputSchema"]["type"], "object")
            self.assertEqual(tool["outputSchema"]["type"], "object")
            annotations = tool["annotations"]
            for name in ("readOnlyHint", "destructiveHint", "openWorldHint"):
                self.assertIs(type(annotations[name]), bool, f"{tool['name']}.{name}")
            self.assertEqual(
                (
                    annotations["readOnlyHint"],
                    annotations["destructiveHint"],
                    annotations["openWorldHint"],
                ),
                expected_annotations[tool["name"]],
            )

    def test_manifest_and_skill_paths_exist(self):
        manifest = load_json(PLUGIN / ".codex-plugin" / "plugin.json")
        self.assertTrue((PLUGIN / manifest["skills"]).is_dir())
        self.assertTrue((PLUGIN / manifest["mcpServers"]).is_file())


if __name__ == "__main__":
    unittest.main()
