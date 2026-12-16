"""Steps of a cleaning procedure: what to do, and with which kind of product.

A step is stored as {"text": str, "product_type": str | None}. Older procedures stored plain
strings; they are read as steps without product. The product is a generic kind (detergent,
disinfectant...), not a brand: the commercial product used by a site is a separate choice.
"""

PRODUCT_TYPES = (
    "hand_soap",
    "detergent",
    "degreaser",
    "hot_degreaser",
    "disinfectant",
    "detergent_disinfectant",
    "floor_cleaner",
    "floor_disinfectant",
    "descaler",
    "manual_dishwashing",
    "dishwasher_detergent",
    "rinse_aid",
    "oven_wash_tablets",
    "oven_rinse_tablets",
    "other",
)

MAX_STEPS = 30
MAX_TEXT = 500


def normalize_step(raw):
    """Return the step as a dict, or None when it carries nothing."""
    if isinstance(raw, str):
        text, product_type = raw, None
    elif isinstance(raw, dict):
        text, product_type = raw.get("text"), raw.get("product_type")
    else:
        return None
    text = str(text or "").strip()
    product_type = str(product_type or "").strip() or None
    if not text and not product_type:
        return None
    return {"text": text, "product_type": product_type}


def normalize_steps(raw_steps):
    """Read stored steps (old strings or dicts) as a list of dicts."""
    if not isinstance(raw_steps, list):
        return []
    return [step for step in (normalize_step(raw) for raw in raw_steps) if step]


def step_texts(raw_steps):
    return [step["text"] for step in normalize_steps(raw_steps) if step["text"]]


def product_types_of(raw_steps):
    seen = []
    for step in normalize_steps(raw_steps):
        if step["product_type"] and step["product_type"] not in seen:
            seen.append(step["product_type"])
    return seen
