#!/usr/bin/env python3
"""
app.py — Desktop app for finding HR/recruiting/founder contacts at a company
and drafting short outreach email + LinkedIn messages from your resume profile.

Setup:
  pip install pywebview flask
  npm install -g firecrawl-cli

Run:
  python3 app.py
"""
import threading
from pathlib import Path

import webview
from flask import Flask, jsonify, request

import finder_core as core

BASE_DIR = Path(__file__).parent
CONTACTS_CSV = BASE_DIR / "contacts.csv"

app = Flask(__name__, static_folder=str(BASE_DIR / "static"), static_url_path="")


@app.route("/")
def index():
    return app.send_static_file("index.html")


# --- Firecrawl API key -------------------------------------------------

@app.route("/api/config", methods=["GET"])
def get_config():
    key = core.get_api_key()
    ai = core.get_ai_config()
    return jsonify({
        "has_api_key": bool(key),
        "masked_key": (key[:6] + "..." + key[-4:]) if key else "",
        "ai_configured": bool(ai["api_key"] and ai["base_url"] and ai["model"]),
        "ai_base_url": ai["base_url"],
        "ai_model": ai["model"],
    })


@app.route("/api/config", methods=["POST"])
def set_config():
    data = request.get_json(force=True)
    api_key = (data.get("api_key") or "").strip()
    if not api_key:
        return jsonify({"error": "API key cannot be empty"}), 400
    core.save_config({"firecrawl_api_key": api_key})
    return jsonify({"ok": True})


# --- AI provider (OpenAI-compatible: base_url + api_key + model) -------

@app.route("/api/ai-config", methods=["POST"])
def set_ai_config():
    data = request.get_json(force=True)
    base_url = (data.get("base_url") or "").strip()
    api_key = (data.get("api_key") or "").strip()
    model = (data.get("model") or "").strip()
    if not base_url or not api_key or not model:
        return jsonify({"error": "Base URL, API key, and model are all required"}), 400
    core.save_config({"ai_base_url": base_url, "ai_api_key": api_key, "ai_model": model})
    return jsonify({"ok": True})


# --- Sender profile (resume facts used in generated drafts) ------------

@app.route("/api/profile", methods=["GET"])
def get_profile():
    return jsonify(core.get_profile())


@app.route("/api/profile", methods=["POST"])
def set_profile():
    data = request.get_json(force=True)
    profile = {k: (data.get(k) or "").strip() for k in core.DEFAULT_PROFILE}
    core.save_profile(profile)
    return jsonify({"ok": True})


# --- Credits -------------------------------------------------------------

@app.route("/api/credits", methods=["GET"])
def get_credits():
    api_key = core.get_api_key()
    if not api_key:
        return jsonify({"error": "No API key configured"}), 400
    return jsonify(core.get_credit_status(api_key))


@app.route("/api/estimate", methods=["GET"])
def estimate():
    return jsonify(core.estimate_credits())


# --- Search ---------------------------------------------------------------

@app.route("/api/search", methods=["POST"])
def search():
    api_key = core.get_api_key()
    if not api_key:
        return jsonify({"error": "No Firecrawl API key configured. Add one in Settings first."}), 400

    data = request.get_json(force=True)
    company = (data.get("company") or "").strip()
    if not company:
        return jsonify({"error": "Company name is required"}), 400

    rows = core.search_company(company, (data.get("website") or "").strip(), api_key)

    if rows:
        core.append_contacts(rows, CONTACTS_CSV)

    return jsonify({"rows": rows, "count": len(rows)})


@app.route("/api/contacts", methods=["GET"])
def get_contacts():
    return jsonify({"rows": core.read_contacts(CONTACTS_CSV)})


@app.route("/api/contacts/clear", methods=["POST"])
def clear_contacts():
    if CONTACTS_CSV.exists():
        CONTACTS_CSV.unlink()
    return jsonify({"ok": True})


@app.route("/api/contacts/open-folder", methods=["POST"])
def open_folder():
    import subprocess
    import sys
    if not CONTACTS_CSV.exists():
        return jsonify({"error": "No contacts.csv yet"}), 404
    if sys.platform == "darwin":
        subprocess.run(["open", "-R", str(CONTACTS_CSV)])
    else:
        subprocess.run(["xdg-open", str(CONTACTS_CSV.parent)])
    return jsonify({"ok": True})


# --- AI-drafted outreach (only runs when the user clicks Generate) -------

@app.route("/api/generate/email", methods=["POST"])
def generate_email():
    data = request.get_json(force=True)
    contact = data.get("contact", {})
    job_description = (data.get("job_description") or "").strip()
    profile = core.get_profile()
    try:
        return jsonify(core.generate_email(contact, profile, job_description))
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 400


@app.route("/api/generate/linkedin", methods=["POST"])
def generate_linkedin():
    data = request.get_json(force=True)
    contact = data.get("contact", {})
    job_description = (data.get("job_description") or "").strip()
    profile = core.get_profile()
    try:
        return jsonify(core.generate_linkedin_message(contact, profile, job_description))
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 400


def run_flask():
    app.run(port=5055, use_reloader=False)


if __name__ == "__main__":
    threading.Thread(target=run_flask, daemon=True).start()
    webview.create_window("Recruiter Finder", "http://127.0.0.1:5055", width=1200, height=800, min_size=(900, 650))
    webview.start()
