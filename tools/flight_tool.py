import os
import re

import airportsdata
import pycountry
import requests
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("AVIATIONSTACK_API_KEY")
DEFAULT_ORIGIN_IATA = os.getenv("DEFAULT_ORIGIN_IATA", "DAC")
BASE_URL = "https://api.aviationstack.com/v1/flights"
AIRPORTS = airportsdata.load("IATA")

COUNTRY_ALIASES = {
    "usa": "US", "u.s.a": "US", "america": "US", "united states": "US",
    "uk": "GB", "britain": "GB", "england": "GB", "uae": "AE",
    "dubai": "AE", "south korea": "KR", "korea": "KR", "russia": "RU",
    "vietnam": "VN", "bangladesh": "BD", "india": "IN", "japan": "JP",
    "china": "CN", "singapore": "SG", "malaysia": "MY", "thailand": "TH",
    "indonesia": "ID", "nepal": "NP", "qatar": "QA", "saudi arabia": "SA",
    "turkey": "TR", "canada": "CA", "australia": "AU", "germany": "DE",
    "france": "FR", "italy": "IT", "spain": "ES",
}
COUNTRY_MAIN_AIRPORT = {
    "BD": "DAC", "IN": "DEL", "JP": "NRT", "US": "JFK", "GB": "LHR",
    "AE": "DXB", "SG": "SIN", "MY": "KUL", "TH": "BKK", "ID": "CGK",
    "CN": "PEK", "KR": "ICN", "NP": "KTM", "QA": "DOH", "SA": "JED",
    "TR": "IST", "CA": "YYZ", "AU": "SYD", "DE": "FRA", "FR": "CDG",
    "IT": "FCO", "ES": "MAD",
}
CITY_MAIN_AIRPORT = {
    "dhaka": "DAC", "delhi": "DEL", "new delhi": "DEL", "mumbai": "BOM",
    "kolkata": "CCU", "chennai": "MAA", "bangalore": "BLR",
    "bengaluru": "BLR", "tokyo": "NRT", "osaka": "KIX", "kyoto": "KIX",
    "new york": "JFK", "london": "LHR", "dubai": "DXB",
    "singapore": "SIN", "kuala lumpur": "KUL", "bangkok": "BKK",
    "doha": "DOH", "istanbul": "IST", "toronto": "YYZ", "sydney": "SYD",
    "paris": "CDG", "rome": "FCO", "madrid": "MAD", "frankfurt": "FRA",
}
GLOBAL_KEYWORDS = (
    "all country", "all countries", "global flight", "global flights",
    "all flight", "all flights", "worldwide flight", "worldwide flights",
)


def clean_text(value: str) -> str:
    return re.sub(r"\s+", " ", str(value).lower().strip())


def country_name_to_code(value: str):
    value = clean_text(value)
    if value in COUNTRY_ALIASES:
        return COUNTRY_ALIASES[value]
    try:
        return pycountry.countries.lookup(value).alpha_2
    except LookupError:
        return None


def resolve_location_to_iata(location: str):
    if not location:
        return None
    raw = location.strip()
    if re.fullmatch(r"[A-Za-z]{3}", raw):
        code = raw.upper()
        return code if code in AIRPORTS else None

    value = clean_text(raw)
    if value in CITY_MAIN_AIRPORT:
        return CITY_MAIN_AIRPORT[value]

    country_code = country_name_to_code(value)
    if country_code:
        preferred = COUNTRY_MAIN_AIRPORT.get(country_code)
        if preferred in AIRPORTS:
            return preferred
        matches = [
            (iata, airport) for iata, airport in AIRPORTS.items()
            if str(airport.get("country", "")).upper() == country_code
        ]
        if matches:
            return matches[0][0]

    city_matches = []
    for iata, airport in AIRPORTS.items():
        city = clean_text(airport.get("city", ""))
        name = clean_text(airport.get("name", ""))
        if city == value:
            city_matches.append(iata)
        elif value and (value in city or value in name):
            city_matches.append(iata)
    return city_matches[0] if city_matches else None


def find_location_mentions(query: str):
    """Return recognized country/city mentions in their actual query order."""
    q = query.lower()
    candidates = []
    for name in list(COUNTRY_ALIASES) + list(CITY_MAIN_AIRPORT):
        for match in re.finditer(r"(?<!\w)" + re.escape(name) + r"(?!\w)", q):
            candidates.append((match.start(), name))
    for country in pycountry.countries:
        name = country.name.lower()
        if len(name) >= 4:
            for match in re.finditer(r"(?<!\w)" + re.escape(name) + r"(?!\w)", q):
                candidates.append((match.start(), name))
    candidates.sort(key=lambda item: item[0])
    result = []
    for _, name in candidates:
        code = resolve_location_to_iata(name)
        if code and code not in result:
            result.append(code)
    return result


def parse_route(query: str):
    """Resolve a route without silently turning an ambiguous query into a global search."""
    q = query.strip().lower()
    if any(keyword in q for keyword in GLOBAL_KEYWORDS):
        return None, None

    codes = re.findall(r"\b[A-Z]{3}\b", query)
    codes = [code.upper() for code in codes if code.upper() in AIRPORTS]
    if len(codes) >= 2:
        return codes[0], codes[1]

    # Explicit "from X to Y" and "to Y from X" forms.
    stop = r"(?:\s+(?:on|for|under|including|with|in|at)\b|[.!?]|$)"
    match = re.search(r"\bfrom\s+(.+?)\s+to\s+(.+?)" + stop, q)
    if match:
        return resolve_location_to_iata(match.group(1)), resolve_location_to_iata(match.group(2))
    match = re.search(r"\bto\s+(.+?)\s+from\s+(.+?)" + stop, q)
    if match:
        return resolve_location_to_iata(match.group(2)), resolve_location_to_iata(match.group(1))

    mentions = find_location_mentions(q)
    from_match = re.search(r"\bfrom\s+(.+?)(?:[.!?]|$)", q)
    if from_match:
        origin_mentions = find_location_mentions(from_match.group(1))
        origin = origin_mentions[0] if origin_mentions else None
        if origin:
            destinations = [code for code in mentions if code != origin]
            if destinations:
                return origin, destinations[0]
            return origin, None

    to_match = re.search(r"\bto\s+(.+?)(?:[.!?]|$)", q)
    if to_match:
        destination_mentions = find_location_mentions(to_match.group(1))
        destination = destination_mentions[0] if destination_mentions else None
        if destination:
            origins = [code for code in mentions if code != destination]
            return (origins[0] if origins else None), destination

    if len(mentions) >= 2:
        return mentions[0], mentions[1]
    if len(mentions) == 1 and DEFAULT_ORIGIN_IATA:
        return DEFAULT_ORIGIN_IATA.upper(), mentions[0]
    return None, None


def format_flight(flight: dict):
    airline = (flight.get("airline") or {}).get("name") or "Unknown airline"
    number = (flight.get("flight") or {}).get("iata") or "Unknown flight number"
    dep = flight.get("departure") or {}
    arr = flight.get("arrival") or {}
    return (
        f"Airline: {airline}\nFlight: {number}\n"
        f"Status: {flight.get('flight_status') or 'Unknown'}\n"
        f"Departure: {dep.get('airport') or 'Unknown'} ({dep.get('iata') or 'N/A'}) "
        f"at {dep.get('scheduled') or 'Unknown'}\n"
        f"Arrival: {arr.get('airport') or 'Unknown'} ({arr.get('iata') or 'N/A'}) "
        f"at {arr.get('scheduled') or 'Unknown'}"
    )


def search_flights(query: str, limit: int = 10):
    if not API_KEY:
        return "Flight search unavailable: AVIATIONSTACK_API_KEY is not configured."

    dep_iata, arr_iata = parse_route(query)
    if not dep_iata and not arr_iata:
        return (
            "No flight route could be confidently extracted from the request. "
            "Specify a route such as 'flights from Dhaka to Delhi'. "
            "No global flight search was performed."
        )

    params = {"access_key": API_KEY, "limit": min(max(limit, 1), 100)}
    if dep_iata:
        params["dep_iata"] = dep_iata
    if arr_iata:
        params["arr_iata"] = arr_iata

    try:
        response = requests.get(BASE_URL, params=params, timeout=30)
        response.raise_for_status()
        data = response.json()
    except requests.RequestException as exc:
        return f"Flight API request failed: {exc}"
    except ValueError:
        return "Flight API returned invalid JSON."

    if data.get("error"):
        error = data["error"]
        return f"Flight API error ({error.get('code', 'unknown')}): {error.get('message', 'Unknown error')}"

    flights = data.get("data") or []
    # Enforce route matching locally as well as in API parameters.
    if dep_iata:
        flights = [f for f in flights if (f.get("departure") or {}).get("iata") == dep_iata]
    if arr_iata:
        flights = [f for f in flights if (f.get("arrival") or {}).get("iata") == arr_iata]

    route = f"{dep_iata or 'Any'} -> {arr_iata or 'Any'}"
    if not flights:
        return (
            f"No matching live flight records were returned for {route}. "
            "AviationStack supplies flight-status data, not ticket fares. "
            "Do not infer availability or prices from this result."
        )

    formatted = [format_flight(f) for f in flights[:limit]]
    return (
        f"Source: AviationStack live/status API\nRequested route: {route}\n"
        f"Matching records: {len(formatted)}\n\n" + "\n\n---\n\n".join(formatted)
        + "\n\nNote: This is flight-status data, not a fare quote or booking confirmation."
    )


if __name__ == "__main__":
    for sample in ("india trip from bangladesh", "flights from Dhaka to Delhi", "from Bangladesh to India"):
        print(sample, "=>", parse_route(sample))
