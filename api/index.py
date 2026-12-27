"""Optional Vercel WSGI entrypoint. No embedded credentials or hosted bootstrap."""
import os
from tabulaintel.service import application
from tabulaintel.storage import verified_tls_url

_app=None

def app(env,start):
    global _app
    url=os.getenv("DATABASE_URL","")
    if not verified_tls_url(url):
        body=b'{"error":"Hosted service requires verified TLS PostgreSQL storage"}'
        start("503 Service Unavailable",[("Content-Type","application/json"),("Content-Length",str(len(body))),("Cache-Control","no-store")])
        return [body]
    if _app is None:_app=application(url)
    return _app(env,start)
