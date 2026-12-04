"""The HTTP API of the CGI 2026 assistant (step 8).

    python -m uvicorn app.backend.main:app --reload --port 8000
    python app/backend/main.py --port 8000 --config config/retrieval.yaml

Routes
    POST   /api/chat                  ask a question (SSE by default, JSON with stream=false)
    GET    /api/articles/{id}         the full source behind a citation chip
    GET    /api/conversations         the sidebar
    GET    /api/conversations/{id}    one conversation with its messages
    PATCH  /api/conversations/{id}    rename
    DELETE /api/conversations/{id}    delete
    POST   /api/feedback              thumbs up/down (+ comment) on one answer
    GET    /api/health                what is loaded, which model, is the LLM reachable

**Streaming and the verification boundary.** The model answers with one strict-schema JSON
object, so there is no sentence to stream until it is complete. What is streamed is therefore
(a) pipeline stages and (b) the ``text`` fields pulled out of the partial JSON, sent as
``draft`` events and flagged ``provisional``. The front end shows them greyed, without any
citation chip, and replaces them wholesale with the ``message`` event - the only payload built
from verified citations. A citation that fails verification never reaches the API: it is
dropped inside ``Answerer``, so no route and no template can display one as valid.
"""
from __future__ import annotations

import json
import queue
import sys
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from fastapi import FastAPI, Request, Response                              # noqa: E402
from fastapi.middleware.cors import CORSMiddleware                          # noqa: E402
from fastapi.responses import JSONResponse, StreamingResponse               # noqa: E402

from src.generation.streaming import DraftStream                            # noqa: E402

# Absolute imports, on purpose: this module is both the ASGI entry point
# (`uvicorn app.backend.main:app`) and a runnable script (`python app/backend/main.py`), and a
# relative import fails in the second form.
from app.backend.config import AppConfig                                   # noqa: E402
from app.backend.db import Database                                        # noqa: E402
from app.backend.middleware import (LOGGER, RateLimiter,                   # noqa: E402
                                    request_id, setup_logging)
from app.backend.schemas import (AskRequest, FeedbackRequest,              # noqa: E402
                                 RenameRequest, message as msg)
from app.backend.service import Assistant, answer_payload                  # noqa: E402

CONFIG_PATH = "config/retrieval.yaml"            # editable from VS Code; --config overrides


# ======================================================================================
def sse(event: str, data: dict | None = None) -> str:
    body = json.dumps(data or {}, ensure_ascii=False)
    return f"event: {event}\ndata: {body}\n\n"


def title_from(question: str, limit: int = 60) -> str:
    one_line = " ".join(question.split())
    return one_line if len(one_line) <= limit else one_line[:limit - 1].rstrip() + "…"


def client_of(request: Request) -> str:
    return (request.client.host if request.client else "?") or "?"


# ======================================================================================
def create_app(*, config_path: str | Path | None = CONFIG_PATH,
               app_config: AppConfig | None = None, assistant: Assistant | None = None,
               db: Database | None = None) -> FastAPI:
    """Build the ASGI app. Every dependency is injectable, which is how the tests run it
    with a fake LLM, an in-memory database and no ONNX model in sight."""
    cfg = app_config or (assistant.app if assistant else AppConfig.load(config_path))
    setup_logging(cfg.log_level, cfg.log_json, cfg.log_path)
    engine = assistant or Assistant.build(config_path, app=cfg)
    store = db or Database(cfg.db_path)
    limiter = RateLimiter(cfg.rate_limit.requests_per_minute, cfg.rate_limit.burst)
    ask_limiter = RateLimiter(cfg.rate_limit.ask_per_minute, cfg.rate_limit.ask_burst)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        LOGGER.info("startup", extra={"db": str(cfg.db_path), "schema": store.version,
                                      "cors": list(cfg.cors_origins)})
        if cfg.warm_up:
            # in a thread: loading bge-m3 and the reranker takes ~30 s and the server should
            # answer /api/health (with `warm: false`) while it happens
            threading.Thread(target=lambda: LOGGER.info("warm-up", extra=engine.warm_up()),
                             name="warm-up", daemon=True).start()
        yield
        LOGGER.info("shutdown", extra={"uptime_s": round(time.time() - engine.started_at, 1)})

    api = FastAPI(title="Assistant CGI 2026", version="0.8.0", root_path=cfg.root_path,
                  docs_url="/api/docs", openapi_url="/api/openapi.json", lifespan=lifespan)
    api.state.config = cfg
    api.state.assistant = engine
    api.state.db = store

    api.add_middleware(CORSMiddleware, allow_origins=list(cfg.cors_origins),
                       allow_credentials=False, allow_methods=["*"], allow_headers=["*"])

    # ---- cross-cutting ---------------------------------------------------------------
    @api.middleware("http")
    async def observe(request: Request, call_next):
        rid, t0 = request_id(), time.perf_counter()
        request.state.request_id = rid
        if cfg.rate_limit.enabled and request.url.path.startswith("/api/"):
            scope = "ask" if request.url.path == "/api/chat" else "default"
            bucket = ask_limiter if scope == "ask" else limiter
            allowed, retry_after = bucket.check(client_of(request), scope)
            if not allowed:
                LOGGER.warning("rate limited", extra={"request_id": rid, "scope": scope,
                                                      "path": request.url.path})
                return JSONResponse(status_code=429,
                                    headers={"Retry-After": str(int(retry_after) + 1),
                                             "X-Request-Id": rid},
                                    content={"code": "rate_limited",
                                             "message": msg("rate_limited")})
        try:
            response = await call_next(request)
        except Exception:                                           # noqa: BLE001
            LOGGER.exception("unhandled", extra={"request_id": rid, "path": request.url.path})
            return JSONResponse(status_code=500, headers={"X-Request-Id": rid},
                                content={"code": "internal", "message": msg("internal")})
        response.headers["X-Request-Id"] = rid
        LOGGER.info("request", extra={"request_id": rid, "method": request.method,
                                      "path": request.url.path, "status": response.status_code,
                                      "ms": round((time.perf_counter() - t0) * 1000)})
        return response

    # ---- health ----------------------------------------------------------------------
    @api.get("/api/health")
    def health() -> dict:
        out = engine.health()
        out["schema_version"] = store.version
        out["feedback"] = store.feedback_counts()
        return out

    # ---- articles --------------------------------------------------------------------
    @api.get("/api/articles/{article_id:path}")
    def article(article_id: str) -> Response:
        payload = engine.article(article_id)
        if payload is None:
            shown = article_id.replace("-", " ")
            return JSONResponse(
                status_code=404,
                content={"code": "article_introuvable",
                         "message": msg("article_unknown", id=shown),
                         "suggestions": engine.search_articles(article_id)})
        return JSONResponse(content=payload)

    # ---- conversations ---------------------------------------------------------------
    @api.get("/api/conversations")
    def conversations() -> list[dict]:
        return store.list_conversations()

    @api.get("/api/conversations/{cid}")
    def conversation(cid: str) -> Response:
        head = store.conversation(cid)
        if not head:
            return JSONResponse(status_code=404,
                                content={"code": "conversation_introuvable",
                                         "message": msg("conversation_unknown")})
        rows = []
        for m in store.messages(cid):
            rows.append({"id": m["id"], "role": m["role"], "text": m["text"],
                         "status": m["status"], "created_at": m["created_at"],
                         "seconds": m["seconds"], "answer": m["payload"] or None,
                         "feedback": ({"rating": m["feedback_rating"],
                                       "comment": m["feedback_comment"] or ""}
                                      if m.get("feedback_rating") else None)})
        return JSONResponse(content={**head, "messages": rows})

    @api.patch("/api/conversations/{cid}")
    def rename(cid: str, body: RenameRequest) -> Response:
        title = body.title[:cfg.max_title_chars]
        if not store.rename_conversation(cid, title):
            return JSONResponse(status_code=404,
                                content={"code": "conversation_introuvable",
                                         "message": msg("conversation_unknown")})
        return JSONResponse(content={"id": cid, "title": title})

    @api.delete("/api/conversations/{cid}", status_code=204)
    def delete(cid: str) -> Response:
        if not store.delete_conversation(cid):
            return JSONResponse(status_code=404,
                                content={"code": "conversation_introuvable",
                                         "message": msg("conversation_unknown")})
        return Response(status_code=204)

    # ---- feedback --------------------------------------------------------------------
    @api.post("/api/feedback", status_code=201)
    def feedback(body: FeedbackRequest) -> Response:
        if not store.message(body.message_id):
            return JSONResponse(status_code=404, content={"code": "message_introuvable",
                                                          "message": msg("message_unknown")})
        saved = store.set_feedback(body.message_id, body.rating,
                                   body.comment[:cfg.max_comment_chars])
        LOGGER.info("feedback", extra={"message_id": body.message_id, "rating": body.rating,
                                       "comment_chars": len(body.comment)})
        return JSONResponse(status_code=201, content=saved)

    # ---- chat ------------------------------------------------------------------------
    def prepare(body: AskRequest) -> tuple[str, dict, list[dict]]:
        """Create or continue the conversation, store the question, read the history."""
        cid = body.conversation_id or ""
        if cid and not store.conversation(cid):
            cid = ""
        if not cid:
            cid = store.create_conversation(title_from(body.question, cfg.max_title_chars))
        history = store.history_for(cid, cfg.history_turns)
        user_message = store.add_message(cid, "user", body.question)
        return cid, user_message, history

    def persist(cid: str, out, seconds: float) -> dict:
        payload = answer_payload(out, conversation_id=cid, locate=engine.locate_quote)
        stored = store.add_message(cid, "assistant", out.text, payload=payload,
                                   status=out.status, seconds=seconds)
        payload["id"] = stored["id"]
        payload["created_at"] = stored["created_at"]
        return payload

    @api.post("/api/chat")
    def chat(body: AskRequest, request: Request) -> Response:
        if len(body.question) > cfg.max_question_chars:
            return JSONResponse(status_code=422, content={
                "code": "question_trop_longue",
                "message": msg("question_too_long", n=len(body.question),
                               max=cfg.max_question_chars)})
        rid = getattr(request.state, "request_id", "")
        cid, user_message, history = prepare(body)

        if not body.stream:
            t0 = time.perf_counter()
            out = engine.answer(body.question, history)
            payload = persist(cid, out, time.perf_counter() - t0)
            LOGGER.info("answer", extra={"request_id": rid, "conversation": cid,
                                         "status": out.status, "refused": out.refused,
                                         "citations": payload["verification"]["verified"],
                                         "question_chars": len(body.question),
                                         "seconds": payload["seconds"]})
            return JSONResponse(content={"conversation_id": cid,
                                         "user_message_id": user_message["id"],
                                         "answer": payload})

        return StreamingResponse(
            stream_answer(body, cid, user_message, history, rid),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no",
                     "Connection": "keep-alive"})

    def stream_answer(body: AskRequest, cid: str, user_message: dict, history: list[dict],
                      rid: str):
        """SSE: `stage` / `draft` (provisional) / `message` (verified) / `error` / `done`."""
        events: queue.Queue = queue.Queue()
        draft = DraftStream()
        box: dict = {}

        def on_stage(name: str, detail: dict | None = None) -> None:
            if cfg.stage_events:
                events.put(("stage", {"stage": name, "detail": detail or {}}))

        def on_delta(delta: str | None) -> None:
            if not cfg.stream_drafts:
                return
            if delta is None:
                events.put(("draft_reset", {"reason": "nouvelle génération"}))
                draft.feed(None)
                return
            new = draft.feed(delta)
            if new:
                events.put(("draft", {"text": new, "provisional": True}))

        def work() -> None:
            t0 = time.perf_counter()
            try:
                out = engine.answer(body.question, history, on_delta=on_delta,
                                    on_stage=on_stage)
                box["payload"] = persist(cid, out, time.perf_counter() - t0)
                box["status"] = out.status
                box["refused"] = out.refused
            except Exception as exc:                                # noqa: BLE001
                LOGGER.exception("answer failed", extra={"request_id": rid,
                                                         "conversation": cid})
                box["error"] = f"{type(exc).__name__}"
            finally:
                events.put(("__end__", {}))

        worker = threading.Thread(target=work, name=f"answer-{rid}", daemon=True)
        yield sse("ready", {"conversation_id": cid, "user_message_id": user_message["id"],
                            "request_id": rid, "disclaimer": cfg.disclaimer})
        worker.start()
        while True:
            try:
                name, data = events.get(timeout=cfg.heartbeat_s)
            except queue.Empty:
                yield ": keep-alive\n\n"
                continue
            if name == "__end__":
                break
            yield sse(name, data)
        worker.join(timeout=1.0)

        if "payload" in box:
            payload = box["payload"]
            LOGGER.info("answer", extra={"request_id": rid, "conversation": cid,
                                         "status": box.get("status"),
                                         "refused": box.get("refused"),
                                         "citations": payload["verification"]["verified"],
                                         "question_chars": len(body.question),
                                         "seconds": payload["seconds"],
                                         "draft_restarts": draft.restarts})
            # The verified answer replaces every draft character shown so far.
            yield sse("message", {"answer": payload, "replaces_draft": True})
        else:
            yield sse("error", {"code": box.get("error", "internal"),
                                "message": msg("internal")})
        yield sse("done", {})

    return api


app = create_app()


# ======================================================================================
def main(argv: list[str] | None = None) -> int:                     # pragma: no cover
    import argparse

    import uvicorn

    ap = argparse.ArgumentParser(description="Run the CGI 2026 assistant API")
    ap.add_argument("--config", default=CONFIG_PATH)
    ap.add_argument("--host", default=None)
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--reload", action="store_true")
    ap.add_argument("--no-warm-up", action="store_true")
    args = ap.parse_args(argv)

    cfg = AppConfig.load(args.config, host=args.host, port=args.port,
                         warm_up=False if args.no_warm_up else None)
    if args.reload:
        uvicorn.run("app.backend.main:app", host=cfg.host, port=cfg.port, reload=True)
    else:
        uvicorn.run(create_app(config_path=args.config, app_config=cfg),
                    host=cfg.host, port=cfg.port)
    return 0


if __name__ == "__main__":                                          # pragma: no cover
    raise SystemExit(main())
