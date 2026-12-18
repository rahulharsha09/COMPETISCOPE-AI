# COMPETISCOPE AI

Cross-industry competitive intelligence agent for Product & Strategy.

## What is included

- React + Vite light enterprise dashboard
- FastAPI backend
- SQLite structured records
- Five industry configurations
- Competitor registry
- Intelligence event feed with sample/public-source labels
- Hindsight Cloud retain, recall and reflect adapter
- Groq-powered analysis using retrieved Hindsight memories
- RSS collector starter
- Clearly labelled synthetic sample data
- Separate SQLite analytical datasets with CSV, Hugging Face and Kaggle import paths

## Important prototype limitations

1. Public-source collection is intentionally conservative. The RSS collector only associates an item with a competitor when the competitor name appears in its title or summary. This is not a complete market-monitoring crawler.
2. Website extraction is a helper for user-supplied public URLs. Respect each site's terms, robots rules, rate limits and copyright.
3. Sample records are synthetic examples. Their `example.com` URLs are placeholders and must never be presented as real evidence.
4. Hindsight and Groq require your own API credentials. Without them, the application will show a clear configuration error or memory-only state.
5. The initial deployment configuration uses SQLite. For multiple backend instances, move structured storage to a managed database or use a single persistent disk and one backend instance. Do not deploy SQLite on ephemeral storage.
6. Add authentication, rate limiting, secret management, monitoring, and a persistent database before exposing this prototype to real customers.

## Run locally

### Backend

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Edit .env and add HINDSIGHT_API_KEY and GROQ_API_KEY
python seed_sample_data.py
uvicorn app.main:app --reload --port 8000
```

### Frontend

```bash
cd frontend
npm install
# Optional: set VITE_API_URL=http://localhost:8000 in frontend/.env
npm run dev
```

Open http://localhost:5173.

## Hindsight Cloud

Create an API key in the Hindsight Cloud Connect page and configure:

```env
HINDSIGHT_API_KEY=
HINDSIGHT_BASE_URL=https://api.hindsight.vectorize.io
```

The backend uses `hindsight-client` and creates one memory bank per industry. The first successful event retention initializes the bank. Test retain, recall and reflect through Memory Explorer and Strategic Analysis.

Official docs: https://docs.hindsight.vectorize.io/cloud/python-sdk/

## Groq

Configure:

```env
GROQ_API_KEY=
GROQ_MODEL=openai/gpt-oss-120b
```

The agent retrieves relevant memories from Hindsight, then passes those memories to Groq for cautious analysis. Verify model availability in your Groq account.

## Analytical datasets

Analytical dataset records are stored separately from competitor intelligence events. The Datasets page filters imports using the industry selector. CSV uploads require a name and industry; optional required columns can be supplied as comma-separated names. Missing cells are counted and duplicate rows are skipped by a stable content fingerprint. CSV uploads are limited to 25 MB.

Dataset routes: `GET /api/datasets`, `POST /api/datasets/import/csv` (multipart form), `GET /api/datasets/history`, `GET /api/datasets/{id}/statistics`, and `GET /api/datasets/{id}/records`. Explicit bounded remote imports are available at `POST /api/datasets/import/huggingface` and `POST /api/datasets/import/kaggle`; both default to 500 rows and cap at 1,000. Hugging Face uses streaming. Kaggle requires an explicit dataset ID and filename. Configure Kaggle credentials only in the backend environment supported by KaggleHub; never put them in Vite variables. Remote imports are never started during app startup.

Install the Python dependencies from `backend/requirements.txt`. Run the backend tests with `python -m pytest` from `backend/`.

## Deployment

- Frontend: Vercel. Set `VITE_API_URL` to your deployed backend URL.
- Backend: Render or equivalent Python hosting. Set all environment variables in the host's secret settings.
- Use a persistent disk for the SQLite file if using a single backend instance. For a production multi-instance deployment, use a managed relational database.
- Set `FRONTEND_ORIGIN` to the exact deployed frontend origin.
- Do not commit `.env`, API keys, database files, or private source material.

## Suggested demo

1. Load clearly labelled sample events.
2. Add a competitor and industry.
3. Ingest a verified public event.
4. Confirm it was retained in Hindsight.
5. Ask a follow-up question that requires historical context.
6. Show retrieved memories and the evidence used in the analysis.
7. Clearly distinguish facts, inferences and sample data.

## Hackathon checklist

- [ ] Configure Hindsight Cloud and demonstrate retain / recall / reflect
- [ ] Download and use Band AI desktop as required by the challenge
- [ ] Add real, verified source records
- [ ] Replace sample placeholder URLs before the final demo
- [ ] Add authentication and production storage before public release
- [ ] Publish clean documented GitHub repository
- [ ] Record demo video and prepare live demonstration
- [ ] Complete article, social post and video deliverables for every team member
