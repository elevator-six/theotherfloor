"""
Configuration file for the Sports Betting Scanner Web App
"""

import os

# Try to load .env file if python-dotenv is available
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass  # python-dotenv not installed, that's fine

# API Keys - REPLACE THESE WITH YOUR ACTUAL KEYS
SGO_API_KEY = os.getenv('SGO_API_KEY', 'YOUR_SGO_API_KEY_HERE')
BALLDONTLIE_API_KEY = os.getenv('BALLDONTLIE_API_KEY', 'YOUR_BALLDONTLIE_API_KEY_HERE')

# API Endpoints
SGO_BASE_URL = 'https://api.sportsgameodds.com/v2'
BDL_BASE_URL = 'https://api.balldontlie.io/v1'

# Database
SQLALCHEMY_DATABASE_URI = os.getenv('DATABASE_URL', 'sqlite:///btb_scanner.db')
SQLALCHEMY_TRACK_MODIFICATIONS = False

# Flask Settings
SECRET_KEY = os.getenv('SECRET_KEY', 'dev-secret-key-change-in-production')
DEBUG = os.getenv('DEBUG', 'False').lower() == 'true'
ADMIN_PASSWORD = os.getenv('ADMIN_PASSWORD', 'change-this-password')
ADMIN_PASSWORD_HASH = os.getenv('ADMIN_PASSWORD_HASH', '')

# Scanner Settings
SCAN_INTERVAL_SECONDS = 5  # How often to poll for new data
INJURY_SCAN_INTERVAL_SECONDS = 5  # Poll injury API every minute

# EV Thresholds
MIN_EV_PERCENTAGE = 3.0  # Minimum EV% to display a bet
FAT_FINGER_THRESHOLD = 150  # If one book is 150+ points different, it's a fat finger

# Parlay Settings
MIN_PARLAY_WIN_PROBABILITY = 0.65  # Only build parlays with 65%+ combined win probability
MIN_SINGLE_LEG_PROBABILITY = 0.75  # Each leg must have 75%+ true probability

# Display
TOP_PICKS_DISPLAY_COUNT = 10
TOP_PARLAYS_DISPLAY_COUNT = 3

# Sport Focus
SPORT_ID = 'BASKETBALL'
LEAGUE_ID = 'NBA'

# Bookmaker Filtering
# Only scan these specific bookmakers (leave empty list to scan all)
BOOKMAKERS_TO_SCAN = []  # Empty list = scan all available bookmakers

# Market Filtering
EXCLUDED_MARKETS = []  # Uppercase stat identifiers to skip entirely

# Rate Limiting
MAX_REQUESTS_PER_MINUTE = 300  # Conservative limit to avoid hitting rate limits
