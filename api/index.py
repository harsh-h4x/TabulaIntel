"""Optional Vercel WSGI entrypoint; one-time environment owner bootstrap."""
import os
import sqlite3
from tabulaintel.service import application
from tabulaintel.storage import verified_tls_url

_app=None

def unavailable(start):
    body=b'{"error":"Hosted database or initialization configuration unavailable"}'
    start("503 Service Unavailable",[("Content-Type","application/json"),("Content-Length",str(len(body))),("Cache-Control","no-store")])
    return [body]

def app(env,start):
    global _app
    url=os.getenv("DATABASE_URL","")
    owner=os.getenv("ARGUS_BOOTSTRAP_USER")
    password=os.getenv("ARGUS_BOOTSTRAP_PASSWORD")
    if not verified_tls_url(url) or bool(owner)!=bool(password):
        return unavailable(start)
    if _app is None:
        try:
            _app=application(url,bootstrap=(owner,password) if owner and password else None)
        except (ValueError,RuntimeError,sqlite3.Error,ImportError):
            return unavailable(start)
    return _app(env,start)
