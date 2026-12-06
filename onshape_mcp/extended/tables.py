"""Reference tables for 3D printed furniture: screws, heat-set inserts, magnets, VESA,
filament materials and Young's moduli. Values are typical design values in millimetres."""

# Metric socket head cap screws (ISO 4762): clearance hole (medium fit), head diameter,
# head height, counterbore diameter/depth for printed parts, pilot hole for self-tapping
# into plastic, countersink head diameter (ISO 10642).
SCREWS = {
    "M2": {
        "clearance": 2.4,
        "head": 3.8,
        "headHeight": 2.0,
        "cbore": 4.5,
        "cboreDepth": 2.4,
        "pilot": 1.7,
        "csink": 4.4,
    },
    "M2.5": {
        "clearance": 2.9,
        "head": 4.5,
        "headHeight": 2.5,
        "cbore": 5.3,
        "cboreDepth": 2.9,
        "pilot": 2.1,
        "csink": 5.5,
    },
    "M3": {
        "clearance": 3.4,
        "head": 5.5,
        "headHeight": 3.0,
        "cbore": 6.5,
        "cboreDepth": 3.5,
        "pilot": 2.5,
        "csink": 6.7,
    },
    "M4": {
        "clearance": 4.5,
        "head": 7.0,
        "headHeight": 4.0,
        "cbore": 8.0,
        "cboreDepth": 4.5,
        "pilot": 3.3,
        "csink": 9.0,
    },
    "M5": {
        "clearance": 5.5,
        "head": 8.5,
        "headHeight": 5.0,
        "cbore": 10.0,
        "cboreDepth": 5.5,
        "pilot": 4.2,
        "csink": 11.2,
    },
    "M6": {
        "clearance": 6.6,
        "head": 10.0,
        "headHeight": 6.0,
        "cbore": 11.0,
        "cboreDepth": 6.5,
        "pilot": 5.0,
        "csink": 13.4,
    },
    "M8": {
        "clearance": 9.0,
        "head": 13.0,
        "headHeight": 8.0,
        "cbore": 14.5,
        "cboreDepth": 8.6,
        "pilot": 6.8,
        "csink": 17.9,
    },
}

# Heat-set threaded inserts (common short brass inserts): hole diameter, insert length,
# recommended hole depth and minimum boss diameter.
INSERTS = {
    "M2": {"hole": 3.2, "length": 4.0, "depth": 5.0, "boss": 6.0},
    "M2.5": {"hole": 3.6, "length": 5.7, "depth": 6.5, "boss": 6.5},
    "M3": {"hole": 4.0, "length": 5.7, "depth": 6.5, "boss": 7.5},
    "M4": {"hole": 5.6, "length": 8.1, "depth": 9.0, "boss": 9.5},
    "M5": {"hole": 6.4, "length": 9.5, "depth": 10.5, "boss": 11.0},
}

# VESA mounting patterns: pitch (square) and screw size.
VESA = {"75": (75, "M4"), "100": (100, "M4"), "200": (200, "M6"), "100x200": ((100, 200), "M6")}

# Filament density g/cm³, typical price €/kg, Young's modulus (printed) MPa.
FILAMENTS = {
    "PLA": {"density": 1.24, "price": 20.0, "E": 3000},
    "PETG": {"density": 1.27, "price": 22.0, "E": 2000},
    "ABS": {"density": 1.04, "price": 22.0, "E": 1900},
    "ASA": {"density": 1.07, "price": 28.0, "E": 1900},
    "TPU": {"density": 1.21, "price": 30.0, "E": 50},
    "PA": {"density": 1.14, "price": 45.0, "E": 1500},
    "PC": {"density": 1.20, "price": 40.0, "E": 2200},
    "PLA-CF": {"density": 1.29, "price": 35.0, "E": 5000},
    "PETG-CF": {"density": 1.30, "price": 38.0, "E": 4000},
}

# Young's moduli of common board materials in MPa (for deflection checks).
MODULI = {
    **{name: v["E"] for name, v in FILAMENTS.items()},
    "PLYWOOD": 8000,
    "MDF": 3000,
    "BEECH": 12000,
    "OAK": 11000,
    "PINE": 9000,
    "ALUMINUM": 69000,
    "STEEL": 210000,
    "ACRYLIC": 3000,
}

# Fit clearances for FDM printing (total diametral / gap per side) in mm.
FITS = {
    "PRESS": 0.0,
    "TIGHT": 0.1,
    "SNUG": 0.2,
    "SLIDING": 0.3,
    "FREE": 0.5,
    "LOOSE": 0.8,
}

# Typical monitor weights in kg by diagonal (inches), without stand.
MONITOR_WEIGHTS = {22: 3.0, 24: 3.8, 27: 5.0, 32: 7.0, 34: 7.5, 38: 9.0, 49: 13.0}
