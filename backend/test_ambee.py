
import os
import requests
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("AMBEE_API_KEY")

URL = "https://api.ambeedata.com/v3/aq/latest"

if not API_KEY:
    raise SystemExit("Ambee API key is missing.")

headers = {
    "x-api-key": API_KEY,
    "Content-Type": "application/json"
}

locations = [
    ("Nashik Centre", 19.9975, 73.7898),
    ("Nashik Industrial Area", 19.9800, 73.7500),
    ("Sinnar", 19.8450, 74.0000),
    ("Mumbai", 19.0760, 72.8777),
    ("Pune", 18.5204, 73.8567),
    ("Delhi", 28.6139, 77.2090)
]

for name, lat, lng in locations:

    params = {
        "lat": lat,
        "lng": lng,
        "aqiStandard": "IN"
    }

    try:
        response = requests.get(
            URL,
            headers=headers,
            params=params,
            timeout=20
        )

        response.raise_for_status()

        print("Requested URL:", response.url)

        result = response.json()

        print("Returned Latitude:", result.get("lat"))
        print("Returned Longitude:", result.get("lng"))
        print("Full Response:", result)

        records = response.json().get("data", [])

        if not records:
            print(name, "- No data available")
            continue

        data = records[0]

        print("\n-------------------------")
        print("Location:", name)
        print("Coordinates:", lat, lng)
        print("AQI:", data.get("AQI"))
        print("PM2.5:", data.get("PM25"))
        print("PM10:", data.get("PM10"))
        print("Timestamp:", data.get("timestamp"))

    except requests.RequestException as error:
        print(name, "- Request failed:", error)
        break
