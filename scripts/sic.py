"""Map SEC SIC codes to broad sectors (for within-sector screen scoring) and EDGAR location
codes to countries. Coarse on purpose: the screen ranks within these buckets."""
from __future__ import annotations

US_STATES = set("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ "
                "NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY PR".split())
CA_CODES = {"A0", "A1", "A2", "A3", "A4", "A5", "A6", "A7", "A8", "A9", "B0", "Z4"}  # Z4 = Canada (federal)
OTHER_NA = {"D0": "Bermuda", "E9": "Cayman Islands", "PR": "Puerto Rico"}

# (low, high, sector) on 4-digit SIC, first match wins; more specific ranges first
RANGES = [
    (1000, 1099, "Basic Materials"), (1200, 1299, "Energy"), (1300, 1399, "Energy"), (1400, 1499, "Basic Materials"),
    (1500, 1799, "Industrials"), (2000, 2199, "Consumer Defensive"), (2200, 2399, "Consumer Cyclical"),
    (2400, 2499, "Basic Materials"), (2500, 2599, "Consumer Cyclical"), (2600, 2699, "Basic Materials"),
    (2700, 2799, "Communication Services"), (2833, 2836, "Healthcare"), (2840, 2844, "Consumer Defensive"),
    (2800, 2899, "Basic Materials"), (2900, 2999, "Energy"), (3000, 3099, "Basic Materials"),
    (3100, 3199, "Consumer Cyclical"), (3200, 3299, "Basic Materials"), (3300, 3399, "Basic Materials"),
    (3400, 3499, "Industrials"), (3570, 3579, "Technology"), (3500, 3599, "Industrials"),
    (3600, 3629, "Industrials"), (3630, 3639, "Consumer Cyclical"), (3640, 3669, "Technology"),
    (3670, 3679, "Technology"), (3690, 3699, "Industrials"), (3710, 3716, "Consumer Cyclical"),
    (3720, 3729, "Industrials"), (3730, 3799, "Industrials"), (3812, 3812, "Industrials"),
    (3826, 3827, "Healthcare"), (3841, 3851, "Healthcare"), (3800, 3899, "Technology"),
    (3900, 3999, "Consumer Cyclical"), (4000, 4799, "Industrials"), (4800, 4899, "Communication Services"),
    (4900, 4949, "Utilities"), (4950, 4959, "Industrials"), (4960, 4999, "Utilities"),
    (5000, 5199, "Industrials"), (5400, 5499, "Consumer Defensive"), (5200, 5999, "Consumer Cyclical"),
    (6000, 6199, "Financial Services"), (6200, 6299, "Financial Services"), (6300, 6499, "Financial Services"),
    (6500, 6599, "Real Estate"), (6798, 6798, "Real Estate"), (6770, 6770, "Shell"), (6700, 6799, "Financial Services"),
    (7000, 7099, "Consumer Cyclical"), (7370, 7379, "Technology"), (7200, 7399, "Industrials"),
    (7500, 7599, "Consumer Cyclical"), (7800, 7999, "Communication Services"), (8000, 8099, "Healthcare"),
    (8731, 8731, "Healthcare"), (8700, 8799, "Industrials"), (8200, 8299, "Consumer Defensive"),
    (8000, 8999, "Industrials"),
]


def sector(sic) -> str | None:
    try:
        s = int(sic)
    except (TypeError, ValueError):
        return None
    for lo, hi, name in RANGES:
        if lo <= s <= hi:
            return name
    return None


def country(state_or_country: str | None, description: str | None = None) -> str | None:
    c = (state_or_country or "").upper()
    if c in US_STATES:
        return "United States"
    if c in CA_CODES:
        return "Canada"
    if c in OTHER_NA:
        return OTHER_NA[c]
    return description.title() if description else (c or None)
