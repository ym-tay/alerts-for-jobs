"""
Tiny web service for Render's free tier.
A free scheduler (cron-job.org) calls /run?key=YOUR_RUN_KEY once a day.
The check runs in the background so the call returns at once.
"""
import os
import threading

from flask import Flask, abort, request

import alerts

app = Flask(__name__)
RUN_KEY = os.getenv("RUN_KEY", "")
lock = threading.Lock()


def job():
    if not lock.acquire(blocking=False):
        return  # a run is already going
    try:
        alerts.run()
    except Exception as e:  # shows up in Render logs
        print("Run failed:", repr(e))
    finally:
        lock.release()


@app.get("/")
def home():
    return "concours-alerts is up"

@app.get("/privacy")
def privacy():
    return "Concours alerts is a personal tool. It only emails its owner and shares no data with anyone."



@app.get("/check")
def check():
    """Open this once after deploying: shows whether Render can reach the site
    and which concours it sees. Sends no email."""
    if not RUN_KEY or request.args.get("key") != RUN_KEY:
        abort(403)
    try:
        items = alerts.get_concours()
    except Exception as e:
        return f"Could not read the site from this server: {e!r}", 502
    lines = [f"Read {len(items)} concours. Matching your keywords:"]
    lines += [f"- {it['title']} -> {it['url']}" for it in items if alerts.matches(it["title"] + " " + it["text"])]
    return "\n".join(lines), 200, {"Content-Type": "text/plain; charset=utf-8"}
    
@app.get("/test-email")
def test_email():
    if not RUN_KEY or request.args.get("key") != RUN_KEY:
        abort(403)
    if not alerts.MAIL_TO:
        return "MAIL_TO is not set in Render's environment variables", 500
    try:
        token = alerts.access_token()
        alerts.send_mail(token, "Concours alerts: test email",
                         "<p>Hello! Sending from Render through the Gmail API works.</p>")
    except Exception as e:
        detail = getattr(getattr(e, "response", None), "text", "")
        return f"Sending failed: {e!r}\n{detail}", 502, {"Content-Type": "text/plain; charset=utf-8"}
    return f"Test email sent to {alerts.MAIL_TO}. Check that inbox (and spam)."



@app.get("/run")
def run():
    if not RUN_KEY or request.args.get("key") != RUN_KEY:
        abort(403)
    threading.Thread(target=job, daemon=True).start()
    return "started"
