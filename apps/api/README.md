# API

Run locally:
```bash
python -m venv .venv && source .venv/bin/activate
pip install -U pip
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000
```
