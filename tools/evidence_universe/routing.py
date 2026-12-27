"""Deterministic 3-stage evidence router across media types, canon states, and all 948 systems."""

from __future__ import annotations

import re

from tools.evidence_universe.models import (
    ArtifactFormat,
    BrandSpec,
    CanonClassification,
    ControlMapping,
    RenderPlan,
    SourceRecord,
)

# --- Stage 3A: Exact .eml systems (plus dual output for collab-history.produced_message) ---
EXACT_EML_SYSTEMS: frozenset[str] = frozenset(
    {
        "legaloriginals.legal_inbound_message",
        "supplementalops.communication_event",
    }
)

# --- Stage 3B: Exact .log systems and prefix families ---
EXACT_LOG_SYSTEMS: frozenset[str] = frozenset(
    {
        "collab-history.platform_audit_log",
        "person-access-history.permission_activity",
        "security-history.controller_event",
        "backup-runtime-history.backup_job",
        "backup-runtime-history.restore_job",
        "backup-runtime-history.credential_event",
        "backup-runtime-history.monitor_scan",
        "baseline-logging.ingestion_journal",
        "baseline-logging.publisher_events",
        "baseline-logging.detection_alerts",
        "iam005emergency.access_activity",
        "iam005emergency.service_activity",
        "backup_job",
        "restore_job",
        "credential_event",
        "restore_use_probe",
        "endpoint-history.mdm_command_log",
        "security-history.visitor_gate_log",
        "security-history.escort_log",
    }
)

LOG_PREFIXES: frozenset[str] = frozenset(
    {
        "logging-history",
        "emergencyreplay",
    }
)

# --- Stage 3C: Exact .xlsx systems -> template_family ---
EXACT_XLSX_TEMPLATES: dict[str, str] = {
    # Treasury / Bank
    "treasury-history.bank_reconciliation": "xlsx_bank_reconciliation",
    "treasury-history.bank_statement": "xlsx_bank_reconciliation",
    "treasury-history.cash_forecast": "xlsx_bank_reconciliation",
    "treasury-history.merchant_statement": "xlsx_bank_reconciliation",
    "treasury-history.bank_account_register": "xlsx_bank_reconciliation",
    # Trial Balance / GL / Close Masters
    "finance-history.trial_balance": "xlsx_trial_balance",
    "finance-history.gl_account_master": "xlsx_trial_balance",
    "finance-history.cost_center_master": "xlsx_trial_balance",
    "finance-history.close_calendar": "xlsx_trial_balance",
    "finance-history.close_task": "xlsx_trial_balance",
    "finance-history.cross_ledger_review": "xlsx_trial_balance",
    "operating_period_ledger": "xlsx_trial_balance",
    "period-history.operating_period_ledger": "xlsx_trial_balance",
    "business_inventory": "xlsx_trial_balance",
    # Account Reconciliations & Tax / Benefits / PBC Schedules
    "close-history.account_reconciliation": "xlsx_account_reconciliation",
    "close-history.accrual_schedule": "xlsx_account_reconciliation",
    "intercompany-history.cost_allocation_run": "xlsx_account_reconciliation",
    "intercompany-history.intercompany_reconciliation": "xlsx_account_reconciliation",
    "environmental-history.aro_annual_reconciliation": "xlsx_account_reconciliation",
    "environmental-history.closure_cost_estimate": "xlsx_account_reconciliation",
    "tax-history.provision_workpaper": "xlsx_account_reconciliation",
    "tax-history.sales_tax_return": "xlsx_account_reconciliation",
    "tax-history.use_tax_return": "xlsx_account_reconciliation",
    "tax-history.form_1099_workpaper": "xlsx_account_reconciliation",
    "tax-history.vendor_1099_population": "xlsx_account_reconciliation",
    "taxsupport-history.qre_computation": "xlsx_account_reconciliation",
    "publicaffairs-history.lobbying_reconciliation": "xlsx_account_reconciliation",
    "benefits-history.contribution_remittance": "xlsx_account_reconciliation",
    "benefits-history.nondiscrimination_test": "xlsx_account_reconciliation",
    "pbc-history.status_tracker": "xlsx_account_reconciliation",
    # Cut-off Populations & Subledgers
    "close-history.cutoff_population": "xlsx_cutoff_population",
    "close-history.invoice_register": "xlsx_cutoff_population",
    "close-history.receiving_log": "xlsx_cutoff_population",
    "close-history.shipment_log": "xlsx_cutoff_population",
    # AR Aging & Reconciliations
    "customer-history.ar_aging_report": "xlsx_ar_aging",
    "customer-history.ar_reconciliation": "xlsx_ar_aging",
    # Fixed Assets / PPE Rollforward
    "fixedasset-history.asset_register": "xlsx_ppe_rollforward",
    "fixedasset-history.depreciation_run": "xlsx_ppe_rollforward",
    "fixedasset-history.ppe_rollforward_leadsheet": "xlsx_ppe_rollforward",
    "fixedasset-history.rollforward_reconciliation": "xlsx_ppe_rollforward",
    # Payroll & Workforce Tie-outs
    "payroll-history.payroll_register": "xlsx_payroll_tieout",
    "payroll-history.payroll_gl_reconciliation": "xlsx_payroll_tieout",
    "payroll-history.register_journal_tieout": "xlsx_payroll_tieout",
    "payroll-history.w2_reconciliation": "xlsx_payroll_tieout",
    "payroll-history.compensation_roster": "xlsx_payroll_tieout",
    "payroll-history.timesheet_batch": "xlsx_payroll_tieout",
    "payroll-history.tax_deposit": "xlsx_payroll_tieout",
    # Leases
    "lease-history.measurement_schedule": "xlsx_lease_schedule",
    "lease-history.payment_register": "xlsx_lease_schedule",
    "lease-history.portfolio_register": "xlsx_lease_schedule",
    # Inventory & Physical Counts
    "inventory-history.physical_inventory": "xlsx_inventory_count",
    "inventory-history.count_sheet": "xlsx_inventory_count",
    "inventory-history.cycle_count": "xlsx_inventory_count",
    "logistics-history.terminal_mass_balance": "xlsx_inventory_count",
    "environmental-history.tier2_inventory": "xlsx_inventory_count",
    # Card & Expense
    "card-history.card_statement": "xlsx_card_expense",
    "card-history.card_reconciliation": "xlsx_card_expense",
    "card-history.unbilled_transaction_extract": "xlsx_card_expense",
    "te-history.expense_report": "xlsx_card_expense",
    # Workplace Capacity
    "workplace-history.capacity_register": "xlsx_workplace_bridge",
    "workplace-history.headcount_capacity_bridge": "xlsx_workplace_bridge",
    "workplace-history.workplace_assignment": "xlsx_workplace_bridge",
    # IT Assets & Software Licenses
    "license-history.prepaid_schedule": "xlsx_register_schedule",
    "license-history.prepaid_software_reconciliation": "xlsx_register_schedule",
    "license-history.seat_usage_report": "xlsx_register_schedule",
    "license-history.true_up_report": "xlsx_register_schedule",
    "license-history.entitlement_register": "xlsx_register_schedule",
    "itasset-history.asset_register": "xlsx_register_schedule",
    "itasset-history.asset_reconciliation": "xlsx_register_schedule",
    "itasset-history.opening_population": "xlsx_register_schedule",
}

# --- Stage 3D: Exact .png systems & prefix families -> (template_family, ui_vendor) ---
EXACT_PNG_SYSTEMS: dict[str, tuple[str, str]] = {
    # Keystave Identity
    "person-access-history.account_directory": ("png_keystave_identity", "keystave_identity"),
    "person-access-history.account_application": ("png_keystave_identity", "keystave_identity"),
    "person-access-history.account_application_session": (
        "png_keystave_identity",
        "keystave_identity",
    ),
    "person-access-history.account_remote_access": ("png_keystave_identity", "keystave_identity"),
    "person-access-history.account_api_token": ("png_keystave_identity", "keystave_identity"),
    "person-access-history.account_local_account": ("png_keystave_identity", "keystave_identity"),
    "person-access-history.account_legacy_application": (
        "png_keystave_identity",
        "keystave_identity",
    ),
    "person-access-history.affiliation_register": ("png_keystave_identity", "keystave_identity"),
    "person-access-history.access_requests": ("png_keystave_identity", "keystave_identity"),
    "person-access-history.access_approvals": ("png_keystave_identity", "keystave_identity"),
    "person-access-history.periodic_review_population": (
        "png_keystave_identity",
        "keystave_identity",
    ),
    "person-access-history.periodic_review_decisions": (
        "png_keystave_identity",
        "keystave_identity",
    ),
    "critical_role.role_action": ("png_keystave_identity", "keystave_identity"),
    "iam005-human.human_access": ("png_keystave_identity", "keystave_identity"),
    "iam005-human.human_review": ("png_keystave_identity", "keystave_identity"),
    "iam005-service.service_access": ("png_keystave_identity", "keystave_identity"),
    "iam005-service.service_identity": ("png_keystave_identity", "keystave_identity"),
    "iam005-service.service_review": ("png_keystave_identity", "keystave_identity"),
    # Tavistock HR
    "hrcompliance-history.new_hire_onboarding": ("png_tavistock_hr", "tavistock_hr"),
    "hrcompliance-history.separation_record": ("png_tavistock_hr", "tavistock_hr"),
    "hrcompliance-history.compensation_review_cycle": ("png_tavistock_hr", "tavistock_hr"),
    "hrcompliance-history.compensation_review_recommendation": (
        "png_tavistock_hr",
        "tavistock_hr",
    ),
    "hrcompliance-history.background_check": ("png_tavistock_hr", "tavistock_hr"),
    "hrcompliance-history.credential_register": ("png_tavistock_hr", "tavistock_hr"),
    "hrcompliance-history.license_expiration_monitor": ("png_tavistock_hr", "tavistock_hr"),
    "hrcompliance-history.leave_of_absence": ("png_tavistock_hr", "tavistock_hr"),
    "hrcompliance-history.workplace_accommodation": ("png_tavistock_hr", "tavistock_hr"),
    "hrcompliance-history.driver_qualification_review": ("png_tavistock_hr", "tavistock_hr"),
    # SecOps Telemetry
    "baseline-logging.coverage_reconciliation": ("png_secops_telemetry", "secops_telemetry"),
    "baseline-logging.review_records": ("png_secops_telemetry", "secops_telemetry"),
    "baseline-logging.source_inventory": ("png_secops_telemetry", "secops_telemetry"),
    # Ledgerline Cloud ERP
    "masterdata-history.vendor_master": ("png_ledgerline_erp", "ledgerline_erp"),
    "masterdata-history.carrier_master": ("png_ledgerline_erp", "ledgerline_erp"),
    "customer-history.customer_master": ("png_ledgerline_erp", "ledgerline_erp"),
    "customer-history.customer_master_change": ("png_ledgerline_erp", "ledgerline_erp"),
    "crm-history.opportunity": ("png_ledgerline_erp", "ledgerline_erp"),
    "crm-history.opportunity_stage_change": ("png_ledgerline_erp", "ledgerline_erp"),
    "crm-history.activity_log": ("png_ledgerline_erp", "ledgerline_erp"),
    # Brightquill Workspace Admin
    "collab-history.tenant_configuration": ("png_brightquill_admin", "brightquill_admin"),
    "collab-history.mailbox_register": ("png_brightquill_admin", "brightquill_admin"),
    "collab-history.calendar_series": ("png_brightquill_admin", "brightquill_admin"),
    "collab-history.coverage_register": ("png_brightquill_admin", "brightquill_admin"),
    # RecoveryOps & Change Control
    "backup-runtime-history.runtime_definition": ("png_recovery_ops", "recovery_ops"),
    "backup-runtime-history.monitor_observation": ("png_recovery_ops", "recovery_ops"),
    "backup-runtime-history.monitor_ticket": ("png_recovery_ops", "recovery_ops"),
    "backup-runtime-history.failure_ticket": ("png_recovery_ops", "recovery_ops"),
    "resilience-history.dr_test_plan": ("png_recovery_ops", "recovery_ops"),
    "resilience-history.dr_test_result": ("png_recovery_ops", "recovery_ops"),
    "failure_ticket": ("png_recovery_ops", "recovery_ops"),
    # Physical Security / Facility ACS
    "security-history.badge_request": ("png_facility_acs", "facility_acs"),
    "security-history.badge_credential": ("png_facility_acs", "facility_acs"),
    "security-history.badge_access_review": ("png_facility_acs", "facility_acs"),
    "security-history.badge_reissue_batch": ("png_facility_acs", "facility_acs"),
    "security-history.deactivation_ticket": ("png_facility_acs", "facility_acs"),
    "security-history.deactivation_confirmation": ("png_facility_acs", "facility_acs"),
    "security-history.after_hours_exception": ("png_facility_acs", "facility_acs"),
    "security-history.access_removal_notice": ("png_facility_acs", "facility_acs"),
    "security-history.visitor_registration": ("png_facility_acs", "facility_acs"),
    "facilities-history.work_ticket": ("png_facility_acs", "facility_acs"),
    "facilities-history.workplace_move_request": ("png_facility_acs", "facility_acs"),
}

PNG_PREFIX_MAP: dict[str, tuple[str, str]] = {
    "identity-history": ("png_keystave_identity", "keystave_identity"),
    "nonhuman-history": ("png_keystave_identity", "keystave_identity"),
    "common-duty": ("png_keystave_identity", "keystave_identity"),
    "endpoint-history": ("png_keystave_endpoint", "keystave_endpoint"),
    "ppl002": ("png_tavistock_hr", "tavistock_hr"),
    "sec001component": ("png_secops_telemetry", "secops_telemetry"),
    "sec001transfer": ("png_secops_telemetry", "secops_telemetry"),
    "sec003vuln": ("png_secops_telemetry", "secops_telemetry"),
    "sec005": ("png_secops_telemetry", "secops_telemetry"),
    "sec005operated": ("png_secops_telemetry", "secops_telemetry"),
    "configuration-history": ("png_secops_telemetry", "secops_telemetry"),
    "configuration-runtime-history": ("png_secops_telemetry", "secops_telemetry"),
    "incident-history": ("png_secops_telemetry", "secops_telemetry"),
    "support-history": ("png_ledgerline_erp", "ledgerline_erp"),
    "mdmchange-history": ("png_ledgerline_erp", "ledgerline_erp"),
    "identity-resolution-history": ("png_ledgerline_erp", "ledgerline_erp"),
    "change-history": ("png_recovery_ops", "recovery_ops"),
    "eng005": ("png_recovery_ops", "recovery_ops"),
    "eng005operating": ("png_recovery_ops", "recovery_ops"),
    "physicalsite": ("png_facility_acs", "facility_acs"),
}

# --- Stage 3E: Exact .pdf system overrides ---
EXACT_PDF_TEMPLATES: dict[str, str] = {
    # Locked financial journal voucher
    "finance-history.journal_entry": "pdf_journal_voucher",
    "finance-history.master_change_request": "pdf_governance_memo",
    # Correspondence
    "collab-history.produced_message": "pdf_email_production_printout",
    "collab-history.production": "pdf_email_production_printout",
    "collab-history.evidence_request": "pdf_email_production_printout",
    # Rail / FRA
    "logistics-history.rail_waybill": "pdf_rail_waybill",
    "ehs-history.fra_monthly_report": "pdf_rail_waybill",
    "ehs-history.fra_reportability_determination": "pdf_rail_waybill",
    # BOL / Scale / POD / Logistics custody
    "logistics-history.bill_of_lading": "pdf_bol_scale_pod",
    "logistics-history.proof_of_delivery": "pdf_bol_scale_pod",
    "logistics-history.scale_ticket": "pdf_bol_scale_pod",
    "logistics-history.pick_list": "pdf_bol_scale_pod",
    "logistics-history.custody_transfer_log": "pdf_bol_scale_pod",
    "logistics-history.transport_order": "pdf_bol_scale_pod",
    # Logistics invoices/rates
    "logistics-history.carrier_freight_invoice": "pdf_invoice_statement",
    "logistics-history.carrier_rate_confirmation": "pdf_invoice_statement",
    # Vendor onboarding / W-9 / Tax ID / Bank verification
    "masterdata-history.vendor_onboarding_request": "pdf_vendor_onboarding_w9",
    "masterdata-history.tax_id_verification": "pdf_vendor_onboarding_w9",
    "masterdata-history.bank_detail_change": "pdf_vendor_onboarding_w9",
    "masterdata-history.vendor_master_review": "pdf_vendor_onboarding_w9",
    "customer-history.customer_onboarding_request": "pdf_vendor_onboarding_w9",
    "customer-history.kyc_beneficial_ownership_review": "pdf_vendor_onboarding_w9",
    "customer-history.sales_tax_exemption_certificate": "pdf_vendor_onboarding_w9",
    "tax-history.w9_solicitation": "pdf_vendor_onboarding_w9",
    "tax-history.tin_match_submission": "pdf_vendor_onboarding_w9",
    "tradecompliance-history.counterparty_intake": "pdf_vendor_onboarding_w9",
    "tradecompliance-history.screening_hit_review": "pdf_vendor_onboarding_w9",
    "tradecompliance-history.screening_log": "pdf_vendor_onboarding_w9",
    "giving-history.recipient_due_diligence": "pdf_vendor_onboarding_w9",
    # Contracts / Leases / Abstracts
    "crm-history.contract_award": "pdf_lease_contract_abstract",
    "crm-history.contract_holdover_letter": "pdf_lease_contract_abstract",
    "crm-history.quote": "pdf_lease_contract_abstract",
    "customer-history.contract_billing_terms": "pdf_lease_contract_abstract",
    "intercompany-history.intercompany_agreement": "pdf_lease_contract_abstract",
    "treasury-history.merchant_processing_agreement": "pdf_lease_contract_abstract",
    "hrcompliance-history.severance_agreement": "pdf_lease_contract_abstract",
    "hrcompliance-history.restrictive_covenant_repository": "pdf_lease_contract_abstract",
    "giving-history.sponsorship_agreement": "pdf_lease_contract_abstract",
    "anticorruption-history.third_party_agreement": "pdf_lease_contract_abstract",
    "publicaffairs-history.lobbying_engagement": "pdf_lease_contract_abstract",
    "facilities-history.service_agreement": "pdf_lease_contract_abstract",
    "insurance-history.policy_register": "pdf_lease_contract_abstract",
    "insurance-history.certificate_of_insurance": "pdf_lease_contract_abstract",
    "insurance-history.coi_compliance_review": "pdf_lease_contract_abstract",
    "insurance-history.loss_run": "pdf_lease_contract_abstract",
    "insurance-history.renewal_submission": "pdf_lease_contract_abstract",
    "insurance-history.workers_comp_file": "pdf_lease_contract_abstract",
    # Invoices / Statements / Capex / Payments
    "facilities-history.vendor_invoice": "pdf_invoice_statement",
    "facilities-history.service_receipt": "pdf_invoice_statement",
    "facilities-history.vendor_work_order": "pdf_invoice_statement",
    "maintenance-history.vendor_service_invoice": "pdf_invoice_statement",
    "production-history.laboratory_invoice": "pdf_invoice_statement",
    "environmental-history.consultant_invoice": "pdf_invoice_statement",
    "ehs-history.service_invoice": "pdf_invoice_statement",
    "hrcompliance-history.screening_invoice": "pdf_invoice_statement",
    "ethics-history.outside_counsel_invoice": "pdf_invoice_statement",
    "publicaffairs-history.lobbying_invoice": "pdf_invoice_statement",
    "tradecompliance-history.third_party_invoice": "pdf_invoice_statement",
    "permitting-history.permit_fee_receipt": "pdf_invoice_statement",
    "treasury-history.bank_inquiry": "pdf_invoice_statement",
    # Policies & Standards
    "te-history.travel_expense_policy": "pdf_policy_standard",
    "giving-history.giving_policy": "pdf_policy_standard",
    "fixedasset-history.capitalization_policy": "pdf_policy_standard",
    "publicaffairs-history.political_activity_policy": "pdf_policy_standard",
    "anticorruption-history.program_policy": "pdf_policy_standard",
    "taxsupport-history.transfer_pricing_policy": "pdf_policy_standard",
    "hrcompliance-history.policy_acknowledgment_campaign": "pdf_policy_standard",
    "hrcompliance-history.training_certificate_register": "pdf_policy_standard",
    # Governance / Close memos / Estimates
    "workplace-history.ratification": "pdf_governance_memo",
    "close-history.minutes_extract": "pdf_governance_memo",
    "close-history.subsequent_event_checklist": "pdf_governance_memo",
    "close-history.subsequent_event_document": "pdf_governance_memo",
    "close-history.subsequent_event_evaluation": "pdf_governance_memo",
    "close-history.subsequent_event_inquiry": "pdf_governance_memo",
    "environmental-history.aro_estimate_memo": "pdf_governance_memo",
    "close-history.legal_letter": "pdf_legal_compliance_dossier",
    # Change / Asset / Resilience tickets
    "itasset-history.loss_report": "pdf_change_ticket_report",
    "itasset-history.device_recovery_notice": "pdf_change_ticket_report",
    "itasset-history.device_request": "pdf_change_ticket_report",
    "fixedasset-history.impairment_review": "pdf_change_ticket_report",
    "fixedasset-history.physical_verification": "pdf_change_ticket_report",
    # Assurance / Runtime contracts
    "service_criterion": "pdf_assurance_workpaper",
    "runtime_definition": "pdf_assurance_workpaper",
    "restore_use_contract": "pdf_assurance_workpaper",
}

# --- Stage 3F: Exhaustive prefix-family -> PDF template_family (zero generic fallbacks) ---
PDF_PREFIX_TEMPLATES: dict[str, str] = {
    # Legal & Compliance Dossiers
    "legaloriginals": "pdf_legal_compliance_dossier",
    "leg001docket": "pdf_legal_compliance_dossier",
    "legint": "pdf_legal_compliance_dossier",
    "legprovision": "pdf_legal_compliance_dossier",
    "addressabledocket": "pdf_legal_compliance_dossier",
    "legalhold-history": "pdf_legal_compliance_dossier",
    "phi_ba": "pdf_legal_compliance_dossier",
    "tradecompliance-history": "pdf_legal_compliance_dossier",
    "anticorruption-history": "pdf_legal_compliance_dossier",
    "publicaffairs-history": "pdf_legal_compliance_dossier",
    "compliance-history": "pdf_legal_compliance_dossier",
    # Privacy & Data Governance
    "privacyops": "pdf_privacy_data_governance",
    "processing": "pdf_privacy_data_governance",
    "dat002rights": "pdf_privacy_data_governance",
    "dataset": "pdf_privacy_data_governance",
    "common-dq": "pdf_privacy_data_governance",
    "extraction": "pdf_privacy_data_governance",
    "integrity": "pdf_privacy_data_governance",
    "controlled_record": "pdf_privacy_data_governance",
    "rec003": "pdf_privacy_data_governance",
    "retention": "pdf_privacy_data_governance",
    "common-service-input": "pdf_privacy_data_governance",
    "operating_depth_definition": "pdf_privacy_data_governance",
    "operating_depth_followthrough": "pdf_privacy_data_governance",
    "supplementalops": "pdf_privacy_data_governance",
    # Assurance Workpapers
    "assuranceops": "pdf_assurance_workpaper",
    "ass001002": "pdf_assurance_workpaper",
    "assurance": "pdf_assurance_workpaper",
    "pbc-history": "pdf_assurance_workpaper",
    # Governance, Risk, Ethics, Vendor & Transition Memos
    "govapp": "pdf_governance_memo",
    "govoversight": "pdf_governance_memo",
    "risk-history": "pdf_governance_memo",
    "baseline-risk": "pdf_governance_memo",
    "eth001conduct": "pdf_governance_memo",
    "eth003": "pdf_governance_memo",
    "eth004": "pdf_governance_memo",
    "ethics-history": "pdf_governance_memo",
    "giving-history": "pdf_governance_memo",
    "grants-history": "pdf_governance_memo",
    "vendorrisk-history": "pdf_governance_memo",
    "provider": "pdf_governance_memo",
    "provider-history": "pdf_governance_memo",
    "transition": "pdf_governance_memo",
    "estimate-history": "pdf_governance_memo",
    "resilience-history": "pdf_governance_memo",
    # Product & Stage-Gate
    "prd": "pdf_product_stagegate_memo",
    "prdconcern": "pdf_product_stagegate_memo",
    "stagegate": "pdf_product_stagegate_memo",
    "productsafety-history": "pdf_product_stagegate_memo",
    # Policies, Standards, Training & BCM
    "policy": "pdf_policy_standard",
    "policy_definition": "pdf_policy_standard",
    "policy_document": "pdf_policy_standard",
    "policy_operation": "pdf_policy_standard",
    "pol004procedure": "pdf_policy_standard",
    "training-history": "pdf_policy_standard",
    "critical_role": "pdf_policy_standard",
    "bcm": "pdf_policy_standard",
    "hrcompliance-history": "pdf_policy_standard",
    # Leases & Contracts
    "lease-history": "pdf_lease_contract_abstract",
    "contract": "pdf_lease_contract_abstract",
    "contract-integrity-history": "pdf_lease_contract_abstract",
    # Permits, EHS, Engineering & Field Operations
    "permitting-history": "pdf_permit_ehs_certificate",
    "environmental-history": "pdf_permit_ehs_certificate",
    "cultural-history": "pdf_permit_ehs_certificate",
    "ehs-history": "pdf_permit_ehs_certificate",
    "engineering-history": "pdf_permit_ehs_certificate",
    "maintenance-history": "pdf_permit_ehs_certificate",
    "community-history": "pdf_permit_ehs_certificate",
    # Logistics & Production custody
    "production-history": "pdf_bol_scale_pod",
    "inventory-history": "pdf_bol_scale_pod",
    # Invoices, Statements, Payments & Tax Filings
    "procurement-history": "pdf_invoice_statement",
    "card-history": "pdf_invoice_statement",
    "te-history": "pdf_invoice_statement",
    "customer-history": "pdf_invoice_statement",
    "benefits-history": "pdf_invoice_statement",
    "fixedasset-history": "pdf_invoice_statement",
    "intercompany-history": "pdf_invoice_statement",
    "itasset-history": "pdf_invoice_statement",
    "license-history": "pdf_invoice_statement",
    "payroll-history": "pdf_invoice_statement",
    "tax-history": "pdf_invoice_statement",
    "taxsupport-history": "pdf_invoice_statement",
    "insurance-history": "pdf_invoice_statement",
    # IAM / Access / Backup / Logging remaining non-PNG/non-LOG records
    "person-access-history": "pdf_change_ticket_report",
    "iam005-human": "pdf_change_ticket_report",
    "iam005-service": "pdf_change_ticket_report",
    "iam005emergency": "pdf_change_ticket_report",
    "backup-runtime-history": "pdf_change_ticket_report",
    "baseline-logging": "pdf_change_ticket_report",
    "baseline-lifecycle": "pdf_design_procurement_spec",
    "lifecycle-history": "pdf_design_procurement_spec",
    "security-history": "pdf_change_ticket_report",
}

_SAFE_SEGMENT_RE = re.compile(r"[^A-Za-z0-9._-]+")


def _safe_filename_component(value: str) -> str:
    cleaned = _SAFE_SEGMENT_RE.sub("_", value.strip())
    return cleaned.strip("._") or "RECORD"


def _artifact_rel_path(system: str, record_name: str, version: int, fmt: ArtifactFormat) -> str:
    sys_seg = _safe_filename_component(system)
    rec_seg = _safe_filename_component(record_name)
    return f"artifacts/{sys_seg}/{rec_seg}-v{version:04d}.{fmt}"


def _derive_title(record: SourceRecord, template_family: str) -> str:
    if isinstance(record.payload, dict):
        detail = record.payload.get("detail")
        if isinstance(detail, dict):
            for key in ("title", "subject", "description", "file_name"):
                val = detail.get(key)
                if isinstance(val, str) and val.strip():
                    return f"{record.system} | {val.strip()[:96]}"
        for key in ("title", "subject", "description", "classification"):
            val = record.payload.get(key)
            if isinstance(val, str) and val.strip():
                return f"{record.system} | {val.strip()[:96]}"
    return f"{record.system} | {record.record} v{record.version} ({template_family})"


def _select_primary_format_and_template(
    record: SourceRecord,
    canon: CanonClassification,
) -> tuple[ArtifactFormat, str, str | None]:
    # Stage 1: Non-JSON media_type first (.bin / .txt)
    if record.media_type == "application/octet-stream":
        return "pdf", "pdf_binary_object_sheet", None
    if record.media_type == "text/plain; charset=utf-8":
        return "pdf", "pdf_text_fixture_sheet", None

    # Stage 2: Canon-state override (zero fake operating evidence)
    if canon.state == "DEFICIENCY_UNESTABLISHED":
        return "pdf", "pdf_pbc_deficiency_letter", None
    if canon.state in {"DESIGN_ONLY", "PROCUREMENT_PENDING"}:
        if record.system in {
            "baseline-lifecycle.identity_events",
            "baseline-lifecycle.access_approvals",
            "lifecycle-history.identity_events",
            "lifecycle-history.access_approvals",
        }:
            return "png", "png_vendor_design_mockup", "vendor_design_mockup"
        return "pdf", "pdf_design_procurement_spec", None

    # Stage 3: Exact system & prefix-family deterministic dispatch
    sys_name = record.system
    prefix = sys_name.split(".", 1)[0]

    if sys_name == "collab-history.produced_message":
        return "pdf", "pdf_email_production_printout", None
    if sys_name in EXACT_EML_SYSTEMS:
        return "eml", "eml_rfc5322_verbatim", None

    if sys_name in EXACT_LOG_SYSTEMS or prefix in LOG_PREFIXES:
        return "log", "log_structured_audit", None

    if sys_name in EXACT_XLSX_TEMPLATES:
        return "xlsx", EXACT_XLSX_TEMPLATES[sys_name], None

    if sys_name in EXACT_PNG_SYSTEMS:
        tpl, vendor = EXACT_PNG_SYSTEMS[sys_name]
        return "png", tpl, vendor
    if prefix in PNG_PREFIX_MAP:
        tpl, vendor = PNG_PREFIX_MAP[prefix]
        return "png", tpl, vendor

    if sys_name in EXACT_PDF_TEMPLATES:
        return "pdf", EXACT_PDF_TEMPLATES[sys_name], None
    if prefix in PDF_PREFIX_TEMPLATES:
        return "pdf", PDF_PREFIX_TEMPLATES[prefix], None

    raise KeyError(
        f"Unrouted system {sys_name!r} (prefix={prefix!r}, media_type={record.media_type!r}); "
        "no generic catch-all fallback allowed"
    )


def _derive_slot_key(
    record: SourceRecord,
    fmt: ArtifactFormat,
    template_family: str,
    canon: CanonClassification,
) -> str:
    """Assign a semantic business evidence category slot_key matching NAILEX taxonomy."""
    if canon.state == "DEFICIENCY_UNESTABLISHED":
        return "deficiency_notice"
    if canon.state in {"DESIGN_ONLY", "PROCUREMENT_PENDING"}:
        return "design_spec"
    if record.system == "collab-history.produced_message":
        return "email_printout" if fmt == "pdf" else "email_rfc5322"
    if fmt == "eml":
        return "correspondence"
    if fmt == "log":
        return "execution_log"
    if fmt == "png":
        return "console_capture"
    if fmt == "xlsx":
        if template_family in {
            "xlsx_cutoff_population",
            "xlsx_register_schedule",
            "xlsx_inventory_count",
            "xlsx_workplace_bridge",
        }:
            return "population_register"
        return "reconciliation_workbook"
    # PDF semantic grouping
    if template_family == "pdf_policy_standard":
        return "policy_standard"
    if template_family == "pdf_assurance_workpaper":
        return "workpaper_assurance"
    if template_family in {
        "pdf_governance_memo",
        "pdf_change_ticket_report",
        "pdf_vendor_onboarding_w9",
        "pdf_product_stagegate_memo",
    }:
        return "approval_decision"
    if template_family in {
        "pdf_journal_voucher",
        "pdf_invoice_statement",
        "pdf_rail_waybill",
        "pdf_bol_scale_pod",
    }:
        return "transaction_record"
    if template_family in {
        "pdf_lease_contract_abstract",
        "pdf_permit_ehs_certificate",
        "pdf_legal_compliance_dossier",
        "pdf_privacy_data_governance",
    }:
        return "contract_permit"
    if template_family == "pdf_email_production_printout":
        return "email_printout"
    return "supporting_record"


def route_record(
    record: SourceRecord,
    canon: CanonClassification,
    brand: BrandSpec,
    control: ControlMapping,
    *,
    supersedes_by_key: dict[tuple[str, str, str, int, ArtifactFormat], str | None] | None = None,
) -> list[RenderPlan]:
    """Produce deterministic RenderPlan(s) for a SourceRecord."""
    fmt, template_family, ui_vendor = _select_primary_format_and_template(record, canon)
    title = _derive_title(record, template_family)
    slot_key = _derive_slot_key(record, fmt, template_family, canon)

    def _make_plan(
        p_fmt: ArtifactFormat,
        p_template: str,
        p_vendor: str | None,
        p_slot: str,
    ) -> RenderPlan:
        artifact_id = (
            f"{record.history_id}::{record.system}::{record.record}::v{record.version:04d}::{p_fmt}"
        )
        sup_key = (record.history_id, record.system, record.record, record.version, p_fmt)
        supersedes = supersedes_by_key.get(sup_key) if supersedes_by_key else None
        return RenderPlan(
            artifact_id=artifact_id,
            rel_path=_artifact_rel_path(record.system, record.record, record.version, p_fmt),
            fmt=p_fmt,
            template_family=p_template,
            ui_vendor=p_vendor,
            brand_slug=brand.slug,
            slot_key=p_slot,
            title=title,
            control=control,
            canon=canon,
            supersedes=supersedes,
        )

    plans = [_make_plan(fmt, template_family, ui_vendor, slot_key)]

    # Dual output for collab-history.produced_message: companion .pdf printout + exact RFC 5322 .eml
    if record.system == "collab-history.produced_message" and canon.state not in {
        "DEFICIENCY_UNESTABLISHED",
        "DESIGN_ONLY",
        "PROCUREMENT_PENDING",
    }:
        plans.append(_make_plan("eml", "eml_rfc5322_verbatim", None, "email_rfc5322"))

    return plans
