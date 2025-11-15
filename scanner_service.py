"""
Background scanner service
Runs scanners continuously and stores alerts in database
"""

import time
import threading
from datetime import datetime
from models import db, Alert, ScannerStatus
from data_loader import ProjectionsLoader
from api_clients.sgo_client import SGOClient
from api_clients.bdl_client import BDLClient
from scanners.ev_scanner import EVScanner
from scanners.fat_finger_scanner import FatFingerScanner
from scanners.injury_scanner import InjuryScanner
import config


class ScannerService:
    """Background service that runs all scanners"""

    def __init__(self, app):
        """
        Initialize scanner service

        Args:
            app: Flask app instance (for app context)
        """
        self.app = app
        self.running = False
        self.projections_loader = None
        self.sgo_client = None
        self.bdl_client = None
        self.ev_scanner = None
        self.fat_finger_scanner = None
        self.injury_scanner = None

        # Thread references
        self.threads = []

    def initialize_components(self):
        """Initialize all scanner components"""
        with self.app.app_context():
            if self.app.debug:
                print("[SCANNER SERVICE] Initializing components...")

            # Initialize data loader
            self.projections_loader = ProjectionsLoader()
            df = self.projections_loader.load_projections()

            if df is None and self.app.debug:
                print("[SCANNER SERVICE WARNING] No projections loaded. Waiting for CSV upload...")

            # Initialize API clients
            self.sgo_client = SGOClient()
            self.bdl_client = BDLClient()

            # Initialize scanners
            self.ev_scanner = EVScanner(self.sgo_client, self.projections_loader)
            self.fat_finger_scanner = FatFingerScanner(self.sgo_client)
            self.injury_scanner = InjuryScanner(self.bdl_client, self.sgo_client, self.projections_loader)

            # Initialize scanner status records
            self._init_scanner_status('ev_scanner')
            self._init_scanner_status('fat_finger_scanner')
            self._init_scanner_status('injury_scanner')

            if self.app.debug:
                print("[SCANNER SERVICE] Initialization complete!")

    def _init_scanner_status(self, scanner_name):
        """Initialize or get scanner status record"""
        status = ScannerStatus.query.filter_by(scanner_name=scanner_name).first()
        if not status:
            status = ScannerStatus(scanner_name=scanner_name, is_running=False)
            db.session.add(status)
            db.session.commit()

    def _update_scanner_status(self, scanner_name, is_running=None, error=None):
        """Update scanner status in database"""
        try:
            status = ScannerStatus.query.filter_by(scanner_name=scanner_name).first()
            if status:
                if is_running is not None:
                    status.is_running = is_running
                if error is not None:
                    status.last_error = error
                status.last_scan_at = datetime.utcnow()
                status.scan_count += 1
                db.session.commit()
        except Exception as e:
            print(f"[SCANNER SERVICE] Failed to update status: {e}")
            db.session.rollback()

    def run_ev_scanner_loop(self):
        """Run EV scanner continuously"""
        with self.app.app_context():
            while self.running:
                try:
                    if self.app.debug:
                        print("[EV SCANNER] Scanning for EV opportunities...")

                    # Reload projections if modified
                    self.projections_loader.reload_if_modified()

                    # Run scanner
                    self.ev_scanner.scan_for_ev_bets()
                    ev_bets = self.ev_scanner.get_top_ev_bets(limit=50, sort_by='ev')

                    # Store in database
                    self._store_alerts(ev_bets, alert_type='ev')

                    # Update status
                    self._update_scanner_status('ev_scanner', is_running=True)

                    time.sleep(config.SCAN_INTERVAL_SECONDS)

                except Exception as e:
                    print(f"[EV SCANNER ERROR] {e}")
                    self._update_scanner_status('ev_scanner', is_running=False, error=str(e))
                    time.sleep(60)

    def run_fat_finger_scanner_loop(self):
        """Run fat finger scanner continuously"""
        with self.app.app_context():
            while self.running:
                try:
                    if self.app.debug:
                        print("[FAT FINGER SCANNER] Scanning for anomalies...")

                    # Run scanner
                    self.fat_finger_scanner.scan_for_anomalies()
                    alerts = self.fat_finger_scanner.get_top_alerts(limit=20)

                    # Store in database
                    # Note: Fat finger alerts have different structure
                    # We'll adapt them to our Alert model
                    self._store_fat_finger_alerts(alerts)

                    # Update status
                    self._update_scanner_status('fat_finger_scanner', is_running=True)

                    time.sleep(config.SCAN_INTERVAL_SECONDS)

                except Exception as e:
                    print(f"[FAT FINGER SCANNER ERROR] {e}")
                    self._update_scanner_status('fat_finger_scanner', is_running=False, error=str(e))
                    time.sleep(60)

    def run_injury_scanner_loop(self):
        """Run injury scanner continuously"""
        with self.app.app_context():
            while self.running:
                try:
                    if self.app.debug:
                        print("[INJURY SCANNER] Checking for injury updates...")

                    # Run scanner
                    self.injury_scanner.scan_for_injury_changes()
                    alerts = self.injury_scanner.get_stale_line_alerts()

                    # Store in database
                    self._store_injury_alerts(alerts)

                    # Update status
                    self._update_scanner_status('injury_scanner', is_running=True)

                    time.sleep(config.INJURY_SCAN_INTERVAL_SECONDS)

                except Exception as e:
                    print(f"[INJURY SCANNER ERROR] {e}")
                    self._update_scanner_status('injury_scanner', is_running=False, error=str(e))
                    time.sleep(60)

    def _store_alerts(self, ev_bets, alert_type='ev'):
        """Store EV bets as alerts in database"""
        try:
            # Deactivate old alerts (older than 1 hour)
            cutoff_time = datetime.utcnow()
            Alert.query.filter(
                Alert.alert_type == alert_type,
                Alert.created_at < cutoff_time
            ).update({'is_active': False})

            # Store new alerts
            for bet in ev_bets:
                # Check if this exact alert already exists (within last minute)
                existing = Alert.query.filter(
                    Alert.player_name == bet.get('player'),
                    Alert.stat == bet.get('stat'),
                    Alert.bookmaker == bet.get('bookmaker'),
                    Alert.side == bet.get('side'),
                    Alert.is_active == True
                ).first()

                line_value = self._safe_float(bet.get('line'))
                projection_value = self._safe_float(bet.get('projection'))
                delta_value = self._calculate_delta(projection_value, line_value)

                if existing:
                    # Update existing alert
                    existing.line = line_value
                    existing.odds = bet.get('odds')
                    existing.ev_percentage = bet.get('ev_percentage')
                    existing.projection = projection_value
                    existing.delta = delta_value
                    existing.created_at = datetime.utcnow()
                else:
                    # Create new alert
                    alert = Alert(
                        alert_type=alert_type,
                        player_name=bet.get('player'),
                        player_id=bet.get('player_id'),
                        player_team=bet.get('player_team'),
                        player_opponent=bet.get('player_opponent'),
                        stat=bet.get('stat'),
                        market=bet.get('market'),
                        side=bet.get('side'),
                        line=line_value,
                        bookmaker=bet.get('bookmaker'),
                        odds=bet.get('odds'),
                        implied_probability=bet.get('implied_probability'),
                        true_probability=bet.get('true_probability'),
                        ev_percentage=bet.get('ev_percentage'),
                        projection=projection_value,
                        delta=delta_value,
                        event_id=bet.get('event_id'),
                        player_minutes=bet.get('player_minutes'),
                        opponent_rank=bet.get('opponent_rank'),
                        is_active=True
                    )
                    db.session.add(alert)

            db.session.commit()

            # Log what bookmakers were stored
            bookmakers_stored = set(bet.get('bookmaker') for bet in ev_bets if bet.get('bookmaker'))
            if self.app.debug:
                print(f"[SCANNER SERVICE] Stored {len(ev_bets)} EV alerts from bookmakers: {sorted(bookmakers_stored)}")

        except Exception as e:
            print(f"[SCANNER SERVICE] Error storing alerts: {e}")
            db.session.rollback()

    @staticmethod
    def _safe_float(value):
        """Convert a value to float when possible."""
        if value is None:
            return None
        try:
            return float(value)
        except (TypeError, ValueError):
            return None

    @staticmethod
    def _calculate_delta(projection, line):
        """Calculate delta between projection and line when both are available."""
        if projection is None or line is None:
            return None
        try:
            return float(projection) - float(line)
        except (TypeError, ValueError):
            return None

    def _store_fat_finger_alerts(self, alerts):
        """Store fat finger alerts in database"""
        # Fat finger alerts have different structure - adapt as needed
        # For now, we'll skip storing them unless you want to add them
        pass

    def _store_injury_alerts(self, alerts):
        """Store injury-related alerts in database"""
        # Similar to fat finger - adapt as needed
        pass

    def start(self):
        """Start all scanner threads"""
        if self.running:
            print("[SCANNER SERVICE] Already running")
            return

        print("[SCANNER SERVICE] Starting all scanners...")
        self.running = True

        # Initialize components
        self.initialize_components()

        # Create and start threads
        threads_config = [
            ('EV Scanner', self.run_ev_scanner_loop),
            ('Fat Finger Scanner', self.run_fat_finger_scanner_loop),
            ('Injury Scanner', self.run_injury_scanner_loop)
        ]

        for name, target in threads_config:
            thread = threading.Thread(target=target, daemon=True, name=name)
            thread.start()
            self.threads.append(thread)
            print(f"[SCANNER SERVICE] Started {name}")

        print("[SCANNER SERVICE] All scanners running!")

    def stop(self):
        """Stop all scanner threads"""
        print("[SCANNER SERVICE] Stopping all scanners...")
        self.running = False

        # Wait for threads to finish
        for thread in self.threads:
            thread.join(timeout=5)

        self.threads = []
        print("[SCANNER SERVICE] All scanners stopped")
