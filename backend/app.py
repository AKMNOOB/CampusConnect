"""CampusConnect API.

The API intentionally has no authentication or authorization middleware. A
client supplies a user's UUID as ``user_id`` when it needs user-specific data.
"""

import os
from typing import Any

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from uuid import uuid4
from threading import Lock
from postgrest import APIError
from supabase import Client, create_client

load_dotenv()

SUPABASE_URL = os.environ.get("NEXT_PUBLIC_SUPABASE_URL")
SUPABASE_KEY = os.environ.get("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY")
FRONTEND_ORIGINS = {
    origin.strip().rstrip("/")
    for origin in os.environ.get("FRONTEND_ORIGINS", "*").split(",")
    if origin.strip()
}

if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError(
        "NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY "
        "must be set in the environment."
    )
app = Flask(__name__)
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
event_locks: dict[str, Lock] = {}
event_locks_guard = Lock()


@app.after_request
def add_cors_headers(response):
    """Allow the configured Vercel origin(s), with wildcard local fallback."""
    request_origin = request.headers.get("Origin", "").rstrip("/")
    if "*" in FRONTEND_ORIGINS:
        response.headers["Access-Control-Allow-Origin"] = "*"
    elif request_origin in FRONTEND_ORIGINS:
        response.headers["Access-Control-Allow-Origin"] = request_origin
        response.headers["Vary"] = "Origin"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, PATCH, DELETE, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Accept, Content-Type, X-User-Id, X-Event-Id, X-Organizer-Id"
    response.headers["Access-Control-Max-Age"] = "600"
    return response


def api_error(error: Exception, status_code: int = 500):
    """Return a consistent JSON error response for Supabase failures."""
    message = getattr(error, "message", str(error))
    return jsonify({"error": message}), status_code


def user_id_from_request() -> str | None:
    """Read the user UUID used by the unauthenticated user-specific route."""
    return request.args.get("user_id") or request.headers.get("X-User-Id")


def event_lock(event_id: str) -> Lock:
    with event_locks_guard:
        return event_locks.setdefault(event_id, Lock())


def get_event(event_id: str) -> dict[str, Any] | None:
    response = (
        supabase.table("events")
        .select("*")
        .eq("id", event_id)
        .maybe_single()
        .execute()
    )
    return enrich_event(response.data) if response.data else None


def enrich_event(event: dict[str, Any]) -> dict[str, Any]:
    count = supabase.table("registrations").select("id", count="exact").eq("event_id", event["id"]).execute().count or 0
    return {**event, "registration_count": count}


@app.route("/", methods=["GET"])
def index():
    return jsonify({"name": "CampusConnect API", "status": "ok"})


@app.route("/health", methods=["GET"])
def health():
    """Return a lightweight health response for Render and uptime checks."""
    return jsonify({"status": "ok"})


@app.route("/api/events", methods=["GET"])
def list_events():
    """Browse events, optionally filtered by status or organizer."""
    try:
        query = supabase.table("events").select("*")

        status = request.args.get("status")
        organizer_id = request.args.get("organizer_id")
        if status:
            query = query.eq("status", status)
        if organizer_id:
            query = query.eq("organizer_id", organizer_id)

        try:
            limit = min(max(int(request.args.get("limit", 100)), 1), 100)
            offset = max(int(request.args.get("offset", 0)), 0)
        except ValueError:
            return jsonify({"error": "limit and offset must be integers"}), 400

        response = query.range(offset, offset + limit - 1).execute()
        return jsonify([enrich_event(event) for event in (response.data or [])])
    except APIError as error:
        return api_error(error)


@app.route("/api/users", methods=["GET"])
def list_users():
    """List real users so the unauthenticated demo can select a role identity."""
    try:
        query = supabase.table("users").select("id,email,role")
        role = request.args.get("role")
        if role:
            query = query.eq("role", role)
        return jsonify(query.order("email").execute().data)
    except APIError as error:
        return api_error(error)


@app.route("/api/events", methods=["POST"])
def create_event():
    payload = request.get_json(silent=True) or {}
    organizer_id = payload.get("organizer_id") or request.headers.get("X-Organizer-Id")
    title, capacity = payload.get("title"), payload.get("capacity")
    if not organizer_id or not title or capacity is None:
        return jsonify({"error": "organizer_id, title and capacity are required"}), 400
    try:
        organizer = supabase.table("users").select("id,role").eq("id", organizer_id).maybe_single().execute().data
        if not organizer:
            return jsonify({"error": "Organizer not found"}), 404
        if str(organizer.get("role", "")).lower() != "organizer":
            return jsonify({"error": "Selected user is not an organizer"}), 403
        try:
            capacity = int(capacity)
        except (TypeError, ValueError):
            return jsonify({"error": "capacity must be an integer"}), 400
        if capacity < 1:
            return jsonify({"error": "capacity must be at least 1"}), 400
        data = {"id": str(uuid4()), "organizer_id": organizer_id, "title": title.strip(), "capacity": capacity, "status": payload.get("status", "upcoming")}
        return jsonify(supabase.table("events").insert(data).execute().data[0]), 201
    except APIError as error:
        return api_error(error)


@app.route("/api/events/<string:event_id>", methods=["PATCH", "DELETE"])
def mutate_event(event_id: str):
    payload = request.get_json(silent=True) or {}
    organizer_id = payload.get("organizer_id") or request.headers.get("X-Organizer-Id")
    try:
        event = get_event(event_id)
        if not event:
            return jsonify({"error": "Event not found"}), 404
        if organizer_id and event.get("organizer_id") != organizer_id:
            return jsonify({"error": "Only the event organizer can modify this event"}), 403
        if request.method == "DELETE":
            supabase.table("registrations").delete().eq("event_id", event_id).execute()
            supabase.table("events").delete().eq("id", event_id).execute()
            return jsonify({"deleted": True})
        updates = {key: payload[key] for key in ("title", "capacity", "status") if key in payload}
        if "capacity" in updates:
            updates["capacity"] = int(updates["capacity"])
            count = supabase.table("registrations").select("id", count="exact").eq("event_id", event_id).execute().count or 0
            if updates["capacity"] < count:
                return jsonify({"error": f"Capacity cannot be lower than {count} current registrations"}), 409
        if not updates:
            return jsonify(event)
        return jsonify(supabase.table("events").update(updates).eq("id", event_id).execute().data[0])
    except (APIError, ValueError) as error:
        return api_error(error, 400 if isinstance(error, ValueError) else 500)


@app.route("/api/events/<string:event_id>", methods=["GET"])
def event_details(event_id: str):
    """Return one event by UUID."""
    try:
        event = get_event(event_id)
        if event is None:
            return jsonify({"error": "Event not found"}), 404
        return jsonify(event)
    except APIError as error:
        return api_error(error)


@app.route("/api/registrations", methods=["POST"])
def create_registration():
    """Register a user for an event, returning 409 for duplicates/full events."""
    payload = request.get_json(silent=True) or {}
    user_id = payload.get("user_id") or request.headers.get("X-User-Id")
    event_id = payload.get("event_id") or request.headers.get("X-Event-Id")

    if not user_id or not event_id:
        return jsonify({"error": "user_id and event_id are required"}), 400

    try:
        lock = event_lock(event_id)
        with lock:
            return _create_registration_locked(user_id, event_id)
    except APIError as error:
        message = getattr(error, "message", str(error))
        if "duplicate" in message.lower() or "unique" in message.lower():
            return jsonify({"error": "User is already registered for this event"}), 409
        return api_error(error)


def _create_registration_locked(user_id: str, event_id: str):
    try:
        user = (
            supabase.table("users")
            .select("id")
            .eq("id", user_id)
            .maybe_single()
            .execute()
        ).data
        if user is None:
            return jsonify({"error": "User not found"}), 404

        event = get_event(event_id)
        if event is None:
            return jsonify({"error": "Event not found"}), 404
        if str(event.get("status") or "upcoming").lower() in {"closed", "completed"}:
            return jsonify({"error": "Registration is closed for this event"}), 409

        existing = (
            supabase.table("registrations")
            .select("id")
            .eq("user_id", user_id)
            .eq("event_id", event_id)
            .limit(1)
            .execute()
        ).data
        if existing:
            return jsonify({"error": "User is already registered for this event"}), 409

        capacity = event.get("capacity")
        if capacity is not None:
            registration_count = (
                supabase.table("registrations")
                .select("id", count="exact")
                .eq("event_id", event_id)
                .execute()
            )
            if (registration_count.count or 0) >= capacity:
                return jsonify({"error": "Event is at capacity"}), 409

        response = (
            supabase.table("registrations")
            .insert({"user_id": user_id, "event_id": event_id})
            .execute()
        )
        return jsonify(response.data[0]), 201
    except APIError as error:
        message = getattr(error, "message", str(error))
        if "duplicate" in message.lower() or "unique" in message.lower():
            return jsonify({"error": "User is already registered for this event"}), 409
        return api_error(error)


@app.route("/api/registrations/<string:registration_id>", methods=["DELETE"])
def delete_registration(registration_id: str):
    user_id = user_id_from_request() or (request.get_json(silent=True) or {}).get("user_id")
    if not user_id:
        return jsonify({"error": "user_id query parameter is required"}), 400
    try:
        registration = supabase.table("registrations").select("id,event_id,user_id").eq("id", registration_id).maybe_single().execute().data
        if not registration:
            return jsonify({"error": "Registration not found"}), 404
        if registration.get("user_id") != user_id:
            return jsonify({"error": "You can only remove your own registration"}), 403
        with event_lock(registration["event_id"]):
            supabase.table("registrations").delete().eq("id", registration_id).eq("user_id", user_id).execute()
        return jsonify({"deleted": True})
    except APIError as error:
        return api_error(error)


@app.route("/api/me/registrations", methods=["GET"])
def my_registrations():
    """Return registrations for the UUID supplied via query or X-User-Id."""
    user_id = user_id_from_request()
    if not user_id:
        return jsonify({"error": "user_id query parameter is required"}), 400

    try:
        response = (
            supabase.table("registrations")
            .select("*")
            .eq("user_id", user_id)
            .order("created_at", desc=True)
            .execute()
        )
        return jsonify(response.data)
    except APIError as error:
        return api_error(error)


@app.route("/api/events/<string:event_id>/registrations", methods=["GET"])
def event_registrations(event_id: str):
    """Return every registration for an event (no auth/ownership checks)."""
    try:
        if get_event(event_id) is None:
            return jsonify({"error": "Event not found"}), 404

        response = (
            supabase.table("registrations")
            .select("*, users(email,role)")
            .eq("event_id", event_id)
            .order("created_at", desc=True)
            .execute()
        )
        return jsonify(response.data)
    except APIError as error:
        return api_error(error)


if __name__ == "__main__":
    app.run(
        host=os.environ.get("HOST", "0.0.0.0"),
        port=int(os.environ.get("PORT", "5000")),
        debug=os.environ.get("FLASK_DEBUG", "false").lower() == "true",
    )

