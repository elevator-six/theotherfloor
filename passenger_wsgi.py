"""
Passenger WSGI file for cPanel deployment
This is the entry point for Passenger (used by cPanel shared hosting)
"""

import sys
import os

# Add your project directory to the sys.path
INTERP = os.path.expanduser("~/virtualenv/btb-scanner/3.11/bin/python3")
if sys.executable != INTERP:
    os.execl(INTERP, INTERP, *sys.argv)

# Get the current directory
current_dir = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, current_dir)

# Import the Flask app
from app import app as application
