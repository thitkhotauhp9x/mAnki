"""Translate existing vocabulary JSON directly; no Oxford scraping."""
from __future__ import annotations
import json, os, tempfile, time
from pathlib import Path
from openai import OpenAI
from .models import TranslationOutput, translation_context

SYSTEM_PROMPT = """Bạn là chuyên gia từ vựng tiếng Anh và biên dịch Anh-Việt.
Hãy chọn nghĩa tiếng Việt phù hợp nhất dựa trên Word, POS, Topic, Category, CEFR.
Topic và Category cung cấp ngữ cảnh ngữ nghĩa chính; POS và CEFR tinh chỉnh lựa chọn.
Không tra cứu web, không tạo định nghĩa tiếng Anh hay ví dụ không có trong nguồn.
Không suy đoán POS còn thiếu. Nếu vẫn mơ hồ, đặt needs_review=true và nêu lý do.
Nghĩa tiếng Việt phải tự nhiên, chính xác, ngắn gọn. Trả về JSON theo schema."""

class OpenAITranslator:
    def __init__(self, *, model=None, api_key=None, base_url=None, timeout=60, max_retries=3, client=None, sleep=time.sleep):
        self.model = model or os.getenv("AI_MODEL")
        if not self.model: raise ValueError("AI_MODEL must be configured")
        key = api_key or os.getenv("OPENAI_API_KEY")
        if client is None and not key: raise ValueError("Set OPENAI_API_KEY before translation")
        self.client = client or OpenAI(api_key=key, base_url=base_url or None, timeout=timeout, max_retries=0)
        self.max_retries, self.sleep = max_retries, sleep

    def translate_one(self, record):
        context = translation_context(record)
        if not context["word"]: raise ValueError("Missing required source field: word")
        prompt = "Dịch từ theo ngữ cảnh sau:\n" + json.dumps(context, ensure_ascii=False)
        error = None
        for attempt in range(self.max_retries):
            try:
                response = self.client.chat.completions.create(
                    model=self.model, temperature=0.2, response_format={"type":"json_object"},
                    messages=[{"role":"system","content":SYSTEM_PROMPT},{"role":"user","content":prompt}],
                )
                raw = response.choices[0].message.content
                if not raw: raise ValueError("Empty model response")
                result = TranslationOutput.model_validate_json(raw)
                return {"meaning_vi":result.meaning_vi.strip(),
                        "translation_status":"needs_review" if result.needs_review else "translated_unreviewed",
                        "translation_model":self.model,"translation_reviewed":False,
                        "translation_review_reason":result.review_reason}
            except Exception as exc:
                error = exc
                if attempt + 1 < self.max_retries: self.sleep(min(2**attempt,8))
        raise RuntimeError(f"Translation failed after {self.max_retries} attempts: {error}") from error


def _atomic_write(path: Path, payload: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix=f".{path.name}.",suffix=".tmp",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as stream:
            json.dump(payload,stream,ensure_ascii=False,indent=2); stream.write("\n")
            stream.flush(); os.fsync(stream.fileno())
        os.replace(temp,path)
    except Exception:
        try: os.unlink(temp)
        except FileNotFoundError: pass
        raise


def translate_vocabulary(input_path: Path, output_path: Path, translator, *, limit=0, retry_failed=False):
    source=json.loads(input_path.read_text(encoding="utf-8"))
    if not isinstance(source,dict) or not isinstance(source.get("entries"),list):
        raise ValueError("Input JSON must contain an entries array")
    output=json.loads(output_path.read_text(encoding="utf-8")) if output_path.exists() else json.loads(json.dumps(source))
    if not isinstance(output,dict) or not isinstance(output.get("entries"),list):
        raise ValueError("Output JSON must contain an entries array")
    by_id={str(x.get("source_row_id")):x for x in output["entries"] if x.get("source_row_id") is not None}
    rows=source["entries"][:limit] if limit else source["entries"]
    translated=skipped=0; failures=[]
    order={str(x.get("source_row_id")):i for i,x in enumerate(source["entries"])}
    for row in rows:
        rid=str(row.get("source_row_id") or "")
        if not rid:
            failures.append({"source_row_id":"","error":"missing source_row_id"}); continue
        old=by_id.get(rid); status=old.get("translation_status") if old else None
        if status in {"translated_unreviewed","needs_review"} or (status=="translation_failed" and not retry_failed):
            skipped+=1; continue
        try:
            by_id[rid]={**row,**translator.translate_one(row)}; translated+=1
        except Exception as exc:
            by_id[rid]={**row,"meaning_vi":None,"translation_status":"translation_failed",
                        "translation_model":getattr(translator,"model",None),"translation_reviewed":False,
                        "translation_review_reason":None,"translation_error":f"{type(exc).__name__}: {exc}"}
            failures.append({"source_row_id":rid,"error":by_id[rid]["translation_error"]})
        output["entries"]=sorted(by_id.values(),key=lambda x:order.get(str(x.get("source_row_id")),10**12))
        output["translation"]={"provider":"openai","model":getattr(translator,"model",None),
            "translated_count":sum(x.get("translation_status")=="translated_unreviewed" for x in output["entries"]),
            "needs_review_count":sum(x.get("translation_status")=="needs_review" for x in output["entries"]),
            "failed_count":sum(x.get("translation_status")=="translation_failed" for x in output["entries"])}
        _atomic_write(output_path,output)
    if not output_path.exists():
        output["entries"]=list(by_id.values()); _atomic_write(output_path,output)
    return {"source_entries":len(source["entries"]),"selected_entries":len(rows),"translated_this_run":translated,
            "skipped_existing":skipped,"failed_this_run":len(failures),
            "needs_review_total":sum(x.get("translation_status")=="needs_review" for x in output["entries"]),
            "output":str(output_path),"failures":failures}
