"""How far a PSX share can move in a day."""
DAY_LIMIT = 0.115  # trading stops at 10% (or Rs 1, if that is more); a little is added for rounding


def beyond_limit(before, after):
    return abs(after / before - 1) > DAY_LIMIT and abs(after - before) > 1.05
