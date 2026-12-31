"""Cache de respostas: exato (chave pela pergunta) e semântico (pgvector).

Os dois compartilham o escopo: tudo de que uma resposta depende além da pergunta.
"""

import hashlib
import re
from datetime import datetime
from pathlib import Path

from psycopg.types.json import Jsonb

from . import config, db, guard, prompt, telemetry

# Mudar o prompt ou a política de conteúdo muda as respostas: as geradas pela versão anterior deixam de valer.
_PIPELINE = hashlib.sha256(b"".join(Path(m.__file__).read_bytes() for m in (prompt, guard))).hexdigest()[:12]


def scope(tenant_id: str) -> str:
    """Empresa, versão do índice, dia, modelo e versão do prompt e da política de conteúdo. Ver docs/adr/0001 e 0002."""
    with db.connect() as conn:
        index = conn.execute(
            "SELECT md5(string_agg(DISTINCT doc_id || ':' || doc_hash, ',' ORDER BY doc_id || ':' || doc_hash)) "
            "FROM chunks WHERE tenant_id = %s", (tenant_id,)).fetchone()[0]
    today = datetime.now(prompt.BRT).date().isoformat()
    return f"{tenant_id}|index:{index}|{today}|{config.CHAT_MODEL}|pipeline:{_PIPELINE}"


def normalize(question: str) -> str:
    return re.sub(r"\s+", " ", question).strip().lower()


def exact_key(scope_: str, question: str) -> str:
    return hashlib.sha256(f"{scope_}\n{normalize(question)}".encode()).hexdigest()


def get_exact(scope_: str, question: str) -> dict | None:
    with telemetry.stage("cache.exact") as span:
        with db.connect() as conn:
            row = conn.execute("SELECT response FROM answer_cache WHERE cache_key = %s",
                               (exact_key(scope_, question),)).fetchone()
        span.set_attribute("app.cache.hit", row is not None)
        return row[0] if row else None


def put_exact(tenant_id: str, scope_: str, question: str, response: dict) -> None:
    with db.connect() as conn:
        conn.execute(
            "INSERT INTO answer_cache (cache_key, tenant_id, scope, question, response) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (cache_key) DO UPDATE SET response = EXCLUDED.response, created_at = NOW()",
            (exact_key(scope_, question), tenant_id, scope_, question, Jsonb(response)),
        )


def get_semantic(scope_: str, embedding: list[float]) -> dict | None:
    with telemetry.stage("cache.semantic") as span:
        with db.connect() as conn:
            row = conn.execute(
                "SELECT response, 1 - (embedding <=> %s::vector) AS similarity FROM semantic_cache "
                "WHERE scope = %s ORDER BY embedding <=> %s::vector LIMIT 1",
                (db.vector_literal(embedding), scope_, db.vector_literal(embedding)),
            ).fetchone()
        hit = row is not None and row[1] >= config.SEMANTIC_CACHE_THRESHOLD
        span.set_attribute("app.cache.hit", hit)
        if row is not None:
            span.set_attribute("app.cache.similarity", float(row[1]))
        return row[0] if hit else None


def put_semantic(tenant_id: str, scope_: str, question: str, embedding: list[float], response: dict) -> None:
    with db.connect() as conn:
        conn.execute("INSERT INTO semantic_cache (tenant_id, scope, question, embedding, response) "
                     "VALUES (%s, %s, %s, %s::vector, %s)",
                     (tenant_id, scope_, question, db.vector_literal(embedding), Jsonb(response)))
