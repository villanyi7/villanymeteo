import os
import requests
import zipfile
import xarray as xr
import numpy as np
from bs4 import BeautifulSoup
import json
from datetime import datetime, timezone

# Beállítások
BASE_URL = "https://odp.met.hu/weather/nwp/MEANDER/nc/"
TARGET_LAT = 45.8708
TARGET_LON = 18.4566
TMP_DIR = "/tmp/meander/"
OUTPUT_JSON = os.path.join(os.path.dirname(__file__), "nowcast.json")

VARIABLES = ["T2", "U10", "V10", "WGUST", "sumRadPrec", "cloudines"]

# Grid információ a JSON meta alapján
GRID = {
    "lat_north": 48.8,
    "lat_south": 45.651218,
    "lat_delta": 0.014378,
    "lon_west": 15.7,
    "lon_east": 23.231,
    "lon_delta": 0.021274
}

# Grid index számítása
lat_idx = int(round((GRID["lat_north"] - TARGET_LAT) / GRID["lat_delta"]))
lon_idx = int(round((TARGET_LON - GRID["lon_west"]) / GRID["lon_delta"]))

# Ideiglenes könyvtár biztosítása
os.makedirs(TMP_DIR, exist_ok=True)

# Legfrissebb mappa meghatározása
r = requests.get(BASE_URL)
soup = BeautifulSoup(r.text, "html.parser")
folders = [a.text.strip("/") for a in soup.find_all("a") if a.text.strip("/").isdigit()]
from dateutil import parser

now_utc_hour = datetime.now(timezone.utc).hour
valid_folders = []

for folder in sorted(folders):
    folder_url = f"{BASE_URL}{folder}/"
    r = requests.get(folder_url)
    soup = BeautifulSoup(r.text, "html.parser")
    links = soup.find_all("a", href=True)
    # Ha van benne .nc.zip fájl, és nem későbbi mint az aktuális óra
    if any(".nc.zip" in link["href"] for link in links) and int(folder) <= now_utc_hour:
        valid_folders.append(folder)

if not valid_folders:
    print("❌ Nem található érvényes mappa az aktuális UTC időpontig.")
    exit(1)

latest_folder = valid_folders[-1]

FOLDER_URL = f"{BASE_URL}{latest_folder}/"

# Dátum és óra kiszedése (a fájl nevéből)
now_utc = datetime.now(timezone.utc)
run_time_str = now_utc.strftime("%Y%m%d") + "_" + latest_folder.zfill(2) + "00"
file_suffix = "+00000.nc.zip"

def download_and_extract_var(var):
    url = f"{FOLDER_URL}MEANDER-{var}-{run_time_str}{file_suffix}"
    local_zip = os.path.join(TMP_DIR, f"{var}.zip")

    try:
        resp = requests.get(url)
        if resp.status_code != 200:
            print(f"Hiba a letöltésnél: {url}")
            return None
        with open(local_zip, 'wb') as f:
            f.write(resp.content)

        with zipfile.ZipFile(local_zip, 'r') as zip_ref:
            zip_ref.extractall(TMP_DIR)
            for name in zip_ref.namelist():
                if name.endswith(".nc"):
                    return os.path.join(TMP_DIR, name)
    except Exception as e:
        print(f"Hiba a {var} feldolgozásánál: {e}")
    return None

# Változók feldolgozása
data = {}
for var in VARIABLES:
    path = download_and_extract_var(var)
    if not path:
        data[var] = None
        continue
    ds = xr.open_dataset(path)
    arr = ds[var].values
    value = float(arr[0, lat_idx, lon_idx]) if arr.ndim == 3 else float(arr[lat_idx, lon_idx])
    data[var] = value

# Feldolgozás
temp_c = data["T2"] - 273.15 if data["T2"] is not None else None
wind_speed = np.sqrt(data["U10"]**2 + data["V10"]**2) if data["U10"] is not None and data["V10"] is not None else None
wind_dir = (np.degrees(np.arctan2(data["U10"], data["V10"])) + 180) % 360 if data["U10"] is not None and data["V10"] is not None else None
cloud = data["cloudines"]
precip = data["sumRadPrec"]
gust = data["WGUST"]

# Felhőleírás
cloud_desc = ""
if cloud is not None:
    if cloud <= 1:
        cloud_desc = "derült"
    elif cloud <= 3:
        cloud_desc = "enyhén felhős"
    elif cloud <= 6:
        cloud_desc = "többnyire felhős"
    else:
        cloud_desc = "borult"

# Szélleírás
wind_desc = ""
if wind_speed is not None:
    if wind_speed < 1:
        wind_desc = "szélcsend"
    elif wind_speed < 5:
        wind_desc = "mérsékelt szél"
    elif wind_speed < 10:
        wind_desc = "élénk szél"
    else:
        wind_desc = "erős szél"

precip_desc = f"{precip:.1f} mm csapadék várható" if precip is not None and precip > 0 else "csapadék nem valószínű"

summary = "Nincs elérhető részletes adat."
if temp_c is not None:
    summary = f"{cloud_desc.capitalize()}, {round(temp_c)} °C, {wind_desc}. {precip_desc}."

# JSON mentés
result = {
    "timestamp_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    "temperature_c": round(temp_c, 1) if temp_c is not None else None,
    "wind_speed_ms": round(wind_speed, 2) if wind_speed is not None else None,
    "wind_dir_deg": round(wind_dir, 1) if wind_dir is not None else None,
    "wind_gust_ms": round(gust, 2) if gust is not None else None,
    "precip_mm": round(precip, 2) if precip is not None else None,
    "cloud_cover_okta": round(cloud, 1) if cloud is not None else None,
    "summary_hu": summary,
    "description_hu": "Ez a NOWCAST (élő frissítés) egy 0–2 órás rövidtávú előrejelzés, amely 10 percenként frissül. " + summary
}

with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
    json.dump(result, f, ensure_ascii=False, indent=2)

print("✅ JSON mentve:", OUTPUT_JSON)
