import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lqa.agent import Agent, gateway_executable
from lqa.codex_runtime import prepare_codex, installation
from lqa.gateway import MANAGED_PROVIDER, gateway_credentials, gateway_models, protect_key
from lqa.store import Store


class CustomGateway(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.base = "https://gateway.example.invalid/v1"

    def test_models_parse_capabilities_and_hide_explicitly_text_only_routes(self):
        source = {"models": [
            {"slug": "demo/vision", "input_modalities": ["text", "image"],
             "supported_reasoning_levels": [{"effort": "xhigh"}]},
            {"slug": "demo/plain"},
            {"slug": "demo/text", "input_modalities": ["text"]},
        ]}
        with patch("lqa.gateway.urllib.request.build_opener") as opener:
            opener.return_value.open.return_value = io.BytesIO(json.dumps(source).encode())
            models = gateway_models(self.base, "synthetic-token")
        self.assertEqual([(row["id"], row["levels"]) for row in models],
                         [("demo/vision", ["xhigh"]), ("demo/plain", None)])
        request = opener.return_value.open.call_args.args[0]
        self.assertEqual(request.full_url, self.base + "/models")
        self.assertEqual(request.get_header("Authorization"), "Bearer synthetic-token")

    def test_gateway_runtime_prefers_local_then_cache(self):
        local = str(self.root / "local.exe")
        cached = self.root / "cache.exe"
        with patch("lqa.agent.codex_executable", return_value=local) as installed, \
                patch("lqa.agent.installed_codex", return_value=cached) as cache:
            self.assertEqual(gateway_executable(self.root), (local, "local"))
            cache.assert_not_called()
            installed.return_value = None
            self.assertEqual(gateway_executable(self.root), (str(cached), "cached"))
            cache.return_value = None
            self.assertEqual(gateway_executable(self.root), (None, "download"))

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI")
    def test_failed_test_cannot_replace_settings_or_record_credentials(self):
        store = Store(self.root)
        agent = Agent(store)
        original = store.config_path.read_bytes()
        form = dict(baseUrl=self.base, apiKey="synthetic-token", analysisModel="demo/vision", reasoningEffort="")
        with patch("lqa.agent.prepare_codex", return_value=self.root / "codex.exe"), \
                patch("lqa.agent.review", side_effect=RuntimeError("Synthetic failure for synthetic-token")):
            with self.assertRaisesRegex(ValueError, "合成截图测试失败") as error:
                agent.connect_gateway(form)
        self.assertNotIn("synthetic-token", str(error.exception))
        self.assertEqual(store.config_path.read_bytes(), original)

        local = str(self.root / "codex.exe")
        with patch("lqa.agent.codex_executable", return_value=local), \
                patch("lqa.agent.prepare_codex", side_effect=AssertionError("The installed CLI should be used")), \
                patch("lqa.agent.review", return_value={"summary": "test", "issues": []}) as review:
            agent.connect_gateway(form)
        self.assertEqual(review.call_args.args[0], local)
        cfg = Store(self.root).config
        self.assertEqual(cfg["modelProvider"], MANAGED_PROVIDER)
        self.assertTrue(cfg["agent"])
        self.assertEqual(cfg["reasoningEffort"], "")
        self.assertNotIn(b"synthetic-token", store.config_path.read_bytes())
        self.assertFalse(store.shots)
        self.assertEqual(gateway_credentials({"baseUrl": self.base}, cfg["customGateway"]), (self.base, "synthetic-token"))

    def test_gateway_probe_timeout_has_a_separate_message(self):
        agent = Agent(Store(self.root))
        form = dict(baseUrl=self.base, apiKey="synthetic-token", analysisModel="demo/vision", reasoningEffort="")
        timeout = subprocess.TimeoutExpired(["codex", "fixture-directory"], 240)
        with patch("lqa.agent.gateway_executable", return_value=("codex", "local")), \
                patch("lqa.agent.run_review_cli", side_effect=timeout) as cli, \
                self.assertRaisesRegex(ValueError, "网关测试在 4 分钟内没有返回结果") as error:
            agent.connect_gateway(form)
        self.assertEqual(cli.call_args.kwargs["timeout"], 240)
        self.assertNotIn("fixture-directory", str(error.exception))
        self.assertFalse(agent.store.config["agent"])

    @unittest.skipUnless(os.name == "nt", "Windows DPAPI")
    def test_saved_key_is_only_reused_at_its_original_address(self):
        saved = dict(baseUrl=self.base, key=protect_key("synthetic-token"))
        self.assertEqual(gateway_credentials({"baseUrl": self.base + "/"}, saved), (self.base, "synthetic-token"))
        with self.assertRaisesRegex(ValueError, "API Key"):
            gateway_credentials({"baseUrl": self.base + "/other"}, saved)
        with self.assertRaisesRegex(ValueError, "Base URL"):
            gateway_credentials({"baseUrl": self.base + "/responses"}, saved)

    @unittest.skipUnless(os.name == "nt", "Windows runtime")
    def test_rejected_download_never_publishes_a_partial_installation(self):
        with patch("lqa.codex_runtime.platform.machine", return_value="AMD64"), \
                patch("lqa.codex_runtime.RUNTIME_BYTES", 4), \
                patch("lqa.codex_runtime.urllib.request.urlopen", return_value=io.BytesIO(b"fake")):
            with self.assertRaisesRegex(ValueError, "校验失败"):
                prepare_codex(self.root)
        self.assertFalse(installation(self.root).exists())
        self.assertFalse(list(installation(self.root).parent.iterdir()))
