"""
Percentile interpolation utilities
Calculates true probability from RotoGrinders simulation percentiles
"""

import numpy as np

# Canonical stat identifiers that our scanners/UI understand
CANONICAL_STATS = {
    'PTS', 'REB', 'AST', 'STL', 'BLK', 'TO',
    'FGM', 'FGA', 'FTM', 'FTA', '3PM', '3PA',
    'P-R-A', 'P-R', 'P-A', 'R-A', 'B-S',
    'PRA', 'PR', 'PA', 'RA', 'BS'
}

# Common mappings - expanded for all combinations
STAT_MAPPINGS = {
    # Single stats
    'points': ['PTS', 'points'],
    'rebounds': ['REB', 'rebounds'],
    'assists': ['AST', 'assists'],
    'steals': ['STL', 'steals'],
    'blocks': ['BLK', 'blocks'],
    'turnovers': ['TO', 'turnovers'],
    'threes': ['3PM', '3pt'],
    'three_pointers': ['3PM', '3pt'],
    'threepointersmade': ['3PM', '3pt'],
    'threepointersattempted': ['3PA', '3pt_att'],
    '3_pointers': ['3PM', '3pt'],
    'pts': ['PTS', 'points'],
    'reb': ['REB', 'rebounds'],
    'ast': ['AST', 'assists'],
    'stl': ['STL', 'steals'],
    'blk': ['BLK', 'blocks'],
    'to': ['TO', 'turnovers'],
    '3pm': ['3PM', '3pt'],
    '3pa': ['3PA', '3pt_att'],
    'fieldgoalsmade': ['FGM', 'fg_made'],
    'fieldgoalsattempted': ['FGA', 'fg_att'],
    'freethrowsmade': ['FTM', 'ft_made'],
    'freethrowsattempted': ['FTA', 'ft_att'],
    'twopointersmade': ['2PM', '2pt_made'],
    'twopointersattempted': ['2PA', '2pt_att'],
    'doubledouble': ['DD', 'double_double'],
    'tripledouble': ['TD', 'triple_double'],

    # Two-stat combinations
    'points_rebounds': ['P-R', 'P+R', 'pts_reb'],
    'points+rebounds': ['P-R', 'P+R'],
    'pts_reb': ['P-R', 'P+R'],
    'points_assists': ['P-A', 'P+A', 'pts_ast'],
    'points+assists': ['P-A', 'P+A'],
    'pts_ast': ['P-A', 'P+A'],
    'rebounds_assists': ['R-A', 'R+A', 'reb_ast'],
    'rebounds+assists': ['R-A', 'R+A'],
    'reb_ast': ['R-A', 'R+A'],
    'blocks_steals': ['B-S', 'B+S', 'blk_stl'],
    'blocks+steals': ['B-S', 'B+S'],
    'blk_stl': ['B-S', 'B+S'],

    # Three-stat combinations
    'points_rebounds_assists': ['P-R-A', 'P+R+A', 'pts_reb_ast'],
    'points+rebounds+assists': ['P-R-A', 'P+R+A'],
    'pts_reb_ast': ['P-R-A', 'P+R+A'],

    # Alternate naming
    'p+r': ['P-R'],
    'p+a': ['P-A'],
    'r+a': ['R-A'],
    'p+r+a': ['P-R-A'],
    'b+s': ['B-S']
}


def _normalize_key(value):
    return value.lower().strip().replace(' ', '_').replace('+', '_')


def interpolate_probability_for_line(line_value, percentiles_dict, stat_type='over'):
    """
    Interpolate the probability of hitting a specific line based on simulation percentiles

    Args:
        line_value: float - The line to evaluate (e.g., 10.5 assists)
        percentiles_dict: dict - Simulation percentiles from RG CSV
                          e.g., {'SIM15TH': 8.5, 'SIM33RD': 10.2, 'SIM50TH': 11.5,
                                'SIM66TH': 12.8, 'SIM85TH': 14.2, 'SIM90TH': 15.0}
        stat_type: str - 'over' or 'under'

    Returns:
        float - True probability (0.0 to 1.0)
    """
    # Define percentile levels and their corresponding probabilities
    percentile_map = {
        'SIM15TH': 0.15,
        'SIM33RD': 0.33,
        'SIM50TH': 0.50,
        'SIM66TH': 0.66,
        'SIM85TH': 0.85,
        'SIM90TH': 0.90,
        'SIM99TH': 0.99
    }

    # Extract available percentiles and their values
    percentile_keys = ['SIM15TH', 'SIM33RD', 'SIM50TH', 'SIM66TH', 'SIM85TH', 'SIM90TH', 'SIM99TH']
    available_percentiles = {k: percentiles_dict.get(k) for k in percentile_keys if percentiles_dict.get(k) is not None}

    if not available_percentiles:
        return 0.5  # Default to 50% if no data

    # Create arrays for interpolation
    values = np.array([float(v) for v in available_percentiles.values()])
    probs = np.array([percentile_map[k] for k in available_percentiles.keys()])

    # Handle edge cases
    if line_value <= values.min():
        # Line is below lowest percentile
        if stat_type == 'over':
            return probs.max()  # Very likely to go over
        else:
            return 1 - probs.max()  # Very unlikely to stay under

    if line_value >= values.max():
        # Line is above highest percentile
        if stat_type == 'over':
            return 1 - probs.max()  # Very unlikely to go over
        else:
            return probs.max()  # Very likely to stay under

    # Interpolate
    interpolated_percentile = np.interp(line_value, values, probs)

    if stat_type == 'over':
        # Probability of going OVER the line
        return 1 - interpolated_percentile
    else:
        # Probability of staying UNDER the line
        return interpolated_percentile


def normalize_stat_identifier(prop_name):
    """
    Normalize any stat label to the canonical identifier used across the app.
    """
    if not prop_name:
        return None

    prop_lower = _normalize_key(prop_name)
    if prop_lower in STAT_MAPPINGS:
        return STAT_MAPPINGS[prop_lower][0]

    upper = prop_name.strip().upper()
    if upper in CANONICAL_STATS:
        return upper

    normalized = upper.replace('_', '-')
    if normalized in CANONICAL_STATS:
        return normalized

    return upper


def find_best_stat_match(prop_name, available_stats):
    """
    Match a prop name to the best available stat column

    Args:
        prop_name: str - The prop stat name (e.g., "points", "rebounds", "assists")
        available_stats: list - Available stat columns from projections

    Returns:
        str or None - The matched stat column name
    """
    if not prop_name or not available_stats:
        return None

    prop_lower = _normalize_key(prop_name)

    # Try to find exact match via mapping
    if prop_lower in STAT_MAPPINGS:
        for mapped_stat in STAT_MAPPINGS[prop_lower]:
            if mapped_stat in available_stats:
                return mapped_stat

    # Fallback to normalized identifier if that exists
    normalized = normalize_stat_identifier(prop_name)
    if normalized and normalized in available_stats:
        return normalized

    # Try partial match on the prop name components
    for available_stat in available_stats:
        if prop_lower in available_stat.lower() or available_stat.lower() in prop_lower:
            return available_stat

        # Check if available_stat matches any component
        # e.g., if prop is "points_rebounds", check if available_stat is "P-R"
        for key, values in STAT_MAPPINGS.items():
            if available_stat in values and key in prop_lower:
                return available_stat

    return None


def get_player_projection_percentiles(player_name, projections_df):
    """
    Get simulation percentiles for a specific player

    Args:
        player_name: str - Player name
        projections_df: pandas.DataFrame - RotoGrinders projections dataframe

    Returns:
        dict or None - Player's percentile data if found
    """
    # Try exact match first
    player_row = projections_df[projections_df['PLAYER'].str.lower() == player_name.lower()]

    # If no exact match, try partial match
    if player_row.empty:
        player_row = projections_df[projections_df['PLAYER'].str.contains(player_name, case=False, na=False)]

    if player_row.empty:
        return None

    # Return the first match
    return player_row.iloc[0].to_dict()
