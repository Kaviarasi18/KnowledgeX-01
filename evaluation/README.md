# Phase 10 evaluation

`dataset.json` is a deliberately small synthetic benchmark. It contains four generated document excerpts, four questions, reference answers, and expected source document IDs. It does not include project or user documents. Edit or replace the dataset only with approved material.

## Offline retrieval and profiling

From the repository root, use the backend virtual environment and run from a directory outside the project so Pydantic does not load `backend/.env`:

```powershell
$python = (Resolve-Path backend\.venv\Scripts\python.exe).Path
$script = (Resolve-Path evaluation\run_retrieval.py).Path
Push-Location $env:TEMP
try {
  $env:HF_HUB_OFFLINE = '1'
  $env:TRANSFORMERS_OFFLINE = '1'
  & $python $script
} finally {
  Pop-Location
  Remove-Item Env:HF_HUB_OFFLINE, Env:TRANSFORMERS_OFFLINE -ErrorAction SilentlyContinue
}
```

This uses the existing cached `all-MiniLM-L6-v2` and Cross-Encoder models, creates PDFs and Qdrant storage under an automatically cleaned temporary directory, and writes the report to `evaluation/results/latest.json`. The runner has no Gemini code path and never reads `.env`. Recall@K is the fraction of each question’s expected source documents appearing in the top K; MRR is the mean reciprocal rank of the first expected source document. The four ranking modes are semantic, BM25, reciprocal-rank hybrid, and Cross-Encoder reranked hybrid. Timings are local CPU timings for this synthetic run; they are not service-level or production capacity estimates. Python `tracemalloc` excludes native Torch and Qdrant memory.

## Isolated API smoke

`run_api_smoke.py` exercises health, upload, process, embed, index, query embedding, Qdrant search, duplicate reindex, and the ask endpoint with Gemini disabled. Run it from outside the repository (for example, PowerShell `$env:TEMP`) so project `.env` is not loaded:

```powershell
$python = (Resolve-Path C:\path\to\KnowledgeX\backend\.venv\Scripts\python.exe).Path
$script = 'C:\path\to\KnowledgeX\evaluation\run_api_smoke.py'
Push-Location $env:TEMP
try { & $python $script } finally { Pop-Location }
```

It checks port 8000 and does not stop a process if that port is unavailable. It defaults to 18765 for its temporary API instance. All generated PDFs and storage are cleaned at exit.

## RAGAS answer quality

Context precision measures whether retrieved contexts are relevant and ranked well; context recall measures coverage of reference answer facts; faithfulness measures whether answer claims are supported by contexts; answer relevancy measures whether the answer addresses the question. These are LLM-judged measures, not deterministic retrieval metrics. RAGAS supports Google’s current `google-genai` client adapter. Running these metrics requires Gemini inference and may incur API charges; no such run is performed by the offline command above. The current application default model identifier has not been verified as a supported public model, so do not run live evaluation until an explicitly approved, documented model and API budget are supplied. No model is silently substituted.

Official integration reference: [RAGAS Gemini integration](https://docs.ragas.io/en/stable/howtos/integrations/gemini/). Evaluation definitions: [context precision](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_precision/), [context recall](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/context_recall/), [faithfulness](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/), and [answer relevancy](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/answer_relevance/).

## Local containers

Docker support is prepared in the repository root. `docker compose up --build` serves the UI at `http://127.0.0.1:8080`; Nginx proxies `/api` and `/health` to the backend. `./data` is mounted for persistence and the local model cache uses a named volume. Supply `GEMINI_API_KEY` through the invoking process environment only when live answer generation is intentionally enabled. Do not put secrets in image build arguments. The current environment did not have a running Docker daemon, so image build and container startup remain unverified.
