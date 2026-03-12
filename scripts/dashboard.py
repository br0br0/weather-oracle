#!/usr/bin/env python3
"""
╔══════════════════════════════════════════════════════════════╗
║  WEATHER ARB TERMINAL DASHBOARD                    br0br0   ║
║  Bloomberg terminal meets hacker aesthetic                   ║
╚══════════════════════════════════════════════════════════════╝
"""

import json
import os
import sys
import argparse
from datetime import datetime, timedelta
from collections import defaultdict
from pathlib import Path

try:
    from rich.console import Console
    from rich.table import Table
    from rich.panel import Panel
    from rich.layout import Layout
    from rich.columns import Columns
    from rich.text import Text
    from rich import box
    from rich.align import Align
    HAS_RICH = True
except ImportError:
    HAS_RICH = False

# ── Paths ────────────────────────────────────────────────────
BASE = Path(__file__).resolve().parent.parent
DATA = BASE / "data"
TRADES_FILE = DATA / "paper_trades.json"
CALIBRATION_FILE = DATA / "calibration.json"
OPPORTUNITIES_FILE = DATA / "opportunities.json"

# ── Colors ───────────────────────────────────────────────────
GREEN = "green"
RED = "red"
CYAN = "cyan"
YELLOW = "yellow"
DIM = "dim"
BOLD = "bold"
WHITE = "white"


def load_json(path):
    if not path.exists():
        return None
    with open(path) as f:
        return json.load(f)


def pnl_color(val):
    if val > 0:
        return GREEN
    elif val < 0:
        return RED
    return DIM


def pnl_str(val, prefix="$"):
    sign = "+" if val > 0 else ""
    return f"{sign}{prefix}{val:.2f}"


def pct_str(val):
    sign = "+" if val > 0 else ""
    return f"{sign}{val:.1f}%"


def spark_bar(val, max_val, width=12):
    """Mini histogram bar using block chars."""
    if max_val == 0:
        return ""
    ratio = abs(val) / max_val
    filled = int(ratio * width)
    if val >= 0:
        return f"[green]{'█' * filled}{'░' * (width - filled)}[/green]"
    else:
        return f"[red]{'█' * filled}{'░' * (width - filled)}[/red]"


class WeatherArbDashboard:
    def __init__(self):
        self.console = Console(width=120)
        self.trades_data = load_json(TRADES_FILE)
        self.calibration = load_json(CALIBRATION_FILE)
        self.opportunities = load_json(OPPORTUNITIES_FILE)

        self.trades = self.trades_data.get("trades", []) if self.trades_data else []
        self.starting_bankroll = self.trades_data.get("bankroll", 100.0) if self.trades_data else 100.0

    def _compute_stats(self):
        resolved = [t for t in self.trades if t.get("resolved")]
        pending = [t for t in self.trades if not t.get("resolved")]

        wins = [t for t in resolved if t.get("outcome") == "win"]
        losses = [t for t in resolved if t.get("outcome") == "loss"]

        total_pnl = sum(t.get("pnl", 0) or 0 for t in resolved)
        total_staked = sum(t.get("stake", 0) or 0 for t in resolved)
        pending_staked = sum(t.get("stake", 0) or 0 for t in pending)

        current_bankroll = self.starting_bankroll + total_pnl
        roi = (total_pnl / self.starting_bankroll * 100) if self.starting_bankroll else 0
        yld = (total_pnl / total_staked * 100) if total_staked else 0
        win_rate = (len(wins) / len(resolved) * 100) if resolved else 0

        # Max drawdown
        running = self.starting_bankroll
        peak = running
        max_dd = 0
        for t in sorted(resolved, key=lambda x: x.get("timestamp", "")):
            running += t.get("pnl", 0) or 0
            peak = max(peak, running)
            dd = (peak - running) / peak * 100
            max_dd = max(max_dd, dd)

        return {
            "starting": self.starting_bankroll,
            "current": current_bankroll,
            "total_pnl": total_pnl,
            "roi": roi,
            "yield": yld,
            "total_staked": total_staked,
            "pending_staked": pending_staked,
            "wins": len(wins),
            "losses": len(losses),
            "win_rate": win_rate,
            "max_dd": max_dd,
            "pending": len(pending),
            "resolved": resolved,
            "pending_trades": pending,
        }

    def render_header(self):
        now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
        header = Text()
        header.append("  ⛅ WEATHER ARB ", style="bold cyan")
        header.append("│ ", style="dim")
        header.append("PAPER TRADING DASHBOARD", style="bold white")
        header.append("  │  ", style="dim")
        header.append(f"🕐 {now}", style="dim yellow")
        header.append("  │  ", style="dim")
        header.append("br0br0", style="bold magenta")
        self.console.print(Panel(header, border_style="cyan", box=box.DOUBLE))

    def render_performance(self, stats):
        table = Table(
            show_header=False,
            box=box.SIMPLE_HEAVY,
            border_style="cyan",
            padding=(0, 2),
            expand=True,
        )
        table.add_column("Label", style="dim", ratio=1)
        table.add_column("Value", style="bold", ratio=1)
        table.add_column("Label", style="dim", ratio=1)
        table.add_column("Value", style="bold", ratio=1)
        table.add_column("Label", style="dim", ratio=1)
        table.add_column("Value", style="bold", ratio=1)

        pnl_s = pnl_str(stats["total_pnl"])
        pnl_c = pnl_color(stats["total_pnl"])
        roi_s = pct_str(stats["roi"])
        roi_c = pnl_color(stats["roi"])
        yld_s = pct_str(stats["yield"])
        yld_c = pnl_color(stats["yield"])

        table.add_row(
            "Starting Bankroll", f"[white]${stats['starting']:.2f}[/white]",
            "ROI", f"[{roi_c}]{roi_s}[/{roi_c}]",
            "Record", f"[white]{stats['wins']}W - {stats['losses']}L[/white]",
        )
        table.add_row(
            "Current Bankroll", f"[{pnl_c}]${stats['current']:.2f}[/{pnl_c}]",
            "Yield", f"[{yld_c}]{yld_s}[/{yld_c}]",
            "Win Rate", f"[white]{stats['win_rate']:.1f}%[/white]",
        )
        table.add_row(
            "Total P&L", f"[{pnl_c}]{pnl_s}[/{pnl_c}]",
            "Total Staked", f"[white]${stats['total_staked']:.2f}[/white]",
            "Max Drawdown", f"[yellow]{stats['max_dd']:.1f}%[/yellow]",
        )
        table.add_row(
            "", "",
            "Pending Staked", f"[yellow]${stats['pending_staked']:.2f}[/yellow]",
            "Pending Bets", f"[yellow]{stats['pending']}[/yellow]",
        )

        self.console.print(Panel(
            table,
            title="[bold cyan]📊 PERFORMANCE SUMMARY[/bold cyan]",
            border_style="cyan",
            box=box.ROUNDED,
        ))

    def render_equity_curve(self, stats):
        resolved = stats["resolved"]
        if not resolved:
            # Show pending state
            chart_lines = []
            width = 80
            height = 10
            baseline = height // 2
            for row in range(height):
                line = ""
                for col in range(width):
                    if row == baseline:
                        line += "·"
                    elif col == 0:
                        line += "│"
                    else:
                        line += " "
                chart_lines.append(line)

            # Add baseline label
            chart_lines[baseline] = f"${stats['starting']:.0f}" + " " + "·" * (width - 5)
            chart_text = Text()
            chart_text.append("  No resolved trades yet — all bets pending\n\n", style="dim yellow")
            for line in chart_lines:
                chart_text.append(f"  {line}\n", style="dim")
            self.console.print(Panel(
                chart_text,
                title="[bold cyan]📈 EQUITY CURVE[/bold cyan]",
                border_style="cyan",
                box=box.ROUNDED,
            ))
            return

        # Build equity series
        sorted_trades = sorted(resolved, key=lambda x: x.get("timestamp", ""))
        equity = [stats["starting"]]
        labels = ["START"]
        outcomes = [None]
        for t in sorted_trades:
            equity.append(equity[-1] + (t.get("pnl", 0) or 0))
            labels.append(t.get("city", "?")[:3])
            outcomes.append(t.get("outcome"))

        # ASCII chart
        height = 12
        width = min(len(equity), 60)

        if len(equity) > width:
            step = len(equity) / width
            sampled_idx = [int(i * step) for i in range(width)]
            equity_s = [equity[i] for i in sampled_idx]
            outcomes_s = [outcomes[i] for i in sampled_idx]
        else:
            equity_s = equity
            outcomes_s = outcomes

        mn = min(equity_s) - 1
        mx = max(equity_s) + 1
        rng = mx - mn if mx != mn else 1

        chart_text = Text()
        for row in range(height, -1, -1):
            val = mn + (row / height) * rng
            label = f"${val:>7.1f} │"
            chart_text.append(f"  {label}", style="dim")
            for col in range(len(equity_s)):
                mapped = int((equity_s[col] - mn) / rng * height)
                baseline_mapped = int((stats["starting"] - mn) / rng * height)
                if mapped == row:
                    oc = outcomes_s[col]
                    if oc == "win":
                        chart_text.append("●", style="bold green")
                    elif oc == "loss":
                        chart_text.append("●", style="bold red")
                    else:
                        chart_text.append("◆", style="bold cyan")
                elif baseline_mapped == row:
                    chart_text.append("·", style="dim yellow")
                else:
                    chart_text.append(" ")
            chart_text.append("\n")

        # X-axis
        chart_text.append("          └" + "─" * len(equity_s) + "\n", style="dim")

        self.console.print(Panel(
            chart_text,
            title="[bold cyan]📈 EQUITY CURVE[/bold cyan]",
            subtitle=f"[dim]● = trade result  · = baseline ${stats['starting']:.0f}[/dim]",
            border_style="cyan",
            box=box.ROUNDED,
        ))

    def render_daily_breakdown(self, stats):
        all_trades = stats["resolved"] + stats["pending_trades"]
        if not all_trades:
            self.console.print(Panel("[dim]No trades yet[/dim]",
                                     title="[bold cyan]📅 DAILY BREAKDOWN[/bold cyan]",
                                     border_style="cyan"))
            return

        daily = defaultdict(lambda: {"bets": 0, "wins": 0, "losses": 0, "staked": 0, "pnl": 0, "pending": 0})
        for t in all_trades:
            d = t.get("date", t.get("timestamp", "")[:10])
            daily[d]["bets"] += 1
            daily[d]["staked"] += t.get("stake", 0) or 0
            if t.get("resolved"):
                if t.get("outcome") == "win":
                    daily[d]["wins"] += 1
                else:
                    daily[d]["losses"] += 1
                daily[d]["pnl"] += t.get("pnl", 0) or 0
            else:
                daily[d]["pending"] += 1

        table = Table(
            box=box.SIMPLE_HEAVY,
            border_style="cyan",
            header_style="bold cyan",
            expand=True,
        )
        table.add_column("Date", style="white")
        table.add_column("# Bets", justify="center")
        table.add_column("W", justify="center", style="green")
        table.add_column("L", justify="center", style="red")
        table.add_column("Pend", justify="center", style="yellow")
        table.add_column("Staked", justify="right")
        table.add_column("P&L", justify="right")
        table.add_column("Balance", justify="right")
        table.add_column("Distribution", justify="left")

        max_abs_pnl = max(abs(v["pnl"]) for v in daily.values()) if daily else 1
        running = stats["starting"]

        for d in sorted(daily.keys()):
            v = daily[d]
            running += v["pnl"]
            pc = pnl_color(v["pnl"])
            bar = spark_bar(v["pnl"], max_abs_pnl) if v["pnl"] != 0 else "[dim]  ─ pending ─[/dim]"

            table.add_row(
                d,
                str(v["bets"]),
                str(v["wins"]) if v["wins"] else "-",
                str(v["losses"]) if v["losses"] else "-",
                str(v["pending"]) if v["pending"] else "-",
                f"${v['staked']:.2f}",
                f"[{pc}]{pnl_str(v['pnl'])}[/{pc}]" if v["pnl"] != 0 else "[dim]pending[/dim]",
                f"${running:.2f}",
                bar,
            )

        self.console.print(Panel(
            table,
            title="[bold cyan]📅 DAILY BREAKDOWN[/bold cyan]",
            border_style="cyan",
            box=box.ROUNDED,
        ))

    def render_recent_trades(self):
        if not self.trades:
            return

        table = Table(
            box=box.SIMPLE_HEAVY,
            border_style="cyan",
            header_style="bold cyan",
            expand=True,
        )
        table.add_column("Date", style="white", max_width=10)
        table.add_column("City", style="white")
        table.add_column("Bucket", style="white")
        table.add_column("Fcst", justify="right", style="cyan")
        table.add_column("Mkt", justify="right", style="yellow")
        table.add_column("Edge", justify="right")
        table.add_column("Stake", justify="right")
        table.add_column("Result", justify="center")
        table.add_column("P&L", justify="right")

        # Show last 15 trades
        recent = sorted(self.trades, key=lambda x: x.get("timestamp", ""), reverse=True)[:15]

        for t in recent:
            date = t.get("date", "")
            city = t.get("city", "?")
            bucket = t.get("bucket", "?")
            fcst = f"{t.get('forecast_prob', 0):.1%}"
            mkt = f"{t.get('market_price', 0):.1%}"
            edge = f"{t.get('ev', 0):.1%}"
            stake = f"${t.get('stake', 0):.2f}"

            if t.get("resolved"):
                outcome = t.get("outcome", "")
                if outcome == "win":
                    result = "[bold green]  W  [/bold green]"
                else:
                    result = "[bold red]  L  [/bold red]"
                pnl = t.get("pnl", 0) or 0
                pc = pnl_color(pnl)
                pnl_s = f"[{pc}]{pnl_str(pnl)}[/{pc}]"
            else:
                result = "[yellow]  ⏳  [/yellow]"
                pnl_s = "[dim]pending[/dim]"

            edge_val = t.get("ev", 0)
            edge_c = "green" if edge_val > 0.1 else "yellow" if edge_val > 0.05 else "white"

            table.add_row(
                date, city, bucket, fcst, mkt,
                f"[{edge_c}]{edge}[/{edge_c}]",
                stake, result, pnl_s,
            )

        self.console.print(Panel(
            table,
            title=f"[bold cyan]🔄 RECENT TRADES[/bold cyan] [dim]({len(self.trades)} total)[/dim]",
            border_style="cyan",
            box=box.ROUNDED,
        ))

    def render_station_accuracy(self):
        if not self.calibration:
            return

        stations = self.calibration.get("stations", {})

        # Compute per-station trade stats
        station_trades = defaultdict(lambda: {"trades": 0, "wins": 0, "pnl": 0, "staked": 0})
        for t in self.trades:
            s = t.get("station", "")
            station_trades[s]["trades"] += 1
            station_trades[s]["staked"] += t.get("stake", 0) or 0
            if t.get("resolved"):
                if t.get("outcome") == "win":
                    station_trades[s]["wins"] += 1
                station_trades[s]["pnl"] += t.get("pnl", 0) or 0

        table = Table(
            box=box.SIMPLE_HEAVY,
            border_style="cyan",
            header_style="bold cyan",
            expand=True,
        )
        table.add_column("Station", style="white")
        table.add_column("Name", style="dim")
        table.add_column("MAE °C", justify="right")
        table.add_column("Bucket Acc", justify="right")
        table.add_column("Tradeable", justify="center")
        table.add_column("Trades", justify="center")
        table.add_column("Win Rate", justify="right")
        table.add_column("P&L", justify="right")

        for code in sorted(stations.keys()):
            s = stations[code]
            mae = s.get("mae_C", 0)
            bacc = s.get("bucket_accuracy_pct", 0)
            tradeable = s.get("tradeable", False)
            name = s.get("name", "")

            st = station_trades.get(code, {"trades": 0, "wins": 0, "pnl": 0})
            wr = (st["wins"] / st["trades"] * 100) if st["trades"] > 0 else 0
            pnl = st["pnl"]

            # Color MAE
            mae_c = "green" if mae < 1.0 else "yellow" if mae < 2.0 else "red"
            # Color bucket accuracy
            bacc_c = "green" if bacc > 50 else "yellow" if bacc > 25 else "red"
            # Tradeable indicator
            trade_icon = "[green]✓[/green]" if tradeable else "[red]✗[/red]"

            pc = pnl_color(pnl)
            pnl_display = f"[{pc}]{pnl_str(pnl)}[/{pc}]" if st["trades"] > 0 else "[dim]-[/dim]"
            wr_display = f"{wr:.0f}%" if st["trades"] > 0 else "[dim]-[/dim]"

            table.add_row(
                code,
                name,
                f"[{mae_c}]{mae:.2f}[/{mae_c}]",
                f"[{bacc_c}]{bacc:.1f}%[/{bacc_c}]",
                trade_icon,
                str(st["trades"]) if st["trades"] > 0 else "[dim]-[/dim]",
                wr_display,
                pnl_display,
            )

        self.console.print(Panel(
            table,
            title="[bold cyan]📡 STATION ACCURACY[/bold cyan]",
            border_style="cyan",
            box=box.ROUNDED,
        ))

    def render_opportunities(self):
        if not self.opportunities:
            return

        opps = self.opportunities.get("opportunities", [])
        if not opps:
            return

        table = Table(
            box=box.SIMPLE_HEAVY,
            border_style="yellow",
            header_style="bold yellow",
            expand=True,
        )
        table.add_column("City", style="white")
        table.add_column("Date", style="dim")
        table.add_column("Bucket", style="white")
        table.add_column("Fcst", justify="right", style="cyan")
        table.add_column("Mkt", justify="right", style="yellow")
        table.add_column("Edge", justify="right")
        table.add_column("Kelly", justify="right")
        table.add_column("Signal", justify="center")

        # Show top 10 by EV
        top = sorted(opps, key=lambda x: x.get("ev", 0), reverse=True)[:10]

        for o in top:
            edge = o.get("ev", 0)
            edge_c = "green" if edge > 0.1 else "yellow"
            signal = o.get("signal", "")

            table.add_row(
                o.get("city", "?"),
                o.get("date", ""),
                o.get("bucket", "?"),
                f"{o.get('forecast_prob', 0):.1%}",
                f"{o.get('market_price', 0):.1%}",
                f"[{edge_c}]{edge:.1%}[/{edge_c}]",
                f"{o.get('kelly', 0):.2%}",
                signal,
            )

        scan_time = self.opportunities.get("scan_time", "?")
        total = self.opportunities.get("total_markets", 0)

        self.console.print(Panel(
            table,
            title=f"[bold yellow]🎯 TOP OPPORTUNITIES[/bold yellow] [dim]({len(opps)} found / {total} markets scanned)[/dim]",
            subtitle=f"[dim]Last scan: {scan_time}[/dim]",
            border_style="yellow",
            box=box.ROUNDED,
        ))

    def render_live_mode(self):
        """Show current METAR readings alongside active trades."""
        pending = [t for t in self.trades if not t.get("resolved")]
        if not pending:
            self.console.print(Panel("[dim]No pending trades for live tracking[/dim]",
                                     title="[bold green]🌡️ LIVE METAR TRACKING[/bold green]",
                                     border_style="green"))
            return

        # Check for METAR snapshots
        metar_files = sorted(DATA.glob("metar_snapshot_*.json"), reverse=True)
        metar_data = None
        if metar_files:
            metar_data = load_json(metar_files[0])

        table = Table(
            box=box.SIMPLE_HEAVY,
            border_style="green",
            header_style="bold green",
            expand=True,
        )
        table.add_column("Station", style="white")
        table.add_column("City", style="white")
        table.add_column("Bet Bucket", style="cyan")
        table.add_column("Stake", justify="right", style="yellow")
        table.add_column("Payout", justify="right", style="green")
        table.add_column("Fcst Mean", justify="right")
        table.add_column("Current Temp", justify="right", style="bold")
        table.add_column("Status", justify="center")

        for t in sorted(pending, key=lambda x: x.get("station", "")):
            station = t.get("station", "")
            city = t.get("city", "?")
            bucket = t.get("bucket", "?")
            stake = f"${t.get('stake', 0):.2f}"
            payout = f"${t.get('potential_payout', 0):.2f}"
            fcst_mean = t.get("ensemble_mean_corrected")
            fcst_str = f"{fcst_mean:.1f}°C" if fcst_mean is not None else "?"

            # Try to get current METAR temp
            current_temp = "?"
            status = "[yellow]⏳ PENDING[/yellow]"
            if metar_data and isinstance(metar_data, dict):
                for key, val in metar_data.items():
                    if station in key or key in station:
                        if isinstance(val, dict):
                            temp = val.get("temperature") or val.get("temp") or val.get("temp_c")
                            if temp is not None:
                                current_temp = f"{temp}°C"
                                # Simple status check
                                bucket_val = t.get("bucket_val", 0)
                                if isinstance(temp, (int, float)):
                                    diff = abs(temp - bucket_val)
                                    if diff <= 1:
                                        status = "[green]🎯 ON TARGET[/green]"
                                    elif diff <= 3:
                                        status = "[yellow]📍 CLOSE[/yellow]"
                                    else:
                                        status = "[red]📍 DRIFTING[/red]"
                        break

            table.add_row(station, city, bucket, stake, payout, fcst_str, current_temp, status)

        metar_label = ""
        if metar_files:
            metar_label = f" [dim]| METAR: {metar_files[0].name}[/dim]"

        self.console.print(Panel(
            table,
            title=f"[bold green]🌡️  LIVE METAR TRACKING[/bold green]{metar_label}",
            border_style="green",
            box=box.ROUNDED,
        ))

    def render_footer(self):
        footer = Text()
        footer.append("  ⛅ weather-arb v0.1 ", style="dim cyan")
        footer.append("│", style="dim")
        footer.append(" paper trading mode ", style="dim yellow")
        footer.append("│", style="dim")
        footer.append(" github.com/br0br0 ", style="dim magenta")
        footer.append("│", style="dim")
        ts = self.trades_data.get("bankroll", 100) if self.trades_data else 100
        footer.append(f" seed: ${ts:.0f} ", style="dim")
        self.console.print(Align.center(footer))

    def run(self, live=False):
        self.console.clear()
        self.console.print()

        self.render_header()
        stats = self._compute_stats()
        self.render_performance(stats)
        self.render_equity_curve(stats)
        self.render_daily_breakdown(stats)
        self.render_recent_trades()
        self.render_station_accuracy()
        self.render_opportunities()

        if live:
            self.render_live_mode()

        self.console.print()
        self.render_footer()
        self.console.print()


def main():
    parser = argparse.ArgumentParser(description="Weather Arb Trading Dashboard")
    parser.add_argument("--live", action="store_true", help="Show live METAR readings")
    parser.add_argument("--export", type=str, help="Export to file", default=None)
    args = parser.parse_args()

    dash = WeatherArbDashboard()

    if args.export:
        # Render to file
        console = Console(width=120, file=open(args.export, "w"), force_terminal=True)
        dash.console = console
        dash.run(live=args.live)
        console.file.close()
        print(f"Dashboard exported to {args.export}")
    else:
        dash.run(live=args.live)


if __name__ == "__main__":
    main()
