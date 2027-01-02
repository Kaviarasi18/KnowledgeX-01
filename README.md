# KnowledgeX

KnowledgeX is an intelligent multi-document research assistant for uploading documents, searching their contents, asking questions, and receiving evidence-based answers with citations.

## Problem statement

Researchers and knowledge workers often need to search and synthesize information across many documents manually. KnowledgeX aims to provide a local-first research workflow that combines document search and retrieval with cited answers.

## Project objectives

- Support multiple-document upload and research workflows.
- Retrieve relevant document passages for a user's question.
- Generate evidence-based answers with citations.
- Keep the architecture local-first and avoid paid APIs.

## Technology stack

Current phases:

- Python
- FastAPI
- Uvicorn
- Pydantic Settings
- Qdrant local vector database
- React, TypeScript, Vite, Tailwind CSS and Lucide React frontend

Planned future phases:

- React and TypeScript
- Tailwind CSS
- PyMuPDF
- Sentence Transformers
- Qdrant
- BM25
- Cross-Encoder reranking
- Gemini API through Google's `google-genai` Python SDK
- RAGAS

## Installation

From the repository root:

```powershell
cd KnowledgeX\backend
python -m venv .venv
```

Activate the virtual environment:

```powershell
.venv\Scripts\Activate.ps1
```

Install backend dependencies:

```powershell
python -m pip install -r requirements.txt
```

The Phase 2 backend additionally requires PyMuPDF and `python-multipart`.

## Launch KnowledgeX locally

From the `KnowledgeX` directory, run `./start-knowledgex.ps1`. It starts the API on port `8011` and opens the frontend at `http://127.0.0.1:5188/`. The launcher stops if either port is already occupied. Use `-NoBrowser` to start without opening a browser.

## Start the FastAPI server

Run from `KnowledgeX/backend`:

```powershell
uvicorn app.main:app --reload --port 8011
```

Open `http://127.0.0.1:8011/docs` for Swagger UI.

## Start the frontend

In a second terminal, from `KnowledgeX/frontend`:

```powershell
npm ci
npm run dev
```

Open `http://127.0.0.1:5188/`. The development server proxies `/api` and `/health` to `http://127.0.0.1:8011`. Set `KNOWLEDGEX_API_PROXY_TARGET` to use another local API address. For direct browser requests to another backend, set `VITE_API_BASE_URL` and configure `CORS_ALLOWED_ORIGINS` on that backend. Never put backend credentials in a `VITE_` variable.

The UI supports PDF upload, then process, embedding, and indexing in order. A document is shown as ready only after the index endpoint succeeds. Open Research Assistant to submit a question; the research tools also load indexed documents from `/api/v1/documents/indexed` for comparisons, insights, and reports. Source cards display metadata returned by the API.

The API has no document-delete or dashboard-statistics endpoint. Dashboard and document-management counts show only uploads in the current browser session. The new indexed-document endpoint powers the Phase 9 research selectors. The `/ask` response contains citation metadata but no source chunk text, so chat source cards display only fields returned by the API. Upload progress is not reported because the current request path does not expose upload progress.

Frontend checks: `npm test`, `npm run lint`, and `npm run build` from `frontend`.

## API endpoints

| Method | Path | Description |
| --- | --- | --- |
| GET | `/` | Welcome message and application status |
| GET | `/health` | Application health status |
| GET | `/docs` | Swagger UI |
| POST | `/api/v1/documents/upload` | Upload and extract text from one PDF |
| POST | `/api/v1/documents/{document_id}/process` | Clean extracted text and create page-aware JSON chunks |
| POST | `/api/v1/documents/{document_id}/embed` | Generate local 384-dimensional embeddings for processed chunks |
| POST | `/api/v1/documents/{document_id}/index` | Index existing embeddings in local Qdrant |
| GET | `/api/v1/documents/indexed` | List documents and chunk counts present in Qdrant |
| POST | `/api/v1/search` | Search indexed chunks using a supplied embedding |
| POST | `/api/v1/ask` | Retrieve document evidence and answer with Gemini |
| POST | `/api/v1/research/compare` | Compare two to eight indexed documents |
| POST | `/api/v1/research/insights` | Generate evidence-grounded insights from one to eight documents |
| POST | `/api/v1/research/report` | Generate a structured report from one to eight documents |

### Document upload

Send a PDF, DOCX, TXT, or Markdown file as multipart field `file`:

```powershell
curl.exe -F "file=@C:\path\to\document.pdf" http://127.0.0.1:8011/api/v1/documents/upload
```

The maximum upload size is 20 MB. PDFs are checked for a valid `%PDF-` signature, DOCX files must contain a readable Word document XML part, and TXT/Markdown files must be UTF-8 text. Original uploads are stored in `data/uploads/` using UUID-based filenames with their supported extension; client filenames are sanitized and not used as storage paths. PDF pages retain their physical page numbers. DOCX, TXT, and Markdown are represented as one logical text page because those formats do not provide stable PDF-style page numbers in this pipeline. OCR applies only to scanned PDFs and is not supported.

Example response shape:

```json
{
  "document": {
    "document_id": "uuid",
    "original_filename": "document.pdf",
    "file_size_bytes": 12345,
    "page_count": 2,
    "total_extracted_character_count": 120,
    "processing_status": "completed"
  },
  "pages": [
    {
      "page_number": 1,
      "text": "Extracted page text",
      "character_count": 60,
      "requires_ocr": false
    }
  ],
  "ocr_supported": false,
  "message": "Document text extracted successfully."
}
```

### Supported PDF cases

- PDFs containing selectable text
- Multiple-page PDFs
- Empty PDFs
- Mixed text and image/scanned pages
- Scanned/image-only pages are reported with `requires_ocr: true`

OCR is not implemented in Phase 2. Corrupted, password-protected, oversized, wrong-extension, and misleading-signature uploads are rejected with meaningful errors.

### Text cleaning and chunking

Phase 3 normalizes line endings, trims whitespace, collapses excessive blank lines, removes empty fragments, and normalizes repeated horizontal whitespace while preserving paragraph boundaries, punctuation, headings, Unicode, and code-fence formatting. Extracted text is not aggressively stripped of numbers, symbols, or mathematical expressions.

Chunking divides each PDF page independently. Chunking is required for retrieval systems because it creates bounded source units that can be searched and cited; later RAG phases can embed and retrieve these units. Chunk overlap is the number of characters repeated at the end/start of adjacent chunks to preserve context across boundaries. Page metadata remains attached to every chunk so citations can identify the source page.

The character-based defaults are **1000 characters per chunk** and **150 characters of overlap**. These values are not token counts and are configurable with `CHUNK_SIZE` and `CHUNK_OVERLAP`. `CHUNK_SIZE` must be positive and `CHUNK_OVERLAP` must be non-negative and smaller than `CHUNK_SIZE`.

Process an uploaded document:

```powershell
curl.exe -X POST http://127.0.0.1:8011/api/v1/documents/{document_id}/process
```

Example response:

```json
{
  "document_id": "uuid",
  "filename": "document.pdf",
  "total_pages": 2,
  "total_chunks": 3,
  "processing_status": "completed",
  "processed_output": "data/processed/uuid.json"
}
```

The deterministic output is stored at `data/processed/{document_id}.json` and replaces any previous output for the same document. Documents with no extractable text return an appropriate error; OCR is not implemented.

### Embeddings

Phase 4 uses the local Sentence Transformers model `sentence-transformers/all-MiniLM-L6-v2` and generates one 384-dimensional embedding per processed chunk. The model is loaded lazily once per API process and reused. Embeddings are L2-normalized, which makes dot product equivalent to cosine similarity for these vectors.

```powershell
curl.exe -X POST http://127.0.0.1:8011/api/v1/documents/{document_id}/embed
```

The processed document must exist from Phase 3. Output is stored at `data/embeddings/{document_id}.json`. The API summary does not expose vectors.

CPU inference is supported and CUDA is not required. The model download is roughly 90 MB in the Hugging Face cache, with additional temporary/runtime memory; exact disk usage depends on cache format and package files. The environment can require several hundred MB to over 1 GB of RAM depending on chunk count and runtime overhead. The laptop CPU-only configuration is appropriate for local development.

### Qdrant indexing and vector search

Qdrant is a vector database. KnowledgeX uses it to find chunks whose embeddings are similar to a query embedding. Phase 4's JSON files remain the output of the embedding step and preserve the generated vectors on disk. Indexing copies those vectors and their metadata into Qdrant, where they can be searched efficiently; indexing does not load or run the embedding model.

The local persistent database is stored at `data/qdrant_storage/` by default. Set `QDRANT_STORAGE_PATH` to use a different directory and `QDRANT_COLLECTION_NAME` to configure the collection name. The collection is `knowledgex_chunks`, with 384-dimensional COSINE vectors. Startup on the first index or search creates the collection. An existing incompatible collection causes an error and is left intact.

Index a document after its Phase 4 embeddings exist:

```powershell
curl.exe -X POST http://127.0.0.1:8011/api/v1/documents/{document_id}/index
```

Example response:

```json
{
  "document_id": "uuid",
  "collection_name": "knowledgex_chunks",
  "total_chunks": 3,
  "indexed_chunks": 3,
  "vector_dimension": 384,
  "status": "completed"
}
```

Search requires a 384-number embedding supplied by the caller. Query embedding generation is not part of this phase. `document_id` is optional and `limit` defaults to 5 (maximum 50).

```powershell
curl.exe -X POST http://127.0.0.1:8011/api/v1/search `
  -H "Content-Type: application/json" `
  -d '{"query_embedding":[0.01, 0.02], "limit":5}'
```

The example vector above is abbreviated and must be replaced with exactly 384 finite numbers. To restrict results, add `"document_id":"<uuid>"` to the JSON body. Results contain a cosine similarity score and the stored chunk text and metadata.

Qdrant uses its local storage files while the API is running. Stop the API before inspecting or resetting the storage directory. Resetting means removing only the configured Qdrant storage directory; it removes the local index, while the source embedding JSON in `data/embeddings/` remains available for reindexing. Back up the directory first if its contents matter. Keep `data/qdrant_storage/` on a local filesystem; Windows file synchronization tools may temporarily lock local database files, so avoid editing, moving, or syncing the directory while the API is running.

### Phase 6: RAG question answering with Gemini

The `/api/v1/ask` endpoint connects the existing local embedding model and Qdrant retrieval to Gemini:

1. Normalize the question and embed it with the same `all-MiniLM-L6-v2` model used for document chunks.
2. Retrieve candidates using the Phase 7 hybrid semantic and keyword search, then rerank them when enabled.
3. Add a bounded number of retrieved characters to an evidence-only prompt. Retrieved text is treated as untrusted reference material; embedded instructions are ignored.
4. Send the bounded evidence and question to the configured Gemini model. The API returns source citations from Qdrant metadata, not citations invented by the model.

If there are no indexed chunks, the endpoint returns a safe no-evidence answer without calling Gemini. If evidence is weak, the prompt instructs the model to say that it is insufficient. MiniLM embeddings, BM25 and Qdrant retrieval run locally; question text and retrieved document excerpts are sent to Google's Gemini API for answer generation. Do not send confidential material unless that use is acceptable under your organization's policies and Google's current terms.

### Phase 7: advanced retrieval

BM25 ranks chunks by keyword overlap and term frequency. KnowledgeX reads payload text and metadata from the local Qdrant collection in pages, builds a process-local BM25 index, and reuses it between questions. The cache is invalidated after indexing through the document index API and otherwise refreshes after `BM25_CACHE_TTL_SECONDS`. If another process indexes documents, each running API worker sees those changes after its cache TTL expires.

Hybrid search combines semantic Qdrant results with BM25 keyword results. It uses Reciprocal Rank Fusion (RRF), which combines rank positions rather than adding raw cosine and BM25 scores with incompatible scales. Duplicate chunks are merged by document and chunk ID, and their original semantic and BM25 scores remain available internally.

The Cross-Encoder compares each question directly with a bounded list of retrieved chunks and reorders them by relevance. It is loaded lazily, explicitly on CPU, and reused within the process. If model loading or scoring fails, the RAG request retains the hybrid or semantic ranking. The first reranked request may need the Cross-Encoder model available from the Hugging Face cache or network; tests mock this model and never download it.

The defaults enable hybrid search and reranking, with 20 semantic candidates, 20 BM25 candidates, RRF `k=60`, and at most 20 reranker candidates. To disable either feature, set `HYBRID_SEARCH_ENABLED=false` or `RERANKING_ENABLED=false`. With hybrid search disabled, semantic Qdrant retrieval remains active. With reranking disabled, the hybrid rank is used directly.

Create a Gemini API key in [Google AI Studio](https://aistudio.google.com/apikey). The SDK is Google's official `google-genai` package and uses its current Python Interactions API. The backend uses the configured `GEMINI_MODEL`; check the current Google model documentation to verify that identifier before live use.

Copy `backend/.env.example` to `backend/.env`, then edit the copy and set `GEMINI_API_KEY` to your AI Studio key. `.env` is ignored by Git. The example has placeholders only. Do not paste the key into source code, README, or tests.

```powershell
cd KnowledgeX\backend
Copy-Item .env.example .env
notepad .env
```

The environment variables are:

```dotenv
GEMINI_API_KEY=your_api_key_here
GEMINI_MODEL=gemini-4-hydrogen
GEMINI_TIMEOUT_SECONDS=120
GEMINI_MAX_OUTPUT_TOKENS=1024
RAG_TOP_K_DEFAULT=5
RAG_TOP_K_MAX=10
RAG_MAX_CONTEXT_CHARS=12000
HYBRID_SEARCH_ENABLED=true
BM25_CANDIDATE_COUNT=20
SEMANTIC_CANDIDATE_COUNT=20
RRF_K=60
RERANKING_ENABLED=true
CROSS_ENCODER_MODEL_NAME=cross-encoder/ms-marco-MiniLM-L-6-v2
RERANK_CANDIDATE_LIMIT=20
BM25_CACHE_TTL_SECONDS=300
```

Ask a question after documents have been embedded and indexed:

```powershell
curl.exe -X POST http://127.0.0.1:8011/api/v1/ask `
  -H "Content-Type: application/json" `
  -d '{"question":"How do neural networks learn?", "top_k":5}'
```

Optionally include `"document_id":"<uuid>"` to search one document. A successful response looks like:

```json
{
  "question": "How do neural networks learn?",
  "answer": "The retrieved evidence says that the network adjusts its weights during training [S1].",
  "sources": [
    {
      "document_id": "uuid",
      "filename": "research.pdf",
      "page_number": 4,
      "chunk_id": "chunk-id",
      "chunk_index": 2,
      "retrieval_score": 0.78
    }
  ]
}
```

`top_k` defaults to 5 and has a maximum of 10. `RAG_MAX_CONTEXT_CHARS` caps retrieved evidence sent to Gemini. `GEMINI_TIMEOUT_SECONDS` is the provider request timeout. Missing keys return 503; invalid keys return 503; rate-limit/quota errors return 429; timeouts return 504; other provider failures return 502. Check the key and model access in AI Studio, review [rate limits](https://ai.google.dev/gemini-api/docs/rate-limits), and review [pricing](https://ai.google.dev/gemini-api/docs/pricing) before use. Availability, quotas, and charges depend on the current account, model, and usage; do not assume requests are free or unlimited.

### Document ingestion architecture

The API route in `app/routes/documents.py` validates multipart uploads and safely stages temporary input. `app/services/pdf_extractor.py` uses PyMuPDF for page-by-page extraction. Response schemas are in `app/schemas/document.py`. No PDF text is merged into a single page-level string.

### Tests

Run the complete local test suite from `KnowledgeX/backend`:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s ..\tests -p "test_*.py" -v
```

## Configuration

Application settings are read through environment variables and an optional `.env` file in the backend working directory. Settings include `APP_NAME`, `APP_DESCRIPTION`, `APP_VERSION`, `ENVIRONMENT`, Qdrant storage, and the Gemini/RAG settings listed above. Gemini requires a Google AI Studio API key, and API usage can incur charges or be subject to limits. Never commit `.env` or expose the key in API responses. Phase 7 settings control hybrid retrieval, candidate counts, RRF, Cross-Encoder reranking, and the BM25 cache described above.

### Phase 9: comparison, insights, and reports

`GET /api/v1/documents/indexed` returns the documents and chunk counts actually present in Qdrant. It reads only document ID and filename payload fields and does not return chunk text or vectors.

The research tools in **Research Assistant** let users compare two to eight indexed PDFs, request themes/findings/concepts and potential gaps, or generate a structured report. Insights and reports accept one to eight selected documents. All workflows can accept an optional `focus` (up to 2,000 characters) and `chunks_per_document` from 1 to 5. Comparison requires at least two documents. The API rejects duplicate or invalid UUIDs, returns 404 for documents absent from the index, and returns 409 when an uploaded document has not been indexed.

Example comparison request:

```json
{
  "document_ids": ["<indexed-document-uuid-1>", "<indexed-document-uuid-2>"],
  "focus": "Compare the approaches and reported limitations",
  "chunks_per_document": 3
}
```

`POST /api/v1/research/compare` returns `summary`, `document_findings`, `similarities`, `differences`, `research_gaps`, and `sources`. `POST /api/v1/research/insights` returns `themes`, `key_findings`, `important_concepts`, `similarities`, `differences`, `research_gaps`, and `sources`. `POST /api/v1/research/report` accepts the same selection fields plus an optional `title`, and returns `title`, `executive_summary`, `main_findings`, `detailed_analysis`, `cross_document_comparisons`, `limitations`, and `sources`.

For insights, send the same document selection body to `/api/v1/research/insights`. For a report, send it to `/api/v1/research/report` and optionally add a `title`. Response shape example (values are placeholders, not generated content):

```json
{
  "summary": [
    {"statement": "<grounded statement>", "evidence_status": "supported", "source_ids": ["S1", "S2"]}
  ],
  "document_findings": [],
  "similarities": [],
  "differences": [],
  "research_gaps": [],
  "sources": [
    {
      "source_id": "S1",
      "document_id": "<selected document UUID>",
      "filename": "<indexed filename>",
      "page_number": 1,
      "chunk_id": "<indexed chunk ID>",
      "chunk_index": 0,
      "retrieval_score": 0.0,
      "excerpt": "<retrieved passage excerpt>"
    }
  ]
}
```

Each generated statement has an `evidence_status` of `supported` or `insufficient` and a list of `source_ids`. The API constructs the `sources` metadata from retrieved Qdrant chunks, including the actual filename, page, chunk ID, and bounded excerpt. It removes unknown source IDs, drops supported statements without valid citations, limits similarity/difference claims to citations from at least two distinct documents, and inserts explicit insufficient-evidence findings where retrieval or generation cannot support a conclusion. Gemini receives the retrieved excerpts as untrusted reference data. These checks validate citation references and document membership; they cannot prove that every model-written sentence is semantically entailed by its cited excerpt.

Context is bounded by the existing `RAG_MAX_CONTEXT_CHARS` setting and selected document count is capped at eight. If none of the selected documents yields relevant passages, the endpoints return structured insufficient-evidence responses without calling Gemini. Live Gemini availability is not covered by mocked tests; the configured model identifier and API access must be valid for live generation.

## Development status

Phase 7 complete: RAG uses configurable BM25 and semantic retrieval fused with RRF, followed by optional CPU Cross-Encoder reranking and Gemini generation. Gemini and Cross-Encoder behavior are covered by mocked tests; live Gemini inference and downloading/running the Cross-Encoder are not part of unit verification.

Phase 9 adds indexed-document discovery, multi-document comparison, research insights, and structured reports. Research tests mock embedding/retrieval and Gemini generation; live Gemini calls and semantic entailment verification are not part of unit verification.
