"""
Facebook scraper for Sudan car searches.
Searches public Facebook groups for vehicle information.
"""

import re
import time
import random
from typing import List, Dict, Optional
from facebook_scraper import get_posts
import logging

logger = logging.getLogger(__name__)

# Facebook group ID for "محرك بحث العربات المفقودة في السودان"
FACEBOOK_GROUP_ID = "2158481518233313"

def normalize_arabic_indicators(text: str) -> str:
    """
    Normalize Arabic-Indic digits to Western Arabic digits
    """
    arabic_indicators = {
        '٠': '0', '١': '1', '٢': '2', '٣': '3', '٤': '4',
        '٥': '5', '٦': '6', '٧': '7', '٨': '8', '٩': '9'
    }

    for arabic, western in arabic_indicators.items():
        text = text.replace(arabic, western)
    return text

def extract_vin_plate_from_text(text: str) -> List[Dict[str, str]]:
    """
    Extract VIN/chassis and plate numbers from text
    Returns list of dictionaries with type and value
    """
    results = []

    # Normalize text
    normalized_text = normalize_arabic_indicators(text)

    # Patterns for VIN/chassis (last 6 digits)
    # Look for sequences of 6 digits, possibly preceded by labels
    chassis_patterns = [
        r'(?:شاسي|chassis|vin|VIN)[\s:]*([0-9]{6})',
        r'(?:آخر\s*6\s*أرقام|last\s*6\s*digits)[\s:]*([0-9]{6})',
        r'(?:رقم\s*الشاسي|chassis\s*number)[\s:]*([0-9]{6})',
        r'\b([0-9]{6})\b(?=\s*(?:شاسي|chassis|vin|VIN))',
        r'\b([0-9]{6})\b(?=\s*(?:آخر\s*6\s*أرقام|last\s*6\s*digits))'
    ]

    # Patterns for license plates
    # Sudanese plates typically have 3-4 Arabic letters followed by 3-4 numbers
    plate_patterns = [
        r'(?:لوحة|plate|plate\s*number)[\s:]*([؀-ۿ0-9\s\-]{3,10})',
        r'(?:رقم\s*اللوحة|plate\s*number)[\s:]*([؀-ۿ0-9\s\-]{3,10})',
        r'\b([؀-ۿ]{1,3}[0-9]{3,4})\b',  # Common Sudanese plate format
        r'\b([0-9]{3,4}[؀-ۿ]{1,3})\b'   # Reverse format
    ]

    # Search for chassis/VIN patterns
    for pattern in chassis_patterns:
        matches = re.findall(pattern, normalized_text, re.IGNORECASE)
        for match in matches:
            if len(match) == 6 and match.isdigit():
                results.append({
                    "type": "chassis",
                    "value": match,
                    "confidence": "high"
                })

    # Search for plate patterns
    for pattern in plate_patterns:
        matches = re.findall(pattern, normalized_text)
        for match in matches:
            # Clean up the match
            cleaned = re.sub(r'[\s\-]', '', match)
            if len(cleaned) >= 3:  # Minimum reasonable plate length
                results.append({
                    "type": "plate",
                    "value": cleaned,
                    "confidence": "medium"
                })

    # Also look for any 6-digit sequences that might be chassis numbers
    six_digit_matches = re.findall(r'\b([0-9]{6})\b', normalized_text)
    for match in six_digit_matches:
        # Check if it's not already captured
        if not any(item["type"] == "chassis" and item["value"] == match for item in results):
            results.append({
                "type": "chassis",
                "value": match,
                "confidence": "low"
            })

    return results

def search_facebook_posts(query: str, limit: int = 10) -> List[Dict]:
    """
    Search Facebook posts for a query
    Returns list of matching posts with extracted vehicle info
    """
    try:
        # Get posts from the Facebook group
        # Increase number of pages to ensure we get enough results
        pages_needed = max(3, limit//5 + 2)  # At least 3 pages, or more based on limit
        # Set headers to mimic a real browser to avoid bot detection
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
            'Accept-Language': 'en-US,en;q=0.9',
            'Accept-Encoding': 'gzip, deflate, br',
            'Accept-Charset': 'utf-8',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
            'Sec-Fetch-Dest': 'document',
            'Sec-Fetch-Mode': 'navigate',
            'Sec-Fetch-Site': 'none',
            'Sec-Fetch-User': '?1',
            'Cache-Control': 'max-age=0',
            'DNT': '1',
        }
        posts = get_posts(
            group=FACEBOOK_GROUP_ID,
            pages=pages_needed,
            options={"allow_extra_requests": True, "headers": headers},  # Allow extra requests if needed
            extra_info=False,
            timeout=30  # Add timeout
        )

        results = []
        query_lower = query.lower()

        for i, post in enumerate(posts):
            if i >= limit:
                break

            try:
                post_text = post.get('text', '')
                if not post_text:
                    continue

                # Check if query appears in the post (case insensitive)
                if query_lower in post_text.lower():
                    # Extract VIN/plate information from the post
                    vehicle_info = extract_vin_plate_from_text(post_text)

                    if vehicle_info:
                        # Create result entry
                        result = {
                            "source": "facebook",
                            "post_text": post_text[:200] + "..." if len(post_text) > 200 else post_text,
                            "post_time": str(post.get('time', '')),
                            "post_url": post.get('post_url', ''),
                            "vehicle_info": vehicle_info,
                            "raw_post": post  # Keep for debugging if needed
                        }
                        results.append(result)

            except Exception as e:
                logger.warning(f"Error processing Facebook post: {e}")
                continue

            # Add delay to avoid rate limiting
            time.sleep(random.uniform(1, 3))

        return results

    except Exception as e:
        logger.error(f"Error searching Facebook: {e}")
        return []

def search_by_chassis_facebook(chassis_input: str) -> List[Dict]:
    """
    Search for vehicles by chassis number in Facebook posts
    """
    normalized = chassis_input.strip()
    if not normalized:
        return []

    # Search for the chassis number
    results = search_facebook_posts(normalized, limit=15)

    # Format results to match our standard format
    formatted_results = []
    for result in results:
        # Create a standardized result format
        formatted_result = {
            "source": "facebook",
            "brand": "Unknown",
            "model": "Unknown",
            "owner_brand": "Unknown",
            "owner_model": "Unknown",
            "owner_phone": "See Facebook post",
            "finder_phone": "N/A",
            "finder_info": "Found via Facebook group search",
            "tracking_number": "N/A",
            "contacted": None,
            "timestamp": result.get("post_time", ""),
            "facebook_post": result.get("post_text", ""),
            "vehicle_info": result.get("vehicle_info", [])
        }
        formatted_results.append(formatted_result)

    return formatted_results

def search_by_plate_facebook(plate_input: str) -> List[Dict]:
    """
    Search for vehicles by license plate number in Facebook posts
    """
    normalized = plate_input.strip()
    if not normalized:
        return []

    # Search for the plate number
    results = search_facebook_posts(normalized, limit=15)

    # Format results to match our standard format
    formatted_results = []
    for result in results:
        # Create a standardized result format
        formatted_result = {
            "source": "facebook",
            "brand": "Unknown",
            "model": "Unknown",
            "owner_brand": "Unknown",
            "owner_model": "Unknown",
            "owner_phone": "See Facebook post",
            "finder_phone": "N/A",
            "finder_info": "Found via Facebook group search",
            "tracking_number": "N/A",
            "contacted": None,
            "timestamp": result.get("post_time", ""),
            "facebook_post": result.get("post_text", ""),
            "vehicle_info": result.get("vehicle_info", [])
        }
        formatted_results.append(formatted_result)

    return formatted_results

if __name__ == "__main__":
    # Test the Facebook scraper
    print("Testing Facebook chassis search...")
    results = search_by_chassis_facebook("059396")
    print(f"Found {len(results)} results from Facebook")

    print("\nTesting Facebook plate search...")
    results = search_by_plate_facebook("28375")
    print(f"Found {len(results)} results from Facebook")