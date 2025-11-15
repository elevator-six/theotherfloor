"""
SportsGameOdds (SGO) API Client
Handles all requests to the SGO API for live odds data
"""

import requests
import time
from datetime import datetime, timedelta
from concurrent.futures import ThreadPoolExecutor, as_completed
from zoneinfo import ZoneInfo
import config


class SGOClient:
    """Client for SportsGameOdds API"""

    def __init__(self, api_key=None, slate_time_filter=None, game_filter=None):
        """
        Initialize SGO client

        Args:
            api_key: str - SGO API key (defaults to config)
            slate_time_filter: dict - Filter for specific game time
            game_filter: tuple - Filter for specific game by team abbreviations (team1, team2)
        """
        self.api_key = api_key or config.SGO_API_KEY
        self.base_url = config.SGO_BASE_URL
        self.headers = {'X-Api-Key': self.api_key}
        self.request_count = 0
        self.last_request_time = time.time()
        self.request_timeout = 30  # seconds
        self.max_concurrent_requests = 4
        self.concurrent_days_threshold = 14
        self.event_cache = {}
        self.slate_time_filter = slate_time_filter
        self.game_filter = game_filter

    def _make_request(self, endpoint, params=None):
        """
        Make a request to the SGO API with rate limiting

        Args:
            endpoint: str - API endpoint (e.g., '/events')
            params: dict - Query parameters

        Returns:
            dict - API response data
        """
        # Simple rate limiting
        current_time = time.time()
        time_since_last = current_time - self.last_request_time

        if time_since_last < 1.2:  # Ensure at least 1.2 seconds between requests
            time.sleep(1.2 - time_since_last)

        url = f"{self.base_url}{endpoint}"

        try:
            response = requests.get(url, headers=self.headers, params=params, timeout=self.request_timeout)
            self.last_request_time = time.time()
            self.request_count += 1

            if response.status_code == 200:
                return response.json()
            elif response.status_code == 429:
                print(f"[SGO API] Rate limit exceeded. Waiting 60 seconds...")
                time.sleep(60)
                return self._make_request(endpoint, params)  # Retry
            elif response.status_code == 404:
                # Some filters (playerID, narrow date ranges) return 404 when no events exist
                return {'success': False, 'data': []}
            else:
                print(f"[SGO API ERROR] Status {response.status_code}: {response.text}")
                return None

        except requests.exceptions.Timeout:
            print(f"[SGO API ERROR] Request timeout for {endpoint}")
            return None
        except Exception as e:
            print(f"[SGO API ERROR] {e}")
            return None

    def set_slate_time_filter(self, slate_filter):
        """Update the slate time filter (None to disable)."""
        self.slate_time_filter = slate_filter

    def _parse_event_start_time(self, event):
        def parse_value(value):
            if not value:
                return None
            value = value.replace('Z', '+00:00')
            try:
                return datetime.fromisoformat(value)
            except ValueError:
                return None

        status = event.get('status') or {}
        candidates = [
            event.get('startTime'),
            event.get('start'),
            event.get('startsAt'),
            status.get('startsAt'),
            status.get('startTime'),
            status.get('start'),
            status.get('scheduled')
        ]

        for candidate in candidates:
            parsed = parse_value(candidate) if candidate else None
            if parsed:
                return parsed

        return None

    def _filter_events_by_slate_time(self, events):
        if not self.slate_time_filter:
            return events

        target_time = self.slate_time_filter.get('time')
        tz: ZoneInfo = self.slate_time_filter.get('timezone')
        if not target_time or not tz:
            return events

        today_local = datetime.now(tz).date()
        strict_matches = []
        loose_matches = []

        for event in events:
            start_dt = self._parse_event_start_time(event)
            if not start_dt:
                continue
            start_local = start_dt.astimezone(tz)
            if start_local.hour == target_time.hour and start_local.minute == target_time.minute:
                loose_matches.append(event)
                if start_local.date() == today_local:
                    strict_matches.append(event)

        return strict_matches if strict_matches else loose_matches

    def _filter_events_by_game(self, events):
        """Filter events by specific game matchup.

        Args:
            events: list - List of event dictionaries

        Returns:
            list - Filtered events matching the specified teams
        """
        if not self.game_filter:
            return events

        team1, team2 = self.game_filter
        matched_events = []

        for event in events:
            teams = event.get('teams') or {}
            home = teams.get('home', {})
            away = teams.get('away', {})

            # Get team abbreviations/names (try short first, then medium)
            home_short = (home.get('names', {}).get('short') or '').upper()
            home_medium = (home.get('names', {}).get('medium') or '').upper()
            away_short = (away.get('names', {}).get('short') or '').upper()
            away_medium = (away.get('names', {}).get('medium') or '').upper()

            # Check if both teams match (in either order)
            home_teams = {home_short, home_medium} - {''}
            away_teams = {away_short, away_medium} - {''}

            if (team1 in home_teams and team2 in away_teams) or \
               (team2 in home_teams and team1 in away_teams):
                matched_events.append(event)

        return matched_events

    def get_live_nba_events(self, include_odds=True):
        """
        Get all live NBA events with odds

        Args:
            include_odds: bool - Include odds in response

        Returns:
            list - Live NBA events
        """
        params = {
            'leagueID': config.LEAGUE_ID,
            'live': 'true',
            'oddsAvailable': 'true' if include_odds else 'false'
        }

        response = self._make_request('/events', params)

        if response and response.get('success'):
            events = response.get('data', [])
            events = self._filter_events_by_slate_time(events)
            events = self._filter_events_by_game(events)
            return events

        return []

    def get_upcoming_nba_events(self, hours_ahead=24):
        """
        Get upcoming NBA events

        Args:
            hours_ahead: int - How many hours ahead to look

        Returns:
            list - Upcoming NBA events
        """
        from datetime import datetime, timedelta

        starts_after = datetime.now().isoformat()
        starts_before = (datetime.now() + timedelta(hours=hours_ahead)).isoformat()

        params = {
            'leagueID': config.LEAGUE_ID,
            'startsAfter': starts_after,
            'startsBefore': starts_before,
            'oddsAvailable': 'true'
        }

        response = self._make_request('/events', params)

        if response and response.get('success'):
            events = response.get('data', [])
            events = self._filter_events_by_slate_time(events)
            events = self._filter_events_by_game(events)
            return events

        return []

    def get_player_props_for_event(self, event_id):
        """
        Get all player props for a specific event

        Args:
            event_id: str - SGO event ID

        Returns:
            dict - Player props organized by player
        """
        params = {
            'eventID': event_id,
            'oddsAvailable': 'true'
        }

        response = self._make_request('/events', params)

        if not response or not response.get('success'):
            return {}

        events = response.get('data', [])
        if not events:
            return {}

        event = events[0]
        odds = event.get('odds', {})

        # Organize props by player
        player_props = {}

        for odd_id, odd_data in odds.items():
            # Filter for player props (not team props)
            stat_entity_id = odd_data.get('statEntityID', '')

            # Skip team-level props
            if stat_entity_id in ['home', 'away', 'all']:
                continue

            # Get player info
            players = event.get('players', {})
            if stat_entity_id not in players:
                continue

            player_info = players[stat_entity_id]
            player_name = player_info.get('name', '')

            if player_name not in player_props:
                player_props[player_name] = []

            # Add this prop
            player_props[player_name].append({
                'oddID': odd_id,
                'stat': odd_data.get('statID'),
                'marketName': odd_data.get('marketName'),
                'bookOdds': odd_data.get('bookOdds'),
                'fairOdds': odd_data.get('fairOdds'),
                'byBookmaker': odd_data.get('byBookmaker', {})
            })

        return player_props

    def get_event_by_id(self, event_id, include_odds=True):
        """Fetch a single event by ID (cached)."""
        if not event_id:
            return None

        cache_key = (event_id, include_odds)
        if cache_key in self.event_cache:
            return self.event_cache[cache_key]

        params = {
            'eventID': event_id,
            'oddsAvailable': 'true' if include_odds else 'false'
        }

        response = self._make_request('/events', params)
        if response and response.get('success'):
            events = response.get('data', [])
            if events:
                event = events[0]
                self.event_cache[cache_key] = event
                return event

        return None

    def get_all_player_props_today(self):
        """
        Get all player props for today's games

        Returns:
            list of dict - All player props
        """
        # Get today's events
        events = self.get_upcoming_nba_events(hours_ahead=24)

        all_props = []

        for event in events:
            event_id = event.get('eventID')
            if not event_id:
                continue

            # Get odds for this event
            odds = event.get('odds', {})
            players = event.get('players', {})

            for odd_id, odd_data in odds.items():
                stat_entity_id = odd_data.get('statEntityID', '')

                # Skip team props
                if stat_entity_id in ['home', 'away', 'all']:
                    continue

                # Get player info
                if stat_entity_id not in players:
                    continue

                player_info = players[stat_entity_id]

                prop = {
                    'eventID': event_id,
                    'playerID': stat_entity_id,
                    'playerName': player_info.get('name', ''),
                    'oddID': odd_id,
                    'stat': odd_data.get('statID'),
                    'marketName': odd_data.get('marketName'),
                    'fairOdds': odd_data.get('fairOdds'),
                    'bookOdds': odd_data.get('bookOdds'),
                    'byBookmaker': odd_data.get('byBookmaker', {}),
                    'opposingOddID': odd_data.get('opposingOddID')
                }

                all_props.append(prop)

        return all_props

    def _fetch_events(self, params, max_events=200):
        """Fetch events with cursor handling."""
        events = []
        cursor = None
        while True:
            query = params.copy()
            if cursor:
                query['cursor'] = cursor
            response = self._make_request('/events', query)
            if not response or 'data' not in response:
                break
            events.extend(response['data'])
            cursor = response.get('nextCursor')
            if not cursor or len(events) >= max_events:
                break
        return events

    def _fetch_events_concurrent(self, params_list, max_events=200):
        """Fetch events concurrently across multiple parameter sets."""
        events = []
        if not params_list:
            return events

        max_workers = min(self.max_concurrent_requests, len(params_list)) or 1
        with ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = [executor.submit(self._fetch_events, params, max_events) for params in params_list]
            for future in as_completed(futures):
                try:
                    chunk = future.result()
                    events.extend(chunk)
                    if len(events) >= max_events:
                        break
                except Exception as exc:
                    print(f"[SGO API] Concurrent fetch failed: {exc}")

        return events[:max_events]

    def _build_time_chunks(self, start_dt, end_dt, chunk_days):
        """Split a time window into smaller chunks for concurrent fetching."""
        if chunk_days <= 0:
            return [(start_dt, end_dt)]

        chunks = []
        cursor_end = end_dt
        while cursor_end > start_dt:
            cursor_start = max(cursor_end - timedelta(days=chunk_days), start_dt)
            chunks.append((cursor_start, cursor_end))
            cursor_end = cursor_start
        return chunks

    def get_recent_events(self, days_back=30, include_odds=False, finalized=True, limit=200, player_ids=None):
        """Fetch recent events within a time window."""
        now = datetime.utcnow()
        start_dt = now - timedelta(days=days_back)
        end_dt = now
        starts_before = end_dt.isoformat()
        starts_after = start_dt.isoformat()
        params = {
            'leagueID': config.LEAGUE_ID,
            'limit': 100,
            'oddsAvailable': 'true' if include_odds else 'false'
        }
        if finalized is not None:
            params['finalized'] = 'true' if finalized else 'false'
        if player_ids:
            if isinstance(player_ids, (list, tuple, set)):
                params['playerID'] = ','.join(player_ids)
            else:
                params['playerID'] = str(player_ids)

        use_concurrency = days_back >= self.concurrent_days_threshold

        if not use_concurrency:
            params['startsAfter'] = starts_after
            params['startsBefore'] = starts_before
            return self._fetch_events(params, max_events=limit)

        chunk_days = max(
            max(1, days_back // max(1, self.max_concurrent_requests)),
            max(3, self.concurrent_days_threshold // 2)
        )
        chunks = self._build_time_chunks(start_dt, end_dt, chunk_days)
        params_list = []
        for chunk_start, chunk_end in chunks:
            chunk_params = params.copy()
            chunk_params['startsAfter'] = chunk_start.isoformat()
            chunk_params['startsBefore'] = chunk_end.isoformat()
            params_list.append(chunk_params)

        events = self._fetch_events_concurrent(params_list, max_events=limit)
        events.sort(key=lambda event: event.get('startTime') or event.get('start') or event.get('startsAt') or '', reverse=True)
        return events

    def get_player_recent_box_scores(self, player_id, limit=8):
        """Return recent finalized events with player stats."""
        if not player_id:
            return []

        fetch_limit = max(limit * 3, limit)
        events = self.get_recent_events(
            days_back=40,
            include_odds=False,
            finalized=True,
            limit=fetch_limit,
            player_ids=[player_id]
        )

        if not events:
            events = self.get_recent_events(
                days_back=40,
                include_odds=False,
                finalized=True,
                limit=fetch_limit,
                player_ids=None
            )

        player_games = []
        normalized_id = player_id.lower() if player_id else ''

        for event in events:
            results_game = (event.get('results') or {}).get('game') or {}
            player_stats = results_game.get(player_id)

            if not player_stats:
                players = event.get('players') or {}
                target_ids = []
                if isinstance(players, dict):
                    for entry in players.values():
                        pid = entry.get('playerID', '').lower()
                        alias = entry.get('alias', '').lower()
                        if pid == normalized_id or alias == normalized_id:
                            target_ids.append(entry.get('playerID'))
                elif isinstance(players, list):
                    for entry in players:
                        pid = entry.get('playerID', '').lower()
                        alias = entry.get('alias', '').lower()
                        if pid == normalized_id or alias == normalized_id:
                            target_ids.append(entry.get('playerID'))
                for candidate in target_ids:
                    stats_candidate = results_game.get(candidate)
                    if stats_candidate:
                        player_stats = stats_candidate
                        break

            if not player_stats:
                continue

            stats_source = player_stats.get('stats') if isinstance(player_stats, dict) else None
            stats_source = stats_source or player_stats

            start_time = (
                event.get('startTime') or
                event.get('start') or
                event.get('startsAt') or
                event.get('status', {}).get('startsAt')
            )

            player_games.append({
                'date': start_time,
                'stats': stats_source,
                'event': event
            })
            if len(player_games) >= limit:
                break

        player_games.sort(key=lambda item: item.get('date') or '', reverse=True)
        return player_games[:limit]
