"""Additional local backend edge-case coverage without loading model weights."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

import manki_translation.local_translator as local


class FakeTensor:
    shape = (1, 4)

    def __getitem__(self, _key):
        return self


class FakeTorch:
    float32 = "float32"

    def __init__(self):
        self.threads = None

    def set_num_threads(self, value):
        self.threads = value

    @staticmethod
    def inference_mode():
        class Context:
            def __enter__(self):
                return None

            def __exit__(self, *_args):
                return False
        return Context()


class FakeTokenizer:
    eos_token_id = 0

    def __init__(self, response):
        self.response = response

    def apply_chat_template(self, *_args, **_kwargs):
        return "prompt"

    def __call__(self, *_args, **_kwargs):
        return {"input_ids": FakeTensor()}

    def decode(self, *_args, **_kwargs):
        return self.response


class FakeModel:
    def to(self, device):
        assert device == "cpu"
        return self

    def eval(self):
        return self

    def generate(self, **_kwargs):
        return [FakeTensor()]


def _translator(monkeypatch, response, **kwargs):
    torch = FakeTorch()
    modules = {
        "torch": torch,
        "transformers": SimpleNamespace(),
    }
    monkeypatch.setattr(local.importlib, "import_module", lambda name: modules[name])
    instance = local.LocalQwenTranslator(
        tokenizer=FakeTokenizer(response),
        model_instance=FakeModel(),
        **kwargs,
    )
    return instance, torch


def test_extract_json_rejects_non_object_decoded_value(monkeypatch):
    monkeypatch.setattr(local.json, "loads", lambda _value: [])
    with pytest.raises(ValueError, match="must be a JSON object"):
        local._extract_json("{anything}")


def test_constructor_reports_missing_local_dependencies(monkeypatch):
    def missing(_name):
        raise ImportError("missing dependency")

    monkeypatch.setattr(local.importlib, "import_module", missing)
    with pytest.raises(RuntimeError, match="Install the local extra"):
        local.LocalQwenTranslator()


def test_constructor_uses_environment_default_and_clamps_thread_count(monkeypatch):
    torch = FakeTorch()
    modules = {
        "torch": torch,
        "transformers": SimpleNamespace(),
    }
    monkeypatch.setenv("LOCAL_TRANSLATION_MODEL", "env-model")
    monkeypatch.setenv("LOCAL_TORCH_THREADS", "0")
    monkeypatch.setattr(local.importlib, "import_module", lambda name: modules[name])
    translator = local.LocalQwenTranslator(
        torch_threads=-3,
        tokenizer=FakeTokenizer('{"meaning_vi":"x"}'),
        model_instance=FakeModel(),
    )
    assert translator.model == "env-model"
    assert torch.threads == 1


def test_close_releases_model_and_tokenizer(monkeypatch):
    translator, _torch = _translator(monkeypatch, '{"meaning_vi":"x"}')
    translator.close()
    assert translator.model_instance is None
    assert translator.tokenizer is None


def test_translate_one_rejects_missing_word(monkeypatch):
    translator, _torch = _translator(monkeypatch, '{"meaning_vi":"x"}')
    with pytest.raises(ValueError, match="Missing required source field"):
        translator.translate_one({"word": " "})


@pytest.mark.parametrize(
    ("response", "message"),
    [
        ('{"meaning_vi":"x","needs_review":"yes"}', "needs_review must be boolean"),
        ('{"meaning_vi":"x","review_reason":42}', "review_reason must be a string or null"),
    ],
)
def test_translate_one_rejects_invalid_review_metadata(monkeypatch, response, message):
    translator, _torch = _translator(monkeypatch, response)
    with pytest.raises(ValueError, match=message):
        translator.translate_one({"word": "bank"})


def test_translate_one_defaults_review_flag_and_keeps_null_reason(monkeypatch):
    translator, torch = _translator(monkeypatch, '{"meaning_vi":"  ngân hàng  "}')
    result = translator.translate_one({"word": "bank"})
    assert result["meaning_vi"] == "ngân hàng"
    assert result["translation_status"] == "translated_unreviewed"
    assert result["translation_review_reason"] is None
    assert torch.threads == 2
