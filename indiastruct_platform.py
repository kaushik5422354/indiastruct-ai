#!/usr/bin/env python3
"""
IndiaStruct AI — Full-Stack Live Site Assessment, Soil/Solar/Vastu & 3D Studio
Single-file Python server (Standard Library Only — Render & Pydroid 3 Ready).
"""

import concurrent.futures
import datetime
import json
import math
import os
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))
USER_AGENT = "IndiaStructAI/2.0 (EngineeringSiteAssessment)"

INDIA_BOUNDS = {"min_lat": 6.0, "max_lat": 37.6, "min_lon": 68.0, "max_lon": 98.0}

SOIL_PROFILES = {
    "hard_rock": {
        "label": "Hard Rock / Dense Gravel",
        "sbc_kpa": 450,
        "ground_hex": "#475569",
        "note": "High safe bearing capacity (~450 kN/m²); minimal settlement risk.",
    },
    "red_laterite": {
        "label": "Red / Laterite Soil",
        "sbc_kpa": 220,
        "ground_hex": "#7c3f2c",
        "note": "Good drainage and moderate-to-high bearing capacity (~220 kN/m²).",
    },
    "alluvial_sandy": {
        "label": "Alluvial / Sandy Soil",
        "sbc_kpa": 140,
        "ground_hex": "#856c4b",
        "note": "Moderate bearing (~140 kN/m²); requires tie-beams or raft against differential settlement.",
    },
    "black_cotton": {
        "label": "Black Cotton / Expansive Clay",
        "sbc_kpa": 100,
        "ground_hex": "#2e2a27",
        "note": "High swell-shrink clay; strictly requires Under-Reamed Piles (IS 2911) below active moisture zone.",
    },
    "coastal_soft": {
        "label": "Coastal / Soft Marshy Soil",
        "sbc_kpa": 75,
        "ground_hex": "#3f4d3e",
        "note": "Low bearing capacity (~75 kN/m²) and high water table; requires deep RCC piles.",
    },
}


def http_get_json(url, timeout=12):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def in_indian_subcontinent(lat, lon):
    return (
        INDIA_BOUNDS["min_lat"] <= lat <= INDIA_BOUNDS["max_lat"]
        and INDIA_BOUNDS["min_lon"] <= lon <= INDIA_BOUNDS["max_lon"]
    )


def haversine_km(lat1, lon1, lat2, lon2):
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lon2 - lon1)
    a = math.sin(dp / 2.0) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2.0) ** 2
    return round(2.0 * r * math.atan2(math.sqrt(a), math.sqrt(1.0 - a)), 1)


def decode_wmo(code):
    table = {
        0: "Clear Sky", 1: "Mainly Clear", 2: "Partly Cloudy", 3: "Overcast",
        45: "Fog", 51: "Light Drizzle", 61: "Light Rain", 63: "Moderate Rain",
        65: "Heavy Rain", 71: "Light Snow", 80: "Rain Showers", 95: "Thunderstorm",
    }
    return table.get(code, "Observed Sky")


# ============================================================================
# LIVE EXTERNAL AGENCY FETCHERS (CONCURRENT, ZERO HARDCODED CASES)
# ============================================================================

def geocode_india_city(query):
    q = (query or "").strip()
    if not q:
        return {"error": "Please enter a city name or click on the map to set coordinates."}
    try:
        url = (
            "https://geocoding-api.open-meteo.com/v1/search?name="
            + urllib.parse.quote(q)
            + "&count=10&language=en&format=json"
        )
        data = http_get_json(url, timeout=8)
        results = data.get("results") or []
        subcontinent_codes = {"IN", "NP", "BT", "BD", "LK", "PK", "MV"}
        filtered = []
        for r in results:
            lat, lon = float(r["latitude"]), float(r["longitude"])
            if r.get("country_code") in subcontinent_codes or in_indian_subcontinent(lat, lon):
                parts = [r.get("name", ""), r.get("admin1", ""), r.get("country", "")]
                filtered.append({
                    "name": ", ".join([p for p in parts if p]),
                    "lat": round(lat, 5),
                    "lon": round(lon, 5),
                    "country_code": r.get("country_code", ""),
                })
        filtered.sort(key=lambda x: 0 if x["country_code"] == "IN" else 1)
        return {"results": filtered}
    except Exception as exc:
        return {"error": f"Live geocoding request failed: {exc}"}


def fetch_nasa_climatology(lat, lon):
    url = (
        "https://power.larc.nasa.gov/api/temporal/climatology/point"
        "?parameters=T2M,T2M_MAX,T2M_MIN,RH2M,WS10M,ALLSKY_SFC_SW_DWN,PRECTOTCORR"
        f"&community=RE&longitude={lon}&latitude={lat}&format=JSON"
    )
    try:
        data = http_get_json(url, timeout=14)
        p = data.get("properties", {}).get("parameter", {})
        months = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]

        def valid_vals(d):
            return [float(d[m]) for m in months if m in d and float(d[m]) > -900]

        def ann_val(d):
            v = d.get("ANN")
            if v is not None and float(v) > -900:
                return float(v)
            vals = valid_vals(d)
            return sum(vals) / len(vals) if vals else None

        t_mean = ann_val(p.get("T2M", {}))
        tmax_vals = valid_vals(p.get("T2M_MAX", {}))
        tmin_vals = valid_vals(p.get("T2M_MIN", {}))
        rh_mean = ann_val(p.get("RH2M", {}))
        ws_mean = ann_val(p.get("WS10M", {}))
        ws_vals = valid_vals(p.get("WS10M", {}))
        solar_ann = ann_val(p.get("ALLSKY_SFC_SW_DWN", {}))
        precip_daily = ann_val(p.get("PRECTOTCORR", {}))
        precip_vals = valid_vals(p.get("PRECTOTCORR", {}))

        return {
            "status": "live",
            "source": "NASA POWER (Langley Research Center)",
            "annual_temp_c": round(t_mean, 1) if t_mean is not None else None,
            "peak_summer_c": round(max(tmax_vals), 1) if tmax_vals else None,
            "coldest_winter_c": round(min(tmin_vals), 1) if tmin_vals else None,
            "annual_rh_pct": round(rh_mean, 1) if rh_mean is not None else None,
            "avg_wind_10m_ms": round(ws_mean, 2) if ws_mean is not None else None,
            "peak_monthly_wind_ms": round(max(ws_vals), 2) if ws_vals else None,
            "annual_solar_kwh": round(solar_ann, 2) if solar_ann is not None else None,
            "annual_rainfall_mm": round(precip_daily * 365.25) if precip_daily is not None else None,
            "peak_monsoon_mm_day": round(max(precip_vals), 1) if precip_vals else None,
        }
    except Exception as exc:
        return {"status": "unavailable", "source": "NASA POWER", "error": str(exc)}


def fetch_live_weather_and_elevation(lat, lon):
    out = {"status": "unavailable", "source": "Open-Meteo Live Weather & Copernicus DEM"}
    try:
        wx_url = (
            f"https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
            "&current=temperature_2m,relative_humidity_2m,wind_speed_10m,wind_gusts_10m,weather_code,shortwave_radiation"
            "&wind_speed_unit=ms"
        )
        wx = http_get_json(wx_url, timeout=10)
        cur = wx.get("current", {})
        out.update({
            "status": "live",
            "live_temp_c": cur.get("temperature_2m"),
            "live_rh_pct": cur.get("relative_humidity_2m"),
            "live_wind_ms": cur.get("wind_speed_10m"),
            "live_gust_ms": cur.get("wind_gusts_10m"),
            "live_solar_wm2": cur.get("shortwave_radiation"),
            "condition": decode_wmo(cur.get("weather_code", 0)),
            "elevation_m": wx.get("elevation"),
        })
    except Exception as exc:
        out["error"] = str(exc)
    return out


def fetch_usgs_seismic(lat, lon):
    start_date = (datetime.date.today() - datetime.timedelta(days=3650)).strftime("%Y-%m-%d")
    url = (
        "https://earthquake.usgs.gov/fdsnws/event/1/query"
        f"?format=geojson&latitude={lat}&longitude={lon}"
        f"&maxradiuskm=300&minmagnitude=3.5&starttime={start_date}&orderby=magnitude&limit=100"
    )
    try:
        data = http_get_json(url, timeout=12)
        features = data.get("features") or []
        count = len(features)
        max_mag, nearest_km = 0.0, None
        top_events = []

        for f in features:
            props = f.get("properties") or {}
            coords = (f.get("geometry") or {}).get("coordinates") or []
            mag = float(props.get("mag") or 0.0)
            if mag > max_mag:
                max_mag = mag
            dist = None
            if len(coords) >= 2:
                dist = haversine_km(lat, lon, float(coords[1]), float(coords[0]))
                if nearest_km is None or dist < nearest_km:
                    nearest_km = dist
            if len(top_events) < 4:
                t_ms = props.get("time")
                dt_str = datetime.datetime.fromtimestamp(t_ms / 1000.0, tz=IST).strftime("%Y-%m-%d") if t_ms else "Unknown"
                top_events.append({"mag": round(mag, 1), "place": props.get("place", "Regional Event"), "date": dt_str, "dist_km": dist})

        if max_mag >= 6.0 or count >= 40:
            tier, is_zone = "Severe", "Zone V / High-IV Equivalent"
        elif max_mag >= 5.0 or count >= 15:
            tier, is_zone = "High", "Zone IV Equivalent"
        elif max_mag >= 4.2 or count >= 4:
            tier, is_zone = "Moderate", "Zone III Equivalent"
        else:
            tier, is_zone = "Low", "Zone II Equivalent"

        return {
            "status": "live", "source": "USGS Earthquake Hazards Program",
            "events_10yr_300km": count, "max_magnitude": round(max_mag, 1) if count > 0 else 0.0,
            "nearest_km": nearest_km, "hazard_tier": tier, "is_zone_estimate": is_zone, "top_events": top_events,
        }
    except Exception as exc:
        return {"status": "unavailable", "source": "USGS Earthquake API", "error": str(exc)}


def fetch_glofas_flood(lat, lon):
    url = (
        f"https://flood-api.open-meteo.com/v1/flood?latitude={lat}&longitude={lon}"
        "&daily=river_discharge,river_discharge_mean,river_discharge_max&past_days=30&forecast_days=30"
    )
    try:
        data = http_get_json(url, timeout=12)
        daily = data.get("daily") or {}
        dis = [float(x) for x in (daily.get("river_discharge") or []) if x is not None]
        dmean = [float(x) for x in (daily.get("river_discharge_mean") or []) if x is not None]
        dmax = [float(x) for x in (daily.get("river_discharge_max") or []) if x is not None]
        if not dis:
            return {"status": "live", "available": False, "hazard_tier": "Low", "current_m3s": 0.0, "peak_60d_m3s": 0.0, "surge_ratio": 1.0}
        curr_q = dis[min(30, len(dis) - 1)]
        peak_q = max(dmax) if dmax else max(dis)
        mean_q = (sum(dmean) / len(dmean)) if dmean else (sum(dis) / len(dis))
        return {
            "status": "live", "available": True,
            "current_m3s": round(curr_q, 2), "peak_60d_m3s": round(peak_q, 2),
            "surge_ratio": round(peak_q / max(mean_q, 0.5), 2), "hazard_tier": None,
        }
    except Exception as exc:
        return {"status": "unavailable", "error": str(exc)}


def reverse_geocode_name(lat, lon):
    try:
        url = f"https://api.bigdatacloud.net/data/reverse-geocode-client?latitude={lat}&longitude={lon}&localityLanguage=en"
        d = http_get_json(url, timeout=6)
        parts = [d.get("city") or d.get("locality") or "", d.get("principalSubdivision") or "", d.get("countryName") or ""]
        clean = ", ".join([p for p in parts if p])
        return clean if clean else f"Site ({lat}°N, {lon}°E)"
    except Exception:
        return f"Site ({lat}°N, {lon}°E)"


# ============================================================================
# ENGINEERING SYNTHESIS: SOIL + SOLAR PV + COMMERCIAL/RESIDENTIAL + HAZARDS
# ============================================================================

def synthesize_engineering_recommendation(lat, lon, loc_name, inputs, nasa, weather, seismic, flood):
    storeys = max(1, min(30, int(inputs.get("storeys", 3))))
    capacity = max(1, min(5000, int(inputs.get("capacity", 25))))
    vastu_req = inputs.get("vastu", "required")
    building_type = inputs.get("building_type", "residential")  # residential | commercial
    if building_type not in ("residential", "commercial"):
        building_type = "residential"
    soil_key = inputs.get("soil_type", "red_laterite")
    if soil_key not in SOIL_PROFILES:
        soil_key = "red_laterite"
    soil = SOIL_PROFILES[soil_key]

    ann_temp = nasa.get("annual_temp_c") if nasa.get("status") == "live" else weather.get("live_temp_c")
    peak_summer = nasa.get("peak_summer_c") if nasa.get("status") == "live" else (ann_temp + 7.0 if ann_temp is not None else 35.0)
    cold_winter = nasa.get("coldest_winter_c") if nasa.get("status") == "live" else (ann_temp - 7.0 if ann_temp is not None else 15.0)
    ann_rh = nasa.get("annual_rh_pct") if nasa.get("status") == "live" else weather.get("live_rh_pct")
    avg_wind = nasa.get("avg_wind_10m_ms") if nasa.get("status") == "live" else weather.get("live_wind_ms")
    peak_wind = max(nasa.get("peak_monthly_wind_ms") or 0.0, weather.get("live_gust_ms") or 0.0, weather.get("live_wind_ms") or 0.0)
    solar_kwh = nasa.get("annual_solar_kwh") if nasa.get("status") == "live" else 5.2
    ann_rain = nasa.get("annual_rainfall_mm") if nasa.get("status") == "live" else 900
    peak_monsoon = nasa.get("peak_monsoon_mm_day") if nasa.get("status") == "live" else 8.0
    elev_m = weather.get("elevation_m") if weather.get("elevation_m") is not None else 250.0

    # 1. Climate Zone
    if (ann_temp is not None and ann_temp < 15.0) or (cold_winter is not None and cold_winter < 3.0) or elev_m >= 1800:
        climate_zone = "Cold / Alpine Himalayan"
    elif (ann_rh is not None and ann_rh >= 63.0) and (ann_rain is not None and ann_rain >= 1100):
        climate_zone = "Warm & Humid (High-Rainfall / Coastal)"
    elif (peak_summer is not None and peak_summer >= 38.5) and (ann_rh is not None and ann_rh < 48.0):
        climate_zone = "Hot & Dry"
    elif (peak_summer is not None and peak_summer >= 36.5) and (cold_winter is not None and cold_winter <= 12.0):
        climate_zone = "Composite (Extreme Summer & Winter)"
    elif ann_rh is not None and ann_rh >= 60.0:
        climate_zone = "Warm & Humid"
    else:
        climate_zone = "Temperate / Moderate"

    # 2. Flood & Wind Tiers
    if flood.get("status") == "live":
        peak_q, surge = flood.get("peak_60d_m3s", 0.0), flood.get("surge_ratio", 1.0)
        if peak_q >= 450.0 or (peak_q >= 120.0 and surge >= 2.2) or (elev_m <= 15.0 and ann_rain >= 1600):
            flood_tier = "High"
        elif peak_q >= 80.0 or surge >= 1.7 or (elev_m <= 40.0 and peak_monsoon >= 12.0) or ann_rain >= 2000:
            flood_tier = "Moderate"
        else:
            flood_tier = "Low"
        flood["hazard_tier"] = flood_tier
    else:
        flood_tier = "Moderate" if (elev_m <= 20.0 and ann_rain >= 1500) else "Unknown"

    if peak_wind >= 12.0 or (avg_wind is not None and avg_wind >= 5.0) or elev_m <= 15.0:
        wind_tier = "High (Cyclonic / Gust-Prone)"
    elif peak_wind >= 7.5 or (avg_wind is not None and avg_wind >= 3.5):
        wind_tier = "Moderate"
    else:
        wind_tier = "Low-to-Moderate"

    seismic_tier = seismic.get("hazard_tier", "Moderate") if seismic.get("status") == "live" else "Unknown"

    # 3. Structural Frame (incorporating Commercial vs Residential)
    if seismic_tier in ("Severe", "High") and storeys >= 3:
        structure = {
            "name": "Ductile RCC Special Moment-Resisting Frame (SMRF) + Shear Core (IS 13920)",
            "reason": f"USGS catalog shows {seismic_tier} seismicity (max M{seismic.get('max_magnitude', 0)}) for a {storeys}-storey {building_type} building ({capacity} people).",
        }
    elif building_type == "commercial":
        structure = {
            "name": "Wide-Span RCC / Steel-Composite Column-Free Commercial Frame (Fe550D)",
            "reason": f"Supports open-plan commercial floor plates across {storeys} storeys for {capacity} occupants with high live-load rating (4.0 kN/m²).",
        }
    elif seismic_tier in ("Severe", "High") and storeys <= 2:
        structure = {
            "name": "Lightweight Steel-Composite Frame with Seismic Cross-Bracing (IS 800)",
            "reason": f"Low dead weight slashes seismic base shear by ~45% under {seismic_tier} seismic ground motion.",
        }
    else:
        structure = {
            "name": "RCC Framed Structure with Continuous Plinth, Lintel & Roof Bands",
            "reason": f"Monolithically tied frame engineered for {storeys}-storey residential loads and {capacity} occupants.",
        }

    # 4. Walling & Envelope Material
    if building_type == "commercial":
        wall = {
            "name": "Double-Glazed Low-E Curtain Wall (SHGC ≤ 0.25) + 200 mm Insulated AAC Spandrels",
            "u_value": 0.58,
            "weight_reduction_pct": 62,
            "temp_gain_benefit": "-5.2°C Solar Glare & Heat Cut",
            "color_hex": "#94a3b8",
            "reason": f"Commercial daylighting with double-glazed Low-E glass blocks harsh {solar_kwh} kWh/m²/day NASA solar heat while keeping office floors bright.",
        }
    elif climate_zone == "Cold / Alpine Himalayan":
        wall = {
            "name": "Double-Skin Insulated AAC + Rockwool Cavity Wall",
            "u_value": 0.38, "weight_reduction_pct": 58, "temp_gain_benefit": "+6.5°C Passive Heat Retention",
            "color_hex": "#c29b6c",
            "reason": f"Winter minimums reach {cold_winter}°C at {round(elev_m)} m; ultra-low U-value traps indoor heat.",
        }
    elif climate_zone == "Hot & Dry":
        wall = {
            "name": "200 mm Autoclaved Aerated Concrete (AAC) Blocks + Lime Thermal Plaster",
            "u_value": 0.62, "weight_reduction_pct": 60, "temp_gain_benefit": "-5.4°C Indoor Peak Drop",
            "color_hex": "#d6d3d1",
            "reason": f"Peak summer hits {peak_summer}°C with {solar_kwh} kWh/m²/day NASA solar flux; cellular AAC gives 3x better insulation than clay brick.",
        }
    elif "Warm & Humid" in climate_zone:
        wall = {
            "name": "Fly-Ash / AAC Breathable Cavity Blocks + Hydrophobic Damp-Proof Render",
            "u_value": 0.68, "weight_reduction_pct": 55, "temp_gain_benefit": "-4.2°C + Mold Prevention",
            "color_hex": "#cbd5e1",
            "reason": f"Sustained {ann_rh}% RH and {ann_rain} mm/yr rainfall require water-repellent, low-thermal-mass walls.",
        }
    else:
        wall = {
            "name": "Autoclaved Aerated Concrete (AAC) Blocks with Solar-Reflective Finish",
            "u_value": 0.64, "weight_reduction_pct": 58, "temp_gain_benefit": "-4.8°C Summer / +2.5°C Winter",
            "color_hex": "#e2e8f0",
            "reason": f"Balanced thermal insulation handles {climate_zone} swings while cutting foundation steel demand.",
        }

    # 5. Roofing System
    if climate_zone == "Cold / Alpine Himalayan":
        roof = {"name": "Steep-Pitched Insulated PUF Roof (32° Snow-Shedding) + Tilted Solar PV", "code": "pitched_insulated", "pitch_deg": 32,
                "reason": "Prevents snow load accumulation while 75 mm PUF core retains indoor warmth."}
    elif wind_tier.startswith("High") or (ann_rain is not None and ann_rain >= 1500) and building_type == "residential":
        roof = {"name": "Aerodynamic Hip-Pitched Steel Truss Roof + Hurricane-Anchored Solar PV", "code": "pitched_aero", "pitch_deg": 22,
                "reason": f"High wind ({peak_wind} m/s) and {ann_rain} mm/yr rain favor aerodynamic hip geometry with hurricane ties."}
    else:
        roof = {"name": "Over-Deck XPS Insulated RCC Slab + High-SRI Cool Roof + Elevated Solar PV", "code": "cool_flat", "pitch_deg": 0,
                "reason": f"Reflects >82% of NASA {solar_kwh} kWh/m²/day radiation and provides ideal flat mounting for rooftop solar panels."}

    # 6. Soil-Aware Foundation System (Feature #5)
    if soil_key == "black_cotton":
        foundation = {
            "name": "Under-Reamed RCC Pile Foundation with Grade Beams (IS 2911)",
            "code": "stilt_pile" if flood_tier == "High" else "under_reamed",
            "stilt_height_m": 2.1 if flood_tier == "High" else 0.9,
            "reason": f"Black Cotton clay swells and shrinks seasonally; double-bulb under-reamed piles anchored 3.5 m deep prevent foundation cracking ({soil['note']}).",
        }
    elif soil_key == "coastal_soft" or flood_tier == "High":
        foundation = {
            "name": "Deep RCC Friction/End-Bearing Piles + Elevated Flood-Clear Stilt Deck (2.2 m)",
            "code": "stilt_pile",
            "stilt_height_m": 2.2,
            "reason": f"Combines {soil['label']} (SBC ~{soil['sbc_kpa']} kN/m²) with {flood_tier} flood risk; deep piles transfer loads to firm strata while stilts protect habitable floors.",
        }
    elif soil_key == "alluvial_sandy" or seismic_tier in ("Severe", "High") or storeys >= 4:
        foundation = {
            "name": "Reinforced Concrete Raft / Mat Foundation with Tie Beams",
            "code": "raft_mat",
            "stilt_height_m": 1.1 if flood_tier == "Moderate" else 0.7,
            "reason": f"Spreads {storeys}-storey {building_type} loads uniformly over {soil['label']} (SBC ~{soil['sbc_kpa']} kN/m²), preventing differential settlement.",
        }
    elif soil_key == "hard_rock":
        foundation = {
            "name": "Economical Shallow RCC Isolated Pad Footings Anchored to Bedrock",
            "code": "isolated_footing",
            "stilt_height_m": 0.6,
            "reason": f"Hard Rock (SBC ~{soil['sbc_kpa']} kN/m²) allows compact shallow footings with up to 30% lower foundation cost.",
        }
    else:
        foundation = {
            "name": "RCC Isolated/Combined Footings with Plinth Tie-Beams",
            "code": "raised_plinth",
            "stilt_height_m": 1.0 if flood_tier == "Moderate" else 0.65,
            "reason": f"Well-suited for {soil['label']} (SBC ~{soil['sbc_kpa']} kN/m²) and {storeys} storeys with damp-proof plinth.",
        }

    # 7. Footprint & Eco-Friendly Solar PV Power Generation (Feature #6 & #7)
    area_per_person = 7.8 if building_type == "commercial" else 9.5
    total_area_m2 = max(60.0, capacity * area_per_person)
    footprint_m2 = total_area_m2 / storeys
    width_m = round(max(8.0, min(34.0, math.sqrt(footprint_m2 * 1.3))), 1)
    depth_m = round(max(7.0, min(26.0, footprint_m2 / width_m)), 1)
    roof_area_m2 = round(width_m * depth_m, 1)

    usable_ratio = 0.62 if roof["code"] == "cool_flat" else 0.48
    solar_area_m2 = round(roof_area_m2 * usable_ratio, 1)
    installed_kw = round(solar_area_m2 * 0.19, 2)  # 190 W/m2 modern mono-PERC panels
    mean_daily_kwh = round(installed_kw * (solar_kwh or 5.0) * 0.78, 1)  # PR = 0.78
    annual_kwh = int(round(mean_daily_kwh * 365))
    co2_offset_tons = round(annual_kwh * 0.00082, 2)  # India grid factor 0.82 kg/kWh

    solar_system = {
        "panel_area_m2": solar_area_m2,
        "installed_kw": installed_kw,
        "mean_daily_kwh": mean_daily_kwh,
        "annual_kwh": annual_kwh,
        "co2_offset_tons": co2_offset_tons,
        "nasa_insolation": solar_kwh or 5.0,
    }
    # 8. Vastu Plan
    if vastu_req == "required":
        vastu_plan = {
            "active": True,
            "mode": "Strict Vastu-Climate Synthesis",
            "directives": [
                "South-East (Agni): Kitchen / Commercial Pantry placed here with East-facing stove/equipment and dedicated heat-exhaust chimney.",
                "North-East (Ishan): Open glazed entrance / reception / living zone capturing cool prevailing breezes and morning daylight.",
                "South-West (Nairutya): Heavy thermal-mass wall buffering Master Bedroom (Residential) or Executive/Director Cabin (Commercial).",
                "Brahmasthan (Center): Open atrium / circulation core for vertical stack ventilation across all storeys.",
            ],
        }
    elif vastu_req == "optional":
        vastu_plan = {
            "active": True,
            "mode": "Climate-First with Vastu Alignment",
            "directives": [
                "Primary glazing oriented North/East; South-East reserved for kitchen/pantry exhaust.",
                "Staircase, lift core, and restrooms placed along West/South-West as a passive thermal buffer.",
            ],
        }
    else:
        vastu_plan = {
            "active": False,
            "mode": "Pure Bioclimatic Optimization",
            "directives": [
                "Building long axis aligned East–West to minimize direct solar heat gain.",
                "Cross-ventilation corridors aligned to prevailing wind direction.",
            ],
        }

    energy_savings_pct = 46 if building_type == "commercial" else 42
    comparison = [
        {"metric": "Wall Thermal U-Value", "recommended": f"{wall['u_value']} W/m²K", "conventional": "2.10 W/m²K (Clay Brick)", "advantage": f"{round((1 - wall['u_value']/2.10)*100)}% less heat gain"},
        {"metric": "Soil-Matched Foundation", "recommended": foundation["name"].split("(")[0].strip(), "conventional": "Generic Shallow Footing", "advantage": f"Engineered for {soil['label']}"},
        {"metric": "Rooftop Solar Generation", "recommended": f"{mean_daily_kwh} kWh/day ({installed_kw} kW)", "conventional": "0 kWh (100% Grid)", "advantage": f"{annual_kwh:,} kWh/yr (~{co2_offset_tons}t CO₂ saved)"},
        {"metric": "Seismic Wall Dead Load", "recommended": f"-{wall['weight_reduction_pct']}% Lighter", "conventional": "1,920 kg/m³ Red Brick", "advantage": "Major drop in seismic base shear"},
    ]

    return {
        "timestamp_ist": datetime.datetime.now(IST).strftime("%d %b %Y, %H:%M:%S IST"),
        "location": {"name": loc_name, "lat": round(lat, 5), "lon": round(lon, 5)},
        "inputs": {"storeys": storeys, "capacity": capacity, "vastu": vastu_req, "building_type": building_type, "soil_type": soil_key, "soil_label": soil["label"]},
        "climate_zone": climate_zone,
        "hazards": {"seismic_tier": seismic_tier, "wind_tier": wind_tier, "flood_tier": flood_tier},
        "telemetry": {"nasa": nasa, "weather": weather, "seismic": seismic, "flood": flood},
        "solar": solar_system,
        "recommendation": {
            "structure": structure, "wall": wall, "roof": roof, "foundation": foundation,
            "vastu_plan": vastu_plan, "energy_savings_pct": energy_savings_pct, "comparison": comparison,
        },
        "model_3d": {
            "storeys": storeys, "capacity": capacity, "building_type": building_type,
            "width_m": width_m, "depth_m": depth_m,
            "floor_height_m": 3.6 if building_type == "commercial" else 3.1,
            "stilt_height_m": foundation["stilt_height_m"],
            "is_stilt": foundation["code"] == "stilt_pile",
            "is_braced": seismic_tier in ("Severe", "High"),
            "roof_code": roof["code"], "roof_pitch_deg": roof["pitch_deg"],
            "wall_color": wall["color_hex"], "ground_color": soil["ground_hex"],
            "soil_label": soil["label"], "vastu_active": vastu_plan["active"],
            "solar_kwh": solar_kwh or 5.0, "solar_kw": installed_kw, "solar_daily_kwh": mean_daily_kwh,
            "peak_wind_ms": peak_wind or 4.0,
        },
    }


def run_full_assessment(payload):
    lat, lon = payload.get("lat"), payload.get("lon")
    city = (payload.get("city") or "").strip()

    if lat is None or lon is None:
        geo = geocode_india_city(city)
        if "error" in geo:
            return {"error": geo["error"]}, 400
        if not geo["results"]:
            return {"error": f"Could not find '{city}' inside the Indian subcontinent."}, 404
        first = geo["results"][0]
        lat, lon, loc_name = first["lat"], first["lon"], first["name"]
    else:
        lat, lon = float(lat), float(lon)
        if not in_indian_subcontinent(lat, lon):
            return {"error": f"Coordinates ({lat:.3f}, {lon:.3f}) are outside the Indian subcontinent (6°N–37.6°N, 68°E–98°E)."}, 400
        loc_name = city if city else None

    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        f_nasa = pool.submit(fetch_nasa_climatology, lat, lon)
        f_wx = pool.submit(fetch_live_weather_and_elevation, lat, lon)
        f_seis = pool.submit(fetch_usgs_seismic, lat, lon)
        f_flood = pool.submit(fetch_glofas_flood, lat, lon)
        f_rev = pool.submit(reverse_geocode_name, lat, lon) if not loc_name else None
        nasa, weather, seismic, flood = f_nasa.result(), f_wx.result(), f_seis.result(), f_flood.result()
        if f_rev:
            loc_name = f_rev.result()

    return synthesize_engineering_recommendation(lat, lon, loc_name, payload, nasa, weather, seismic, flood), 200
# ============================================================================
# SHARED STYLES & NAVIGATION
# ============================================================================

SHARED_CSS = """
:root {
  --bg: #070b14; --surface: #0f172a; --surface2: #1e293b; --border: #334155;
  --text: #f8fafc; --muted: #94a3b8; --accent: #38bdf8; --green: #10b981; --amber: #f59e0b; --red: #ef4444;
}
body.light {
  --bg: #f8fafc; --surface: #ffffff; --surface2: #f1f5f9; --border: #cbd5e1;
  --text: #0f172a; --muted: #475569; --accent: #0284c7; --green: #059669; --amber: #d97706; --red: #dc2626;
}
* { box-sizing: border-box; margin: 0; padding: 0; }
body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: var(--bg); color: var(--text); line-height: 1.5; }
.topbar { position: sticky; top: 0; z-index: 1000; display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 10px; padding: 12px 20px; background: var(--surface); border-bottom: 1px solid var(--border); }
.brand { font-weight: 800; font-size: 1.05rem; }
.brand span { color: var(--accent); }
.nav { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.nav a, .btn { text-decoration: none; font-size: 0.84rem; font-weight: 600; padding: 8px 12px; border-radius: 8px; cursor: pointer; background: var(--surface2); color: var(--text); border: 1px solid var(--border); }
.nav a.active, .btn-primary { background: var(--accent); color: #04131c; border-color: var(--accent); font-weight: 700; }
body.light .nav a.active, body.light .btn-primary { color: #ffffff; }
.wrap { max-width: 1200px; margin: 0 auto; padding: 18px; }
.card { background: var(--surface); border: 1px solid var(--border); border-radius: 12px; padding: 18px; margin-bottom: 16px; }
.card h2 { font-size: 0.88rem; text-transform: uppercase; letter-spacing: 0.6px; color: var(--muted); margin-bottom: 12px; display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; }
.badge { display: inline-block; padding: 3px 9px; border-radius: 999px; font-size: 0.72rem; font-weight: 700; text-transform: uppercase; border: 1px solid var(--border); }
.b-ok { color: var(--green); border-color: var(--green); }
.b-warn { color: var(--amber); border-color: var(--amber); }
.b-bad { color: var(--red); border-color: var(--red); }
.b-info { color: var(--accent); border-color: var(--accent); }
input, select { width: 100%; padding: 9px 11px; border-radius: 8px; font-size: 0.88rem; background: var(--surface2); color: var(--text); border: 1px solid var(--border); }
label { display: block; font-size: 0.79rem; font-weight: 600; color: var(--muted); margin-bottom: 4px; }
table { width: 100%; border-collapse: collapse; font-size: 0.84rem; }
th, td { text-align: left; padding: 9px 10px; border-bottom: 1px solid var(--border); }
th { color: var(--muted); font-weight: 600; }
"""


def nav_html(active_route):
    def cls(r):
        return ' class="active"' if r == active_route else ""
    return f"""
<header class="topbar">
  <div class="brand">India<span>Struct</span> AI <small style="font-weight:500;color:var(--muted);">| Eco-Structural &amp; 3D Suite</small></div>
  <nav class="nav">
    <a href="/"{cls("/")}>1. Site &amp; Soil Intake</a>
    <a href="/analysis"{cls("/analysis")}>2. Hazards, Solar &amp; Specs</a>
    <a href="/model3d"{cls("/model3d")}>3. 3D Model &amp; Floor Plans</a>
    <button class="btn" onclick="toggleTheme()">Light / Dark</button>
  </nav>
</header>
<script>
  if (localStorage.getItem("ist_theme") === "light") document.body.classList.add("light");
  function toggleTheme() {{
    document.body.classList.toggle("light");
    localStorage.setItem("ist_theme", document.body.classList.contains("light") ? "light" : "dark");
  }}
</script>
"""


# ============================================================================
# PAGE 1: SITE, SOIL & BUILDING TYPE INTAKE (/)
# ============================================================================

PAGE_HOME = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>IndiaStruct AI — Page 1: Site &amp; Soil Intake</title>
  <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" />
  <style>
    {SHARED_CSS}
    .intake-grid {{ display: grid; grid-template-columns: 1.3fr 1fr; gap: 16px; }}
    @media (max-width: 900px) {{ .intake-grid {{ grid-template-columns: 1fr; }} }}
    #map {{ width: 100%; height: 430px; border-radius: 10px; border: 1px solid var(--border); z-index: 1; }}
    .search-row {{ display: flex; gap: 8px; margin-bottom: 10px; }}
    .field {{ margin-bottom: 11px; }}
    .two-col {{ display: grid; grid-template-columns: 1fr 1fr; gap: 10px; }}
    .status-msg {{ margin-top: 10px; padding: 10px 12px; border-radius: 8px; background: var(--surface2); font-size: 0.83rem; color: var(--muted); }}
    .layer-bar {{ display: flex; gap: 6px; margin-bottom: 8px; flex-wrap: wrap; }}
    .results-drop {{ background: var(--surface2); border: 1px solid var(--border); border-radius: 8px; margin-bottom: 10px; display: none; }}
    .results-drop div {{ padding: 8px 12px; cursor: pointer; font-size: 0.84rem; border-bottom: 1px solid var(--border); }}
    .results-drop div:hover {{ background: rgba(56,189,248,0.18); }}
  </style>
</head>
<body>
{nav_html("/")}
<div class="wrap">
  <div class="intake-grid">
    <div class="card">
      <h2><span>Land Location Picker (Google Maps — All of India)</span><span class="badge b-info">Click Map to Pin</span></h2>
      <div class="search-row">
        <input id="city-search" type="text" placeholder="Search any Indian city or town (e.g., Kochi, Jaipur, Guwahati)..." />
        <button class="btn btn-primary" style="white-space:nowrap;" onclick="searchCity()">Search</button>
        <button class="btn" style="white-space:nowrap;" onclick="useLiveGPS()">My GPS</button>
      </div>
      <div id="search-results" class="results-drop"></div>
      <div class="layer-bar">
        <button class="btn" onclick="setMapLayer('road')">Road Map</button>
        <button class="btn" onclick="setMapLayer('hybrid')">Satellite Hybrid</button>
        <button class="btn" onclick="setMapLayer('terrain')">Terrain</button>
      </div>
      <div id="map"></div>
    </div>

    <div class="card">
      <h2>Building Program, Soil &amp; Vastu Inputs</h2>
      <div class="field">
        <label>Selected Place / City Name</label>
        <input id="inp-city" type="text" placeholder="Type city name or select on map" />
      </div>
      <div class="two-col field">
        <div><label>Latitude (°N)</label><input id="inp-lat" type="number" step="0.0001" placeholder="e.g. 10.7589" /></div>
        <div><label>Longitude (°E)</label><input id="inp-lon" type="number" step="0.0001" placeholder="e.g. 78.8132" /></div>
      </div>
      <div class="two-col field">
        <div>
          <label>Building Type</label>
          <select id="inp-btype">
            <option value="residential">Residential Building</option>
            <option value="commercial">Commercial / Office Building</option>
          </select>
        </div>
        <div>
          <label>Soil Type at Site</label>
          <select id="inp-soil">
            <option value="red_laterite">Red / Laterite Soil</option>
            <option value="hard_rock">Hard Rock / Dense Gravel</option>
            <option value="alluvial_sandy">Alluvial / Sandy Soil</option>
            <option value="black_cotton">Black Cotton (Expansive Clay)</option>
            <option value="coastal_soft">Coastal / Soft Marshy Soil</option>
          </select>
        </div>
      </div>
      <div class="field">
        <label>Necessity of Vastu Shastra</label>
        <select id="inp-vastu">
          <option value="required">Strictly Required (Full Vastu-Climate Synthesis)</option>
          <option value="optional">Preferred / Balanced</option>
          <option value="none">Not Required (Pure Bioclimatic)</option>
        </select>
      </div>
      <div class="two-col field">
        <div><label>Number of Storeys</label><input id="inp-storeys" type="number" min="1" max="30" value="3" /></div>
        <div><label>Max People Accommodation</label><input id="inp-capacity" type="number" min="1" max="5000" value="25" /></div>
      </div>
      <button class="btn btn-primary" style="width:100%; padding:12px; font-size:0.93rem;" id="btn-submit" onclick="runLiveAssessment()">
        Fetch Live NASA / USGS / Flood Data &amp; Generate 3D Model →
      </button>
      <div id="intake-status" class="status-msg">Ready. Drop a pin or search any Indian city — all telemetry and solar power generation will be calculated live.</div>
    </div>
  </div>
</div>

<script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
<script>
  var map, marker, layers = {{}};
  function initMap() {{
    if (typeof L === "undefined") {{
      document.getElementById("map").innerHTML = "<div style='padding:24px;color:var(--muted);'>Map tiles offline — enter any Indian city name or coordinates on the right.</div>";
      return;
    }}
    map = L.map("map", {{ center: [21.1458, 79.0882], zoom: 5, maxBounds: L.latLngBounds([5.5, 67.0], [38.0, 99.0]), minZoom: 4 }});
    layers.road = L.tileLayer("https://mt1.google.com/vt/lyrs=m&x={{x}}&y={{y}}&z={{z}}", {{ attribution: "Google Maps" }});
    layers.hybrid = L.tileLayer("https://mt1.google.com/vt/lyrs=y&x={{x}}&y={{y}}&z={{z}}", {{ attribution: "Google Satellite" }});
    layers.terrain = L.tileLayer("https://mt1.google.com/vt/lyrs=p&x={{x}}&y={{y}}&z={{z}}", {{ attribution: "Google Terrain" }});
    layers.road.addTo(map);
    map.on("click", function(e) {{ setPin(e.latlng.lat, e.latlng.lng, ""); }});
  }}
  function setMapLayer(k) {{ if (!map || !layers[k]) return; Object.keys(layers).forEach(function(x) {{ map.removeLayer(layers[x]); }}); layers[k].addTo(map); }}
  function setPin(lat, lon, label) {{
    document.getElementById("inp-lat").value = lat.toFixed(5);
    document.getElementById("inp-lon").value = lon.toFixed(5);
    if (label) document.getElementById("inp-city").value = label;
    if (map) {{
      if (marker) map.removeLayer(marker);
      marker = L.marker([lat, lon], {{ draggable: true }}).addTo(map);
      marker.on("dragend", function(ev) {{ var p = ev.target.getLatLng(); document.getElementById("inp-lat").value = p.lat.toFixed(5); document.getElementById("inp-lon").value = p.lng.toFixed(5); }});
      map.setView([lat, lon], Math.max(map.getZoom(), 9));
    }}
    document.getElementById("intake-status").textContent = "Pin locked at " + lat.toFixed(4) + "°N, " + lon.toFixed(4) + "°E.";
  }}
  function searchCity() {{
    var q = document.getElementById("city-search").value.trim();
    if (!q) return;
    var drop = document.getElementById("search-results"), status = document.getElementById("intake-status");
    status.textContent = "Geocoding '" + q + "'...";
    fetch("/api/geocode?q=" + encodeURIComponent(q)).then(function(r) {{ return r.json(); }}).then(function(data) {{
      if (data.error || !(data.results || []).length) {{ drop.style.display = "none"; status.textContent = data.error || "Not found in India."; return; }}
      drop.innerHTML = "";
      data.results.slice(0, 5).forEach(function(item) {{
        var div = document.createElement("div");
        div.textContent = item.name + " (" + item.lat + "°N, " + item.lon + "°E)";
        div.onclick = function() {{ drop.style.display = "none"; setPin(item.lat, item.lon, item.name); }};
        drop.appendChild(div);
      }});
      drop.style.display = "block";
      setPin(data.results[0].lat, data.results[0].lon, data.results[0].name);
    }});
  }}
  function useLiveGPS() {{
    if (!navigator.geolocation) return;
    navigator.geolocation.getCurrentPosition(function(pos) {{ setPin(pos.coords.latitude, pos.coords.longitude, ""); }}, function(err) {{ document.getElementById("intake-status").textContent = "GPS error: " + err.message; }}, {{ timeout: 8000 }});
  }}
  function runLiveAssessment() {{
    var latVal = document.getElementById("inp-lat").value, lonVal = document.getElementById("inp-lon").value;
    var cityVal = document.getElementById("inp-city").value.trim() || document.getElementById("city-search").value.trim();
    if ((!latVal || !lonVal) && !cityVal) {{ document.getElementById("intake-status").textContent = "Select a point on the map or type a city name first."; return; }}
    var btn = document.getElementById("btn-submit");
    btn.disabled = true; btn.textContent = "Fetching NASA, USGS, Flood & Solar Data...";
    fetch("/api/assess", {{
      method: "POST", headers: {{ "Content-Type": "application/json" }},
      body: JSON.stringify({{
        city: cityVal, lat: latVal ? parseFloat(latVal) : null, lon: lonVal ? parseFloat(lonVal) : null,
        building_type: document.getElementById("inp-btype").value,
        soil_type: document.getElementById("inp-soil").value,
        vastu: document.getElementById("inp-vastu").value,
        storeys: parseInt(document.getElementById("inp-storeys").value, 10) || 1,
        capacity: parseInt(document.getElementById("inp-capacity").value, 10) || 10
      }})
    }}).then(function(r) {{ return r.json().then(function(j) {{ return {{ ok: r.ok, body: j }}; }}); }}).then(function(res) {{
      btn.disabled = false; btn.textContent = "Fetch Live NASA / USGS / Flood Data & Generate 3D Model →";
      if (!res.ok) {{ document.getElementById("intake-status").textContent = "Error: " + (res.body.error || "Failed"); return; }}
      sessionStorage.setItem("indiastruct_report", JSON.stringify(res.body));
      window.location.href = "/analysis";
    }});
  }}
  initMap();
</script>
</body>
</html>
"""


# ============================================================================
# PAGE 2: LIVE HAZARDS, SOLAR PV GENERATION & MATERIAL SPEC (/analysis)
# ============================================================================

PAGE_ANALYSIS = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>IndiaStruct AI — Page 2: Hazards, Solar &amp; Material Specs</title>
  <style>
    {SHARED_CSS}
    .kpi-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(215px, 1fr)); gap: 12px; margin-bottom: 16px; }}
    .kpi {{ background: var(--surface2); border: 1px solid var(--border); border-radius: 10px; padding: 14px; }}
    .kpi-label {{ font-size: 0.73rem; text-transform: uppercase; color: var(--muted); font-weight: 700; }}
    .kpi-val {{ font-size: 1.38rem; font-weight: 800; margin: 4px 0; }}
    .kpi-sub {{ font-size: 0.79rem; color: var(--muted); }}
    .spec-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(250px, 1fr)); gap: 12px; }}
    .spec-box {{ background: var(--surface2); border: 1px solid var(--border); border-left: 4px solid var(--accent); border-radius: 10px; padding: 14px; }}
    .spec-box h3 {{ font-size: 0.76rem; text-transform: uppercase; color: var(--accent); margin-bottom: 4px; }}
    .spec-title {{ font-size: 0.94rem; font-weight: 700; margin-bottom: 6px; }}
    .spec-reason {{ font-size: 0.82rem; color: var(--muted); }}
    .cta-banner {{ display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; padding: 16px 20px; border-radius: 12px; background: linear-gradient(135deg, rgba(56,189,248,0.16), rgba(16,185,129,0.14)); border: 1px solid var(--accent); margin-bottom: 16px; }}
    .solar-banner {{ background: linear-gradient(135deg, rgba(16,185,129,0.14), rgba(245,158,11,0.12)); border: 1px solid var(--green); border-radius: 10px; padding: 14px 16px; margin-bottom: 16px; }}
  </style>
</head>
<body>
{nav_html("/analysis")}
<div class="wrap" id="analysis-root"></div>
<script>
  var raw = sessionStorage.getItem("indiastruct_report"), root = document.getElementById("analysis-root");
  if (!raw) {{
    root.innerHTML = "<div class='card'><h2>No Active Assessment</h2><a class='btn btn-primary' href='/'>← Go to Site Intake</a></div>";
  }} else {{
    var d = JSON.parse(raw), t = d.telemetry, r = d.recommendation, sol = d.solar;
    var compRows = r.comparison.map(function(row) {{
      return "<tr><td><strong>" + row.metric + "</strong></td><td style='color:var(--green);font-weight:700;'>" + row.recommended + "</td><td>" + row.conventional + "</td><td>" + row.advantage + "</td></tr>";
    }}).join("");

    root.innerHTML =
      "<div class='cta-banner'>" +
        "<div>" +
          "<div style='font-size:0.78rem;text-transform:uppercase;color:var(--accent);font-weight:700;'>" + d.inputs.building_type.toUpperCase() + " • " + d.inputs.soil_label + " • " + d.timestamp_ist + "</div>" +
          "<div style='font-size:1.25rem;font-weight:800;'>" + d.location.name + " (" + d.location.lat + "°N, " + d.location.lon + "°E)</div>" +
          "<div style='font-size:0.85rem;color:var(--muted);'>Climate: <strong>" + d.climate_zone + "</strong> | Program: <strong>" + d.inputs.storeys + " Storeys, " + d.inputs.capacity + " Occupants</strong></div>" +
        "</div>" +
        "<a class='btn btn-primary' href='/model3d' style='padding:12px 18px;'>Launch 3D Model &amp; Floor Plans →</a>" +
      "</div>" +

      "<div class='solar-banner'>" +
        "<div style='font-size:0.76rem;text-transform:uppercase;color:var(--green);font-weight:800;'>Eco-Friendly Rooftop Solar PV Estimate (Live NASA Insolation: " + sol.nasa_insolation + " kWh/m²/day)</div>" +
        "<div style='font-size:1.1rem;font-weight:700;margin-top:4px;'>Mean Power Generation: <span style='color:var(--green);'>" + sol.mean_daily_kwh + " kWh/day</span> (" + sol.annual_kwh.toLocaleString() + " kWh/year) • Installed Capacity: " + sol.installed_kw + " kW (" + sol.panel_area_m2 + " m² panels) • CO₂ Offset: " + sol.co2_offset_tons + " tonnes/yr</div>" +
      "</div>" +

      "<div class='card'><h2>1. Live Multi-Agency Telemetry</h2><div class='kpi-grid'>" +
        "<div class='kpi'><div class='kpi-label'>NASA Climate</div><div class='kpi-val'>" + (t.nasa.annual_temp_c ?? "N/A") + "°C Avg</div><div class='kpi-sub'>Summer: " + (t.nasa.peak_summer_c ?? "-") + "°C | Rain: " + (t.nasa.annual_rainfall_mm ?? "-") + " mm/yr</div></div>" +
        "<div class='kpi'><div class='kpi-label'>Wind Regime</div><div class='kpi-val'>" + (t.nasa.avg_wind_10m_ms ?? t.weather.live_wind_ms ?? "-") + " m/s</div><div class='kpi-sub'>" + d.hazards.wind_tier + "</div></div>" +
        "<div class='kpi'><div class='kpi-label'>USGS Seismic (10yr)</div><div class='kpi-val'>" + d.hazards.seismic_tier + " (M" + (t.seismic.max_magnitude ?? 0) + ")</div><div class='kpi-sub'>" + (t.seismic.events_10yr_300km ?? 0) + " events within 300 km</div></div>" +
        "<div class='kpi'><div class='kpi-label'>GloFAS Flood &amp; Soil</div><div class='kpi-val'>" + d.hazards.flood_tier + " Risk</div><div class='kpi-sub'>Peak Q: " + (t.flood.peak_60d_m3s ?? 0) + " m³/s | Soil: " + d.inputs.soil_label + "</div></div>" +
      "</div></div>" +

      "<div class='card'><h2>2. Engineered Material &amp; Foundation Specification</h2><div class='spec-grid'>" +
        "<div class='spec-box'><h3>Walling &amp; Envelope</h3><div class='spec-title'>" + r.wall.name + "</div><div class='spec-reason'>" + r.wall.reason + "</div></div>" +
        "<div class='spec-box'><h3>Structural Frame</h3><div class='spec-title'>" + r.structure.name + "</div><div class='spec-reason'>" + r.structure.reason + "</div></div>" +
        "<div class='spec-box'><h3>Roof + Solar PV</h3><div class='spec-title'>" + r.roof.name + "</div><div class='spec-reason'>" + r.roof.reason + "</div></div>" +
        "<div class='spec-box'><h3>Soil-Matched Foundation</h3><div class='spec-title'>" + r.foundation.name + "</div><div class='spec-reason'>" + r.foundation.reason + "</div></div>" +
      "</div></div>" +

      "<div class='card'><h2>3. Advantages vs. Conventional Build</h2><div style='overflow-x:auto;'><table><thead><tr><th>Metric</th><th>Recommended</th><th>Conventional</th><th>Advantage</th></tr></thead><tbody>" + compRows + "</tbody></table></div></div>";
  }}
</script>
</body>
</html>
"""


# ============================================================================
# PAGE 3: 3D STUDIO (PINCH ZOOM, SOLID GROUND, SOLAR PANELS, FLOOR PLANS, INSIDE VIEW)
# ============================================================================

PAGE_MODEL3D = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>IndiaStruct AI — Page 3: 3D Model, Inside View &amp; Floor Plans</title>
  <style>
    __SHARED_CSS__
    .studio-grid { display: grid; grid-template-columns: 1.75fr 1fr; gap: 16px; }
    @media (max-width: 960px) { .studio-grid { grid-template-columns: 1fr; } }
    #viewport { width: 100%; height: 500px; border-radius: 12px; border: 1px solid var(--border); background: #060b16; position: relative; overflow: hidden; touch-action: none; }
    #c3d { width: 100%; height: 100%; display: block; }
    .mode-bar { display: flex; flex-wrap: wrap; gap: 7px; margin-bottom: 10px; }
    .mode-btn.active-mode { background: var(--green); color: #052e16; border-color: var(--green); font-weight: 700; }
    .sub-bar { display: none; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; padding: 8px 10px; border-radius: 8px; background: var(--surface2); border: 1px solid var(--border); align-items: center; }
    .adv-callout { background: var(--surface2); border-left: 4px solid var(--green); border-radius: 8px; padding: 13px; margin-bottom: 12px; font-size: 0.85rem; }
    .zoom-controls { position: absolute; bottom: 12px; right: 12px; z-index: 10; display: flex; gap: 6px; }
    .hud-tag { position: absolute; top: 12px; left: 12px; z-index: 10; background: rgba(15, 23, 42, 0.88); color: #f8fafc; padding: 6px 12px; border-radius: 8px; font-size: 0.76rem; border: 1px solid rgba(56, 189, 248, 0.5); }
  </style>
</head>
<body>
__NAV__
<div class="wrap" id="studio-root"></div>

<script>
  var raw = sessionStorage.getItem("indiastruct_report"), root = document.getElementById("studio-root");
  if (!raw) {
    root.innerHTML = "<div class='card'><h2>No 3D Model Generated Yet</h2><a class='btn btn-primary' href='/'>← Go to Site Intake</a></div>";
  } else {
    var d = JSON.parse(raw), m = d.model_3d, rec = d.recommendation, sol = d.solar;
    var isComm = (m.building_type === "commercial");

    // Build Floor Selector Options
    var floorBtns = "";
    for (var fl = 1; fl <= m.storeys; fl++) {
      var flLabel = (fl === 1) ? "Floor 1 (Ground)" : ("Floor " + fl);
      floorBtns += "<button class='btn fp-btn" + (fl === 1 ? " active-mode" : "") + "' id='fp-" + fl + "' style='padding:5px 10px;font-size:0.78rem;' onclick='selectFloor(" + fl + ")'>" + flLabel + "</button>";
    }

    root.innerHTML =
      "<div class='card' style='margin-bottom:12px;'>" +
        "<h2><span>3D Eco-Structural Studio — " + d.location.name + " (" + m.building_type.toUpperCase() + ")</span>" +
        "<span class='badge b-ok'>" + m.storeys + " Storeys • " + m.soil_label + " • " + sol.mean_daily_kwh + " kWh/d Solar</span></h2>" +
        "<div class='mode-bar'>" +
          "<button class='btn mode-btn active-mode' id='m-overview' onclick=\"setMode('overview')\">3D Exterior + Solar</button>" +
          "<button class='btn mode-btn' id='m-floorplan' onclick=\"setMode('floorplan')\">Floor Plans (Each Floor)</button>" +
          "<button class='btn mode-btn' id='m-interior' onclick=\"setMode('interior')\">Inside View (Vastu " + (isComm ? "Pantry" : "Kitchen") + ")</button>" +
          "<button class='btn mode-btn' id='m-thermal' onclick=\"setMode('thermal')\">Thermal &amp; Solar</button>" +
          "<button class='btn mode-btn' id='m-seismic' onclick=\"setMode('seismic')\">Seismic Test</button>" +
          "<button class='btn mode-btn' id='m-wind' onclick=\"setMode('wind')\">Wind Deflection</button>" +
          "<button class='btn mode-btn' id='m-flood' onclick=\"setMode('flood')\">Flood Clearance</button>" +
        "</div>" +
        "<div class='sub-bar' id='floor-bar'><span style='font-size:0.78rem;color:var(--muted);font-weight:700;'>SELECT FLOOR PLAN:</span>" + floorBtns + "</div>" +
        "<div class='sub-bar' id='interior-bar'>" +
          "<span style='font-size:0.78rem;color:var(--muted);font-weight:700;'>INSIDE CAMERA:</span>" +
          "<button class='btn' style='padding:5px 10px;font-size:0.78rem;' onclick=\"focusRoom('kitchen')\">SE " + (isComm ? "Pantry" : "Kitchen") + " (Agni)</button>" +
          "<button class='btn' style='padding:5px 10px;font-size:0.78rem;' onclick=\"focusRoom('living')\">NE " + (isComm ? "Reception" : "Living") + " (Ishan)</button>" +
          "<button class='btn' style='padding:5px 10px;font-size:0.78rem;' onclick=\"focusRoom('bedroom')\">SW " + (isComm ? "Exec Cabin" : "Master Bed") + "</button>" +
          "<button class='btn' style='padding:5px 10px;font-size:0.78rem;' onclick=\"focusRoom('dining')\">NW " + (isComm ? "Conference" : "Dining") + "</button>" +
        "</div>" +
      "</div>" +

      "<div class='studio-grid'>" +
        "<div id='viewport'>" +
          "<canvas id='c3d'></canvas>" +
          "<div class='hud-tag' id='hud-tag'>Drag to Rotate • Pinch or Scroll to Zoom</div>" +
          "<div class='zoom-controls'>" +
            "<button class='btn' onclick='zoomCam(-5)'>+</button>" +
            "<button class='btn' onclick='zoomCam(5)'>−</button>" +
            "<button class='btn' onclick='resetCam()'>Reset</button>" +
          "</div>" +
        "</div>" +
        "<div class='card' style='margin-bottom:0;'>" +
          "<h2>Active Model &amp; Solar Summary</h2>" +
          "<div class='adv-callout' id='adv-callout'></div>" +
          "<div style='font-size:0.83rem;color:var(--muted);'>" +
            "<p style='margin-bottom:7px;'><strong>Building Type:</strong> " + m.building_type.toUpperCase() + " (" + m.width_m + "m × " + m.depth_m + "m)</p>" +
            "<p style='margin-bottom:7px;'><strong>Soil &amp; Foundation:</strong> " + m.soil_label + " → " + rec.foundation.name + "</p>" +
            "<p style='margin-bottom:7px;'><strong>Solar PV Array:</strong> " + sol.installed_kw + " kW → <strong>" + sol.mean_daily_kwh + " kWh/day</strong> (" + sol.annual_kwh.toLocaleString() + " kWh/yr)</p>" +
            "<p style='margin-bottom:7px;'><strong>Wall System:</strong> " + rec.wall.name + "</p>" +
            "<p><strong>Roof System:</strong> " + rec.roof.name + "</p>" +
          "</div>" +
        "</div>" +
      "</div>";

    var currentMode = "overview", activeFloor = 1;
    var W = m.width_m, D = m.depth_m, fH = m.floor_height_m, plinthH = m.stilt_height_m;
    var totalWallH = m.storeys * fH, roofY = plinthH + totalWallH, lookY = plinthH + totalWallH * 0.45;

    var camTheta = 0.68, camPitch = 0.42;
    var defaultDist = Math.max(28, Math.max(W, D) * 1.95 + totalWallH * 1.15);
    var camDist = defaultDist;

    // Interior First-Person State
    var roomW = Math.max(9.0, Math.min(14.0, W)), roomD = Math.max(8.0, Math.min(12.0, D)), roomH = isComm ? 3.5 : 3.2;
    var inCam = { x: -roomW * 0.14, y: 1.65, z: -roomD * 0.14 }, inYaw = Math.PI * 0.25, inPitch = -0.14, inFovScale = 0.88;
    var fpZoom = 1.0;

    window.selectFloor = function(fl) {
      activeFloor = fl;
      var btns = document.querySelectorAll(".fp-btn");
      for (var i = 0; i < btns.length; i++) btns[i].classList.remove("active-mode");
      var b = document.getElementById("fp-" + fl);
      if (b) b.classList.add("active-mode");
      updateCallout("floorplan");
    };

    window.focusRoom = function(zone) {
      if (zone === "kitchen") { inCam = { x: -roomW*0.14, y: 1.65, z: -roomD*0.14 }; inYaw = Math.PI*0.25; inPitch = -0.14; }
      else if (zone === "living") { inCam = { x: -roomW*0.14, y: 1.65, z: roomD*0.14 }; inYaw = Math.PI*0.75; inPitch = -0.08; }
      else if (zone === "bedroom") { inCam = { x: roomW*0.14, y: 1.65, z: -roomD*0.14 }; inYaw = -Math.PI*0.25; inPitch = -0.12; }
      else if (zone === "dining") { inCam = { x: roomW*0.14, y: 1.65, z: roomD*0.14 }; inYaw = -Math.PI*0.75; inPitch = -0.10; }
    };

    function updateCallout(mode) {
      var box = document.getElementById("adv-callout");
      if (mode === "floorplan") {
        box.innerHTML = "<strong>Floor " + activeFloor + " Blueprint (" + m.building_type.toUpperCase() + "):</strong> Each floor is structurally separated by a reinforced concrete slab and perimeter wall. " +
          (activeFloor === 1 ? "Ground floor features Vastu-compliant South-East " + (isComm ? "Pantry" : "Kitchen") + " and North-East " + (isComm ? "Reception Lobby." : "Living Hall.") : "Upper floor " + activeFloor + " provides " + (isComm ? "open office workstations, cabins, and stairwell/lift core." : "private bedrooms, cross-ventilated balconies, and stairwell core."));
      } else if (mode === "interior") {
        box.innerHTML = "<strong>Inside View — Vastu South-East " + (isComm ? "Pantry" : "Kitchen") + " (Agni):</strong> Counter placed in the SE corner with East-facing stove under an exhaust hood and water sink separated toward the NE end.";
      } else if (mode === "thermal") {
        box.innerHTML = "<strong>Solar PV &amp; Thermal Shield:</strong> Rooftop " + sol.installed_kw + " kW solar array generates <strong>" + sol.mean_daily_kwh + " kWh/day</strong> from live NASA " + m.solar_kwh + " kWh/m²/d insolation while shielding the top slab.";
      } else if (mode === "seismic") {
        box.innerHTML = "<strong>Seismic Test (" + d.hazards.seismic_tier + "):</strong> Solid " + m.soil_label + " base with " + rec.foundation.name + " and floor-by-floor tie slabs resists lateral shear.";
      } else if (mode === "wind") {
        box.innerHTML = "<strong>Wind Deflection (" + d.hazards.wind_tier + "):</strong> Aerodynamic roof profile deflects gusts (" + m.peak_wind_ms + " m/s) smoothly over the solar array.";
      } else if (mode === "flood") {
        box.innerHTML = "<strong>Flood Clearance (" + d.hazards.flood_tier + "):</strong> Raised " + plinthH + " m plinth/stilt above solid " + m.soil_label + " ground keeps Floor 1 dry.";
      } else {
        box.innerHTML = "<strong>3D " + m.building_type.toUpperCase() + " Model:</strong> Grounded on solid <strong>" + m.soil_label + "</strong> earth, with " + m.storeys + " wall-separated storeys and a <strong>" + sol.installed_kw + " kW rooftop solar array</strong> (" + sol.mean_daily_kwh + " kWh/day).";
      }
    }

    window.setMode = function(mode) {
      currentMode = mode;
      var btns = document.querySelectorAll(".mode-btn");
      for (var i = 0; i < btns.length; i++) btns[i].classList.remove("active-mode");
      var btn = document.getElementById("m-" + mode);
      if (btn) btn.classList.add("active-mode");
      document.getElementById("floor-bar").style.display = (mode === "floorplan") ? "flex" : "none";
      document.getElementById("interior-bar").style.display = (mode === "interior") ? "flex" : "none";
      var hud = document.getElementById("hud-tag");
      if (mode === "floorplan") hud.textContent = "FLOOR " + activeFloor + " BLUEPRINT • Pinch or +/- to Zoom";
      else if (mode === "interior") { hud.textContent = "INSIDE VIEW • Drag to Look 360° • Pinch to Zoom"; focusRoom("kitchen"); }
      else hud.textContent = "Drag to Rotate • Pinch or Scroll to Zoom";
      updateCallout(mode);
    };
    window.zoomCam = function(delta) {
      if (currentMode === "interior") inFovScale = Math.max(0.55, Math.min(1.5, inFovScale - delta * 0.025));
      else if (currentMode === "floorplan") fpZoom = Math.max(0.65, Math.min(2.2, fpZoom - delta * 0.04));
      else camDist = Math.max(12, Math.min(120, camDist + delta));
    };
    window.resetCam = function() {
      if (currentMode === "interior") { inFovScale = 0.88; focusRoom("kitchen"); }
      else if (currentMode === "floorplan") fpZoom = 1.0;
      else { camTheta = 0.68; camPitch = 0.42; camDist = defaultDist; }
    };
    updateCallout("overview");

    // --- CANVAS SETUP ---
    var vp = document.getElementById("viewport"), canvas = document.getElementById("c3d"), ctx = canvas.getContext("2d");
    var cw = 640, ch = 500;
    function resizeCanvas() {
      var dpr = Math.min(window.devicePixelRatio || 1, 2);
      cw = vp.clientWidth || 640; ch = vp.clientHeight || 500;
      canvas.width = Math.round(cw * dpr); canvas.height = Math.round(ch * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    resizeCanvas(); setTimeout(resizeCanvas, 120); window.addEventListener("resize", resizeCanvas);

    function hexToRgb(hex) {
      var h = (hex || "#cbd5e1").replace("#", "");
      if (h.length === 3) h = h[0]+h[0]+h[1]+h[1]+h[2]+h[2];
      var num = parseInt(h, 16);
      return [(num >> 16) & 255, (num >> 8) & 255, num & 255];
    }
    function shadeColor(rgb, factor, alpha) {
      return "rgba(" + Math.min(255, Math.max(0, Math.round(rgb[0]*factor))) + "," + Math.min(255, Math.max(0, Math.round(rgb[1]*factor))) + "," + Math.min(255, Math.max(0, Math.round(rgb[2]*factor))) + "," + (alpha === undefined ? 1 : alpha) + ")";
    }
    function drawPoly(pts, fill, stroke, lineW) {
      if (!pts || pts.length < 3) return;
      ctx.beginPath(); ctx.moveTo(pts[0].sx, pts[0].sy);
      for (var i = 1; i < pts.length; i++) ctx.lineTo(pts[i].sx, pts[i].sy);
      ctx.closePath();
      if (fill) { ctx.fillStyle = fill; ctx.fill(); }
      if (stroke) { ctx.strokeStyle = stroke; ctx.lineWidth = lineW || 1; ctx.stroke(); }
    }

    // --- 2D ARCHITECTURAL FLOOR PLAN RENDERER (FEATURE #2) ---
    function renderFloorPlan() {
      ctx.fillStyle = "#081224";
      ctx.fillRect(0, 0, cw, ch);

      var pad = 65;
      var scale = Math.min((cw - pad * 2) / W, (ch - pad * 2) / D) * fpZoom;
      var bw = W * scale, bd = D * scale;
      var ox = (cw - bw) / 2, oy = (ch - bd) / 2 + 10;

      // Blueprint Grid
      ctx.strokeStyle = "rgba(56,189,248,0.08)"; ctx.lineWidth = 1;
      for (var gx = 0; gx < cw; gx += 24) { ctx.beginPath(); ctx.moveTo(gx, 0); ctx.lineTo(gx, ch); ctx.stroke(); }
      for (var gy = 0; gy < ch; gy += 24) { ctx.beginPath(); ctx.moveTo(0, gy); ctx.lineTo(cw, gy); ctx.stroke(); }

      // Outer Structural Wall
      ctx.fillStyle = "#0f172a"; ctx.fillRect(ox, oy, bw, bd);
      ctx.strokeStyle = "#38bdf8"; ctx.lineWidth = 5; ctx.strokeRect(ox, oy, bw, bd);

      // Room Partitions based on Floor Number & Commercial vs Residential
      var rooms = [];
      if (isComm) {
        if (activeFloor === 1) {
          rooms = [
            { x: 0, y: 0, w: 0.45, h: 0.45, name: "NW CONFERENCE", sub: "Acoustic Glass", col: "rgba(148,163,184,0.16)" },
            { x: 0.45, y: 0, w: 0.55, h: 0.45, name: "NE RECEPTION LOBBY", sub: "Vastu Entrance & Daylight", col: "rgba(16,185,129,0.20)" },
            { x: 0, y: 0.45, w: 0.45, h: 0.55, name: "SW EXEC CABIN & CORE", sub: "Stairs + Lift + Heavy Wall", col: "rgba(245,158,11,0.18)" },
            { x: 0.45, y: 0.45, w: 0.55, h: 0.55, name: "SE PANTRY & SERVER", sub: "Agni Exhaust Zone", col: "rgba(249,115,22,0.22)" }
          ];
        } else {
          rooms = [
            { x: 0, y: 0, w: 0.65, h: 0.55, name: "OPEN WORKSTATIONS (FL " + activeFloor + ")", sub: "Cross-Ventilated Bay", col: "rgba(56,189,248,0.16)" },
            { x: 0.65, y: 0, w: 0.35, h: 0.55, name: "MEETING ROOMS", sub: "East Daylight", col: "rgba(16,185,129,0.18)" },
            { x: 0, y: 0.55, w: 0.40, h: 0.45, name: "STAIR & LIFT CORE", sub: "SW Thermal Buffer", col: "rgba(245,158,11,0.20)" },
            { x: 0.40, y: 0.55, w: 0.60, h: 0.45, name: "EXECUTIVE CABINS", sub: "Low-E Glazing", col: "rgba(148,163,184,0.16)" }
          ];
        }
      } else {
        if (activeFloor === 1) {
          rooms = [
            { x: 0, y: 0, w: 0.45, h: 0.45, name: "NW DINING & STAIRS", sub: "Vayavya Zone", col: "rgba(148,163,184,0.16)" },
            { x: 0.45, y: 0, w: 0.55, h: 0.45, name: "NE LIVING HALL", sub: "Ishan Cool Breeze", col: "rgba(16,185,129,0.20)" },
            { x: 0, y: 0.45, w: 0.48, h: 0.55, name: "SW MASTER BEDROOM", sub: "Nairutya Thermal Buffer", col: "rgba(245,158,11,0.18)" },
            { x: 0.48, y: 0.45, w: 0.52, h: 0.55, name: "SE VASTU KITCHEN", sub: "Agni • East-Facing Stove", col: "rgba(249,115,22,0.24)" }
          ];
        } else {
          rooms = [
            { x: 0, y: 0, w: 0.45, h: 0.45, name: "NW GUEST BEDROOM", sub: "Floor " + activeFloor, col: "rgba(148,163,184,0.16)" },
            { x: 0.45, y: 0, w: 0.55, h: 0.45, name: "NE STUDY / BALCONY", sub: "Morning Sun & Breeze", col: "rgba(16,185,129,0.20)" },
            { x: 0, y: 0.45, w: 0.50, h: 0.55, name: "SW BEDROOM " + activeFloor, sub: "Shaded Thermal Wall", col: "rgba(245,158,11,0.18)" },
            { x: 0.50, y: 0.45, w: 0.50, h: 0.55, name: "SE UTILITY / TERRACE", sub: "Stair Landing & Bath", col: "rgba(56,189,248,0.16)" }
          ];
        }
      }

      for (var i = 0; i < rooms.length; i++) {
        var rm = rooms[i];
        var rx = ox + rm.x * bw, ry = oy + rm.y * bd, rw = rm.w * bw, rh = rm.h * bd;
        ctx.fillStyle = rm.col; ctx.fillRect(rx, ry, rw, rh);
        ctx.strokeStyle = "#64748b"; ctx.lineWidth = 2; ctx.strokeRect(rx, ry, rw, rh);
        ctx.fillStyle = "#f8fafc"; ctx.font = "bold 11px sans-serif";
        ctx.fillText(rm.name, rx + 10, ry + rh * 0.48);
        ctx.fillStyle = "#94a3b8"; ctx.font = "10px sans-serif";
        ctx.fillText(rm.sub, rx + 10, ry + rh * 0.48 + 15);
      }

      // Dimension & Compass Labels
      ctx.fillStyle = "#38bdf8"; ctx.font = "bold 12px sans-serif";
      ctx.fillText("NORTH (N) — " + W + " m", ox + bw / 2 - 52, oy - 12);
      ctx.fillText("SOUTH (S)", ox + bw / 2 - 28, oy + bd + 20);
      ctx.fillText("E", ox + bw + 12, oy + bd / 2 + 4);
      ctx.fillText("W", ox - 20, oy + bd / 2 + 4);
    }

    // --- INTERIOR 3D RENDERER (VASTU KITCHEN / PANTRY) ---
    function toInteriorCam(p) {
      var dx = p[0] - inCam.x, dy = p[1] - inCam.y, dz = p[2] - inCam.z;
      var cosY = Math.cos(inYaw), sinY = Math.sin(inYaw);
      var rx = dx * (-cosY) + dz * sinY, tz = dx * sinY + dz * cosY;
      var cosP = Math.cos(inPitch), sinP = Math.sin(inPitch);
      return { x: rx, y: dy * cosP - tz * sinP, z: dy * sinP + tz * cosP };
    }
    function clipNear(camPts, nearZ) {
      var out = [];
      for (var i = 0; i < camPts.length; i++) {
        var a = camPts[i], b = camPts[(i + 1) % camPts.length], aIn = a.z >= nearZ, bIn = b.z >= nearZ;
        if (aIn) out.push(a);
        if (aIn !== bIn) { var t = (nearZ - a.z) / (b.z - a.z); out.push({ x: a.x + t*(b.x-a.x), y: a.y + t*(b.y-a.y), z: nearZ }); }
      }
      return out;
    }
    function projectInteriorPoly(worldPts) {
      var clipped = clipNear(worldPts.map(toInteriorCam), 0.28);
      if (clipped.length < 3) return null;
      var fov = Math.min(cw, ch) * inFovScale, sumZ = 0, pts = [];
      for (var i = 0; i < clipped.length; i++) { sumZ += clipped[i].z; pts.push({ sx: cw*0.5 + (clipped[i].x/clipped[i].z)*fov, sy: ch*0.5 - (clipped[i].y/clipped[i].z)*fov }); }
      return { pts: pts, avgZ: sumZ / clipped.length };
    }
    function projectInteriorPoint(p) {
      var c = toInteriorCam(p); if (c.z < 0.35) return null;
      var fov = Math.min(cw, ch) * inFovScale;
      return { sx: cw*0.5 + (c.x/c.z)*fov, sy: ch*0.5 - (c.y/c.z)*fov };
    }
    function pushInteriorBox(list, cx, cy, cz, bw, bh, bd, rgb, strokeCol) {
      var x0 = cx-bw/2, x1 = cx+bw/2, y0 = cy-bh/2, y1 = cy+bh/2, z0 = cz-bd/2, z1 = cz+bd/2;
      var quads = [
        { p: [[x0,y0,z1],[x1,y0,z1],[x1,y1,z1],[x0,y1,z1]], sh: 0.92 },
        { p: [[x1,y0,z0],[x0,y0,z0],[x0,y1,z0],[x1,y1,z0]], sh: 0.78 },
        { p: [[x1,y0,z1],[x1,y0,z0],[x1,y1,z0],[x1,y1,z1]], sh: 0.85 },
        { p: [[x0,y0,z0],[x0,y0,z1],[x0,y1,z1],[x0,y1,z0]], sh: 0.72 },
        { p: [[x0,y1,z1],[x1,y1,z1],[x1,y1,z0],[x0,y1,z0]], sh: 1.05 }
      ];
      for (var i = 0; i < quads.length; i++) {
        var pr = projectInteriorPoly(quads[i].p);
        if (pr) list.push({ avgZ: pr.avgZ, pts: pr.pts, fill: shadeColor(rgb, quads[i].sh, 1), stroke: strokeCol || "rgba(15,23,42,0.55)" });
      }
    }

    function renderInterior(tClock) {
      var hw = roomW * 0.5, hd = roomD * 0.5;
      ctx.fillStyle = "#0b1120"; ctx.fillRect(0, 0, cw, ch);
      var shell = [
        { p: [[-hw,0,-hd],[hw,0,-hd],[hw,0,hd],[-hw,0,hd]], fill: "#1e293b", stroke: "#334155" },
        { p: [[-hw,roomH,-hd],[hw,roomH,-hd],[hw,roomH,hd],[-hw,roomH,hd]], fill: "#111827", stroke: "#1f2937" },
        { p: [[hw,0,-hd],[hw,0,hd],[hw,roomH,hd],[hw,roomH,-hd]], fill: "#334155", stroke: "#475569" },
        { p: [[-hw,0,hd],[hw,0,hd],[hw,roomH,hd],[-hw,roomH,hd]], fill: "#283548", stroke: "#475569" },
        { p: [[-hw,0,-hd],[-hw,0,hd],[-hw,roomH,hd],[-hw,roomH,-hd]], fill: "#243042", stroke: "#475569" },
        { p: [[-hw,0,-hd],[hw,0,-hd],[hw,roomH,-hd],[-hw,roomH,-hd]], fill: "#38475c", stroke: "#475569" }
      ];
      for (var s = 0; s < shell.length; s++) { var sp = projectInteriorPoly(shell[s].p); if (sp) drawPoly(sp.pts, shell[s].fill, shell[s].stroke, 1.2); }

      var items = [], kLenZ = hd - 0.5, kLenX = hw - 1.1, stoveZ = hd - 1.55;
      // SE Vastu Kitchen / Pantry Counter (East-facing Stove + Overhead Hood + NE-end Sink)
      pushInteriorBox(items, hw-0.42, 0.44, 0.5+kLenZ*0.5, 0.8, 0.88, kLenZ, [71,85,105]);
      pushInteriorBox(items, hw-0.43, 0.90, 0.5+kLenZ*0.5, 0.86, 0.06, kLenZ+0.04, [30,41,59], "#94a3b8");
      pushInteriorBox(items, 0.8+kLenX*0.5, 0.44, hd-0.42, kLenX, 0.88, 0.8, [71,85,105]);
      pushInteriorBox(items, hw-0.42, 0.96, stoveZ, 0.55, 0.06, 0.92, [15,23,42], "#fb923c");
      pushInteriorBox(items, hw-0.42, 1.01, stoveZ-0.22, 0.22, 0.03, 0.22, [249,115,22]);
      pushInteriorBox(items, hw-0.42, 1.01, stoveZ+0.22, 0.22, 0.03, 0.22, [249,115,22]);
      pushInteriorBox(items, hw-0.42, 2.28, stoveZ, 0.65, 0.24, 1.05, [100,116,139]);
      pushInteriorBox(items, hw-0.42, 0.94, 0.95, 0.50, 0.05, 0.65, [56,189,248], "#e0f2fe");
      // NE Living / Reception
      pushInteriorBox(items, hw*0.48, 0.32, -hd*0.52, 2.1, 0.62, 0.85, [16,185,129]);
      // SW Master / Exec Cabin
      pushInteriorBox(items, -hw*0.52, 0.30, hd*0.52, 2.1, 0.56, 1.8, [99,102,241]);
      // NW Dining / Conference
      pushInteriorBox(items, -hw*0.52, 0.76, -hd*0.52, 1.9, 0.08, 1.1, [194,155,108]);

      items.sort(function(a, b) { return b.avgZ - a.avgZ; });
      for (var ii = 0; ii < items.length; ii++) drawPoly(items[ii].pts, items[ii].fill, items[ii].stroke, 1);

      var labels = [
        { pos: [hw-0.5, 1.55, stoveZ], text: "SE " + (isComm ? "PANTRY" : "KITCHEN") + " (AGNI) • EAST STOVE", col: "#fb923c" },
        { pos: [hw*0.48, 1.45, -hd*0.52], text: "NE " + (isComm ? "RECEPTION" : "LIVING"), col: "#34d399" },
        { pos: [-hw*0.52, 1.35, hd*0.52], text: "SW " + (isComm ? "EXEC CABIN" : "MASTER BED"), col: "#fbbf24" }
      ];
      ctx.font = "bold 11px sans-serif";
      for (var li = 0; li < labels.length; li++) {
        var lp = projectInteriorPoint(labels[li].pos);
        if (lp && lp.sx > 20 && lp.sx < cw-20) {
          var tw = ctx.measureText(labels[li].text).width;
          ctx.fillStyle = "rgba(15,23,42,0.84)"; ctx.fillRect(lp.sx-tw/2-6, lp.sy-12, tw+12, 18);
          ctx.fillStyle = labels[li].col; ctx.fillText(labels[li].text, lp.sx-tw/2, lp.sy+1);
        }
      }
    }

    // --- EXTERIOR 3D ENGINE (SOLID GROUND + FLOOR SEPARATION WALLS + SOLAR PANELS) ---
    var shakeX = 0;
    function project(x, y, z, applyShake) {
      var px = x + (applyShake ? shakeX : 0);
      var cosT = Math.cos(camTheta), sinT = Math.sin(camTheta);
      var cx = px * cosT - z * sinT, cz = px * sinT + z * cosT;
      var ry = y - lookY, cosP = Math.cos(camPitch), sinP = Math.sin(camPitch);
      var cy = ry * cosP - cz * sinP, fz = ry * sinP + cz * cosP;
      var depth = Math.max(1.5, camDist - fz);
      var scale = (Math.min(cw, ch) * 1.12) / depth;
      return { sx: cw * 0.5 + cx * scale, sy: ch * 0.54 - cy * scale, fz: fz };
    }
    function drawLine3D(a, b, color, width, shake) {
      var pa = project(a[0],a[1],a[2],shake), pb = project(b[0],b[1],b[2],shake);
      ctx.beginPath(); ctx.moveTo(pa.sx, pa.sy); ctx.lineTo(pb.sx, pb.sy);
      ctx.strokeStyle = color; ctx.lineWidth = width || 2; ctx.stroke();
    }

    var wallRgb = hexToRgb(m.wall_color), groundRgb = hexToRgb(m.ground_color);
    var slabRgb = [51, 65, 85], concRgb = [100, 116, 139], glassRgb = [56, 189, 248], solarRgb = [15, 52, 115];
    var roofRgb = m.roof_code === "pitched_insulated" ? [14, 165, 233] : (m.roof_code === "pitched_aero" ? [51, 65, 85] : [226, 232, 240]);
    function pushBoxFaces(list, cx, cy, cz, bw, bh, bd, rgb, alpha, addWindows, applyShake) {
      var x0 = cx-bw/2, x1 = cx+bw/2, y0 = cy-bh/2, y1 = cy+bh/2, z0 = cz-bd/2, z1 = cz+bd/2;
      var sides = [
        { pts: [[x0,y0,z1],[x1,y0,z1],[x1,y1,z1],[x0,y1,z1]], shade: 0.92, winAxis: "z", winVal: z1+0.04 },
        { pts: [[x1,y0,z0],[x0,y0,z0],[x0,y1,z0],[x1,y1,z0]], shade: 0.72, winAxis: "z", winVal: z0-0.04 },
        { pts: [[x1,y0,z1],[x1,y0,z0],[x1,y1,z0],[x1,y1,z1]], shade: 0.84, winAxis: "x", winVal: x1+0.04 },
        { pts: [[x0,y0,z0],[x0,y0,z1],[x0,y1,z1],[x0,y1,z0]], shade: 0.64, winAxis: "x", winVal: x0-0.04 },
        { pts: [[x0,y1,z1],[x1,y1,z1],[x1,y1,z0],[x0,y1,z0]], shade: 1.05, winAxis: null }
      ];
      for (var i = 0; i < sides.length; i++) {
        var s = sides[i], proj = s.pts.map(function(p) { return project(p[0],p[1],p[2],applyShake); });
        var cross = (proj[1].sx-proj[0].sx)*(proj[2].sy-proj[0].sy) - (proj[1].sy-proj[0].sy)*(proj[2].sx-proj[0].sx);
        if (cross > 0) continue;
        var zAvg = (proj[0].fz+proj[1].fz+proj[2].fz+proj[3].fz)*0.25, decals = [];

        if (addWindows && s.winAxis === "z") {
          if (isComm) {
            // Commercial Continuous Low-E Curtain Wall Glazing
            decals.push({
              pts: [[x0+0.4,y0+0.35,s.winVal],[x1-0.4,y0+0.35,s.winVal],[x1-0.4,y1-0.25,s.winVal],[x0+0.4,y1-0.25,s.winVal]].map(function(p){ return project(p[0],p[1],p[2],applyShake); }),
              fill: shadeColor(glassRgb, 0.85, 0.82), stroke: "#0f172a"
            });
          } else {
            // Residential Windows + Solar Chajja Overhangs
            var count = Math.max(2, Math.min(5, Math.floor(bw / 3.2)));
            for (var w = 0; w < count; w++) {
              var wx = x0 + (bw / (count + 1)) * (w + 1), wy0 = y0 + bh*0.26, wy1 = y0 + bh*0.74;
              decals.push({
                pts: [[wx-0.65,wy0,s.winVal],[wx+0.65,wy0,s.winVal],[wx+0.65,wy1,s.winVal],[wx-0.65,wy1,s.winVal]].map(function(p){ return project(p[0],p[1],p[2],applyShake); }),
                fill: shadeColor(glassRgb, 0.95, 0.85), stroke: "#0f172a"
              });
            }
          }
          if (m.is_braced && s.winVal > 0) {
            decals.push({ line: [project(x0+0.3,y0+0.15,s.winVal+0.06,applyShake), project(x1-0.3,y1-0.15,s.winVal+0.06,applyShake)], color: "#f59e0b" });
            decals.push({ line: [project(x1-0.3,y0+0.15,s.winVal+0.06,applyShake), project(x0+0.3,y1-0.15,s.winVal+0.06,applyShake)], color: "#f59e0b" });
          }
        }
        list.push({ zAvg: zAvg, proj: proj, fill: shadeColor(rgb, s.shade, alpha), stroke: "rgba(15,23,42,0.55)", decals: decals });
      }
    }

    // --- MOUSE + TOUCH (1-FINGER ROTATE & 2-FINGER PINCH-TO-ZOOM — FEATURE #1) ---
    var dragging = false, prevX = 0, prevY = 0, pinchDist = null;
    function getTouchDist(t) { return Math.hypot(t[0].clientX - t[1].clientX, t[0].clientY - t[1].clientY); }
    function onDown(x, y) { dragging = true; prevX = x; prevY = y; }
    function onMove(x, y) {
      if (!dragging) return;
      if (currentMode === "interior") { inYaw += (x - prevX)*0.008; inPitch = Math.max(-0.65, Math.min(0.65, inPitch + (y - prevY)*0.006)); }
      else if (currentMode !== "floorplan") { camTheta -= (x - prevX)*0.01; camPitch = Math.max(0.08, Math.min(1.15, camPitch + (y - prevY)*0.008)); }
      prevX = x; prevY = y;
    }
    vp.addEventListener("mousedown", function(e) { onDown(e.clientX, e.clientY); });
    window.addEventListener("mousemove", function(e) { onMove(e.clientX, e.clientY); });
    window.addEventListener("mouseup", function() { dragging = false; });
    vp.addEventListener("touchstart", function(e) {
      if (e.touches.length === 1) { pinchDist = null; onDown(e.touches[0].clientX, e.touches[0].clientY); }
      else if (e.touches.length === 2) { dragging = false; pinchDist = getTouchDist(e.touches); }
    }, { passive: false });
    vp.addEventListener("touchmove", function(e) {
      e.preventDefault();
      if (e.touches.length === 1) onMove(e.touches[0].clientX, e.touches[0].clientY);
      else if (e.touches.length === 2 && pinchDist !== null) {
        var nd = getTouchDist(e.touches);
        zoomCam((pinchDist - nd) * 0.12);
        pinchDist = nd;
      }
    }, { passive: false });
    vp.addEventListener("touchend", function(e) { if (e.touches.length < 2) pinchDist = null; if (e.touches.length === 0) dragging = false; });
    vp.addEventListener("wheel", function(e) { e.preventDefault(); zoomCam(e.deltaY > 0 ? 3 : -3); }, { passive: false });

    var tClock = 0;
    function renderFrame() {
      requestAnimationFrame(renderFrame);
      tClock += 0.035;
      if (currentMode === "floorplan") { renderFloorPlan(); return; }
      if (currentMode === "interior") { renderInterior(tClock); return; }

      if (!dragging && currentMode === "overview") camTheta += 0.0035;
      shakeX = (currentMode === "seismic") ? Math.sin(tClock * 11) * 0.45 : 0;

      var grad = ctx.createLinearGradient(0, 0, 0, ch);
      grad.addColorStop(0, "#0b1426"); grad.addColorStop(1, "#050914");
      ctx.fillStyle = grad; ctx.fillRect(0, 0, cw, ch);

      var gSpan = Math.max(W, D) * 1.15 + 7;
      var faces = [];

      // FEATURE #4: SOLID GROUND BLOCK BENEATH BUILDING (SOIL-COLORED)
      pushBoxFaces(faces, 0, -0.9, 0, gSpan * 2, 1.8, gSpan * 2, groundRgb, 1, false, false);

      // Foundation / Stilts
      if (m.is_stilt) {
        var cX = [-W/2+0.7, 0, W/2-0.7], cZ = [-D/2+0.7, 0, D/2-0.7];
        for (var ix = 0; ix < cX.length; ix++) for (var iz = 0; iz < cZ.length; iz++)
          pushBoxFaces(faces, cX[ix], plinthH*0.5, cZ[iz], 0.65, plinthH, 0.65, concRgb, 1, false, true);
        pushBoxFaces(faces, 0, plinthH, 0, W+0.5, 0.35, D+0.5, slabRgb, 1, false, true);
      } else {
        pushBoxFaces(faces, 0, plinthH*0.5, 0, W+0.8, plinthH, D+0.8, concRgb, 1, false, true);
      }

      // Commercial Entrance Canopy on Ground Floor
      if (isComm) {
        pushBoxFaces(faces, 0, plinthH + 2.6, D/2 + 1.1, W*0.42, 0.22, 2.0, [30, 41, 59], 1, false, true);
      }

      // FEATURE #3: EACH FLOOR SEPARATED BY THICK STRUCTURAL SLAB & SPANDREL WALL
      for (var s = 0; s < m.storeys; s++) {
        var yBase = plinthH + s * fH;
        pushBoxFaces(faces, 0, yBase + (fH - 0.34)*0.5, 0, W, fH - 0.34, D, wallRgb, 1, true, true);
        // Thick floor-separating concrete slab & perimeter spandrel wall band
        pushBoxFaces(faces, 0, yBase + fH - 0.17, 0, W + 0.65, 0.34, D + 0.65, slabRgb, 1, false, true);
      }

      // Roof + FEATURE #6: 3D ROOFTOP SOLAR PANEL ARRAY
      if (m.roof_code === "pitched_aero" || m.roof_code === "pitched_insulated") {
        var rH = Math.max(2.2, Math.min(W, D)*0.45*Math.tan((m.roof_pitch_deg||25)*Math.PI/180));
        var apex = [0, roofY + rH, 0];
        var rc = [[-W/2-0.4,roofY,D/2+0.4],[W/2+0.4,roofY,D/2+0.4],[W/2+0.4,roofY,-D/2-0.4],[-W/2-0.4,roofY,-D/2-0.4]];
        var rSh = [0.95, 0.82, 0.68, 0.76];
        for (var rf = 0; rf < 4; rf++) {
          var a = rc[rf], b = rc[(rf+1)%4];
          var rp = [project(a[0],a[1],a[2],true), project(b[0],b[1],b[2],true), project(apex[0],apex[1],apex[2],true)];
          faces.push({ zAvg: (rp[0].fz+rp[1].fz+rp[2].fz)/3, proj: rp, fill: shadeColor(roofRgb, rSh[rf], 1), stroke: "rgba(15,23,42,0.7)", decals: [] });
        }
        // Mounted Solar Panel Strip on South Roof Slope
        pushBoxFaces(faces, 0, roofY + rH*0.48, D*0.26, W*0.58, 0.14, D*0.32, solarRgb, 1, false, true);
      } else {
        pushBoxFaces(faces, 0, roofY + 0.16, 0, W+0.35, 0.32, D+0.35, roofRgb, 1, false, true);
        // 2x2 Eco-Friendly Tilted Solar PV Array Rows on Flat Cool Roof
        for (var rRow = -1; rRow <= 1; rRow += 2) {
          for (var cRow = -1; cRow <= 1; cRow += 2) {
            pushBoxFaces(faces, cRow * W * 0.22, roofY + 0.62, rRow * D * 0.22, W * 0.34, 0.12, D * 0.28, solarRgb, 1, false, true);
          }
        }
      }

      faces.sort(function(a, b) { return a.zAvg - b.zAvg; });
      for (var fi = 0; fi < faces.length; fi++) {
        var f = faces[fi];
        drawPoly(f.proj, f.fill, f.stroke, 1);
        for (var di = 0; di < f.decals.length; di++) {
          var dec = f.decals[di];
          if (dec.line) { ctx.beginPath(); ctx.moveTo(dec.line[0].sx, dec.line[0].sy); ctx.lineTo(dec.line[1].sx, dec.line[1].sy); ctx.strokeStyle = dec.color; ctx.lineWidth = 2.5; ctx.stroke(); }
          else drawPoly(dec.pts, dec.fill, dec.stroke, 0.8);
        }
      }

      // Compass Labels on Ground Perimeter
      ctx.font = "bold 12px sans-serif"; ctx.fillStyle = "#38bdf8";
      var pN = project(0, 0.3, -gSpan+1, false); ctx.fillText("N", pN.sx-4, pN.sy);
      var pS = project(0, 0.3, gSpan-1, false);  ctx.fillText("S", pS.sx-4, pS.sy);
      var pE = project(gSpan-1, 0.3, 0, false);  ctx.fillText("E", pE.sx-4, pE.sy);
      var pW = project(-gSpan+1, 0.3, 0, false); ctx.fillText("W", pW.sx-4, pW.sy);

      if (currentMode === "thermal") {
        var pulse = (tClock * 1.4) % 1;
        for (var rx = -W*0.3; rx <= W*0.31; rx += W*0.3) {
          drawLine3D([rx-4, roofY+6.5, 0], [rx, roofY+0.8, 0], "#fbbf24", 2.5, true);
          drawLine3D([rx, roofY+0.8, 0], [rx+4*pulse+1.5, roofY+0.8+5*pulse+1.5, 0], "#38bdf8", 2.5, true);
        }
      } else if (currentMode === "wind") {
        for (var wi = 0; wi < 5; wi++) {
          var phase = ((tClock*4.5 + wi*3.8) % (W+14)) - (W*0.5+7);
          drawLine3D([phase-3.2, plinthH+(wi%3)*(totalWallH*0.38)+1.2, (wi-2)*(D*0.28)], [phase, plinthH+(wi%3)*(totalWallH*0.38)+1.2+(Math.abs(phase)<W*0.6?2.4:0), (wi-2)*(D*0.28)], "#22d3ee", 2.5, false);
        }
      } else if (currentMode === "flood") {
        var waterY = Math.max(0.35, plinthH-0.35)*(0.55+0.45*Math.sin(tClock*1.5));
        drawPoly([[-gSpan,waterY,-gSpan],[gSpan,waterY,-gSpan],[gSpan,waterY,gSpan],[-gSpan,waterY,gSpan]].map(function(p){ return project(p[0],p[1],p[2],false); }), "rgba(2,132,199,0.52)", "#38bdf8", 1.5);
      }
    }
    renderFrame();
  }
</script>
</body>
</html>
""".replace("__SHARED_CSS__", SHARED_CSS).replace("__NAV__", nav_html("/model3d"))

# ============================================================================
# HTTP ROUTER & SERVER
# ============================================================================

class IndiaStructHandler(BaseHTTPRequestHandler):
    def _send_html(self, html_str):
        body = html_str.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, obj, code=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            self._send_html(PAGE_HOME)
        elif parsed.path == "/analysis":
            self._send_html(PAGE_ANALYSIS)
        elif parsed.path == "/model3d":
            self._send_html(PAGE_MODEL3D)
        elif parsed.path == "/api/geocode":
            qs = urllib.parse.parse_qs(parsed.query)
            self._send_json(geocode_india_city((qs.get("q") or [""])[0]))
        else:
            self._send_json({"error": "Route not found"}, 404)

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/assess":
            length = int(self.headers.get("Content-Length", 0))
            raw_body = self.rfile.read(length).decode("utf-8")
            try:
                result, status_code = run_full_assessment(json.loads(raw_body) if raw_body else {})
                self._send_json(result, status_code)
            except Exception as exc:
                self._send_json({"error": str(exc)}, 500)
        else:
            self._send_json({"error": "Endpoint not found"}, 404)

    def log_message(self, fmt, *args):
        print(f"[{datetime.datetime.now(IST).strftime('%H:%M:%S IST')}] {self.command} {self.path}", flush=True)


if __name__ == "__main__":
    PORT = int(os.environ.get("PORT", 8080))
    print(f"IndiaStruct AI v2 listening on 0.0.0.0:{PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), IndiaStructHandler).serve_forever()

        
