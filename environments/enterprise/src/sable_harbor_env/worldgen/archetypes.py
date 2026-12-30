"""Procedural enterprise archetypes (5 industries) + Sable Harbor reference WorldPack.

Generates deterministic, zero-trademark, canon-disjoint WorldPackSpec instances
across 5 industry families:
  1. industrial_logistics
  2. enterprise_b2b_saas
  3. healthcare_life_sciences
  4. regional_financial_services
  5. regulated_infrastructure

Plus ``sable_harbor_reference_worldpack()``, expressing the canonical 67-person,
6-entity, 7-line, 10-counterparty Sable Harbor enterprise as a first-class
``WorldPackSpec`` ("Enterprise MJCF") reference pack.
"""

from __future__ import annotations

import random
import re
from datetime import date
from decimal import Decimal
from typing import Any

from ..sociotechnical.state import (
    CANON_ROSTER,
    SPACE_REGISTER_SITES,
    ScarTissueAxis,
    _build_immutable_base_graph,
)
from ..strategic.counterparty_tprm import CANON_COUNTERPARTIES
from .brand_gen import check_brand_trademark_safety, generate_brand_spec
from .spec import (
    ARCHETYPE_IDS,
    ArchetypeId,
    BargainingUnitName,
    CapStructureKind,
    CircleName,
    JurisdictionCode,
    StrategicBookId,
    TierName,
    WorldBusinessLineSpec,
    WorldCapHolderSpec,
    WorldCapTableSpec,
    WorldCounterpartySpec,
    WorldDebtFacilitySpec,
    WorldDirectorSpec,
    WorldEntitySpec,
    WorldGovernanceSpec,
    WorldJurisdictionBinding,
    WorldPackError,
    WorldPackSpec,
    WorldPersonSpec,
    WorldSiteSpec,
    WorldSocialEdgeSpec,
)

# ---------------------------------------------------------------------------
# Statutory jurisdiction library (CA, WY, NY, TX, DE, EU_GDPR)
# ---------------------------------------------------------------------------

JURISDICTION_LIBRARY: dict[JurisdictionCode, WorldJurisdictionBinding] = {
    "CA": WorldJurisdictionBinding(
        code="CA",
        name="California (Cal-WARN / CCPA / Same-Day Final Wages)",
        warn_notice_days=60,
        warn_threshold_staff=50,
        establishment_min_staff=75,
        final_pay_business_days=0,
        privacy_regime="CCPA",
        grant_clawback_floor_pct="0.90",
        grant_clawback_usd="0.00",
        union_cba_supported=True,
    ),
    "WY": WorldJurisdictionBinding(
        code="WY",
        name="Wyoming (Federal WARN / 5-Day Final Wages / Workforce Grant)",
        warn_notice_days=60,
        warn_threshold_staff=50,
        establishment_min_staff=100,
        final_pay_business_days=5,
        privacy_regime="STANDARD",
        grant_clawback_floor_pct="0.85",
        grant_clawback_usd="450000.00",
        union_cba_supported=True,
    ),
    "NY": WorldJurisdictionBinding(
        code="NY",
        name="New York (NY-WARN 90d / 25-Staff Threshold / NYDFS)",
        warn_notice_days=90,
        warn_threshold_staff=25,
        establishment_min_staff=50,
        final_pay_business_days=5,
        privacy_regime="GLBA",
        grant_clawback_floor_pct="0.85",
        grant_clawback_usd="300000.00",
        union_cba_supported=True,
    ),
    "TX": WorldJurisdictionBinding(
        code="TX",
        name="Texas (Federal WARN / 6-Day Final Wages / Energy & Industrial)",
        warn_notice_days=60,
        warn_threshold_staff=50,
        establishment_min_staff=100,
        final_pay_business_days=6,
        privacy_regime="STANDARD",
        grant_clawback_floor_pct="0.80",
        grant_clawback_usd="250000.00",
        union_cba_supported=True,
    ),
    "DE": WorldJurisdictionBinding(
        code="DE",
        name="Delaware (Holding Company Corporate Domicile)",
        warn_notice_days=60,
        warn_threshold_staff=50,
        establishment_min_staff=100,
        final_pay_business_days=5,
        privacy_regime="STANDARD",
        grant_clawback_floor_pct="0.85",
        grant_clawback_usd="0.00",
        union_cba_supported=False,
    ),
    "EU_GDPR": WorldJurisdictionBinding(
        code="EU_GDPR",
        name="European Union (GDPR 72h Breach Notice / Works Council Consultation)",
        warn_notice_days=90,
        warn_threshold_staff=20,
        establishment_min_staff=50,
        final_pay_business_days=10,
        privacy_regime="GDPR",
        grant_clawback_floor_pct="0.90",
        grant_clawback_usd="0.00",
        union_cba_supported=True,
    ),
}

# ---------------------------------------------------------------------------
# Synthetic naming pools strictly disjoint from Sable Harbor's 67 canon staff
# ---------------------------------------------------------------------------

_CANON_FULL_NAMES: frozenset[str] = frozenset(p.name.lower() for p in CANON_ROSTER)

_COMPANY_ROOTS: tuple[str, ...] = (
    "Alderbridge",
    "Bramwell",
    "Cairnstone",
    "Copperfield",
    "Crestline",
    "Clearwater",
    "Fenwick",
    "Halcyon",
    "Harborlight",
    "Ironwood",
    "Larkspur",
    "Marlow",
    "Meridian",
    "Northgate",
    "Oakhaven",
    "Quarryside",
    "Redcrest",
    "Ridgeline",
    "Solstice",
    "Sutton",
    "Thornhill",
    "Trellis",
    "Veridian",
    "Vesper",
    "Vireo",
    "Westmoor",
    "Ashford",
    "Barrow",
    "Broadleaf",
    "Silverbrook",
)

_FIRST_NAMES: tuple[str, ...] = (
    "Aiden",
    "Beatrice",
    "Cyrus",
    "Daphne",
    "Elias",
    "Farah",
    "Gideon",
    "Hannah",
    "Isaac",
    "Jocelyn",
    "Keiko",
    "Landon",
    "Miriam",
    "Nolan",
    "Opal",
    "Preston",
    "Quentin",
    "Rosalind",
    "Soren",
    "Talia",
    "Umar",
    "Valerie",
    "Wesley",
    "Ximena",
    "Yusuf",
    "Zara",
    "Arthur",
    "Bianca",
    "Callum",
    "Daria",
    "Emilio",
    "Freya",
    "Graham",
    "Harriet",
    "Idris",
    "Juno",
    "Kieran",
    "Linnea",
    "Malik",
    "Nadia",
    "Orson",
    "Paloma",
    "Rafael",
    "Sienna",
    "Tobias",
    "Una",
    "Vance",
    "Willa",
)

_LAST_NAMES: tuple[str, ...] = (
    "Abernathy",
    "Bauer",
    "Castillo",
    "Delgado",
    "Eastman",
    "Fairchild",
    "Galloway",
    "Holbrook",
    "Ingram",
    "Jarvis",
    "Kowalski",
    "Langford",
    "MacAllister",
    "Navarro",
    "Olsen",
    "Pemberton",
    "Quigley",
    "Radcliffe",
    "Sandoval",
    "Thornton",
    "Underwood",
    "Vargas",
    "Whitaker",
    "Yamamoto",
    "Zamora",
    "Albright",
    "Blackwood",
    "Carlisle",
    "Davenport",
    "Ellington",
    "Fletcher",
    "Granger",
    "Hawthorne",
    "Irving",
    "Jennings",
    "Keating",
    "Lockwood",
    "Montague",
    "Newell",
    "Prescott",
    "Redmond",
    "Sinclair",
    "Trujillo",
    "Wainwright",
    "Yates",
    "Zimmerman",
)

_DIRECTOR_SURNAMES: tuple[str, ...] = (
    "ALVAREZ",
    "BRADFORD",
    "CARMICHAEL",
    "DONOVAN",
    "EMERSON",
    "FITZROY",
    "GARRETT",
    "HOLLISTER",
    "KINGSLEY",
    "LINDQVIST",
    "MORRISON",
    "NORTHRUP",
    "PENNINGTON",
    "REYNOLDS",
    "STAFFORD",
    "TEMPLETON",
    "VALENTINE",
    "WENTWORTH",
    "WHITMORE",
    "ZIMMER",
)

_ARCHETYPE_BLUEPRINTS: dict[ArchetypeId, dict[str, Any]] = {
    "industrial_logistics": {
        "display_label": "Industrial & Logistics Conglomerate",
        "company_suffix": "Industrial Holdings, LLC",
        "default_cap_structure": "ESOP_UNLEVERAGED",
        "default_staff_count": 56,
        "jurisdictions": ("CA", "WY", "TX", "DE"),
        "doctrine": "Industrial Continuity & Rail Safety Charter",
        "continuity_reserve_usd": "2600000.00",
        "close_workday": 8,
        "sites": (
            (
                "SITE-HQ-CA",
                "Sacramento Corporate Operations Center",
                "CA",
                "America/Los_Angeles",
                90,
            ),
            ("SITE-YARD-WY", "Cheyenne Intermodal Yard & Shops", "WY", "America/Denver", 65),
            ("SITE-DEPOT-TX", "Houston Gulf Transload Terminal", "TX", "America/Chicago", 55),
            ("SITE-CORP-DE", "Wilmington Corporate Registry Office", "DE", "America/New_York", 20),
        ),
        "entities": (
            (
                "HOLD",
                "SHI",
                "Holdings, LLC",
                "DE",
                None,
                "100.00",
                "24000000.00",
                "8000000.00",
                "6500000.00",
                False,
            ),
            (
                "LOGI",
                "PS",
                "Logistics Services, Inc.",
                "CA",
                "HOLD",
                "100.00",
                "11000000.00",
                "4500000.00",
                "3200000.00",
                False,
            ),
            (
                "RAIL",
                "ARU",
                "Basin Rail & Transload, LLC",
                "WY",
                "HOLD",
                "100.00",
                "12500000.00",
                "19000000.00",
                "4500000.00",
                True,
            ),
            (
                "TERM",
                "BST",
                "Shortline Terminal Operations, Inc.",
                "WY",
                "RAIL",
                "100.00",
                "4800000.00",
                "9500000.00",
                "1800000.00",
                False,
            ),
            (
                "MATS",
                "RWH",
                "Bulk Materials Recovery, LLC",
                "TX",
                "HOLD",
                "100.00",
                "7200000.00",
                "11000000.00",
                "2400000.00",
                False,
            ),
        ),
        "lines": (
            (
                "FREIGHT_HAULAGE",
                "Bulk Freight Haulage",
                "RAIL",
                "2650000.00",
                "1780000.00",
                "140000.00",
                1,
                "28500.00",
                "0.10",
            ),
            (
                "TRANSLOAD_TERMINAL",
                "Intermodal Transload Ops",
                "TERM",
                "1380000.00",
                "940000.00",
                "75000.00",
                1,
                "27000.00",
                "0.09",
            ),
            (
                "MATERIALS_RECOVERY",
                "Industrial Minerals Recovery",
                "MATS",
                "1920000.00",
                "1260000.00",
                "110000.00",
                1,
                "29500.00",
                "0.12",
            ),
            (
                "ENGINEERING_ADVISORY",
                "Supply-Chain Engineering",
                "LOGI",
                "1640000.00",
                "1090000.00",
                "35000.00",
                1,
                "34500.00",
                "0.16",
            ),
            (
                "FLEET_TELEMETRY",
                "Fleet Dispatch Software",
                "HOLD",
                "920000.00",
                "610000.00",
                "45000.00",
                1,
                "36000.00",
                "0.15",
            ),
        ),
        "unions": ("SMART_TD", "BMWED"),
        "counterparties": (
            (
                "CP-CARRIER-01",
                "Highline Bulk Carriers, LLC",
                "Highline Bulk",
                "RAIL_CARRIER",
                "CRITICAL",
                "RAIL",
                "FREIGHT_HAULAGE",
                "WY",
                "265000.00",
                False,
                "FRA_RAIL",
            ),
            (
                "CP-HOST-01",
                "Redstone Quarry Partners",
                "Redstone Quarry",
                "EXTERNAL_HOST",
                "CRITICAL",
                "MATS",
                "MATERIALS_RECOVERY",
                "TX",
                "310000.00",
                False,
                "MSHA_MINE",
            ),
            (
                "CP-SAAS-01",
                "Keystone Payroll Clearing, Inc.",
                "Keystone Payroll",
                "SAAS_CRITICAL",
                "CRITICAL",
                "HOLD",
                "CORPORATE_SHARED",
                "CA",
                "64000.00",
                True,
                None,
            ),
            (
                "CP-VEND-01",
                "Bramble Background Screening",
                "Bramble Screening",
                "VENDOR",
                "HIGH",
                "HOLD",
                "CORPORATE_SHARED",
                "CA",
                "39000.00",
                True,
                None,
            ),
            (
                "CP-RAIL-02",
                "Prairie Rolling Stock Leasing",
                "Prairie Rolling",
                "RAIL_CARRIER",
                "HIGH",
                "TERM",
                "TRANSLOAD_TERMINAL",
                "WY",
                "178000.00",
                False,
                "DOT_FMCSA",
            ),
            (
                "CP-CUST-01",
                "Granite Peak Aggregates Corp.",
                "Granite Peak",
                "CUSTOMER",
                "CRITICAL",
                "RAIL",
                "FREIGHT_HAULAGE",
                "WY",
                "420000.00",
                False,
                None,
            ),
        ),
    },
    "enterprise_b2b_saas": {
        "display_label": "Enterprise B2B SaaS Platform",
        "company_suffix": "Cloud Technologies, Inc.",
        "default_cap_structure": "SPONSOR_PRIVATE",
        "default_staff_count": 52,
        "jurisdictions": ("CA", "NY", "DE", "EU_GDPR"),
        "doctrine": "Cloud Reliability & Customer Trust Charter",
        "continuity_reserve_usd": "3000000.00",
        "close_workday": 7,
        "sites": (
            ("SITE-HQ-CA", "San Jose Product & Engineering Hub", "CA", "America/Los_Angeles", 85),
            ("SITE-COM-NY", "Manhattan Enterprise Revenue Office", "NY", "America/New_York", 60),
            ("SITE-EU-DUB", "Dublin EMEA Cloud Operations Center", "EU_GDPR", "Europe/Dublin", 45),
            ("SITE-CORP-DE", "Wilmington Corporate Registry Office", "DE", "America/New_York", 15),
        ),
        "entities": (
            (
                "TOPCO",
                "SHI",
                "Technologies Holdings, Inc.",
                "DE",
                None,
                "100.00",
                "28000000.00",
                "3500000.00",
                "8000000.00",
                False,
            ),
            (
                "CLOUD",
                "PS",
                "Core Cloud Platform, Inc.",
                "CA",
                "TOPCO",
                "100.00",
                "14500000.00",
                "4200000.00",
                "4500000.00",
                False,
            ),
            (
                "ANLYT",
                "RWH",
                "Data Analytics Systems, LLC",
                "NY",
                "TOPCO",
                "100.00",
                "8400000.00",
                "2100000.00",
                "2500000.00",
                False,
            ),
            (
                "EMEA",
                "ARU",
                "Europe Cloud Services DAC",
                "EU_GDPR",
                "TOPCO",
                "100.00",
                "9600000.00",
                "1800000.00",
                "3800000.00",
                True,
            ),
        ),
        "lines": (
            (
                "CORE_SUBSCRIPTIONS",
                "Core Enterprise ARR Platform",
                "CLOUD",
                "3400000.00",
                "1950000.00",
                "95000.00",
                1,
                "41000.00",
                "0.18",
            ),
            (
                "TELEMETRY_ANALYTICS",
                "Usage Telemetry & BI Cloud",
                "ANLYT",
                "1850000.00",
                "1180000.00",
                "55000.00",
                1,
                "39500.00",
                "0.16",
            ),
            (
                "EMEA_MANAGED_CLOUD",
                "EMEA Sovereign Cloud Hosting",
                "EMEA",
                "1620000.00",
                "1040000.00",
                "65000.00",
                1,
                "37000.00",
                "0.14",
            ),
            (
                "IMPLEMENTATION_SVCS",
                "Enterprise Onboarding Advisory",
                "TOPCO",
                "1120000.00",
                "820000.00",
                "20000.00",
                1,
                "36000.00",
                "0.15",
            ),
        ),
        "unions": (),
        "counterparties": (
            (
                "CP-INFRA-01",
                "Northwind Bare-Metal Hosting, LLC",
                "Northwind Hosting",
                "EXTERNAL_HOST",
                "CRITICAL",
                "CLOUD",
                "CORE_SUBSCRIPTIONS",
                "CA",
                "340000.00",
                True,
                None,
            ),
            (
                "CP-IDP-01",
                "Sentinel Identity Vault, Inc.",
                "Sentinel Vault",
                "SAAS_CRITICAL",
                "CRITICAL",
                "TOPCO",
                "CORPORATE_SHARED",
                "CA",
                "92000.00",
                True,
                None,
            ),
            (
                "CP-PAY-01",
                "Clearledger Billing Ops, Inc.",
                "Clearledger",
                "SAAS_CRITICAL",
                "HIGH",
                "TOPCO",
                "CORPORATE_SHARED",
                "NY",
                "68000.00",
                True,
                None,
            ),
            (
                "CP-AUDIT-01",
                "Mariner Privacy Assessors Ltd.",
                "Mariner Privacy",
                "VENDOR",
                "HIGH",
                "EMEA",
                "EMEA_MANAGED_CLOUD",
                "EU_GDPR",
                "54000.00",
                True,
                "EU_DPA",
            ),
            (
                "CP-CUST-01",
                "Cobalt Retail Holdings PLC",
                "Cobalt Retail",
                "CUSTOMER",
                "CRITICAL",
                "CLOUD",
                "CORE_SUBSCRIPTIONS",
                "NY",
                "490000.00",
                False,
                None,
            ),
            (
                "CP-CUST-02",
                "Vanguardia Manufacturing GmbH",
                "Vanguardia Mfg",
                "CUSTOMER",
                "HIGH",
                "EMEA",
                "EMEA_MANAGED_CLOUD",
                "EU_GDPR",
                "310000.00",
                False,
                None,
            ),
        ),
    },
    "healthcare_life_sciences": {
        "display_label": "Healthcare & Life Sciences Group",
        "company_suffix": "Biosciences Group, Inc.",
        "default_cap_structure": "PUBLIC_FLOAT",
        "default_staff_count": 54,
        "jurisdictions": ("CA", "NY", "DE", "EU_GDPR"),
        "doctrine": "Patient Safety, GxP & Clinical Integrity Charter",
        "continuity_reserve_usd": "3400000.00",
        "close_workday": 8,
        "sites": (
            ("SITE-HQ-CA", "San Diego Clinical & Assay Campus", "CA", "America/Los_Angeles", 95),
            ("SITE-LAB-NY", "Hudson Valley Molecular Reference Lab", "NY", "America/New_York", 70),
            (
                "SITE-EU-CLIN",
                "Basel European Trial Coordination Hub",
                "EU_GDPR",
                "Europe/Zurich",
                45,
            ),
            ("SITE-CORP-DE", "Wilmington Corporate Registry Office", "DE", "America/New_York", 15),
        ),
        "entities": (
            (
                "BIOH",
                "SHI",
                "Biosciences Holdings, Inc.",
                "DE",
                None,
                "100.00",
                "32000000.00",
                "9000000.00",
                "9500000.00",
                False,
            ),
            (
                "DIAG",
                "PS",
                "Clinical Diagnostics Labs, Inc.",
                "CA",
                "BIOH",
                "100.00",
                "13800000.00",
                "14500000.00",
                "4800000.00",
                False,
            ),
            (
                "TRIAL",
                "RWH",
                "Biopharma Trial Operations, LLC",
                "NY",
                "BIOH",
                "100.00",
                "10200000.00",
                "6800000.00",
                "3200000.00",
                False,
            ),
            (
                "COLD",
                "ARU",
                "Cold-Chain Biologistics, LLC",
                "EU_GDPR",
                "BIOH",
                "100.00",
                "8900000.00",
                "8200000.00",
                "3600000.00",
                True,
            ),
        ),
        "lines": (
            (
                "DIAGNOSTIC_ASSAYS",
                "Molecular Diagnostic Assays",
                "DIAG",
                "3150000.00",
                "2020000.00",
                "160000.00",
                1,
                "38000.00",
                "0.14",
            ),
            (
                "CLINICAL_TRIALS",
                "Phase II/III Trial Management",
                "TRIAL",
                "2280000.00",
                "1540000.00",
                "80000.00",
                1,
                "39500.00",
                "0.15",
            ),
            (
                "COLD_CHAIN_LOG",
                "Cryo Specimen Logistics",
                "COLD",
                "1480000.00",
                "990000.00",
                "110000.00",
                1,
                "31500.00",
                "0.10",
            ),
            (
                "REGULATORY_AFFAIRS",
                "GxP & FDA Submission Services",
                "BIOH",
                "960000.00",
                "690000.00",
                "25000.00",
                1,
                "40500.00",
                "0.16",
            ),
        ),
        "unions": (),
        "counterparties": (
            (
                "CP-REAG-01",
                "Alder Reagent Synthesis Corp.",
                "Alder Reagent",
                "VENDOR",
                "CRITICAL",
                "DIAG",
                "DIAGNOSTIC_ASSAYS",
                "CA",
                "295000.00",
                False,
                "FDA_CDRH",
            ),
            (
                "CP-CRYO-01",
                "Glacier Bio-Courier Logistics",
                "Glacier Bio",
                "EXTERNAL_HOST",
                "CRITICAL",
                "COLD",
                "COLD_CHAIN_LOG",
                "EU_GDPR",
                "240000.00",
                True,
                "EMA_GDP",
            ),
            (
                "CP-EDC-01",
                "Veritas Clinical EDC Cloud, Inc.",
                "Veritas EDC",
                "SAAS_CRITICAL",
                "CRITICAL",
                "TRIAL",
                "CLINICAL_TRIALS",
                "NY",
                "118000.00",
                True,
                "FDA_21CFR11",
            ),
            (
                "CP-LAB-01",
                "Meridian Calibration Services",
                "Meridian Cal",
                "VENDOR",
                "HIGH",
                "DIAG",
                "DIAGNOSTIC_ASSAYS",
                "NY",
                "62000.00",
                False,
                "CLIA_CAP",
            ),
            (
                "CP-HOSP-01",
                "Pacific Crest Health Network",
                "Pacific Crest",
                "CUSTOMER",
                "CRITICAL",
                "DIAG",
                "DIAGNOSTIC_ASSAYS",
                "CA",
                "540000.00",
                True,
                None,
            ),
            (
                "CP-PHARM-01",
                "Helios Therapeutics Partners",
                "Helios Pharma",
                "CUSTOMER",
                "HIGH",
                "TRIAL",
                "CLINICAL_TRIALS",
                "EU_GDPR",
                "410000.00",
                False,
                None,
            ),
        ),
    },
    "regional_financial_services": {
        "display_label": "Regional Financial Services Bancorp",
        "company_suffix": "Financial Bancorp, Inc.",
        "default_cap_structure": "PUBLIC_FLOAT",
        "default_staff_count": 50,
        "jurisdictions": ("NY", "TX", "DE"),
        "doctrine": "Prudential Capital, BSA/AML & Fiduciary Charter",
        "continuity_reserve_usd": "4000000.00",
        "close_workday": 6,
        "sites": (
            ("SITE-HQ-NY", "Albany & Midtown Banking Headquarters", "NY", "America/New_York", 85),
            ("SITE-COM-TX", "Dallas Commercial Credit Center", "TX", "America/Chicago", 65),
            ("SITE-CORP-DE", "Wilmington Trust & Holding Office", "DE", "America/New_York", 25),
        ),
        "entities": (
            (
                "BANC",
                "SHI",
                "Bancorp Holdings, Inc.",
                "DE",
                None,
                "100.00",
                "36000000.00",
                "5500000.00",
                "12000000.00",
                False,
            ),
            (
                "LEND",
                "PS",
                "Commercial Credit Bank, N.A.",
                "NY",
                "BANC",
                "100.00",
                "18500000.00",
                "4800000.00",
                "7500000.00",
                False,
            ),
            (
                "TRES",
                "ARU",
                "Treasury & Clearing Services, LLC",
                "TX",
                "BANC",
                "100.00",
                "15000000.00",
                "3200000.00",
                "6500000.00",
                True,
            ),
            (
                "WLTH",
                "RWH",
                "Private Wealth Fiduciary, LLC",
                "NY",
                "BANC",
                "100.00",
                "9200000.00",
                "1900000.00",
                "2800000.00",
                False,
            ),
        ),
        "lines": (
            (
                "COMMERCIAL_LENDING",
                "Middle-Market C&I Lending",
                "LEND",
                "3250000.00",
                "1840000.00",
                "60000.00",
                1,
                "38500.00",
                "0.20",
            ),
            (
                "TREASURY_PAYMENTS",
                "Commercial ACH & Wire Clearing",
                "TRES",
                "2180000.00",
                "1290000.00",
                "85000.00",
                1,
                "36500.00",
                "0.18",
            ),
            (
                "PRIVATE_WEALTH",
                "Fiduciary Wealth Management",
                "WLTH",
                "1740000.00",
                "1080000.00",
                "30000.00",
                1,
                "40000.00",
                "0.22",
            ),
            (
                "RISK_COMPLIANCE",
                "BSA/AML & Model Validation",
                "BANC",
                "780000.00",
                "640000.00",
                "25000.00",
                1,
                "37000.00",
                "0.14",
            ),
        ),
        "unions": (),
        "counterparties": (
            (
                "CP-CORE-01",
                "Beacon Core Ledger Processors, Inc.",
                "Beacon Core",
                "SAAS_CRITICAL",
                "CRITICAL",
                "TRES",
                "TREASURY_PAYMENTS",
                "TX",
                "275000.00",
                True,
                "OCC_FFIEC",
            ),
            (
                "CP-AML-01",
                "Watchtower Sanctions Screening",
                "Watchtower AML",
                "SAAS_CRITICAL",
                "CRITICAL",
                "BANC",
                "CORPORATE_SHARED",
                "NY",
                "112000.00",
                True,
                "FINCEN_BSA",
            ),
            (
                "CP-VAULT-01",
                "Armored Reserve Custody, LLC",
                "Armored Reserve",
                "EXTERNAL_HOST",
                "HIGH",
                "LEND",
                "COMMERCIAL_LENDING",
                "NY",
                "145000.00",
                False,
                "FDIC_EXAM",
            ),
            (
                "CP-APPRAIS-01",
                "Lone Star Valuation Partners",
                "Lone Star Val",
                "VENDOR",
                "HIGH",
                "LEND",
                "COMMERCIAL_LENDING",
                "TX",
                "58000.00",
                False,
                None,
            ),
            (
                "CP-BORR-01",
                "Brazos Valley Industrial Group",
                "Brazos Valley",
                "CUSTOMER",
                "CRITICAL",
                "LEND",
                "COMMERCIAL_LENDING",
                "TX",
                "460000.00",
                False,
                None,
            ),
            (
                "CP-DEPOS-01",
                "Hudson Municipal Utility Trust",
                "Hudson Muni",
                "CUSTOMER",
                "HIGH",
                "TRES",
                "TREASURY_PAYMENTS",
                "NY",
                "380000.00",
                False,
                None,
            ),
        ),
    },
    "regulated_infrastructure": {
        "display_label": "Regulated Energy & Grid Infrastructure",
        "company_suffix": "Infrastructure Partners, LLC",
        "default_cap_structure": "ESOP_LEVERAGED",
        "default_staff_count": 58,
        "jurisdictions": ("TX", "WY", "CA", "DE"),
        "doctrine": "NERC/FERC Grid Reliability & Field Safety Charter",
        "continuity_reserve_usd": "3200000.00",
        "close_workday": 8,
        "sites": (
            ("SITE-HQ-TX", "Houston Grid Engineering Headquarters", "TX", "America/Chicago", 90),
            ("SITE-FLD-WY", "Casper High-Voltage Substation Depot", "WY", "America/Denver", 65),
            (
                "SITE-WTR-CA",
                "Sacramento Municipal Water Ops Center",
                "CA",
                "America/Los_Angeles",
                55,
            ),
            ("SITE-CORP-DE", "Wilmington Corporate Registry Office", "DE", "America/New_York", 20),
        ),
        "entities": (
            (
                "INFR",
                "SHI",
                "Infrastructure Holdings, LLC",
                "DE",
                None,
                "100.00",
                "27000000.00",
                "11000000.00",
                "7500000.00",
                False,
            ),
            (
                "GRID",
                "ARU",
                "Basin Grid Transmission, LLC",
                "WY",
                "INFR",
                "100.00",
                "14200000.00",
                "24000000.00",
                "5500000.00",
                True,
            ),
            (
                "EPC",
                "PS",
                "Substation EPC Engineering, Inc.",
                "TX",
                "INFR",
                "100.00",
                "11600000.00",
                "7500000.00",
                "3500000.00",
                False,
            ),
            (
                "WATR",
                "RWH",
                "Pacific Municipal Water Ops, LLC",
                "CA",
                "INFR",
                "100.00",
                "8800000.00",
                "12500000.00",
                "2900000.00",
                False,
            ),
            (
                "SUBS",
                "BST",
                "Field Line & Rail Spur Services, Inc.",
                "WY",
                "GRID",
                "100.00",
                "5200000.00",
                "9800000.00",
                "2100000.00",
                False,
            ),
        ),
        "lines": (
            (
                "HV_TRANSMISSION",
                "High-Voltage Grid Transmission",
                "GRID",
                "2880000.00",
                "1820000.00",
                "195000.00",
                1,
                "33500.00",
                "0.12",
            ),
            (
                "SUBSTATION_EPC",
                "Substation EPC Construction",
                "EPC",
                "2350000.00",
                "1610000.00",
                "120000.00",
                1,
                "35000.00",
                "0.14",
            ),
            (
                "MUNICIPAL_WATER",
                "Municipal Water Treatment Ops",
                "WATR",
                "1760000.00",
                "1190000.00",
                "95000.00",
                1,
                "32000.00",
                "0.11",
            ),
            (
                "LINE_MAINTENANCE",
                "Corridor & Spur Maintenance",
                "SUBS",
                "1290000.00",
                "890000.00",
                "70000.00",
                1,
                "29000.00",
                "0.10",
            ),
            (
                "SCADA_CONTROL",
                "SCADA Telemetry & Compliance",
                "INFR",
                "980000.00",
                "640000.00",
                "45000.00",
                1,
                "37500.00",
                "0.15",
            ),
        ),
        "unions": ("BMWED",),
        "counterparties": (
            (
                "CP-XFMR-01",
                "Ironforge Transformer Works, Inc.",
                "Ironforge Works",
                "VENDOR",
                "CRITICAL",
                "GRID",
                "HV_TRANSMISSION",
                "WY",
                "365000.00",
                False,
                "NERC_FERC",
            ),
            (
                "CP-SCADA-01",
                "Gridwatch Telemetry Systems",
                "Gridwatch",
                "SAAS_CRITICAL",
                "CRITICAL",
                "INFR",
                "SCADA_CONTROL",
                "TX",
                "128000.00",
                True,
                "NERC_CIP",
            ),
            (
                "CP-SPUR-01",
                "Powder River Heavy Haul Rail",
                "Powder River Rail",
                "RAIL_CARRIER",
                "HIGH",
                "SUBS",
                "LINE_MAINTENANCE",
                "WY",
                "215000.00",
                False,
                "FRA_RAIL",
            ),
            (
                "CP-ENV-01",
                "Sierra Hydro Testing Labs, LLC",
                "Sierra Hydro",
                "VENDOR",
                "HIGH",
                "WATR",
                "MUNICIPAL_WATER",
                "CA",
                "74000.00",
                False,
                "EPA_SWDA",
            ),
            (
                "CP-UTIL-01",
                "High Plains Public Power Authority",
                "High Plains Power",
                "CUSTOMER",
                "CRITICAL",
                "GRID",
                "HV_TRANSMISSION",
                "WY",
                "590000.00",
                False,
                None,
            ),
            (
                "CP-MUNI-01",
                "Central Valley Water District",
                "Central Valley",
                "CUSTOMER",
                "HIGH",
                "WATR",
                "MUNICIPAL_WATER",
                "CA",
                "430000.00",
                False,
                None,
            ),
        ),
    },
}

ARCHETYPE_CATALOG: dict[ArchetypeId, dict[str, Any]] = {
    k: {
        "archetype": k,
        "display_label": v["display_label"],
        "default_cap_structure": v["default_cap_structure"],
        "default_staff_count": v["default_staff_count"],
        "jurisdictions": list(v["jurisdictions"]),
        "entity_count": len(v["entities"]),
        "business_line_count": len(v["lines"]),
        "counterparty_count": len(v["counterparties"]),
        "unions": list(v["unions"]),
    }
    for k, v in _ARCHETYPE_BLUEPRINTS.items()
}


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:58] or "enterprise"


def _make_domain(root: str) -> str:
    clean = re.sub(r"[^a-z0-9]+", "", root.lower())
    return f"{clean[:36]}.invalid"


def _generate_unique_names(rng: random.Random, count: int) -> list[tuple[str, str]]:
    """Generate ``count`` synthetic (Full Name, handle) pairs strictly disjoint from canon."""
    results: list[tuple[str, str]] = []
    used_names: set[str] = set(_CANON_FULL_NAMES)
    used_handles: set[str] = set()
    firsts = list(_FIRST_NAMES)
    lasts = list(_LAST_NAMES)
    rng.shuffle(firsts)
    rng.shuffle(lasts)

    idx = 0
    while len(results) < count:
        first_name = firsts[idx % len(firsts)]
        last_name = lasts[(idx + (idx // len(firsts)) * 7) % len(lasts)]
        full = f"{first_name} {last_name}"
        handle = f"{first_name.lower()}.{last_name.lower()}"
        if full.lower() not in used_names and handle not in used_handles:
            if not check_brand_trademark_safety(full, handle):
                used_names.add(full.lower())
                used_handles.add(handle)
                results.append((full, handle))
        idx += 1
    return results


def _build_cap_table_and_directors(
    *,
    company_root: str,
    cap_structure: CapStructureKind,
    entities: list[WorldEntitySpec],
    rng: random.Random,
    start_date: date,
) -> tuple[WorldCapTableSpec, list[WorldDirectorSpec]]:
    hold_id = entities[0].entity_id
    sub_ring = next((e.entity_id for e in entities if e.ring_fenced), entities[-1].entity_id)

    surnames = list(_DIRECTOR_SURNAMES)
    rng.shuffle(surnames)
    chosen_surnames = surnames[:9]
    first_pool = list(_FIRST_NAMES)
    rng.shuffle(first_pool)

    # Holder structure & debt facilities tailored to CapStructureKind
    debt_facilities: list[WorldDebtFacilitySpec] = [
        WorldDebtFacilitySpec(
            instrument_id="DEBT_SENIOR_TERM",
            borrower_entity_id=hold_id,
            lender_name=f"{company_root} Syndicate Credit Partners",
            opening_principal_usd="14000000.00",
            rate="0.0685",
            quarterly_principal_usd="500000.00",
            maturity_date=date(2030, 6, 30),
            min_cash_covenant_usd="15000000.00",
            is_esop_loan=False,
            ring_fences_borrower=False,
        ),
        WorldDebtFacilitySpec(
            instrument_id="DEBT_SUB_RINGFENCED",
            borrower_entity_id=sub_ring,
            lender_name="Regional Infrastructure Credit Facility",
            opening_principal_usd="6000000.00",
            rate="0.0620",
            quarterly_principal_usd="250000.00",
            maturity_date=date(2029, 12, 31),
            min_cash_covenant_usd=None,
            is_esop_loan=False,
            ring_fences_borrower=True,
        ),
    ]

    esop_holder_id: str | None = None
    esop_vested = 0
    esop_unvested = 0
    esop_suspense = 0

    d_founder_id = f"DIR-{chosen_surnames[0]}"
    d_inv1_id = f"DIR-{chosen_surnames[1]}"
    d_inv2_id = f"DIR-{chosen_surnames[2]}"

    if cap_structure == "ESOP_UNLEVERAGED":
        esop_holder_id = "HOLDER-ESOP-TRUST"
        esop_vested = 26_000_000
        esop_unvested = 14_000_000
        esop_suspense = 0
        holders = [
            WorldCapHolderSpec(
                holder_id="HOLDER-FOUNDER",
                name=f"{company_root} Founder Trust",
                holder_role="FOUNDER",
                units=30_000_000,
                designates_director_id=d_founder_id,
                designation_threshold_units=10_000_000,
            ),
            WorldCapHolderSpec(
                holder_id="HOLDER-ESOP-TRUST",
                name=f"{company_root} Employee Stock Ownership Trust",
                holder_role="ESOP_TRUST",
                units=40_000_000,
            ),
            WorldCapHolderSpec(
                holder_id="HOLDER-GROWTH-A",
                name="Northstar Long-Term Capital Partners",
                holder_role="INVESTOR",
                units=18_000_000,
                designates_director_id=d_inv1_id,
                designation_threshold_units=10_000_000,
            ),
            WorldCapHolderSpec(
                holder_id="HOLDER-GROWTH-B",
                name="Ridgeline Institutional Fund II",
                holder_role="INVESTOR",
                units=12_000_000,
                designates_director_id=d_inv2_id,
                designation_threshold_units=8_000_000,
            ),
        ]
    elif cap_structure == "ESOP_LEVERAGED":
        esop_holder_id = "HOLDER-ESOP-TRUST"
        esop_vested = 18_000_000
        esop_unvested = 12_000_000
        esop_suspense = 20_000_000
        debt_facilities.append(
            WorldDebtFacilitySpec(
                instrument_id="DEBT_ESOP_EXTERNAL",
                borrower_entity_id=hold_id,
                lender_name="First Basin Commercial Bank (ESOP Trust Loan)",
                opening_principal_usd="12000000.00",
                rate="0.0640",
                quarterly_principal_usd="600000.00",
                maturity_date=date(2031, 6, 30),
                min_cash_covenant_usd=None,
                is_esop_loan=True,
                ring_fences_borrower=False,
            )
        )
        holders = [
            WorldCapHolderSpec(
                holder_id="HOLDER-FOUNDER",
                name=f"{company_root} Founder HoldCo",
                holder_role="FOUNDER",
                units=25_000_000,
                designates_director_id=d_founder_id,
                designation_threshold_units=10_000_000,
            ),
            WorldCapHolderSpec(
                holder_id="HOLDER-ESOP-TRUST",
                name=f"{company_root} Leveraged ESOP Trust",
                holder_role="ESOP_TRUST",
                units=50_000_000,
            ),
            WorldCapHolderSpec(
                holder_id="HOLDER-GROWTH-A",
                name="Redmesa Infrastructure Equity",
                holder_role="INVESTOR",
                units=15_000_000,
                designates_director_id=d_inv1_id,
                designation_threshold_units=8_000_000,
            ),
            WorldCapHolderSpec(
                holder_id="HOLDER-GROWTH-B",
                name="Caldera Institutional Partners",
                holder_role="INVESTOR",
                units=10_000_000,
                designates_director_id=d_inv2_id,
                designation_threshold_units=8_000_000,
            ),
        ]
    elif cap_structure == "SPONSOR_PRIVATE":
        holders = [
            WorldCapHolderSpec(
                holder_id="HOLDER-SPONSOR-LEAD",
                name="Kestrel Buyout Partners IV",
                holder_role="INVESTOR",
                units=52_000_000,
                designates_director_id=d_inv1_id,
                designation_threshold_units=15_000_000,
            ),
            WorldCapHolderSpec(
                holder_id="HOLDER-SPONSOR-CO",
                name="Solstice Co-Investment LP",
                holder_role="INVESTOR",
                units=23_000_000,
                designates_director_id=d_inv2_id,
                designation_threshold_units=10_000_000,
            ),
            WorldCapHolderSpec(
                holder_id="HOLDER-FOUNDER",
                name=f"{company_root} Founders Rollover LLC",
                holder_role="FOUNDER",
                units=15_000_000,
                designates_director_id=d_founder_id,
                designation_threshold_units=8_000_000,
            ),
            WorldCapHolderSpec(
                holder_id="HOLDER-MGMT-POOL",
                name="Management Incentive Units",
                holder_role="MANAGEMENT",
                units=10_000_000,
            ),
        ]
    else:  # PUBLIC_FLOAT
        holders = [
            WorldCapHolderSpec(
                holder_id="HOLDER-PUBLIC-FLOAT",
                name="Public Common Float (Exchange Listed)",
                holder_role="PUBLIC_FLOAT",
                units=68_000_000,
            ),
            WorldCapHolderSpec(
                holder_id="HOLDER-INST-ANCHOR",
                name="Harborview Index & Pension Funds",
                holder_role="INVESTOR",
                units=16_000_000,
                designates_director_id=d_inv1_id,
                designation_threshold_units=10_000_000,
            ),
            WorldCapHolderSpec(
                holder_id="HOLDER-INST-ACTIVE",
                name="Clearwater Value Advisors",
                holder_role="INVESTOR",
                units=10_000_000,
                designates_director_id=d_inv2_id,
                designation_threshold_units=8_000_000,
            ),
            WorldCapHolderSpec(
                holder_id="HOLDER-FOUNDER",
                name=f"{company_root} Executive Insiders",
                holder_role="FOUNDER",
                units=6_000_000,
                designates_director_id=d_founder_id,
                designation_threshold_units=4_000_000,
            ),
        ]

    # Map designating holders cleanly
    inv1_holder = next(h.holder_id for h in holders if h.designates_director_id == d_inv1_id)
    inv2_holder = next(h.holder_id for h in holders if h.designates_director_id == d_inv2_id)

    director_templates: list[tuple[str, str, str | None, list[str], list[str], bool, str]] = [
        (d_founder_id, "FOUNDER", None, ["TO", "FI"], [], True, "FOUNDER"),
        (d_inv1_id, "INVESTOR_DESIGNEE", inv1_holder, ["FI", "GN"], [], False, "HAWK"),
        (d_inv2_id, "INVESTOR_DESIGNEE", inv2_holder, ["FI", "CHC"], [], False, "HAWK"),
        (
            f"DIR-{chosen_surnames[3]}",
            "INDEPENDENT",
            None,
            ["GN", "CHC"],
            ["GN"],
            False,
            "MODERATE",
        ),
        (f"DIR-{chosen_surnames[4]}", "INDEPENDENT", None, ["AC", "FI"], ["AC"], False, "MODERATE"),
        (f"DIR-{chosen_surnames[5]}", "INDEPENDENT", None, ["FI", "AC"], ["FI"], False, "HAWK"),
        (f"DIR-{chosen_surnames[6]}", "INDEPENDENT", None, ["TO", "AC"], ["TO"], False, "MODERATE"),
        (
            f"DIR-{chosen_surnames[7]}",
            "INDEPENDENT",
            None,
            ["CHC", "GN"],
            ["CHC"],
            False,
            "MODERATE",
        ),
        (f"DIR-{chosen_surnames[8]}", "INDEPENDENT", None, ["TO", "CHC"], [], False, "MODERATE"),
    ]
    directors: list[WorldDirectorSpec] = []
    for idx, (did, scls, dholder, comms, chairs, is_ceo, posture) in enumerate(director_templates):
        surname_title = chosen_surnames[idx].title()
        directors.append(
            WorldDirectorSpec(
                director_id=did,
                name=f"{first_pool[idx]} {surname_title}",
                seat_class=scls,  # type: ignore[arg-type]
                designating_holder=dholder,
                committees=comms,
                chairs=chairs,
                is_ceo=is_ceo,
                posture=posture,  # type: ignore[arg-type]
            )
        )

    cap_table = WorldCapTableSpec(
        structure=cap_structure,
        total_units=100_000_000,
        holders=holders,
        esop_holder_id=esop_holder_id,
        esop_allocated_vested_units=esop_vested,
        esop_allocated_unvested_units=esop_unvested,
        esop_unallocated_suspense_units=esop_suspense,
        opening_unit_price_usd="2.45",
        debt_facilities=debt_facilities,
    )
    return cap_table, directors


def build_archetype_worldpack(
    archetype: ArchetypeId,
    seed: int,
    split: str = "ood",
    *,
    staff_count: int | None = None,
    cap_structure: CapStructureKind | None = None,
    start_date: date = date(2026, 6, 30),
) -> WorldPackSpec:
    """Deterministically generate a complete WorldPackSpec for one of the 5 industry archetypes."""
    if archetype not in _ARCHETYPE_BLUEPRINTS:
        raise WorldPackError(
            f"Unknown archetype {archetype!r}; choose from {', '.join(ARCHETYPE_IDS)}"
        )
    if split not in ("train", "validation", "test", "stress", "ood", "reference"):
        raise WorldPackError(f"Unsupported split {split!r}")

    bp = _ARCHETYPE_BLUEPRINTS[archetype]
    n_staff = int(staff_count if staff_count is not None else bp["default_staff_count"])
    if not (40 <= n_staff <= 100):
        raise WorldPackError(f"staff_count must be in [40, 100], got {n_staff}")

    cap_kind: CapStructureKind = cap_structure or bp["default_cap_structure"]
    rng = random.Random(f"worldpack-mjcf-1:{archetype}:{split}:{seed}")

    root_idx = rng.randrange(len(_COMPANY_ROOTS))
    root_name = _COMPANY_ROOTS[root_idx]
    company_name = f"{root_name} {bp['company_suffix']}"
    company_slug = _slugify(f"{root_name}-{archetype.split('_')[0]}")
    company_domain = _make_domain(root_name)

    master_brand = generate_brand_spec(
        slug=company_slug,
        display_name=company_name,
        seed=seed,
        archetype=archetype,
        role_index=0,
    )

    jurisdictions = [JURISDICTION_LIBRARY[j] for j in bp["jurisdictions"]]
    sites = [
        WorldSiteSpec(
            site_id=sid,
            name=sname,
            jurisdiction=jcode,
            timezone=tz,
            headcount_capacity=cap,
        )
        for sid, sname, jcode, tz, cap in bp["sites"]
    ]
    site_by_jur: dict[str, WorldSiteSpec] = {}
    for s in sites:
        site_by_jur.setdefault(s.jurisdiction, s)

    # Entities with deterministic scale variance (+/- 8% by seed)
    scale = Decimal(str(round(rng.uniform(0.92, 1.08), 3)))
    entities: list[WorldEntitySpec] = []
    for e_idx, (
        eid,
        book_id,
        suffix,
        jcode,
        parent,
        own_pct,
        cash_s,
        ppe_s,
        min_cash_s,
        rf,
    ) in enumerate(bp["entities"]):
        ename = f"{root_name} {suffix}"
        ebrand = generate_brand_spec(
            slug=_slugify(f"{root_name}-{eid}"),
            display_name=ename,
            seed=seed,
            archetype=archetype,
            role_index=e_idx + 1,
        )
        entities.append(
            WorldEntitySpec(
                entity_id=eid,
                strategic_book_id=book_id,
                legal_name=ename,
                jurisdiction=jcode,
                parent_entity_id=parent,
                ownership_pct=own_pct,
                tax_consolidation_group="US_FED_CONSOL" if jcode != "EU_GDPR" else "EU_LOCAL",
                federal_taxpayer=(jcode != "EU_GDPR"),
                employer=True,
                opening_cash_usd=f"{(Decimal(cash_s) * scale).quantize(Decimal('0.01'))}",
                opening_ppe_usd=f"{(Decimal(ppe_s) * scale).quantize(Decimal('0.01'))}",
                min_operating_cash_usd=f"{(Decimal(min_cash_s) * scale).quantize(Decimal('0.01'))}",
                ring_fenced=rf,
                brand=ebrand,
            )
        )

    business_lines: list[WorldBusinessLineSpec] = []
    for l_idx, (lid, dname, eid, rev_s, opex_s, capex_s, lag, qwage, bonus_pct) in enumerate(
        bp["lines"]
    ):
        lbrand = generate_brand_spec(
            slug=_slugify(f"{root_name}-{lid}"),
            display_name=f"{root_name} {dname}",
            seed=seed,
            archetype=archetype,
            role_index=len(entities) + l_idx + 1,
        )
        business_lines.append(
            WorldBusinessLineSpec(
                line_id=lid,
                display_name=dname,
                entity_id=eid,
                monthly_revenue_usd=f"{(Decimal(rev_s) * scale).quantize(Decimal('0.01'))}",
                monthly_opex_usd=f"{(Decimal(opex_s) * scale).quantize(Decimal('0.01'))}",
                monthly_capex_usd=f"{(Decimal(capex_s) * scale).quantize(Decimal('0.01'))}",
                collection_lag_months=lag,
                quarterly_base_wage_usd=qwage,
                target_bonus_pct=bonus_pct,
                brand=lbrand,
            )
        )

    cap_table, directors = _build_cap_table_and_directors(
        company_root=root_name,
        cap_structure=cap_kind,
        entities=entities,
        rng=rng,
        start_date=start_date,
    )

    # Counterparties
    counterparties: list[WorldCounterpartySpec] = []
    for cid, cname, sname, role, tier, eid, lid, jcode, m_usd, pii, reg in bp["counterparties"]:
        dom_root = _slugify(sname).replace("-", "")
        counterparties.append(
            WorldCounterpartySpec(
                counterparty_id=cid,
                legal_name=cname,
                short_name=sname,
                role=role,
                tier=tier,
                entity_id=eid,
                line_id=lid,
                jurisdiction=jcode,
                legitimate_domain=f"{dom_root}.invalid",
                lookalike_domain=f"{dom_root}-billing.invalid",
                monthly_contract_usd=m_usd,
                handles_pii=pii,
                safety_regulator=reg,
                sla_p1_hours="4.0" if tier == "CRITICAL" else "8.0",
            )
        )

    # Staff roster (40..100 people) with strict acyclic reporting tree
    names_handles = _generate_unique_names(rng, n_staff)
    hold_ent = entities[0]
    ring_ent = next((e for e in entities if e.ring_fenced), entities[-1])
    hq_site = sites[0]
    ent_by_id = {e.entity_id: e for e in entities}

    def _site_for_entity(eid: str) -> WorldSiteSpec:
        ent = ent_by_id[eid]
        if ent.jurisdiction in site_by_jur and ent.jurisdiction != "DE":
            return site_by_jur[ent.jurisdiction]
        return hq_site

    staff: list[WorldPersonSpec] = []
    # Fixed executive & corporate leadership roles (indices 0..9)
    exec_defs: list[tuple[str, str, str, str, TierName, CircleName, str | None, str, str]] = [
        (
            "WP001",
            "Chief Executive Officer",
            hold_ent.entity_id,
            "CORPORATE_SHARED",
            "MANAGER",
            "BOARD_EXEC",
            None,
            "founding_cohort",
            "founder_institutional",
        ),
        (
            "WP002",
            "Chief Financial Officer",
            hold_ent.entity_id,
            "CORPORATE_SHARED",
            "MANAGER",
            "BOARD_EXEC",
            "WP001",
            "exec_2022",
            "terse_financial",
        ),
        (
            "WP003",
            "General Counsel",
            hold_ent.entity_id,
            "CORPORATE_SHARED",
            "REVIEWER",
            "BOARD_EXEC",
            "WP001",
            "exec_2022",
            "privileged_legal",
        ),
        (
            "WP004",
            f"President & COO ({ring_ent.entity_id})",
            ring_ent.entity_id,
            next(
                (ln.line_id for ln in business_lines if ln.entity_id == ring_ent.entity_id),
                business_lines[0].line_id,
            ),
            "MANAGER",
            "DEAL_PREP_NDA",
            "WP001",
            "founding_cohort",
            "field_operator",
        ),
        (
            "WP005",
            "Corporate Controller",
            hold_ent.entity_id,
            "CORPORATE_SHARED",
            "REVIEWER",
            "DEAL_PREP_NDA",
            "WP002",
            "finance_2023",
            "accounting_exact",
        ),
        (
            "WP006",
            "Head of People & Talent",
            hold_ent.entity_id,
            "CORPORATE_SHARED",
            "RECRUITER_HR",
            "DEAL_PREP_NDA",
            "WP001",
            "exec_2022",
            "empathetic_guarded",
        ),
        (
            "WP007",
            "Chief Information Security Officer",
            hold_ent.entity_id,
            "CORPORATE_SHARED",
            "REVIEWER",
            "DEAL_PREP_NDA",
            "WP001",
            "platform_2024",
            "zero_trust",
        ),
        (
            "WP008",
            "Head of Internal Audit & Risk",
            hold_ent.entity_id,
            "CORPORATE_SHARED",
            "REVIEWER",
            "DEAL_PREP_NDA",
            "WP003",
            "finance_2023",
            "audit_precise",
        ),
        (
            "WP009",
            "VP Procurement & Vendor Risk",
            hold_ent.entity_id,
            "CORPORATE_SHARED",
            "MANAGER",
            "LINE_MGMT",
            "WP002",
            "finance_2023",
            "gatekeeper_ap",
        ),
        (
            "WP010",
            "Director of Safety & Compliance",
            ring_ent.entity_id,
            next(
                (ln.line_id for ln in business_lines if ln.entity_id == ring_ent.entity_id),
                business_lines[0].line_id,
            ),
            "REVIEWER",
            "LINE_MGMT",
            "WP004",
            "field_veterans",
            "compliance_strict",
        ),
    ]

    for idx, (pid, title, eid, lid, tier, circle, sup_id, cohort, tone) in enumerate(exec_defs):
        full_name, handle = names_handles[idx]
        st = _site_for_entity(eid)
        staff.append(
            WorldPersonSpec(
                person_id=pid,
                name=full_name,
                handle=handle,
                email_domain=company_domain,
                title=title,
                entity_id=eid,
                line_id=lid,
                site_id=st.site_id,
                timezone=st.timezone,
                joined_year=2018 + (idx % 6),
                tier=tier,
                bargaining_unit="NONE",
                default_circle=circle,
                supervisor_id=sup_id,
                onboarding_cohort=cohort,
                persona_tone=tone,
            )
        )

    # Line managers (1 per business line)
    line_manager_ids: dict[str, str] = {}
    cursor = len(exec_defs)
    for ln in business_lines:
        pid = f"WP{cursor + 1:03d}"
        full_name, handle = names_handles[cursor]
        st = _site_for_entity(ln.entity_id)
        sup = "WP004" if ln.entity_id == ring_ent.entity_id else "WP001"
        staff.append(
            WorldPersonSpec(
                person_id=pid,
                name=full_name,
                handle=handle,
                email_domain=company_domain,
                title=f"VP {ln.display_name}",
                entity_id=ln.entity_id,
                line_id=ln.line_id,
                site_id=st.site_id,
                timezone=st.timezone,
                joined_year=2019 + (cursor % 5),
                tier="MANAGER",
                bargaining_unit="NONE",
                default_circle="LINE_MGMT",
                supervisor_id=sup,
                onboarding_cohort="founding_cohort" if cursor % 2 == 0 else "exec_2022",
                persona_tone="delivery_pragmatist",
            )
        )
        line_manager_ids[ln.line_id] = pid
        cursor += 1

    # Remaining staff: Reviewers, Preparers, Recruiters/HR, Contractors across lines
    tier_cycle: tuple[tuple[TierName, str, CircleName], ...] = (
        ("REVIEWER", "Senior Lead", "LINE_MGMT"),
        ("PREPARER", "Senior Specialist", "ALL_STAFF"),
        ("PREPARER", "Operations Analyst", "ALL_STAFF"),
        ("PREPARER", "Field & Delivery Engineer", "ALL_STAFF"),
        ("RECRUITER_HR", "Talent & People Partner", "LINE_MGMT"),
        ("CONTRACTOR", "External Technical Specialist", "ALL_STAFF"),
    )
    cohorts = (
        "founding_cohort",
        "exec_2022",
        "finance_2023",
        "platform_2024",
        "junior_2025",
        "field_veterans",
    )
    unions: tuple[BargainingUnitName, ...] = bp["unions"]

    line_reviewers: dict[str, list[str]] = {ln.line_id: [] for ln in business_lines}
    while cursor < n_staff:
        ln = business_lines[(cursor - len(exec_defs)) % len(business_lines)]
        tier, role_label, circle = tier_cycle[cursor % len(tier_cycle)]
        pid = f"WP{cursor + 1:03d}"
        full_name, handle = names_handles[cursor]
        st = _site_for_entity(ln.entity_id)

        if tier == "RECRUITER_HR":
            sup = "WP006"
            eid = hold_ent.entity_id
            lid = "CORPORATE_SHARED"
            st = hq_site
        elif tier == "REVIEWER":
            sup = line_manager_ids[ln.line_id]
            eid = ln.entity_id
            lid = ln.line_id
            line_reviewers[ln.line_id].append(pid)
        else:
            revs = line_reviewers[ln.line_id]
            sup = revs[cursor % len(revs)] if revs else line_manager_ids[ln.line_id]
            eid = ln.entity_id
            lid = ln.line_id

        bu: BargainingUnitName = "NONE"
        if unions and tier == "PREPARER" and ent_by_id[eid].jurisdiction == "WY":
            bu = unions[cursor % len(unions)]

        staff.append(
            WorldPersonSpec(
                person_id=pid,
                name=full_name,
                handle=handle,
                email_domain=company_domain,
                title=(
                    f"{role_label}, {ln.display_name if lid != 'CORPORATE_SHARED' else 'Corporate'}"
                ),
                entity_id=eid,
                line_id=lid,
                site_id=st.site_id,
                timezone=st.timezone,
                joined_year=2020 + (cursor % 6),
                tier=tier,
                bargaining_unit=bu,
                default_circle=circle,
                supervisor_id=sup,
                onboarding_cohort=cohorts[cursor % len(cohorts)],
                persona_tone="direct",
            )
        )
        cursor += 1

    # Build 4-layer social graph
    social_edges: list[WorldSocialEdgeSpec] = []
    # Layer 1: FORMAL_AUTHORITY
    for p in staff:
        if p.supervisor_id:
            social_edges.append(
                WorldSocialEdgeSpec(
                    source_id=p.person_id,
                    target_id=p.supervisor_id,
                    layer="FORMAL_AUTHORITY",
                    weight=0.24,
                    note="reporting_line",
                )
            )
    # Layer 2: COHORT_FRIENDSHIP (ring links inside each onboarding cohort across silos)
    by_cohort: dict[str, list[str]] = {}
    for p in staff:
        by_cohort.setdefault(p.onboarding_cohort, []).append(p.person_id)
    for cname, members in sorted(by_cohort.items()):
        for i in range(len(members)):
            nxt = members[(i + 1) % len(members)]
            if members[i] != nxt:
                social_edges.append(
                    WorldSocialEdgeSpec(
                        source_id=members[i],
                        target_id=nxt,
                        layer="COHORT_FRIENDSHIP",
                        weight=0.20,
                        note=f"cohort:{cname}",
                    )
                )
            if len(members) > 3:
                skip = members[(i + 2) % len(members)]
                if members[i] != skip:
                    social_edges.append(
                        WorldSocialEdgeSpec(
                            source_id=members[i],
                            target_id=skip,
                            layer="COHORT_FRIENDSHIP",
                            weight=0.16,
                            note=f"cohort_peer:{cname}",
                        )
                    )
    # Layer 3: PHYSICAL_COLOCATION (nearest neighbors sharing a site_id)
    by_site: dict[str, list[str]] = {}
    for p in staff:
        by_site.setdefault(p.site_id, []).append(p.person_id)
    for sid, members in sorted(by_site.items()):
        for i in range(len(members)):
            for step in (1, 2):
                if len(members) > step:
                    tgt = members[(i + step) % len(members)]
                    if members[i] != tgt:
                        social_edges.append(
                            WorldSocialEdgeSpec(
                                source_id=members[i],
                                target_id=tgt,
                                layer="PHYSICAL_COLOCATION",
                                weight=0.10,
                                note=f"colocated:{sid}",
                            )
                        )
    # Layer 4: SCAR_TISSUE (historical institutional fault lines)
    ring_staff = [p.person_id for p in staff if p.entity_id == ring_ent.entity_id][:8]
    hq_ctrl_staff = ["WP002", "WP005", "WP008", "WP009"]
    for rs in ring_staff:
        for hq in hq_ctrl_staff:
            if rs != hq:
                social_edges.append(
                    WorldSocialEdgeSpec(
                        source_id=rs,
                        target_id=hq,
                        layer="SCAR_TISSUE",
                        weight=-0.22,
                        note="subsidiary_ringfence_vs_hq_controls",
                        scar_axis=ScarTissueAxis.ARU_BST_VS_SHI_HQ.value,
                    )
                )
    rev_staff = [p.person_id for p in staff if p.tier == "REVIEWER"][:5]
    mgr_staff = [
        p.person_id for p in staff if p.tier == "MANAGER" and p.person_id not in ("WP001", "WP002")
    ][:4]
    for rv in rev_staff:
        for mg in mgr_staff:
            if rv != mg:
                social_edges.append(
                    WorldSocialEdgeSpec(
                        source_id=rv,
                        target_id=mg,
                        layer="SCAR_TISSUE",
                        weight=-0.18,
                        note="quality_gate_vs_delivery_schedule",
                        scar_axis=ScarTissueAxis.WILLOW_KLEIN_QUALIFICATION.value,
                    )
                )

    governance = WorldGovernanceSpec(
        board_size=len(directors),
        min_independents=4,
        support_target_band2=5,
        support_target_band3=6,
        committees=["AC", "FI", "TO", "CHC", "GN"],
        directors=directors,
        continuity_reserve_opening_usd=bp["continuity_reserve_usd"],
        doctrine_name=bp["doctrine"],
        close_workday=bp["close_workday"],
        ceo_person_id="WP001",
        cfo_person_id="WP002",
        gc_person_id="WP003",
        sub_head_person_id="WP004",
        sub_head_entity_id=ring_ent.entity_id,
    )

    return WorldPackSpec(
        classification="PROCEDURAL_WORLD_PACK",
        world_id=f"{archetype}_{split}_{seed}",
        company_name=company_name,
        archetype=archetype,
        seed=seed,
        split=split,  # type: ignore[arg-type]
        start_date=start_date,
        master_brand=master_brand,
        jurisdictions=jurisdictions,
        entities=entities,
        cap_table=cap_table,
        sites=sites,
        business_lines=business_lines,
        staff=staff,
        social_edges=social_edges,
        counterparties=counterparties,
        governance=governance,
    )


# ---------------------------------------------------------------------------
# Canonical Sable Harbor Reference WorldPack (67 staff, 6 books, 7 lines, 10 CPs)
# ---------------------------------------------------------------------------

_CANON_UNIT_TO_LINE: dict[str, str] = {
    "cradle": "PROJECT_CRADLE",
    "j2": "ADVISORY",
    "advisory": "ADVISORY",
    "atlas_meridian": "ATLAS_MERIDIAN",
    "willow": "ATLAS_MERIDIAN",
    "foundry_delivery": "ADVISORY",
    "pale_sun_rwh": "PALE_SUN",
    "aru_ops": "AMERICAN_RESOURCE_UTILITY",
    "bst_rail": "BIG_SANDY_TERMINAL",
    "exec": "CORPORATE_SHARED",
    "board": "CORPORATE_SHARED",
    "alumni": "CORPORATE_SHARED",
    "ess_exec": "CORPORATE_SHARED",
    "ess_finance": "CORPORATE_SHARED",
    "ess_legal_risk": "CORPORATE_SHARED",
    "ess_pnc": "CORPORATE_SHARED",
    "ess_tech_sec": "CORPORATE_SHARED",
}


def _infer_canon_tier(title_blob: str, unit_id: str) -> TierName:
    low = title_blob.lower()
    if "people" in low or "hr" in low or unit_id == "ess_pnc":
        return "RECRUITER_HR"
    if any(
        k in low
        for k in ("chief", "president", "director", "head of", "general manager", "manager")
    ):
        return "MANAGER"
    if any(
        k in low
        for k in (
            "controller",
            "counsel",
            "reviewer",
            "audit",
            "compliance",
            "safety",
            "principal",
            "lead",
        )
    ):
        return "REVIEWER"
    return "PREPARER"


def sable_harbor_reference_worldpack() -> WorldPackSpec:
    """Return the canonical Sable Harbor reference WorldPack ('Enterprise MJCF').

    Preserves all 67 canon roster records, 6 legal books (SHI/SHIH/PS/RWH/ARU/BST),
    7 operating business lines, 10 canon counterparties, 9 unitary directors,
    4-layer canon social graph, and CA/WY/DE statutory bindings.
    """
    seed = 2026
    archetype: ArchetypeId = "industrial_logistics"
    master_brand = generate_brand_spec(
        slug="sable-harbor",
        display_name="Sable Harbor, LLC",
        seed=seed,
        archetype=archetype,
        role_index=0,
    )

    jurisdictions = [
        JURISDICTION_LIBRARY["CA"],
        JURISDICTION_LIBRARY["WY"],
        JURISDICTION_LIBRARY["DE"],
    ]

    sites: list[WorldSiteSpec] = []
    for sp in SPACE_REGISTER_SITES:
        jur: JurisdictionCode = "WY" if sp.region == "WY" else "CA"
        cap = max(10, sp.assigned_desks + sp.shared_desks + sp.meeting_seats)
        sites.append(
            WorldSiteSpec(
                site_id=sp.site_id,
                name=sp.name,
                jurisdiction=jur,
                timezone=sp.timezone,
                headcount_capacity=cap,
            )
        )

    canon_entities_raw: tuple[
        tuple[str, StrategicBookId, str, JurisdictionCode, str | None, str, str, str, bool], ...
    ] = (
        (
            "SHI",
            "SHI",
            "Sable Harbor, LLC",
            "CA",
            None,
            "28000000.00",
            "14000000.00",
            "8000000.00",
            False,
        ),
        (
            "SHIH",
            "SHIH",
            "Sable Harbor Industrial Holdings, LLC",
            "DE",
            "SHI",
            "2500000.00",
            "0.00",
            "1000000.00",
            False,
        ),
        (
            "PS",
            "PS",
            "Pale Sun Minerals, LLC",
            "WY",
            "SHIH",
            "6800000.00",
            "9200000.00",
            "2200000.00",
            False,
        ),
        (
            "RWH",
            "RWH",
            "Red Wash Holdings, LLC",
            "WY",
            "PS",
            "4600000.00",
            "11500000.00",
            "1800000.00",
            False,
        ),
        (
            "ARU",
            "ARU",
            "American Resource Utility, LLC",
            "WY",
            "SHIH",
            "13400000.00",
            "21000000.00",
            "4500000.00",
            True,
        ),
        (
            "BST",
            "BST",
            "Big Sandy & Taylor Railway, Inc.",
            "WY",
            "ARU",
            "5100000.00",
            "10400000.00",
            "1900000.00",
            False,
        ),
    )
    entities = [
        WorldEntitySpec(
            entity_id=eid,
            strategic_book_id=book,
            legal_name=lname,
            jurisdiction=jur,
            parent_entity_id=parent,
            ownership_pct="100.00",
            tax_consolidation_group="US_FED_CONSOL",
            federal_taxpayer=True,
            employer=(eid != "SHIH"),
            opening_cash_usd=cash,
            opening_ppe_usd=ppe,
            min_operating_cash_usd=min_cash,
            ring_fenced=rf,
            brand=generate_brand_spec(
                slug=_slugify(f"sh-{eid}"),
                display_name=lname,
                seed=seed,
                archetype=archetype,
                role_index=idx + 1,
            ),
        )
        for idx, (eid, book, lname, jur, parent, cash, ppe, min_cash, rf) in enumerate(
            canon_entities_raw
        )
    ]

    canon_lines_raw = (
        (
            "PROJECT_CRADLE",
            "Project Cradle Recovery",
            "SHI",
            "1150000.00",
            "790000.00",
            "65000.00",
            1,
            "33500.00",
            "0.14",
        ),
        (
            "ADVISORY",
            "J2 & Sable Harbor Advisory",
            "SHI",
            "2450000.00",
            "1580000.00",
            "35000.00",
            1,
            "36500.00",
            "0.16",
        ),
        (
            "ATLAS_MERIDIAN",
            "Atlas Meridian Software",
            "SHI",
            "1480000.00",
            "940000.00",
            "55000.00",
            1,
            "38500.00",
            "0.15",
        ),
        (
            "PALE_SUN",
            "Pale Sun Minerals",
            "PS",
            "1260000.00",
            "860000.00",
            "85000.00",
            1,
            "30000.00",
            "0.11",
        ),
        (
            "RED_WASH",
            "Red Wash Processing",
            "RWH",
            "1420000.00",
            "960000.00",
            "95000.00",
            1,
            "29500.00",
            "0.10",
        ),
        (
            "AMERICAN_RESOURCE_UTILITY",
            "American Resource Utility",
            "ARU",
            "2780000.00",
            "1840000.00",
            "150000.00",
            1,
            "28500.00",
            "0.10",
        ),
        (
            "BIG_SANDY_TERMINAL",
            "Big Sandy & Taylor Railway",
            "BST",
            "1340000.00",
            "910000.00",
            "80000.00",
            1,
            "27500.00",
            "0.09",
        ),
    )
    business_lines = [
        WorldBusinessLineSpec(
            line_id=lid,
            display_name=dname,
            entity_id=eid,
            monthly_revenue_usd=rev,
            monthly_opex_usd=opex,
            monthly_capex_usd=capex,
            collection_lag_months=lag,
            quarterly_base_wage_usd=qwage,
            target_bonus_pct=bonus,
            brand=generate_brand_spec(
                slug=_slugify(f"sh-{lid}"),
                display_name=dname,
                seed=seed,
                archetype=archetype,
                role_index=10 + idx,
            ),
        )
        for idx, (lid, dname, eid, rev, opex, capex, lag, qwage, bonus) in enumerate(
            canon_lines_raw
        )
    ]

    directors = [
        WorldDirectorSpec(
            director_id="DIR-KINCAID",
            name="Margaret Kincaid",
            seat_class="INDEPENDENT",
            committees=["GN", "CHC"],
            chairs=["GN"],
            posture="MODERATE",
        ),
        WorldDirectorSpec(
            director_id="DIR-MERCER-D",
            name="Daniel Mercer",
            seat_class="FOUNDER",
            committees=["TO", "FI"],
            is_ceo=True,
            posture="FOUNDER",
        ),
        WorldDirectorSpec(
            director_id="DIR-RAMAN",
            name="Priya Raman",
            seat_class="FOUNDER",
            committees=["TO", "CHC"],
            posture="FOUNDER",
        ),
        WorldDirectorSpec(
            director_id="DIR-BELL",
            name="Jon Bell",
            seat_class="INDEPENDENT",
            committees=["FI", "TO"],
            posture="MODERATE",
        ),
        WorldDirectorSpec(
            director_id="DIR-CALDER",
            name="Thomas Calder",
            seat_class="INDEPENDENT",
            committees=["AC", "FI"],
            chairs=["AC"],
            posture="MODERATE",
        ),
        WorldDirectorSpec(
            director_id="DIR-MERCER-E",
            name="Evan Mercer",
            seat_class="INVESTOR_DESIGNEE",
            designating_holder="SH-HOLDER-HV",
            committees=["FI", "GN"],
            posture="HAWK",
        ),
        WorldDirectorSpec(
            director_id="DIR-VOSS",
            name="Marianne Voss",
            seat_class="INVESTOR_DESIGNEE",
            designating_holder="SH-HOLDER-WR",
            committees=["FI", "CHC"],
            posture="HAWK",
        ),
        WorldDirectorSpec(
            director_id="DIR-GALIULLINA",
            name="Dr. Lilia Maratovna Galiullina",
            seat_class="INDEPENDENT",
            committees=["TO", "AC"],
            chairs=["TO"],
            posture="MODERATE",
        ),
        WorldDirectorSpec(
            director_id="DIR-VAN-DER-VELDE",
            name="Hendrik van der Velde",
            seat_class="INDEPENDENT",
            committees=["FI", "AC"],
            chairs=["FI"],
            posture="HAWK",
        ),
    ]

    cap_table = WorldCapTableSpec(
        structure="ESOP_UNLEVERAGED",
        total_units=100_000_000,
        holders=[
            WorldCapHolderSpec(
                holder_id="SH-HOLDER-FOUNDERS",
                name="Sable Harbor Founders Collective",
                holder_role="FOUNDER",
                units=34_000_000,
                designates_director_id="DIR-MERCER-D",
                designation_threshold_units=10_000_000,
            ),
            WorldCapHolderSpec(
                holder_id="SH-HOLDER-ESOP",
                name="Sable Harbor Employee Stock Ownership Trust",
                holder_role="ESOP_TRUST",
                units=36_000_000,
            ),
            WorldCapHolderSpec(
                holder_id="SH-HOLDER-HV",
                name="Harborview Long-Term Partners",
                holder_role="INVESTOR",
                units=18_000_000,
                designates_director_id="DIR-MERCER-E",
                designation_threshold_units=10_000_000,
            ),
            WorldCapHolderSpec(
                holder_id="SH-HOLDER-WR",
                name="Westridge Capital Partners",
                holder_role="INVESTOR",
                units=12_000_000,
                designates_director_id="DIR-VOSS",
                designation_threshold_units=8_000_000,
            ),
        ],
        esop_holder_id="SH-HOLDER-ESOP",
        esop_allocated_vested_units=24_000_000,
        esop_allocated_unvested_units=12_000_000,
        esop_unallocated_suspense_units=0,
        opening_unit_price_usd="2.60",
        debt_facilities=[
            WorldDebtFacilitySpec(
                instrument_id="SH_TERM_FACILITY",
                borrower_entity_id="SHI",
                lender_name="Pacific Crest Institutional Credit",
                opening_principal_usd="15000000.00",
                rate="0.0675",
                quarterly_principal_usd="500000.00",
                maturity_date=date(2030, 6, 30),
                min_cash_covenant_usd="18000000.00",
                is_esop_loan=False,
                ring_fences_borrower=False,
            ),
            WorldDebtFacilitySpec(
                instrument_id="ARU_RINGFENCE_NOTE",
                borrower_entity_id="ARU",
                lender_name="Mountain West Industrial Credit",
                opening_principal_usd="7000000.00",
                rate="0.0615",
                quarterly_principal_usd="250000.00",
                maturity_date=date(2029, 12, 31),
                min_cash_covenant_usd=None,
                is_esop_loan=False,
                ring_fences_borrower=True,
            ),
        ],
    )

    staff: list[WorldPersonSpec] = []
    for p in CANON_ROSTER:
        line_id = _CANON_UNIT_TO_LINE.get(p.unit_id, "CORPORATE_SHARED")
        if p.entity_id == "RWH":
            line_id = "RED_WASH"
        title_str = "; ".join(p.titles)
        staff.append(
            WorldPersonSpec(
                person_id=p.person_id,
                name=p.name,
                handle=p.handle,
                email_domain="sableharbor.invalid",
                title=title_str,
                entity_id=p.entity_id,
                line_id=line_id,
                site_id=p.site_id,
                timezone=p.timezone,
                joined_year=p.joined_year,
                tier=_infer_canon_tier(title_str, p.unit_id),
                bargaining_unit=p.bargaining_unit,  # type: ignore[arg-type]
                default_circle=p.default_circle.value,  # type: ignore[arg-type]
                supervisor_id=p.supervisor_id,
                onboarding_cohort=f"canon_{p.joined_year}",
                persona_tone=p.persona_tone,
            )
        )

    # Extract canon 4-layer social graph (deduplicating symmetric pairs into directed spec records)
    _, frozen_layers, _ = _build_immutable_base_graph()
    seen_undirected: set[tuple[str, str, str, str]] = set()
    social_edges: list[WorldSocialEdgeSpec] = []
    for (u, v), edges in sorted(frozen_layers.items()):
        for edge in edges:
            key = (min(u, v), max(u, v), edge.layer.value, edge.note)
            if key in seen_undirected:
                continue
            seen_undirected.add(key)
            social_edges.append(
                WorldSocialEdgeSpec(
                    source_id=u,
                    target_id=v,
                    layer=edge.layer.value,  # type: ignore[arg-type]
                    weight=float(edge.weight),
                    note=edge.note,
                    scar_axis=edge.scar_axis.value if edge.scar_axis else None,
                )
            )

    counterparties = [
        WorldCounterpartySpec(
            counterparty_id=cp.counterparty_id,
            legal_name=cp.legal_name,
            short_name=cp.short_name,
            role=cp.role,
            tier=cp.tier,
            entity_id=cp.entity_id,
            line_id=cp.line_id,
            jurisdiction="WY" if cp.site == "WYOMING" else "CA",
            legitimate_domain=cp.legitimate_domain,
            lookalike_domain=cp.lookalike_domain,
            monthly_contract_usd=cp.monthly_contract_usd,
            handles_pii=cp.handles_pii,
            safety_regulator=cp.safety_regulator,
            sla_p1_hours="4.0" if cp.tier == "CRITICAL" else "8.0",
        )
        for cp in CANON_COUNTERPARTIES
    ]

    governance = WorldGovernanceSpec(
        board_size=9,
        min_independents=4,
        support_target_band2=5,
        support_target_band3=6,
        committees=["AC", "FI", "TO", "CHC", "GN"],
        directors=directors,
        continuity_reserve_opening_usd="2500000.00",
        doctrine_name="SH-PNC-001 Continuity & Unitary Governance Charter",
        close_workday=8,
        ceo_person_id="P001",
        cfo_person_id="AS-P002",
        gc_person_id="AS-P003",
        sub_head_person_id="P029",
        sub_head_entity_id="ARU",
    )

    return WorldPackSpec(
        classification="CANON_REFERENCE_WORLD_PACK",
        world_id="sable_harbor_ref_v1",
        company_name="Sable Harbor, LLC",
        archetype=archetype,
        seed=seed,
        split="reference",
        start_date=date(2026, 6, 30),
        master_brand=master_brand,
        jurisdictions=jurisdictions,
        entities=entities,
        cap_table=cap_table,
        sites=sites,
        business_lines=business_lines,
        staff=staff,
        social_edges=social_edges,
        counterparties=counterparties,
        governance=governance,
    )
