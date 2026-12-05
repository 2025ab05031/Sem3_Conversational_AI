# VaxAssist – Vaccination Records Assistant (Group 7, Project #7)

Conversational AI (S1-26_AIMLCZG521), Assignment 1 – Phase I.
A multi-turn assistant that verifies a **synthetic** child vaccination record, answers
follow-up questions, flags missing doses for staff review, and answers questions from a
mock clinic guide with citations. No real patient data. No medical advice.

## Setup
```bash
git clone <repo-url> && cd vaxassist
git checkout assignment-1
python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env      # keep NLU_MODE=rules to run without an API key
```

## Run
```bash
pytest -q                                   # tests
# (API, UI and evaluation commands are added as those blocks are built)
```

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
