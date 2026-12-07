# VaxTrack-AI — Vaccination Records & Discrepancy Triage Assistant

A hybrid neuro-symbolic conversational agent built with **LangGraph**, **FastAPI**, and **Streamlit** that verifies synthetic patient records, answers grounded follow-up questions, retrieves baseline immunization schedule guidelines, and flags missing entries for coordinator review.

## Repository Structure
- `vaccination_agent.py`: Core LangGraph workflow (Intent Classifier, Deterministic Dialogue Manager, Policy RAG, Mock EHR Service).
- `streamlit_app.py`: Two-pane interactive chat UI with a live Coordinator Review Queue sidebar.
- `fastapi_app.py`: Callable REST API (`/chat`, `/records/{id}`, `/tickets`, `/health`).
- `run_demo.py`: Reproducible CLI runner demonstrating all core use cases.
- `test_vaccination_agent.py`: Automated `pytest` suite covering functional and edge-case scenarios.
- `requirements.txt`: Python dependencies.
- `.env.example`: Environment variable placeholders.

## Setup & Installation
1. Clone the repository and create a virtual environment:
   ```bash
   git clone <YOUR_GITHUB_REPO_URL>
   cd vaxtrack-ai
   python -m venv .venv
   source .venv/bin/activate   # On Windows: .venv\Scripts\activate
   ```
2. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
3. Configure environment variables (never commit `.env`):
   ```bash
   cp .env.example .env
   # Add your OPENAI_API_KEY inside .env (or export it in your shell)
   export OPENAI_API_KEY="your-key-here"
   ```

## Run Commands
- **Start Interactive Streamlit Web UI:**
  ```bash
  streamlit run streamlit_app.py
  ```
- **Start Callable FastAPI Backend (Swagger UI at `http://127.0.0`):**
  ```bash
  uvicorn fastapi_app:api --reload --port 8000
  ```
- **Run Automated Use-Case Transcript Generator:**
  ```bash
  python run_demo.py
  ```
- **Run Automated Pytest Suite:**
  ```bash
  pytest -v test_vaccination_agent.py
  ```

docs/ holds the first-draft deliverable documents from iteration 0.
