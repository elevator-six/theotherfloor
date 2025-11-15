"""
Flask Web Application for BTB Scanner
Main entry point
"""

from flask import Flask, render_template, request, jsonify, session, redirect, url_for
from flask_cors import CORS
from models import db, Alert, ProjectionData, ScannerStatus
from data_loader import ingest_csv_to_database, ProjectionsLoader
from scanner_service import ScannerService
from api_clients.sgo_client import SGOClient
from api_clients.bdl_client import BDLClient
from interactive_context import PropContextViewer
from utils.bookmaker_loader import load_bookmakers
from scanners.ev_scanner import PROJECTION_COLUMN_MAP
import config
import logging
from logging.handlers import RotatingFileHandler
import os
import hmac
from datetime import datetime, timedelta
from werkzeug.security import check_password_hash


def create_app():
    """Application factory"""
    app = Flask(__name__)

    # Configuration
    app.config['SQLALCHEMY_DATABASE_URI'] = config.SQLALCHEMY_DATABASE_URI
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = config.SQLALCHEMY_TRACK_MODIFICATIONS
    app.config['SECRET_KEY'] = config.SECRET_KEY
    app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max file size
    app.config['ADMIN_PASSWORD'] = config.ADMIN_PASSWORD
    app.config['ADMIN_PASSWORD_HASH'] = config.ADMIN_PASSWORD_HASH
    app.config['SESSION_COOKIE_HTTPONLY'] = True
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
    app.permanent_session_lifetime = timedelta(days=7)

    # Initialize extensions
    db.init_app(app)
    CORS(app)

    # Setup logging
    if not app.debug:
        if not os.path.exists('logs'):
            os.mkdir('logs')
        file_handler = RotatingFileHandler('logs/btb_scanner.log', maxBytes=10240000, backupCount=10)
        file_handler.setFormatter(logging.Formatter(
            '%(asctime)s %(levelname)s: %(message)s [in %(pathname)s:%(lineno)d]'
        ))
        file_handler.setLevel(logging.INFO)
        app.logger.addHandler(file_handler)
        app.logger.setLevel(logging.INFO)
        app.logger.info('BTB Scanner startup')

    # Create tables
    with app.app_context():
        db.create_all()

    return app


app = create_app()

# Initialize scanner service
scanner_service = ScannerService(app)
PUBLIC_ENDPOINTS = {'login', 'logout'}


# ==================== ROUTES ====================

@app.before_request
def require_login():
    """Protect the dashboard and APIs behind a simple password gate."""
    endpoint = request.endpoint or ''

    if endpoint.startswith('static') or endpoint in PUBLIC_ENDPOINTS:
        return

    if not session.get('authenticated'):
        if request.path.startswith('/api/'):
            return jsonify({'success': False, 'message': 'Unauthorized'}), 401
        next_url = request.path if request.method == 'GET' else url_for('index')
        return redirect(url_for('login', next=next_url))

@app.route('/')
def index():
    """Main dashboard page"""
    return render_template('dashboard.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    """Minimal password-only login."""
    error = None
    next_url = request.args.get('next') or url_for('index')

    if request.method == 'POST':
        submitted = request.form.get('password', '')
        expected = app.config.get('ADMIN_PASSWORD', '')

        password_ok = verify_password(
            submitted,
            app.config.get('ADMIN_PASSWORD_HASH'),
            app.config.get('ADMIN_PASSWORD')
        )

        if password_ok:
            session['authenticated'] = True
            session.permanent = True
            return redirect(next_url)
        else:
            error = 'Invalid password. Please try again.'

    return render_template('login.html', error=error, next_url=next_url)


@app.route('/logout', methods=['POST'])
def logout():
    """Clear session and redirect to login."""
    session.clear()
    return redirect(url_for('login'))


@app.route('/api/upload-csv', methods=['POST'])
def upload_csv():
    """Upload RotoGrinders CSV data"""
    try:
        if 'csv_data' not in request.json:
            return jsonify({'success': False, 'message': 'No CSV data provided'}), 400

        csv_content = request.json['csv_data']

        # Ingest into database
        success, message, batch_id = ingest_csv_to_database(csv_content)

        if success:
            app.logger.info(f"CSV uploaded successfully: {batch_id}")
            return jsonify({
                'success': True,
                'message': message,
                'batch_id': batch_id
            })
        else:
            return jsonify({'success': False, 'message': message}), 400

    except Exception as e:
        app.logger.error(f"CSV upload error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/alerts', methods=['GET'])
def get_alerts():
    """Get alerts with filters"""
    try:
        projections_loader = ProjectionsLoader()
        projections_df = projections_loader.load_projections()
        projection_cache = {}

        # Get query parameters
        alert_type = request.args.get('alert_type', 'all')  # 'ev', 'fat_finger', 'injury', 'delta', or 'all'
        bookmakers = request.args.get('bookmakers', 'all')  # Comma-separated list or 'all'
        stat = request.args.get('stat', 'all')
        player = request.args.get('player', '')
        sort_by = request.args.get('sort_by', 'ev')  # 'ev' or 'delta'
        limit = int(request.args.get('limit', 50))
        active_only = request.args.get('active_only', 'true').lower() == 'true'

        # Build query
        query = Alert.query

        if active_only:
            query = query.filter_by(is_active=True)

        if alert_type == 'delta':
            # Delta filter: show high delta alerts (delta > 3.0)
            query = query.filter(Alert.delta >= 3.0)
        elif alert_type != 'all':
            query = query.filter_by(alert_type=alert_type)

        if bookmakers != 'all':
            # Handle multiple bookmakers
            bookmaker_list = [b.strip().lower() for b in bookmakers.split(',')]
            query = query.filter(Alert.bookmaker.in_(bookmaker_list))

        if stat != 'all':
            query = query.filter_by(stat=stat)

        if player:
            query = query.filter(Alert.player_name.ilike(f'%{player}%'))

        # Sort
        if sort_by == 'delta':
            query = query.order_by(Alert.delta.desc())
        else:
            query = query.order_by(Alert.ev_percentage.desc())

        # Limit
        query = query.limit(limit)

        # Execute
        alerts = query.all()

        alert_dicts = []
        for alert in alerts:
            alert_data = alert.to_dict()

            if projections_df is not None:
                projection_value = _resolve_projection_for_alert(
                    projections_loader,
                    projection_cache,
                    alert.player_name,
                    alert.stat
                )
                if projection_value is not None:
                    alert_data['projection'] = projection_value
                    if alert_data.get('line') is not None:
                        try:
                            alert_data['delta'] = projection_value - float(alert_data['line'])
                        except (TypeError, ValueError):
                            pass

            alert_dicts.append(alert_data)

        return jsonify({
            'success': True,
            'alerts': alert_dicts,
            'count': len(alerts)
        })

    except Exception as e:
        app.logger.error(f"Get alerts error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/alert/<int:alert_id>', methods=['GET'])
def get_alert_detail(alert_id):
    """Get detailed context for a specific alert"""
    try:
        alert = Alert.query.get_or_404(alert_id)

        # Get context data using interactive_context module
        projections_loader = ProjectionsLoader()
        projections_loader.load_projections()

        sgo_client = SGOClient()
        bdl_client = BDLClient()

        # Get event data
        event_data = None
        if alert.event_id:
            event_data = sgo_client.get_event_by_id(alert.event_id)

        # Get player stats
        player_stats = []
        if alert.player_id:
            player_stats = sgo_client.get_player_recent_box_scores(alert.player_id, limit=8)

        # Get injury status
        injury_status = bdl_client.get_player_injury_status(alert.player_name)

        # Get all bookmaker lines for this prop (for chart visualization)
        all_bookmaker_lines = {}
        if event_data:
            # Find all alerts for this player/stat combination to get all bookmaker lines
            similar_alerts = Alert.query.filter(
                Alert.player_name == alert.player_name,
                Alert.stat == alert.stat,
                Alert.side == alert.side,
                Alert.is_active == True
            ).all()

            for similar_alert in similar_alerts:
                if similar_alert.bookmaker and similar_alert.line:
                    all_bookmaker_lines[similar_alert.bookmaker] = float(similar_alert.line)

        # Build response
        alert_data = alert.to_dict()
        projection_value = _resolve_projection_for_alert(
            projections_loader,
            {},
            alert.player_name,
            alert.stat
        )
        if projection_value is not None:
            alert_data['projection'] = projection_value
            if alert_data.get('line') is not None:
                try:
                    alert_data['delta'] = projection_value - float(alert_data['line'])
                except (TypeError, ValueError):
                    pass

        return jsonify({
            'success': True,
            'alert': alert_data,
            'event': event_data,
            'recent_stats': player_stats,
            'injury_status': injury_status,
            'bookmaker_lines': all_bookmaker_lines
        })

    except Exception as e:
        app.logger.error(f"Get alert detail error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/scanner-status', methods=['GET'])
def get_scanner_status():
    """Get status of all scanners"""
    try:
        statuses = ScannerStatus.query.all()
        return jsonify({
            'success': True,
            'scanners': [status.to_dict() for status in statuses]
        })
    except Exception as e:
        app.logger.error(f"Get scanner status error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/start-scanners', methods=['POST'])
def start_scanners():
    """Start the scanner service"""
    try:
        if not scanner_service.running:
            scanner_service.start()
            return jsonify({'success': True, 'message': 'Scanners started'})
        else:
            return jsonify({'success': True, 'message': 'Scanners already running'})
    except Exception as e:
        app.logger.error(f"Start scanners error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/stop-scanners', methods=['POST'])
def stop_scanners():
    """Stop the scanner service"""
    try:
        if scanner_service.running:
            scanner_service.stop()
            return jsonify({'success': True, 'message': 'Scanners stopped'})
        else:
            return jsonify({'success': True, 'message': 'Scanners already stopped'})
    except Exception as e:
        app.logger.error(f"Stop scanners error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/stats', methods=['GET'])
def get_stats():
    """Get overall statistics"""
    try:
        # Count alerts
        total_alerts = Alert.query.filter_by(is_active=True).count()
        ev_alerts = Alert.query.filter_by(is_active=True, alert_type='ev').count()

        # Count projections
        total_projections = ProjectionData.query.filter_by(is_latest=True).count()

        # Get latest upload time
        latest_projection = ProjectionData.query.filter_by(is_latest=True).order_by(
            ProjectionData.created_at.desc()
        ).first()

        latest_upload = latest_projection.created_at if latest_projection else None

        return jsonify({
            'success': True,
            'stats': {
                'total_alerts': total_alerts,
                'ev_alerts': ev_alerts,
                'total_projections': total_projections,
                'latest_upload': latest_upload.isoformat() if latest_upload else None
            }
        })

    except Exception as e:
        app.logger.error(f"Get stats error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/filters', methods=['GET'])
def get_filter_options():
    """Get available filter options (bookmakers, stats, etc.)"""
    try:
        bookmaker_list = load_bookmakers()

        # All available stats/markets
        all_stats = [
            'PTS', 'REB', 'AST', 'STL', 'BLK', 'TO', '3PM',
            'P-R-A', 'P-R', 'P-A', 'R-A', 'B-S',
            'FGM', 'FGA', 'FTM', 'FTA', '3PA',
            'PRA', 'PR', 'PA', 'RA', 'BS'  # Alternate formats
        ]

        return jsonify({
            'success': True,
            'filters': {
                'bookmakers': bookmaker_list,
                'stats': sorted(all_stats),
                'alert_types': ['ev', 'delta', 'fat_finger', 'injury']
            }
        })

    except Exception as e:
        app.logger.error(f"Get filter options error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


@app.route('/api/debug/bookmakers', methods=['GET'])
def debug_bookmakers():
    """Debug endpoint to see what bookmakers are in the database"""
    try:
        # Get all unique bookmakers in active alerts
        bookmakers_in_db = db.session.query(Alert.bookmaker).filter(
            Alert.is_active == True
        ).distinct().all()

        bookmaker_list = [b[0] for b in bookmakers_in_db if b[0]]

        # Get count per bookmaker
        bookmaker_counts = {}
        for bookmaker in bookmaker_list:
            count = Alert.query.filter(
                Alert.is_active == True,
                Alert.bookmaker == bookmaker
            ).count()
            bookmaker_counts[bookmaker] = count

        return jsonify({
            'success': True,
            'bookmakers_in_db': sorted(bookmaker_list),
            'counts': bookmaker_counts,
            'total_bookmakers': len(bookmaker_list),
            'total_alerts': Alert.query.filter(Alert.is_active == True).count()
        })

    except Exception as e:
        app.logger.error(f"Debug bookmakers error: {e}")
        return jsonify({'success': False, 'message': str(e)}), 500


def _resolve_projection_for_alert(loader, cache, player_name, stat_key):
    """Return the latest projection value for a given player/stat, if available."""
    if not player_name or not stat_key:
        return None

    cache_key = player_name.strip().lower()
    if cache_key not in cache:
        cache[cache_key] = loader.get_player_projection(player_name)

    player_proj = cache.get(cache_key)
    if not player_proj:
        return None

    candidates = _stat_candidate_keys(stat_key)
    for candidate in candidates:
        if candidate in player_proj:
            value = player_proj.get(candidate)
            if value not in (None, '', '-'):
                try:
                    return float(value)
                except (TypeError, ValueError):
                    continue

    return None


def _stat_candidate_keys(stat_key):
    """Build possible projection column names for a stat identifier."""
    if not stat_key:
        return []

    upper = stat_key.upper()
    normalized = upper.replace('-', '').replace('_', '')
    candidates = [stat_key, upper, normalized]

    mapped = PROJECTION_COLUMN_MAP.get(normalized) or PROJECTION_COLUMN_MAP.get(upper)
    if mapped:
        candidates.append(mapped)

    return [c for c in candidates if c]


def verify_password(submitted_password, stored_hash, fallback_plain=None):
    """Check submitted password against hashed or plain fallback."""
    if stored_hash:
        try:
            if check_password_hash(stored_hash, submitted_password):
                return True
        except ValueError:
            pass

    if fallback_plain:
        return hmac.compare_digest(submitted_password, fallback_plain)

    return False


# Error handlers
@app.errorhandler(404)
def not_found(error):
    return jsonify({'success': False, 'message': 'Resource not found'}), 404


@app.errorhandler(500)
def internal_error(error):
    db.session.rollback()
    return jsonify({'success': False, 'message': 'Internal server error'}), 500


if __name__ == '__main__':
    # Auto-start scanners if projections exist
    with app.app_context():
        projection_count = ProjectionData.query.filter_by(is_latest=True).count()
        if projection_count > 0:
            print(f"Found {projection_count} projections in database, starting scanners...")
            scanner_service.start()

    # Run Flask app
    app.run(host='0.0.0.0', port=5001, debug=config.DEBUG)
