#!/usr/bin/env python3
"""
Weather Market Scanner — finds and analyzes Polymarket weather markets
Pulls ensemble forecasts, builds probability distributions, identifies edges
"""

import json
import re
import sys
import os
from datetime import datetime, timedelta
from urllib.request import urlopen, Request

# ============================================================
# CONFIG
# ============================================================
MIN_EDGE_PCT = 5.0        # Minimum edge % to flag
EV_THRESHOLD = 0.02       # Minimum EV to trade (2%)
KELLY_FRACTION = 0.25     # Quarter-Kelly for safety
ENSEMBLE_MODELS = ["icon_seamless", "gfs_seamless"]

# NWS API config (US stations only)
NWS_USER_AGENT = "weatherbot/1.0"
NWS_STATIONS = {
    "KLGA": {"office": "OKX", "grid_x": 36, "grid_y": 38},
    "KORD": {"office": "LOT", "grid_x": 65, "grid_y": 76},
    "KMIA": {"office": "MFL", "grid_x": 75, "grid_y": 52},
    "KDAL": {"office": "FWD", "grid_x": 80, "grid_y": 104},
    "KSEA": {"office": "SEW", "grid_x": 124, "grid_y": 67},
    "KATL": {"office": "FFC", "grid_x": 50, "grid_y": 86},
}

# Slug-based market lookup config
SLUG_CITIES = {
    "Seoul": "seoul",
    "Tokyo": "tokyo",
    "New York": "new-york",
    "Chicago": "chicago",
    "Miami": "miami",
    "Dallas": "dallas",
    "Seattle": "seattle",
    "Atlanta": "atlanta",
    "London": "london",
    "Paris": "paris",
    "Toronto": "toronto",
    "Hong Kong": "hong-kong",
    "Singapore": "singapore",
    "Los Angeles": "los-angeles",
    "San Francisco": "san-francisco",
    "Denver": "denver",
    "Berlin": "berlin",
    "Rome": "rome",
    "Madrid": "madrid",
    "Sydney": "sydney",
    "São Paulo": "sao-paulo",
    "Dubai": "dubai",
    "Delhi": "delhi",
    "Beijing": "beijing",
    "Bangkok": "bangkok",
    "Kuala Lumpur": "kuala-lumpur",
    "Manila": "manila",
    "Honolulu": "honolulu",
}

# ============================================================
# STATION COORDINATES
# ============================================================
KNOWN_STATIONS = {
    "RKSI": {"name": "Incheon Intl Airport", "lat": 37.4602, "lon": 126.4407, "city": "Seoul"},
    "RJTT": {"name": "Tokyo Haneda", "lat": 35.5494, "lon": 139.7798, "city": "Tokyo"},
    "RJAA": {"name": "Tokyo Narita", "lat": 35.7720, "lon": 140.3929, "city": "Tokyo"},
    "KJFK": {"name": "JFK Airport", "lat": 40.6413, "lon": -73.7781, "city": "New York"},
    "KLGA": {"name": "LaGuardia", "lat": 40.7772, "lon": -73.8726, "city": "New York"},
    "KLAX": {"name": "LAX Airport", "lat": 33.9425, "lon": -118.4081, "city": "Los Angeles"},
    "EGLL": {"name": "Heathrow", "lat": 51.4700, "lon": -0.4543, "city": "London"},
    "LFPG": {"name": "Charles de Gaulle", "lat": 49.0097, "lon": 2.5479, "city": "Paris"},
    "VHHH": {"name": "Hong Kong Intl", "lat": 22.3080, "lon": 113.9185, "city": "Hong Kong"},
    "VIDP": {"name": "Delhi IGI", "lat": 28.5562, "lon": 77.1000, "city": "Delhi"},
    "OMDB": {"name": "Dubai Intl", "lat": 25.2528, "lon": 55.3644, "city": "Dubai"},
    "EDDB": {"name": "Berlin Brandenburg", "lat": 52.3667, "lon": 13.5033, "city": "Berlin"},
    "LEMD": {"name": "Madrid Barajas", "lat": 40.4983, "lon": -3.5676, "city": "Madrid"},
    "LIRF": {"name": "Rome Fiumicino", "lat": 41.8003, "lon": 12.2389, "city": "Rome"},
    "YSSY": {"name": "Sydney Kingsford Smith", "lat": -33.9399, "lon": 151.1753, "city": "Sydney"},
    "ZBAA": {"name": "Beijing Capital", "lat": 40.0799, "lon": 116.6031, "city": "Beijing"},
    "CYYZ": {"name": "Toronto Pearson", "lat": 43.6777, "lon": -79.6248, "city": "Toronto"},
    "SBGR": {"name": "São Paulo Guarulhos", "lat": -23.4356, "lon": -46.4731, "city": "São Paulo"},
    "WMKK": {"name": "Kuala Lumpur Intl", "lat": 2.7456, "lon": 101.7072, "city": "Kuala Lumpur"},
    "WSSS": {"name": "Singapore Changi", "lat": 1.3644, "lon": 103.9915, "city": "Singapore"},
    "VTBS": {"name": "Bangkok Suvarnabhumi", "lat": 13.6900, "lon": 100.7501, "city": "Bangkok"},
    "KORD": {"name": "Chicago O'Hare", "lat": 41.9742, "lon": -87.9073, "city": "Chicago"},
    "KATL": {"name": "Atlanta Hartsfield", "lat": 33.6407, "lon": -84.4277, "city": "Atlanta"},
    "KDFW": {"name": "Dallas Fort Worth", "lat": 32.8998, "lon": -97.0403, "city": "Dallas"},
    "KDAL": {"name": "Dallas Love Field", "lat": 32.8471, "lon": -96.8518, "city": "Dallas"},
    "KMIA": {"name": "Miami Intl", "lat": 25.7959, "lon": -80.2870, "city": "Miami"},
    "KSFO": {"name": "San Francisco Intl", "lat": 37.6213, "lon": -122.3790, "city": "San Francisco"},
    "KDEN": {"name": "Denver Intl", "lat": 39.8561, "lon": -104.6737, "city": "Denver"},
    "KSEA": {"name": "Seattle-Tacoma", "lat": 47.4502, "lon": -122.3088, "city": "Seattle"},
    "PHNL": {"name": "Honolulu", "lat": 21.3187, "lon": -157.9225, "city": "Honolulu"},
    "RPLL": {"name": "Manila Ninoy Aquino", "lat": 14.5086, "lon": 121.0197, "city": "Manila"},
}

# Map Wunderground city-style station names to ICAO codes
STATION_ALIASES = {
    "atlanta": "KATL",
    "chicago": "KORD",
    "dallas": "KDAL",
    "miami": "KMIA",
    "seattle": "KSEA",
    "seatac": "KSEA",
    "newyork": "KLGA",
    "new-york": "KLGA",
    "losangeles": "KLAX",
    "sanfrancisco": "KSFO",
    "denver": "KDEN",
    "honolulu": "PHNL",
}

def resolve_station(station_code):
    """Resolve station aliases to ICAO codes"""
    if station_code in KNOWN_STATIONS:
        return station_code
    return STATION_ALIASES.get(station_code, station_code)

def get_station_coords(station_code):
    code = resolve_station(station_code)
    if code in KNOWN_STATIONS:
        s = KNOWN_STATIONS[code]
        return s["lat"], s["lon"]
    return None, None

# ============================================================
# NWS API (US stations)
# ============================================================
def fetch_nws_observations(station_id):
    """Fetch recent observations from NWS for a US station"""
    url = f"https://api.weather.gov/stations/{station_id}/observations?limit=48"
    req = Request(url, headers={"User-Agent": NWS_USER_AGENT, "Accept": "application/geo+json"})
    try:
        resp = urlopen(req, timeout=15)
        data = json.loads(resp.read())
        features = data.get("features", [])
        temps = []
        for f in features:
            props = f.get("properties", {})
            temp = props.get("temperature", {})
            val = temp.get("value")
            if val is not None:
                temps.append(val)
        return temps
    except Exception as e:
        print(f"  NWS obs error ({station_id}): {e}")
        return []

def fetch_nws_forecast(station_id, target_date):
    """Fetch NWS hourly forecast and extract max temp for target date"""
    nws_info = NWS_STATIONS.get(station_id)
    if not nws_info:
        return None
    office = nws_info["office"]
    gx, gy = nws_info["grid_x"], nws_info["grid_y"]
    url = f"https://api.weather.gov/gridpoints/{office}/{gx},{gy}/forecast/hourly"
    req = Request(url, headers={"User-Agent": NWS_USER_AGENT, "Accept": "application/geo+json"})
    try:
        resp = urlopen(req, timeout=15)
        data = json.loads(resp.read())
        periods = data.get("properties", {}).get("periods", [])
        day_temps = []
        for p in periods:
            start = p.get("startTime", "")
            if target_date in start:
                temp_f = p.get("temperature")
                unit = p.get("temperatureUnit", "F")
                if temp_f is not None:
                    temp_c = (temp_f - 32) * 5 / 9 if unit == "F" else temp_f
                    day_temps.append(temp_c)
        if day_temps:
            return max(day_temps)
        return None
    except Exception as e:
        print(f"  NWS forecast error ({station_id}): {e}")
        return None

# ============================================================
# POLYMARKET
# ============================================================
def fetch_markets_by_slug(city, target_date):
    """Fetch markets for a specific city+date using slug-based lookup (fast)"""
    dt = datetime.strptime(target_date, "%Y-%m-%d")
    month_name = dt.strftime("%B").lower()
    day = dt.day
    year = dt.year
    
    city_slug = SLUG_CITIES.get(city)
    if not city_slug:
        return []
    
    slug = f"highest-temperature-in-{city_slug}-on-{month_name}-{day}-{year}"
    url = f"https://gamma-api.polymarket.com/events?slug={slug}"
    req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        resp = urlopen(req, timeout=15)
        events = json.loads(resp.read())
        if not events:
            return []
        
        # Events contain markets array
        markets = []
        for event in events:
            event_markets = event.get("markets", [])
            markets.extend(event_markets)
        return markets
    except Exception as e:
        print(f"  Slug lookup error ({slug}): {e}")
        return []

def fetch_weather_markets():
    """Fetch weather markets from Polymarket gamma API"""
    all_markets = []
    offset = 0
    while True:
        url = f"https://gamma-api.polymarket.com/markets?closed=false&limit=100&offset={offset}&tag=Weather"
        req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            resp = urlopen(req, timeout=15)
            markets = json.loads(resp.read())
            if not markets:
                break
            all_markets.extend(markets)
            offset += 100
            if len(markets) < 100:
                break
        except Exception as e:
            print(f"Error fetching markets (offset={offset}): {e}")
            break
    return all_markets

def parse_market(market):
    """Extract structured info from a weather market (supports °C and °F)"""
    q = market.get("question", "")
    desc = market.get("description", "")
    
    # Extract city
    city_match = re.search(r"temperature in (\w[\w\s]*?) (?:be|on)", q)
    city = city_match.group(1).strip() if city_match else None
    
    # Extract date
    date_match = re.search(r"on (January|February|March|April|May|June|July|August|September|October|November|December) (\d+)", q)
    if date_match:
        month_str, day = date_match.group(1), int(date_match.group(2))
        months = {"January":1,"February":2,"March":3,"April":4,"May":5,"June":6,
                  "July":7,"August":8,"September":9,"October":10,"November":11,"December":12}
        month = months.get(month_str, 3)
        date = f"2026-{month:02d}-{day:02d}"
    else:
        date = None
    
    # Detect unit (°F or °C)
    unit = "F" if "°F" in q else "C"
    
    # Extract temperature bucket — supports both °C and °F
    # °C patterns: "be 20°C or higher", "be 15°C or below", "be 18°C"
    # °F patterns: "48°F or higher", "40°F or below", "between 44-45°F"
    temp_ge_match = re.search(r"(\d+)°[CF] or higher", q)
    temp_le_match = re.search(r"(\d+)°[CF] or (?:below|lower)", q)
    temp_range_match = re.search(r"between (\d+)-(\d+)°[CF]", q)
    temp_exact_match = re.search(r"be (\d+)°[CF](?! or)", q)
    
    if temp_range_match:
        # "between 44-45°F" — treat as range bucket
        lo = int(temp_range_match.group(1))
        hi = int(temp_range_match.group(2))
        bucket = f"{lo}-{hi}"
        bucket_val = lo  # lower bound
        bucket_hi = hi   # upper bound
        bucket_type = "range"
    elif temp_ge_match:
        bucket = f">={temp_ge_match.group(1)}"
        bucket_val = int(temp_ge_match.group(1))
        bucket_hi = None
        bucket_type = "gte"
    elif temp_le_match:
        bucket = f"<={temp_le_match.group(1)}"
        bucket_val = int(temp_le_match.group(1))
        bucket_hi = None
        bucket_type = "lte"
    elif temp_exact_match:
        bucket = f"{temp_exact_match.group(1)}"
        bucket_val = int(temp_exact_match.group(1))
        bucket_hi = None
        bucket_type = "exact"
    else:
        bucket = None
        bucket_val = None
        bucket_hi = None
        bucket_type = None
    
    # Extract resolution station from description
    wunder_match = re.search(r"wunderground\.com/history/daily/\w+/[\w-]+/(\w+)", desc)
    station_code = wunder_match.group(1) if wunder_match else None
    
    # Extract prices
    prices = market.get("outcomePrices", "[]")
    if isinstance(prices, str):
        prices = json.loads(prices)
    yes_price = float(prices[0]) if prices else None
    
    return {
        "id": market.get("id"),
        "question": q,
        "city": city,
        "date": date,
        "bucket": bucket,
        "bucket_val": bucket_val,
        "bucket_hi": bucket_hi,
        "bucket_type": bucket_type,
        "unit": unit,
        "station_code": station_code,
        "yes_price": yes_price,
        "volume": market.get("volumeNum", 0) or 0,
        "slug": market.get("slug", ""),
        "condition_id": market.get("conditionId", ""),
    }

# ============================================================
# FORECASTS
# ============================================================
def get_ensemble_forecast(lat, lon, date, model="icon_seamless"):
    """Get ensemble forecast from Open-Meteo"""
    today = datetime.utcnow().strftime("%Y-%m-%d")
    target = datetime.strptime(date, "%Y-%m-%d")
    days_ahead = (target - datetime.strptime(today, "%Y-%m-%d")).days + 1
    
    if days_ahead < 1 or days_ahead > 15:
        return []
    
    url = (f"https://ensemble-api.open-meteo.com/v1/ensemble?"
           f"latitude={lat}&longitude={lon}"
           f"&daily=temperature_2m_max"
           f"&timezone=auto"
           f"&forecast_days={days_ahead}"
           f"&models={model}")
    
    try:
        req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        resp = urlopen(req, timeout=15)
        data = json.loads(resp.read())
        daily = data.get("daily", {})
        
        dates = daily.get("time", [])
        if date not in dates:
            return []
        idx = dates.index(date)
        
        members = []
        for key, val in daily.items():
            if "temperature_2m_max" in key and isinstance(val, list) and len(val) > idx:
                members.append(val[idx])
        
        return members
    except Exception as e:
        print(f"  Forecast error ({model}): {e}")
        return []

# ============================================================
# EDGE CALCULATION
# ============================================================
def calculate_ev(forecast_prob, market_price):
    return forecast_prob - market_price

def kelly_size(forecast_prob, market_price, fraction=KELLY_FRACTION):
    if market_price <= 0 or market_price >= 1 or forecast_prob <= 0:
        return 0
    b = (1 / market_price) - 1
    q = 1 - forecast_prob
    f = (forecast_prob * b - q) / b
    f = max(0, f)
    f *= fraction
    return round(f, 4)

# ============================================================
# MAIN SCANNER
# ============================================================
def c_to_f(c):
    """Convert Celsius to Fahrenheit"""
    return c * 9 / 5 + 32

def f_to_c(f):
    """Convert Fahrenheit to Celsius"""
    return (f - 32) * 5 / 9

def scan(use_slug=True):
    print("=" * 60)
    print(f"WEATHER MARKET SCANNER — {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}")
    print("=" * 60)
    
    today = datetime.utcnow().strftime("%Y-%m-%d")
    
    # --- Market discovery ---
    parsed = []
    total_raw = 0
    
    if use_slug:
        # FAST PATH: slug-based lookup for known cities + upcoming dates
        print("\n🔍 Using slug-based market discovery...")
        dates_to_check = [(datetime.utcnow() + timedelta(days=d)).strftime("%Y-%m-%d") for d in range(0, 8)]
        for city_name in SLUG_CITIES:
            for target_date in dates_to_check:
                slug_markets = fetch_markets_by_slug(city_name, target_date)
                if slug_markets:
                    total_raw += len(slug_markets)
                    for m in slug_markets:
                        p = parse_market(m)
                        if p["city"] and p["date"] and p["bucket_val"] is not None and p["date"] >= today:
                            parsed.append(p)
        print(f"  Slug lookup: {total_raw} raw markets → {len(parsed)} parsed")
    
    if not parsed:
        # FALLBACK: tag-based search
        print("\n🔍 Falling back to tag-based search...")
        markets = fetch_weather_markets()
        total_raw = len(markets)
        print(f"Found {total_raw} weather markets")
        for m in markets:
            p = parse_market(m)
            if p["city"] and p["date"] and p["bucket_val"] is not None and p["date"] >= today:
                parsed.append(p)
    
    print(f"Parsed {len(parsed)} temperature bucket markets (future)")
    
    # Group by city+date
    groups = {}
    for p in parsed:
        key = f"{p['city']}|{p['date']}"
        if key not in groups:
            groups[key] = {"city": p["city"], "date": p["date"], 
                          "station_code": p["station_code"], "unit": p["unit"], "markets": []}
        groups[key]["markets"].append(p)
        if p["station_code"] and not groups[key]["station_code"]:
            groups[key]["station_code"] = p["station_code"]
        # Track unit — if any market uses °F, the group is °F
        if p["unit"] == "F":
            groups[key]["unit"] = "F"
    
    print(f"City-date groups: {len(groups)}\n")
    
    all_opportunities = []
    
    for key, group in sorted(groups.items()):
        city = group["city"]
        date = group["date"]
        station_code = group["station_code"]
        unit = group.get("unit", "C")
        
        print(f"\n{'─' * 50}")
        print(f"📍 {city} — {date} (Station: {station_code or 'unknown'}) [°{unit}]")
        print(f"{'─' * 50}")
        
        if not station_code:
            print("  ⚠️  No station code — SKIPPING")
            continue
        
        # Resolve aliases (e.g., "atlanta" → "KATL")
        resolved_code = resolve_station(station_code)
        
        lat, lon = get_station_coords(resolved_code)
        if lat is None:
            print(f"  ⚠️  Unknown station {station_code} — need to add coordinates")
            continue
        
        stn = KNOWN_STATIONS.get(resolved_code, {})
        print(f"  Station: {stn.get('name', '?')} ({lat}, {lon}) [{resolved_code}]")
        
        # Get ensemble forecasts (always in °C)
        all_members = []
        for model in ENSEMBLE_MODELS:
            members = get_ensemble_forecast(lat, lon, date, model)
            if members:
                print(f"  {model}: {len(members)} members, {min(members):.1f}–{max(members):.1f}°C, μ={sum(members)/len(members):.1f}°C")
                all_members.extend(members)
        
        # NWS forecast for US stations (third source)
        nws_max = None
        if resolved_code in NWS_STATIONS:
            nws_max = fetch_nws_forecast(resolved_code, date)
            if nws_max is not None:
                print(f"  NWS forecast: {nws_max:.1f}°C ({c_to_f(nws_max):.0f}°F)")
                # Add NWS as additional ensemble-like member (weighted — add 3x for authority)
                all_members.extend([nws_max] * 3)
        
        if not all_members:
            print("  ⚠️  No forecast data — SKIPPING")
            continue
        
        mean_temp = sum(all_members) / len(all_members)
        std_temp = (sum((t-mean_temp)**2 for t in all_members)/len(all_members))**0.5
        print(f"  Combined: {len(all_members)} members, μ={mean_temp:.1f}°C, σ={std_temp:.1f}°C")
        if unit == "F":
            print(f"  In °F: μ={c_to_f(mean_temp):.1f}°F")
        
        # Convert members to market unit for probability calculation
        if unit == "F":
            members_in_unit = [c_to_f(t) for t in all_members]
        else:
            members_in_unit = all_members
        
        # Build probabilities
        unit_label = f"°{unit}"
        print(f"\n  {'Bucket':<12} {'Fcst':>8} {'Mkt':>8} {'Edge':>8} {'EV':>8} {'Kelly':>8} {'Signal':>8}")
        print(f"  {'─' * 62}")
        
        for m in sorted(group["markets"], key=lambda x: x["bucket_val"]):
            bucket = m["bucket"]
            btype = m["bucket_type"]
            bval = m["bucket_val"]
            bhi = m.get("bucket_hi")
            mp = m["yes_price"] or 0
            
            # Calculate forecast probability using unit-converted members
            n = len(members_in_unit)
            if btype == "exact":
                count = sum(1 for t in members_in_unit if round(t) == bval)
            elif btype == "gte":
                count = sum(1 for t in members_in_unit if round(t) >= bval)
            elif btype == "lte":
                count = sum(1 for t in members_in_unit if round(t) <= bval)
            elif btype == "range" and bhi is not None:
                count = sum(1 for t in members_in_unit if bval <= round(t) <= bhi)
            else:
                count = 0
            fp = count / n
            
            ev = calculate_ev(fp, mp)
            kelly = kelly_size(fp, mp)
            edge = (fp - mp) * 100
            
            signal = ""
            if ev > EV_THRESHOLD and fp > 0.05:
                signal = "🟢 BUY"
            elif ev < -EV_THRESHOLD and mp > 0.05:
                signal = "🔴 SELL"
            
            bucket_display = f"{bucket}{unit_label}"
            print(f"  {bucket_display:<12} {fp*100:>7.1f}% {mp*100:>7.1f}% {edge:>+7.1f}% {ev:>+7.3f} {kelly:>7.2%} {signal}")
            
            if signal:
                all_opportunities.append({
                    "city": city,
                    "date": date,
                    "station": resolved_code,
                    "bucket": bucket,
                    "bucket_type": btype,
                    "bucket_val": bval,
                    "bucket_hi": bhi,
                    "unit": unit,
                    "forecast_prob": round(fp, 4),
                    "market_price": mp,
                    "edge_pct": round(edge, 2),
                    "ev": round(ev, 4),
                    "kelly": kelly,
                    "signal": signal.strip(),
                    "market_id": m["id"],
                    "slug": m["slug"],
                    "condition_id": m["condition_id"],
                    "question": m["question"],
                    "ensemble_members": len(all_members),
                    "forecast_mean": round(mean_temp, 1),
                    "nws_forecast": round(nws_max, 1) if nws_max else None,
                })
    
    # Summary
    print(f"\n\n{'=' * 60}")
    print(f"📊 OPPORTUNITIES: {len(all_opportunities)}")
    print(f"{'=' * 60}")
    
    buys = [o for o in all_opportunities if "BUY" in o["signal"]]
    sells = [o for o in all_opportunities if "SELL" in o["signal"]]
    
    if buys:
        print(f"\n🟢 BUY signals ({len(buys)}):")
        for o in sorted(buys, key=lambda x: x["ev"], reverse=True):
            u = o.get("unit", "C")
            print(f"  {o['city']} {o['date']} {o['bucket']}°{u} — Fcst:{o['forecast_prob']*100:.0f}% Mkt:{o['market_price']*100:.0f}% Edge:{o['edge_pct']:+.0f}% Kelly:{o['kelly']:.1%}")
    
    if sells:
        print(f"\n🔴 SELL signals ({len(sells)}):")
        for o in sorted(sells, key=lambda x: x["ev"]):
            u = o.get("unit", "C")
            print(f"  {o['city']} {o['date']} {o['bucket']}°{u} — Fcst:{o['forecast_prob']*100:.0f}% Mkt:{o['market_price']*100:.0f}% Edge:{o['edge_pct']:+.0f}%")
    
    # Save
    out_file = "/data/workspace/projects/weather-arb/data/opportunities.json"
    with open(out_file, "w") as f:
        json.dump({
            "scan_time": datetime.utcnow().isoformat(),
            "total_markets": total_raw,
            "parsed": len(parsed),
            "opportunities": all_opportunities,
        }, f, indent=2)
    print(f"\n💾 Saved to {out_file}")
    
    return all_opportunities

if __name__ == "__main__":
    scan()
