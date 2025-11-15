"""
Algorithm 1: Fat Finger & Arbitrage Scanner
Finds market-wide errors and arbitrage opportunities
"""

import config
from utils.odds_converter import american_to_implied_probability, detect_arbitrage


class FatFingerScanner:
    """Scans for fat finger errors and arbitrage opportunities"""

    def __init__(self, sgo_client):
        """
        Initialize scanner

        Args:
            sgo_client: SGOClient - Instance of SGO API client
        """
        self.sgo_client = sgo_client
        self.alerts = []

    def scan_for_anomalies(self):
        """
        Scan all available props for fat fingers and arbitrage

        Returns:
            list - List of alerts
        """
        self.alerts = []

        # Get all player props for today
        all_props = self.sgo_client.get_all_player_props_today()

        # Filter out quarter/half props - only analyze full game
        # DISABLED FOR NOW - keeping all props
        # filtered_props = []
        # for prop in all_props:
        #     odd_id = prop.get('oddID', '').lower()
        #     if '-1q-' in odd_id or '-2q-' in odd_id or '-3q-' in odd_id or '-4q-' in odd_id:
        #         continue  # Skip quarter props
        #     if '-1h-' in odd_id or '-2h-' in odd_id:
        #         continue  # Skip half props
        #     filtered_props.append(prop)

        # Group props by player + stat
        prop_groups = {}

        for prop in all_props:  # Using all_props instead of filtered_props
            key = f"{prop['playerName']}_{prop['stat']}"

            if key not in prop_groups:
                prop_groups[key] = []

            prop_groups[key].append(prop)

        # Analyze each prop group
        for prop_key, props in prop_groups.items():
            self._analyze_prop_group(props)

        return self.alerts

    def _analyze_prop_group(self, props):
        """
        Analyze a group of props for the same player/stat (filtered by bookmakers)

        Args:
            props: list - List of props for same player/stat
        """
        if not props:
            return

        # Get all bookmaker odds for this prop (filtered)
        all_bookmaker_odds = []

        for prop in props:
            by_bookmaker = prop.get('byBookmaker', {})

            for bookmaker_id, book_data in by_bookmaker.items():
                # Filter by configured bookmakers
                if config.BOOKMAKERS_TO_SCAN and bookmaker_id not in config.BOOKMAKERS_TO_SCAN:
                    continue

                if not book_data.get('available'):
                    continue

                odds = book_data.get('odds')
                over_under = book_data.get('overUnder')

                if odds and over_under:
                    all_bookmaker_odds.append({
                        'bookmaker': bookmaker_id,
                        'odds': odds,
                        'line': over_under,
                        'prop': prop
                    })

        if len(all_bookmaker_odds) < 2:
            return

        # Check for fat fingers
        self._check_fat_fingers(all_bookmaker_odds)

        # Check for arbitrage
        self._check_arbitrage(all_bookmaker_odds)

    def _check_fat_fingers(self, bookmaker_odds):
        """
        Check for fat finger errors (outlier odds)

        Args:
            bookmaker_odds: list - All bookmaker odds for this prop
        """
        if len(bookmaker_odds) < 3:
            return

        # Convert all odds to implied probability
        odds_with_prob = []
        for book_odds in bookmaker_odds:
            try:
                odds_value = int(book_odds['odds'].replace('+', ''))
                implied_prob = american_to_implied_probability(odds_value)

                odds_with_prob.append({
                    **book_odds,
                    'odds_value': odds_value,
                    'implied_prob': implied_prob
                })
            except:
                continue

        if len(odds_with_prob) < 3:
            return

        # Calculate median and standard deviation
        import numpy as np

        probs = [o['implied_prob'] for o in odds_with_prob]
        median_prob = np.median(probs)
        std_prob = np.std(probs)

        # Find outliers (more than 2 standard deviations from median)
        for book_data in odds_with_prob:
            deviation = abs(book_data['implied_prob'] - median_prob)

            if deviation > (2 * std_prob) and deviation > 0.15:  # At least 15% deviation
                # This is likely a fat finger!
                prop = book_data['prop']

                # Determine side from oddID (much more reliable than market name)
                odd_id = prop.get('oddID', '').lower()
                if odd_id.endswith('-over') or 'ou-over' in odd_id:
                    side = 'OVER'
                elif odd_id.endswith('-under') or 'ou-under' in odd_id:
                    side = 'UNDER'
                else:
                    side = 'UNKNOWN'

                self.alerts.append({
                    'type': 'FAT_FINGER',
                    'player': prop['playerName'],
                    'stat': prop['stat'],
                    'market': prop['marketName'],
                    'side': side,
                    'bookmaker': book_data['bookmaker'],
                    'odds': book_data['odds'],
                    'line': book_data['line'],
                    'median_odds': median_prob,
                    'deviation': deviation * 100
                })

    def _check_arbitrage(self, bookmaker_odds):
        """
        Check for arbitrage opportunities

        Args:
            bookmaker_odds: list - All bookmaker odds for this prop
        """
        # Group by line value
        lines = {}
        for book_odds in bookmaker_odds:
            line = book_odds['line']
            if line not in lines:
                lines[line] = []
            lines[line].append(book_odds)

        # For each line, find best "over" and best "under" odds
        for line_value, line_odds in lines.items():
            # We need to find opposing sides
            # In SGO API, we'd need to check for opposing oddID

            # For simplicity, check if we have both positive and negative odds
            positive_odds = []
            negative_odds = []

            for book_odds in line_odds:
                try:
                    odds_val = int(book_odds['odds'].replace('+', ''))
                    if odds_val > 0:
                        positive_odds.append(book_odds)
                    else:
                        negative_odds.append(book_odds)
                except:
                    continue

            # Simple arb check: if we have both sides available
            if positive_odds and negative_odds:
                # Find best odds on each side
                best_over = max(positive_odds, key=lambda x: int(x['odds'].replace('+', '')))
                best_under = min(negative_odds, key=lambda x: int(x['odds'].replace('+', '')))

                # Check if it's an arbitrage
                try:
                    over_odds = int(best_over['odds'].replace('+', ''))
                    under_odds = int(best_under['odds'].replace('+', ''))

                    arb_result = detect_arbitrage(over_odds, under_odds)

                    if arb_result['is_arb']:
                        prop = best_over['prop']

                        self.alerts.append({
                            'type': 'ARBITRAGE',
                            'player': prop['playerName'],
                            'stat': prop['stat'],
                            'market': prop['marketName'],
                            'line': line_value,
                            'over_bookmaker': best_over['bookmaker'],
                            'over_odds': best_over['odds'],
                            'under_bookmaker': best_under['bookmaker'],
                            'under_odds': best_under['odds'],
                            'profit_percentage': arb_result['profit_percentage']
                        })
                except:
                    continue

    def get_top_alerts(self, limit=10):
        """
        Get top alerts sorted by priority

        Args:
            limit: int - Max alerts to return

        Returns:
            list - Top alerts
        """
        # Sort: arbitrage first, then fat fingers by deviation
        sorted_alerts = sorted(
            self.alerts,
            key=lambda x: (
                0 if x['type'] == 'ARBITRAGE' else 1,
                -x.get('profit_percentage', 0),
                -x.get('deviation', 0)
            )
        )

        return sorted_alerts[:limit]
