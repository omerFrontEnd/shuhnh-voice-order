import httpx
import os
from services.gemini import enhance_address

GEOCODE_URL = "https://maps.googleapis.com/maps/api/geocode/json"


def _key():
    return os.getenv("GOOGLE_PLACES_API_KEY")


GENERAL_KEYWORDS = [
    "الرياض", "جدة", "مكة", "المدينة", "الدمام", "الخبر", "الظهران",
    "الاحساء", "الأحساء", "القصيم", "بريدة", "تبوك", "أبها", "جازان",
    "نجران", "الباحة", "عرعر", "سكاكا", "حائل", "ينبع",
]

# دقة Geocoding — rooftop/range = دقيق، geometric_center/approximate = تقريبي
PRECISE_TYPES = {"ROOFTOP", "RANGE_INTERPOLATED"}


async def geocode_address(address: str) -> dict | None:
    """يحول عنوان نصي لإحداثيات عبر Geocoding API."""
    async with httpx.AsyncClient() as client:
        response = await client.get(GEOCODE_URL, params={
            "address": address,
            "key": _key(),
            "language": "ar",
            "region": "SA",
        })
        data = response.json()

    if data.get("status") == "OK" and data.get("results"):
        result = data["results"][0]
        loc = result["geometry"]["location"]
        location_type = result["geometry"].get("location_type", "")
        return {
            "formatted_address": result.get("formatted_address", ""),
            "lat": loc["lat"],
            "lng": loc["lng"],
            "location_type": location_type,
            "precise": location_type in PRECISE_TYPES,
        }
    return None


async def geocode_city(city: str) -> dict | None:
    """يحول اسم المدينة لإحداثيات."""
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


async def search_place(address: str) -> dict | None:
    """يبحث عن عنوان — يُحسّنه بـ Gemini ثم يستخدم Geocoding API."""
    # تحسين العنوان بـ Gemini
    enhanced = enhance_address(address)

    place = await geocode_address(enhanced)
    if not place:
        # fallback للعنوان الأصلي
        place = await geocode_address(address)
    if not place:
        return None

    # لو الدقة منخفضة (مدينة فقط) نرجع None لنفتح الخريطة
    if not place["precise"]:
        return None

    return {
        "name": place["formatted_address"],
        "formatted_address": place["formatted_address"],
        "lat": place["lat"],
        "lng": place["lng"],
    }


async def build_location_question(address: str) -> dict:
    is_general = any(kw in address for kw in GENERAL_KEYWORDS) and len(address.split()) <= 2

    if is_general:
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

    # عنوان محدد — نحاول geocoding لنحصل على إحداثيات المنطقة لفتح الخريطة عليها
    enhanced = enhance_address(address)
    place = await geocode_address(enhanced) or await geocode_address(address)

    result = {
        "type": "confirm_location",
        "message": f"حدد موقعك بدقة على الخريطة",
        "show_map": True,
    }
    if place:
        result["place"] = {"lat": place["lat"], "lng": place["lng"]}

    return result
