# VaxAssist – Vaccination Records Assistant (Group 7, Project #7)

Conversational AI (S1-26_AIMLCZG521), Assignment 1 – Phase I.
A multi-turn assistant that verifies a **synthetic** child vaccination record, answers
follow-up questions, flags missing doses for staff review, and answers questions from a
mock clinic guide with citations. No real patient data. No medical advice.

## Setup
Requires Python 3.11+ (tested on 3.12.10).
```bash
git clone <repo-url> && cd vaxassist
git checkout assignment-1
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # keep NLU_MODE=rules to run without an API key
```

## Run
```bash
python -m pytest -q                                   # tests
uvicorn vaxassist.app.api:app --port 8000             # API  (terminal 1)
python -m streamlit run vaxassist/app/ui_streamlit.py # UI   (terminal 2)
# (evaluation commands are added when that block is built)
```
Run commands from the repo root. `python -m` puts the repo root on the import path, so
`import vaxassist` works inside the Streamlit script.

The UI is only a client: it calls the API at `API_URL` (default `http://127.0.0.1:8000`,
set in `.env`). Start the API first; if it is not running the UI says so.

API endpoints: `POST /chat` (`session_id`, `text`), `GET /health`, `GET /tickets`.
While the API is running, http://127.0.0.1:8000/docs shows its Swagger page, where you can
read every endpoint and try requests in the browser.

### Windows: run both in two terminals
Open two PowerShell windows in the project folder.

Terminal 1 – API:
```powershell
.venv\Scripts\Activate.ps1
uvicorn vaxassist.app.api:app --port 8000
```
Terminal 2 – UI (opens http://localhost:8501 in the browser):
```powershell
.venv\Scripts\Activate.ps1
python -m streamlit run vaxassist/app/ui_streamlit.py
```
If `Activate.ps1` is blocked, run `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once,
or skip activation and call `.venv\Scripts\python.exe -m uvicorn ...` and
`.venv\Scripts\python.exe -m streamlit run ...` instead. Stop either one with Ctrl+C.

## Repository layout
| Path | Owner | Purpose |
|---|---|---|
| `vaxassist/config.py` | M1 | Settings from `.env` |
| `vaxassist/dm/` | M1 | Dialogue state, store, policy |
| `vaxassist/nlu/` | M2 | Rule parser + Claude parser |
| `vaxassist/services/` | M3 | Records, schedule rules, review tickets |
| `vaxassist/rag/` | M4 | BM25 retrieval over the clinic guide |
| `vaxassist/app/` | M1, M4 | FastAPI and Streamlit |
| `data/` | M3, M4 | Synthetic records, schedule, guide |
| `tests/`, `eval/` | all | Tests and metrics |

## AI assistance
AI assistance is disclosed in the report. Every member can explain and re-run the code they own.
