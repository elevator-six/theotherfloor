"""
Database-backed data loader for projections
Works with ProjectionData model instead of CSV files
"""

from datetime import datetime
from models import db, ProjectionData
import pandas as pd
import io


class ProjectionsLoader:
    """Loads and manages RotoGrinders projections data from database"""

    def __init__(self):
        """Initialize the loader"""
        self.projections_df = None
        self.last_loaded = None
        self.player_lookup = {}

    def load_projections(self):
        """
        Load projections from database (latest batch only)

        Returns:
            pandas.DataFrame - Loaded projections
        """
        try:
            # Query only latest projections
            latest_projections = ProjectionData.query.filter_by(is_latest=True).all()

            if not latest_projections:
                print("[DATA LOADER] No projections found in database")
                return None

            # Convert to DataFrame
            data = [proj.to_dict() for proj in latest_projections]
            self.projections_df = pd.DataFrame(data)
            self.last_loaded = datetime.now()

            # Build player lookup for faster access
            self._build_player_lookup()

            print(f"[DATA LOADER] Loaded {len(self.projections_df)} player projections from database")
            return self.projections_df

        except Exception as e:
            print(f"[DATA LOADER ERROR] Failed to load projections: {e}")
            return None

    def _build_player_lookup(self):
        """Build a lookup dictionary for fast player access"""
        self.player_lookup = {}

        for idx, row in self.projections_df.iterrows():
            player_name = str(row['PLAYER']).strip().lower()
            self.player_lookup[player_name] = row.to_dict()

    def get_player_projection(self, player_name):
        """
        Get projection data for a specific player

        Args:
            player_name: str - Player name to look up

        Returns:
            dict or None - Player projection data
        """
        if not self.player_lookup:
            self.load_projections()

        player_name_lower = player_name.strip().lower()

        # Try exact match first
        if player_name_lower in self.player_lookup:
            return self.player_lookup[player_name_lower]

        # Try partial match
        for name, data in self.player_lookup.items():
            if player_name_lower in name or name in player_name_lower:
                return data

        return None

    def get_player_percentiles(self, player_name, stat):
        """
        Get simulation percentiles for a player's specific stat

        Args:
            player_name: str - Player name
            stat: str - Stat column (e.g., 'PTS', 'REB', 'AST')

        Returns:
            dict - Percentile data for the stat
        """
        player_data = self.get_player_projection(player_name)

        if not player_data:
            return None

        percentiles = {
            'SIM15TH': player_data.get('SIM15TH'),
            'SIM33RD': player_data.get('SIM33RD'),
            'SIM50TH': player_data.get('SIM50TH'),
            'SIM66TH': player_data.get('SIM66TH'),
            'SIM85TH': player_data.get('SIM85TH'),
            'SIM90TH': player_data.get('SIM90TH'),
            'SIM99TH': player_data.get('SIM99TH'),
            'PROJECTION': player_data.get(stat)
        }

        return percentiles

    def get_injured_players(self):
        """
        Get list of players with injury status

        Returns:
            list of dict - Players with injury markers
        """
        if self.projections_df is None:
            return []

        injured = self.projections_df[
            self.projections_df['INJURY'].notna() &
            (self.projections_df['INJURY'] != '') &
            (self.projections_df['INJURY'] != '-')
        ]

        return injured[['PLAYER', 'INJURY', 'TEAM']].to_dict('records')

    def get_players_by_team(self, team_abbrev):
        """
        Get all players for a specific team

        Args:
            team_abbrev: str - Team abbreviation (e.g., 'LAL', 'GSW')

        Returns:
            list of dict - Players on the team
        """
        if self.projections_df is None:
            return []

        team_players = self.projections_df[
            self.projections_df['TEAM'].str.upper() == team_abbrev.upper()
        ]

        return team_players[['PLAYER', 'POS', 'MINUTES']].to_dict('records')

    def reload_if_modified(self):
        """
        Reload projections from database
        This is called periodically to pick up new CSV uploads
        """
        try:
            # Check if there are newer projections
            latest = ProjectionData.query.filter_by(is_latest=True).first()

            if not latest:
                return False

            if self.last_loaded is None or latest.created_at > self.last_loaded:
                print("[DATA LOADER] New projections detected, reloading...")
                self.load_projections()
                return True

        except Exception as e:
            print(f"[DATA LOADER ERROR] Failed to check for updates: {e}")

        return False


def ingest_csv_to_database(csv_content):
    """
    Ingest CSV content into database

    Args:
        csv_content: str - CSV file content as string

    Returns:
        tuple - (success: bool, message: str, batch_id: str)
    """
    try:
        # Parse CSV
        df = pd.read_csv(io.StringIO(csv_content))

        # Validate required columns
        required_cols = ['PLAYER']
        if not all(col in df.columns for col in required_cols):
            return False, f"CSV missing required columns. Need at least: {required_cols}", None

        # Create batch ID
        batch_id = datetime.utcnow().strftime('%Y%m%d%H%M%S')

        # Mark all existing projections as not latest
        ProjectionData.query.update({'is_latest': False})

        # Insert new projections
        count = 0
        for idx, row in df.iterrows():
            projection = ProjectionData(
                player_name=row.get('PLAYER', '').strip(),
                team=row.get('TEAM'),
                position=row.get('POS'),
                opponent=row.get('OPP'),
                minutes=_safe_float(row.get('MINUTES')),
                pts=_safe_float(row.get('PTS')),
                reb=_safe_float(row.get('REB')),
                ast=_safe_float(row.get('AST')),
                stl=_safe_float(row.get('STL')),
                blk=_safe_float(row.get('BLK')),
                to=_safe_float(row.get('TO')),
                fg3m=_safe_float(row.get('3PM')),
                p_r_a=_safe_float(row.get('P-R-A')),
                p_r=_safe_float(row.get('P-R')),
                p_a=_safe_float(row.get('P-A')),
                r_a=_safe_float(row.get('R-A')),
                b_s=_safe_float(row.get('B-S')),
                sim_15th=_safe_float(row.get('SIM15TH')),
                sim_33rd=_safe_float(row.get('SIM33RD')),
                sim_50th=_safe_float(row.get('SIM50TH')),
                sim_66th=_safe_float(row.get('SIM66TH')),
                sim_85th=_safe_float(row.get('SIM85TH')),
                sim_90th=_safe_float(row.get('SIM90TH')),
                sim_99th=_safe_float(row.get('SIM99TH')),
                injury_status=row.get('INJURY'),
                upload_batch_id=batch_id,
                is_latest=True
            )
            db.session.add(projection)
            count += 1

        db.session.commit()

        return True, f"Successfully ingested {count} player projections", batch_id

    except Exception as e:
        db.session.rollback()
        return False, f"Error ingesting CSV: {str(e)}", None


def _safe_float(value):
    """Safely convert value to float, return None if conversion fails"""
    if pd.isna(value) or value == '' or value == '-':
        return None
    try:
        return float(value)
    except (ValueError, TypeError):
        return None
