"""Unit and integration tests for Sistem Presensi Pameran."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.badges import generate_code39_svg
from app.database import init_db
from app.main import create_app
from app.ranking import (
    BoothDocument,
    compute_bayesian_rating,
    compute_bm25f_scores,
    compute_global_ranking,
)


def test_bm25f_respects_field_weights_and_saturation() -> None:
    docs = [
        BoothDocument(
            booth_id=1,
            barcode="EXH-1",
            name="Stan Robotika",
            category="Robotics",
            tags="otomasi",
            location="Zona A",
            exhibitor="Tim A",
            description="Sistem mekanik standar untuk industri manufaktur.",
            comments=["Sensor presisi cerdas sangat responsif dan akurat"],
            ratings=[5],
            visit_count=3,
        ),
        BoothDocument(
            booth_id=2,
            barcode="EXH-2",
            name="Stan Umum",
            category="General",
            tags="umum",
            location="Zona B",
            exhibitor="Tim B",
            description="Sensor presisi cerdas sangat responsif dan akurat",
            comments=["Bagus"],
            ratings=[5],
            visit_count=3,
        ),
    ]
    scores, _ = compute_bm25f_scores(docs, [("sensor", 1.0), ("presisi", 1.0)])
    # Match in high-weight comments (w=3.0) must outweigh match in description (w=1.2)
    assert scores[1] > scores[2]


def test_bayesian_rating_prevents_small_sample_bias() -> None:
    single_five = compute_bayesian_rating([5], global_mean=3.5, confidence_c=3.0)
    many_high = compute_bayesian_rating([5, 5, 5, 4, 5], global_mean=3.5, confidence_c=3.0)
    assert many_high > single_five


def test_global_ranking_is_algorithmic_and_not_user_controlled() -> None:
    docs = [
        BoothDocument(
            booth_id=1,
            barcode="A-1",
            name="AI Medis",
            category="AI",
            tags="kesehatan deep-learning",
            location="Hall A",
            exhibitor="Lab A",
            description="Deteksi citra medis deep learning real-time.",
            comments=["Deteksi citra medis akurat dan heatmap sangat jelas"],
            ratings=[5, 5, 4],
            visit_count=8,
        ),
        BoothDocument(
            booth_id=2,
            barcode="B-2",
            name="Stan Kosong",
            category="Lainnya",
            tags="brosur",
            location="Hall B",
            exhibitor="Lab B",
            description="Informasi umum.",
            comments=[],
            ratings=[],
            visit_count=0,
        ),
    ]
    result = compute_global_ranking(docs)
    assert result["user_controlled"] is False
    assert [r["rank"] for r in result["rankings"]] == [1, 2]
    assert result["rankings"][0]["booth_id"] == 1
    assert result["rankings"][0]["global_score"] > result["rankings"][1]["global_score"]


def test_code39_svg_generation() -> None:
    svg = generate_code39_svg("EXH-AI-001")
    assert svg.startswith("<svg")
    assert "EXH-AI-001" in svg
    assert "</svg>" in svg


@pytest.fixture()
def client(tmp_path: Path):
    db_file = tmp_path / "test_pameran.db"
    os.environ["PAMERAN_DB_PATH"] = str(db_file)
    init_db(db_path=db_file, seed=True)
    app = create_app()
    with TestClient(app) as tc:
        yield tc
    os.environ.pop("PAMERAN_DB_PATH", None)


def test_end_to_end_visitor_flow_badges_share_and_ranking(client: TestClient) -> None:
    # 1. Homepage & health
    assert client.get("/api/health").status_code == 200
    home = client.get("/")
    assert home.status_code == 200
    assert "ExpoPresence" in home.text

    # 2. Register a brand-new visitor
    reg = client.post(
        "/api/auth/register",
        json={
            "username": "uji_user",
            "full_name": "Penguji Sistem",
            "email": "uji@pameran.id",
            "password": "password123",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # 3. Attempting to review booth 1 BEFORE scanning barcode must fail (403)
    blocked_review = client.post(
        "/api/reviews",
        headers=headers,
        json={"booth_id": 1, "rating": 5, "comment": "Belum pernah berkunjung"},
    )
    assert blocked_review.status_code == 403

    # 4. Barcode SVG endpoint works
    svg_res = client.get("/api/booths/1/barcode.svg")
    assert svg_res.status_code == 200
    assert "image/svg+xml" in svg_res.headers["content-type"]

    # 5. Tag barcode at booth 1 -> unlocks 'first_step' badge
    checkin1 = client.post(
        "/api/checkins", headers=headers, json={"barcode": "EXH-AI-001"}
    )
    assert checkin1.status_code == 200
    assert checkin1.json()["status"] == "checked_in"
    assert any(
        b["code"] == "first_step" for b in checkin1.json()["newly_awarded_badges"]
    )

    # 6. Now review booth 1 succeeds -> unlocks 'critic_voice' badge and recalculates ranking
    review1 = client.post(
        "/api/reviews",
        headers=headers,
        json={
            "booth_id": 1,
            "rating": 5,
            "comment": "Deteksi citra medis deep learning sangat akurat dan membantu tenaga kesehatan.",
        },
    )
    assert review1.status_code == 200
    assert any(
        b["code"] == "critic_voice" for b in review1.json()["newly_awarded_badges"]
    )
    assert review1.json()["ranking"]["user_controlled"] is False

    # 7. Visit all remaining booths -> unlocks 'explorer_3' and 'completionist'
    remaining_codes = [
        "EXH-IOT-002",
        "EXH-CYB-003",
        "EXH-GRN-004",
        "EXH-GME-005",
        "EXH-DAT-006",
    ]
    awarded_codes: set[str] = set()
    for code in remaining_codes:
        res = client.post("/api/checkins", headers=headers, json={"barcode": code})
        assert res.status_code == 200
        for b in res.json()["newly_awarded_badges"]:
            awarded_codes.add(b["code"])
    assert "explorer_3" in awarded_codes
    assert "completionist" in awarded_codes

    # 8. Trigger Share button API -> unlocks 'social_advocate'
    share_res = client.post(
        "/api/shares",
        headers=headers,
        json={"share_type": "profile_badges", "channel": "web_share"},
    )
    assert share_res.status_code == 200
    assert any(
        b["code"] == "social_advocate"
        for b in share_res.json()["newly_awarded_badges"]
    )

    # 9. Verify global ranking endpoint
    global_res = client.get("/api/ranking/global")
    assert global_res.status_code == 200
    payload = global_res.json()
    assert payload["user_controlled"] is False
    assert len(payload["rankings"]) == 6
    assert len(payload["global_query_terms"]) > 0
