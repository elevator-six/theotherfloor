"""
Database models for the BTB Scanner Web App
"""

from datetime import datetime
from flask_sqlalchemy import SQLAlchemy

db = SQLAlchemy()


class ProjectionData(db.Model):
    """Stores RotoGrinders projection data from CSV uploads"""
    __tablename__ = 'projection_data'

    id = db.Column(db.Integer, primary_key=True)
    player_name = db.Column(db.String(100), nullable=False, index=True)
    team = db.Column(db.String(10))
    position = db.Column(db.String(10))
    opponent = db.Column(db.String(10))
    minutes = db.Column(db.Float)

    # Stats
    pts = db.Column(db.Float)
    reb = db.Column(db.Float)
    ast = db.Column(db.Float)
    stl = db.Column(db.Float)
    blk = db.Column(db.Float)
    to = db.Column(db.Float)
    fg3m = db.Column(db.Float)

    # Combined stats
    p_r_a = db.Column(db.Float)
    p_r = db.Column(db.Float)
    p_a = db.Column(db.Float)
    r_a = db.Column(db.Float)
    b_s = db.Column(db.Float)

    # Simulation percentiles
    sim_15th = db.Column(db.Float)
    sim_33rd = db.Column(db.Float)
    sim_50th = db.Column(db.Float)
    sim_66th = db.Column(db.Float)
    sim_85th = db.Column(db.Float)
    sim_90th = db.Column(db.Float)
    sim_99th = db.Column(db.Float)

    # Metadata
    injury_status = db.Column(db.String(50))
    upload_batch_id = db.Column(db.String(50), index=True)  # Groups projections from same upload
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    is_latest = db.Column(db.Boolean, default=True, index=True)  # Only latest batch is True

    def to_dict(self):
        """Convert to dictionary for CSV loader compatibility"""
        return {
            'PLAYER': self.player_name,
            'TEAM': self.team,
            'POS': self.position,
            'OPP': self.opponent,
            'MINUTES': self.minutes,
            'PTS': self.pts,
            'REB': self.reb,
            'AST': self.ast,
            'STL': self.stl,
            'BLK': self.blk,
            'TO': self.to,
            '3PM': self.fg3m,
            'P-R-A': self.p_r_a,
            'P-R': self.p_r,
            'P-A': self.p_a,
            'R-A': self.r_a,
            'B-S': self.b_s,
            'SIM15TH': self.sim_15th,
            'SIM33RD': self.sim_33rd,
            'SIM50TH': self.sim_50th,
            'SIM66TH': self.sim_66th,
            'SIM85TH': self.sim_85th,
            'SIM90TH': self.sim_90th,
            'SIM99TH': self.sim_99th,
            'INJURY': self.injury_status
        }


class Alert(db.Model):
    """Stores generated alerts (EV bets and fat fingers)"""
    __tablename__ = 'alerts'

    id = db.Column(db.Integer, primary_key=True)

    # Alert type
    alert_type = db.Column(db.String(20), nullable=False, index=True)  # 'ev' or 'fat_finger' or 'injury'

    # Player info
    player_name = db.Column(db.String(100), nullable=False, index=True)
    player_id = db.Column(db.String(50))
    player_team = db.Column(db.String(10))
    player_opponent = db.Column(db.String(10))

    # Prop details
    stat = db.Column(db.String(20), index=True)
    market = db.Column(db.String(50))
    side = db.Column(db.String(10))  # 'over' or 'under'
    line = db.Column(db.Float)

    # Odds info
    bookmaker = db.Column(db.String(50), index=True)
    odds = db.Column(db.String(10))
    implied_probability = db.Column(db.Float)
    true_probability = db.Column(db.Float)

    # EV calculations
    ev_percentage = db.Column(db.Float, index=True)
    projection = db.Column(db.Float)
    delta = db.Column(db.Float)  # projection - line

    # Game context
    event_id = db.Column(db.String(50))
    game_time = db.Column(db.DateTime, index=True)

    # Additional context (JSON stored as text)
    player_minutes = db.Column(db.Float)
    opponent_rank = db.Column(db.String(20))

    # Metadata
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    is_active = db.Column(db.Boolean, default=True, index=True)  # False when game starts or alert expires

    def to_dict(self):
        """Convert to dictionary for API responses"""
        return {
            'id': self.id,
            'alert_type': self.alert_type,
            'player': self.player_name,
            'player_id': self.player_id,
            'player_team': self.player_team,
            'player_opponent': self.player_opponent,
            'stat': self.stat,
            'market': self.market,
            'side': self.side,
            'line': self.line,
            'bookmaker': self.bookmaker,
            'odds': self.odds,
            'implied_probability': self.implied_probability,
            'true_probability': self.true_probability,
            'ev_percentage': self.ev_percentage,
            'projection': self.projection,
            'delta': self.delta,
            'event_id': self.event_id,
            'game_time': self.game_time.isoformat() if self.game_time else None,
            'player_minutes': self.player_minutes,
            'opponent_rank': self.opponent_rank,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'is_active': self.is_active
        }


class ScannerStatus(db.Model):
    """Tracks scanner status and last scan times"""
    __tablename__ = 'scanner_status'

    id = db.Column(db.Integer, primary_key=True)
    scanner_name = db.Column(db.String(50), unique=True, nullable=False)
    is_running = db.Column(db.Boolean, default=False)
    last_scan_at = db.Column(db.DateTime)
    last_error = db.Column(db.Text)
    scan_count = db.Column(db.Integer, default=0)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    def to_dict(self):
        return {
            'scanner_name': self.scanner_name,
            'is_running': self.is_running,
            'last_scan_at': self.last_scan_at.isoformat() if self.last_scan_at else None,
            'last_error': self.last_error,
            'scan_count': self.scan_count,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None
        }
