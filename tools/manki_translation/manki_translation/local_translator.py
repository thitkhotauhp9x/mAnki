"""Offline contextual English-Vietnamese translation with a local instruction model."""
from __future__ import annotations

import importlib
import json
import os
import re
from typing import Any

from .models import translation_context


DEFAULT_LOCAL_MODEL = "Qwen/Qwen2.5-1.5B-Instruct"


def _extract_json(text: str) -> dict:
    text = text.strip()
    text = re.sub(r"^\x60{3}(?:json)?\s*|\s*\x60{3}$", "", text, flags=re.IGNORECASE)
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("Local model did not return a JSON object")
    value = json.loads(text[start : end + 1])
    if not isinstance(value, dict):
        raise ValueError("Local model response must be a JSON object")
    return value


class LocalQwenTranslator:
    """CPU-only local model; inference does not require an API key or network."""

    def __init__(
        self,
        *,
        model: str | None = None,
        max_new_tokens: int = 128,
        torch_threads: int | None = None,
        tokenizer: Any | None = None,
        model_instance: Any | None = None,
    ) -> None:
        self.model = model or os.getenv("LOCAL_TRANSLATION_MODEL", DEFAULT_LOCAL_MODEL)
        self.provider = "local"
        self.max_new_tokens = max_new_tokens
        try:
            torch = importlib.import_module("torch")
            transformers = importlib.import_module("transformers")
        except ImportError as exc:
            raise RuntimeError(
                "Install the local extra: pip install '.[local]'"
            ) from exc

        torch.set_num_threads(max(1, torch_threads or int(os.getenv("LOCAL_TORCH_THREADS", "2"))))
        self._torch = torch
        self.tokenizer = tokenizer or transformers.AutoTokenizer.from_pretrained(self.model)
        self.model_instance = model_instance or transformers.AutoModelForCausalLM.from_pretrained(
            self.model,
            torch_dtype=torch.float32,
            low_cpu_mem_usage=True,
        )
        self.model_instance.to("cpu")
        self.model_instance.eval()

    def close(self) -> None:
        """Release references to local model resources."""
        self.model_instance = None
        self.tokenizer = None

    def translate_one(self, record: dict) -> dict:
        context = translation_context(record)
        if not context["word"]:
            raise ValueError("Missing required source field: word")

        system = (
            "Bạn là chuyên gia từ vựng tiếng Anh và biên dịch Anh-Việt. "
            "Chọn nghĩa tiếng Việt phù hợp nhất cho từ/cụm từ dựa trên POS, topic, "
            "category, CEFR và định nghĩa tiếng Anh gốc. "
            "Ưu tiên definition_en để xác định đúng nghĩa. "
            "Dùng example_sentence_en để phân biệt nghĩa khi có. Không dịch nhãn metadata. "
            "Nếu không có định nghĩa gốc hoặc ngữ cảnh không đủ để xác định nghĩa đáng tin cậy, "
            "đặt needs_review=true. Chỉ trả về JSON hợp lệ với đúng ba khóa: "
            "meaning_vi (string), needs_review (boolean), review_reason (string hoặc null)."
        )
        user = (
            "Hãy xác định nghĩa tiếng Việt của mục từ sau. "
            "Ưu tiên một nghĩa ngắn gọn, đúng từ loại và lĩnh vực. "
            "Nếu definition_en bị thiếu, đặt needs_review=true thay vì đoán.\\n"
            + json.dumps(context, ensure_ascii=False)
        )
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        prompt = self.tokenizer.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True
        )
        inputs = self.tokenizer(prompt, return_tensors="pt", truncation=True, max_length=1024)
        with self._torch.inference_mode():
            output = self.model_instance.generate(
                **inputs,
                max_new_tokens=self.max_new_tokens,
                do_sample=False,
                pad_token_id=self.tokenizer.eos_token_id,
            )
        generated = output[0][inputs["input_ids"].shape[1] :]
        raw = self.tokenizer.decode(generated, skip_special_tokens=True)
        parsed = _extract_json(raw)

        meaning = parsed.get("meaning_vi")
        if not isinstance(meaning, str) or not meaning.strip():
            raise ValueError("Local model returned an empty or invalid meaning_vi")
        needs_review = parsed.get("needs_review", False)
        if not isinstance(needs_review, bool):
            raise ValueError("Local model needs_review must be boolean")
        reason = parsed.get("review_reason")
        if reason is not None and not isinstance(reason, str):
            raise ValueError("Local model review_reason must be a string or null")
        if not context["definition_en"]:
            needs_review = True
            reason = reason or "Missing source dictionary definition; translation requires review"

        return {
            "meaning_vi": meaning.strip(),
            "translation_status": "needs_review" if needs_review else "translated_unreviewed",
            "translation_model": self.model,
            "translation_provider": "local",
            "translation_reviewed": False,
            "translation_review_reason": reason,
            "translation_usage": {},
        }
