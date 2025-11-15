"""
Algorithm 3: Injury News Scanner
Monitors injury status changes and finds stale lines
"""

import config
from datetime import datetime


class InjuryScanner:
    """Scans for injury status changes and identifies stale lines"""

    def __init__(self, bdl_client, sgo_client, projections_loader):
        """
        Initialize scanner

        Args:
            bdl_client: BDLClient - Instance of Balldontlie API client
            sgo_client: SGOClient - Instance of SGO API client
            projections_loader: ProjectionsLoader - Instance of projections loader
        """
        self.bdl_client = bdl_client
        self.sgo_client = sgo_client
        self.projections_loader = projections_loader
        self.previous_injuries = []
        self.stale_line_alerts = []

    def scan_for_injury_changes(self):
        """
        Scan for injury status changes

        Returns:
            dict - Changes in injury status
        """
        current_injuries = self.bdl_client.get_player_injuries()

        if not self.previous_injuries:
            # First run, just store current state
            self.previous_injuries = current_injuries
            return {'new_out': [], 'returned': []}

        # Check for changes
        changes = self.bdl_client.check_player_status_change(self.previous_injuries)

        # Update previous state
        self.previous_injuries = current_injuries

        # Analyze changes for stale lines
        if changes['new_out']:
            self._find_stale_lines_from_injuries(changes['new_out'])

        return changes

    def _find_stale_lines_from_injuries(self, newly_out_players):
        """
        Find stale lines when key players get injured

        Args:
            newly_out_players: list - Players newly listed as "Out"
        """
        self.stale_line_alerts = []

        for injury_data in newly_out_players:
            player = injury_data['player']
            player_name = f"{player['first_name']} {player['last_name']}"
            team_id = player.get('team_id')

            print(f"[INJURY SCANNER] {player_name} is now OUT. Scanning teammates...")

            # Get teammates
            teammates = self.bdl_client.get_player_teammates(player['id'])

            # For each key teammate, check if their props are available
            for teammate in teammates[:5]:  # Top 5 teammates
                teammate_name = f"{teammate['first_name']} {teammate['last_name']}"

                # Check RG projections for this teammate
                teammate_proj = self.projections_loader.get_player_projection(teammate_name)

                if not teammate_proj:
                    continue

                # Get current props for this teammate
                all_props = self.sgo_client.get_all_player_props_today()
                teammate_props = [p for p in all_props if p['playerName'].lower() == teammate_name.lower()]

                if not teammate_props:
                    continue

                # Flag these as potentially stale (bookmakers may not have adjusted yet)
                for prop in teammate_props[:3]:  # Top 3 props
                    self.stale_line_alerts.append({
                        'type': 'STALE_LINE',
                        'teammate': teammate_name,
                        'injured_player': player_name,
                        'stat': prop['stat'],
                        'market': prop.get('marketName'),
                        'current_odds': prop.get('fairOdds'),
                        'reason': f"{player_name} OUT",
                        'timestamp': datetime.now().isoformat()
                    })

    def get_stale_line_alerts(self):
        """
        Get all current stale line alerts

        Returns:
            list - Stale line alerts
        """
        return self.stale_line_alerts

    def monitor_injuries_continuously(self):
        """
        Continuously monitor for injury changes
        This should be called in a loop
        """
        import time

        while True:
            try:
                changes = self.scan_for_injury_changes()

                if changes['new_out']:
                    print(f"[INJURY SCANNER] Found {len(changes['new_out'])} new injuries!")

                time.sleep(config.INJURY_SCAN_INTERVAL_SECONDS)

            except Exception as e:
                print(f"[INJURY SCANNER ERROR] {e}")
                time.sleep(60)
