"""Small optional PostgreSQL adapter for the existing static SQL statements."""
from __future__ import annotations
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit,parse_qs

def postgres_url(value):
    return isinstance(value,str) and value.startswith(("postgresql://","postgres://"))

def verified_tls_url(value):
    if not postgres_url(value):return False
    try:
        u=urlsplit(value);q=parse_qs(u.query,keep_blank_values=True)
        return bool(u.hostname and q.get("sslmode")==["verify-full"] and q.get("sslrootcert")==["system"])
    except ValueError:return False

class PostgresDB:
    """Compatibility layer for parameterized static SQL and sqlite-style contexts."""
    postgres=True
    def __init__(self,url):
        import psycopg
        from psycopg.rows import dict_row
        self.driver=psycopg
        try:self.conn=psycopg.connect(url.replace("postgres://","postgresql://",1),row_factory=dict_row,connect_timeout=5)
        except psycopg.Error:raise sqlite3.Error("database unavailable") from None
    def execute(self,sql,args=()):
        try:return self.conn.execute(sql.replace("?","%s"),args)
        except self.driver.IntegrityError:raise sqlite3.IntegrityError("conflicting record") from None
        except self.driver.Error:raise sqlite3.Error("database unavailable") from None
    def __enter__(self):return self
    def __exit__(self,typ,val,tb):
        try:
            if typ is None:self.conn.commit()
            else:self.conn.rollback()
        except self.driver.Error:raise sqlite3.Error("database unavailable") from None
    def close(self):self.conn.close()

def open_database(path):
    if postgres_url(path):return PostgresDB(path)
    db=sqlite3.connect(path,timeout=5);db.row_factory=sqlite3.Row
    return db

def migration_lock(db,key):
    if getattr(db,"postgres",False):
        db.execute("SET LOCAL lock_timeout = '5s'")
        db.execute("SELECT pg_advisory_xact_lock(?)",(key,))
