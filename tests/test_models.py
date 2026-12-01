import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lqa.agent import Agent, analyze, check_login
from lqa.models import DEFAULT_MODEL, model_options
from lqa.store import Store
from tests.test_workflow import png


class LocalModelSelection(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        env = patch.dict(os.environ, {"CODEX_HOME": folder.name, "EXAMPLE_LQA_KEY": "test-only"})
        env.start()
        self.addCleanup(env.stop)
        self.config = self.root / "config.toml"
        self.config.write_text('model = "group-a/vision"\nmodel_catalog_json = "catalog.json"\n'
                               '[model_providers.example]\nname = "Example"\nenv_key = "EXAMPLE_LQA_KEY"\n'
                               'base_url="https://example.invalid/v1"\n', encoding="utf-8")
        self.rows = [{"slug": "group-a/vision", "display_name": "Vision", "input_modalities": ["text", "image"],
                      "supported_reasoning_levels": [{"effort": "low"}], "default_reasoning_level": "low"},
                     {"slug": "group-b/also-vision"}, {"slug": "skip", "visibility": "hide"},
                     {"slug": "group-c/text", "input_modalities": ["text"]}]
        (self.root / "catalog.json").write_text(json.dumps({"models": self.rows}), encoding="utf-8")

    def test_reads_each_machines_catalog_without_exposing_auth_or_hidden_models(self):
        options = model_options(None, "example")
        self.assertEqual(options["providers"], [{"id": "example", "name": "Example"}])
        self.assertEqual(options["defaultModel"], "group-a/vision")
        self.assertEqual([row["id"] for row in options["models"]], ["group-a/vision", "group-b/also-vision"])
        self.assertEqual(options["models"][0]["levels"], ["low"])
        for value in ("EXAMPLE_LQA_KEY", "test-only", "https://", "base_url"):
            self.assertNotIn(value, json.dumps(options))
        (self.root / "catalog.json").write_text('{"models":[{"slug":"new/vision"}]}')
        self.assertEqual(model_options(None)["models"][0]["id"], "new/vision")

    def test_custom_credentials_do_not_require_a_separate_openai_login(self):
        with patch("subprocess.run", side_effect=AssertionError("unexpected OpenAI login check")):
            self.assertEqual(check_login("codex", "example"), "gateway")
            with patch.dict(os.environ, {"EXAMPLE_LQA_KEY": ""}):
                self.assertEqual(check_login("codex", "example"), "route_key_missing")
            self.assertEqual(check_login("codex", "deleted"), "route_missing")

    def test_a_job_keeps_its_route_and_retry_uses_the_new_selection(self):
        store = Store(self.root / "data")
        agent = Agent(store)
        project = store.save_project({"name": "Example"})
        key = store.add(png([30, 60, 90]), "example.png", project)
        store.commit(dict(store.shots[key], reviewAfter=0))
        self.assertEqual(store.config["analysisModel"], DEFAULT_MODEL)
        agent.select_model("example", "group-a/vision", "low")
        shot, project = store.claim()
        agent.select_model("", "", "high")
        def run(args, **kwargs):
            (kwargs["cwd"] / "result.json").write_text('{"summary":"ok","issues":[]}')
            return subprocess.CompletedProcess(args, 0, stderr=b"")
        with patch("lqa.agent.run_review_cli", side_effect=run) as cli:
            report = analyze("codex", shot, project, store.folder(shot))
            args = cli.call_args.args[0]
            self.assertEqual(args[args.index("--model") + 1], "group-a/vision")
            self.assertIn('model_provider="example"', args)
            self.assertIn('model_reasoning_effort="low"', args)
            self.assertIn("--ephemeral", args)
            store.complete(key, shot["revision"], report)
            store.retry(key)
            shot, project = store.claim()
            analyze("codex", shot, project, store.folder(shot))
            args = cli.call_args.args[0]
            self.assertNotIn("--model", args)
            self.assertFalse(any(item.startswith("model_provider=") for item in args))
            self.assertEqual(Store(store.root).config["analysisModel"], "")
        with self.assertRaisesRegex(ValueError, "提供方"):
            agent.select_model("removed", "group-a/vision", "high")
        self.assertEqual(store.config["modelProvider"], "")
