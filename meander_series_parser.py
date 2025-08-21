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
OUTPUT_JSON = os.path.join(os.path.dirname(__file__), "nowcast_series.json")
VARIABLES = ["T2", "U10", "V10", "WGUST", "sumRadPrec", "cloudines"]

# Időlépések (percben)
LEAD_TIMES = [f"+{str(m).zfill(5)}" for m in range(0, 121, 15)]

# Grid információ
GRID = {
    "lat_north": 48.8,
    "lat_south": 45.651218,
    "lat_delta": 0.014378,
    "lon_west": 15.7,
    "lon_east": 23.231,
    "lon_delta": 0.021274
}

lat_idx = int(round((GRID["lat_north"] - TARGET_LAT) / GRID["lat_delta"]))
lon_idx = int(round((TARGET_LON - GRID["lon_west"]) / GRID["lon_delta"]))

os.makedirs(TMP_DIR, exist_ok=True)

# Aktuális mappa meghatározása UTC óra szerint
utc_hour = datetime.now(timezone.utc).hour
folder_str = str(utc_hour).zfill(2)
FOLDER_URL = f"{BASE_URL}{folder_str}/"
run_time_str = datetime.now(timezone.utc).strftime("%Y%m%d") + "_" + folder_str + "00"

def fetch_value(var, lead_time):
    url = f"{FOLDER_URL}MEANDER-{var}-{run_time_str}{lead_time}.nc.zip"
    local_zip = os.path.join(TMP_DIR, f"{var}_{lead_time}.zip")

    try:
        r = requests.get(url)
        if r.status_code != 200:
            return None
        with open(local_zip, 'wb') as f:
            f.write(r.content)
        with zipfile.ZipFile(local_zip, 'r') as zip_ref:
            zip_ref.extractall(TMP_DIR)
            for name in zip_ref.namelist():
                if name.endswith(".nc"):
                    ds = xr.open_dataset(os.path.join(TMP_DIR, name))
                    arr = ds[var].values
                    return float(arr[0, lat_idx, lon_idx]) if arr.ndim == 3 else float(arr[lat_idx, lon_idx])
    except Exception as e:
        print(f"Hiba ({var}, {lead_time}): {e}")
    return None

series = []

for lead in LEAD_TIMES:
    record = {"lead_minutes": int(lead.strip("+"))}
    values = {var: fetch_value(var, lead) for var in VARIABLES}

    t = values["T2"]
    u = values["U10"]
    v = values["V10"]
    ws = np.sqrt(u**2 + v**2) if u is not None and v is not None else None
    wd = (np.degrees(np.arctan2(u, v)) + 180) % 360 if u is not None and v is not None else None

    record.update({
        "temperature_c": round(t - 273.15, 1) if t is not None else None,
        "wind_speed_ms": round(ws, 2) if ws is not None else None,
        "wind_dir_deg": round(wd, 1) if wd is not None else None,
        "wind_gust_ms": round(values["WGUST"], 2) if values["WGUST"] is not None else None,
        "precip_mm": round(values["sumRadPrec"], 2) if values["sumRadPrec"] is not None else None,
        "cloud_cover_okta": round(values["cloudines"], 1) if values["cloudines"] is not None else None
    })

    series.append(record)

# Mentés
with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
    json.dump(series, f, ensure_ascii=False, indent=2)

print(f"✅ Sorozatos JSON mentve: {OUTPUT_JSON}")
