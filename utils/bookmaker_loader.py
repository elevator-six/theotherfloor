"""
Utility functions for loading bookmaker metadata from the official
SportsGameOdds documentation so that the UI stays in sync with the
latest provider list.
"""

from __future__ import annotations

import os
import re
from functools import lru_cache
from typing import Dict, List, Optional


DOC_FILENAME = 'sportsgameodds-documentation.md'

# Fallback list in case the documentation file cannot be located.
DEFAULT_BOOKMAKER_MAP: Dict[str, str] = {
    'barstool': 'Barstool',
    'bet365': 'Bet365',
    'betfred': 'Betfred',
    'betmgm': 'BetMGM',
    'betparx': 'BetParx',
    'betrivers': 'BetRivers',
    'betonline': 'BetOnline',
    'betus': 'BetUS',
    'borgata': 'Borgata',
    'bovada': 'Bovada',
    'caesars': 'Caesars',
    'circasports': 'Circa Sports',
    'draftkings': 'DraftKings',
    'fanduel': 'FanDuel',
    'fliff': 'Fliff',
    'foxbet': 'FOX Bet',
    'goldennugget': 'Golden Nugget',
    'hardrockbet': 'Hard Rock Bet',
    'lowvig': 'LowVig',
    'mybookie': 'MyBookie',
    'pinnacle': 'Pinnacle',
    'playsugarhouse': 'SugarHouse',
    'pointsbet': 'PointsBet',
    'prizepicks': 'PrizePicks',
    'resorts': 'Resorts',
    'sleeper': 'Sleeper',
    'sugarhouse': 'SugarHouse',
    'superbook': 'SuperBook',
    'twinspires': 'TwinSpires',
    'underdog': 'Underdog Fantasy',
    'unibet': 'Unibet',
    'williamhill': 'William Hill',
    'wynnbet': 'WynnBET'
}


def _candidate_doc_paths() -> List[str]:
    """
    Build a list of possible documentation locations so we can support
    different repo layouts without additional configuration.
    """
    candidates: List[str] = []
    env_path = os.getenv('SGO_DOC_PATH')
    if env_path:
        candidates.append(env_path)

    utils_dir = os.path.dirname(os.path.abspath(__file__))
    current_dir = utils_dir

    for _ in range(6):
        candidates.append(os.path.join(current_dir, DOC_FILENAME))
        parent = os.path.dirname(current_dir)
        if parent == current_dir:
            break
        current_dir = parent

    return [os.path.abspath(os.path.expanduser(path)) for path in candidates]


def _find_documentation_path() -> Optional[str]:
    """Return the first documentation path that exists on disk."""
    for path in _candidate_doc_paths():
        if os.path.isfile(path):
            return path
    return None


def _parse_bookmaker_table(doc_path: str) -> Dict[str, str]:
    """
    Parse the bookmaker table from the documentation file and return
    a mapping of bookmaker_id -> display_name.
    """
    pattern = re.compile(r'^\|([^|]+)\|([^|]+)\|$')
    bookmaker_map: Dict[str, str] = {}
    table_started = False

    with open(doc_path, 'r', encoding='utf-8') as doc_file:
        for raw_line in doc_file:
            line = raw_line.strip()

            if not table_started:
                if line.lower().startswith('|name') and 'bookmakerid' in line.lower():
                    table_started = True
                continue

            if not line:
                # Empty line marks the end of the table once it has started.
                if bookmaker_map:
                    break
                continue

            if line.startswith('|---'):
                # Separator row
                continue

            if not line.startswith('|'):
                # Non-table content after we've started parsing means we are done.
                if bookmaker_map:
                    break
                continue

            match = pattern.match(line)
            if not match:
                continue

            name = match.group(1).strip()
            bookmaker_id = match.group(2).strip().lower()

            if bookmaker_id == 'bookmakerid':
                continue

            bookmaker_map[bookmaker_id] = name

    return bookmaker_map


@lru_cache(maxsize=1)
def load_bookmakers() -> List[Dict[str, str]]:
    """
    Load bookmaker metadata from the documentation file. Falls back to a
    static list if the documentation cannot be found.
    """
    doc_path = _find_documentation_path()
    bookmaker_map = _parse_bookmaker_table(doc_path) if doc_path else {}

    if not bookmaker_map:
        bookmaker_map = DEFAULT_BOOKMAKER_MAP

    return [
        {'id': bookmaker_id, 'name': display_name}
        for bookmaker_id, display_name in sorted(bookmaker_map.items(), key=lambda item: item[1].lower())
    ]


@lru_cache(maxsize=1)
def load_bookmaker_name_map() -> Dict[str, str]:
    """Convenience access to bookmaker_id -> display_name mapping."""
    return {entry['id']: entry['name'] for entry in load_bookmakers()}
