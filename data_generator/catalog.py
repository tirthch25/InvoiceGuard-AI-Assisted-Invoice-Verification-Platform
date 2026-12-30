"""Made-up B2B vendor catalog, industry item catalogs, and paraphrase helpers.

All company names, tax IDs, addresses, and items are fictional.
Vendors are strictly partitioned into 18 tune vendors and 6 held-out test vendors
so evaluation tests generalization to unseen suppliers and POs.
"""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class CatalogItem:
    item_code: str
    description: str
    unit_price: Decimal
    unit: str
    paraphrases: tuple[str, ...]


@dataclass(frozen=True)
class VendorTemplate:
    key: str
    name: str
    tax_id: str
    address: str
    email: str
    phone: str
    industry: str
    split: str  # "tune" or "test"
    payment_terms: str


VENDORS: tuple[VendorTemplate, ...] = (
    # --- TUNE SPLIT (18 unique vendors) ---
    VendorTemplate("v01", "Northbridge Fasteners Ltd", "TX-4821901", "410 Foundry Way, Cleveland, OH 44114", "billing@northbridge-fasteners.example", "+1-216-555-0101", "hardware", "tune", "Net 30"),
    VendorTemplate("v02", "Alder & Pine Packaging Co", "TX-7392045", "88 Harbor Rd, Tacoma, WA 98402", "ar@alderpine-pack.example", "+1-253-555-0102", "packaging", "tune", "Net 30"),
    VendorTemplate("v03", "Kestrel Office Supply Group", "TX-5510382", "1250 Market St, Denver, CO 80202", "invoices@kestrel-office.example", "+1-303-555-0103", "office", "tune", "Net 15"),
    VendorTemplate("v04", "Copperline Electrical Systems", "TX-6194827", "742 Ampere Ave, Pittsburgh, PA 15222", "accounts@copperline-elec.example", "+1-412-555-0104", "electrical", "tune", "Net 45"),
    VendorTemplate("v05", "Meridian Lab Consumables Inc", "TX-8241930", "305 Research Pkwy, Durham, NC 27709", "billing@meridian-lab.example", "+1-919-555-0105", "lab", "tune", "Net 30"),
    VendorTemplate("v06", "Redwood Safety & PPE Corp", "TX-3908142", "512 Industrial Blvd, Portland, OR 97214", "ar@redwood-safety.example", "+1-503-555-0106", "safety", "tune", "Net 30"),
    VendorTemplate("v07", "Summit HVAC Components LLC", "TX-9023415", "910 Ductwork Ln, Kansas City, MO 64108", "finance@summit-hvac.example", "+1-816-555-0107", "hvac", "tune", "Net 30"),
    VendorTemplate("v08", "Clearview IT Peripherals", "TX-4476291", "220 Silicon Dr, Austin, TX 78701", "billing@clearview-it.example", "+1-512-555-0108", "it", "tune", "Net 15"),
    VendorTemplate("v09", "Ironclad Bearings & Seals", "TX-6620184", "1780 Mill Rd, Milwaukee, WI 53204", "ap@ironclad-bearings.example", "+1-414-555-0109", "hardware", "tune", "Net 30"),
    VendorTemplate("v10", "CorrugateWorks Midwest", "TX-2849103", "65 Freight Yard Rd, Indianapolis, IN 46204", "invoices@corrugateworks.example", "+1-317-555-0110", "packaging", "tune", "Net 30"),
    VendorTemplate("v11", "Harborview Paper & Print", "TX-5182734", "401 Press St, Baltimore, MD 21202", "billing@harborview-print.example", "+1-410-555-0111", "office", "tune", "Net 30"),
    VendorTemplate("v12", "VoltEdge Cable & Conduit", "TX-7731920", "815 Grid Blvd, Phoenix, AZ 85004", "ar@voltedge-cable.example", "+1-602-555-0112", "electrical", "tune", "Net 45"),
    VendorTemplate("v13", "BioPure Glassware Supply", "TX-3351908", "128 Flask Ct, Madison, WI 53703", "billing@biopure-glass.example", "+1-608-555-0113", "lab", "tune", "Net 30"),
    VendorTemplate("v14", "ShieldGuard Workwear Co", "TX-8890421", "990 Loom St, Charlotte, NC 28202", "invoices@shieldguard.example", "+1-704-555-0114", "safety", "tune", "Net 30"),
    VendorTemplate("v15", "BreezeLine Filters & Valves", "TX-4918273", "355 Turbine Rd, Nashville, TN 37201", "ar@breezeline-hvac.example", "+1-615-555-0115", "hvac", "tune", "Net 30"),
    VendorTemplate("v16", "ByteRack Network Gear", "TX-6049182", "1140 Fiber Ln, Raleigh, NC 27601", "billing@byterack-net.example", "+1-919-555-0116", "it", "tune", "Net 15"),
    VendorTemplate("v17", "Granite Tooling & Hardware", "TX-7152839", "620 Anvil St, Detroit, MI 48201", "finance@granite-tooling.example", "+1-313-555-0117", "hardware", "tune", "Net 30"),
    VendorTemplate("v18", "WrapRight Logistics Supplies", "TX-2093847", "480 Pallet Way, Columbus, OH 43215", "ar@wrapright-log.example", "+1-614-555-0118", "packaging", "tune", "Net 30"),
    # --- HELD-OUT TEST SPLIT (6 unseen vendors) ---
    VendorTemplate("v19", "Bluebell Industrial Fastening", "TX-9512834", "275 Rivet Rd, Cincinnati, OH 45202", "billing@bluebell-ind.example", "+1-513-555-0201", "hardware", "test", "Net 30"),
    VendorTemplate("v20", "KraftBox Shipping Materials", "TX-8421096", "530 Carton Ave, Louisville, KY 40202", "ar@kraftbox-ship.example", "+1-502-555-0202", "packaging", "test", "Net 30"),
    VendorTemplate("v21", "MetroDesk Workplace Essentials", "TX-7639104", "190 Ledger St, Minneapolis, MN 55401", "invoices@metrodesk.example", "+1-612-555-0203", "office", "test", "Net 15"),
    VendorTemplate("v22", "PhaseFlow Switchgear Ltd", "TX-6548291", "680 Breaker Rd, Houston, TX 77002", "billing@phaseflow-elec.example", "+1-713-555-0204", "electrical", "test", "Net 45"),
    VendorTemplate("v23", "ApexPrecision Labware", "TX-5457382", "144 Pipette Dr, Salt Lake City, UT 84101", "ar@apexprecision.example", "+1-801-555-0205", "lab", "test", "Net 30"),
    VendorTemplate("v24", "SafeStep Facility Protection", "TX-4366473", "775 Beacon Blvd, Tampa, FL 33602", "finance@safestep-ppe.example", "+1-813-555-0206", "safety", "test", "Net 30"),
)

ITEMS_BY_INDUSTRY: dict[str, tuple[CatalogItem, ...]] = {
    "hardware": (
        CatalogItem("HW-1001", "Hex Bolt M10 x 40mm Stainless Steel (Box of 100)", Decimal("24.50"), "box", ("M10x40 SS Hex Bolts 100pk", "Stainless Hex Bolt M10 40mm - 100ct")),
        CatalogItem("HW-1002", "Nylon Lock Nut M10 Zinc Plated (Box of 100)", Decimal("14.20"), "box", ("M10 Nyloc Nuts Zinc 100/box", "Zinc Lock Nut M10 (100 pack)")),
        CatalogItem("HW-1003", "Deep Groove Ball Bearing 6205-2RS", Decimal("18.75"), "ea", ("Bearing 6205-2RS Sealed", "6205 2RS Ball Bearing unit")),
        CatalogItem("HW-1004", "Flat Washer M12 Grade 8 (Pack of 200)", Decimal("11.90"), "pack", ("M12 Gr8 Flat Washers 200ct", "Grade 8 Washer M12 - 200pk")),
        CatalogItem("HW-1005", "Heavy Duty Toggle Clamp 300kg", Decimal("32.40"), "ea", ("300kg Toggle Clamp HD", "Hold-Down Toggle Clamp 300kg")),
        CatalogItem("HW-1006", "PTFE Thread Seal Tape 12mm x 15m (10-Pack)", Decimal("9.80"), "pack", ("Teflon Tape 12mm 10pk", "Thread Seal Tape 12mmx15m (10 rolls)")),
    ),
    "packaging": (
        CatalogItem("PK-2001", "Corrugated Shipping Box 18x12x12in (Bundle of 25)", Decimal("42.00"), "bundle", ("18x12x12 Corrugated Cartons 25ct", "Shipping Boxes 18x12x12 - 25/bdl")),
        CatalogItem("PK-2002", "Heavy Duty Stretch Wrap Film 18in x 1500ft", Decimal("19.60"), "roll", ("Stretch Film Roll 18in 1500ft", "Pallet Wrap 18in x 1500ft HD")),
        CatalogItem("PK-2003", "Acrylic Packing Tape 2in x 110yd (Case of 36)", Decimal("58.50"), "case", ("Clear Carton Tape 2in 36/cs", "Packing Tape 2in x 110yd (36 rolls)")),
        CatalogItem("PK-2004", "Small Bubble Cushion Roll 12in x 175ft", Decimal("27.30"), "roll", ("Bubble Wrap 12in 175ft Sm", "Cushioning Bubble Roll 12in")),
        CatalogItem("PK-2005", "4x6 Direct Thermal Shipping Labels (Roll of 1000)", Decimal("16.40"), "roll", ("Thermal Labels 4x6 1000/roll", "4x6 Shipping Label Roll (1k)")),
        CatalogItem("PK-2006", "Kraft Void Fill Paper Roll 24in x 900ft", Decimal("34.80"), "roll", ("Kraft Paper Void Fill 24in", "Brown Packing Paper 24inx900ft")),
    ),
    "office": (
        CatalogItem("OF-3001", "Copy Paper A4 80gsm White (Case of 5 Reams)", Decimal("31.00"), "case", ("A4 80gsm Printer Paper 5 reams", "White Copy Paper A4 Case/5")),
        CatalogItem("OF-3002", "Black Laser Toner Cartridge High Yield", Decimal("89.50"), "ea", ("HY Black Laser Toner Cart.", "High-Yield Toner Black")),
        CatalogItem("OF-3003", "Ergonomic Wireless Mouse 2.4GHz", Decimal("26.75"), "ea", ("Wireless Ergo Mouse 2.4G", "Ergonomic Cordless Mouse")),
        CatalogItem("OF-3004", "Whiteboard Dry Erase Markers Assorted (12-Pack)", Decimal("13.25"), "pack", ("Dry Erase Markers 12ct Asst", "Whiteboard Marker Set (12)")),
        CatalogItem("OF-3005", "Thermal Laminating Pouches Letter (Pack of 100)", Decimal("18.90"), "pack", ("Laminating Pouches Letter 100pk", "Letter Thermal Pouches 100ct")),
        CatalogItem("OF-3006", "Hanging File Folders Letter Green (Box of 25)", Decimal("21.40"), "box", ("Green Hanging Folders 25/bx", "Letter File Folders Hanging 25ct")),
    ),
    "electrical": (
        CatalogItem("EL-4001", "THHN Copper Building Wire 12 AWG (500ft Spool)", Decimal("96.00"), "spool", ("12 AWG THHN Cu Wire 500ft", "Copper Wire THHN 12AWG 500ft")),
        CatalogItem("EL-4002", "20A Single-Pole Circuit Breaker Thermal-Mag", Decimal("14.85"), "ea", ("Circuit Breaker 20A 1P", "20 Amp Single Pole Breaker")),
        CatalogItem("EL-4003", "EMT Steel Conduit 3/4in x 10ft (Bundle of 10)", Decimal("112.00"), "bundle", ("3/4in EMT Conduit 10ft x10", "Steel Conduit EMT 3/4in (10pk)")),
        CatalogItem("EL-4004", "Industrial LED High-Bay Light 150W 5000K", Decimal("128.50"), "ea", ("150W LED High Bay 5000K", "High-Bay LED Fixture 150W")),
        CatalogItem("EL-4005", "Weatherproof Junction Box 6x6x4in NEMA 4X", Decimal("39.20"), "ea", ("NEMA 4X Junction Box 6x6x4", "Outdoor Enclosure 6x6x4in")),
        CatalogItem("EL-4006", "Twist-On Wire Connectors Yellow (Jar of 500)", Decimal("28.60"), "jar", ("Yellow Wire Nuts 500/jar", "Twist Connectors Yellow 500ct")),
    ),
    "lab": (
        CatalogItem("LB-5001", "Nitrile Powder-Free Exam Gloves Medium (Case of 1000)", Decimal("74.00"), "case", ("Nitrile Gloves Med PF 1000/cs", "PF Exam Gloves Nitrile M (1k)")),
        CatalogItem("LB-5002", "Borosilicate Beaker Set 50mL-1000mL (6-Piece)", Decimal("48.50"), "set", ("Boro Glass Beakers 6pc Set", "Beaker Set 50-1000mL Borosil.")),
        CatalogItem("LB-5003", "Filtered Pipette Tips 200uL Sterile (Rack of 960)", Decimal("62.80"), "pack", ("200uL Filter Tips Sterile 960ct", "Sterile Pipette Tips 200uL (10 racks)")),
        CatalogItem("LB-5004", "Isopropyl Alcohol 99% Reagent Grade (4L Bottle)", Decimal("37.90"), "bottle", ("IPA 99% Reagent 4L", "Isopropanol 99% 4 Liter")),
        CatalogItem("LB-5005", "Centrifuge Tubes 50mL Conical (Case of 500)", Decimal("84.25"), "case", ("50mL Conical Tubes 500/cs", "Centrifuge Tube 50mL (500ct)")),
        CatalogItem("LB-5006", "Precision Weigh Boats Medium (Pack of 500)", Decimal("22.10"), "pack", ("Weighing Boats Med 500pk", "Lab Weigh Boats M 500ct")),
    ),
    "safety": (
        CatalogItem("SF-6001", "ANSI Z87.1 Clear Safety Glasses (Box of 12)", Decimal("29.40"), "box", ("Clear Safety Glasses 12/bx", "Z87 Safety Eyewear Clear 12pk")),
        CatalogItem("SF-6002", "High-Visibility Reflective Vest Class 2 L/XL", Decimal("12.60"), "ea", ("Hi-Vis Class 2 Vest L/XL", "Reflective Safety Vest Cls2")),
        CatalogItem("SF-6003", "Cut-Resistant Level A4 Work Gloves Large (12-Pair)", Decimal("54.00"), "pack", ("A4 Cut Gloves L 12pr", "Cut-Resist Gloves Lvl A4 (12 pair)")),
        CatalogItem("SF-6004", "Type I Hard Hat Ratchet Suspension White", Decimal("19.80"), "ea", ("White Hard Hat Ratchet", "Safety Helmet Type I White")),
        CatalogItem("SF-6005", "Disposable Earplugs NRR 32dB (Box of 200 Pairs)", Decimal("33.50"), "box", ("Foam Earplugs 32dB 200pr", "Earplugs NRR32 Dispenser 200pr")),
        CatalogItem("SF-6006", "Industrial First Aid Refill Kit 50-Person", Decimal("46.20"), "kit", ("50-Person First Aid Refill", "First Aid Station Refill 50p")),
    ),
    "hvac": (
        CatalogItem("HV-7001", "MERV 13 Pleated Air Filter 20x25x2in (Case of 12)", Decimal("94.80"), "case", ("20x25x2 MERV 13 Filters 12/cs", "Pleated Filter MERV13 20x25x2")),
        CatalogItem("HV-7002", "Programmable Commercial Thermostat 24V", Decimal("78.50"), "ea", ("24V Comm. Thermostat Prog.", "Digital Thermostat 24V Commercial")),
        CatalogItem("HV-7003", "Foil Scrim Kraft Duct Tape 3in x 50yd", Decimal("15.40"), "roll", ("FSK Foil Duct Tape 3inx50yd", "HVAC Foil Tape 3in x 50yd")),
        CatalogItem("HV-7004", "Condensate Drain Pump 115V 1/30 HP", Decimal("69.90"), "ea", ("115V Condensate Pump 1/30HP", "HVAC Drain Pump 115V")),
        CatalogItem("HV-7005", "Blower Motor Capacitor 45/5 MFD 440V", Decimal("17.25"), "ea", ("Dual Run Cap 45/5 MFD 440V", "Motor Capacitor 45/5uF 440V")),
        CatalogItem("HV-7006", "Insulated Flexible Duct 8in x 25ft R-6", Decimal("52.00"), "ea", ("Flex Duct 8in 25ft R6", "R-6 Insulated Duct 8in x 25ft")),
    ),
    "it": (
        CatalogItem("IT-8001", "Cat6A Shielded Patch Cable 7ft Blue (10-Pack)", Decimal("38.00"), "pack", ("Cat6A STP Patch 7ft Blue 10pk", "7ft Blue Cat6A Cable (10)")),
        CatalogItem("IT-8002", "24-Port Gigabit Managed Rack Switch", Decimal("245.00"), "ea", ("24P GbE Managed Switch", "Gigabit Switch 24-Port Rack")),
        CatalogItem("IT-8003", "USB-C Multiport Docking Station Dual 4K", Decimal("134.50"), "ea", ("USB-C Dual 4K Dock", "USB-C Docking Station 4K")),
        CatalogItem("IT-8004", "1U Rack Mount PDU 12-Outlet Surge", Decimal("64.00"), "ea", ("1U 12-Outlet Rack PDU", "Rackmount PDU 12 Outlet")),
        CatalogItem("IT-8005", "SFP+ 10GBASE-SR Optical Transceiver", Decimal("41.20"), "ea", ("10G SFP+ SR Transceiver", "SFP+ Optical Module 10G SR")),
        CatalogItem("IT-8006", "Hook-and-Loop Cable Ties 8in Black (Roll of 100)", Decimal("12.90"), "roll", ("Velcro Cable Ties 8in 100ct", "Hook Loop Ties 8in Blk (100)")),
    ),
}

UNKNOWN_ITEMS: tuple[CatalogItem, ...] = (
    CatalogItem("MISC-901", "Expedited Overnight Freight Surcharge", Decimal("145.00"), "ea", ()),
    CatalogItem("MISC-902", "Custom Pallet Crating & Handling Fee", Decimal("88.50"), "ea", ()),
    CatalogItem("MISC-903", "Unordered Calibration Service Fee", Decimal("195.00"), "ea", ()),
    CatalogItem("MISC-904", "Specialty Solvent Disposal Charge", Decimal("67.25"), "ea", ()),
    CatalogItem("MISC-905", "Emergency Weekend Delivery Fee", Decimal("120.00"), "ea", ()),
    CatalogItem("MISC-906", "Extra Mounting Bracket Kit (Not on PO)", Decimal("54.75"), "kit", ()),
)

BUYER_COMPANY = "InvoiceGuard Demo Manufacturing Inc."
BUYER_ADDRESS = "1500 Lakeshore Plaza, Suite 400, Chicago, IL 60601"
