# CampusConnect API

Flask API for CampusConnect, backed by Supabase.

## Project layout

- `backend/app.py` — Flask application entry point
- `backend/requirements.txt` — production dependencies
- `frontend/` — React/Vite dashboard for students and organizers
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

## Run the frontend locally

1. Copy `frontend/.env.example` to `frontend/.env` and set `VITE_API_URL` (the
   default is `http://localhost:5000`). Add the Supabase URL and publishable key
   to enable Supabase Realtime; polling remains enabled when they are omitted.
2. Install and start the Vite app:

   ```powershell
   cd frontend
   npm install
   npm run dev
   ```

The app intentionally has no login flow. It loads real users from `/api/users`
and lets the operator select a Student or Organizer identity from the role
switcher.

## Deploy the frontend to Vercel

Import the repository into Vercel with **Root Directory** set to `frontend`.
The checked-in [`frontend/vercel.json`](./frontend/vercel.json) configures the
Vite build and SPA fallback. Set these Vercel Project Environment Variables for
the **Production** environment:

```text
VITE_API_URL=https://<your-render-service>.onrender.com
VITE_SUPABASE_URL=<your-supabase-project-url>
VITE_SUPABASE_PUBLISHABLE_KEY=<your-supabase-publishable-key>
```

Set the Render environment variable `FRONTEND_ORIGINS` to the deployed Vercel
origin, for example `https://campusconnect.vercel.app` (comma-separate preview
origins if needed). Keep `VITE_API_URL` on HTTPS in production.

## API routes

- `GET /api/events`
- `GET /api/events/<event_id>`
- `POST /api/registrations`
- `GET /api/me/registrations`
- `GET /api/events/<event_id>/registrations`
- `GET /api/users`
- `POST /api/events`
- `PATCH /api/events/<event_id>`
- `DELETE /api/events/<event_id>`
- `DELETE /api/registrations/<registration_id>`

The API currently expects a caller-supplied user UUID and does not provide authentication or authorization middleware. Add authentication before exposing user-specific or organizer data publicly.
