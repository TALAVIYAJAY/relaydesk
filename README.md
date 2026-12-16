# RelayDesk — Self-Hosted Live Chat Support Platform

A full-stack, multi-instance live chat support platform built with **FastAPI (async)**, **PostgreSQL + Alembic**, **Redis Pub/Sub**, **Arq**, **Next.js**, and a standalone **Shadow-DOM `widget.js`**.

## Quickstart (One Command)

```bash
docker compose up --build
```

Once running:
- **Staff Dashboard (Admin & Agent):** `http://localhost`
- **API Docs (Swagger OpenAPI):** `http://localhost/docs`
- **Widget Bundle:** `http://localhost/widget.js`
- **Demo Website (separate origin):** `http://localhost:8080`
- **Mailpit Email UI:** `http://localhost:8025`

### Seeded Admin Credentials
- **Email:** `admin@relaydesk.local`
- **Password:** `Admin@12345`

## Environment Variables
All defaults are provided in `.env.example` (loaded automatically by `docker-compose.yml`). Key variables:
- `DATABASE_URL` — Async PostgreSQL connection string (`asyncpg`)
- `REDIS_URL` — Redis connection string
- `JWT_SECRET`, `VISITOR_TOKEN_SECRET` — Signing keys for staff & visitor JWTs
- `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `ADMIN_NAME` — Initial seeded admin account
- `WIDGET_HOST`, `API_HOST`, `CORS_ORIGINS` — Hosts used in generated widget snippets & CORS
- `SMTP_HOST`, `SMTP_PORT`, `SMTP_FROM` — Mailpit / SMTP settings

## Running Tests

```bash
docker compose exec backend-1 pytest -v
```

## Running the Load Test (Locust)

1. Create an inbox in the Admin Dashboard (allow origin `http://localhost:8080`, disable pre-chat form for load testing) and copy its `widget_key`.
2. Run Locust inside the backend container (or locally with `locust`):

```bash
docker compose exec -e LOAD_WIDGET_KEY=<YOUR_WIDGET_KEY> backend-1 \
  locust -f /loadtest/locustfile.py --headless -u 1000 -r 50 -t 2m --host http://nginx
```

*(Mount or run from repo root with `locust -f loadtest/locustfile.py --host http://localhost`.)*

## Known Gaps
- **Widget rate limit UI:** Exceeding the visitor message rate limit returns an error frame over WebSocket, which is currently ignored silently in `widget.js` rather than showing a toast banner.
- **Staff WS inbox auto-subscribe:** If an admin creates a brand-new inbox while an agent's `/ws/staff` socket is already open, the agent should refresh the dashboard to subscribe to the new inbox channel.
- **Load test in CI:** `loadtest/locustfile.py` is provided for manual/local execution against the Docker Compose stack and is not executed automatically inside `pytest`.
