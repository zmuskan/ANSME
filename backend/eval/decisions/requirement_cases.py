"""Labelled requirement cases: (id, split, tag, requirement, title, description, specs, label).

``label`` is what a careful reader of the listing would conclude:
``met`` / ``not_met`` (the listing rules it out) / ``unknown`` (not stated,
ambiguous, self-contradictory, or not answerable from a listing).

All listings are fictional. ``holdout`` cases were written together with the
``dev`` cases, before any engine change, and are reported separately; they
must not be used to tune rules.
"""

DEV, HOLD = "dev", "holdout"
CASES = [
    # --- the user does NOT want something ----------------------------------
    ("neg-01", DEV, "user_negation", "no camera", "Orbit X Phone", "Dual rear camera with flash.", {}, "not_met"),
    ("neg-02", DEV, "user_negation", "no camera", "Orbit Focus Phone", "A phone with no camera and no distractions.", {}, "met"),
    ("neg-03", DEV, "user_negation", "without bluetooth", "Boom Speaker", "Bluetooth speaker with bass.", {}, "not_met"),
    ("neg-04", DEV, "user_negation", "not leather", "Fold Wallet", "Genuine leather wallet.", {}, "not_met"),
    ("neg-05", DEV, "user_negation", "no subscription", "Air Monitor", "Tracks humidity and dust.", {}, "unknown"),
    ("neg-06", DEV, "user_negation", "latex free", "Grip Gloves", "Free of latex and powder.", {}, "met"),
    ("neg-07", DEV, "user_negation", "bpa-free", "Kids Bottle", "BPA-free plastic body.", {}, "met"),
    ("neg-08", HOLD, "user_negation", "no microphone", "Studio Headphones", "Built-in microphone for calls.", {}, "not_met"),
    ("neg-09", HOLD, "user_negation", "without fragrance", "Daily Lotion", "Fragrance-free formula.", {}, "met"),
    ("neg-10", HOLD, "user_negation", "avoid polyester", "Trail Tee", "Soft everyday fabric.", {"Material": "100% polyester"}, "not_met"),
    ("neg-11", HOLD, "user_negation", "no rgb lighting", "Quiet Keyboard", "Low-profile keys, white legends.", {}, "unknown"),
    # --- the listing denies the feature ------------------------------------
    ("deny-01", DEV, "listing_denial", "noise cancellation", "NW Headphones", "Noise cancellation is not supported.", {}, "not_met"),
    ("deny-02", DEV, "listing_denial", "waterproof", "City Jacket", "This jacket is not waterproof.", {}, "not_met"),
    ("deny-03", DEV, "listing_denial", "headphone jack", "P7 Phone", "No headphone jack.", {}, "not_met"),
    ("deny-04", DEV, "listing_denial", "dishwasher safe", "Oak Board", "Hand wash only.", {}, "not_met"),
    ("deny-05", DEV, "listing_denial", "bluetooth", "Desk Radio", "Classic FM radio.", {"Bluetooth": "No"}, "not_met"),
    ("deny-06", DEV, "listing_denial", "waterproof", "Jacket", "Fully waterproof shell. Not waterproof at the zips.", {}, "unknown"),
    ("deny-07", DEV, "listing_denial", "charger", "P7 Phone", "Charger not included.", {}, "not_met"),
    ("deny-08", DEV, "listing_denial", "battery life", "Slim Tablet", "Thin design without compromising battery life.", {}, "unknown"),
    ("deny-09", DEV, "listing_denial", "leather", "Tote Bag", "Made from faux leather.", {}, "not_met"),
    ("deny-10", HOLD, "listing_denial", "nfc", "Mini Phone", "Dual SIM handset.", {"NFC": "Not supported"}, "not_met"),
    ("deny-11", HOLD, "listing_denial", "touchscreen", "Work Laptop 14", "This model does not have a touchscreen.", {}, "not_met"),
    ("deny-12", HOLD, "listing_denial", "backlit keyboard", "Work Laptop 14", "The keyboard is not backlit.", {}, "not_met"),
    ("deny-13", HOLD, "listing_denial", "wall mount", "55 inch TV", "Wall mount sold separately.", {}, "not_met"),
    ("deny-14", HOLD, "listing_denial", "storage space", "Compact Desk", "No need to worry about storage space.", {}, "unknown"),
    ("deny-15", HOLD, "listing_denial", "gps", "Fit Band 3", "Lacks built-in GPS.", {}, "not_met"),
    # --- related keyword is not evidence -----------------------------------
    ("kw-01", DEV, "keyword_trap", "gaming laptop", "Hill Farm Board Game", "A strategy game for the whole family.", {}, "unknown"),
    ("kw-02", DEV, "keyword_trap", "office chair", "Glow Desk Lamp", "Will work with any bulb.", {}, "unknown"),
    ("kw-03", DEV, "keyword_trap", "wireless charging", "Pods Wireless Earbuds", "Comes with a charging case and USB cable.", {}, "unknown"),
    ("kw-04", DEV, "keyword_trap", "at least 50MP camera", "P7 Phone", "Sharp 12MP camera.", {}, "not_met"),
    ("kw-05", DEV, "keyword_trap", "long battery life", "Wired Mouse", "USB cable, no battery needed.", {}, "unknown"),
    ("kw-06", DEV, "keyword_trap", "battery", "Fast Cable", "Supports fast charging for phones.", {}, "unknown"),
    ("kw-07", DEV, "keyword_trap", "budget phone", "Zen Phone", "Exceptional value and craftsmanship.", {}, "unknown"),
    ("kw-08", DEV, "keyword_trap", "5g phone", "Zen Phone", "4G LTE phone with dual SIM.", {}, "unknown"),
    ("kw-09", HOLD, "keyword_trap", "stainless steel body", "Travel Mug", "Plastic body with a stainless steel spoon.", {}, "unknown"),
    ("kw-10", HOLD, "keyword_trap", "gaming monitor", "Chess Set", "Board game with wooden pieces.", {}, "unknown"),
    ("kw-11", HOLD, "keyword_trap", "fast performance", "Quick-Dry Towel", "Dries fast after every swim.", {}, "unknown"),
    ("kw-12", HOLD, "keyword_trap", "camera", "Contact Set", "Daily lens cleaning solution.", {}, "unknown"),
    ("kw-13", HOLD, "keyword_trap", "student laptop", "Learning Blocks", "A learning toy for toddlers.", {}, "unknown"),
    # --- numbers -----------------------------------------------------------
    ("num-01", DEV, "numeric", "15.6 inch screen", "Work Laptop", '15.6" screen, matte.', {}, "met"),
    ("num-02", DEV, "numeric", "at least 16GB RAM", "Work Laptop 8GB RAM 512GB SSD", "", {}, "not_met"),
    ("num-03", DEV, "numeric", "at least 16GB RAM", "Work Laptop", "", {"RAM": "16 GB", "Storage": "512 GB"}, "met"),
    ("num-04", DEV, "numeric", "under 2 kg", "Work Laptop", "", {"Weight": "1.4 kg", "Shipping weight": "2.6 kg"}, "met"),
    ("num-05", DEV, "numeric", "battery at least 20 hours", "NW Headphones", "", {"Battery life": "30 hours", "Battery charging time": "2 hours"}, "met"),
    ("num-06", DEV, "numeric", "at least 2 years warranty", "Drill", "Backed by a 1 year warranty.", {}, "not_met"),
    ("num-07", DEV, "numeric", "at least 2 years warranty", "Drill", "36 months warranty included.", {}, "met"),
    ("num-08", DEV, "numeric", "at least 120 hz", "55 inch TV", "", {"Refresh rate": "60 Hz"}, "not_met"),
    ("num-09", DEV, "numeric", "under $500", "P7 Phone", "500 nits display.", {}, "not_met"),  # priced 699 USD below
    ("num-10", HOLD, "numeric", "at least 48 megapixels", "P8 Phone", "50 MP main camera.", {}, "met"),
    ("num-11", HOLD, "numeric", "at least 256GB storage", "P8 Phone 8GB RAM 256GB storage", "", {}, "met"),
    ("num-12", HOLD, "numeric", "noise under 40 dB", "Air Purifier", "", {"Noise level": "52 dB"}, "not_met"),
    ("num-13", HOLD, "numeric", "under 1 kg", "Tablet 11", "", {"Weight": "480 g", "Package weight": "1.1 kg"}, "met"),
    ("num-14", HOLD, "numeric", "at least 1000 rpm", "Hand Blender", "", {"Speed": "800 rpm"}, "not_met"),
    ("num-15", HOLD, "numeric", "under $1000", "P7 Phone", "Bright display.", {}, "met"),  # priced 699 USD below
    # --- equivalent wording ------------------------------------------------
    ("eq-01", DEV, "equivalence", "noise cancelling", "NW Headphones", "Hybrid active noise cancellation.", {}, "met"),
    ("eq-02", DEV, "equivalence", "waterproof", "Dive Speaker", "Rated IPX7.", {}, "met"),
    ("eq-03", DEV, "equivalence", "4k", "55 inch TV", "", {"Resolution": "3840 x 2160"}, "met"),
    ("eq-04", DEV, "equivalence", "gaming laptop", "Raptor Laptop 15", "Built for gaming.", {}, "met"),
    ("eq-05", DEV, "equivalence", "wireless headphones", "NW Wireless Headphones", "", {}, "met"),
    ("eq-06", DEV, "equivalence", "usb-c", "Orbit Adapter", "Two USB Type-C ports.", {}, "met"),
    ("eq-07", HOLD, "equivalence", "water resistant", "Fit Band", "IP68 rated.", {}, "met"),
    ("eq-08", HOLD, "equivalence", "fast charging", "P8 Phone", "Supports quick charge.", {}, "met"),
    ("eq-09", HOLD, "equivalence", "foldable", "Camp Chair", "Folding frame with a carry bag.", {}, "met"),
    ("eq-10", HOLD, "equivalence", "adjustable height desk", "Rise Desk", "Height adjustable from 70 to 120 cm.", {}, "met"),
    # --- not decidable from one listing ------------------------------------
    ("und-01", DEV, "undecidable", "lighter than my old laptop", "Work Laptop", "Lighter than before.", {}, "unknown"),
    ("und-02", DEV, "undecidable", "if it has a camera it must have a shutter", "Work Laptop", "HD camera.", {}, "unknown"),
    ("und-03", DEV, "undecidable", "under 2 kg and over 3 kg", "Work Laptop", "", {"Weight": "2.5 kg"}, "unknown"),
    ("und-04", HOLD, "undecidable", "better camera than the iPhone 15", "P8 Phone", "Great camera.", {}, "unknown"),
    ("und-05", HOLD, "undecidable", "wireless but not wireless", "NW Wireless Headphones", "", {}, "unknown"),
    ("und-06", HOLD, "undecidable", "wheels if it weighs over 20 kg", "Storm Suitcase", "Four spinner wheels.", {}, "unknown"),
]
