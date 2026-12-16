# Backend rules

- Python 3.12, type hints on public functions, ruff (line length 100). Module docstrings explain WHY.
- Config only via priorauth.config.Settings (get_settings()). .env is read with dotenv_values
  (inside pydantic-settings) and never load_dotenv (tested) — keep it that way. Only
  export_langsmith_env() copies LANGSMITH_* keys into os.environ, called by entry points.
  gemini.py, intake/llm.py (intake model) and intake/text.py (TESSERACT_CMD) build a fresh
  Settings() per lookup, so a cached copy can never bypass PRIORAUTH_OFFLINE. Caches
  (OCR, policy embeddings, checkpoints) go under Settings.cache_dir.
- LLM calls go through priorauth.gemini. They never raise: on failure they return None and
  the caller falls back to rules. Add Usage to run guards. Every Gemini call is traced by
  gemini.py itself (@traceable, masked per run with process_inputs): prompts appear as their
  length, answers and tokens stay visible; embed runs show model and counts only. Do not use
  langsmith's wrap_gemini or a separate masking client for Gemini: inside the graph, runs are
  sent with the graph tracer's client, so those masks are bypassed (tests/test_gemini.py).
- Tracing: use @traceable from langsmith for tools/functions; never send images or full
  document text in traces (process_inputs). Graph runs are sent with priorauth.tracing's
  masking client (installed by service/runs.thread_config): in every priorauth.schemas object
  free text is hidden unless its field is in tracing.KEEP_TEXT, Fact.value is always hidden,
  run errors keep only the exception type (tests/test_tracing.py). A new text field is hidden
  by default; add it to KEEP_TEXT only if it can never hold case data. Call
  tracing.flush_traces() at the end of requests.
- Layers: api/ (HTTP only) -> service/ (runs.py: runs, events; __init__: ReviewService)
  -> agents/, intake/, policy/, rules/, risk/. run.py (CLI) is a thin layer over service/runs.py.
  No business logic in api/ or ui/. Storage only through priorauth.storage (once it exists).
- The filesystem is read-only in production except /tmp. Caches go to Settings.cache_dir.
- Tests: pytest, tests/fakes.py FakeGemini for LLM behaviour, tmp_path for files,
  pytest.importorskip for optional extras. New API tests go in tests/api/.
- Errors in the API: {"error": {"code": "...", "message": "..."}}; no stack traces in responses.
