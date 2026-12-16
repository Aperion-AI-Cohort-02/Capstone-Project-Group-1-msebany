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
  gemini.py itself (@traceable, masked per run with process_inputs/process_outputs): prompts
  and answers appear as their length, tokens stay visible. Only answers that can never hold
  case data opt in with generate_json(..., trace_answer=True) (today: the coordinator's step
  choice). Embed runs show model and counts only. Do not use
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
  No business logic in api/ or ui/. Storage only through priorauth.storage:
  Storage protocol (base.py), LocalStorage (runs/<case>/, data/cases/<case>/documents/),
  BlobStorage (Vercel Blob over httpx; endpoints copied from the official SDK source, see
  blob.py), get_storage() picks one from Settings.storage (auto = blob when
  BLOB_READ_WRITE_TOKEN is set). Entry points call get_storage()/open_database(); library
  code and tests pass a Storage explicitly (build_graph's default is LocalStorage(output_dir)).
  Run metadata (cases, documents, steps, packets, approvals, chat) is in storage/db.py,
  SQLAlchemy Core: Postgres in production, sqlite:// in tests. Only save_packet writes
  packet files and packet/approval rows, after an approved decision.
- The filesystem is read-only in production except /tmp. Caches go to Settings.cache_dir.
- Checkpoints: agents.graph.make_checkpointer() picks the saver from Settings.checkpointer
  (PRIORAUTH_CHECKPOINTER): auto = sync PostgresSaver (psycopg pool) when DATABASE_URL is
  set, else SqliteSaver under cache_dir; memory for unit tests (conftest) and one-off runs
  (CLI, e2e eval). All use the allow-list serializer (_serde); persistent ones run .setup()
  when built, so build one per process at startup. Not AsyncPostgresSaver: the graph runs
  synchronously in a worker thread.
- Tests: pytest, tests/fakes.py FakeGemini for LLM behaviour, tmp_path for files,
  pytest.importorskip for optional extras. New API tests go in tests/api/.
- Errors in the API: {"error": {"code": "...", "message": "..."}}; no stack traces in responses
  (api/errors.py; validation messages never echo the value sent).
- Uploads (service/uploads.py, POST /cases): type by magic bytes only (PDF, DOCX, PNG, JPEG),
  <= 10 MB, 1-10 files, fetched only from *.blob.vercel-storage.com, all checked before any is
  stored, stored as random names (original name only in documents.original_name). Sample
  cases copy data/cases/<id>/documents/* only, to a new case id; never gold.json, sources.json,
  clean/ (tested).
