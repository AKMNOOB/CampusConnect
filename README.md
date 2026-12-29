# CampusConnect API

Flask API for CampusConnect, backed by Supabase.

## Project layout

- `backend/app.py` — Flask application entry point
- `backend/requirements.txt` — production dependencies
- `render.yaml` — Render Blueprint for the web service

## Run locally

1. Create a virtual environment with Python 3.11 or newer.
2. Install dependencies:

   ```powershell
   python -m pip install -r backend/requirements.txt
   ```

3. Copy `backend/.env.example` to `backend/.env` and set the two Supabase values.
4. Start the API:

   ```powershell
   python backend/app.py
   ```

The API listens on `http://localhost:5000` by default. `GET /health` is a dependency-free health check; `GET /` returns the API status.

## Deploy to Render

1. Push this repository to GitHub. Do not commit `backend/.env`; it is ignored by Git.
2. In Render, choose **New → Blueprint** and select the GitHub repository.
3. Render will use `render.yaml`, build from `backend`, and start Gunicorn on Render's `$PORT`.
4. Set `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY` when Render prompts for them.

The service health check is `GET /health`.

## API routes

- `GET /api/events`
- `GET /api/events/<event_id>`
- `POST /api/registrations`
- `GET /api/me/registrations`
- `GET /api/events/<event_id>/registrations`

The API currently expects a caller-supplied user UUID and does not provide authentication or authorization middleware. Add authentication before exposing user-specific or organizer data publicly.
