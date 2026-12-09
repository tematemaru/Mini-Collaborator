# Project Setup and Workflow

## Initial Setup
The project requires a virtual environment (`venv`) and specific dependencies.

1.  **Create venv:**
    *   **Linux/Mac:** `python3 -m venv venv`
    *   **Windows:** `python -m venv venv`
2.  **Activate venv:**
    *   **Linux/Mac:** `source venv/bin/activate`
    *   **Windows:** `venv\Scripts\activate`
3.  **Install Dependencies:**
    *   Runtime only: `pip install -r requirements.txt`
    *   For development and tests: `pip install -r requirements-dev.txt` (includes the runtime list plus `pytest`, `httpx2` and `ruff`)
4.  **Environment:** Copy the sample environment file:
    *   `cp .env.sample .env`

## Running the Application
The main application entry point is via `run.py`.

*   **Local Run:** `python run.py`

## Tests and Lint
*   **Tests:** `pytest`
*   **Lint:** `ruff check .` (`ruff check --fix .` applies the fixes)
*   CI runs both on every push and pull request — see `.github/workflows/ci.yml`.

## Deployment / Docker
For containerized deployment, use the provided `Dockerfile`:
*   `docker build -t mini-collaborator .`
*   `docker run -p 8000:8000 --env-file .env mini-collaborator`
*   The container starts with `python run.py`, so `HOST`, `PORT` and `DEBUG` from the env file apply inside it. Changing `PORT` means changing the `-p` mapping too.
*   Map the DNS port separately (`-p 1053:53/udp`) — the host's `53` is usually taken by the system resolver.

## Notes
*   The application uses FastAPI, with core dependencies including `fastapi`, `uvicorn`, and `sqlalchemy`.
*   Always ensure the virtual environment is active before running development or test commands.