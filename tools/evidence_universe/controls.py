"""166-control SH-CCF catalog loader, coordination enrichment, and record mapper."""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from tools.evidence_universe.models import CatalogControl, ControlMapping, SourceRecord

DEFAULT_CATALOG_PATH = Path("docs/controls/COMMON_CONTROL_CATALOG_v0.1.md")
DEFAULT_COORDINATION_PATH = Path("docs/structured/enterprise_control_coordination_2026-09-13.json")

_CONTROL_ROW_RE = re.compile(
    r"^\|\s*(SH-[A-Z]{3}-\d{3})\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|\s*(.*?)\s*\|$"
)

# Legacy / extension control ID normalization to canonical 166-catalog SH-* IDs (§8.1).
LEGACY_CONTROL_NORMALIZATION: dict[str, tuple[str, ...]] = {
    "SH-END-001": ("SH-SEC-005",),
    "SH-END-002": ("SH-SEC-005",),
    "SH-ITA-001": ("SH-CFG-001", "SH-AST-001"),
    "SH-ITA-002": ("SH-CFG-001", "SH-AST-001"),
    "SH-ITA-003": ("SH-CFG-001", "SH-AST-001"),
    "SH-ITA-004": ("SH-AST-004",),
    "SH-LIC-001": ("SH-CFG-001",),
    "SH-LIC-002": ("SH-PRC-002",),
    "SH-MDM-002": ("SH-SEC-005",),
    "SH-MDM-003": ("SH-CFG-002",),
    "SH-PHY-001": ("SH-IAM-002", "SH-SEC-001"),
    "SH-CW-001": ("SH-PPL-001",),
    "SH-CW-002": ("SH-PPL-003",),
    "SH-ENT-001": ("SH-GOV-003",),
    "SH-FOP-202": ("SH-FLD-001",),
    "SH-SIM-202": ("SH-FLD-001",),
    "SH-SITE-000": ("SH-SEC-001",),
    "SH-SITE-002": ("SH-SEC-001",),
}

# Domain -> SOC 1 / COSO & SOC 2 Trust Services Criteria overlays
# Grounded in docs/controls/CCF_EXTERNAL_FRAMEWORK_MAPPING_PLAN_v0.1.md
DOMAIN_FRAMEWORK_OVERLAYS: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {
    "GOV": (("COSO-CE", "SOC1-CC1.1"), ("CC1.1", "CC1.2", "CC1.3")),
    "ERM": (("COSO-RA", "SOC1-CC3.1"), ("CC3.1", "CC3.2", "CC3.3", "CC3.4")),
    "ETH": (("COSO-CE", "SOC1-CC1.1"), ("CC1.1", "CC1.4")),
    "POL": (("COSO-CA", "SOC1-CC2.1"), ("CC2.1", "CC2.2", "CC5.3")),
    "LEG": (("COSO-CE",), ("CC1.4", "CC2.3", "C1.1")),
    "PPL": (("COSO-CE", "SOC1-CC1.4"), ("CC1.4", "CC1.5")),
    "TRN": (("COSO-CE", "SOC1-CC1.4"), ("CC1.4", "CC2.2")),
    "IAM": (("COSO-CA", "SOC1-ITGC-AC"), ("CC6.1", "CC6.2", "CC6.3")),
    "SEC": (("COSO-CA", "SOC1-ITGC-SEC"), ("CC6.6", "CC6.7", "CC6.8", "CC7.1", "CC7.2")),
    "DAT": (("COSO-IC", "SOC1-ITGC-DATA"), ("C1.1", "C1.2", "P1.1", "P4.1")),
    "REC": (("COSO-IC", "SOC1-IPE"), ("CC2.1", "CC6.1", "C1.2")),
    "ENG": (("COSO-CA", "SOC1-ITGC-CM"), ("CC8.1",)),
    "CFG": (("COSO-CA", "SOC1-ITGC-CFG"), ("CC6.8", "CC7.1", "CC8.1")),
    "OPS": (("COSO-CA", "SOC1-ITGC-OPS"), ("A1.1", "A1.2", "CC7.1")),
    "INC": (("COSO-MON",), ("CC7.3", "CC7.4", "CC7.5")),
    "BCM": (("COSO-CA", "SOC1-ITGC-BR"), ("A1.2", "A1.3")),
    "TPR": (("COSO-RA", "SOC1-CUEC"), ("CC9.2",)),
    "PRD": (("COSO-RA",), ("CC3.2", "CC8.1", "CC9.1")),
    "FND": (("COSO-IC", "SOC1-IPE"), ("CC2.1", "PI1.1", "PI1.2")),
    "AIM": (("COSO-RA",), ("CC3.2", "PI1.3", "PI1.4")),
    "RND": ((), ("CC3.2", "CC8.1")),
    "FLD": (("COSO-CA", "SOC1-OPS"), ("A1.1", "CC9.1")),
    "ENV": (("COSO-CA", "SOC1-ARO"), ("CC9.1",)),
    "FIN": (("COSO-CA", "SOC1-FR-CLOSE"), ("CC2.1", "CC5.1")),
    "REV": (("COSO-CA", "SOC1-FR-REV"), ("PI1.3",)),
    "PRC": (("COSO-CA", "SOC1-FR-P2P"), ("CC5.1", "CC9.2")),
    "PAY": (("COSO-CA", "SOC1-FR-PAY"), ("CC1.4", "CC5.1")),
    "TRY": (("COSO-CA", "SOC1-FR-TRY"), ("CC5.1", "CC9.1")),
    "AST": (("COSO-CA", "SOC1-FR-AST"), ("CC5.1", "CC6.4")),
    "TAX": (("COSO-CA", "SOC1-FR-TAX"), ()),
    "MNA": (("COSO-CA", "SOC1-FR-IC"), ("CC9.1",)),
    "ARU": (("COSO-CA", "SOC1-FR-ARU"), ("A1.1", "PI1.3")),
    "PSN": (("COSO-CA", "SOC1-FR-PSN"), ("CC9.1", "PI1.3")),
    "CRD": (("COSO-CA", "SOC1-FR-CRD"), ("PI1.3",)),
    "ADV": (("COSO-CA", "SOC1-ADV"), ("CC2.3", "C1.1")),
    "ASS": (("COSO-MON", "SOC1-MON"), ("CC4.1", "CC4.2")),
}

# Exact system overrides before prefix-level mapping
EXACT_SYSTEM_CONTROLS: dict[str, tuple[str, ...]] = {
    "backup_job": ("SH-BCM-002",),
    "backup_object": ("SH-BCM-002",),
    "backup-runtime-history.backup_job": ("SH-BCM-002",),
    "backup-runtime-history.backup_object": ("SH-BCM-002",),
    "backup-runtime-history.credential_event": ("SH-IAM-006", "SH-BCM-002"),
    "backup-runtime-history.restore_job": ("SH-BCM-003",),
    "backup-runtime-history.restored_dataset": ("SH-BCM-003",),
    "backup-runtime-history.runtime_definition": ("SH-BCM-002", "SH-BCM-003"),
    "backup-runtime-history.source_dataset": ("SH-BCM-002",),
    "benefits-history.benefit_renewal": ("SH-PAY-002",),
    "benefits-history.contribution_remittance": ("SH-PAY-002",),
    "benefits-history.form_5500_filing": ("SH-PAY-002",),
    "benefits-history.nondiscrimination_test": ("SH-PAY-002",),
    "benefits-history.plan_audit": ("SH-PAY-002",),
    "benefits-history.plan_register": ("SH-PAY-002",),
    "benefits-history.premium_invoice": ("SH-PAY-002",),
    "benefits-history.recordkeeper_year_end_report": ("SH-PAY-002",),
    "business_inventory": ("SH-CFG-001",),
    "close-history.account_reconciliation": ("SH-FIN-002",),
    "close-history.accrual_schedule": ("SH-FIN-002",),
    "close-history.cutoff_population": ("SH-FIN-002",),
    "close-history.invoice_register": ("SH-FIN-002",),
    "close-history.legal_letter": ("SH-FIN-006",),
    "close-history.minutes_extract": ("SH-FIN-006",),
    "close-history.receiving_log": ("SH-FIN-002",),
    "close-history.shipment_log": ("SH-FIN-002",),
    "close-history.subsequent_event_checklist": ("SH-FIN-006",),
    "close-history.subsequent_event_document": ("SH-FIN-006",),
    "close-history.subsequent_event_evaluation": ("SH-FIN-006",),
    "close-history.subsequent_event_inquiry": ("SH-FIN-006",),
    "crm-history.activity_log": ("SH-REV-002",),
    "crm-history.contract_award": ("SH-REV-001",),
    "crm-history.contract_holdover_letter": ("SH-REV-001",),
    "crm-history.opportunity": ("SH-REV-002",),
    "crm-history.opportunity_stage_change": ("SH-REV-002",),
    "crm-history.quote": ("SH-REV-002",),
    "customer-history.ar_aging_report": ("SH-REV-005",),
    "customer-history.ar_confirmation": ("SH-REV-005",),
    "customer-history.ar_reconciliation": ("SH-REV-005",),
    "customer-history.bankruptcy_claim": ("SH-REV-005",),
    "customer-history.cash_receipt": ("SH-REV-005",),
    "customer-history.contract_billing_terms": ("SH-REV-001",),
    "customer-history.credit_limit_decision": ("SH-REV-005",),
    "customer-history.credit_memo": ("SH-REV-005",),
    "customer-history.customer_master": ("SH-REV-001",),
    "customer-history.customer_master_change": ("SH-REV-001",),
    "customer-history.customer_onboarding_request": ("SH-REV-001",),
    "customer-history.dunning_log": ("SH-REV-005",),
    "customer-history.invoice": ("SH-REV-003",),
    "customer-history.kyc_beneficial_ownership_review": ("SH-REV-001",),
    "customer-history.sales_tax_exemption_certificate": ("SH-REV-001",),
    "customer-history.write_off_request": ("SH-REV-005",),
    "collab-history.calendar_series": ("SH-REC-001", "SH-GOV-002"),
    "collab-history.coverage_register": ("SH-LEG-004", "SH-REC-001"),
    "collab-history.evidence_request": ("SH-ASS-006", "SH-LEG-004"),
    "collab-history.mailbox_register": ("SH-IAM-001", "SH-REC-001"),
    "collab-history.platform_audit_log": ("SH-SEC-002", "SH-REC-001"),
    "collab-history.produced_message": ("SH-LEG-004", "SH-REC-002"),
    "collab-history.production": ("SH-LEG-004", "SH-ASS-006"),
    "collab-history.tenant_configuration": ("SH-CFG-002", "SH-IAM-005"),
    "credential_event": ("SH-IAM-006",),
    "ehs-history.fra_monthly_report": ("SH-ARU-003", "SH-FLD-003"),
    "ehs-history.fra_reportability_determination": ("SH-ARU-003", "SH-FLD-003"),
    "environmental-history.aro_annual_reconciliation": ("SH-PSN-004", "SH-ENV-001"),
    "environmental-history.aro_estimate_memo": ("SH-PSN-004", "SH-FIN-004"),
    "environmental-history.closure_cost_estimate": ("SH-PSN-004", "SH-FIN-004"),
    "environmental-history.consultant_invoice": ("SH-PRC-003",),
    "environmental-history.consultant_work_order": ("SH-PRC-003",),
    "facilities-history.service_agreement": ("SH-LEG-002",),
    "facilities-history.service_receipt": ("SH-PRC-003",),
    "facilities-history.vendor_invoice": ("SH-PRC-003",),
    "facilities-history.vendor_work_order": ("SH-PRC-003",),
    "facilities-history.work_ticket": ("SH-FLD-003",),
    "facilities-history.workplace_move_request": ("SH-FLD-003",),
    "failure_ticket": ("SH-OPS-003", "SH-BCM-002"),
    "finance-history.close_calendar": ("SH-FIN-001",),
    "finance-history.close_task": ("SH-FIN-001",),
    "finance-history.cost_center_master": ("SH-FIN-001",),
    "finance-history.cross_ledger_review": ("SH-FIN-006",),
    "finance-history.gl_account_master": ("SH-FIN-001",),
    "finance-history.journal_entry": ("SH-FIN-003",),
    "finance-history.master_change_request": ("SH-FIN-001",),
    "finance-history.trial_balance": ("SH-FIN-002", "SH-FIN-006"),
    "hrcompliance-history.background_check": ("SH-PPL-002",),
    "hrcompliance-history.compensation_review_cycle": ("SH-PPL-004",),
    "hrcompliance-history.compensation_review_recommendation": ("SH-PPL-004",),
    "hrcompliance-history.credential_register": ("SH-TRN-003",),
    "hrcompliance-history.driver_qualification_review": ("SH-TRN-003",),
    "hrcompliance-history.leave_of_absence": ("SH-PPL-003",),
    "hrcompliance-history.license_expiration_monitor": ("SH-TRN-003",),
    "hrcompliance-history.new_hire_onboarding": ("SH-PPL-001",),
    "hrcompliance-history.policy_acknowledgment_campaign": ("SH-TRN-002",),
    "hrcompliance-history.prevailing_wage_certified_payroll": ("SH-PPL-004",),
    "hrcompliance-history.prevailing_wage_project": ("SH-PPL-004",),
    "hrcompliance-history.restrictive_covenant_repository": ("SH-LEG-002",),
    "hrcompliance-history.screening_invoice": ("SH-PPL-002",),
    "hrcompliance-history.separation_record": ("SH-PPL-003",),
    "hrcompliance-history.severance_agreement": ("SH-PPL-003",),
    "hrcompliance-history.training_certificate_register": ("SH-TRN-003",),
    "hrcompliance-history.workplace_accommodation": ("SH-PPL-003",),
    "identity-history.access_review": ("SH-IAM-007",),
    "identity-history.review_decisions": ("SH-IAM-007",),
    "identity-history.review_population": ("SH-IAM-007",),
    "identity-history.review_reconciliation": ("SH-IAM-007",),
    "license-history.prepaid_schedule": ("SH-FIN-002",),
    "license-history.prepaid_software_reconciliation": ("SH-FIN-002",),
    "license-history.saas_invoice": ("SH-PRC-003",),
    "license-history.vendor_payment": ("SH-PRC-003",),
    "logistics-history.rail_waybill": ("SH-ARU-002", "SH-REV-003"),
    "logistics-history.terminal_mass_balance": ("SH-PSN-002", "SH-AST-002"),
    "masterdata-history.bank_detail_change": ("SH-PRC-004",),
    "masterdata-history.carrier_master": ("SH-PRC-001", "SH-ARU-002"),
    "masterdata-history.tax_id_verification": ("SH-PRC-001", "SH-TAX-002"),
    "masterdata-history.vendor_master": ("SH-PRC-001",),
    "masterdata-history.vendor_master_review": ("SH-PRC-001",),
    "masterdata-history.vendor_onboarding_request": ("SH-PRC-001",),
    "operating_depth_definition": ("SH-POL-004",),
    "operating_depth_followthrough": ("SH-POL-004",),
    "operating_period_ledger": ("SH-REC-001", "SH-FIN-001"),
    "payroll-history.compensation_roster": ("SH-PAY-001",),
    "payroll-history.ct1_preparation": ("SH-PAY-002",),
    "payroll-history.pay_calendar": ("SH-PAY-001",),
    "payroll-history.payroll_funding": ("SH-PAY-003",),
    "payroll-history.payroll_gl_reconciliation": ("SH-PAY-002",),
    "payroll-history.payroll_register": ("SH-PAY-002",),
    "payroll-history.payroll_tax_filing": ("SH-PAY-002",),
    "payroll-history.provider_setup": ("SH-PAY-001",),
    "payroll-history.rate_change_batch": ("SH-PAY-001",),
    "payroll-history.register_journal_tieout": ("SH-PAY-002",),
    "payroll-history.retro_pay_adjustment": ("SH-PAY-001",),
    "payroll-history.tax_deposit": ("SH-PAY-003",),
    "payroll-history.timekeeping_exception_log": ("SH-PAY-002",),
    "payroll-history.timesheet_batch": ("SH-PAY-002",),
    "payroll-history.w2_reconciliation": ("SH-PAY-002",),
    "payroll-history.w2_submission": ("SH-PAY-002",),
    "payroll-history.year_end_verification": ("SH-PAY-002",),
    "period-history.operating_period_ledger": ("SH-REC-001", "SH-FIN-001"),
    "person-access-history.access_approvals": ("SH-IAM-002",),
    "person-access-history.access_requests": ("SH-IAM-002",),
    "person-access-history.account_api_token": ("SH-IAM-006",),
    "person-access-history.account_application": ("SH-IAM-001",),
    "person-access-history.account_application_session": ("SH-IAM-001",),
    "person-access-history.account_directory": ("SH-IAM-001",),
    "person-access-history.account_legacy_application": ("SH-IAM-001",),
    "person-access-history.account_local_account": ("SH-IAM-001",),
    "person-access-history.account_remote_access": ("SH-IAM-001",),
    "person-access-history.account_system_inventory": ("SH-IAM-001",),
    "person-access-history.affiliation_register": ("SH-IAM-001",),
    "person-access-history.company_authority": ("SH-IAM-002",),
    "person-access-history.contractor_relationship": ("SH-IAM-001",),
    "person-access-history.denominator_snapshot": ("SH-IAM-007",),
    "person-access-history.duty_authorizations": ("SH-IAM-002",),
    "person-access-history.duty_followup": ("SH-IAM-002",),
    "person-access-history.entitlement_catalogue": ("SH-IAM-007",),
    "person-access-history.monthly_reconciliation": ("SH-IAM-007",),
    "person-access-history.nonhuman_inventory": ("SH-IAM-006",),
    "person-access-history.periodic_review_decisions": ("SH-IAM-007",),
    "person-access-history.periodic_review_population": ("SH-IAM-007",),
    "person-access-history.permission_activity": ("SH-IAM-005",),
    "person-access-history.relationship_events": ("SH-IAM-001",),
    "person-access-history.review_followup": ("SH-IAM-007",),
    "person-access-history.service_delegation": ("SH-IAM-002",),
    "person-access-history.workspace_object": ("SH-IAM-002",),
    "policy_definition": ("SH-POL-001",),
    "policy_document": ("SH-POL-001",),
    "policy_operation": ("SH-POL-004",),
    "procurement-history.office_supply_goods_receipt": ("SH-PRC-003",),
    "procurement-history.office_supply_invoice": ("SH-PRC-003",),
    "procurement-history.office_supply_payment": ("SH-PRC-003",),
    "procurement-history.office_supply_purchase_order": ("SH-PRC-002",),
    "procurement-history.office_supply_requisition": ("SH-PRC-002",),
    "procurement-history.office_supply_three_way_match": ("SH-PRC-003",),
    "restore_job": ("SH-BCM-003",),
    "restore_use_contract": ("SH-BCM-003",),
    "restore_use_probe": ("SH-BCM-003",),
    "restored_dataset": ("SH-BCM-003",),
    "runtime_definition": ("SH-BCM-002",),
    "security-history.access_removal_notice": ("SH-IAM-004",),
    "security-history.deactivation_confirmation": ("SH-IAM-004",),
    "security-history.deactivation_ticket": ("SH-IAM-004",),
    "service_criterion": ("SH-OPS-001",),
    "source_dataset": ("SH-BCM-002",),
    "tradecompliance-history.counterparty_intake": ("SH-TPR-002",),
    "tradecompliance-history.screening_hit_review": ("SH-TPR-002",),
    "tradecompliance-history.screening_log": ("SH-TPR-002",),
    "tradecompliance-history.third_party_invoice": ("SH-PRC-003",),
    "tradecompliance-history.training_overlay": ("SH-TRN-002",),
    "treasury-history.bank_account_register": ("SH-TRY-001",),
    "treasury-history.bank_reconciliation": ("SH-TRY-003",),
    "treasury-history.bank_statement": ("SH-TRY-003",),
    "treasury-history.cash_forecast": ("SH-TRY-004",),
    "treasury-history.merchant_processing_agreement": ("SH-TRY-001",),
    "treasury-history.merchant_statement": ("SH-TRY-003",),
}

# Prefix-family -> canonical SH-CCF controls (covers all 137 prefixes)
PREFIX_CONTROL_MAP: dict[str, tuple[str, ...]] = {
    "addressabledocket": ("SH-LEG-001",),
    "anticorruption-history": ("SH-ETH-004", "SH-LEG-001"),
    "ass001002": ("SH-ASS-001", "SH-ASS-002"),
    "assurance": ("SH-ASS-005",),
    "assuranceops": ("SH-ASS-003", "SH-ASS-004"),
    "backup-runtime-history": ("SH-BCM-002", "SH-OPS-001"),
    "backup_job": ("SH-BCM-002",),
    "backup_object": ("SH-BCM-002",),
    "baseline-lifecycle": ("SH-IAM-001", "SH-IAM-002", "SH-IAM-004"),
    "baseline-logging": ("SH-SEC-002",),
    "baseline-risk": ("SH-ERM-001",),
    "bcm": ("SH-BCM-001", "SH-BCM-004"),
    "benefits-history": ("SH-PAY-002",),
    "business_inventory": ("SH-CFG-001",),
    "card-history": ("SH-PRC-005",),
    "change-history": ("SH-ENG-002", "SH-ENG-004"),
    "close-history": ("SH-FIN-002",),
    "collab-history": ("SH-LEG-004", "SH-REC-001"),
    "common-dq": ("SH-DAT-004",),
    "common-duty": ("SH-IAM-002", "SH-IAM-007"),
    "common-service-input": ("SH-FND-001",),
    "community-history": ("SH-FLD-001", "SH-ERM-004"),
    "compliance-history": ("SH-ASS-002", "SH-POL-001"),
    "configuration-history": ("SH-CFG-002",),
    "configuration-runtime-history": ("SH-CFG-002",),
    "contract": ("SH-LEG-002",),
    "contract-integrity-history": ("SH-LEG-002", "SH-LEG-003"),
    "controlled_record": ("SH-REC-001", "SH-REC-004"),
    "credential_event": ("SH-IAM-006",),
    "critical_role": ("SH-PPL-005", "SH-TRN-003"),
    "crm-history": ("SH-REV-002",),
    "cultural-history": ("SH-ENV-001", "SH-LEG-001"),
    "customer-history": ("SH-REV-003",),
    "dat002rights": ("SH-DAT-002",),
    "dataset": ("SH-DAT-001",),
    "ehs-history": ("SH-FLD-003", "SH-ENV-002"),
    "emergencyreplay": ("SH-ENG-005", "SH-IAM-005"),
    "endpoint-history": ("SH-SEC-005", "SH-CFG-002"),
    "eng005": ("SH-ENG-005",),
    "eng005operating": ("SH-ENG-005", "SH-ENG-002"),
    "engineering-history": ("SH-ENG-001", "SH-FLD-003"),
    "environmental-history": ("SH-ENV-001", "SH-ENV-002"),
    "estimate-history": ("SH-FIN-004",),
    "eth001conduct": ("SH-ETH-001",),
    "eth003": ("SH-ETH-003",),
    "eth004": ("SH-ETH-004",),
    "ethics-history": ("SH-ETH-001", "SH-ETH-002"),
    "extraction": ("SH-REC-002",),
    "facilities-history": ("SH-FLD-003",),
    "failure_ticket": ("SH-OPS-003",),
    "finance-history": ("SH-FIN-001", "SH-FIN-003"),
    "fixedasset-history": ("SH-AST-001", "SH-AST-004"),
    "giving-history": ("SH-ETH-004", "SH-GOV-003"),
    "govapp": ("SH-GOV-001", "SH-GOV-003"),
    "govoversight": ("SH-GOV-002", "SH-GOV-005"),
    "grants-history": ("SH-LEG-001", "SH-FIN-002"),
    "hrcompliance-history": ("SH-PPL-001", "SH-PPL-003"),
    "iam005-human": ("SH-IAM-005",),
    "iam005-service": ("SH-IAM-005", "SH-IAM-006"),
    "iam005emergency": ("SH-IAM-005",),
    "identity-history": ("SH-IAM-003",),
    "identity-resolution-history": ("SH-FND-002", "SH-FND-005"),
    "incident-history": ("SH-INC-001", "SH-INC-002"),
    "insurance-history": ("SH-ERM-003", "SH-TPR-003"),
    "integrity": ("SH-REC-003",),
    "intercompany-history": ("SH-MNA-005", "SH-FIN-005"),
    "inventory-history": ("SH-AST-002", "SH-AST-003"),
    "itasset-history": ("SH-CFG-001", "SH-AST-001"),
    "lease-history": ("SH-FIN-004", "SH-LEG-002"),
    "leg001docket": ("SH-LEG-001",),
    "legalhold-history": ("SH-LEG-004", "SH-REC-004"),
    "legaloriginals": ("SH-LEG-001", "SH-REC-001"),
    "legint": ("SH-LEG-001",),
    "legprovision": ("SH-LEG-001", "SH-LEG-002"),
    "license-history": ("SH-CFG-001", "SH-PRC-002"),
    "lifecycle-history": ("SH-IAM-001", "SH-IAM-004"),
    "logging-history": ("SH-SEC-002",),
    "logistics-history": ("SH-ARU-002", "SH-PSN-002"),
    "maintenance-history": ("SH-FLD-003", "SH-ARU-003"),
    "masterdata-history": ("SH-PRC-001", "SH-PRC-004"),
    "mdmchange-history": ("SH-CFG-002", "SH-SEC-005"),
    "nonhuman-history": ("SH-IAM-006",),
    "operating_depth_definition": ("SH-POL-004",),
    "operating_depth_followthrough": ("SH-POL-004",),
    "operating_period_ledger": ("SH-REC-001",),
    "payroll-history": ("SH-PAY-002",),
    "pbc-history": ("SH-ASS-006",),
    "period-history": ("SH-REC-001",),
    "permitting-history": ("SH-ENV-001",),
    "person-access-history": ("SH-IAM-001",),
    "phi_ba": ("SH-DAT-002", "SH-LEG-002"),
    "physicalsite": ("SH-SEC-001", "SH-FLD-003"),
    "pol004procedure": ("SH-POL-004",),
    "policy": ("SH-POL-001", "SH-POL-003"),
    "policy_definition": ("SH-POL-001",),
    "policy_document": ("SH-POL-001",),
    "policy_operation": ("SH-POL-004",),
    "ppl002": ("SH-PPL-002",),
    "prd": ("SH-PRD-001", "SH-PRD-003"),
    "prdconcern": ("SH-PRD-004",),
    "privacyops": ("SH-DAT-002", "SH-DAT-003"),
    "processing": ("SH-DAT-002",),
    "procurement-history": ("SH-PRC-002", "SH-PRC-003"),
    "production-history": ("SH-PSN-002", "SH-FLD-003"),
    "productsafety-history": ("SH-PRD-001", "SH-FLD-003"),
    "provider": ("SH-TPR-004",),
    "provider-history": ("SH-TPR-002", "SH-TPR-004"),
    "publicaffairs-history": ("SH-ETH-004", "SH-LEG-001"),
    "rec003": ("SH-REC-003",),
    "resilience-history": ("SH-BCM-004",),
    "restore_job": ("SH-BCM-003",),
    "restore_use_contract": ("SH-BCM-003",),
    "restore_use_probe": ("SH-BCM-003",),
    "restored_dataset": ("SH-BCM-003",),
    "retention": ("SH-DAT-003", "SH-REC-004"),
    "risk-history": ("SH-ERM-001", "SH-ERM-003"),
    "runtime_definition": ("SH-BCM-002",),
    "sec001component": ("SH-SEC-001",),
    "sec001transfer": ("SH-SEC-001",),
    "sec003vuln": ("SH-SEC-003", "SH-SEC-004"),
    "sec005": ("SH-SEC-005",),
    "sec005operated": ("SH-SEC-005",),
    "security-history": ("SH-SEC-001",),
    "service_criterion": ("SH-OPS-001",),
    "source_dataset": ("SH-BCM-002",),
    "stagegate": ("SH-ERM-004", "SH-PRD-001"),
    "supplementalops": ("SH-OPS-004", "SH-REC-001"),
    "support-history": ("SH-PRD-004",),
    "tax-history": ("SH-TAX-001", "SH-TAX-002"),
    "taxsupport-history": ("SH-TAX-002", "SH-TAX-003"),
    "te-history": ("SH-PRC-005",),
    "tradecompliance-history": ("SH-LEG-001",),
    "training-history": ("SH-TRN-001", "SH-TRN-002"),
    "transition": ("SH-MNA-003", "SH-TPR-003"),
    "treasury-history": ("SH-TRY-003",),
    "vendorrisk-history": ("SH-TPR-001", "SH-TPR-002"),
    "workplace-history": ("SH-PPL-005", "SH-OPS-002"),
}


@lru_cache(maxsize=4)
def load_control_catalog(
    catalog_path: Path = DEFAULT_CATALOG_PATH,
    coordination_path: Path = DEFAULT_COORDINATION_PATH,
) -> dict[str, CatalogControl]:
    """Load all 166 SH-* catalog controls enriched with coordination role assignments."""
    coordination_by_id: dict[str, dict[str, Any]] = {}
    if coordination_path.is_file():
        coord_data = json.loads(coordination_path.read_text(encoding="utf-8"))
        for item in coord_data.get("assignments", []):
            cid = str(item.get("control_id", ""))
            if cid:
                coordination_by_id[cid] = item

    controls: dict[str, CatalogControl] = {}
    for line in catalog_path.read_text(encoding="utf-8").splitlines():
        match = _CONTROL_ROW_RE.match(line)
        if not match:
            continue
        control_id, statement, objective, owner_role, frequency, natural_evidence = (
            part.strip() for part in match.groups()
        )
        domain = control_id.split("-")[1]
        coord = coordination_by_id.get(control_id, {})
        soc1, soc2 = DOMAIN_FRAMEWORK_OVERLAYS.get(domain, ((), ()))
        controls[control_id] = CatalogControl(
            control_id=control_id,
            domain=domain,
            statement=statement,
            objective=objective,
            owner_role=owner_role,
            frequency=frequency,
            natural_evidence=natural_evidence,
            primary_person_id=str(coord.get("primary_person_id", "UNASSIGNED")),
            custodian_person_id=str(coord.get("custodian_person_id", "UNASSIGNED")),
            reviewer_person_id=str(coord.get("reviewer_person_id", "UNASSIGNED")),
            operating_reviewer_person_id=str(
                coord.get("operating_reviewer_person_id", "UNASSIGNED")
            ),
            soc1_criteria=soc1,
            soc2_criteria=soc2,
        )
    return controls


def _extract_native_control_ids(record: SourceRecord) -> list[str]:
    if not isinstance(record.payload, dict):
        return []
    found: list[str] = []
    containers: list[dict[str, Any]] = [record.payload]
    detail = record.payload.get("detail")
    if isinstance(detail, dict):
        containers.append(detail)
    for container in containers:
        for key in ("control_id", "control_code", "control_ref", "sh_control_id"):
            val = container.get(key)
            if isinstance(val, str) and val.startswith("SH-"):
                found.append(val)
        for key in ("control_ids", "controls"):
            vals = container.get(key)
            if isinstance(vals, list):
                for item in vals:
                    if isinstance(item, str) and item.startswith("SH-"):
                        found.append(item)
                    elif isinstance(item, dict):
                        cid = item.get("control_id")
                        if isinstance(cid, str) and cid.startswith("SH-"):
                            found.append(cid)
    return found


def _normalize_to_catalog(
    raw_ids: list[str],
    catalog: dict[str, CatalogControl],
    fallback_ids: tuple[str, ...],
) -> tuple[str, tuple[str, ...]]:
    primary_native = raw_ids[0] if raw_ids else fallback_ids[0]
    normalized: list[str] = []
    for cid in raw_ids:
        if cid in catalog:
            normalized.append(cid)
        elif cid in LEGACY_CONTROL_NORMALIZATION:
            normalized.extend(LEGACY_CONTROL_NORMALIZATION[cid])
    if not normalized:
        normalized.extend(fallback_ids)
    # Deduplicate deterministically preserving primary first, then sorted extras
    deduped: list[str] = []
    for cid in normalized:
        if cid in catalog and cid not in deduped:
            deduped.append(cid)
    if not deduped:
        deduped.append(fallback_ids[0])
    head = deduped[0]
    tail = sorted(set(deduped[1:]))
    return primary_native, (head, *tail)


# Systems where curated exact control mappings override noisy multi-control/legacy source tags
_AUTHORITATIVE_EXACT_SYSTEMS: frozenset[str] = frozenset(
    {
        "environmental-history.consultant_work_order",
        "license-history.prepaid_schedule",
        "license-history.prepaid_software_reconciliation",
        "license-history.saas_invoice",
        "license-history.vendor_payment",
        "masterdata-history.vendor_master",
        "masterdata-history.vendor_master_review",
        "masterdata-history.vendor_onboarding_request",
        "tradecompliance-history.screening_hit_review",
        "tradecompliance-history.screening_log",
        "tradecompliance-history.third_party_invoice",
        "tradecompliance-history.training_overlay",
        "treasury-history.bank_account_register",
        "treasury-history.bank_reconciliation",
        "treasury-history.merchant_processing_agreement",
    }
)


def map_record_controls(
    record: SourceRecord,
    catalog: dict[str, CatalogControl] | None = None,
) -> ControlMapping:
    """Map a SourceRecord to primary native control_code, 166-catalog IDs, and SOC 1/2 overlays."""
    if catalog is None:
        catalog = load_control_catalog()

    prefix = record.system.split(".", 1)[0]
    fallback = EXACT_SYSTEM_CONTROLS.get(record.system) or PREFIX_CONTROL_MAP.get(prefix)
    if fallback is None:
        raise KeyError(
            f"Unmapped system prefix {prefix!r} for system {record.system!r} in controls.py"
        )

    if record.system in _AUTHORITATIVE_EXACT_SYSTEMS:
        primary_native = fallback[0]
        ccf_controls = fallback
    else:
        raw_ids = _extract_native_control_ids(record)
        primary_native, ccf_controls = _normalize_to_catalog(raw_ids, catalog, fallback)

    soc1_set: set[str] = set()
    soc2_set: set[str] = set()
    for cid in ccf_controls:
        ctrl = catalog.get(cid)
        if ctrl is not None:
            soc1_set.update(ctrl.soc1_criteria)
            soc2_set.update(ctrl.soc2_criteria)
    primary_domain = ccf_controls[0].split("-")[1]
    return ControlMapping(
        control_code=primary_native,
        ccf_controls=ccf_controls,
        soc1_criteria=tuple(sorted(soc1_set)),
        soc2_criteria=tuple(sorted(soc2_set)),
        domain=primary_domain,
    )
