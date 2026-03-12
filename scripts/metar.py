#!/usr/bin/env python3
"""
METAR Live Feed — real-time airport observations for weather arb
- Pulls METAR data every 5 minutes from NOAA ADDS (free)
- Tracks running daily max temperature per station
- Compares current readings to market odds for intraday edge
- Feeds into paper trading system
"""

import json
import os
from datetime import datetime, timedelta, timezone
from urllib.request import urlopen, Request

DATA_DIR = "/data/workspace/projects/weather-arb/data"
METAR_LOG = os.path.join(DATA_DIR, "metar_log.json")

STATIONS = {
    "RKSI": {"name": "Seoul/Incheon", "tz_offset": 9},
    "LFPG": {"name": "Paris/CDG", "tz_offset": 1},
    "CYYZ": {"name": "Toronto/Pearson", "tz_offset": -5},
    "RJTT": {"name": "Tokyo/Haneda", "tz_offset": 9},
    "SBGR": {"name": "Sao Paulo", "tz_offset": -3},
    "VHHH": {"name": "Hong Kong", "tz_offset": 8},
    "WSSS": {"name": "Singapore", "tz_offset": 8},
    # Add more as we discover new Polymarket cities
    "EGLC": {"name": "London City", "tz_offset": 0},
    "EDDM": {"name": "Munich", "tz_offset": 1},
    "SAEZ": {"name": "Buenos Aires", "tz_offset": -3},
    "VILK": {"name": "Lucknow", "tz_offset": 5.5},
    "ZSPD": {"name": "Shanghai Pudong", "tz_offset": 8},
    "LLBG": {"name": "Tel Aviv", "tz_offset": 2},
    "NZWN": {"name": "Wellington", "tz_offset": 13},
    "LTAC": {"name": "Ankara Esenboga", "tz_offset": 3},
    # US stations
    "KLGA": {"name": "NYC/LaGuardia", "tz_offset": -5},
    "KORD": {"name": "Chicago/O'Hare", "tz_offset": -6},
    "KMIA": {"name": "Miami Intl", "tz_offset": -5},
    "KDAL": {"name": "Dallas/Love Field", "tz_offset": -6},
    "KSEA": {"name": "Seattle-Tacoma", "tz_offset": -8},
    "KATL": {"name": "Atlanta/Hartsfield", "tz_offset": -5},
}


def fetch_metar(station_codes):
    """Fetch current METAR for multiple stations"""
    ids = ",".join(station_codes)
    url = f"https://aviationweather.gov/api/data/metar?ids={ids}&format=json"
    try:
        req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        resp = urlopen(req, timeout=15)
        data = json.loads(resp.read())
        return {obs.get("icaoId", ""): obs for obs in data}
    except Exception as e:
        print(f"METAR fetch error: {e}")
        return {}


def fetch_metar_history(station_code, hours=24):
    """Fetch recent METAR history for daily max calculation"""
    url = (f"https://aviationweather.gov/api/data/metar?"
           f"ids={station_code}&format=json&hours={hours}")
    try:
        req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        resp = urlopen(req, timeout=15)
        data = json.loads(resp.read())
        return data
    except Exception as e:
        print(f"METAR history error ({station_code}): {e}")
        return []


def get_local_date(utc_time_str, tz_offset):
    """Convert UTC time to local date"""
    utc = datetime.fromisoformat(utc_time_str.replace("Z", "+00:00"))
    local = utc + timedelta(hours=tz_offset)
    return local.strftime("%Y-%m-%d"), local.strftime("%H:%M")


def compute_daily_max(station_code, tz_offset):
    """
    Get the running daily max temperature from METAR history.
    This is the KEY edge — we know the current observed max,
    the market may not have priced it in yet.
    """
    obs_list = fetch_metar_history(station_code, hours=24)
    if not obs_list:
        return None, None, []
    
    today = datetime.now(timezone(timedelta(hours=tz_offset))).strftime("%Y-%m-%d")
    
    today_temps = []
    for obs in obs_list:
        temp = obs.get("temp")
        report_time = obs.get("reportTime", "")
        if temp is None or not report_time:
            continue
        
        local_date, local_time = get_local_date(report_time, tz_offset)
        if local_date == today:
            today_temps.append({
                "temp": temp,
                "time_utc": report_time,
                "time_local": local_time,
            })
    
    if not today_temps:
        return today, None, []
    
    max_temp = max(t["temp"] for t in today_temps)
    return today, max_temp, today_temps


def estimate_remaining_heating(current_max, local_hour, station_code):
    """
    Estimate how much more heating is expected today.
    Based on typical diurnal temperature patterns:
    - Peak heating usually occurs 14:00-16:00 local time
    - After peak, temperatures decline
    - If we're past peak, current max IS the daily max
    """
    if local_hour is None:
        return 0, "unknown"
    
    hour = int(local_hour.split(":")[0])
    
    if hour >= 16:
        return 0, "past_peak"
    elif hour >= 14:
        return 0.5, "near_peak"  # Maybe 0.5°C more
    elif hour >= 12:
        return 1.5, "pre_peak"  # Could rise 1-2°C more
    elif hour >= 10:
        return 3.0, "morning"   # Significant heating ahead
    elif hour >= 7:
        return 5.0, "early_morning"  # Major heating ahead
    else:
        return 7.0, "night"  # Can't infer daily max from night temps


def analyze_live():
    """Main analysis: compare live METAR to market expectations"""
    print("=" * 70)
    print(f"METAR LIVE ANALYSIS — {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}")
    print("=" * 70)
    
    # Load market opportunities
    opp_file = os.path.join(DATA_DIR, "opportunities.json")
    if os.path.exists(opp_file):
        with open(opp_file) as f:
            opportunities = json.load(f).get("opportunities", [])
    else:
        opportunities = []
    
    # Group opportunities by station+date
    market_by_station = {}
    for opp in opportunities:
        key = f"{opp['station']}|{opp['date']}"
        if key not in market_by_station:
            market_by_station[key] = []
        market_by_station[key].append(opp)
    
    results = []
    
    for code, stn_info in STATIONS.items():
        tz = stn_info["tz_offset"]
        name = stn_info["name"]
        
        today, current_max, readings = compute_daily_max(code, tz)
        if current_max is None:
            continue
        
        # Get latest reading time
        if readings:
            latest = max(readings, key=lambda x: x["time_utc"])
            latest_local = latest["time_local"]
        else:
            latest_local = None
        
        remaining, phase = estimate_remaining_heating(current_max, latest_local, code)
        estimated_max = current_max + remaining
        
        print(f"\n📍 {name} ({code}) — {today}")
        print(f"   Current max: {current_max}°C (as of {latest_local} local)")
        print(f"   Phase: {phase} | Est. remaining heating: +{remaining}°C")
        print(f"   Estimated daily max: {estimated_max:.1f}°C → bucket: {round(estimated_max)}°C")
        
        # Check against market opportunities
        key = f"{code}|{today}"
        if key in market_by_station:
            print(f"   📊 Market opportunities:")
            for opp in market_by_station[key]:
                signal = opp.get("signal", "")
                bucket = opp.get("bucket", "?")
                mp = opp.get("market_price", 0)
                fp = opp.get("forecast_prob", 0)
                
                # METAR-informed probability
                bucket_val = opp.get("bucket_val", 0)
                bucket_type = opp.get("bucket_type", "exact")
                
                # Can we already determine the outcome?
                if bucket_type == "exact":
                    if current_max > bucket_val + 0.5 and phase in ("past_peak", "near_peak"):
                        metar_verdict = f"❌ Already past {bucket_val}°C"
                    elif round(estimated_max) == bucket_val:
                        metar_verdict = f"🟢 On track for {bucket_val}°C"
                    else:
                        metar_verdict = f"⚪ Est max {estimated_max:.1f}°C"
                elif bucket_type == "gte":
                    if current_max >= bucket_val:
                        metar_verdict = f"✅ ALREADY HIT — current {current_max}°C >= {bucket_val}°C"
                    elif estimated_max >= bucket_val:
                        metar_verdict = f"🟢 Likely to hit"
                    else:
                        metar_verdict = f"❌ Unlikely — est max {estimated_max:.1f}°C"
                elif bucket_type == "lte":
                    if current_max > bucket_val and phase in ("past_peak", "near_peak"):
                        metar_verdict = f"❌ Already exceeded {bucket_val}°C"
                    elif estimated_max <= bucket_val:
                        metar_verdict = f"🟢 Should stay under"
                    else:
                        metar_verdict = f"⚠️ Borderline"
                else:
                    metar_verdict = "?"
                
                print(f"      {signal} {bucket}°C @ {mp*100:.1f}% | METAR: {metar_verdict}")
        
        result = {
            "station": code,
            "name": name,
            "date": today,
            "current_max": current_max,
            "latest_local": latest_local,
            "phase": phase,
            "remaining_heating": remaining,
            "estimated_max": round(estimated_max, 1),
            "estimated_bucket": round(estimated_max),
            "readings_count": len(readings),
        }
        results.append(result)
    
    # METAR-vs-forecast comparison for paper trades
    trades_file = os.path.join(DATA_DIR, "paper_trades.json")
    if os.path.exists(trades_file):
        with open(trades_file) as f:
            trade_data = json.load(f)
        
        today_str = datetime.utcnow().strftime("%Y-%m-%d")
        active = [t for t in trade_data.get("trades", []) if t["date"] == today_str and not t["resolved"]]
        
        if active:
            print(f"\n\n{'=' * 70}")
            print(f"📋 ACTIVE PAPER TRADES vs METAR")
            print(f"{'=' * 70}")
            
            for t in active:
                station = t["station"]
                # Find matching METAR result
                metar = next((r for r in results if r["station"] == station), None)
                if metar:
                    est_bucket = metar["estimated_bucket"]
                    bval = t["bucket_val"]
                    btype = t["bucket_type"]
                    
                    if btype == "exact":
                        looking_good = est_bucket == bval
                    elif btype == "gte":
                        looking_good = metar["current_max"] >= bval or metar["estimated_max"] >= bval
                    elif btype == "lte":
                        looking_good = metar["estimated_max"] <= bval
                    else:
                        looking_good = None
                    
                    emoji = "🟢" if looking_good else "🔴" if looking_good == False else "⚪"
                    print(f"\n   {emoji} {t['city']} {t['bucket']} (stake: ${t['stake']:.2f})")
                    print(f"      METAR: current max {metar['current_max']}°C, est max {metar['estimated_max']}°C (bucket {est_bucket}°C)")
                    print(f"      Forecast was: {t['ensemble_mean_corrected']}°C | Market: {t['market_price']*100:.1f}%")
                    
                    if metar["phase"] in ("past_peak", "near_peak"):
                        if looking_good:
                            print(f"      ✅ HIGH CONFIDENCE WIN — past peak heating")
                        else:
                            print(f"      ❌ LIKELY LOSS — past peak, won't reach target")
    
    # Save METAR snapshot
    snapshot_file = os.path.join(DATA_DIR, f"metar_snapshot_{datetime.utcnow().strftime('%Y%m%d_%H%M')}.json")
    with open(snapshot_file, "w") as f:
        json.dump({
            "timestamp": datetime.utcnow().isoformat(),
            "stations": results,
        }, f, indent=2)
    
    print(f"\n💾 Snapshot saved")
    return results


if __name__ == "__main__":
    analyze_live()
