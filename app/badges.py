"""Gamification badge evaluator and pure-Python Code39 SVG barcode generator."""

from __future__ import annotations

import sqlite3
from typing import Any

from app.database import now_iso

# Standard Code39 encoding table: 9 elements (5 bars, 4 spaces), 'w' = wide, 'n' = narrow
CODE39_TABLE: dict[str, str] = {
    "0": "nnnwwnwnn",
    "1": "wnnwnnnnw",
    "2": "nnwwnnnnw",
    "3": "wnwwnnnnn",
    "4": "nnnwwnnnw",
    "5": "wnnwwnnnn",
    "6": "nnwwwnnnn",
    "7": "nnnwnnwnw",
    "8": "wnnwnnwnn",
    "9": "nnwwnnwnn",
    "A": "wnnnnwnnw",
    "B": "nnwnnwnnw",
    "C": "wnwnnwnnn",
    "D": "nnnnwwnnw",
    "E": "wnnnwwnnn",
    "F": "nnwnwwnnn",
    "G": "nnnnnwwnw",
    "H": "wnnnnwwnn",
    "I": "nnwnnwwnn",
    "J": "nnnnwwwnn",
    "K": "wnnnnnnww",
    "L": "nnwnnnnww",
    "M": "wnwnnnnwn",
    "N": "nnnnwnnww",
    "O": "wnnnwnnwn",
    "P": "nnwnwnnwn",
    "Q": "nnnnnnwww",
    "R": "wnnnnnwwn",
    "S": "nnwnnnwwn",
    "T": "nnnnwnwwn",
    "U": "wwnnnnnnw",
    "V": "nwwnnnnnw",
    "W": "wwwnnnnnn",
    "X": "nwnnwnnnw",
    "Y": "wwnnwnnnn",
    "Z": "nwwnwnnnn",
    "-": "nwnnnnwnw",
    ".": "wwnnnnwnn",
    " ": "nwwnnnwnn",
    "$": "nwnwnwnnn",
    "/": "nwnwnnnwn",
    "+": "nwnnnwnwn",
    "%": "nnnwnwnwn",
    "*": "nwnnwnwnn",
}


def generate_code39_svg(code: str, height: int = 72, narrow_w: int = 2) -> str:
    """Render a scannable Code39 SVG barcode with human-readable label."""
    normalized = code.strip().upper()
    encoded = f"*{normalized}*"
    wide_w = narrow_w * 3
    quiet_zone = narrow_w * 6

    rects: list[str] = []
    x = quiet_zone

    for char in encoded:
        pattern = CODE39_TABLE.get(char)
        if pattern is None:
            raise ValueError(f"Unsupported Code39 character: {char!r}")
        for idx, elem in enumerate(pattern):
            width = wide_w if elem == "w" else narrow_w
            if idx % 2 == 0:  # even index = black bar
                rects.append(
                    f'<rect x="{x}" y="8" width="{width}" height="{height - 26}" fill="#0f172a"/>'
                )
            x += width
        x += narrow_w  # inter-character narrow gap

    total_width = x + quiet_zone
    label_x = total_width / 2
    label_y = height - 4

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_width} {height}" '
        f'width="{total_width}" height="{height}" role="img" aria-label="Barcode {normalized}">'
        f'<rect x="0" y="0" width="{total_width}" height="{height}" rx="8" fill="#ffffff"/>'
        f'{"".join(rects)}'
        f'<text x="{label_x}" y="{label_y}" text-anchor="middle" '
        f'font-family="monospace" font-size="11" font-weight="700" fill="#1e293b">{normalized}</text>'
        f"</svg>"
    )


def evaluate_and_award_badges(
    conn: sqlite3.Connection, user_id: int
) -> list[dict[str, Any]]:
    """Evaluate user activity and award any newly unlocked exhibition badges."""
    checkin_count = conn.execute(
        "SELECT COUNT(*) FROM checkins WHERE user_id = ?", (user_id,)
    ).fetchone()[0]
    review_count = conn.execute(
        "SELECT COUNT(*) FROM reviews WHERE user_id = ?", (user_id,)
    ).fetchone()[0]
    total_booths = conn.execute("SELECT COUNT(*) FROM booths").fetchone()[0]
    share_count = conn.execute(
        "SELECT COUNT(*) FROM share_logs WHERE user_id = ?", (user_id,)
    ).fetchone()[0]

    existing = {
        row["badge_code"]
        for row in conn.execute(
            "SELECT badge_code FROM user_badges WHERE user_id = ?", (user_id,)
        ).fetchall()
    }

    conditions = {
        "first_step": checkin_count >= 1,
        "critic_voice": review_count >= 1,
        "explorer_3": checkin_count >= 3,
        "reviewer_3": review_count >= 3,
        "completionist": total_booths > 0 and checkin_count >= total_booths,
        "social_advocate": share_count >= 1,
    }

    newly_awarded_codes: list[str] = []
    ts = now_iso()
    for code, met in conditions.items():
        if met and code not in existing:
            conn.execute(
                """
                INSERT OR IGNORE INTO user_badges (user_id, badge_code, awarded_at)
                VALUES (?, ?, ?)
                """,
                (user_id, code, ts),
            )
            newly_awarded_codes.append(code)

    if not newly_awarded_codes:
        return []

    placeholders = ",".join("?" for _ in newly_awarded_codes)
    rows = conn.execute(
        f"SELECT code, name, description, icon, tier, points FROM badges WHERE code IN ({placeholders})",
        newly_awarded_codes,
    ).fetchall()
    return [dict(r) for r in rows]
