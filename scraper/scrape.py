#!/usr/bin/env python3
"""
Scraper do Sofascore para o ApostaIA.
Coleta estatísticas dos últimos 5 jogos dos times e monta o JSON
no formato consumido pelo app.

Uso: python scrape.py
Gera: ../data/sofascore.json
"""
import json
import os
import sys
import time
from datetime import datetime, timezone
from urllib.request import Request, urlopen

# Endpoints internos do Sofascore (não documentados; podem mudar)
BASE = "https://api.sofascore.com/api/v1"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36",
    "Accept": "application/json",
    "Accept-Language": "pt-BR,pt;q=0.9",
}

# Times e IDs de torneio (ajuste conforme seu interesse)
# Estes são exemplos — você pode expandir para mais ligas/times.
LEAGUES = [
    {"id": "bra_a", "name": "Brasileirão Série A", "flag": "🇧🇷", "tournament_id": 325, "season_id": 58766},
    {"id": "premier", "name": "Premier League", "flag": "🏴󠁧󠁢󠁥󠁮󠁧󠁿", "tournament_id": 17, "season_id": 61627},
    {"id": "laliga", "name": "La Liga", "flag": "🇪🇸", "tournament_id": 8, "season_id": 61643},
    {"id": "seriea", "name": "Serie A (Itália)", "flag": "🇮🇹", "tournament_id": 23, "season_id": 61650},
    {"id": "bundesliga", "name": "Bundesliga", "flag": "🇩🇪", "tournament_id": 35, "season_id": 61655},
    {"id": "ligue1", "name": "Ligue 1", "flag": "🇫🇷", "tournament_id": 34, "season_id": 61660},
    {"id": "primeira", "name": "Primeira Liga", "flag": "🇵🇹", "tournament_id": 238, "season_id": 61667},
    {"id": "champions", "name": "UEFA Champions League", "flag": "🇪🇺", "tournament_id": 7, "season_id": 61644},
    {"id": "europa", "name": "UEFA Europa League", "flag": "🇪🇺", "tournament_id": 679, "season_id": 61646},
    {"id": "libertadores", "name": "Copa Libertadores", "flag": "🌎", "tournament_id": 384, "season_id": 59306},
    {"id": "copa_br", "name": "Copa do Brasil", "flag": "🇧🇷", "tournament_id": 373, "season_id": 59342},
    {"id": "bra_b", "name": "Brasileirão Série B", "flag": "🇧🇷", "tournament_id": 390, "season_id": 59359},
]

def get_json(url):
    req = Request(url, headers=HEADERS)
    with urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))

def get_team_recent_matches(team_id, limit=5):
    """Retorna os últimos N jogos do time (finalizados)."""
    try:
        data = get_json(f"{BASE}/team/{team_id}/events/last/0")
        events = [e for e in data.get("events", [])
                  if e.get("status", {}).get("type") == "finished"]
        events.sort(key=lambda e: e.get("startTimestamp", 0), reverse=True)
        return events[:limit]
    except Exception as e:
        print(f"[erro] time {team_id}: {e}", file=sys.stderr)
        return []

def team_stats_from_events(team_id, events):
    """Extrai médias dos últimos N jogos."""
    if not events:
        return None
    gf = ga = pts = corners_for = corners_against = yellows = 0
    form_list = []
    home_boost_sum = 0
    home_count = 0
    for ev in events:
        home = ev["homeTeam"]["id"] == team_id
        hs = ev["homeScore"]["current"] or 0
        as_ = ev["awayScore"]["current"] or 0
        team_goals, opp_goals = (hs, as_) if home else (as_, hs)
        gf += team_goals
        ga += opp_goals
        if team_goals > opp_goals: pts += 3; form_list.append("V")
        elif team_goals == opp_goals: pts += 1; form_list.append("E")
        else: form_list.append("D")
        # Estatísticas detalhadas (se disponíveis na partida)
        try:
            st = get_json(f"{BASE}/event/{ev['id']}/statistics")
            for period in st.get("statistics", []):
                if period.get("period") == "ALL":
                    for g in period.get("groups", []):
                        for item in g.get("statisticsItems", []):
                            name = item.get("name", "").lower()
                            if "corner" in name and "home" in item:
                                h_val = int(item.get("home", 0) or 0)
                                a_val = int(item.get("away", 0) or 0)
                                corners_for += h_val if home else a_val
                                corners_against += a_val if home else h_val
                            elif "yellow" in name or "cartão" in name:
                                h_val = int(item.get("home", 0) or 0)
                                a_val = int(item.get("away", 0) or 0)
                                yellows += (h_val + a_val) / 2
            time.sleep(0.3)
        except Exception:
            pass
        if home:
            home_count += 1
    n = len(events)
    home_boost = 1.15 + (gf / max(1, n)) * 0.08  # aproximação
    return {
        "gf": round(gf / n, 2),
        "ga": round(ga / n, 2),
        "pts5": int(pts),
        "homeBoost": round(min(1.35, home_boost), 2),
        "form": " ".join(form_list[:5]),
        "cornersFor": round(corners_for / n, 1) if corners_for else 5.5,
        "cornersAgainst": round(corners_against / n, 1) if corners_against else 5.0,
        "yellows": round(yellows / n, 1) if yellows else 2.4,
        "reds": 0.15,
    }

def get_top_scorer(team_id, season_id):
    """Busca o artilheiro do time na temporada."""
    try:
        data = get_json(f"{BASE}/team/{team_id}/unique-tournament/{season_id}/top-players/overall")
        players = data.get("topPlayers", {}).get("goals", [])
        if players:
            p = players[0]
            return {"name": p["player"]["name"], "goals": p.get("statistics", {}).get("goals", 0)}
    except Exception:
        pass
    return {"name": "—", "goals": 0}

def get_top_assister(team_id, season_id):
    try:
        data = get_json(f"{BASE}/team/{team_id}/unique-tournament/{season_id}/top-players/overall")
        players = data.get("topPlayers", {}).get("assists", [])
        if players:
            p = players[0]
            return {"name": p["player"]["name"], "assists": p.get("statistics", {}).get("assists", 0)}
    except Exception:
        pass
    return {"name": "—", "assists": 0}

def get_league_matches(league):
    """Retorna os próximos jogos da liga."""
    try:
        data = get_json(f"{BASE}/unique-tournament/{league['tournament_id']}/season/{league['season_id']}/events/next/0")
        events = data.get("events", [])[:6]
        result = []
        for ev in events:
            ts = ev.get("startTimestamp", 0)
            dt = datetime.fromtimestamp(ts, tz=timezone.utc)
            result.append({
                "home": ev["homeTeam"]["name"],
                "away": ev["awayTeam"]["name"],
                "time": dt.strftime("%H:%M"),
                "date": dt.strftime("%Y-%m-%d"),
                "home_id": ev["homeTeam"]["id"],
                "away_id": ev["awayTeam"]["id"],
            })
        return result
    except Exception as e:
        print(f"[erro] liga {league['id']}: {e}", file=sys.stderr)
        return []

def main():
    print("🔍 Coletando dados do Sofascore...")
    teams_out = {}
    matches_out = {}
    all_team_ids = set()

    # 1. Buscar partidas por liga
    for league in LEAGUES:
        print(f"  → {league['name']}")
        matches = get_league_matches(league)
        matches_out[league["id"]] = [{k: v for k, v in m.items() if k in ("home","away","time","date")} for m in matches]
        for m in matches:
            all_team_ids.add((m["home_id"], league["season_id"]))
            all_team_ids.add((m["away_id"], league["season_id"]))
        time.sleep(0.5)

    # 2. Buscar estatísticas dos times
    for team_id, season_id in all_team_ids:
        events = get_team_recent_matches(team_id)
        stats = team_stats_from_events(team_id, events)
        if not stats:
            continue
        # Buscar nome do time
        try:
            t = get_json(f"{BASE}/team/{team_id}")
            name = t.get("team", {}).get("name", f"Time {team_id}")
        except Exception:
            name = f"Time {team_id}"
        stats["topScorer"] = get_top_scorer(team_id, season_id)
        stats["topAssister"] = get_top_assister(team_id, season_id)
        teams_out[name] = stats
        time.sleep(0.3)

    output = {
        "source": "Sofascore",
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "leagues": [{"id": l["id"], "name": l["name"], "flag": l["flag"]} for l in LEAGUES],
        "teams": teams_out,
        "matches": matches_out,
    }

    out_path = os.path.join(os.path.dirname(__file__), "..", "data", "sofascore.json")
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)
    print(f"✅ Gerado: {out_path} ({len(teams_out)} times, {sum(len(v) for v in matches_out.values())} partidas)")

if __name__ == "__main__":
    main()
