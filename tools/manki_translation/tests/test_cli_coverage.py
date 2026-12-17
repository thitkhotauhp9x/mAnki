"""CLI entry-point validation and backend-selection coverage."""
from __future__ import annotations

import json

import pytest

import manki_translation.cli as cli


def _args(monkeypatch, *args):
    monkeypatch.setattr("sys.argv", ["manki-translation", "translate", *map(str, args)])


def test_cli_main_runs_local_backend_with_environment_defaults(tmp_path, monkeypatch, capsys):
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"entries": [{"word": "bank"}]}), encoding="utf-8")
    captured = {}

    class FakeLocal:
        def __init__(self, *, model=None):
            captured["backend"] = "local"
            captured["model"] = model

    monkeypatch.setenv("AI_BACKEND", "local")
    monkeypatch.setenv("LOCAL_TRANSLATION_MODEL", "local-model")
    monkeypatch.setattr(cli, "LocalQwenTranslator", FakeLocal)
    monkeypatch.setattr(cli, "load_dotenv", lambda: None)
    monkeypatch.setattr(cli, "translate_vocabulary", lambda *a, **k: {
        "translated_this_run": 1,
    })
    _args(monkeypatch, "--input-json", source)
    cli.main()

    assert captured == {"backend": "local", "model": None}
    assert json.loads(capsys.readouterr().out)["translated_this_run"] == 1


def test_cli_main_uses_openai_backend_and_explicit_options(tmp_path, monkeypatch):
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"entries": []}), encoding="utf-8")
    captured = {}

    class FakeOpenAI:
        def __init__(self, *, model=None, base_url=None):
            captured.update(model=model, base_url=base_url)

    def translate(source_path, output_path, translator, **kwargs):
        captured.update(output=output_path, options=kwargs, translator=translator)
        return {"ok": True}

    monkeypatch.setattr(cli, "OpenAITranslator", FakeOpenAI)
    monkeypatch.setattr(cli, "load_dotenv", lambda: None)
    monkeypatch.setattr(cli, "translate_vocabulary", translate)
    _args(
        monkeypatch, "--input-json", source, "--backend", "openai",
        "--model", "custom-model", "--base-url", "https://api.example.test",
        "--limit", "3", "--start-index", "2", "--retry-failed",
        "--checkpoint-interval", "5",
    )
    cli.main()

    assert captured["model"] == "custom-model"
    assert captured["base_url"] == "https://api.example.test"
    assert captured["output"].name == "vocabulary_translated.json"
    assert captured["options"] == {
        "limit": 3,
        "start_index": 2,
        "retry_failed": True,
        "checkpoint_interval": 5,
        "selected_source_row_ids": None,
    }


@pytest.mark.parametrize(
    ("options", "message"),
    [
        (("--limit", "-1"), "--limit must be >= 0"),
        (("--start-index", "-1"), "--start-index must be >= 0"),
        (("--checkpoint-interval", "0"), "--checkpoint-interval must be >= 1"),
    ],
)
def test_cli_main_rejects_negative_or_zero_numeric_options(
    tmp_path, monkeypatch, options, message
):
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"entries": []}), encoding="utf-8")
    _args(monkeypatch, "--input-json", source, *options)
    with pytest.raises(SystemExit):
        cli.main()


def test_cli_main_rejects_missing_input_file(tmp_path, monkeypatch):
    _args(monkeypatch, "--input-json", tmp_path / "missing.json")
    with pytest.raises(SystemExit):
        cli.main()


def test_cli_main_rejects_worker_index_combined_with_limit(tmp_path, monkeypatch):
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"entries": [{"word": "a"}]}), encoding="utf-8")
    _args(monkeypatch, "--input-json", source, "--worker-index", "0", "--limit", "1")
    with pytest.raises(SystemExit):
        cli.main()


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ("{", "Invalid worker input"),
        ("{}", "Invalid worker input"),
        ('{"entries": null}', "Invalid worker input"),
    ],
)
def test_cli_main_reports_invalid_worker_input(tmp_path, monkeypatch, payload, message):
    source = tmp_path / "source.json"
    source.write_text(payload, encoding="utf-8")
    _args(monkeypatch, "--input-json", source, "--worker-index", "0")
    with pytest.raises(SystemExit):
        cli.main()


def test_cli_main_rejects_out_of_range_worker_index(tmp_path, monkeypatch):
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"entries": [{"word": "a"}]}), encoding="utf-8")
    _args(monkeypatch, "--input-json", source, "--worker-index", "1")
    with pytest.raises(SystemExit):
        cli.main()


def test_parser_requires_translate_command_and_input_json():
    parser = cli.build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args([])
    with pytest.raises(SystemExit):
        parser.parse_args(["translate"])



def test_cli_worker_index_computes_two_entry_shard(tmp_path, monkeypatch):
    source = tmp_path / "source.json"
    source.write_text(json.dumps({
        "entries": [{"word": str(index)} for index in range(5)]
    }), encoding="utf-8")
    captured = {}

    class FakeLocal:
        def __init__(self, *, model=None):
            captured["model"] = model

    def translate(source_path, output_path, translator, **options):
        captured.update(options)
        return {"ok": True}

    monkeypatch.setattr(cli, "LocalQwenTranslator", FakeLocal)
    monkeypatch.setattr(cli, "load_dotenv", lambda: None)
    monkeypatch.setattr(cli, "translate_vocabulary", translate)
    _args(monkeypatch, "--input-json", source, "--backend", "local", "--worker-index", "1")
    cli.main()

    assert captured["start_index"] == 2
    assert captured["limit"] == 2


def test_cli_module_entry_point_invokes_main(tmp_path, monkeypatch, capsys):
    import runpy
    import sys
    import dotenv
    import manki_translation.local_translator as local_module
    import manki_translation.translator as translator_module

    source = tmp_path / "source.json"
    source.write_text(json.dumps({"entries": []}), encoding="utf-8")

    class FakeLocal:
        def __init__(self, *, model=None):
            self.model = model

    monkeypatch.setattr(local_module, "LocalQwenTranslator", FakeLocal)
    monkeypatch.setattr(translator_module, "translate_vocabulary", lambda *a, **k: {
        "entry_point": True,
    })
    monkeypatch.setattr(dotenv, "load_dotenv", lambda: None)
    monkeypatch.setattr(sys, "argv", [
        "manki-translation", "translate", "--input-json", str(source),
        "--backend", "local",
    ])

    runpy.run_module("manki_translation.cli", run_name="__main__")

    assert json.loads(capsys.readouterr().out)["entry_point"] is True


def test_cli_passes_exact_source_row_ids_file_to_translator(tmp_path, monkeypatch):
    source = tmp_path / "source.json"
    ids_file = tmp_path / "selected-ids.json"
    source.write_text(json.dumps({"entries": [
        {"source_row_id": "a", "word": "bank"},
        {"source_row_id": "b", "word": "riverbank"},
    ]}), encoding="utf-8")
    ids_file.write_text(json.dumps(["b"]), encoding="utf-8")
    captured = {}

    class FakeOpenAI:
        def __init__(self, *, model=None, base_url=None):
            self.model = model

    def translate(_source, _output, _translator, **options):
        captured.update(options)
        return {"ok": True}

    monkeypatch.setattr(cli, "OpenAITranslator", FakeOpenAI)
    monkeypatch.setattr(cli, "load_dotenv", lambda: None)
    monkeypatch.setattr(cli, "translate_vocabulary", translate)
    _args(monkeypatch, "--input-json", source, "--source-row-ids-file", ids_file)
    cli.main()

    assert captured["selected_source_row_ids"] == {"b"}


def test_cli_rejects_duplicate_source_row_ids_file(tmp_path, monkeypatch):
    source = tmp_path / "source.json"
    ids_file = tmp_path / "selected-ids.json"
    source.write_text(json.dumps({"entries": []}), encoding="utf-8")
    ids_file.write_text(json.dumps(["a", "a"]), encoding="utf-8")
    _args(monkeypatch, "--input-json", source, "--source-row-ids-file", ids_file)
    with pytest.raises(SystemExit):
        cli.main()


def test_cli_rejects_row_id_file_combined_with_slice_options(tmp_path, monkeypatch):
    source = tmp_path / "source.json"
    ids_file = tmp_path / "selected-ids.json"
    source.write_text(json.dumps({"entries": []}), encoding="utf-8")
    ids_file.write_text(json.dumps(["a"]), encoding="utf-8")
    _args(
        monkeypatch, "--input-json", source,
        "--source-row-ids-file", ids_file, "--limit", "1",
    )
    with pytest.raises(SystemExit):
        cli.main()
