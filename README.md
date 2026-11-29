# Smart Insole Analytics

A full-stack research platform for characterising BaTiO₃/PVDF piezoelectric insole sensors. It ingests oscilloscope recordings, cleans and analyses the signals, detects individual taps, flags unusual pulses, quantifies and compensates sensitivity drift, compares compositions, suggests the next composition to fabricate, and produces PDF reports. Every number on screen is computed by the backend from stored recordings; synthetic and modelled values are always labelled as such.

The four recordings supplied with the project (0, 10, 20 and 30 wt% BaTiO₃, Tektronix MSO24 exports) are in `sample_data/` and can be loaded with one command.

**Label correction (30 November 2026).** The 20 wt% and 30 wt% recordings were originally filed under each other's names. The two files in `sample_data/` have been swapped, and the tests, validation documents, screenshots and example report now use the corrected labels. The bar charts on the Material comparison page now carry error bars: each bar is the median over taps with the interquartile range (25th to 75th percentile) as whiskers, and the drift bar shows its 95% block-bootstrap interval. The raw audit outputs in `docs/audit/*.json` and the log in `docs/qa/final_verification_log.txt` were produced before the correction and still use the old labels, so in those files read 20 wt% as 30 wt% and the reverse. A deployment seeded before this date (including the hosted demo) keeps the old labels until its database is re-seeded.

## Stack

| Layer | Technology |
|---|---|
| Frontend | Next.js 16 (App Router) with React 19, TypeScript, Tailwind CSS, shadcn-style Radix components, Lucide icons, Plotly (zoom, pan, legend toggling, PNG export) |
| Backend | Python 3.12+, FastAPI 0.165 (Starlette 1.10), NumPy, SciPy, pandas, scikit-learn, Matplotlib, ReportLab |
| Database | PostgreSQL 16 with SQLAlchemy 2 and Alembic migrations |
| Deployment | Dockerfiles for backend and frontend, Docker Compose with health checks |

## Repository layout

```
backend/
  app/
    api/                 FastAPI routers (system, experiments, datasets, analysis, insights, synthetic/gait, reports)
    signal_processing/   file parsing and inspection, filters, spectra and SNR, tap detection and features
    anomaly/             Isolation Forest, LOF and robust z-score detection with explanations
    drift/               drift models, bootstrap confidence intervals, compensation methods
    optimization/        Gaussian-process regression and Bayesian optimisation
    ml/                  synthetic signal generator and ground-truth evaluation
    reports/             PDF report builder
    services/            pipeline orchestration, background jobs, storage, summaries
    models/ schemas/ database/ core/ utils/
  alembic/               database migrations
  scripts/seed_experiments.py   loads and analyses the sample recordings
  tests/                 83 pytest tests (unit, API, real-data regression, ML-audit and QA regressions)
frontend/
  src/app/               13 dashboard sections plus experiment detail
  src/components/        UI kit, charts, layout
  src/features/          experiment forms, upload, dataset panel, filter pipeline
  src/services/api.ts    typed API client
  src/__tests__/         23 Vitest tests
sample_data/             the four measured recordings
docs/                    screenshots, an example report, validation, ML audit, design review, production readiness
docs/qa/                 black-box API probe, edge-case upload, failure and browser end-to-end scripts
docker-compose.yml
```

## Run with Docker (recommended)

Requires Docker with Compose v2.

```bash
cp .env.example .env
# Replace the example password; the API refuses to start in production with "change_me":
sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 24)/" .env
docker compose up --build -d    # PostgreSQL, API on :8000, web app on :3000
docker compose --profile seed run --rm seed   # optional: load and analyse the four sample recordings
```

Open http://localhost:3000. Interactive API documentation is at http://localhost:8000/docs (OpenAPI JSON at `/openapi.json`).

The backend container runs `alembic upgrade head` before starting, so the schema is created automatically. Database files live in the `pgdata` volume and uploaded recordings, caches and reports in the `appdata` volume, so data survive `docker compose down` and restarts. `docker compose down -v` deletes them.

`NEXT_PUBLIC_API_URL` is compiled into the frontend at build time and must be the API address as seen from the user's browser. If you deploy on another host, set it and `CORS_ORIGINS` in `.env` and rebuild.

## Run locally without Docker

Prerequisites: Python 3.12 or newer, Node.js 20.9 or newer, PostgreSQL 14 or newer.

**1. Database**

```bash
createuser -P insole            # choose a password
createdb -O insole insole
createdb -O insole insole_test  # only needed for the backend tests
```

**2. Backend**

```bash
cd backend
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # put your database password in DATABASE_URL
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

**3. Frontend** (new terminal)

```bash
cd frontend
npm ci
cp .env.example .env.local
npm run dev                      # or: npm run build && npm start
```

**4. Sample data** (optional, with the backend running)

```bash
cd backend && python scripts/seed_experiments.py
```

This creates the four experiments, uploads the CSV files with the same settings used during development (500 s analysis window; the 0 wt% file concatenates its two captures with the join marked), runs the full analysis and adds one cited literature point for the optimisation page. Expect about one minute.

## Tests and checks

```bash
cd backend && TEST_DATABASE_URL=postgresql+psycopg://insole:YOUR_PASSWORD@localhost:5432/insole_test pytest   # 83 tests
cd frontend && npm test                    # 23 Vitest tests
cd frontend && npm run typecheck && npm run build
```

Backend tests cover file parsing and inspection, filters, tap detection against synthetic ground truth, anomaly and drift methods, compensation on held-out data, the optimiser, every API workflow including uploads, validation errors and deletion, regression checks on the real recordings, and regression tests for the fixes from the ML audit (`docs/ML_VALIDATION_REPORT.md`). Frontend tests cover navigation, form and file validation, the upload workflow, experiment listing and deletion with confirmation, chart rendering and the API client's error handling.

## Configuration

| Variable | Where | Purpose |
|---|---|---|
| `DATABASE_URL` | backend | SQLAlchemy URL, e.g. `postgresql+psycopg://user:pass@host:5432/insole` |
| `DATA_DIR` | backend | Storage for original uploads, signal caches and reports |
| `CORS_ORIGINS` | backend | Comma-separated list of allowed browser origins |
| `MAX_UPLOAD_MB` | backend | Upload size limit (default 100) |
| `ENVIRONMENT` | backend | `development` (default) or `production`; production hides error details and refuses the example password |
| `UVICORN_WORKERS` | backend container | Number of API processes (default 1). Keep 1: analysis jobs run inside the API process, and a restarting worker marks unfinished jobs as interrupted |
| `LOG_LEVEL` | backend | Logging level (default INFO) |
| `NEXT_PUBLIC_API_URL` | frontend | API base URL used by the browser |
| `POSTGRES_*` | compose | Database credentials for the Compose stack |

No credentials are stored in code. Real `.env` files are excluded from the repository; only `.env.example` templates are included.

## Security notes

- **No authentication.** The platform is built for one research group on a trusted network. Before exposing it to the internet, put it behind a reverse proxy that adds authentication and HTTPS.
- **Uploads** are limited by size before the body is read (`MAX_UPLOAD_MB`, enforced on `Content-Length` and on streamed bodies), by extension and content sniffing, and for Excel files by decompressed size (300 MB, and at most 100:1 compression). Files are parsed without executing content, stored under server-generated names (the client's name is reduced to a safe base name) with a SHA-256 checksum, and kept unchanged for download.
- **Input validation.** All request bodies are validated with Pydantic, including lengths that match the database columns, NUL characters, and stored analysis settings, which are checked with the same models as the analysis endpoints. Database access goes through SQLAlchemy with bound parameters.
- **Errors.** With `ENVIRONMENT=production`, unexpected errors return only a short reference (the full traceback is in the server log) and failed jobs record a reason without a traceback. A database outage returns 503, and `/api/health` returns 503 while the database is unreachable; `/health` is a liveness check only.
- **Headers and CORS.** Both services send `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` and `Permissions-Policy`. CORS is limited to `CORS_ORIGINS`, without credentials.
- **Configuration.** The API refuses to start in production while the database password is the example value. `ENVIRONMENT` accepts only `development` or `production`. Both containers run as non-root users, and the database port is not published by Compose.
- **Dependencies.** `npm audit` and `pip-audit` reported no known vulnerabilities on 29 November 2026.

## Using the platform

1. **Data Upload**: create an experiment, then upload a CSV, TXT, TSV, DAT or XLSX file. The platform reads instrument headers, reconstructs the time axis from the stated sampling interval when the time column is quantised, detects repeated captures and reports duplicates, gaps and outlier samples. Column mapping, capture selection and the analysis window can be changed on the experiment page.
2. **Signal Analysis**: build a filter pipeline (moving average, median, Butterworth low or high pass, tracked mains subtraction or a mains notch with harmonics, baseline removal, normalisation), compare raw and processed signals, view FFT or Welch PSD and SNR, and export the processed window as CSV.
3. **Tap Detection**: adaptive or global thresholds with hysteresis, minimum distance and prominence; a phase-locked periodic mode recovers weak taps. Eleven features per tap are stored and downloadable as CSV.
4. **Anomaly Detection**: Isolation Forest, Local Outlier Factor or a robust z-score rule, with score distributions, per-tap drivers and waveform overlays. Categories are hypotheses, never diagnoses.
5. **Drift Compensation**: constant, linear and exponential models with bootstrap confidence intervals, a first-versus-last-window test and stability labels; four compensation methods judged only on a held-out segment.
6. **Material Comparison** and **Material Optimization**: a transparent weighted score with adjustable weights, and a Gaussian-process model with expected improvement and information gain.
7. **Synthetic Data Lab**: labelled synthetic signals with known taps, drift and spikes for testing the algorithms.
8. **Reports**: PDF reports with selectable sections and experiments.
9. **Gait Monitoring**: the planned architecture and a schema-checked ingestion endpoint for future walking datasets. No gait model is trained.

See `docs/VALIDATION.md` for what the current data do and do not establish, and `docs/ML_VALIDATION_REPORT.md` for the independent audit of every algorithm (findings, evidence, fixes and before/after results). Its reproduction scripts are in `docs/audit/`. `docs/DESIGN_REVIEW.md` records the product design audit of every page, with before and after accessibility results.
