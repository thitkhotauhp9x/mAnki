import json
import sys
from types import SimpleNamespace

import pytest

from manki_translation.cli import build_parser
from manki_translation.local_translator import LocalQwenTranslator, _extract_json


def test_extract_json_from_plain_text():
    assert _extract_json('{"meaning_vi":"ngân hàng","needs_review":false}') == {
        "meaning_vi": "ngân hàng",
        "needs_review": False,
    }


def test_extract_json_from_markdown_fence():
    assert _extract_json('```json\n{"meaning_vi":"bờ sông"}\n```') == {
        "meaning_vi": "bờ sông"
    }


def test_extract_json_rejects_non_json():
    with pytest.raises(ValueError, match="JSON object"):
        _extract_json("Không có JSON")


def test_local_cli_does_not_require_api_key_argument():
    args = build_parser().parse_args([
        "translate", "--backend", "local", "--input-json", "source.json", "--limit", "3"
    ])
    assert args.backend == "local"
    assert args.limit == 3


def test_local_translator_uses_context_and_validates_output(monkeypatch):
    captured = {}

    class FakeTensor:
        shape = (1, 10)

        def __getitem__(self, key):
            return self

    class FakeTokenizer:
        eos_token_id = 0

        def apply_chat_template(self, messages, **kwargs):
            captured["messages"] = messages
            return "prompt"

        def __call__(self, prompt, **kwargs):
            return {"input_ids": FakeTensor()}

        def decode(self, generated, **kwargs):
            return json.dumps({
                "meaning_vi": "bờ sông",
                "needs_review": False,
                "review_reason": None,
            })

    class FakeModel:
        def to(self, device):
            return self

        def eval(self):
            return self

        def generate(self, **kwargs):
            return [FakeTensor()]

    class FakeTorch:
        float32 = "float32"

        @staticmethod
        def set_num_threads(count):
            captured["threads"] = count

        @staticmethod
        def inference_mode():
            class Context:
                def __enter__(self): return None
                def __exit__(self, *args): return False
            return Context()

    fake_transformers = SimpleNamespace(
        AutoModelForCausalLM=SimpleNamespace(from_pretrained=lambda *a, **k: FakeModel()),
        AutoTokenizer=SimpleNamespace(from_pretrained=lambda *a, **k: FakeTokenizer()),
    )
    monkeypatch.setitem(sys.modules, "torch", FakeTorch)
    monkeypatch.setitem(sys.modules, "transformers", fake_transformers)

    translator = LocalQwenTranslator(model="fake-model", torch_threads=1)
    result = translator.translate_one({
        "word": "bank",
        "definition_en": "the land along the side of a river",
        "example_sentence_en": "They walked along the bank.",
        "part_of_speech": "noun",
        "topic": "Geography",
        "category": "Rivers",
        "cefr_level": "B1",
    })

    user_prompt = captured["messages"][1]["content"]
    assert '"topic": "Geography"' in user_prompt
    assert '"category": "Rivers"' in user_prompt
    assert '"definition_en": "the land along the side of a river"' in user_prompt
    assert '"example_sentence_en": "They walked along the bank."' in user_prompt
    assert result["meaning_vi"] == "bờ sông"
    assert result["translation_provider"] == "local"
    assert result["translation_status"] == "translated_unreviewed"
    assert captured["threads"] == 1


def test_local_translator_rejects_invalid_meaning(monkeypatch):
    class FakeTensor:
        shape = (1, 1)
        def __getitem__(self, key): return self

    class FakeTokenizer:
        eos_token_id = 0
        def apply_chat_template(self, *a, **k): return "prompt"
        def __call__(self, *a, **k): return {"input_ids": FakeTensor()}
        def decode(self, *a, **k):
            return '{"meaning_vi":" ","needs_review":false}'

    class FakeModel:
        def to(self, device): return self
        def eval(self): return self
        def generate(self, **kwargs): return [FakeTensor()]

    class FakeTorch:
        float32 = "float32"

        @staticmethod
        def set_num_threads(count): pass
        @staticmethod
        def inference_mode():
            class Context:
                def __enter__(self): return None
                def __exit__(self, *args): return False
            return Context()

    monkeypatch.setitem(sys.modules, "torch", FakeTorch)
    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(
        AutoModelForCausalLM=SimpleNamespace(from_pretrained=lambda *a, **k: FakeModel()),
        AutoTokenizer=SimpleNamespace(from_pretrained=lambda *a, **k: FakeTokenizer()),
    ))
    translator = LocalQwenTranslator(model="fake-model")
    with pytest.raises(ValueError, match="empty or invalid meaning_vi"):
        translator.translate_one({"word": "bank"})

def test_local_translator_marks_missing_definition_for_review(monkeypatch):
    class FakeTensor:
        shape = (1, 1)
        def __getitem__(self, key): return self

    class FakeTokenizer:
        eos_token_id = 0
        def apply_chat_template(self, *a, **k): return "prompt"
        def __call__(self, *a, **k): return {"input_ids": FakeTensor()}
        def decode(self, *a, **k):
            return json.dumps({"meaning_vi": "nghĩa phỏng đoán", "needs_review": False})

    class FakeModel:
        def to(self, device): return self
        def eval(self): return self
        def generate(self, **kwargs): return [FakeTensor()]

    class FakeTorch:
        float32 = "float32"
        @staticmethod
        def set_num_threads(count): pass
        @staticmethod
        def inference_mode():
            class Context:
                def __enter__(self): return None
                def __exit__(self, *args): return False
            return Context()

    monkeypatch.setitem(sys.modules, "torch", FakeTorch)
    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(
        AutoModelForCausalLM=SimpleNamespace(from_pretrained=lambda *a, **k: FakeModel()),
        AutoTokenizer=SimpleNamespace(from_pretrained=lambda *a, **k: FakeTokenizer()),
    ))
    translator = LocalQwenTranslator(model="fake-model")
    result = translator.translate_one({"word": "baa", "part_of_speech": "noun"})
    assert result["translation_status"] == "needs_review"
    assert "Missing source dictionary definition" in result["translation_review_reason"]
