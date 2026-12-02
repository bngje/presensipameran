"""FastAPI backend for Sistem Presensi Pameran (TF-IDF + BM25F Global Ranking)."""

from __future__ import annotations

import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response, status
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.badges import evaluate_and_award_badges, generate_code39_svg
from app.database import (
    WIB,
    get_connection,
    hash_password,
    init_db,
    now_iso,
    verify_password,
)
from app.ranking import BoothDocument, compute_global_ranking

BASE_DIR = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = BASE_DIR / "templates"
STATIC_DIR = BASE_DIR / "static"


# --- Pydantic Request Schemas ---


class RegisterPayload(BaseModel):
    username: str = Field(..., min_length=3, max_length=32, pattern=r"^[a-zA-Z0-9_]+$")
    full_name: str = Field(..., min_length=2, max_length=80)
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)


class LoginPayload(BaseModel):
    username: str = Field(..., min_length=1, max_length=80)
    password: str = Field(..., min_length=1, max_length=128)


class CheckinPayload(BaseModel):
    barcode: str = Field(..., min_length=3, max_length=64)


class ReviewPayload(BaseModel):
    booth_id: int = Field(..., ge=1)
    rating: int = Field(..., ge=1, le=5)
    comment: str = Field(..., min_length=5, max_length=1000)


class SharePayload(BaseModel):
    share_type: str = Field(..., pattern=r"^(profile_badges|global_ranking|booth_rank)$")
    target_id: int | None = Field(default=None, ge=1)
    channel: str = Field(default="web_share", min_length=2, max_length=40)


# --- Auth Helpers ---


def _extract_token(request: Request, authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization.split(" ", 1)[1].strip()
    return request.cookies.get("session_token")


def get_optional_user(
    request: Request, authorization: str | None = Header(default=None)
) -> dict[str, Any] | None:
    """Return authenticated user dict if valid session exists, else None."""
    token = _extract_token(request, authorization)
    if not token:
        return None
    with get_connection() as conn:
        row = conn.execute(
            """
            SELECT u.id, u.username, u.full_name, u.email, u.role, u.created_at, s.expires_at
            FROM sessions s
            JOIN users u ON u.id = s.user_id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()
        if row is None:
            return None
        if datetime.fromisoformat(row["expires_at"]) < datetime.now(WIB):
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            return None
        return {
            "id": int(row["id"]),
            "username": row["username"],
            "full_name": row["full_name"],
            "email": row["email"],
            "role": row["role"],
            "created_at": row["created_at"],
        }


def require_user(
    user: dict[str, Any] | None = Depends(get_optional_user),
) -> dict[str, Any]:
    """Dependency enforcing authenticated session."""
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Silakan login terlebih dahulu untuk mengakses fitur ini.",
        )
    return user


# --- Helper Queries ---


def _load_booth_documents() -> list[BoothDocument]:
    """Load all booths along with verified comments, ratings, and visit counts."""
    with get_connection() as conn:
        booth_rows = conn.execute("SELECT * FROM booths ORDER BY id ASC").fetchall()
        checkin_counts = {
            int(r["booth_id"]): int(r["cnt"])
            for r in conn.execute(
                "SELECT booth_id, COUNT(*) AS cnt FROM checkins GROUP BY booth_id"
            ).fetchall()
        }
        review_rows = conn.execute(
            "SELECT booth_id, rating, comment FROM reviews ORDER BY id ASC"
        ).fetchall()

    comments_by_booth: dict[int, list[str]] = {}
    ratings_by_booth: dict[int, list[int]] = {}
    for r in review_rows:
        bid = int(r["booth_id"])
        comments_by_booth.setdefault(bid, []).append(r["comment"])
        ratings_by_booth.setdefault(bid, []).append(int(r["rating"]))

    docs: list[BoothDocument] = []
    for b in booth_rows:
        bid = int(b["id"])
        docs.append(
            BoothDocument(
                booth_id=bid,
                barcode=b["barcode"],
                name=b["name"],
                category=b["category"],
                tags=b["tags"],
                location=b["location"],
                exhibitor=b["exhibitor"],
                description=b["description"],
                comments=comments_by_booth.get(bid, []),
                ratings=ratings_by_booth.get(bid, []),
                visit_count=checkin_counts.get(bid, 0),
            )
        )
    return docs


def _get_user_summary(user_id: int) -> dict[str, Any]:
    """Fetch user's visited booths, submitted reviews, and earned badges."""
    with get_connection() as conn:
        visited_rows = conn.execute(
            """
            SELECT c.booth_id, c.barcode_scanned, c.checked_in_at, b.name AS booth_name
            FROM checkins c
            JOIN booths b ON b.id = c.booth_id
            WHERE c.user_id = ?
            ORDER BY c.checked_in_at DESC
            """,
            (user_id,),
        ).fetchall()
        review_rows = conn.execute(
            "SELECT booth_id, rating, comment, updated_at FROM reviews WHERE user_id = ?",
            (user_id,),
        ).fetchall()
        badge_rows = conn.execute(
            """
            SELECT b.code, b.name, b.description, b.icon, b.tier, b.points, ub.awarded_at
            FROM badges b
            LEFT JOIN user_badges ub ON ub.badge_code = b.code AND ub.user_id = ?
            ORDER BY b.points ASC
            """,
            (user_id,),
        ).fetchall()
        share_count = conn.execute(
            "SELECT COUNT(*) FROM share_logs WHERE user_id = ?", (user_id,)
        ).fetchone()[0]
        total_booths = conn.execute("SELECT COUNT(*) FROM booths").fetchone()[0]

    earned_badges = [dict(r) for r in badge_rows if r["awarded_at"] is not None]
    total_points = sum(b["points"] for b in earned_badges)

    return {
        "visited_booth_ids": [int(r["booth_id"]) for r in visited_rows],
        "checkins": [dict(r) for r in visited_rows],
        "reviews_by_booth": {str(r["booth_id"]): dict(r) for r in review_rows},
        "badges": [
            {**dict(r), "unlocked": r["awarded_at"] is not None} for r in badge_rows
        ],
        "unlocked_count": len(earned_badges),
        "total_badges": len(badge_rows),
        "total_points": total_points,
        "visit_progress": {
            "visited": len(visited_rows),
            "total": int(total_booths),
        },
        "share_count": int(share_count),
    }


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        init_db(seed=True)
        yield

    application = FastAPI(
        title="Sistem Presensi Pameran (TF-IDF + BM25F)",
        version="1.0.0",
        lifespan=lifespan,
    )

    if STATIC_DIR.exists():
        application.mount(
            "/static", StaticFiles(directory=str(STATIC_DIR)), name="static"
        )

    @application.get("/", response_class=HTMLResponse)
    async def index_page() -> HTMLResponse:
        html_file = TEMPLATES_DIR / "index.html"
        if not html_file.exists():
            return HTMLResponse("<h1>Template tidak ditemukan</h1>", status_code=404)
        return HTMLResponse(html_file.read_text(encoding="utf-8"))

    @application.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    # --- Auth Endpoints ---

    @application.post("/api/auth/register", status_code=status.HTTP_201_CREATED)
    def register(payload: RegisterPayload, response: Response) -> dict[str, Any]:
        ts = now_iso()
        pwd_hash = hash_password(payload.password)
        with get_connection() as conn:
            dup = conn.execute(
                "SELECT id FROM users WHERE username = ? OR email = ?",
                (payload.username.strip(), payload.email.strip().lower()),
            ).fetchone()
            if dup is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Username atau email sudah terdaftar.",
                )
            cur = conn.execute(
                """
                INSERT INTO users (username, full_name, email, password_hash, role, created_at)
                VALUES (?, ?, ?, ?, 'visitor', ?)
                """,
                (
                    payload.username.strip(),
                    payload.full_name.strip(),
                    payload.email.strip().lower(),
                    pwd_hash,
                    ts,
                ),
            )
            user_id = int(cur.lastrowid)
            token = secrets.token_urlsafe(32)
            expires = (datetime.now(WIB) + timedelta(days=7)).isoformat(
                timespec="seconds"
            )
            conn.execute(
                "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                (token, user_id, ts, expires),
            )
            user_row = conn.execute(
                "SELECT id, username, full_name, email, role, created_at FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()

        response.set_cookie(
            key="session_token",
            value=token,
            httponly=True,
            samesite="lax",
            max_age=7 * 24 * 3600,
        )
        return {
            "token": token,
            "user": dict(user_row),
            "summary": _get_user_summary(user_id),
        }

    @application.post("/api/auth/login")
    def login(payload: LoginPayload, response: Response) -> dict[str, Any]:
        identifier = payload.username.strip()
        with get_connection() as conn:
            row = conn.execute(
                """
                SELECT id, username, full_name, email, password_hash, role, created_at
                FROM users
                WHERE username = ? OR email = ?
                """,
                (identifier, identifier.lower()),
            ).fetchone()
            if row is None or not verify_password(payload.password, row["password_hash"]):
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Username/email atau kata sandi salah.",
                )
            user_id = int(row["id"])
            token = secrets.token_urlsafe(32)
            ts = now_iso()
            expires = (datetime.now(WIB) + timedelta(days=7)).isoformat(
                timespec="seconds"
            )
            conn.execute(
                "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                (token, user_id, ts, expires),
            )

        response.set_cookie(
            key="session_token",
            value=token,
            httponly=True,
            samesite="lax",
            max_age=7 * 24 * 3600,
        )
        user_dict = {
            "id": user_id,
            "username": row["username"],
            "full_name": row["full_name"],
            "email": row["email"],
            "role": row["role"],
            "created_at": row["created_at"],
        }
        return {
            "token": token,
            "user": user_dict,
            "summary": _get_user_summary(user_id),
        }

    @application.post("/api/auth/logout")
    def logout(
        request: Request,
        response: Response,
        authorization: str | None = Header(default=None),
    ) -> dict[str, str]:
        token = _extract_token(request, authorization)
        if token:
            with get_connection() as conn:
                conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        response.delete_cookie("session_token")
        return {"message": "Logout berhasil."}

    @application.get("/api/auth/me")
    def me(user: dict[str, Any] | None = Depends(get_optional_user)) -> dict[str, Any]:
        if user is None:
            return {"authenticated": False, "user": None, "summary": None}
        return {
            "authenticated": True,
            "user": user,
            "summary": _get_user_summary(user["id"]),
        }

    # --- Booths, Barcodes, & Check-ins ---

    @application.get("/api/booths")
    def list_booths(
        user: dict[str, Any] | None = Depends(get_optional_user),
    ) -> dict[str, Any]:
        docs = _load_booth_documents()
        ranking_result = compute_global_ranking(docs)
        rank_map = {r["booth_id"]: r for r in ranking_result["rankings"]}

        visited_ids: set[int] = set()
        if user is not None:
            with get_connection() as conn:
                visited_ids = {
                    int(r["booth_id"])
                    for r in conn.execute(
                        "SELECT booth_id FROM checkins WHERE user_id = ?", (user["id"],)
                    ).fetchall()
                }

        with get_connection() as conn:
            review_rows = conn.execute(
                """
                SELECT rv.id, rv.booth_id, rv.rating, rv.comment, rv.updated_at,
                       u.username, u.full_name
                FROM reviews rv
                JOIN users u ON u.id = rv.user_id
                ORDER BY rv.updated_at DESC, rv.id DESC
                """
            ).fetchall()

        reviews_by_booth: dict[int, list[dict[str, Any]]] = {}
        for rv in review_rows:
            reviews_by_booth.setdefault(int(rv["booth_id"]), []).append(dict(rv))

        booths_out = []
        for item in ranking_result["rankings"]:
            bid = item["booth_id"]
            booths_out.append(
                {
                    **rank_map[bid],
                    "visited_by_me": bid in visited_ids,
                    "barcode_svg_url": f"/api/booths/{bid}/barcode.svg",
                    "reviews": reviews_by_booth.get(bid, []),
                }
            )

        return {
            "booths": booths_out,
            "ranking_meta": {
                "algorithm": ranking_result["algorithm"],
                "user_controlled": ranking_result["user_controlled"],
                "weights": ranking_result["weights"],
                "global_query_terms": ranking_result["global_query_terms"],
            },
        }

    @application.get("/api/booths/{booth_id}/barcode.svg")
    def get_booth_barcode_svg(booth_id: int) -> Response:
        with get_connection() as conn:
            row = conn.execute(
                "SELECT barcode FROM booths WHERE id = ?", (booth_id,)
            ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Stan tidak ditemukan.")
        svg = generate_code39_svg(row["barcode"])
        return Response(content=svg, media_type="image/svg+xml")

    @application.post("/api/checkins")
    def checkin_barcode(
        payload: CheckinPayload, user: dict[str, Any] = Depends(require_user)
    ) -> dict[str, Any]:
        code = payload.barcode.strip().upper()
        with get_connection() as conn:
            booth = conn.execute(
                "SELECT id, barcode, name, location FROM booths WHERE UPPER(barcode) = ?",
                (code,),
            ).fetchone()
            if booth is None:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Barcode '{code}' tidak dikenali pada pameran ini.",
                )
            booth_id = int(booth["id"])
            existing = conn.execute(
                "SELECT id, checked_in_at FROM checkins WHERE user_id = ? AND booth_id = ?",
                (user["id"], booth_id),
            ).fetchone()
            already_visited = existing is not None
            ts = now_iso()
            if not already_visited:
                conn.execute(
                    """
                    INSERT INTO checkins (user_id, booth_id, barcode_scanned, checked_in_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (user["id"], booth_id, booth["barcode"], ts),
                )
            new_badges = evaluate_and_award_badges(conn, user["id"])

        return {
            "status": "already_checked_in" if already_visited else "checked_in",
            "message": (
                f"Anda sudah tercatat mengunjungi {booth['name']}."
                if already_visited
                else f"Presensi berhasil! Tag barcode {booth['barcode']} di {booth['name']} tercatat."
            ),
            "booth": dict(booth),
            "newly_awarded_badges": new_badges,
            "summary": _get_user_summary(user["id"]),
        }

    # --- Reviews (Rating + Comment) ---

    @application.post("/api/reviews")
    def submit_review(
        payload: ReviewPayload, user: dict[str, Any] = Depends(require_user)
    ) -> dict[str, Any]:
        comment_clean = payload.comment.strip()
        if len(comment_clean) < 5:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Komentar minimal 5 karakter.",
            )
        with get_connection() as conn:
            booth = conn.execute(
                "SELECT id, name FROM booths WHERE id = ?", (payload.booth_id,)
            ).fetchone()
            if booth is None:
                raise HTTPException(status_code=404, detail="Stan tidak ditemukan.")

            visited = conn.execute(
                "SELECT id FROM checkins WHERE user_id = ? AND booth_id = ?",
                (user["id"], payload.booth_id),
            ).fetchone()
            if visited is None:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Anda harus tag/scan barcode stan ini terlebih dahulu sebelum memberi rating dan komentar.",
                )

            ts = now_iso()
            existing = conn.execute(
                "SELECT id FROM reviews WHERE user_id = ? AND booth_id = ?",
                (user["id"], payload.booth_id),
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO reviews (user_id, booth_id, rating, comment, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (user["id"], payload.booth_id, payload.rating, comment_clean, ts, ts),
                )
            else:
                conn.execute(
                    """
                    UPDATE reviews
                    SET rating = ?, comment = ?, updated_at = ?
                    WHERE user_id = ? AND booth_id = ?
                    """,
                    (payload.rating, comment_clean, ts, user["id"], payload.booth_id),
                )
            new_badges = evaluate_and_award_badges(conn, user["id"])

        ranking_result = compute_global_ranking(_load_booth_documents())
        return {
            "message": f"Rating dan komentar untuk {booth['name']} berhasil disimpan. Peringkat global diperbarui oleh algoritma.",
            "newly_awarded_badges": new_badges,
            "summary": _get_user_summary(user["id"]),
            "ranking": ranking_result,
        }

    # --- Global Algorithmic Ranking (strictly algorithm-determined) ---

    @application.get("/api/ranking/global")
    def global_ranking() -> JSONResponse:
        docs = _load_booth_documents()
        result = compute_global_ranking(docs)
        return JSONResponse(content=result)

    # --- Badges & Share ---

    @application.get("/api/badges")
    def list_badges(
        user: dict[str, Any] | None = Depends(get_optional_user),
    ) -> dict[str, Any]:
        if user is not None:
            return _get_user_summary(user["id"])
        with get_connection() as conn:
            rows = conn.execute(
                "SELECT code, name, description, icon, tier, points FROM badges ORDER BY points ASC"
            ).fetchall()
        return {
            "badges": [{**dict(r), "unlocked": False, "awarded_at": None} for r in rows],
            "unlocked_count": 0,
            "total_badges": len(rows),
            "total_points": 0,
        }

    @application.post("/api/shares")
    def record_share(
        payload: SharePayload, user: dict[str, Any] = Depends(require_user)
    ) -> dict[str, Any]:
        ts = now_iso()
        with get_connection() as conn:
            conn.execute(
                """
                INSERT INTO share_logs (user_id, share_type, target_id, channel, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user["id"], payload.share_type, payload.target_id, payload.channel, ts),
            )
            new_badges = evaluate_and_award_badges(conn, user["id"])

        return {
            "message": "Aktivitas berbagi berhasil dicatat.",
            "newly_awarded_badges": new_badges,
            "summary": _get_user_summary(user["id"]),
        }

    return application


app = create_app()
