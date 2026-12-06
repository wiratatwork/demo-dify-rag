"""Read-only SQL API for Dify HTTP node. Only named queries from queries.yaml run; no free-form SQL."""
import hmac
import os

import yaml
from fastapi import Depends, FastAPI, Header, HTTPException
from sqlalchemy import create_engine, text

MAX_ROWS = int(os.getenv("MAX_ROWS", "100"))
QUERIES = yaml.safe_load(open(os.getenv("QUERIES_FILE", "queries.yaml")))["queries"]
# API_KEYS="sales:key1,hr:key2" -> one key per department
KEYS = dict(p.split(":", 1) for p in os.environ["API_KEYS"].split(",") if p)
# DB_<NAME>_URL env, e.g. DB_DEMO_URL=postgresql+psycopg://ro:pw@host/db or mssql+pymssql://ro:pw@host/db
ENGINES = {}

app = FastAPI(title="sql-api")


def dept(x_api_key: str = Header(...)) -> str:
    for d, k in KEYS.items():
        if hmac.compare_digest(k, x_api_key):
            return d
    raise HTTPException(401, "bad api key")


@app.get("/queries")
def list_queries(d: str = Depends(dept)):
    return {n: {"description": q.get("description", ""), "params": q.get("params", [])}
            for n, q in QUERIES.items() if q["dept"] == d}


@app.post("/query/{name}")
def run(name: str, params: dict | None = None, d: str = Depends(dept)):
    q = QUERIES.get(name)
    if not q or q["dept"] != d:  # 404 for other dept's queries: do not reveal they exist
        raise HTTPException(404, "unknown query")
    params = params or {}
    if set(params) != set(q.get("params", [])):
        raise HTTPException(422, f"params must be exactly {q.get('params', [])}")
    eng = ENGINES.get(q["db"]) or ENGINES.setdefault(
        q["db"], create_engine(os.environ[f"DB_{q['db'].upper()}_URL"], pool_pre_ping=True))
    with eng.connect() as c:
        res = c.execute(text(q["sql"]), params)
        rows = [dict(r._mapping) for r in res.fetchmany(MAX_ROWS + 1)]
    return {"rows": rows[:MAX_ROWS], "truncated": len(rows) > MAX_ROWS}


@app.get("/health")
def health():
    return {"ok": True}
