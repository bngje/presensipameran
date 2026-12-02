"""Database schema, connection management, and realistic exhibition seed data."""

from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterator

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "pameran.db"

WIB = timezone(timedelta(hours=7))


def now_iso() -> str:
    """Return current timestamp in ISO-8601 WIB (+07:00)."""
    return datetime.now(WIB).isoformat(timespec="seconds")


def hash_password(password: str, salt: str | None = None) -> str:
    """Hash password using PBKDF2-HMAC-SHA256 with random salt."""
    if salt is None:
        salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt.encode("utf-8"), 120_000
    ).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify password against stored salt$digest hash."""
    if "$" not in stored_hash:
        return False
    salt, expected = stored_hash.split("$", 1)
    candidate = hash_password(password, salt=salt).split("$", 1)[1]
    return secrets.compare_digest(candidate, expected)


def get_db_path() -> Path:
    """Resolve database path from environment or default."""
    env_path = os.environ.get("PAMERAN_DB_PATH")
    return Path(env_path) if env_path else DEFAULT_DB_PATH


@contextmanager
def get_connection(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Yield a configured SQLite connection with foreign keys enabled."""
    target = db_path or get_db_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'visitor',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS booths (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    barcode TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    tags TEXT NOT NULL,
    location TEXT NOT NULL,
    exhibitor TEXT NOT NULL,
    description TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS checkins (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    booth_id INTEGER NOT NULL,
    barcode_scanned TEXT NOT NULL,
    checked_in_at TEXT NOT NULL,
    UNIQUE(user_id, booth_id),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (booth_id) REFERENCES booths(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    booth_id INTEGER NOT NULL,
    rating INTEGER NOT NULL CHECK(rating >= 1 AND rating <= 5),
    comment TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE(user_id, booth_id),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (booth_id) REFERENCES booths(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS badges (
    code TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    icon TEXT NOT NULL,
    tier TEXT NOT NULL,
    points INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS user_badges (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    badge_code TEXT NOT NULL,
    awarded_at TEXT NOT NULL,
    UNIQUE(user_id, badge_code),
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (badge_code) REFERENCES badges(code) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS share_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    share_type TEXT NOT NULL,
    target_id INTEGER,
    channel TEXT NOT NULL,
    created_at TEXT NOT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
"""


BADGE_CATALOG = [
    (
        "first_step",
        "Penjelajah Pemula",
        "Berhasil melakukan tag barcode presensi di stan pameran pertama.",
        "compass",
        "Bronze",
        25,
    ),
    (
        "critic_voice",
        "Pengulas Kritis",
        "Memberikan rating dan komentar terverifikasi setelah mengunjungi stan.",
        "message-square",
        "Bronze",
        30,
    ),
    (
        "explorer_3",
        "Penjelajah Aktif",
        "Mengunjungi dan memindai barcode minimal 3 stan pameran berbeda.",
        "map-pin",
        "Silver",
        60,
    ),
    (
        "reviewer_3",
        "Kontributor Ulasan",
        "Menulis minimal 3 komentar dan rating terverifikasi pada stan berbeda.",
        "star",
        "Silver",
        75,
    ),
    (
        "completionist",
        "Master Pameran",
        "Menyelesaikan kunjungan presensi barcode di seluruh stan pameran.",
        "award",
        "Gold",
        150,
    ),
    (
        "social_advocate",
        "Duta Pameran",
        "Membagikan pencapaian lencana atau peringkat global melalui tombol Share.",
        "share-2",
        "Silver",
        40,
    ),
]


SEED_BOOTHS = [
    (
        "EXH-AI-001",
        "Stan Visi Komputer & AI Medis",
        "Artificial Intelligence",
        "ai computer-vision kesehatan deteksi-dini deep-learning diagnostik",
        "Zona A - Hall Utama",
        "Lab Kecerdasan Buatan Nusantara",
        "Demonstrasi sistem deteksi dini citra medis berbasis deep learning dengan inferensi real-time, visualisasi heatmap diagnostik, dan integrasi rekam medis elektronik.",
    ),
    (
        "EXH-IOT-002",
        "Stan Smart Agriculture IoT",
        "Internet of Things",
        "iot sensor kelembaban irigasi-otomatis pertanian-presisi mikrokontroler",
        "Zona A - Sayap Timur",
        "Tim Agritech Cerdas",
        "Prototipe jaringan sensor kelembaban tanah, suhu mikro, dan aktuator irigasi otomatis berbasis LoRaWAN untuk optimalisasi lahan pertanian presisi.",
    ),
    (
        "EXH-CYB-003",
        "Stan Pertahanan Siber & Zero Trust",
        "Cybersecurity",
        "keamanan-siber enkripsi deteksi-intrusi zero-trust audit jaringan",
        "Zona B - Paviliun Keamanan",
        "Komunitas CyberShield",
        "Simulasi langsung deteksi intrusi jaringan, analisis anomali lalu lintas paket secara real-time, serta implementasi arsitektur otentikasi zero-trust.",
    ),
    (
        "EXH-GRN-004",
        "Stan Energi Terbarukan & Microgrid",
        "Green Technology",
        "energi-surya microgrid baterai efisiensi karbon-rendah ramah-lingkungan",
        "Zona B - Galeri Hijau",
        "Inisiatif Surya Mandiri",
        "Sistem manajemen microgrid panel surya pintar dengan pemantauan efisiensi inverter, prediksi beban harian, dan penyimpanan baterai modular.",
    ),
    (
        "EXH-GME-005",
        "Stan EduGame Budaya Interaktif",
        "Game & Multimedia",
        "gamifikasi budaya ar-vr edukasi interaktif museum-digital",
        "Zona C - Studio Kreatif",
        "Studio Aksara Interaktif",
        "Permainan edukasi sejarah dan aksara nusantara berbasis augmented reality dengan mekanik misi eksplorasi dan narasi interaktif.",
    ),
    (
        "EXH-DAT-006",
        "Stan Analitik Kota Cerdas",
        "Data Science",
        "smart-city analitik-data transportasi visualisasi prediksi mobilitas",
        "Zona C - Forum Data",
        "Pusat Riset Urban Data",
        "Dashboard analitik mobilitas perkotaan yang memproses data kepadatan transportasi publik untuk rekomendasi rute dan pengurangan kemacetan.",
    ),
]


def init_db(db_path: Path | None = None, seed: bool = True) -> None:
    """Create tables and optionally seed initial exhibition data."""
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        for badge in BADGE_CATALOG:
            conn.execute(
                """
                INSERT OR IGNORE INTO badges (code, name, description, icon, tier, points)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                badge,
            )

        if not seed:
            return

        booth_count = conn.execute("SELECT COUNT(*) FROM booths").fetchone()[0]
        if booth_count == 0:
            ts = now_iso()
            for b in SEED_BOOTHS:
                conn.execute(
                    """
                    INSERT INTO booths (barcode, name, category, tags, location, exhibitor, description, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (*b, ts),
                )

        user_count = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        if user_count == 0:
            _seed_demo_users_and_activity(conn)


def _seed_demo_users_and_activity(conn: sqlite3.Connection) -> None:
    """Seed demo accounts, verified check-ins, reviews, and earned badges."""
    ts = now_iso()
    demo_users = [
        ("pengunjung1", "Raka Pratama", "raka@pameran.id", "pameran123", "visitor"),
        ("siti_n", "Siti Nurhaliza", "siti@pameran.id", "pameran123", "visitor"),
        ("budi_s", "Budi Santoso", "budi@pameran.id", "pameran123", "visitor"),
        ("dewi_k", "Dewi Kartika", "dewi@pameran.id", "pameran123", "visitor"),
    ]
    user_ids: dict[str, int] = {}
    for uname, fname, email, pwd, role in demo_users:
        cur = conn.execute(
            """
            INSERT INTO users (username, full_name, email, password_hash, role, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (uname, fname, email, hash_password(pwd), role, ts),
        )
        user_ids[uname] = int(cur.lastrowid)

    booth_rows = conn.execute("SELECT id, barcode FROM booths").fetchall()
    booth_map = {row["barcode"]: int(row["id"]) for row in booth_rows}

    # Verified check-ins (user_name, barcode)
    seeded_checkins = [
        ("siti_n", "EXH-AI-001"),
        ("siti_n", "EXH-IOT-002"),
        ("siti_n", "EXH-CYB-003"),
        ("siti_n", "EXH-DAT-006"),
        ("budi_s", "EXH-AI-001"),
        ("budi_s", "EXH-GRN-004"),
        ("budi_s", "EXH-IOT-002"),
        ("dewi_k", "EXH-AI-001"),
        ("dewi_k", "EXH-CYB-003"),
        ("dewi_k", "EXH-GME-005"),
        ("dewi_k", "EXH-DAT-006"),
    ]
    for uname, barcode in seeded_checkins:
        conn.execute(
            """
            INSERT INTO checkins (user_id, booth_id, barcode_scanned, checked_in_at)
            VALUES (?, ?, ?, ?)
            """,
            (user_ids[uname], booth_map[barcode], barcode, ts),
        )

    # Verified reviews tied to check-ins
    seeded_reviews = [
        (
            "siti_n",
            "EXH-AI-001",
            5,
            "Demo deteksi citra medis sangat responsif dan akurat. Penjelasan tim mengenai arsitektur deep learning serta visualisasi heatmap diagnostik mudah dipahami pengunjung.",
        ),
        (
            "budi_s",
            "EXH-AI-001",
            5,
            "Inovasi AI kesehatan yang aplikatif, latensi inferensi cepat dan tampilan dashboard klinis sangat informatif.",
        ),
        (
            "dewi_k",
            "EXH-AI-001",
            4,
            "Presentasi jelas dan interaktif, sangat relevan untuk transformasi layanan kesehatan digital.",
        ),
        (
            "siti_n",
            "EXH-IOT-002",
            5,
            "Sensor kelembaban tanah dan sistem irigasi otomatis bekerja real-time dengan konsumsi daya rendah berbasis LoRaWAN.",
        ),
        (
            "budi_s",
            "EXH-IOT-002",
            4,
            "Implementasi pertanian presisi yang sangat bermanfaat bagi petani, prototipe perangkat kerasnya rapi.",
        ),
        (
            "siti_n",
            "EXH-CYB-003",
            5,
            "Simulasi serangan jaringan dan deteksi anomali zero-trust disajikan sangat menarik dan edukatif.",
        ),
        (
            "dewi_k",
            "EXH-CYB-003",
            4,
            "Materi keamanan siber disampaikan dengan skenario nyata, sangat membuka wawasan audit jaringan.",
        ),
        (
            "budi_s",
            "EXH-GRN-004",
            4,
            "Monitoring efisiensi energi surya dan manajemen baterai microgrid terlihat stabil dan ramah lingkungan.",
        ),
        (
            "dewi_k",
            "EXH-GME-005",
            4,
            "Game edukasi budaya dengan augmented reality terasa seru, cocok untuk menarik minat generasi muda.",
        ),
        (
            "siti_n",
            "EXH-DAT-006",
            4,
            "Visualisasi data transportasi kota cerdas membantu memahami pola kemacetan dan prediksi mobilitas.",
        ),
        (
            "dewi_k",
            "EXH-DAT-006",
            5,
            "Analitik data mobilitas sangat komprehensif dengan metrik real-time yang terukur.",
        ),
    ]
    for uname, barcode, rating, comment in seeded_reviews:
        conn.execute(
            """
            INSERT INTO reviews (user_id, booth_id, rating, comment, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_ids[uname], booth_map[barcode], rating, comment, ts, ts),
        )

    # Award matching badges for seeded demo visitors
    from app.badges import evaluate_and_award_badges

    for uname in ("siti_n", "budi_s", "dewi_k"):
        evaluate_and_award_badges(conn, user_ids[uname])
