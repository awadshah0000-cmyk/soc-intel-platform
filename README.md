# SOC Intel Platform

Enterprise-grade Security Operations Center (SOC) Intelligence Platform for alert triage, investigation, and threat intelligence enrichment.

## Architecture

- **Backend**: Python 3.12 / FastAPI / SQLAlchemy 2.0
- **Frontend**: Next.js 15 / React 19 / TypeScript / Tailwind CSS v4
- **Infrastructure**: Docker Compose / Redis / Celery

## Quick Start

```bash
# Backend
cd backend
python -m venv .venv
source .venv/bin/activate  # or .venv\Scripts\activate on Windows
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# Frontend
cd frontend-next
npm install
npm run dev
```

## Project Structure

```
├── backend/           # FastAPI backend service
├── frontend-next/     # Next.js frontend application
├── docs/              # Architecture and design documentation
├── agent-state/       # AI agent operational memory
├── docker-compose.yml # Docker orchestration
└── README.md
```

## Development

See `docs/` for architecture decisions and implementation guidelines.

## License

Proprietary — internal use only.
