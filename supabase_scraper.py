"""
supabase_scraper.py — مفقود/موجود app data source
Fixes:
  - Correct field parsing: chassisNumber-PersonName → extract chassis only
  - Correct field parsing: CarNumber-person-age → extract plate only
  - Sudanese plate normalization (Arabic letters + mixed formats)
  - Full sync + incremental sync every 10 min
"""

import sqlite3
import urllib.request
import urllib.parse
import urllib.error
import json
import time
import logging
import re
import threading
from datetime import datetime
from typing import List, Dict, Optional

# ── CONFIG ────────────────────────────────────────────────

SUPABASE_URL = "https://mcdrijsaerztosflclcs.supabase.co"
SUPABASE_KEY = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9"
    ".eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6Im1jZH"
    "JpanNhZXJ6dG9zZmxjbGNzIiwicm9sZSI6ImFub"
    "24iLCJpYXQiOjE3NTY3OTY5MTIsImV4cCI6MjA3"
    "MjM3MjkxMn0.GAv7-pVMGvHtYC6Xzih6ip2hSvy"
    "H03ArQkYm11MN0iE"
)
DB_PATH       = "sudan_cars.db"
BATCH_SIZE    = 100
SYNC_INTERVAL = 600   # 10 min
REQ_DELAY     = 0.3
MAX_RETRIES   = 3

HEADERS = {
    "apikey":          SUPABASE_KEY,
    "Authorization":   f"Bearer {SUPABASE_KEY}",
    "accept-profile":  "public",
    "Accept-Encoding": "identity",
}

log = logging.getLogger("supabase_scraper")

# ── ARABIC / PLATE HELPERS ────────────────────────────────

# Arabic-Indic → ASCII digits
ARABIC_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")

# Sudanese plate Arabic letter → Latin code
AR_LETTER_MAP = {
    "خ": "KH", "ك": "K",  "ب": "B",  "ت": "T",  "ن": "N",
    "م": "M",  "س": "S",  "ح": "H",  "ع": "A",  "ر": "R",
    "د": "D",  "ف": "F",  "ق": "Q",  "ل": "L",  "و": "W",
    "ي": "Y",  "ج": "J",  "ز": "Z",  "ص": "SH", "ط": "T2",
    "ش": "SH", "ه": "HH", "ا": "A",  "ع": "A",  "غ": "GH",
}

def to_ascii_digits(s: str) -> str:
    return s.translate(ARABIC_DIGITS)

def normalize_arabic_text(s: str) -> str:
    """Remove diacritics, normalize alef forms, strip tatweel."""
    s = re.sub(r'[\u064b-\u065f\u0670]', '', s)   # diacritics
    s = re.sub(r'[أإآٱ]', 'ا', s)                  # alef forms
    s = re.sub(r'ى', 'ي', s)                        # ya forms
    s = re.sub(r'ة', 'ه', s)                        # ta marbuta
    s = re.sub(r'\u0640', '', s)                    # tatweel
    return s.strip()

def extract_chassis_from_field(raw: str) -> Optional[str]:
    """
    Supabase stores: "chassisNumber-PersonName"
    e.g. "JN8AY2NY5K9350001-محمد علي" or "350001-Ahmed"
    → extract only the chassis part before first hyphen
    """
    if not raw:
        return None
    raw = to_ascii_digits(raw.strip())
    # Split on hyphen — take first segment
    part = raw.split("-")[0].strip()
    # Remove any Arabic text remaining
    part = re.sub(r'[\u0600-\u06ff\s]', '', part)
    return part if part else None

def extract_plate_from_field(raw: str) -> Optional[str]:
    """
    Supabase stores: "CarNumber-person-age"
    e.g. "خ١٠ ٤١٤١٠-Ahmed-25" or "KH10 41410-محمد-30"
    → extract only the plate part before first hyphen, then normalize
    """
    if not raw:
        return None
    # Take everything before first hyphen
    part = raw.split("-")[0].strip()
    return normalize_plate(part) if part else None

def normalize_plate(raw: str) -> Optional[str]:
    """
    Normalize Sudanese plate to searchable format.
    Handles:
      "خ١٠ ٤١٤١٠"   → "KH1041410"
      "٥ 124673 خ"   → "KH5124673"   (letters at end, reorder)
      "KH10 41410"   → "KH1041410"
      "خ١ ٢٣٤٥٦"    → "KH123456"
    Returns uppercase, no spaces, letters first then digits.
    """
    if not raw:
        return None

    s = raw.strip()
    s = to_ascii_digits(s)

    # Separate Arabic letters, Latin letters, and digits
    ar_letters = re.findall(r'[\u0600-\u06ff]+', s)
    la_letters = re.findall(r'[A-Za-z]+', s)
    digits     = re.findall(r'\d+', s)

    # Build the letter prefix
    prefix = ""
    # Arabic letters → map to Latin code
    for ar in ar_letters:
        for ch in ar:
            prefix += AR_LETTER_MAP.get(ch, ch)
    # Already Latin
    for la in la_letters:
        prefix += la.upper()

    # Join all digit groups
    digit_str = "".join(digits)

    if not prefix and not digit_str:
        return None

    return (prefix + digit_str).upper()

def chassis_last6(raw: str) -> Optional[str]:
    """Extract last 6 digits from chassis string."""
    if not raw:
        return None
    s = to_ascii_digits(raw)
    digits = re.sub(r'\D', '', s)
    if not digits:
        return None
    return digits[-6:].zfill(6) if len(digits) >= 6 else digits.zfill(6)

# ── DATABASE ──────────────────────────────────────────────

def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS vehicles (
            id          INTEGER PRIMARY KEY,
            section     TEXT NOT NULL,
            raw_data    TEXT NOT NULL,
            vin         TEXT,
            vin_last6   TEXT,
            plate       TEXT,
            plate_norm  TEXT,
            make        TEXT,
            model       TEXT,
            year        TEXT,
            color       TEXT,
            city        TEXT,
            description TEXT,
            phone       TEXT,
            image_url   TEXT,
            status      TEXT,
            created_at  TEXT,
            synced_at   TEXT DEFAULT (datetime('now'))
        );
        CREATE INDEX IF NOT EXISTS idx_vin6    ON vehicles(vin_last6);
        CREATE INDEX IF NOT EXISTS idx_plate   ON vehicles(plate_norm);
        CREATE INDEX IF NOT EXISTS idx_section ON vehicles(section);

        CREATE TABLE IF NOT EXISTS sync_state (
            key   TEXT PRIMARY KEY,
            value TEXT
        );
    """)
    conn.commit()
    conn.close()
    log.info("DB ready → %s", DB_PATH)

def get_sync_state(key: str, default=None) -> Optional[str]:
    conn = get_db()
    row = conn.execute("SELECT value FROM sync_state WHERE key=?", (key,)).fetchone()
    conn.close()
    return row["value"] if row else default

def set_sync_state(key: str, value: str):
    conn = get_db()
    conn.execute("INSERT OR REPLACE INTO sync_state(key,value) VALUES(?,?)", (key, value))
    conn.commit()
    conn.close()

# ── FIELD MAPPING ─────────────────────────────────────────

def pick(row: dict, *keys):
    """Return first non-empty value from a list of possible field names."""
    r = {k.lower(): v for k, v in row.items()}
    for k in keys:
        v = r.get(k.lower())
        if v is not None and str(v).strip():
            return str(v).strip()
    return None

def extract_fields(row: dict, section: str) -> dict:
    """
    Map Supabase row to our DB schema.
    Key fix: chassisNumber and CarNumber fields contain extra data after hyphen.
    """
    # Log field names on very first call so we can verify
    if not hasattr(extract_fields, "_logged"):
        log.info("Supabase fields: %s", list(row.keys()))
        extract_fields._logged = True

    # Raw values — try many possible field names
    chassis_raw = pick(row,
        "chassisNumber", "chassis_number", "chassis", "vin",
        "Chassis", "ChassisNumber", "shaasi", "شاصي", "ChassisNumber-PersonName"
    )
    plate_raw = pick(row,
        "CarNumber", "car_number", "plate", "plate_number",
        "PlateNumber", "Plate", "loh", "لوحة", "CarNumber-PersonAge"
    )
    make  = pick(row, "Brand", "brand", "Make", "make", "ماركة", "car_brand")
    model = pick(row, "Model", "model", "CarModel", "موديل", "CAR")
    year  = pick(row, "Year", "year", "ModelYear", "سنة", "Type")
    color = pick(row, "Color", "color", "Colour", "لون")
    city  = pick(row, "City", "city", "Location", "Area", "مدينة", "منطقة")
    desc  = pick(row, "Description", "description", "Details", "notes", "text", "Body")
    phone = pick(row, "Phone", "phone", "PhoneNumber", "phone_number", "mobile", "هاتف", "ContactNumber")
    img   = pick(row, "ImageUrl", "image_url", "Image", "Photo", "photo_url")
    status= pick(row, "Status", "status")
    created = pick(row, "created_at", "CreatedAt", "Date", "Timestamp", "AdDate", "Time")

    # ── Fix chassis: strip "-PersonName" suffix ──────────
    vin_clean = extract_chassis_from_field(chassis_raw) if chassis_raw else None
    vin6      = chassis_last6(vin_clean) if vin_clean else None

    # ── Fix plate: strip "-person-age" suffix + normalize ─
    plate_extracted = extract_plate_from_field(plate_raw) if plate_raw else None

    return {
        "vin":         vin_clean,
        "vin_last6":   vin6,
        "plate":       plate_extracted,
        "plate_norm":  plate_extracted,   # already normalized
        "make":        make,
        "model":       model,
        "year":        year,
        "color":       color,
        "city":        city,
        "description": desc,
        "phone":       phone,
        "image_url":   img,
        "status":      status,
        "created_at":  created,
        "section":     section,
    }

def upsert_rows(rows: List[dict], section: str) -> int:
    if not rows:
        return 0
    conn = get_db()
    inserted = 0
    for row in rows:
        ad_id = row.get("AdId") or row.get("adid") or row.get("id")
        if not ad_id:
            continue
        exists = conn.execute(
            "SELECT 1 FROM vehicles WHERE id=? AND section=?", (ad_id, section)
        ).fetchone()
        if exists:
            continue
        f = extract_fields(row, section)
        try:
            conn.execute("""
                INSERT OR IGNORE INTO vehicles
                (id,section,raw_data,vin,vin_last6,plate,plate_norm,
                 make,model,year,color,city,description,phone,
                 image_url,status,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                ad_id, section, json.dumps(row, ensure_ascii=False),
                f["vin"], f["vin_last6"],
                f["plate"], f["plate_norm"],
                f["make"], f["model"], f["year"], f["color"],
                f["city"], f["description"], f["phone"],
                f["image_url"], f["status"], f["created_at"],
            ))
            if conn.total_changes > 0:
                inserted += 1
        except Exception as e:
            log.warning("Insert error AdId=%s: %s", ad_id, e)
    conn.commit()
    conn.close()
    return inserted

# ── HTTP ──────────────────────────────────────────────────

def api_get(path: str, params: dict) -> Optional[list]:
    url = SUPABASE_URL + path + "?" + urllib.parse.urlencode(params)
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            body = e.read().decode()
            log.warning("HTTP %s attempt %d: %s", e.code, attempt, body[:100])
            if e.code in (401, 403):
                return None
        except Exception as ex:
            log.warning("Req error attempt %d: %s", attempt, ex)
        time.sleep(2 ** attempt)
    return None

def get_max_adid(table: str) -> int:
    rows = api_get(f"/rest/v1/{table}", {
        "select": "AdId", "Type": "eq.CAR", "Status": "eq.OK",
        "order": "AdId.desc.nullslast", "limit": "1"
    })
    if rows and isinstance(rows, list):
        return rows[0].get("AdId", 999999)
    return 999999

# ── SYNC ──────────────────────────────────────────────────

def full_sync(table: str, section: str):
    log.info("Full sync → %s", table)
    cursor = get_max_adid(table)
    total  = 0
    page   = 0
    while cursor > 0:
        page += 1
        batch = api_get(f"/rest/v1/{table}", {
            "select": "*", "Type": "eq.CAR", "Status": "eq.OK",
            "AdId": f"lte.{cursor}",
            "order": "AdId.desc.nullslast",
            "limit": str(BATCH_SIZE),
        })
        if not batch or not isinstance(batch, list):
            break
        ins = upsert_rows(batch, section)
        total += ins
        last = batch[-1].get("AdId", 0)
        log.info("  %s p%d cursor=%d batch=%d new=%d total=%d",
                 section, page, cursor, len(batch), ins, total)
        if last <= 0 or last >= cursor:
            break
        cursor = last - 1
        time.sleep(REQ_DELAY)
    set_sync_state(f"last_sync_{section}", datetime.utcnow().isoformat())
    log.info("Full sync done %s: %d new records", section, total)

def incremental_sync(table: str, section: str):
    conn = get_db()
    row = conn.execute(
        "SELECT MAX(id) as m FROM vehicles WHERE section=?", (section,)
    ).fetchone()
    conn.close()
    last_id = row["m"] if row and row["m"] else 0
    if last_id == 0:
        full_sync(table, section)
        return
    log.info("Incremental sync %s: AdId > %d", section, last_id)
    cursor = last_id + 1
    total  = 0
    while True:
        batch = api_get(f"/rest/v1/{table}", {
            "select": "*", "Type": "eq.CAR", "Status": "eq.OK",
            "AdId": f"gte.{cursor}",
            "order": "AdId.asc",
            "limit": str(BATCH_SIZE),
        })
        if not batch or not isinstance(batch, list):
            break
        ins = upsert_rows(batch, section)
        total += ins
        last = batch[-1].get("AdId", 0)
        log.info("  Incremental %s: +%d (up to %d)", section, ins, last)
        if len(batch) < BATCH_SIZE:
            break
        cursor = last + 1
        time.sleep(REQ_DELAY)
    set_sync_state(f"last_sync_{section}", datetime.utcnow().isoformat())
    log.info("Incremental done %s: %d new", section, total)

def run_sync():
    log.info("── Sync cycle start ──")
    for table, section in [("Missed", "missing"), ("Found", "found")]:
        conn = get_db()
        count = conn.execute(
            "SELECT COUNT(*) as c FROM vehicles WHERE section=?", (section,)
        ).fetchone()["c"]
        conn.close()
        if count == 0:
            full_sync(table, section)
        else:
            incremental_sync(table, section)
    conn = get_db()
    for row in conn.execute("SELECT section,COUNT(*) c FROM vehicles GROUP BY section"):
        log.info("  DB %s: %d records", row["section"], row["c"])
    conn.close()

def scheduler_loop():
    while True:
        try:
            run_sync()
        except Exception as e:
            log.error("Sync error: %s", e)
        time.sleep(SYNC_INTERVAL)

# ── SEARCH ────────────────────────────────────────────────

def _row_to_dict(row: sqlite3.Row) -> dict:
    d = dict(row)
    try:
        raw = json.loads(d.pop("raw_data", "{}"))
    except Exception:
        raw = {}
    merged = {**raw, **d}
    sec = d.get("section", "?")
    merged["source_section"] = "مفقود" if sec == "missing" else "موجود"
    return merged

def search_supabase_by_chassis(chassis_input: str) -> List[Dict]:
    if not chassis_input:
        return []
    s = to_ascii_digits(chassis_input.strip())
    digits = re.sub(r'\D', '', s)
    if not digits:
        return []
    vin6 = digits[-6:].zfill(6) if len(digits) >= 6 else digits.zfill(6)
    conn = get_db()
    rows = conn.execute(
        "SELECT * FROM vehicles WHERE vin_last6=? ORDER BY id DESC LIMIT 10",
        (vin6,)
    ).fetchall()
    conn.close()
    return [_row_to_dict(r) for r in rows]

def search_supabase_by_plate(plate_input: str) -> List[Dict]:
    if not plate_input:
        return []
    # Normalize the search input the same way we normalize stored plates
    plate_norm = normalize_plate(plate_input)
    if not plate_norm:
        return []
    conn = get_db()
    # Exact match first
    rows = conn.execute(
        "SELECT * FROM vehicles WHERE plate_norm=? ORDER BY id DESC LIMIT 10",
        (plate_norm,)
    ).fetchall()
    # If no exact match, try contains (handles partial input)
    if not rows:
        rows = conn.execute(
            "SELECT * FROM vehicles WHERE plate_norm LIKE ? ORDER BY id DESC LIMIT 10",
            (f"%{plate_norm}%",)
        ).fetchall()
    conn.close()
    return [_row_to_dict(r) for r in rows]

def get_db_stats() -> dict:
    conn = get_db()
    total   = conn.execute("SELECT COUNT(*) c FROM vehicles").fetchone()["c"]
    missing = conn.execute("SELECT COUNT(*) c FROM vehicles WHERE section='missing'").fetchone()["c"]
    found   = conn.execute("SELECT COUNT(*) c FROM vehicles WHERE section='found'").fetchone()["c"]
    conn.close()
    last = get_sync_state("last_sync_missing", "لم تتم بعد")
    return {"total": total, "missing": missing, "found": found, "last_sync": last}

def start_background_sync():
    init_db()
    t = threading.Thread(target=scheduler_loop, daemon=True)
    t.start()
    log.info("Supabase background sync started")

if __name__ == "__main__":
    logging.basicConfig(
        format="%(asctime)s [%(levelname)s] %(message)s",
        level=logging.INFO
    )
    init_db()
    scheduler_loop()
