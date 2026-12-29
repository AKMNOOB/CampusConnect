"""CampusConnect API.

The API intentionally has no authentication or authorization middleware. A
client supplies a user's UUID as ``user_id`` when it needs user-specific data.
"""

import os
from typing import Any

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from postgrest import APIError
from supabase import Client, create_client

load_dotenv()

SUPABASE_URL = os.environ.get("NEXT_PUBLIC_SUPABASE_URL")
SUPABASE_KEY = os.environ.get("NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY")

if not SUPABASE_URL or not SUPABASE_KEY:
    raise RuntimeError(
        "NEXT_PUBLIC_SUPABASE_URL and NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY "
        "must be set in the environment."
    )

app = Flask(__name__)
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)


@app.after_request
def add_cors_headers(response):
    """Allow browser clients from any origin to call this API."""
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    response.headers["Access-Control-Allow-Headers"] = "Content-Type, X-User-Id"
    return response


def api_error(error: Exception, status_code: int = 500):
    """Return a consistent JSON error response for Supabase failures."""
    message = getattr(error, "message", str(error))
    return jsonify({"error": message}), status_code


def user_id_from_request() -> str | None:
    """Read the user UUID used by the unauthenticated user-specific route."""
    return request.args.get("user_id") or request.headers.get("X-User-Id")


def get_event(event_id: str) -> dict[str, Any] | None:
    response = (
        supabase.table("events")
        .select("*")
        .eq("id", event_id)
        .maybe_single()
        .execute()
    )
    return response.data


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
        return jsonify(response.data)
    except APIError as error:
        return api_error(error)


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
    user_id = payload.get("user_id")
    event_id = payload.get("event_id")

    if not user_id or not event_id:
        return jsonify({"error": "user_id and event_id are required"}), 400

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
            .select("*")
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
