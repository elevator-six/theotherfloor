"""Interactive context viewer for player props."""
from datetime import datetime
from typing import Dict, List, Optional

import config
from utils.odds_converter import american_to_implied_probability
from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text
from rich.layout import Layout


PROJECTION_COLUMN_MAP = {
    'PRA': 'P-R-A',
    'PR': 'P-R',
    'PA': 'P-A',
    'RA': 'R-A',
    'BS': 'B-S',
    '3PM': '3PM',
    'PTS': 'PTS',
    'REB': 'REB',
    'AST': 'AST',
    'STL': 'STL',
    'BLK': 'BLK',
    'TO': 'TO'
}

STAT_TO_FIELDS = {
    'PTS': ['pts'],
    'REB': ['reb'],
    'AST': ['ast'],
    'STL': ['stl'],
    'BLK': ['blk'],
    'TO': ['turnover'],
    'FGM': ['fgm'],
    'FGA': ['fga'],
    'FTM': ['ftm'],
    'FTA': ['fta'],
    '3PM': ['fg3m'],
    '3PA': ['fg3a'],
    '2PM': ['fgm'],
    '2PA': ['fga'],
    'P-R': ['pts', 'reb'],
    'P+A': ['pts', 'ast'],
    'P-R-A': ['pts', 'reb', 'ast'],
    'P+A+R': ['pts', 'reb', 'ast'],
    'R-A': ['reb', 'ast'],
    'B-S': ['blk', 'stl'],
    'P-A': ['pts', 'ast'],
    'R+AST': ['reb', 'ast'],
    'PTS_REB': ['pts', 'reb'],
    'PTS_AST': ['pts', 'ast'],
    'REB_AST': ['reb', 'ast'],
}

FIELD_ALIASES = {
    'PTS': ['points'],
    'REB': ['rebounds', 'totalRebounds'],
    'AST': ['assists'],
    'STL': ['steals'],
    'BLK': ['blocks'],
    'TO': ['turnovers'],
    'FGM': ['fieldGoalsMade'],
    'FGA': ['fieldGoalsAttempted'],
    'FTM': ['freeThrowsMade'],
    'FTA': ['freeThrowsAttempted'],
    '3PM': ['threePointersMade'],
    '3PA': ['threePointersAttempted']
}

CONSENSUS_BOOKS = ['pinnacle', 'draftkings', 'fanduel', 'betmgm', 'caesars', 'hardrockbet']


BOOKMAKER_COLORS = {
    'hardrockbet': 'magenta',
    'underdog': 'cyan'
}


class PlayerStatChart:
    """Renders an ASCII bar chart for the last N games."""

    def __init__(self, data_points: List[Dict], line_markers: Dict[str, float], stat_label: str):
        self.data_points = data_points
        self.line_markers = line_markers
        self.stat_label = stat_label

    def render(self) -> Panel:
        if not self.data_points:
            return Panel("No box score data available", border_style="red")

        values = [point['value'] for point in self.data_points]
        if self.line_markers:
            values.extend(self.line_markers.values())
        max_value = max(values) if values else 1
        max_value = max(max_value, 1)

        bar_width = 40
        units_per_char = max_value / bar_width if max_value > 0 else 1
        units_per_char = max(units_per_char, 0.1)

        label_width = max(len(point['label']) for point in self.data_points) + 2
        rows = []

        for point in self.data_points:
            bar_chars = [{'ch': ' ', 'style': None} for _ in range(bar_width)]
            bar_length = int(round(point['value'] / units_per_char))
            for i in range(min(bar_length, bar_width)):
                bar_chars[i]['ch'] = '█'
                bar_chars[i]['style'] = 'bright_green'

            for bookmaker, line in self.line_markers.items():
                position = int(round(line / units_per_char))
                position = max(0, min(position, bar_width - 1))
                bar_chars[position]['ch'] = '┆'
                bar_chars[position]['style'] = BOOKMAKER_COLORS.get(bookmaker, 'yellow')

            row_text = Text(f"{point['label']:<{label_width}}│ ")
            for slot in bar_chars:
                row_text.append(slot['ch'], style=slot['style'])
            row_text.append(f"  {point['value']:.1f}", style="bold white")
            minutes = point.get('minutes')
            if minutes is not None:
                row_text.append(f" ({minutes:.1f} MIN)", style="dim white")
            rows.append(row_text)

        tick_step = max(1, int(round(max_value / 5)) or 1)
        tick_values = list(range(0, int(max_value) + tick_step, tick_step))
        axis = Text(f"{'':<{label_width}}  Scale:")
        for tick in tick_values:
            axis.append(f" {tick:>4}")
        axis.append(f"  (max {max_value:.1f})", style="dim")

        legend = Text()
        for bookmaker, value in self.line_markers.items():
            style = BOOKMAKER_COLORS.get(bookmaker, 'yellow')
            legend.append(f"{bookmaker.title()}: {value}  ", style=style)

        content = Group(*rows, axis, legend)
        title = f"Last {len(self.data_points)} games ({self.stat_label})"
        return Panel(content, border_style="cyan", title=title)


class PropContextViewer:
    """Displays a full context view for a selected prop."""

    def __init__(self, sgo_client, bdl_client, projections_loader, console: Optional[Console] = None):
        self.sgo_client = sgo_client
        self.bdl_client = bdl_client
        self.projections_loader = projections_loader
        self.console = console or Console()

    def _stat_fields(self, stat_key: str) -> List[str]:
        if not stat_key:
            return ['pts']
        key = stat_key.upper()
        if key in STAT_TO_FIELDS:
            return STAT_TO_FIELDS[key]
        fallback = key.replace('+', '-').replace('/', '-')
        return STAT_TO_FIELDS.get(fallback, ['pts'])

    def _stat_value(self, stats_source, field):
        if not isinstance(stats_source, dict):
            return 0
        field_variants = {field, field.lower(), field.upper()}
        for variant in field_variants:
            val = stats_source.get(variant)
            if val is not None:
                try:
                    return float(val)
                except (TypeError, ValueError):
                    continue

        for alias in FIELD_ALIASES.get(field.upper(), []):
            val = stats_source.get(alias)
            if val is not None:
                try:
                    return float(val)
                except (TypeError, ValueError):
                    continue

        totals = stats_source.get('totals')
        if not isinstance(totals, dict):
            nested_stats = stats_source.get('stats')
            totals = nested_stats if isinstance(nested_stats, dict) else None
        if isinstance(totals, dict):
            for variant in field_variants:
                val = totals.get(variant)
                if val is not None:
                    try:
                        return float(val)
                    except (TypeError, ValueError):
                        continue
            for alias in FIELD_ALIASES.get(field.upper(), []):
                val = totals.get(alias)
                if val is not None:
                    try:
                        return float(val)
                    except (TypeError, ValueError):
                        continue
        return 0

    def _format_points(self, game_stats, stat_key, label_builder=None):
        fields = self._stat_fields(stat_key)
        points = []
        for game in game_stats:
            stats = game.get('stats') or {}
            value = 0
            for field in fields:
                value += self._stat_value(stats, field)
            date_str = game.get('date') or ''
            sort_key = date_str
            try:
                date = datetime.fromisoformat(date_str.replace('Z', '+00:00'))
                label = date.strftime('%m-%d')
                sort_key = date.isoformat()
            except Exception:
                label = date_str[:10]
            if label_builder:
                label = label_builder(game, label)
            points.append({
                'label': label,
                'value': value,
                'sort_key': sort_key,
                'minutes': game.get('minutes')
            })
        points.sort(key=lambda item: item.get('sort_key', ''))
        return [
            {
                'label': point['label'],
                'value': point['value'],
                'minutes': point.get('minutes')
            }
            for point in points
        ]

    def _prepare_sgo_points(self, player_id, stat_key, expected_team=None):
        if not self.sgo_client or not player_id:
            return []
        games = self.sgo_client.get_player_recent_box_scores(player_id, limit=8)
        if not games:
            return []

        enriched = []
        for game in games:
            stats = game.get('stats') or {}
            event = game.get('event')
            if expected_team and not self._event_matches_team(event, expected_team):
                continue
            enriched.append({
                'stats': stats,
                'date': game.get('date'),
                'event': game.get('event'),
                'minutes': self._seconds_to_minutes(stats.get('secondsPlayed'))
            })

        def label_builder(game, default_label):
            event = game.get('event')
            return self._build_event_label(event, default_label)

        return self._format_points(enriched, stat_key, label_builder=label_builder)

    def _prepare_bdl_points(self, player_name, stat_key):
        if not self.bdl_client:
            return []
        bdl_id = self.bdl_client.get_player_id_by_name(player_name)
        stats = self.bdl_client.get_player_recent_stats(bdl_id, limit=8)
        if not stats:
            return []
        entries = []
        for stat in stats:
            bdl_game = stat.get('game', {})
            entries.append({
                'stats': stat,
                'date': bdl_game.get('date'),
                'bdl_game': bdl_game,
                'minutes': self._parse_bdl_minutes(stat.get('min'))
            })

        def label_builder(game, default_label):
            bdl_game = game.get('bdl_game')
            return self._build_bdl_game_label(bdl_game, default_label)

        return self._format_points(entries, stat_key, label_builder=label_builder)

    def _prepare_data_points(self, player_id: Optional[str], player_name: str, stat_key: str, expected_team=None):
        points = self._prepare_sgo_points(player_id, stat_key, expected_team=expected_team)
        if points:
            return points
        return self._prepare_bdl_points(player_name, stat_key)

    def _get_stat_projection_value(self, player_name, stat_key):
        if not self.projections_loader or not player_name or not stat_key:
            return None

        player_data = self.projections_loader.get_player_projection(player_name)
        if not player_data:
            return None

        key = stat_key.upper()
        candidates = [key]
        cleaned = key.replace('-', '').replace('_', '')
        if cleaned != key:
            candidates.append(cleaned)
        mapped = PROJECTION_COLUMN_MAP.get(cleaned) or PROJECTION_COLUMN_MAP.get(key)
        if mapped:
            candidates.append(mapped)

        for candidate in candidates:
            if not candidate:
                continue
            value = player_data.get(candidate)
            if value in (None, '', '-'):
                continue
            try:
                return float(value)
            except (TypeError, ValueError):
                continue

        return None

    def _build_event_label(self, event, fallback):
        if not event:
            return fallback

        teams = event.get('teams') or {}
        home = teams.get('home', {}).get('names', {}).get('short') or teams.get('home', {}).get('names', {}).get('medium')
        away = teams.get('away', {}).get('names', {}).get('short') or teams.get('away', {}).get('names', {}).get('medium')
        matchup = f"{away or 'Away'}@{home or 'Home'}"

        start_str = event.get('status', {}).get('startsAt') or event.get('startTime') or event.get('start')
        date_label = fallback
        if start_str:
            try:
                date = datetime.fromisoformat(start_str.replace('Z', '+00:00'))
                date_label = date.strftime('%m/%d')
            except ValueError:
                date_label = start_str[:10]

        return f"{matchup} {date_label}"

    def _build_bdl_game_label(self, game_info, fallback):
        if not game_info:
            return fallback

        home = game_info.get('home_team', {}).get('abbreviation') or game_info.get('home_team', {}).get('full_name')
        away = game_info.get('visitor_team', {}).get('abbreviation') or game_info.get('visitor_team', {}).get('full_name')

        if not home and self.bdl_client:
            home = self.bdl_client.get_team_name(game_info.get('home_team_id'))
        if not away and self.bdl_client:
            away = self.bdl_client.get_team_name(game_info.get('visitor_team_id'))
        matchup = f"{away or 'Away'}@{home or 'Home'}"

        date_str = game_info.get('date')
        date_label = fallback
        if date_str:
            try:
                date = datetime.fromisoformat(date_str.replace('Z', '+00:00'))
                date_label = date.strftime('%m/%d')
            except ValueError:
                date_label = date_str[:10]

        return f"{matchup} {date_label}"

    def _event_matches_team(self, event, expected_team):
        if not event or not expected_team:
            return True

        expected = expected_team.upper()
        teams = event.get('teams') or {}
        home = (teams.get('home', {}).get('names', {}).get('short') or '').upper()
        away = (teams.get('away', {}).get('names', {}).get('short') or '').upper()
        if expected not in (home, away):
            return False
        return True

    def _seconds_to_minutes(self, seconds):
        if seconds is None:
            return None
        try:
            return float(seconds) / 60.0
        except (TypeError, ValueError):
            return None

    def _parse_bdl_minutes(self, minutes_value):
        if minutes_value is None or minutes_value == '':
            return None
        if isinstance(minutes_value, (int, float)):
            return float(minutes_value)
        try:
            parts = str(minutes_value).split(':')
            if len(parts) == 2:
                mins = int(parts[0])
                secs = int(parts[1])
                return mins + secs / 60.0
            return float(minutes_value)
        except Exception:
            return None

    def _collect_bookmaker_lines(self, bet, all_bets):
        lines = {}
        for candidate in all_bets:
            if candidate['player'] != bet['player']:
                continue
            if candidate['stat'] != bet['stat']:
                continue
            bookmaker = candidate.get('bookmaker')
            if not bookmaker:
                continue
            try:
                lines[bookmaker] = float(candidate.get('line'))
            except (TypeError, ValueError):
                continue
        bet_book = bet.get('bookmaker')
        if bet_book and bet_book not in lines:
            try:
                lines[bet_book] = float(bet.get('line'))
            except (TypeError, ValueError):
                pass
        return lines

    def _build_stats_panel(self, bet, lines, stat_key):
        table = Table(box=None, show_edge=False)
        table.add_column("Metric", style="dim")
        table.add_column("Value", style="bold")
        odds = bet.get('odds', 'N/A')
        implied = bet.get('implied_probability')
        minutes = bet.get('player_minutes')
        try:
            minutes_val = float(minutes)
        except (TypeError, ValueError):
            minutes_val = None
        try:
            line = float(bet.get('line'))
        except (TypeError, ValueError):
            line = 0
        projection_val = self._get_stat_projection_value(bet.get('player'), stat_key)
        if projection_val is None:
            projection_val = bet.get('projection')
        try:
            projection_val = float(projection_val)
        except (TypeError, ValueError):
            projection_val = None
        delta = None
        if projection_val is not None and line is not None:
            delta = projection_val - line
        edge = None
        if projection_val not in (None, 0) and delta is not None:
            edge = (delta / projection_val) * 100
        odds_value = str(odds)
        if implied is not None:
            odds_value = f"{odds_value} (Implied {implied*100:.1f}%)"
        table.add_row("Odds", odds_value)
        table.add_row("Projection", f"{projection_val:.1f}" if projection_val is not None else 'N/A')
        if delta is not None:
            table.add_row("Delta", f"{delta:+.1f}")
        if edge is not None:
            table.add_row("Edge (Model)", f"{edge:+.1f}%")
        if minutes_val is not None:
            table.add_row("Proj Mins", f"{minutes_val:.1f}")
        table.add_row("Market", bet.get('market') or 'N/A')
        return Panel(table, title="Prop Snapshot", border_style="green")

    def _build_injury_panel(self, player_name):
        injury = self.bdl_client.get_player_injury_status(player_name)
        content = Text()
        content.append(f"Status: {injury['status']}\n", style="bold")
        content.append(injury['details'], style="yellow")
        return Panel(content, title="Injury Feed", border_style="red")

    def _build_consensus_table(self, event, bet):
        table = Table(show_header=True, header_style="bold magenta")
        table.title = "Market Consensus"
        table.add_column("Book")
        table.add_column("Line")
        table.add_column("Over")
        table.add_column("Under")

        if not event:
            table.add_row("[dim]N/A[/dim]", "", "", "")
            return table

        odds_map = event.get('odds', {}) or {}
        odd_data = self._find_odd_data(odds_map, bet.get('odd_id'))
        opposing_data = None
        if odd_data and odd_data.get('opposingOddID'):
            opposing_data = self._find_odd_data(odds_map, odd_data['opposingOddID'])

        if not odd_data:
            table.add_row("[dim]N/A[/dim]", "", "", "")
            return table

        bet_book = str(bet.get('bookmaker') or '').lower()
        seen = set()
        for bookmaker in CONSENSUS_BOOKS:
            row = self._build_consensus_row(bookmaker, odd_data, opposing_data, bet_book)
            table.add_row(*row)
            seen.add(bookmaker)

        if bet_book and bet_book not in seen:
            row = self._build_consensus_row(bet_book, odd_data, opposing_data, bet_book)
            table.add_row(*row)

        return Panel(table, border_style="magenta")

    def _build_market_movement_panel(self, bet):
        market_data = bet.get('market_bookmakers') or {}
        if not market_data:
            return Panel("[dim]No market data available[/dim]", title="Market Movement", border_style="magenta")

        records = []
        target = str(bet.get('bookmaker') or '').lower()
        for bookmaker, info in market_data.items():
            if target and bookmaker != target:
                continue
            odds_str = info.get('odds')
            if not odds_str:
                continue
            try:
                odds_val = int(odds_str.replace('+', ''))
            except ValueError:
                try:
                    odds_val = int(odds_str)
                except ValueError:
                    continue
            prob = american_to_implied_probability(odds_val)
            timestamp = info.get('lastUpdatedAt') or info.get('updatedAt')
            display_time = '--:--'
            sort_key = ''
            if timestamp:
                try:
                    dt = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
                    display_time = dt.strftime('%H:%M')
                    sort_key = dt.isoformat()
                except ValueError:
                    display_time = timestamp[:5]
                    sort_key = timestamp
            records.append({
                'book': bookmaker,
                'odds': odds_str,
                'prob': prob,
                'time': display_time,
                'sort_key': sort_key
            })

        if not records:
            return Panel("[dim]No market data available[/dim]", title="Market Movement", border_style="magenta")

        records.sort(key=lambda x: x['sort_key'])
        max_prob = max(record['prob'] for record in records) or 1
        bar_width = 24
        rows = []
        for record in records:
            proportion = record['prob'] / max_prob if max_prob else 0
            bar_length = max(1, int(round(proportion * bar_width))) if proportion > 0 else 1
            row = Text(f"{record['time']} {record['book']:<12} │ ")
            row.append('█' * bar_length, style='magenta')
            row.append(f"  {record['odds']} ({record['prob']*100:.1f}%)", style='bold white')
            rows.append(row)

        content = Group(*rows)
        title = f"Market Movement ({target.title()})" if target else "Market Movement"
        return Panel(content, title=title, border_style="magenta")

    def _extract_event_lines(self, event):
        total_value = None
        spread_home = None
        if not event:
            return total_value, spread_home

        odds = event.get('odds', {}) or {}
        for odd in odds.values():
            bet_type = odd.get('betTypeID')
            stat_entity = odd.get('statEntityID')
            if bet_type == 'ou' and stat_entity == 'all' and odd.get('sideID') == 'over' and odd.get('periodID') == 'game':
                value = odd.get('bookOverUnder') or odd.get('overUnder') or odd.get('openBookOverUnder')
                if value is not None:
                    total_value = value
            if bet_type == 'sp' and stat_entity == 'home' and odd.get('periodID') == 'game':
                value = odd.get('bookSpread') or odd.get('spread') or odd.get('openBookSpread')
                if value is not None:
                    spread_home = value
        return total_value, spread_home

    def _find_odd_data(self, odds_map, odd_id):
        if not odds_map or not odd_id:
            return None
        if odd_id in odds_map:
            return odds_map[odd_id]
        odd_lower = odd_id.lower()
        for key, value in odds_map.items():
            if key.lower() == odd_lower:
                return value
        return None

    def _determine_book_line(self, entry, odd_data):
        line = None
        if entry:
            line = entry.get('overUnder') or entry.get('bookOverUnder') or entry.get('line') or entry.get('bookSpread') or entry.get('spread')
        if line is None and odd_data:
            line = odd_data.get('bookOverUnder') or odd_data.get('overUnder') or odd_data.get('bookSpread') or odd_data.get('spread')
        if line is None:
            return "[dim]--[/dim]"
        try:
            return f"{float(line):.1f}"
        except (TypeError, ValueError):
            return str(line)

    def _build_consensus_row(self, bookmaker, odd_data, opposing_data, highlight_book):
        over_map = (odd_data.get('byBookmaker') or {}) if odd_data else {}
        under_map = (opposing_data.get('byBookmaker') or {}) if opposing_data else {}
        over_entry = over_map.get(bookmaker)
        under_entry = under_map.get(bookmaker)
        line_value = self._determine_book_line(over_entry, odd_data)
        over_odds = over_entry.get('odds') if over_entry else '--'
        under_odds = under_entry.get('odds') if under_entry else '--'
        label = Text(bookmaker.title())
        if highlight_book and bookmaker == highlight_book:
            label.stylize('bold yellow')
        return label, line_value, over_odds, under_odds

    def _determine_player_team(self, event, bet):
        info = {
            'team_abbrev': (bet.get('player_team') or '').upper(),
            'opponent_abbrev': (bet.get('player_opponent') or '').upper(),
            'side': None,
            'home_abbrev': None,
            'away_abbrev': None
        }

        if not event:
            return info

        teams = event.get('teams') or {}
        home = teams.get('home', {})
        away = teams.get('away', {})
        home_abbrev = home.get('names', {}).get('short') or home.get('names', {}).get('medium')
        away_abbrev = away.get('names', {}).get('short') or away.get('names', {}).get('medium')
        info['home_abbrev'] = home_abbrev
        info['away_abbrev'] = away_abbrev

        players = event.get('players') or {}
        player_id = bet.get('player_id')
        entry = None
        if isinstance(players, dict):
            entry = players.get(player_id)
            if not entry:
                # Try alias match
                for pdata in players.values():
                    alias = pdata.get('alias', '').lower()
                    if alias and player_id and alias == player_id.lower():
                        entry = pdata
                        break

        if entry:
            team_id = entry.get('teamID')
            if team_id == home.get('teamID'):
                info['team_abbrev'] = home_abbrev or info['team_abbrev']
                info['opponent_abbrev'] = away_abbrev or info['opponent_abbrev']
                info['side'] = 'home'
            elif team_id == away.get('teamID'):
                info['team_abbrev'] = away_abbrev or info['team_abbrev']
                info['opponent_abbrev'] = home_abbrev or info['opponent_abbrev']
                info['side'] = 'away'

        return info

    def _build_matchup_panel(self, bet, event):
        table = Table(box=None, show_header=False)
        table.add_column("Field", style="dim")
        table.add_column("Value", style="bold")

        team_info = self._determine_player_team(event, bet)
        opponent = team_info.get('opponent_abbrev') or bet.get('player_opponent') or 'N/A'
        total_value = spread_home = None
        if event:
            total_value, spread_home = self._extract_event_lines(event)
        else:
            total_value = None

        spread_text = 'N/A'
        if spread_home is not None:
            try:
                spread_float = float(spread_home)
                if team_info.get('side') == 'away':
                    spread_float = -spread_float
                abbrev = team_info.get('team_abbrev') or (team_info.get('away_abbrev') if team_info.get('side') == 'away' else team_info.get('home_abbrev'))
                spread_text = f"{abbrev or 'TEAM'} {spread_float:+.1f}"
            except (TypeError, ValueError):
                spread_text = str(spread_home)

        total_text = 'N/A'
        if total_value is not None:
            try:
                total_text = f"{float(total_value):.1f}"
            except (TypeError, ValueError):
                total_text = str(total_value)

        game_label = f"{team_info.get('away_abbrev', '--')}@{team_info.get('home_abbrev', '--')}"

        table.add_row('Game', game_label)
        table.add_row('Opponent', opponent)
        table.add_row('Spread', spread_text)
        table.add_row('Total', total_text)
        opp_rank = bet.get('opponent_rank')
        table.add_row('Opp Rank', str(opp_rank) if opp_rank not in (None, '') else 'N/A')

        return Panel(table, title="Matchup Feed", border_style="cyan")

    def show_context(self, bet, all_bets):
        player_name = bet.get('player')
        stat_key = bet.get('stat')
        player_id = bet.get('player_id')
        points = self._prepare_data_points(
            player_id,
            player_name,
            stat_key,
            expected_team=bet.get('player_team')
        )
        lines = self._collect_bookmaker_lines(bet, all_bets)
        chart = PlayerStatChart(points, lines, stat_key or '').render()
        stats_panel = self._build_stats_panel(bet, lines, stat_key or '')
        injury_panel = self._build_injury_panel(player_name)
        movement_panel = self._build_market_movement_panel(bet)
        event_data = self.sgo_client.get_event_by_id(bet.get('event_id')) if bet.get('event_id') else None
        if event_data and not self._event_matches_team(event_data, bet.get('player_team')):
            event_data = None
        matchup_panel = self._build_matchup_panel(bet, event_data)
        consensus_panel = self._build_consensus_table(event_data, bet)

        layout = Layout()
        layout.split_column(
            Layout(name='chart', size=16),
            Layout(name='details', size=12),
            Layout(name='bottom')
        )
        layout['chart'].update(chart)
        layout['details'].split_row(
            Layout(stats_panel),
            Layout(injury_panel, size=40)
        )
        layout['bottom'].split_row(
            Layout(movement_panel),
            Layout(consensus_panel),
            Layout(matchup_panel, size=40)
        )

        header = Panel(f"Context: {player_name} - {bet.get('side', '').upper()} {bet.get('line')} {stat_key}", border_style="blue")
        self.console.print(header)
        self.console.print(layout)
