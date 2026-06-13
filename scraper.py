"""
Scraper module for sudancarsfinder website.
Queries Firebase Firestore directly using the exposed API key.
"""

import requests
import re
from typing import List, Dict, Optional

# Firebase configuration extracted from the website
FIREBASE_CONFIG = {
    "apiKey": "AIzaSyDvAx6-priGfzGLh2AlazSkIvsoc0OcW4Q",
    "authDomain": "sudancarsrecover.firebaseapp.com",
    "projectId": "sudancarsrecover",
    "storageBucket": "sudancarsrecover.firebasestorage.app",
    "messagingSenderId": "222129422162",
    "appId": "1:222129422162:web:c3e8d3c498b53f96afc48b"
}

# Firestore REST API endpoint for running queries
FIRESTORE_URL = f"https://firestore.googleapis.com/v1/projects/{FIREBASE_CONFIG['projectId']}/databases/(default)/documents:runQuery"

def normalize_chassis_input(chassis_input: str) -> str:
    """
    Normalize chassis input according to website instructions:
    - Take last 6 characters
    - If less than 6, pad with leading zeros
    - Only keep digits
    """
    # Extract only digits
    digits = re.sub(r'\D', '', chassis_input)
    if not digits:
        return ""

    # Take last 6 digits, or pad if less than 6
    if len(digits) >= 6:
        return digits[-6:]
    else:
        return digits.zfill(6)

def normalize_plate_input(plate_input: str) -> str:
    """
    Normalize plate input:
    - Remove spaces, hyphens
    - Convert to uppercase (common for license plates)
    """
    normalized = re.sub(r'[\s\-]', '', plate_input).upper()
    return normalized

def normalize_input(general_input: str) -> str:
    """
    General normalization: remove spaces, hyphens, convert to lowercase
    As used in the chatbot.js for owner_chassis_full_norm
    """
    return re.sub(r'[\s\-/]', '', general_input.lower())

def normalize_tracking_number(tracking_input: str) -> Optional[str]:
    """
    Normalize tracking number input to standard format: TRK-YYYY-NNNN
    Accepts formats like:
    - "TRK-2026-0042"
    - "trk 2026 42"
    - "2026-0042"
    - "0042" (assumes current year)
    """
    # Extract only digits
    digits = re.sub(r'[^\d]', '', tracking_input)
    if not digits:
        return None

    # Determine year and sequence
    if len(digits) >= 8:
        year = digits[0:4]
        seq = digits[4:]
    else:
        # Assume current year if not enough digits for year
        from datetime import datetime
        year = str(datetime.now().year)
        seq = digits

    # Validate year (should be 4 digits)
    if not re.match(r'^\d{4}$', year):
        return None

    # Take last 4 digits for sequence, pad with zeros if needed
    if len(seq) > 4:
        seq = seq[-4:]  # Keep last 4 digits
    seq = seq.zfill(4)  # Pad to 4 digits with leading zeros

    return f"TRK-{year}-{seq}"

def query_firestore_collection(collection_name: str,
                             field: str,
                             value: str,
                             limit: int = 10) -> List[Dict]:
    """
    Query Firestore collection for documents where field == value
    Returns list of document dictionaries
    """
    url = FIRESTORE_URL

    # Firestore REST API query structure for :runQuery endpoint
    payload = {
        "structuredQuery": {
            "from": [{"collectionId": collection_name}],
            "where": {
                "fieldFilter": {
                    "field": {"fieldPath": field},
                    "op": "EQUAL",
                    "value": {"stringValue": value}
                }
            },
            "limit": limit
        }
    }

    params = {"key": FIREBASE_CONFIG["apiKey"]}

    try:
        response = requests.post(url, json=payload, params=params)
        response.raise_for_status()
        data = response.json()

        documents = []
        if isinstance(data, list):  # runQuery returns a list of responses
            for response_item in data:
                if "document" in response_item:
                    doc = response_item["document"]
                    # Convert Firestore document format to simpler dict
                    fields = {}
                    for key, val in doc["fields"].items():
                        # Extract the actual value from Firestore type format
                        if "stringValue" in val:
                            fields[key] = val["stringValue"]
                        elif "booleanValue" in val:
                            fields[key] = val["booleanValue"]
                        elif "integerValue" in val:
                            fields[key] = int(val["integerValue"])
                        elif "timestampValue" in val:
                            fields[key] = val["timestampValue"]
                        elif "arrayValue" in val:
                            # Handle arrays if needed
                            fields[key] = val["arrayValue"]
                        else:
                            fields[key] = val

                    fields["name"] = doc["name"]  # Document path
                    documents.append(fields)

        return documents
    except Exception as e:
        print(f"Error querying Firestore: {e}")
        return []

def search_by_chassis(chassis_input: str) -> List[Dict]:
    """
    Search for vehicles by chassis number (last 6 digits)
    """
    normalized = normalize_chassis_input(chassis_input)
    if not normalized:
        return []

    # Query where owner_chassis_full_norm == normalized AND owner_is_plate == false
    results = query_firestore_collection(
        "confirmed_matches",
        "owner_chassis_full_norm",
        normalized,
        limit=20
    )

    # Filter for chassis searches (not plates)
    chassis_results = [
        doc for doc in results
        if doc.get("owner_is_plate") == False
    ]

    return chassis_results

def search_by_plate(plate_input: str) -> List[Dict]:
    """
    Search for vehicles by license plate number
    """
    normalized = normalize_plate_input(plate_input)
    if not normalized:
        return []

    # Query where owner_chassis_full_norm == normalized AND owner_is_plate == true
    results = query_firestore_collection(
        "confirmed_matches",
        "owner_chassis_full_norm",
        normalized,
        limit=20
    )

    # Filter for plate searches
    plate_results = [
        doc for doc in results
        if doc.get("owner_is_plate") == True
    ]

    return plate_results

def search_by_tracking_number(tracking_input: str) -> List[Dict]:
    """
    Search for records by tracking number (format: TRK-YYYY-NNNN)
    """
    normalized = normalize_tracking_number(tracking_input)
    if not normalized:
        return []

    results = query_firestore_collection(
        "confirmed_matches",
        "tracking_number",
        normalized,
        limit=5
    )

    return results

def format_search_results(results: List[Dict], search_type: str) -> str:
    """
    Format search results into a readable message
    """
    if not results:
        if search_type == "chassis":
            return "لا توجد نتائج لمحرك الشاسي المذكور. يرجى التحقق من الرقم والمحاولة مرة أخرى."
        elif search_type == "plate":
            return "لا توجد نتائج للرقم اللوحة المذكور. يرجى التحقق من الرقم والمحاولة مرة أخرى."
        elif search_type == "tracking":
            return "لا توجد نتائج numer تتبع المذكور. يرجى التحقق من الرقم والمحاولة مرة أخرى."
        else:
            return "لا توجد نتائج. يرجى المحاولة مرة أخرى."

    messages = []
    for i, doc in enumerate(results[:5], 1):  # Limit to 5 results
        msg = f"النتيجة {i}:\n"

        # Basic info
        if doc.get("brand"):
            msg += f"العلامة التجارية: {doc['brand']}\n"
        if doc.get("model"):
            msg += f"النموذج: {doc['model']}\n"

        # Owner info (person who reported car missing)
        if doc.get("owner_brand"):
            msg += f"علامة سيارة المبلغ: {doc['owner_brand']}\n"
        if doc.get("owner_model"):
            msg += f"نموذج سيارة المبلغ: {doc['owner_model']}\n"
        if doc.get("owner_phone"):
            msg += f"رقم هاتف المبلغ: {doc['owner_phone']}\n"

        # Finder info (person who found car)
        if doc.get("finder_phone"):
            msg += f"رقم هاتف الباحث: {doc['finder_phone']}\n"
        if doc.get("finder_info"):
            msg += f"معلومات الباحث: {doc['finder_info']}\n"

        # Tracking number and status
        if doc.get("tracking_number"):
            msg += f"رقم التتبع: {doc['tracking_number']}\n"
        if doc.get("contacted") is not None:
            contacted = "نعم" if doc["contacted"] else "لا"
            msg += f"تم التواصل: {contacted}\n"
        if doc.get("timestamp"):
            msg += f"التاريخ: {doc['timestamp']}\n"

        messages.append(msg)

    return "\n---\n".join(messages)

if __name__ == "__main__":
    # Test the scraper
    print("Testing chassis search...")
    chassis_results = search_by_chassis("000020")  # From sample data
    print(f"Found {len(chassis_results)} chassis results")
    if chassis_results:
        print(format_search_results(chassis_results, "chassis"))

    print("\nTesting plate search...")
    plate_results = search_by_plate("TEST123")  # Non-existent plate
    print(f"Found {len(plate_results)} plate results")

    print("\nTesting tracking number search...")
    tracking_results = search_by_tracking_number("TRK-2026-2357")  # From sample
    print(f"Found {len(tracking_results)} tracking results")
    if tracking_results:
        print(format_search_results(tracking_results, "tracking"))