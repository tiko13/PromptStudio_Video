from pathlib import Path
import tempfile
import json
import unittest
from unittest.mock import patch

from video.compiler import compile_prompt
from video.director import build_provider_messages
from video.vocabulary import shared_rules
from test_compiler import base_document


class ForbiddenWordsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "forbidden_words.json"
        patcher = patch.object(shared_rules(), "CONFIG_PATH", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def save(self, name, replacement="", **options):
        self.path.write_text(json.dumps({"version": 1, "items": [{"name": name, "replacement": replacement, **options}]}), encoding="utf-8")

    def test_shared_configuration_directory(self):
        expected = (Path(__file__).resolve().parents[2] / "ComfyUI_PromptStudio").resolve() / "config" / "user"
        self.assertEqual(shared_rules()._preset_storage.USER_DIR, expected)

    def test_image_rules_leave_video_document_override_and_director_alone(self):
        document = base_document()
        expected = compile_prompt(document)
        for word, replacement in (("cinematic", "filmic"), ("cinematic", ""), ("Shot", "Scene")):
            self.save(word, replacement)
            self.assertEqual(compile_prompt(document), expected)
            self.assertEqual(compile_prompt(base_document(prompt_override="CINEMATIC street")), "CINEMATIC street")
            messages, _ = build_provider_messages({"document": document, "scope": "project",
                "messages": [{"role": "user", "text": "Revise the style"}]})
            self.assertNotIn("Forbidden words", messages[0]["content"])
