"""
Odds conversion utilities
Converts between American odds, decimal odds, and implied probability
"""

def american_to_implied_probability(american_odds):
    """
    Convert American odds to implied probability

    Args:
        american_odds: int/str - American odds (e.g., -110, +150, "-110", "+150")

    Returns:
        float - Implied probability as a decimal (0.0 to 1.0)
    """
    if isinstance(american_odds, str):
        american_odds = int(american_odds.replace('+', ''))

    if american_odds > 0:
        # Positive odds (underdog)
        return 100 / (american_odds + 100)
    else:
        # Negative odds (favorite)
        return abs(american_odds) / (abs(american_odds) + 100)


def implied_probability_to_american(probability):
    """
    Convert implied probability to American odds

    Args:
        probability: float - Probability as decimal (0.0 to 1.0)

    Returns:
        int - American odds
    """
    if probability >= 0.5:
        # Favorite
        return int(-(probability * 100) / (1 - probability))
    else:
        # Underdog
        return int(((1 - probability) * 100) / probability)


def calculate_ev(true_probability, implied_probability):
    """
    Calculate Expected Value (EV) as a percentage

    Args:
        true_probability: float - True probability from projections (0.0 to 1.0)
        implied_probability: float - Market implied probability (0.0 to 1.0)

    Returns:
        float - EV as a percentage
    """
    return (true_probability - implied_probability) * 100


def calculate_parlay_odds(individual_probabilities):
    """
    Calculate combined probability and odds for a parlay

    Args:
        individual_probabilities: list of float - Individual leg probabilities

    Returns:
        dict with 'combined_probability' and 'american_odds'
    """
    combined_prob = 1.0
    for prob in individual_probabilities:
        combined_prob *= prob

    american_odds = implied_probability_to_american(combined_prob)

    return {
        'combined_probability': combined_prob,
        'american_odds': american_odds
    }


def detect_arbitrage(odds_side_a, odds_side_b):
    """
    Detect if two opposing odds create an arbitrage opportunity

    Args:
        odds_side_a: int - American odds for side A
        odds_side_b: int - American odds for side B

    Returns:
        dict with 'is_arb', 'profit_percentage', 'bet_distribution'
    """
    prob_a = american_to_implied_probability(odds_side_a)
    prob_b = american_to_implied_probability(odds_side_b)

    total_implied_prob = prob_a + prob_b

    is_arb = total_implied_prob < 1.0

    if is_arb:
        profit_percentage = (1 - total_implied_prob) * 100
        bet_distribution = {
            'side_a_percentage': prob_a / total_implied_prob * 100,
            'side_b_percentage': prob_b / total_implied_prob * 100
        }
    else:
        profit_percentage = 0
        bet_distribution = None

    return {
        'is_arb': is_arb,
        'profit_percentage': profit_percentage,
        'bet_distribution': bet_distribution
    }
