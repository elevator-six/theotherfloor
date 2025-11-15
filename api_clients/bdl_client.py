"""
Balldontlie (BDL) API Client
Handles requests for injury data and player status
"""

import requests
import time
import config
from difflib import get_close_matches


class BDLClient:
    """Client for Balldontlie API"""

    def __init__(self, api_key=None):
        """
        Initialize BDL client

        Args:
            api_key: str - Balldontlie API key (defaults to config)
        """
        self.api_key = api_key or config.BALLDONTLIE_API_KEY
        self.base_url = config.BDL_BASE_URL
        self.headers = {'Authorization': self.api_key}
        self.last_request_time = time.time()
        self.cached_injuries = []
        self.cache_timestamp = None
        self.player_cache = {}
        self.team_cache = {}

    def _make_request(self, endpoint, params=None):
        """
        Make a request to the BDL API with rate limiting

        Args:
            endpoint: str - API endpoint
            params: dict - Query parameters

        Returns:
            dict - API response data
        """
        # Rate limiting for free tier (5 requests per minute)
        current_time = time.time()
        time_since_last = current_time - self.last_request_time

        if time_since_last < 12:  # 5 requests per minute = 12 seconds between requests
            time.sleep(12 - time_since_last)

        url = f"{self.base_url}{endpoint}"

        try:
            response = requests.get(url, headers=self.headers, params=params, timeout=10)
            self.last_request_time = time.time()

            if response.status_code == 200:
                return response.json()
            elif response.status_code == 429:
                print(f"[BDL API] Rate limit exceeded. Waiting 60 seconds...")
                time.sleep(60)
                return self._make_request(endpoint, params)
            else:
                print(f"[BDL API ERROR] Status {response.status_code}: {response.text}")
                return None

        except requests.exceptions.Timeout:
            print(f"[BDL API ERROR] Request timeout for {endpoint}")
            return None
        except Exception as e:
            print(f"[BDL API ERROR] {e}")
            return None

    def get_player_injuries(self, force_refresh=False):
        """
        Get all current player injuries (with caching)

        Args:
            force_refresh: bool - Force refresh cache

        Returns:
            list - Player injury data
        """
        # Use cache if available and recent (within 5 minutes)
        if not force_refresh and self.cached_injuries and self.cache_timestamp:
            cache_age = time.time() - self.cache_timestamp
            if cache_age < 300:  # 5 minutes
                return self.cached_injuries

        response = self._make_request('/player_injuries', {'per_page': 100})

        if response and 'data' in response:
            self.cached_injuries = response['data']
            self.cache_timestamp = time.time()
            return self.cached_injuries

        return []

    def search_player(self, search_term, per_page=25):
        """Search for players by name."""
        params = {'search': search_term, 'per_page': per_page}
        response = self._make_request('/players', params)
        if response and 'data' in response:
            return response['data']
        return []

    def get_player_id_by_name(self, player_name):
        """Resolve a player's Balldontlie ID from their name."""
        cache_key = player_name.lower().strip()
        if cache_key in self.player_cache:
            return self.player_cache[cache_key]

        name_parts = [part for part in player_name.replace('-', ' ').split() if part]
        search_terms = [player_name]
        search_terms.extend(name_parts)
        if len(name_parts) >= 2:
            search_terms.append(' '.join(name_parts[:2]))
            search_terms.append(name_parts[-1])

        candidates = []
        tried_terms = set()
        for term in search_terms:
            normalized = term.lower().strip()
            if not normalized or normalized in tried_terms:
                continue
            tried_terms.add(normalized)
            results = self.search_player(term)
            if results:
                candidates = results
                break

        if not candidates:
            self.player_cache[cache_key] = None
            return None

        candidate_names = {
            f"{player['first_name']} {player['last_name']}": player['id']
            for player in candidates
        }

        exact_match = next(
            (pid for name, pid in candidate_names.items() if name.lower() == cache_key),
            None
        )
        if exact_match:
            self.player_cache[cache_key] = exact_match
            return exact_match

        best_match = get_close_matches(player_name, candidate_names.keys(), n=1, cutoff=0.6)
        if best_match:
            matched_id = candidate_names[best_match[0]]
            self.player_cache[cache_key] = matched_id
            return matched_id

        self.player_cache[cache_key] = None
        return None

    def get_player_recent_stats(self, player_id, limit=8):
        """Get recent game stats for a player."""
        if not player_id:
            return []

        from datetime import datetime, timedelta

        per_page = max(limit * 2, limit)
        params = {
            'player_ids[]': player_id,
            'per_page': per_page,
            'postseason': 'false'
        }

        today = datetime.utcnow().date()
        start_window = today - timedelta(days=90)
        params['start_date'] = start_window.strftime('%Y-%m-%d')
        params['end_date'] = today.strftime('%Y-%m-%d')
        params['seasons[]'] = today.year

        response = self._make_request('/stats', params)
        if not response or 'data' not in response:
            return []

        data = response['data']
        data.sort(key=lambda stat: stat.get('game', {}).get('date', ''), reverse=True)
        return data[:limit]

    def get_team_name(self, team_id):
        """Resolve team abbreviation/full name."""
        if not team_id:
            return None

        if team_id in self.team_cache:
            return self.team_cache[team_id]

        response = self._make_request('/teams', {'team_ids[]': team_id})
        if response and 'data' in response:
            for team in response['data']:
                if str(team.get('id')) == str(team_id):
                    name = team.get('abbreviation') or team.get('full_name') or team.get('name')
                    self.team_cache[team_id] = name
                    return name

        self.team_cache[team_id] = None
        return None

    def get_player_injury_status(self, player_name):
        """Return the latest injury report entry for a player if available."""
        injuries = self.get_player_injuries()
        player_lower = player_name.lower().strip()
        for injury in injuries:
            injury_player = injury.get('player', {})
            full_name = f"{injury_player.get('first_name', '')} {injury_player.get('last_name', '')}".strip()
            if full_name.lower() == player_lower:
                return {
                    'status': injury.get('status', 'Unknown'),
                    'details': injury.get('description') or injury.get('comment') or injury.get('note') or 'No additional info'
                }
        return {'status': 'Healthy', 'details': 'No current injury designation'}

    def get_active_players(self, team_id=None):
        """
        Get all active players

        Args:
            team_id: int - Filter by team ID (optional)

        Returns:
            list - Active player data
        """
        params = {'per_page': 100}

        if team_id:
            params['team_ids[]'] = team_id

        response = self._make_request('/players/active', params)

        if response and 'data' in response:
            return response['data']

        return []

    def check_player_status_change(self, previous_injuries):
        """
        Check for changes in injury status

        Args:
            previous_injuries: list - Previous injury data

        Returns:
            dict - Changed statuses {'new_out': [], 'returned': []}
        """
        current_injuries = self.get_player_injuries(force_refresh=True)

        # Build lookup dictionaries
        prev_dict = {
            inj['player']['id']: inj['status']
            for inj in previous_injuries
        }

        curr_dict = {
            inj['player']['id']: inj['status']
            for inj in current_injuries
        }

        changes = {
            'new_out': [],
            'returned': []
        }

        # Find players newly listed as "Out"
        for player_id, status in curr_dict.items():
            prev_status = prev_dict.get(player_id)

            if status == 'Out' and prev_status != 'Out':
                # Player is newly out
                injury_data = next(
                    (inj for inj in current_injuries if inj['player']['id'] == player_id),
                    None
                )
                if injury_data:
                    changes['new_out'].append(injury_data)

        # Find players who have returned
        for player_id, status in prev_dict.items():
            if status == 'Out' and player_id not in curr_dict:
                # Player was out but is now off injury report
                changes['returned'].append({'player_id': player_id})

        return changes

    def get_player_teammates(self, player_id):
        """
        Get teammates of a specific player

        Args:
            player_id: int - Player ID

        Returns:
            list - Teammate data
        """
        # First get the player to find their team
        response = self._make_request(f'/players/{player_id}')

        if not response or 'data' not in response:
            return []

        player_data = response['data']
        team_id = player_data.get('team', {}).get('id')

        if not team_id:
            return []

        # Get all active players on that team
        teammates = self.get_active_players(team_id=team_id)

        # Filter out the original player
        return [p for p in teammates if p['id'] != player_id]
