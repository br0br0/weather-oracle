#!/usr/bin/env python3
"""
Weather Forecast Calibration System
- Pulls historical forecast vs actual data for each station
- Measures bias, MAE, bucket accuracy per station
- Builds calibration adjustments per station+month
- Feeds into autoresearch for continuous improvement
"""

import json
import os
from datetime import datetime, timedelta
from urllib.request import urlopen, Request

DATA_DIR = "/data/workspace/projects/weather-arb/data"
os.makedirs(DATA_DIR, exist_ok=True)

STATIONS = {
    "RKSI": {"name": "Seoul/Incheon", "lat": 37.4602, "lon": 126.4407},
    "LFPG": {"name": "Paris/CDG", "lat": 49.0097, "lon": 2.5479},
    "CYYZ": {"name": "Toronto/Pearson", "lat": 43.6777, "lon": -79.6248},
    "RJTT": {"name": "Tokyo/Haneda", "lat": 35.5494, "lon": 139.7798},
    "SBGR": {"name": "Sao Paulo", "lat": -23.4356, "lon": -46.4731},
    "VHHH": {"name": "Hong Kong", "lat": 22.308, "lon": 113.9185},
    "WSSS": {"name": "Singapore", "lat": 1.3644, "lon": 103.9915},
    # US stations
    "KLGA": {"name": "NYC/LaGuardia", "lat": 40.7772, "lon": -73.8726},
    "KORD": {"name": "Chicago/O'Hare", "lat": 41.9742, "lon": -87.9073},
    "KMIA": {"name": "Miami Intl", "lat": 25.7959, "lon": -80.2870},
    "KDAL": {"name": "Dallas/Love Field", "lat": 32.8471, "lon": -96.8518},
    "KSEA": {"name": "Seattle-Tacoma", "lat": 47.4502, "lon": -122.3088},
    "KATL": {"name": "Atlanta/Hartsfield", "lat": 33.6407, "lon": -84.4277},
}

def get_historical_observed(lat, lon, start_date, end_date):
    """Get observed historical temperatures from Open-Meteo archive"""
    url = (f"https://archive-api.open-meteo.com/v1/archive?"
           f"latitude={lat}&longitude={lon}"
           f"&daily=temperature_2m_max"
           f"&timezone=auto"
           f"&start_date={start_date}&end_date={end_date}")
    try:
        req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        resp = urlopen(req, timeout=30)
        data = json.loads(resp.read())
        daily = data.get("daily", {})
        dates = daily.get("time", [])
        temps = daily.get("temperature_2m_max", [])
        return dict(zip(dates, temps))
    except Exception as e:
        print(f"  Archive error: {e}")
        return {}

def get_forecast_for_date(lat, lon, target_date, lead_days=1):
    """
    Get what the ensemble would have predicted for a date.
    We use past_days to get yesterday's forecast accuracy.
    For proper backtesting, we'd need archived forecasts — Open-Meteo
    has a 'previous_day' API but limited. We'll use the ensemble spread
    as a proxy for uncertainty.
    """
    url = (f"https://ensemble-api.open-meteo.com/v1/ensemble?"
           f"latitude={lat}&longitude={lon}"
           f"&daily=temperature_2m_max"
           f"&timezone=auto"
           f"&start_date={target_date}&end_date={target_date}"
           f"&past_days={lead_days}"
           f"&models=icon_seamless,gfs_seamless")
    try:
        req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        resp = urlopen(req, timeout=15)
        data = json.loads(resp.read())
        daily = data.get("daily", {})
        dates = daily.get("time", [])
        if target_date not in dates:
            return []
        idx = dates.index(target_date)
        members = []
        for key, val in daily.items():
            if "temperature_2m_max" in key and isinstance(val, list) and len(val) > idx:
                members.append(val[idx])
        return members
    except Exception as e:
        print(f"  Ensemble error: {e}")
        return []

def get_deterministic_forecast_history(lat, lon, start_date, end_date):
    """
    Open-Meteo has a 'forecast' endpoint that includes recent past dates
    with their FORECAST values (not observations). This lets us compare
    what was predicted vs what happened.
    """
    # The standard forecast API includes past dates with forecast data
    # We can use the 'previous_day' models to get historical forecasts
    url = (f"https://previous-runs-api.open-meteo.com/v1/forecast?"
           f"latitude={lat}&longitude={lon}"
           f"&daily=temperature_2m_max"
           f"&timezone=auto"
           f"&start_date={start_date}&end_date={end_date}"
           f"&past_days=7")
    try:
        req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        resp = urlopen(req, timeout=15)
        data = json.loads(resp.read())
        daily = data.get("daily", {})
        dates = daily.get("time", [])
        temps = daily.get("temperature_2m_max", [])
        return dict(zip(dates, temps))
    except Exception as e:
        # Fall back to regular forecast with past_days
        return {}

def compute_station_stats(station_code, station_info, days_back=30):
    """Compute forecast accuracy statistics for a station"""
    lat, lon = station_info["lat"], station_info["lon"]
    name = station_info["name"]
    
    end_date = (datetime.utcnow() - timedelta(days=1)).strftime("%Y-%m-%d")
    start_date = (datetime.utcnow() - timedelta(days=days_back)).strftime("%Y-%m-%d")
    
    print(f"\n📍 {name} ({station_code})")
    print(f"   Period: {start_date} to {end_date}")
    
    # Get observed data
    observed = get_historical_observed(lat, lon, start_date, end_date)
    if not observed:
        print(f"   ⚠️ No observed data")
        return None
    
    # Get deterministic forecast history for comparison
    forecast = get_deterministic_forecast_history(lat, lon, start_date, end_date)
    
    # Also get current best-match forecast to compare
    url = (f"https://api.open-meteo.com/v1/forecast?"
           f"latitude={lat}&longitude={lon}"
           f"&daily=temperature_2m_max"
           f"&timezone=auto"
           f"&past_days={days_back}")
    try:
        req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        resp = urlopen(req, timeout=15)
        data = json.loads(resp.read())
        daily = data.get("daily", {})
        forecast_dates = daily.get("time", [])
        forecast_temps = daily.get("temperature_2m_max", [])
        forecast = dict(zip(forecast_dates, forecast_temps))
    except:
        pass
    
    # Compare
    errors = []
    bucket_correct = 0
    bucket_off_by_1 = 0
    bucket_total = 0
    warm_bias_count = 0
    
    for date in sorted(observed.keys()):
        obs_temp = observed[date]
        if obs_temp is None:
            continue
        
        fcst_temp = forecast.get(date)
        if fcst_temp is None:
            continue
        
        error = fcst_temp - obs_temp
        errors.append(error)
        
        if error > 0:
            warm_bias_count += 1
        
        obs_bucket = round(obs_temp)
        fcst_bucket = round(fcst_temp)
        bucket_total += 1
        
        if obs_bucket == fcst_bucket:
            bucket_correct += 1
        elif abs(obs_bucket - fcst_bucket) == 1:
            bucket_off_by_1 += 1
    
    if not errors:
        print(f"   ⚠️ No matching dates for comparison")
        return None
    
    n = len(errors)
    mean_error = sum(errors) / n  # Positive = warm bias
    mae = sum(abs(e) for e in errors) / n
    rmse = (sum(e**2 for e in errors) / n) ** 0.5
    max_error = max(abs(e) for e in errors)
    bucket_acc = bucket_correct / bucket_total * 100 if bucket_total else 0
    bucket_within_1 = (bucket_correct + bucket_off_by_1) / bucket_total * 100 if bucket_total else 0
    warm_pct = warm_bias_count / n * 100
    
    stats = {
        "station": station_code,
        "name": name,
        "n_days": n,
        "mean_error_C": round(mean_error, 2),  # Bias (positive = warm)
        "mae_C": round(mae, 2),
        "rmse_C": round(rmse, 2),
        "max_error_C": round(max_error, 2),
        "bucket_accuracy_pct": round(bucket_acc, 1),
        "bucket_within_1_pct": round(bucket_within_1, 1),
        "warm_bias_pct": round(warm_pct, 1),
        "errors": [round(e, 2) for e in errors],
    }
    
    print(f"   Days compared: {n}")
    print(f"   Bias: {mean_error:+.2f}°C ({'warm' if mean_error > 0 else 'cool'})")
    print(f"   MAE: {mae:.2f}°C | RMSE: {rmse:.2f}°C | Max: {max_error:.2f}°C")
    print(f"   Bucket accuracy: {bucket_acc:.0f}% exact | {bucket_within_1:.0f}% within ±1°C")
    print(f"   Warm bias: {warm_pct:.0f}% of days forecast was warmer than actual")
    
    # Trading recommendation
    if mae > 2.0:
        print(f"   ⛔ DO NOT TRADE — MAE too high ({mae:.1f}°C)")
        stats["tradeable"] = False
    elif mae > 1.5:
        print(f"   ⚠️ CAUTION — MAE borderline ({mae:.1f}°C), use wide Kelly fraction")
        stats["tradeable"] = "caution"
    else:
        print(f"   ✅ TRADEABLE — MAE acceptable ({mae:.1f}°C)")
        stats["tradeable"] = True
    
    return stats

def calibrate_all():
    print("=" * 60)
    print(f"STATION CALIBRATION — {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"Analyzing last 30 days of forecast vs observed")
    print("=" * 60)
    
    all_stats = {}
    for code, info in STATIONS.items():
        stats = compute_station_stats(code, info, days_back=30)
        if stats:
            all_stats[code] = stats
    
    # Summary
    print(f"\n\n{'=' * 60}")
    print("CALIBRATION SUMMARY")
    print(f"{'=' * 60}")
    print(f"\n{'Station':20s} {'Bias':>8} {'MAE':>8} {'Bucket%':>8} {'±1°C%':>8} {'Trade?':>8}")
    print("-" * 60)
    
    for code, s in sorted(all_stats.items(), key=lambda x: x[1]["mae_C"]):
        trade = "✅" if s["tradeable"] == True else "⚠️" if s["tradeable"] == "caution" else "⛔"
        print(f"{s['name']:20s} {s['mean_error_C']:>+7.2f} {s['mae_C']:>7.2f} {s['bucket_accuracy_pct']:>7.1f} {s['bucket_within_1_pct']:>7.1f} {trade:>8}")
    
    # Save calibration data
    out_file = os.path.join(DATA_DIR, "calibration.json")
    with open(out_file, "w") as f:
        json.dump({
            "calibrated_at": datetime.utcnow().isoformat(),
            "days_analyzed": 30,
            "stations": all_stats,
        }, f, indent=2, default=str)
    print(f"\n💾 Saved to {out_file}")
    
    return all_stats

if __name__ == "__main__":
    calibrate_all()
