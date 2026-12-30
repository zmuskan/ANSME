"""A second set of requirement cases, written after the matcher was rewritten.

The first set was visible while the rules were written, so passing it says
little about new wording. These cases were written afterwards and run once;
that first result is kept in ``results/decisions/fresh-first-run``. Later runs
include fixes made after seeing the failures, so only the first run is an
estimate of accuracy on unseen wording. Same columns as ``requirement_cases``.
"""

F = "fresh"
CASES = [
    ("f-01", F, "user_negation", "no bluetooth please", "Studio Wired Headphones", "3.5 mm cable, no Bluetooth.", {}, "met"),
    ("f-02", F, "user_negation", "must not contain nuts", "Oat Bars", "Contains nuts and soy.", {}, "not_met"),
    ("f-03", F, "user_negation", "i don't want a glossy finish", "Matte Monitor", "Glossy finish for vivid colours.", {}, "not_met"),
    ("f-04", F, "user_negation", "paraben-free", "Body Wash", "Free from parabens and sulphates.", {}, "met"),
    ("f-05", F, "user_negation", "no plastic", "Glass Kettle", "", {"Material": "Glass, plastic"}, "not_met"),
    ("f-06", F, "user_negation", "not battery powered", "Wall Clock", "Runs on one AA battery.", {}, "unknown"),
    ("f-07", F, "listing_denial", "ethernet port", "Slim Laptop", "There is no Ethernet port on this model.", {}, "not_met"),
    ("f-08", F, "listing_denial", "removable battery", "Rugged Phone", "The battery is not removable.", {}, "not_met"),
    ("f-09", F, "listing_denial", "stylus", "Draw Tablet", "Stylus sold separately.", {}, "not_met"),
    ("f-10", F, "listing_denial", "wifi", "Basic Printer", "USB only; Wi-Fi is unavailable.", {}, "not_met"),
    ("f-11", F, "listing_denial", "heated seat", "Office Chair", "Unlike the Pro, it does not offer a heated seat.", {}, "not_met"),
    ("f-12", F, "listing_denial", "machine washable", "Wool Throw", "Dry clean only.", {}, "not_met"),
    ("f-13", F, "listing_denial", "memory card slot", "Orbit Phone", "", {"Memory card slot": "None"}, "not_met"),
    ("f-14", F, "listing_denial", "armrests", "Task Chair", "Ships without armrests.", {}, "not_met"),
    ("f-15", F, "listing_denial", "assembly instructions", "Shelf", "No assembly required.", {}, "unknown"),
    ("f-16", F, "keyword_trap", "running shoes", "Desk Fan", "Quiet even when running all night.", {}, "unknown"),
    ("f-17", F, "keyword_trap", "cotton sheets", "Printer Paper", "500 sheets with a cotton feel.", {}, "unknown"),
    ("f-18", F, "keyword_trap", "solar charging", "Power Bank", "USB charging. Solar yellow colour.", {}, "unknown"),
    ("f-19", F, "keyword_trap", "steel frame", "Alu Bike", "Aluminium frame with steel bolts.", {}, "unknown"),
    ("f-20", F, "keyword_trap", "wide fit", "Trail Shoe", "Wide range of colours. Regular fit.", {}, "unknown"),
    ("f-21", F, "keyword_trap", "camera", "Tripod 160", "Compatible with any camera.", {}, "unknown"),
    ("f-22", F, "keyword_trap", "oled tv", "55 inch LED TV", "OLED-like contrast.", {}, "unknown"),
    ("f-23", F, "numeric", "weighs less than 1.5kg", "Slim Laptop", "Weighs just 1.2 kg.", {}, "met"),
    ("f-24", F, "numeric", "screen at least 14 inches", "Slim Laptop", "", {"Display": "13.3 inch IPS"}, "not_met"),
    ("f-25", F, "numeric", "at least 3 usb ports", "Dock", "", {"USB ports": "4"}, "met"),
    ("f-26", F, "numeric", "at least 3 usb ports", "Dock Mini", "Two USB ports.", {}, "not_met"),
    ("f-27", F, "numeric", "less than $700", "Slim Laptop", "", {}, "met"),
    ("f-28", F, "numeric", "budget is 500 dollars", "Slim Laptop", "", {}, "not_met"),
    ("f-29", F, "numeric", "at least 512gb ssd", "Slim Laptop 16GB RAM 1TB SSD", "", {}, "met"),
    ("f-30", F, "numeric", "battery lasting 10+ hours", "Slim Laptop", "Up to 12 hours of battery life.", {}, "met"),
    ("f-31", F, "numeric", "10000 mah or more", "Power Bank", "", {"Capacity": "20000 mAh"}, "met"),
    ("f-32", F, "numeric", "fits 32 inch waist", "Slim Jeans", "", {"Waist": "34 inch"}, "not_met"),
    ("f-33", F, "equivalence", "anc", "NW Buds", "Active noise-cancelling earbuds.", {}, "met"),
    ("f-34", F, "equivalence", "lightweight", "Trail Jacket", "A light-weight shell.", {}, "met"),
    ("f-35", F, "equivalence", "machine washable", "Cotton Throw", "Can be machine washed at 30 degrees.", {}, "met"),
    ("f-36", F, "equivalence", "rechargeable", "Bike Light", "Built-in rechargeable battery.", {}, "met"),
    ("f-37", F, "equivalence", "cordless vacuum", "Sweep Cordless Vacuum", "", {}, "met"),
    ("f-38", F, "equivalence", "organic cotton", "Baby Tee", "", {"Material": "100% organic cotton"}, "met"),
    ("f-39", F, "equivalence", "good for travel", "Fold Kettle", "Ideal for travel.", {}, "met"),
    ("f-40", F, "undecidable", "cheaper than my last one", "Bike Light", "Cheaper than ever.", {}, "unknown"),
    ("f-41", F, "undecidable", "not too heavy", "Cast Pan", "Heavy base.", {}, "unknown"),
    ("f-42", F, "undecidable", "something that lasts", "Bike Light", "Built to last.", {}, "unknown"),
]
