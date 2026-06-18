import httpx
import os

PLACES_URL = "https://maps.googleapis.com/maps/api/place/findplacefromtext/json"
GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"


def _key():
    return os.getenv("GOOGLE_PLACES_API_KEY")

GENERAL_KEYWORDS = [
    "الرياض", "جدة", "مكة", "المدينة", "الدمام", "الخبر", "الظهران",
    "الاحساء", "الأحساء", "القصيم", "بريدة", "تبوك", "أبها", "جازان",
    "نجران", "الباحة", "عرعر", "سكاكا", "حائل", "ينبع",
]


async def search_place(address: str) -> dict | None:
    async with httpx.AsyncClient() as client:
        response = await client.get(PLACES_URL, params={
            "input": address,
            "inputtype": "textquery",
            "fields": "name,formatted_address,geometry",
            "key": _key(),
            "language": "ar",
            "locationbias": "rectangle:16.0,34.5|32.0,56.0",
        })
        data = response.json()

    if data.get("status") == "OK" and data.get("candidates"):
        place = data["candidates"][0]
        return {
            "name": place.get("name", ""),
            "formatted_address": place.get("formatted_address", ""),
            "lat": place["geometry"]["location"]["lat"],
            "lng": place["geometry"]["location"]["lng"],
        }
    return None


async def geocode_city(city: str) -> dict | None:
    """يحول اسم المدينة إلى إحداثيات."""
    async with httpx.AsyncClient() as client:
        response = await client.get(GEOCODE_URL, params={
            "address": f"{city}، السعودية",
            "key": _key(),
            "language": "ar",
        })
        data = response.json()

    if data.get("status") == "OK" and data.get("results"):
        loc = data["results"][0]["geometry"]["location"]
        return {"lat": loc["lat"], "lng": loc["lng"]}
    return None


async def build_location_question(address: str) -> dict:
    is_general = any(kw in address for kw in GENERAL_KEYWORDS) and len(address.split()) <= 2

    if is_general:
        # نجيب إحداثيات المدينة لفتح الخريطة عليها مباشرة
        coords = await geocode_city(address)
        result = {
            "type": "refine_location",
            "message": f"أين بالضبط في {address}؟ مثلاً: الحي، الشارع، أو اسم المبنى",
            "show_map": True,
            "current_city": address,
        }
        if coords:
            result["place"] = coords
        return result

    return {
        "type": "confirm_location",
        "message": f"هل هذا العنوان صحيح: {address}؟",
        "show_map": True,
    }
