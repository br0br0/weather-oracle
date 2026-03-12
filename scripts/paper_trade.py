#!/usr/bin/env python3
"""
Paper Trading System — simulates trades using calibrated scanner
Tracks all predictions, compares to actuals, computes P&L
"""

import json
import os
from datetime import datetime, timedelta
from urllib.request import urlopen, Request

DATA_DIR = "/data/workspace/projects/weather-arb/data"
TRADES_FILE = os.path.join(DATA_DIR, "paper_trades.json")
CALIBRATION_FILE = os.path.join(DATA_DIR, "calibration.json")

# ============================================================
# CONFIG
# ============================================================
BANKROLL = 100.0           # Paper bankroll
MAX_KELLY = 0.15           # Max 15% of bankroll per trade
KELLY_FRACTION = 0.25      # Quarter Kelly
MIN_EV = 0.03              # 3% minimum EV to trade
MIN_FORECAST_PROB = 0.10   # Don't bet on <10% probability events
MAX_POSITION_TOTAL = 0.30  # Max 30% deployed at once
ENSEMBLE_MODELS = ["icon_seamless", "gfs_seamless"]

# Early exit config
EARLY_EXIT_PRICE = 0.45    # If market price reaches 45¢+, mark for early exit
EARLY_EXIT_SELL_PRICE = 0.45  # Simulated sell price (conservative)

# Station-specific overrides from calibration
STATION_CONFIG = {
    "RKSI": {"tradeable": False, "reason": "3.3°C MAE, 10% bucket accuracy"},
    "LFPG": {"tradeable": True, "bias_adj": -0.18, "kelly_mult": 1.0},   # Best station
    "CYYZ": {"tradeable": True, "bias_adj": -1.19, "kelly_mult": 0.5},   # Caution, half Kelly
    "RJTT": {"tradeable": True, "bias_adj": +0.96, "kelly_mult": 0.75},  # Cool bias
    "SBGR": {"tradeable": True, "bias_adj": -0.45, "kelly_mult": 0.8},
    "VHHH": {"tradeable": True, "bias_adj": -0.77, "kelly_mult": 0.8},
    "WSSS": {"tradeable": True, "bias_adj": -0.38, "kelly_mult": 0.8},
    # US stations — calibrated 2026-03-12
    "KLGA": {"tradeable": False, "reason": "2.1°C MAE, 7% bucket accuracy"},
    "KORD": {"tradeable": True, "bias_adj": -1.08, "kelly_mult": 0.6},   # Warm bias, decent
    "KMIA": {"tradeable": True, "bias_adj": +0.02, "kelly_mult": 1.0},   # Excellent — 0.6°C MAE
    "KDAL": {"tradeable": True, "bias_adj": -1.05, "kelly_mult": 0.6},   # Warm bias
    "KSEA": {"tradeable": True, "bias_adj": +0.40, "kelly_mult": 0.9},   # Good — 0.8°C MAE
    "KATL": {"tradeable": True, "bias_adj": -0.38, "kelly_mult": 0.8},   # Good — 0.9°C MAE
}

KNOWN_STATIONS = {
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

import re
from urllib.request import urlopen, Request

def fetch_weather_markets():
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
        except:
            break
    return all_markets

def parse_market(market):
    q = market.get("question", "")
    desc = market.get("description", "")
    
    city_match = re.search(r"temperature in (\w[\w\s]*?) (?:be|on)", q)
    city = city_match.group(1).strip() if city_match else None
    
    date_match = re.search(r"on (January|February|March|April|May|June|July|August|September|October|November|December) (\d+)", q)
    if date_match:
        month_str, day = date_match.group(1), int(date_match.group(2))
        months = {"January":1,"February":2,"March":3,"April":4,"May":5,"June":6,
                  "July":7,"August":8,"September":9,"October":10,"November":11,"December":12}
        month = months.get(month_str, 3)
        date = f"2026-{month:02d}-{day:02d}"
    else:
        date = None
    
    unit = "F" if "°F" in q else "C"
    
    temp_ge = re.search(r"(\d+)°[CF] or higher", q)
    temp_le = re.search(r"(\d+)°[CF] or (?:below|lower)", q)
    temp_range = re.search(r"between (\d+)-(\d+)°[CF]", q)
    temp_ex = re.search(r"be (\d+)°[CF](?! or)", q)
    
    if temp_range:
        bucket_val, bucket_type = int(temp_range.group(1)), "range"
        bucket_hi = int(temp_range.group(2))
    elif temp_ge:
        bucket_val, bucket_type = int(temp_ge.group(1)), "gte"
        bucket_hi = None
    elif temp_le:
        bucket_val, bucket_type = int(temp_le.group(1)), "lte"
        bucket_hi = None
    elif temp_ex:
        bucket_val, bucket_type = int(temp_ex.group(1)), "exact"
        bucket_hi = None
    else:
        bucket_val, bucket_type, bucket_hi = None, None, None
    
    wunder = re.search(r"wunderground\.com/history/daily/\w+/[\w-]+/(\w+)", desc)
    station_code = wunder.group(1) if wunder else None
    
    prices = market.get("outcomePrices", "[]")
    if isinstance(prices, str):
        prices = json.loads(prices)
    yes_price = float(prices[0]) if prices else None
    
    return {
        "id": market.get("id"),
        "question": q,
        "city": city,
        "date": date,
        "bucket_val": bucket_val,
        "bucket_type": bucket_type,
        "bucket_hi": bucket_hi,
        "unit": unit,
        "station_code": station_code,
        "yes_price": yes_price,
        "slug": market.get("slug", ""),
        "condition_id": market.get("conditionId", ""),
    }

def get_ensemble(lat, lon, date, model):
    today = datetime.utcnow().strftime("%Y-%m-%d")
    target = datetime.strptime(date, "%Y-%m-%d")
    days_ahead = (target - datetime.strptime(today, "%Y-%m-%d")).days + 1
    if days_ahead < 1 or days_ahead > 15:
        return []
    
    url = (f"https://ensemble-api.open-meteo.com/v1/ensemble?"
           f"latitude={lat}&longitude={lon}&daily=temperature_2m_max"
           f"&timezone=auto&forecast_days={days_ahead}&models={model}")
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
    except:
        return []

def apply_bias_correction(members, station_code):
    """Apply station-specific bias correction to ensemble members"""
    config = STATION_CONFIG.get(station_code, {})
    bias_adj = config.get("bias_adj", 0)
    if bias_adj != 0:
        return [t + bias_adj for t in members]
    return members

def calculate_ev(fp, mp):
    return fp - mp

def kelly_size(fp, mp, station_code):
    if mp <= 0 or mp >= 1 or fp <= 0:
        return 0
    b = (1 / mp) - 1
    q = 1 - fp
    f = (fp * b - q) / b
    f = max(0, f)
    f *= KELLY_FRACTION
    
    # Station-specific Kelly multiplier
    config = STATION_CONFIG.get(station_code, {})
    f *= config.get("kelly_mult", 0.5)  # Default conservative for unknown stations
    
    return min(f, MAX_KELLY)

def load_trades():
    if os.path.exists(TRADES_FILE):
        with open(TRADES_FILE) as f:
            return json.load(f)
    return {"bankroll": BANKROLL, "trades": [], "resolved": [], "stats": {}}

def save_trades(data):
    with open(TRADES_FILE, "w") as f:
        json.dump(data, f, indent=2)

def generate_trades():
    """Scan markets and generate paper trades"""
    print("=" * 60)
    print(f"PAPER TRADING SCANNER — {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}")
    print("=" * 60)
    
    markets = fetch_weather_markets()
    today = datetime.utcnow().strftime("%Y-%m-%d")
    tomorrow = (datetime.utcnow() + timedelta(days=1)).strftime("%Y-%m-%d")
    
    parsed = []
    for m in markets:
        p = parse_market(m)
        if (p["city"] and p["date"] and p["bucket_val"] is not None
            and p["date"] >= today):
            parsed.append(p)
    
    # Group by city+date
    groups = {}
    for p in parsed:
        key = f"{p['station_code']}|{p['date']}"
        if p["station_code"] and key not in groups:
            groups[key] = {"station": p["station_code"], "date": p["date"], 
                          "city": p["city"], "markets": []}
        if p["station_code"]:
            groups[key]["markets"].append(p)
    
    trades = []
    trade_data = load_trades()
    bankroll = trade_data["bankroll"]
    deployed = sum(t.get("stake", 0) for t in trade_data["trades"] if not t.get("resolved"))
    available = bankroll * MAX_POSITION_TOTAL - deployed
    
    print(f"\nBankroll: ${bankroll:.2f} | Deployed: ${deployed:.2f} | Available: ${available:.2f}")
    
    for key, group in sorted(groups.items()):
        station = group["station"]
        date = group["date"]
        city = group["city"]
        
        config = STATION_CONFIG.get(station, {})
        if config.get("tradeable") == False:
            continue
        
        if station not in KNOWN_STATIONS:
            continue
        
        stn = KNOWN_STATIONS[station]
        
        # Get ensemble
        all_members = []
        for model in ENSEMBLE_MODELS:
            members = get_ensemble(stn["lat"], stn["lon"], date, model)
            all_members.extend(members)
        
        if not all_members:
            continue
        
        # Apply bias correction
        corrected = apply_bias_correction(all_members, station)
        mean_temp = sum(corrected) / len(corrected)
        
        print(f"\n📍 {city} ({station}) — {date}")
        print(f"   Raw μ={sum(all_members)/len(all_members):.1f}°C → Corrected μ={mean_temp:.1f}°C ({len(corrected)} members)")
        
        for m in sorted(group["markets"], key=lambda x: x["bucket_val"]):
            bval = m["bucket_val"]
            btype = m["bucket_type"]
            mp = m["yes_price"] or 0
            
            n = len(corrected)
            if btype == "exact":
                count = sum(1 for t in corrected if round(t) == bval)
            elif btype == "gte":
                count = sum(1 for t in corrected if round(t) >= bval)
            elif btype == "lte":
                count = sum(1 for t in corrected if round(t) <= bval)
            else:
                count = 0
            fp = count / n
            
            ev = calculate_ev(fp, mp)
            kelly = kelly_size(fp, mp, station)
            
            if ev > MIN_EV and fp > MIN_FORECAST_PROB and kelly > 0:
                stake = min(kelly * bankroll, available)
                if stake < 0.50:  # Minimum trade size
                    continue
                
                # Expected payout
                payout = stake / mp if mp > 0 else 0
                expected_profit = stake * ev / mp if mp > 0 else 0
                
                bucket_str = f"{'>=' if btype == 'gte' else '<=' if btype == 'lte' else ''}{bval}°C"
                
                trade = {
                    "id": f"{station}_{date}_{bval}_{btype}",
                    "timestamp": datetime.utcnow().isoformat(),
                    "city": city,
                    "station": station,
                    "date": date,
                    "bucket": bucket_str,
                    "bucket_val": bval,
                    "bucket_type": btype,
                    "forecast_prob": round(fp, 4),
                    "market_price": mp,
                    "ev": round(ev, 4),
                    "kelly": round(kelly, 4),
                    "stake": round(stake, 2),
                    "potential_payout": round(payout, 2),
                    "expected_profit": round(expected_profit, 2),
                    "ensemble_mean_raw": round(sum(all_members)/len(all_members), 1),
                    "ensemble_mean_corrected": round(mean_temp, 1),
                    "ensemble_members": len(corrected),
                    "bias_adjustment": config.get("bias_adj", 0),
                    "kelly_mult": config.get("kelly_mult", 0.5),
                    "resolved": False,
                    "actual_temp": None,
                    "outcome": None,
                    "pnl": None,
                    "market_id": m["id"],
                    "question": m["question"],
                }
                
                trades.append(trade)
                available -= stake
                
                print(f"   🎯 BUY {bucket_str} @ ${mp:.3f}")
                print(f"      Fcst: {fp*100:.0f}% | EV: {ev*100:+.1f}% | Kelly: {kelly:.2%} | Stake: ${stake:.2f}")
    
    # Save trades
    if trades:
        # Check for duplicates
        existing_ids = {t["id"] for t in trade_data["trades"]}
        new_trades = [t for t in trades if t["id"] not in existing_ids]
        trade_data["trades"].extend(new_trades)
        save_trades(trade_data)
        
        print(f"\n{'=' * 60}")
        print(f"📋 PAPER TRADES PLACED: {len(new_trades)} new ({len(trades)} total signals)")
        total_stake = sum(t["stake"] for t in new_trades)
        print(f"   Total staked: ${total_stake:.2f}")
        print(f"   Remaining available: ${available:.2f}")
        print(f"{'=' * 60}")
    else:
        print(f"\n   No trades meet criteria.")
    
    return trades

def check_early_exits():
    """Check active trades for early exit opportunities (market price >= 45¢)"""
    trade_data = load_trades()
    today = datetime.utcnow().strftime("%Y-%m-%d")
    exits = []
    
    for trade in trade_data["trades"]:
        if trade["resolved"] or trade.get("early_exit"):
            continue
        if trade["date"] < today:
            continue  # Will be resolved normally
        
        # Re-fetch current market price
        market_id = trade.get("market_id")
        if not market_id:
            continue
        
        url = f"https://gamma-api.polymarket.com/markets/{market_id}"
        req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        try:
            resp = urlopen(req, timeout=10)
            mkt = json.loads(resp.read())
            prices = mkt.get("outcomePrices", "[]")
            if isinstance(prices, str):
                prices = json.loads(prices)
            current_price = float(prices[0]) if prices else None
        except:
            continue
        
        if current_price is None:
            continue
        
        if current_price >= EARLY_EXIT_PRICE:
            # Mark for early exit
            sell_price = current_price
            shares = trade["stake"] / trade["market_price"]  # shares bought
            exit_pnl = round(shares * sell_price - trade["stake"], 2)
            
            trade["early_exit"] = True
            trade["early_exit_price"] = sell_price
            trade["early_exit_time"] = datetime.utcnow().isoformat()
            trade["early_exit_pnl"] = exit_pnl
            trade["resolved"] = True
            trade["outcome"] = "EARLY_EXIT"
            trade["pnl"] = exit_pnl
            
            trade_data["bankroll"] += exit_pnl
            
            exits.append(trade)
            print(f"  💰 EARLY EXIT: {trade['city']} {trade['date']} {trade['bucket']}")
            print(f"     Bought @ {trade['market_price']*100:.1f}¢ → Sell @ {sell_price*100:.1f}¢ | P&L: ${exit_pnl:+.2f}")
    
    if exits:
        save_trades(trade_data)
        print(f"\n  📊 {len(exits)} early exits executed")
        
        # Early exit stats
        all_exits = [t for t in trade_data["trades"] if t.get("early_exit")]
        exit_pnl = sum(t.get("early_exit_pnl", 0) for t in all_exits)
        print(f"  📊 Total early exits: {len(all_exits)} | Cumulative P&L: ${exit_pnl:+.2f}")
    else:
        print("  No early exit opportunities found.")
    
    return exits

def resolve_trades():
    """Check actual temperatures and resolve paper trades"""
    trade_data = load_trades()
    resolved_count = 0
    
    for trade in trade_data["trades"]:
        if trade["resolved"]:
            continue
        
        date = trade["date"]
        station = trade["station"]
        
        # Only resolve if date has passed
        if date >= datetime.utcnow().strftime("%Y-%m-%d"):
            continue
        
        # Get actual temperature
        stn = KNOWN_STATIONS.get(station)
        if not stn:
            continue
        
        url = (f"https://api.open-meteo.com/v1/forecast?"
               f"latitude={stn['lat']}&longitude={stn['lon']}"
               f"&daily=temperature_2m_max&timezone=auto"
               f"&start_date={date}&end_date={date}")
        try:
            req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
            resp = urlopen(req, timeout=10)
            data = json.loads(resp.read())
            actual = data["daily"]["temperature_2m_max"][0]
        except:
            continue
        
        if actual is None:
            continue
        
        trade["actual_temp"] = actual
        trade_unit = trade.get("unit", "C")
        
        # Convert actual temp to market unit for bucket comparison
        if trade_unit == "F":
            actual_in_unit = actual * 9/5 + 32
        else:
            actual_in_unit = actual
        actual_bucket = round(actual_in_unit)
        
        bval = trade["bucket_val"]
        btype = trade["bucket_type"]
        bhi = trade.get("bucket_hi")
        
        if btype == "exact":
            won = actual_bucket == bval
        elif btype == "gte":
            won = actual_bucket >= bval
        elif btype == "lte":
            won = actual_bucket <= bval
        elif btype == "range" and bhi is not None:
            won = bval <= actual_bucket <= bhi
        else:
            won = False
        
        trade["resolved"] = True
        trade["outcome"] = "WIN" if won else "LOSS"
        
        if won:
            trade["pnl"] = round(trade["potential_payout"] - trade["stake"], 2)
        else:
            trade["pnl"] = -trade["stake"]
        
        trade_data["bankroll"] += trade["pnl"]
        resolved_count += 1
        
        unit_sym = f"°{trade_unit}"
        emoji = "✅" if won else "❌"
        print(f"{emoji} {trade['city']} {trade['date']} {trade['bucket']}: "
              f"Actual={actual_in_unit:.0f}{unit_sym} (bucket {actual_bucket}{unit_sym}) → {trade['outcome']} "
              f"P&L: ${trade['pnl']:+.2f}")
    
    if resolved_count:
        save_trades(trade_data)
        
        # Compute stats
        resolved = [t for t in trade_data["trades"] if t["resolved"]]
        wins = sum(1 for t in resolved if t["outcome"] == "WIN")
        early_exits = sum(1 for t in resolved if t.get("early_exit"))
        total_pnl = sum(t["pnl"] for t in resolved)
        early_pnl = sum(t["pnl"] for t in resolved if t.get("early_exit"))
        
        print(f"\n📊 Running stats: {wins}/{len(resolved)} wins ({wins/len(resolved)*100:.0f}%) | P&L: ${total_pnl:+.2f} | Bankroll: ${trade_data['bankroll']:.2f}")
        if early_exits:
            print(f"   Early exits: {early_exits} | Early exit P&L: ${early_pnl:+.2f}")
    else:
        print("No trades to resolve yet.")
    
    return trade_data

if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == "resolve":
        resolve_trades()
    elif len(sys.argv) > 1 and sys.argv[1] == "exits":
        check_early_exits()
    else:
        generate_trades()
