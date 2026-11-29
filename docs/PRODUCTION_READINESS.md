# Production readiness report: Smart Insole Analytics

Date of the QA pass: 29 November 2026. This report records what was actually run, what it found, what was fixed, and what still stands between the application and a production deployment. Nothing here describes a deployment to a public host: the application was deployed and tested only with Docker Compose inside an isolated test machine.

## Verdict

The application is **ready for its intended use**: a single research group running it with Docker Compose on a trusted network. A clean build from the delivered archive starts, migrates its database, seeds the sample recordings, passes every automated suite and the browser journey, survives container removal with its data intact, and has no known vulnerable dependencies.

It is **not ready to be exposed to the internet** as it stands. The blocking gaps are the absence of authentication and HTTPS, and the absence of backups. These are listed with the other remaining risks at the end.

## How it was tested

Everything below was run from the delivered archive unpacked into an empty directory, following the README. Two adjustments belong to the test machine, not to the project: Docker Hub rate-limited image pulls, so base images came from Google's public Docker Hub mirror (`mirror.gcr.io`); and the machine's outbound proxy re-signs TLS, so the build-time base images were given the proxy's certificate and builds were passed the proxy address. The project's Dockerfiles and `docker-compose.yml` were used unchanged. A SHA-256 manifest of every non-documentation file in the archive was taken before the final run and checked against the delivered archive.

| Area | What ran | Result on the final build |
| --- | --- | --- |
| Clean deployment | Unzip, `.env` from the README with a generated password, `docker compose build`, `docker compose up -d` | All three containers healthy; migration applied to an empty database; API in production mode |
| API black-box probe | 148 checks against the empty deployed database: every endpoint, the full workflow, invalid identifiers, request validation, uploads, size limits, settings, headers, CORS, cascading deletion | 148 passed, 0 failed |
| Edge-case files | Two rows, NaN, infinity, all-zero, constant and decreasing time, path-traversal and NUL file names, semicolon with decimal commas, values of 1e300, an Excel decompression bomb, each uploaded and analysed | Every file either analysed or was refused with a stated reason; no server errors |
| Failure handling | Two simultaneous analyses; deleting an experiment while its analysis runs; killing the API mid-job; stopping the database under a running API | All handled; details below |
| Seeding | `docker compose --profile seed run --rm seed` | 1,465, 3,993, 3,357 and 2,466 taps for 0, 10, 20 and 30 wt%, identical to development |
| Backend tests | 83 pytest tests inside the production image, with the sample data mounted | 83 passed |
| Frontend tests | 23 Vitest tests, TypeScript check and production build, from `npm ci` | All passed |
| Browser journey | Create an experiment on the Upload page, upload a recording, run the analysis, open the experiment, signal, taps, anomaly and drift pages, generate and download a PDF report, reload | All 10 steps passed; no console errors; no HTTP error responses |
| Persistence | `docker compose down` then `up`, comparing totals, report list and the stored PDF's checksum | Identical before and after |
| Page audit | All 14 routes at desktop and phone sizes: axe-core 4.10, console and network errors, horizontal overflow, a click on every visible button | 0 violations, 0 errors, 0 overflow, 0 buttons without effect |
| Responsiveness | `/api/health` latency while an 8.7 MB recording uploads | See finding 21 |
| Dependencies | `npm audit` (all dependencies) and `pip-audit` (requirements.txt) | No known vulnerabilities |
| Local install | The README's non-Docker steps in the clean copy: new virtualenv, `alembic upgrade head`, seed script, `npm ci`, build, start | Worked; the browser showed "API connected" and the seeded totals |

## Defects found and fixed

Each item was reproduced before it was fixed, and each fix has a regression test (backend `tests/test_qa_regressions.py`, frontend `src/__tests__/api.test.ts`) or is exercised by the probes in `docs/qa/`.

### Security

1. **Vulnerable web framework.** `next@14.2.21` carried 21 published advisories, including critical remote code execution in the image optimiser, and a high-severity PostCSS issue. Upgraded to Next.js 16.4.6 with React 19. The Vitest 2 toolchain (development only) carried a critical advisory and was moved to Vitest 5 and Vite 8. `npm audit` now reports nothing.
2. **Vulnerable API stack.** Starlette 0.41.3 had 14 advisories, python-multipart 0.0.20 had 12 and pytest 8.3.4 had 2. Upgraded to FastAPI 0.165 (Starlette 1.10), python-multipart 0.0.34, uvicorn 0.55 and pytest 9.2. `pip-audit` now reports nothing, and all tests and probes pass on the new versions.
3. **Upload size checked too late.** The limit was enforced only after the framework had already received and spooled the whole request to disk. A new middleware rejects oversized bodies from `Content-Length` before reading, and counts bytes for streamed bodies without a length. JSON bodies are limited to 5 MB.
4. **Excel decompression bomb.** A 305 kB workbook that expands to about 110 MB was accepted after 32 seconds of parsing. Workbooks that would expand beyond 300 MB, or compress more than 100 to 1, are now refused before parsing, in well under a second.
5. **Error responses leaked internals.** Unexpected errors returned the exception text, including SQL statements with parameter values. In production they now return a short reference that matches the full entry in the server log.
6. **Job records exposed tracebacks.** A failed analysis stored the last lines of the Python traceback, with server file paths, and `/api/jobs` returned it to any client. Jobs and reports now store the user-facing reason for expected problems, and a reference otherwise.
7. **Stored settings were not validated.** Settings names were checked but values were not, so one bad value (for example a text threshold) would have broken every later analysis. Each section is now validated with the same model the analysis endpoints use.
8. **CORS allowed credentials** the application never uses. Credentials are now off and methods and headers are restricted.
9. **No security headers.** Both the API and the web server now send `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy` and `Permissions-Policy`.
10. **Example password accepted in production.** The API now refuses to start in production while the database password is `change_me`, with a message that says what to change.
11. **Unchecked environment name.** A typo such as `ENVIRONMENT=prod` would have silently kept development error detail. Only `development` and `production` are accepted.

### Correctness and robustness

12. **Text longer than its database column caused a 500.** `sensor_id`, notes, reference-point notes and gait dataset names had no length limits on some endpoints. They now match the columns and return 422.
13. **NUL characters caused a database error.** They are now refused during validation with a clear message, in every free-text field and in stored settings.
14. **`preview?rows=-5` returned the whole recording**, because a negative count makes pandas drop rows from the end instead of taking them from the start. Row counts, job list limits and synthetic preview lengths are now bounded.
15. **The synthetic generator accepted settings needing about 10^10 samples**, enough to exhaust memory. Requests are now limited to 5 million samples, with a message saying what to change.
16. **The optimiser recommended a composition from a single data point.** With one measured composition it still fitted a Gaussian process and suggested a "next composition", which came entirely from the model's assumptions. It now requires at least two measured compositions, rejects `x_min ≥ x_max`, and refuses to normalise a metric that is not positive.
17. **Invalid upload options were silently changed or accepted.** An unknown capture mode was quietly replaced with "first", and a window ending before it started was stored. Both now return 422.
18. **A two-row file was marked ready**, and its analysis then failed with "array of sample points is empty". Files with fewer than 500 rows are refused at upload with the reason. An analysis window shorter than 500 samples or 2 seconds fails with a message saying how to fix it.
19. **A fresh install logged errors on the optimisation page.** "No result yet" was answered with 404, which browsers log as an error. It is now 204.
20. **A database outage produced opaque 500s, while `/api/health` still answered 200.** Database outages now return 503 with a plain message, `/api/health` returns 503 so monitors and load balancers can see it, and the sidebar shows "Database unreachable" instead of "API unreachable".
21. **Uploads froze the whole API.** The upload endpoint parsed files on the event loop. During an 8.7 MB upload a health check took 1.56 s instead of 4 ms. Parsing now runs in the thread pool, and the worst health check during the same upload fell to 0.25 to 0.32 s, with the median unchanged. The remaining pause is contention for Python's global interpreter lock while pandas parses.
22. **Deleting an experiment left an empty upload folder.** It is now removed.
23. **An analysis setting could name a capture that does not exist.** It is now refused.
24. **"Generate PDF" could be pressed before the experiment list loaded**, which produced the misleading message "Select at least one experiment." The button now waits for the list.
25. **Every read triggered a CORS preflight.** The API client sent `Content-Type: application/json` on GET requests, which doubled the number of requests. The header is now sent only with JSON bodies.

### Behaviour verified, no change needed

- Two analyses of the same experiment started together both complete, and the latest result is consistent.
- Deleting an experiment while its analysis runs removes the experiment and its job record. The orphaned background job then fails on a foreign-key check, so no rows or files are left behind.
- Killing the API during an analysis leaves the job marked "Interrupted by a server restart", and rerunning it succeeds.
- When the database returns after an outage, the API recovers without a restart.
- Path components in uploaded file names are discarded (`../../etc/cron.d/x.csv` is stored as `x.csv` under a generated name).
- Files with a constant or decreasing time column are held for the user to confirm a sampling interval, as designed.
- Docker's restart policy brought the frontend back within seconds when its server process was killed during testing.

## Startup commands

These are the commands that were run. On macOS, `sed -i` needs an empty argument (`sed -i ''`).

**With Docker (recommended)**

```bash
unzip insole-analytics.zip && cd insole
cp .env.example .env
sed -i "s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=$(openssl rand -hex 24)/" .env
docker compose up --build -d                      # PostgreSQL, API on :8000, web app on :3000
docker compose --profile seed run --rm seed       # optional: load and analyse the four sample recordings
```

Open http://localhost:3000. The API documentation is at http://localhost:8000/docs. `docker compose down` stops the stack and keeps the data; `docker compose down -v` deletes it. If the browser reaches the API at another address, set `NEXT_PUBLIC_API_URL` and `CORS_ORIGINS` in `.env` and rebuild.

**Backend tests inside the running stack**

```bash
source .env
docker compose exec -T db psql -U insole -d insole -c "CREATE DATABASE insole_test OWNER insole;"
docker compose run --rm -T --no-deps -v "$PWD/sample_data:/sample_data:ro" \
  -e TEST_DATABASE_URL="postgresql+psycopg://insole:${POSTGRES_PASSWORD}@db:5432/insole_test" \
  -e DATA_DIR=/tmp/testdata -e ENVIRONMENT=development --entrypoint python backend -m pytest -q
```

**Without Docker** (Python 3.12+, Node.js 20.9+, PostgreSQL 14+)

```bash
createuser -P insole && createdb -O insole insole
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env                              # put the database password in DATABASE_URL
alembic upgrade head
uvicorn app.main:app --port 8000                  # terminal 1
python scripts/seed_experiments.py                # optional, with the API running
cd ../frontend
npm ci
cp .env.example .env.local
npm run build && npm start                        # terminal 2, http://localhost:3000
```

**QA scripts** (from `docs/qa/`, against an empty database whose API has `MAX_UPLOAD_MB=20`)

```bash
python probe.py http://localhost:8000/api ../../sample_data
python edge_uploads.py http://localhost:8000/api
python failures.py http://localhost:8000/api ../../sample_data
python ui_e2e.py http://localhost:3000 ../../sample_data/10wt_batio3.csv   # needs Playwright and Chrome
```

## Remaining risks before a production deployment

| Risk | Severity for internet exposure | Recommendation |
| --- | --- | --- |
| No authentication or authorisation; anyone who can reach the ports can read, upload and delete | Blocking | Put both services behind a reverse proxy with single sign-on or at least basic authentication, or add authentication to the API |
| No HTTPS | Blocking | Terminate TLS at the reverse proxy |
| No backups of the `pgdata` and `appdata` volumes, and no tested restore | High | Schedule `pg_dump` and a copy of the data volume, and rehearse a restore |
| Analyses run inside the API process, without a queue or retries; a restart interrupts them | Medium | Acceptable for one group; use a job queue if usage grows. Keep `UVICORN_WORKERS=1` |
| Heavy parsing still competes with requests for the Python interpreter lock (pauses of about 0.3 s) | Low | A separate worker process would remove it |
| No rate limiting | Medium | Add it at the reverse proxy |
| No Content Security Policy (Plotly needs relaxed script and style rules) | Low | Add a tested policy at the proxy if required |
| Unexpected 500 responses do not carry CORS headers, so the browser shows a network error instead of the reference | Low | None were observed after the fixes; the reference is in the server log |
| The OpenAPI documentation is public | Low | Restrict `/docs` at the proxy if the API is exposed |
| The backend image includes the test suite and pytest, which makes in-container testing possible but enlarges the image | Low | Use a separate test image if image size matters |
| `NEXT_PUBLIC_API_URL` is compiled into the frontend | Note | Rebuild the frontend when the API address changes |

**Not tested:** load beyond a few concurrent requests, multi-host or cloud deployment, TLS termination, browsers other than Chrome, and Windows or macOS hosts.
