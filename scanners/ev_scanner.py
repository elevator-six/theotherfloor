"""
Algorithm 2: High-Delta EV Scanner
Compares RotoGrinders "truth" to market odds to find +EV bets
"""

import config
from utils.odds_converter import american_to_implied_probability, calculate_ev
from utils.percentile_interpolator import (
    interpolate_probability_for_line,
    find_best_stat_match,
    normalize_stat_identifier
)

STAT_COMPONENTS = {
    'PTS': ['points'],
    'REB': ['rebounds'],
    'AST': ['assists'],
    'STL': ['steals'],
    'BLK': ['blocks'],
    'TO': ['turnovers'],
    'FGM': ['fieldGoalsMade'],
    'FGA': ['fieldGoalsAttempted'],
    'FTM': ['freeThrowsMade'],
    'FTA': ['freeThrowsAttempted'],
    '3PM': ['threePointersMade'],
    '3PA': ['threePointersAttempted'],
    'P-R': ['points', 'rebounds'],
    'PR': ['points', 'rebounds'],
    'P-A': ['points', 'assists'],
    'PA': ['points', 'assists'],
    'R-A': ['rebounds', 'assists'],
    'RA': ['rebounds', 'assists'],
    'B-S': ['blocks', 'steals'],
    'BS': ['blocks', 'steals'],
    'P-R-A': ['points', 'rebounds', 'assists'],
    'PRA': ['points', 'rebounds', 'assists']
}

FIELD_ALIASES = {
    'points': ['pts', 'point'],
    'rebounds': ['totalRebounds'],
    'assists': ['ast'],
    'steals': ['stl'],
    'blocks': ['blk'],
    'turnovers': ['to', 'turnover'],
    'threePointersMade': ['3pm', 'threePointers'],
    'threePointersAttempted': ['3pa'],
    'fieldGoalsMade': ['fgm'],
    'fieldGoalsAttempted': ['fga'],
    'freeThrowsMade': ['ftm'],
    'freeThrowsAttempted': ['fta']
}


class EVScanner:
    """Scans for high expected value bets using RotoGrinders projections"""

    def __init__(self, sgo_client, projections_loader):
        """
        Initialize scanner

        Args:
            sgo_client: SGOClient - Instance of SGO API client
            projections_loader: ProjectionsLoader - Instance of projections loader
        """
        self.sgo_client = sgo_client
        self.projections_loader = projections_loader
        self.ev_bets = []
        self._recent_projection_cache = {}

    def scan_for_ev_bets(self):
        """
        Scan all props for high EV opportunities

        Returns:
            list - List of +EV bets
        """
        self.ev_bets = []

        # Get all player props
        all_props = self.sgo_client.get_all_player_props_today()

        for prop in all_props:
            # Filter out quarter-specific props (1q, 2q, 3q, 4q, 1h, 2h)
            # Only analyze full game props
            odd_id = prop.get('oddID', '').lower()
            if '-1q-' in odd_id or '-2q-' in odd_id or '-3q-' in odd_id or '-4q-' in odd_id:
                continue  # Skip quarter props
            if '-1h-' in odd_id or '-2h-' in odd_id:
                continue  # Skip half props

            self._analyze_prop(prop)

        return self.ev_bets

    def _analyze_prop(self, prop):
        """
        Analyze a single prop for EV

        Args:
            prop: dict - Prop data from SGO
        """
        player_name = prop['playerName']
        stat = prop['stat']
        market_name = prop.get('marketName', '')

        # Get player projection from RG data
        player_proj = self.projections_loader.get_player_projection(player_name)

        if not player_proj:
            self._analyze_prop_with_fair_odds(prop)
            return  # Player not in projections

        # Try to match the stat
        available_stats = list(player_proj.keys())
        matched_stat = find_best_stat_match(stat, available_stats)

        if not matched_stat:
            self._analyze_prop_with_fair_odds(prop)
            return  # Can't match this stat

        if config.EXCLUDED_MARKETS and matched_stat.upper() in config.EXCLUDED_MARKETS:
            return

        # Get simulation percentiles for this player
        # NOTE: The RG CSV percentiles are for fantasy points, not individual stats
        # We'll use the individual stat projection as a baseline
        stat_projection = player_proj.get(matched_stat)

        if stat_projection is None or stat_projection == '':
            self._analyze_prop_with_fair_odds(prop)
            return

        stat_projection = self._parse_float(stat_projection)
        if stat_projection is None:
            self._analyze_prop_with_fair_odds(prop)
            return

        # Get the best available odds from bookmakers
        by_bookmaker = prop.get('byBookmaker', {})
        odd_id = prop.get('oddID', '')
        best_bets = self._find_best_bookmaker_odds(by_bookmaker, odd_id, stat_projection)

        player_id = prop.get('playerID')

        # Pull optional metadata for context view
        sim_percentiles = self.projections_loader.get_player_percentiles(player_name, matched_stat)
        opponent_rank = self._extract_opponent_rank(player_proj, matched_stat)

        # Prefer simulation median for projection if available
        stat_projection = self._get_stat_projection_value(player_proj, matched_stat)
        if stat_projection is None:
            stat_projection = player_proj.get(matched_stat)
            try:
                stat_projection = float(stat_projection)
            except (TypeError, ValueError):
                pass

        for bet in best_bets:
            # Calculate EV
            market_odds = bet['odds']
            line = bet['line']
            side = bet['side']

            market_odds_value = self._to_american_int(market_odds)
            line_value = self._parse_float(line)
            if market_odds_value is None or line_value is None:
                continue

            # Calculate implied probability from market odds
            implied_prob = american_to_implied_probability(market_odds_value)

            # Estimate true probability using percentiles
            # Since we don't have per-stat percentiles, we'll use a simple approach:
            # Compare projection to line
            if side == 'over':
                # Rough estimate: if projection is above line, higher probability
                if stat_projection > line_value:
                    diff_ratio = (stat_projection - line_value) / stat_projection
                    true_prob = 0.5 + (diff_ratio * 0.3)  # Scale to 0.5-0.8
                else:
                    diff_ratio = (line_value - stat_projection) / line_value
                    true_prob = 0.5 - (diff_ratio * 0.3)  # Scale to 0.2-0.5
            else:  # under
                if stat_projection < line_value:
                    diff_ratio = (line_value - stat_projection) / line_value
                    true_prob = 0.5 + (diff_ratio * 0.3)
                else:
                    diff_ratio = (stat_projection - line_value) / stat_projection
                    true_prob = 0.5 - (diff_ratio * 0.3)

            # Clamp probability
            true_prob = max(0.1, min(0.9, true_prob))

            # Calculate EV
            ev = calculate_ev(true_prob, implied_prob)

            # Only keep if above threshold
            if ev >= config.MIN_EV_PERCENTAGE:
                self.ev_bets.append({
                    'player': player_name,
                    'stat': matched_stat,
                    'market': market_name,
                    'side': side,
                    'line': line,
                    'odds': market_odds,
                    'bookmaker': bet['bookmaker'],
                    'true_probability': true_prob,
                    'implied_probability': implied_prob,
                    'ev_percentage': ev,
                    'projection': stat_projection,
                    'player_id': player_id,
                    'odd_id': odd_id,
                    'event_id': prop.get('eventID'),
                    'market_bookmakers': prop.get('byBookmaker', {}),
                    'player_minutes': player_proj.get('MINUTES'),
                    'player_team': player_proj.get('TEAM'),
                    'player_opponent': player_proj.get('OPP'),
                    'sim_percentiles': sim_percentiles,
                    'opponent_rank': opponent_rank
                })

    def _analyze_prop_with_fair_odds(self, prop):
        """
        Fallback analysis using SGO's fair odds when projections are unavailable.
        This still surfaces bookmaker opportunities so filters remain useful.
        """
        fair_odds = prop.get('fairOdds')
        fair_odds_value = self._to_american_int(fair_odds)
        if fair_odds_value is None:
            return

        true_prob = american_to_implied_probability(fair_odds_value)
        # Guard against degenerate probabilities
        if true_prob <= 0 or true_prob >= 1:
            return

        by_bookmaker = prop.get('byBookmaker', {})
        best_bets = self._find_best_bookmaker_odds(by_bookmaker, prop.get('oddID', ''), None)
        if not best_bets:
            return

        normalized_stat = normalize_stat_identifier(prop.get('stat') or '') or prop.get('stat')
        projection_estimate = None

        for bet in best_bets:
            market_odds = bet.get('odds')
            odds_value = self._to_american_int(market_odds)
            if odds_value is None:
                continue

            implied_prob = american_to_implied_probability(odds_value)
            ev = calculate_ev(true_prob, implied_prob)

            if ev < config.MIN_EV_PERCENTAGE:
                continue

            if projection_estimate is None:
                projection_estimate = self._estimate_projection_from_recent_stats(
                    prop.get('playerID'),
                    normalized_stat
                )

            line_value = self._parse_float(bet.get('line'))

            self.ev_bets.append({
                'player': prop.get('playerName'),
                'stat': normalized_stat,
                'market': prop.get('marketName'),
                'side': bet.get('side'),
                'line': line_value,
                'odds': market_odds,
                'bookmaker': bet.get('bookmaker'),
                'true_probability': true_prob,
                'implied_probability': implied_prob,
                'ev_percentage': ev,
                'projection': projection_estimate,
                'player_id': prop.get('playerID'),
                'odd_id': prop.get('oddID'),
                'event_id': prop.get('eventID'),
                'market_bookmakers': by_bookmaker,
                'player_minutes': None,
                'player_team': None,
                'player_opponent': None,
                'sim_percentiles': None,
                'opponent_rank': None,
                'analysis_method': 'fair_odds',
                'fair_odds': fair_odds
            })

    def _find_best_bookmaker_odds(self, by_bookmaker, odd_id, projection):
        """
        Find best odds from available bookmakers (filtered by config)

        Args:
            by_bookmaker: dict - Bookmaker odds
            odd_id: str - Odd ID (contains side information)
            projection: float - Player projection

        Returns:
            list - Best bets [{odds, line, side, bookmaker}]
        """
        bets = []

        # Determine side from oddID (more reliable than market name)
        odd_id_lower = odd_id.lower()
        if odd_id_lower.endswith('-over') or 'ou-over' in odd_id_lower:
            side = 'over'
        elif odd_id_lower.endswith('-under') or 'ou-under' in odd_id_lower:
            side = 'under'
        else:
            # Fallback
            side = 'unknown'

        # First, collect all lines to find the most common one
        lines_by_bookmaker = {}
        for bookmaker_id, book_data in by_bookmaker.items():
            # Filter by configured bookmakers
            if config.BOOKMAKERS_TO_SCAN and bookmaker_id not in config.BOOKMAKERS_TO_SCAN:
                continue

            line = book_data.get('overUnder')
            line_value = self._parse_float(line)
            if line_value is not None:
                lines_by_bookmaker[bookmaker_id] = line_value

        if not lines_by_bookmaker:
            return []

        # Find the most common line (or use the first one if all different)
        # This handles cases where different bookmakers offer slightly different lines
        from collections import Counter
        line_counts = Counter(lines_by_bookmaker.values())
        primary_line = line_counts.most_common(1)[0][0]

        # Only include bookmakers that match the primary line (within 0.1 tolerance)
        for bookmaker_id, line in lines_by_bookmaker.items():
            if abs(line - primary_line) > 0.1:
                # This bookmaker has a significantly different line (alternate line)
                continue

            book_data = by_bookmaker[bookmaker_id]
            odds = book_data.get('odds')

            if not odds:
                continue

            bets.append({
                'odds': odds,
                'line': primary_line,  # Use the primary line for consistency
                'side': side,
                'bookmaker': bookmaker_id
            })

        return bets

    def _estimate_projection_from_recent_stats(self, player_id, stat_code):
        """Estimate a projection for missing RG data using recent SGO box scores."""
        normalized_stat = normalize_stat_identifier(stat_code) if stat_code else None
        if not player_id or not normalized_stat:
            return None

        if normalized_stat not in STAT_COMPONENTS:
            return None

        cache_key = (player_id, normalized_stat)
        if cache_key in self._recent_projection_cache:
            return self._recent_projection_cache[cache_key]

        projection = None
        try:
            recent_games = self.sgo_client.get_player_recent_box_scores(player_id, limit=8) or []
            values = []
            for game in recent_games:
                value = self._aggregate_stat_from_game(game, normalized_stat)
                if value is not None:
                    values.append(value)

            if values:
                projection = sum(values) / len(values)
        except Exception:
            projection = None

        self._recent_projection_cache[cache_key] = projection
        return projection

    def _aggregate_stat_from_game(self, game, stat_code):
        components = STAT_COMPONENTS.get(stat_code)
        if not components:
            return None

        stats = (game or {}).get('stats') or {}
        total = 0.0
        found = False

        for component in components:
            value = self._lookup_stat_value(stats, component)
            if value is None:
                value = 0.0
            else:
                found = True
            total += value

        return total if found else None

    def _lookup_stat_value(self, stats, field):
        if not stats or not field:
            return None

        variants = {
            field,
            field.lower(),
            field.upper(),
            field.replace('_', ''),
            field.replace('-', '')
        }

        for variant in variants:
            if variant in stats and stats[variant] is not None:
                try:
                    return float(stats[variant])
                except (TypeError, ValueError):
                    continue

        for alias in FIELD_ALIASES.get(field, []):
            value = self._lookup_stat_value(stats, alias)
            if value is not None:
                return value

        if field == 'rebounds':
            offensive = self._lookup_stat_value(stats, 'offensiveRebounds')
            defensive = self._lookup_stat_value(stats, 'defensiveRebounds')
            if offensive is not None or defensive is not None:
                return (offensive or 0.0) + (defensive or 0.0)

        for nested_key in ('stats', 'totals'):
            nested = stats.get(nested_key)
            if isinstance(nested, dict):
                value = self._lookup_stat_value(nested, field)
                if value is not None:
                    return value

        return None

    @staticmethod
    def _to_american_int(odds_value):
        """Convert various odds representations to an integer American odds value."""
        if odds_value is None:
            return None

        try:
            odds_str = str(odds_value).strip()
            if not odds_str:
                return None

            odds_str = odds_str.replace('−', '-')  # Normalize unicode minus
            if odds_str.lower() == 'even':
                return 100

            if odds_str[0] not in '+-':
                odds_str = f"+{odds_str}" if odds_str.isdigit() else odds_str

            return int(odds_str.replace('+', ''))
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _parse_float(value):
        """Safely parse floats from strings or numbers."""
        if value is None:
            return None
        try:
            return float(value)
        except (ValueError, TypeError):
            return None

    def get_top_ev_bets(self, limit=None, sort_by='ev'):
        """
        Get top EV bets sorted by EV percentage or delta

        Args:
            limit: int - Max bets to return
            sort_by: str - Sort by 'ev' (EV percentage) or 'delta' (projection delta)

        Returns:
            list - Top EV bets
        """
        if sort_by == 'delta':
            # Sort by absolute delta (projection - line)
            sorted_bets = sorted(
                self.ev_bets,
                key=lambda x: abs(x.get('projection', 0) - float(x['line'])),
                reverse=True
            )
        else:
            # Default: sort by EV percentage
            sorted_bets = sorted(
                self.ev_bets,
                key=lambda x: x['ev_percentage'],
                reverse=True
            )

        if limit:
            return sorted_bets[:limit]

        return sorted_bets

    def get_top_ev_bets_by_bookmaker(self, limit=None, sort_by='ev'):
        """
        Get top EV bets grouped by bookmaker

        Args:
            limit: int - Max bets per bookmaker
            sort_by: str - Sort by 'ev' or 'delta'

        Returns:
            dict - {bookmaker: [bets]} grouped by bookmaker
        """
        # Get all bets first
        all_bets = self.get_top_ev_bets(limit=None, sort_by=sort_by)

        # Group by bookmaker
        by_bookmaker = {}
        for bet in all_bets:
            bookmaker = bet['bookmaker']
            if bookmaker not in by_bookmaker:
                by_bookmaker[bookmaker] = []
            by_bookmaker[bookmaker].append(bet)

        # Limit each bookmaker's bets
        if limit:
            for bookmaker in by_bookmaker:
                by_bookmaker[bookmaker] = by_bookmaker[bookmaker][:limit]

        return by_bookmaker

    def get_high_probability_singles(self, min_prob=0.75):
        """
        Get bets with very high true win probability (for parlays)

        Args:
            min_prob: float - Minimum true probability

        Returns:
            list - High probability bets
        """
        high_prob_bets = [
            bet for bet in self.ev_bets
            if bet['true_probability'] >= min_prob
        ]

        return sorted(high_prob_bets, key=lambda x: x['true_probability'], reverse=True)

    def _extract_opponent_rank(self, player_proj, stat_key):
        if not player_proj:
            return None

        rank_fields = [
            key for key in player_proj.keys()
            if isinstance(key, str) and 'RANK' in key.upper()
        ]

        if not rank_fields:
            return None

        if stat_key:
            stat_normalized = stat_key.replace('-', '').lower()
            for field in rank_fields:
                if stat_normalized in field.lower():
                    return player_proj.get(field)

        # Fallback to the first available rank field
        return player_proj.get(rank_fields[0])

    def _get_stat_projection_value(self, player_proj, stat_key):
        if not player_proj or not stat_key:
            return None

        key = stat_key.upper()
        normalized = key.replace('-', '').replace('_', '')
        candidates = [key, normalized]
        mapped = PROJECTION_COLUMN_MAP.get(normalized) or PROJECTION_COLUMN_MAP.get(key)
        if mapped:
            candidates.append(mapped)

        for candidate in candidates:
            if not candidate:
                continue
            value = player_proj.get(candidate)
            if value in (None, '', '-'):
                continue
            try:
                return float(value)
            except (TypeError, ValueError):
                continue

        return None
PROJECTION_COLUMN_MAP = {
    'PRA': 'P-R-A',
    'PR': 'P-R',
    'PA': 'P-A',
    'RA': 'R-A',
    'BS': 'B-S',
    'PTS': 'PTS',
    'REB': 'REB',
    'AST': 'AST',
    'STL': 'STL',
    'BLK': 'BLK',
    'TO': 'TO',
    '3PM': '3PM'
}
