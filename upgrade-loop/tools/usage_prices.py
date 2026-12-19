"""Shared API-list equivalents for recorded Claude token usage."""

# Read 2026-12-02: https://platform.claude.com/docs/en/about-claude/pricing
# Standard USD per million tokens: input, output, 5m write, 1h write, read.
# Each tier's limit counts all prompt tokens. None means no upper limit.
PRICE_DATE = "2026-12-02"
PRICE_SOURCE = "https://platform.claude.com/docs/en/about-claude/pricing"
KEYS = ("in", "out", "cw5", "cw1", "cr")
PRICES = {
    "claude-mythos-5-2": ((None, (8, 40, 10, 16, 0.20)),),
    "claude-mythos-5-1": ((None, (10, 50, 12.50, 20, 0.25)),),
    "claude-mythos-5": ((None, (10, 50, 12.50, 20, 1)),),
    "claude-fable-5-2": ((None, (8, 40, 10, 16, 0.20)),),
    "claude-fable-5-1": ((None, (10, 50, 12.50, 20, 0.25)),),
    "claude-fable-5": ((None, (10, 50, 12.50, 20, 1)),),
    "claude-opus-5-5": ((None, (4, 20, 5, 8, 0.20)),),
    "claude-opus-5": ((None, (5, 25, 6.25, 10, 0.50)),),
    "claude-opus-4-8": ((None, (5, 25, 6.25, 10, 0.50)),),
    "claude-opus-4-7": ((None, (5, 25, 6.25, 10, 0.50)),),
    "claude-opus-4-6": ((None, (5, 25, 6.25, 10, 0.50)),),
    "claude-opus-4-5": ((None, (5, 25, 6.25, 10, 0.50)),),
    "claude-opus-4-1": ((None, (15, 75, 18.75, 30, 1.50)),),
    "claude-opus-4": ((None, (15, 75, 18.75, 30, 1.50)),),
    "claude-sonnet-5-5": ((None, (2, 10, 2.50, 4, 0.10)),),
    "claude-sonnet-5": ((None, (2, 10, 2.50, 4, 0.20)),),
    "claude-sonnet-4-6": ((None, (3, 15, 3.75, 6, 0.30)),),
    "claude-sonnet-4-5": ((None, (3, 15, 3.75, 6, 0.30)),),
    "claude-sonnet-4": ((None, (3, 15, 3.75, 6, 0.30)),),
    "claude-haiku-5-5": (
        (100000, (0.10, 0.50, 0.125, 0.20, 0.01)),
        (None, (0.50, 2.50, 0.625, 1, 0.05)),
    ),
    "claude-haiku-4-5": ((None, (1, 5, 1.25, 2, 0.10)),),
}

# Dated IDs confirmed at:
# https://platform.claude.com/docs/en/about-claude/model-deprecations
# Only these aliases share prices. An unfamiliar suffix stays unpriced.
ALIASES = {
    "claude-opus-4-5-20251101": "claude-opus-4-5",
    "claude-opus-4-1-20250805": "claude-opus-4-1",
    "claude-opus-4-20250514": "claude-opus-4",
    "claude-sonnet-4-5-20250929": "claude-sonnet-4-5",
    "claude-sonnet-4-20250514": "claude-sonnet-4",
    "claude-haiku-4-5-20251001": "claude-haiku-4-5",
}
HEADER = "API-list equivalent (USD); not the bill or the subscription meter."
SCOPE = ("Standard rates read " + PRICE_DATE + "; no fast-mode, batch, regional or tool fees. "
         "Historical calls use this price snapshot.")
WRITE_ASSUMPTION = ("Cache writes without a duration split assume the model's five-minute "
                    "write price; any unsplit remainder uses that price too.")
FLAT_WEIGHTS = {"in": 1.0, "out": 5.0, "cw5": 1.25, "cw1": 2.0, "cr": 0.1}
FLAT_LABEL = "flat relative index (--flat-weights: in=1, out=5, cw5=1.25, cw1=2, cr=0.1)"
LIST_LABEL = ("per-model API-list rates from usage_prices.py (%s; not the bill or the "
              "subscription meter)" % PRICE_DATE)


def model_id(value):
    return value if isinstance(value, str) and value else "unknown"


def token_counts(usage):
    split = usage.get("cache_creation") or {}
    if not isinstance(split, dict):
        split = {}
    five = split.get("ephemeral_5m_input_tokens") or 0
    hour = split.get("ephemeral_1h_input_tokens") or 0
    assumed = max(0, (usage.get("cache_creation_input_tokens") or 0) - five - hour)
    return {
        "in": usage.get("input_tokens") or 0,
        "out": usage.get("output_tokens") or 0,
        "cr": usage.get("cache_read_input_tokens") or 0,
        "cw": five + hour + assumed,
        "cw5": five + assumed,
        "cw1": hour,
        "cw_assumed": assumed,
    }


def prompt_tokens(usage):
    d = token_counts(usage)
    return d["in"] + d["cw"] + d["cr"]


def rates_for(model, prompt=0):
    """USD per token, or None when this exact model has no confirmed price."""
    model = ALIASES.get(model, model)
    for limit, values in PRICES.get(model, ()):
        if limit is None or prompt <= limit:
            return {key: value / 1e6 for key, value in zip(KEYS, values)}
    return None


def measure(model, usage):
    """Count one call. Dollar fields are priced subtotals; unpriced counts are separate."""
    d = token_counts(usage)
    rates = rates_for(model, d["in"] + d["cw"] + d["cr"])
    d.update(priced=int(rates is not None), unpriced=int(rates is None),
             usd=0.0, prompt_usd=0.0, cw_usd=0.0)
    if rates is not None:
        parts = {key: d[key] * rates[key] for key in KEYS}
        d["usd"] = sum(parts.values())
        d["prompt_usd"] = d["usd"] - parts["out"]
        d["cw_usd"] = parts["cw5"] + parts["cw1"]
    return d


def dollars(value):
    return "$%.4f" % value


def cost_label(d):
    if d.get("unpriced") and not d.get("priced"):
        return "unpriced"
    return dollars(d.get("usd", 0)) + (" + unpriced" if d.get("unpriced") else "")


def model_lines(models):
    """Every model remains visible, including ones without a confirmed price."""
    return [
        "  %s: %s; priced=%d unpriced=%d calls; in=%d out=%d cw5=%d cw1=%d cr=%d; "
        "assumed-5m=%d" % (
            model, cost_label(d), d.get("priced", 0), d.get("unpriced", 0),
            d.get("in", 0), d.get("out", 0), d.get("cw5", 0), d.get("cw1", 0),
            d.get("cr", 0), d.get("cw_assumed", 0))
        for model, d in sorted(models.items())
    ]


def unpriced_line(unpriced, flat=False):
    """Summary line naming every model usage_prices.py has no confirmed rates for."""
    items = sorted(((m, n) for m, n in unpriced.items()), key=lambda kv: (-kv[1], kv[0]))
    body = ", ".join(
        ("%s (%d calls)" % (m, n)) if n else ("%s (prompt carry-over)" % m)
        for m, n in items
    ) or "none"
    if flat:
        return ("models with no rates in usage_prices.py "
                "(counted at flat weights under --flat-weights): " + body)
    return "unpriced (no rates in usage_prices.py; left out of priced figures): " + body
