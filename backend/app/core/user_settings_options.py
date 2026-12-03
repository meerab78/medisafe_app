# Allowed snooze times in minutes (how long a reminder waits after the user taps Snooze)
SNOOZE_OPTIONS = [5, 10, 15, 30, 60]

LANGUAGE_OPTIONS = [
    {"value": "en", "label": "English"},
    {"value": "ur", "label": "Urdu"},
    {"value": "roman_ur", "label": "Roman Urdu"},
]


def get_language_values():
    values = []
    for option in LANGUAGE_OPTIONS:
        values.append(option["value"])
    return values