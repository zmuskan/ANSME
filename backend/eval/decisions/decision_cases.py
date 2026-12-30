"""Labelled verdicts, pairwise choices and categories.

The labels state the policy a careful buyer's adviser would follow, with the
reason. They were written by the assistant, not collected from buyers.
"""

DEV, HOLD = "dev", "holdout"


def p(title="Item", price=100.0, rating=4.5, reviews=500, currency="USD", desc="", specs=None, **extra):
    return {"title": title, "price": price, "price_currency": currency, "rating": rating,
            "review_count": reviews, "description": desc, "specifications": specs or {}, **extra}


# (id, split, product, budget, requirements, acceptable verdicts, why)
VERDICTS = [
    ("v-01", DEV, p(rating=4.6, reviews=2000), 120, None, {"WORTH IT"}, "well rated, within budget"),
    ("v-02", DEV, p(rating=5.0, reviews=2), 100, None, {"CONSIDER"}, "two reviews cannot support a strong verdict"),
    ("v-03", DEV, p(rating=3.0, reviews=900), 120, None, {"CONSIDER", "SKIP"}, "mediocre rating from many buyers"),
    ("v-04", DEV, p(rating=1.2, reviews=900), 120, None, {"SKIP"}, "terrible rating; being cheap does not fix it"),
    ("v-05", DEV, p(price=125, rating=4.8, reviews=900), 100, None, {"CONSIDER", "SKIP"}, "25% above the stated maximum"),
    ("v-06", DEV, p("Chair", rating=4.7, desc="Office chair.", specs={"Max load capacity": "100 kg"}), 150,
     "minimum capacity 120 kg", {"SKIP"}, "fails the only requirement"),
    ("v-07", DEV, p("Speaker", rating=4.7, desc="Bluetooth speaker."), 150, "bluetooth", {"WORTH IT"}, "meets the need"),
    ("v-08", DEV, p(rating=None, reviews=None), 120, None, {"CONSIDER"}, "rating unknown"),
    ("v-09", HOLD, p(rating=4.9, reviews=4), 200, None, {"CONSIDER"}, "four reviews"),
    ("v-10", HOLD, p(rating=2.2, reviews=300), 200, None, {"SKIP"}, "poor rating"),
    ("v-11", HOLD, p("Phone", rating=4.6, desc="Not waterproof."), 200, "waterproof", {"SKIP"}, "fails the only requirement"),
    ("v-12", HOLD, p("Laptop", rating=4.6, desc="Backlit keyboard. USB-C charging.", specs={"RAM": "8 GB"}), 200,
     "at least 16 GB RAM, backlit keyboard, usb-c", {"CONSIDER"}, "meets most but misses one stated requirement"),
    ("v-13", HOLD, p(rating=4.4, reviews=None), 120, None, {"WORTH IT", "CONSIDER"}, "count unknown is not a penalty"),
    ("v-14", HOLD, p("Phone", rating=4.6, desc="Bright display."), 200, "wireless charging",
     {"WORTH IT", "CONSIDER"}, "unverified requirement is not a failure"),
]

# (id, split, a, b, budget, requirements, acceptable winners, why)
_REQ4 = "bluetooth, waterproof, microphone, carry case"
PAIRS = [
    ("c-01", DEV, p("A", price=60, rating=4.8, reviews=900, desc="Plain speaker, not waterproof. No bluetooth. No microphone."),
     p("B", price=200, rating=4.1, reviews=900, desc="Bluetooth, waterproof, microphone."), None,
     "bluetooth, waterproof, microphone", {"product_b"}, "A fails every requirement"),
    ("c-02", DEV, p("A", desc="Bluetooth speaker."), p("B", desc="Bluetooth, waterproof, microphone. Carry case not included."),
     None, _REQ4, {"product_b", "tie"}, "one checked requirement must not beat three of four"),
    ("c-03", DEV, p("A", rating=5.0, reviews=2), p("B", rating=4.6, reviews=None), None, None, {"product_b", "tie"},
     "two reviews are known to be unreliable"),
    ("c-04", DEV, p("A", price=90, rating=4.3), p("B", price=160, rating=4.8), 100, None, {"product_a"}, "B is 60% over budget"),
    ("c-05", DEV, p("A", price=100, rating=4.6), p("B", price=100, rating=3.6), None, None, {"product_a"}, "same price, better rated"),
    ("c-06", DEV, p("A", price=100, rating=4.5), p("B", price=100, rating=4.5), None, None, {"tie"}, "identical"),
    ("c-07", DEV, p("A", price=40, rating=2.1), p("B", price=100, rating=4.5), 120, None, {"product_b"}, "both affordable; A is poor"),
    ("c-08", HOLD, p("A", price=70, rating=4.9, desc="Leather strap."), p("B", price=150, rating=4.2, desc="Fabric strap. Free of leather."),
     None, "no leather", {"product_b"}, "A has what the buyer excludes"),
    ("c-09", HOLD, p("A", price=50, rating=4.7, specs={"RAM": "8 GB"}), p("B", price=95, rating=4.3, specs={"RAM": "16 GB"}), 100,
     "at least 16 GB RAM", {"product_b"}, "only B meets the requirement, and it fits the budget"),
    ("c-10", HOLD, p("A", price=180, rating=4.9), p("B", price=95, rating=4.2), 100, None, {"product_b"}, "A is 80% over budget"),
    ("c-11", HOLD, p("A", rating=4.9, reviews=3), p("B", rating=4.5, reviews=None), None, None, {"product_b", "tie"}, "three reviews"),
    ("c-12", HOLD, p("A", price=100, rating=4.4, reviews=800), p("B", price=300, rating=4.5, reviews=800), None, None,
     {"product_a"}, "triple the price for 0.1 stars"),
]

CATEGORIES = [
    (DEV, "Apple MacBook Air M3", "Electronics"), (DEV, "Dell Inspiron laptop", "Electronics"),
    (DEV, "Ruled Notebook 200 pages", "Other"), (DEV, "Leather address organiser", "Other"),
    (DEV, "Digital clamp meter", "Other"), (DEV, "The Hobbit, paperback novel", "Books"),
    (DEV, "Cotton summer dress", "Fashion"), (DEV, "Vitamin C face serum", "Beauty"),
    (DEV, "Memory foam mattress", "Home"), (DEV, "Condenser microphone stand", "Other"),
    (HOLD, "Samsung Chromebook 14", "Electronics"), (HOLD, "Running sneakers", "Fashion"),
    (HOLD, "Homeopathic drops", "Other"), (HOLD, "Bookends, pair", "Other"),
    (HOLD, "Outdoor activity tracker strap", "Other"), (HOLD, "Vacuum cleaner", "Home"),
]
