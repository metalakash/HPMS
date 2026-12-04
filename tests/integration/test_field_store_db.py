"""Field registry and field store against the migrated test database (skipped without one).

Covers loading the catalog, writing and reading a project's profile through the registry's storage targets,
provenance, refusals, repeating rows, the field-schema endpoint, and registry changes by change request.
"""

import uuid
from datetime import date
from decimal import Decimal as D

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from backend.app.database import get_db
from backend.app.main import app
from backend.app.models.auth import ProjectOwner, User
from backend.app.models.field_registry import FieldDefinition, FieldProvenance, OptionListEntry
from backend.app.models.financial import LoanAccount
from backend.app.models.operations import PPAAgreement, ShareholdingHierarchy
from backend.app.models.profile import Borrower, ProjectParty
from backend.app.models.project import Project, RCODEvent
from backend.app.models.risk import InsurancePolicy, ProjectPermit
from backend.app.services import field_store
from backend.app.services.field_store import FieldErrors
from backend.scripts import seed_field_registry as seed

REASON = "Profile registry change agreed with the credit team (test)"


@pytest.fixture
async def registry(db_session):
    return await seed.install(db_session)


@pytest.fixture
async def project(db_session, registry):
    project = Project(project_code="FS-001", name_en="Field Khola", name_np="Field Khola", province="Province 4",
                      district="KASKI", installed_capacity_mw=D("25"), project_stage="construction",
                      pipeline_status="under_construction", current_approved_cod_ad=date(2023, 7, 16),
                      actual_cod_ad=date(2024, 1, 16))
    db_session.add(project)
    await db_session.flush()
    return project


async def write(db, project, values=None, groups=None, **kw):
    kw.setdefault("actor", "maker")
    return await field_store.write(db, project.id, values, groups, **kw)


# ---------------------------------------------------------------- catalog

async def test_loading_the_catalog_again_changes_nothing_and_keeps_customised_fields(db_session, registry):
    assert registry["fields"]["added"] == 150 and registry["options"]["added"] >= 200

    again = await seed.install(db_session)
    assert again["fields"] == {"added": 0, "updated": 0, "customised_kept": 0, "deactivated": 0}
    assert again["options"]["added"] == 0 and again["options"]["updated"] == 0

    drifted = await db_session.get(FieldDefinition, "gross_head_m")
    drifted.label_en = "Edited outside the catalog"
    customised = await db_session.get(FieldDefinition, "net_head_m")
    customised.label_en, customised.is_customised = "Net head (bank wording)", True
    stray = FieldDefinition(field_key="retired_field", module="profile", section="3", label_en="Old", input_type="text",
                            provider="developer", source="manual", storage="attr", scale=1, display_order=999)
    db_session.add(stray)
    await db_session.flush()

    result = await seed.install(db_session)
    assert result["fields"] == {"added": 0, "updated": 1, "customised_kept": 1, "deactivated": 1}
    assert (await db_session.get(FieldDefinition, "gross_head_m")).label_en == "Gross Head (m)"
    assert (await db_session.get(FieldDefinition, "net_head_m")).label_en == "Net head (bank wording)"
    assert (await db_session.get(FieldDefinition, "retired_field")).is_active is False


# ---------------------------------------------------------------- profile values

async def test_a_profile_written_through_the_registry_reads_back_with_provenance(db_session, project):
    result = await write(db_session, project, {
        "district": "LAMJUNG", "ward_no": "4", "latitude_n": "28.2096", "longitude_e": "83.9856",
        "road_accessibility": "12 km earthen road, closed in monsoon",
        "project_type": "run_of_river", "design_discharge_m3s": "10", "turbine_type": "francis",
        "gross_head_m": "312.5", "conveyance_type": "combined", "headrace_tunnel_length_m": "4200",
        "penstock_length_m": "650", "penstock_material": "steel", "surge_shaft_present": "yes",
        "surge_shaft_height_m": "48",
        "generation_license_number": "GL-0451", "generation_license_expiry_date": "2039-03-30",
        "iee_eia_status": "approved_eia", "forest_land_use_approval": "pending",
        "ppa_offtaker": "NEA", "ppa_status": "active", "ppa_signing_date": "2019-05-14",
        "ppa_tariff_wet_npr_kwh": "4.80", "ppa_tariff_dry_npr_kwh": "8.40",
        "epc_contractor_name": "Himal Civil Works", "construction_progress_pct": "82.5",
        "original_project_cost_npr_mn": "4000", "revised_project_cost_npr_mn": "4600",
        "cost_overrun_reason": "geological_surprise", "total_equity_npr_mn": "1380",
    }, provider="consultant", channel="template_upload", as_of=date(2026, 11, 30))
    assert result["before"]["gross_head_m"] is None and result["after"]["gross_head_m"] == "312.5"
    # The bank's schema has total debt from the core banking system: keyed by hand, it is an override
    await write(db_session, project, {"total_debt_npr_mn": "3220"}, override=True)

    profile = await field_store.read_profile(db_session, project.id)
    v = profile["values"]
    assert v["district"] == "LAMJUNG" and v["ward_no"] == 4 and v["latitude_n"] == D("28.2096")
    assert v["road_accessibility"] == "12 km earthen road, closed in monsoon"
    assert v["surge_shaft_present"] is True and v["surge_shaft_height_m"] == D("48.00")
    assert v["generation_license_expiry_date"] == date(2039, 3, 30)
    assert v["original_project_cost_npr_mn"] == D("4000.00") and v["total_debt_npr_mn"] == D("3220.00")
    assert v["construction_progress_pct"] == D("82.50") and v["epc_contractor_name"] == "Himal Civil Works"

    c = profile["calculated"]
    assert c["power_density_w_m2"] == D("2500000.00")
    assert c["total_delay_months"] == 6
    assert c["cost_overrun_pct"] == D("15.00") and c["cost_per_mw_npr_mn"] == D("184.00")
    assert c["debt_equity_ratio"] == "70 : 30"
    assert "headrace_tunnel_length_m" not in profile["not_applicable"]

    p = profile["provenance"]["gross_head_m"]
    assert (p["provider"], p["channel"], p["status"], p["as_of_ad"]) == ("consultant", "template_upload", "unverified",
                                                                        date(2026, 11, 30))
    assert profile["provenance"]["road_accessibility"]["recorded_by"] == "maker"

    # Stored where the registry says, in stored units, with the Bikram Sambat date beside the AD one
    permit = (await db_session.execute(select(ProjectPermit).where(
        ProjectPermit.project_id == project.id, ProjectPermit.permit_type == "GENERATION_LICENSE"))).scalar_one()
    assert permit.permit_number == "GL-0451" and permit.valid_to_bs
    ppa = (await db_session.execute(select(PPAAgreement).where(PPAAgreement.project_id == project.id))).scalar_one()
    assert (ppa.purchaser, ppa.status, ppa.agreement_number) == ("NEA", "active", None)
    from backend.app.models.profile import ProjectCostEstimate
    original = (await db_session.execute(select(ProjectCostEstimate).where(
        ProjectCostEstimate.project_id == project.id, ProjectCostEstimate.kind == "original_dpr"))).scalar_one()
    assert original.total_cost_npr == D("4000000000")


async def test_a_bad_write_lists_every_problem_and_stores_nothing(db_session, project):
    with pytest.raises(FieldErrors) as raised:
        await write(db_session, project, {
            "conveyance_type": "canal_based", "headrace_tunnel_length_m": "4200",  # tunnel does not apply to a canal
            "district": "JHAPA",  # not in Gandaki
            "loan_outstanding_npr": "100",  # from the loan accounts
            "cif_number": "C-1001",  # from the core banking system
            "project_stage": "under_operation",  # a stage change request
            "power_density_w_m2": "1",  # calculated
            "ppa_tariff_wet_npr_kwh": "4.8",  # needs the PPA to be signed
            "gross_head_m": "-3",
            "no_such_field": "x",
        })
    errors = raised.value.errors
    assert set(errors) == {"headrace_tunnel_length_m", "district", "loan_outstanding_npr", "cif_number", "project_stage",
                           "power_density_w_m2", "ppa_tariff_wet_npr_kwh", "gross_head_m", "no_such_field"}
    assert "does not apply" in errors["headrace_tunnel_length_m"]
    assert "core banking" in errors["cif_number"] and "stage change request" in errors["project_stage"]
    profile = await field_store.read_profile(db_session, project.id)
    assert profile["values"]["conveyance_type"] is None and profile["values"]["district"] == "KASKI"


async def test_a_ppa_or_borrower_is_created_only_with_what_identifies_it(db_session, project):
    with pytest.raises(FieldErrors) as raised:
        await write(db_session, project, {"ppa_status": "under_negotiation", "registered_office_address": "Pokhara-8"})
    assert "off-taker first" in raised.value.errors["ppa_status"]
    assert "company name first" in raised.value.errors["registered_office_address"]

    # Company name and PAN come from the core banking system; a pipeline borrower without a CIF is keyed as an override
    await write(db_session, project, {"company_name": "Field Khola Hydropower Ltd", "pan_vat_number": "601234567",
                                      "registered_office_address": "Pokhara-8"}, override=True)
    borrower = await db_session.get(Borrower, (await db_session.get(Project, project.id)).borrower_id)
    assert borrower.company_name == "Field Khola Hydropower Ltd" and borrower.pan_vat_number == "601234567"
    profile = await field_store.read_profile(db_session, project.id)
    assert profile["provenance"]["company_name"]["status"] == "override"
    assert profile["provenance"]["registered_office_address"]["status"] == "unverified"
    with pytest.raises(FieldErrors, match="expected format"):
        await write(db_session, project, {"pan_vat_number": "60123"}, override=True)


async def test_clearing_a_party_ends_the_role_and_rcod_fields_need_an_rcod_event(db_session, project):
    await write(db_session, project, {"epc_contractor_name": "Himal Civil Works"})
    await write(db_session, project, {"epc_contractor_name": None}, as_of=date(2026, 11, 1))
    party = (await db_session.execute(select(ProjectParty).where(ProjectParty.project_id == project.id))).scalar_one()
    assert party.valid_to_ad == date(2026, 11, 1)
    assert (await field_store.read_profile(db_session, project.id))["values"]["epc_contractor_name"] is None

    with pytest.raises(FieldErrors, match="no RCOD"):
        await write(db_session, project, {"delay_reason": "land_acquisition"})
    db_session.add(RCODEvent(project_id=project.id, rcod_ad=date(2023, 7, 16)))
    await db_session.flush()
    await write(db_session, project, {"delay_reason": "land_acquisition", "delay_attributable_to": "government"})
    assert (await field_store.read_profile(db_session, project.id))["values"]["delay_reason"] == "land_acquisition"


async def test_loan_fields_add_up_the_projects_accounts(db_session, project):
    for n, (sanctioned, outstanding, grade, base, spread) in enumerate([
            ("1500000000", "1200000000", "pass", "7.5", "2.5"), ("500000000", "300000000", "watchlist", None, None)]):
        db_session.add(LoanAccount(project_id=project.id, finacle_account_id=f"FS-{n}-{uuid.uuid4().hex[:6]}",
                                   sanctioned_amount=D(sanctioned), outstanding_principal=D(outstanding),
                                   nrb_classification=grade, base_rate_pct=base and D(base),
                                   spread_pct=spread and D(spread), interest_rate_pct=D("11"), tenor_months=150))
    await db_session.flush()
    v = (await field_store.read_profile(db_session, project.id))["values"]
    assert v["loan_limit_sanctioned_npr"] == D("2000000000.00") and v["loan_outstanding_npr"] == D("1500000000.00")
    assert v["nrb_loan_classification"] == "watchlist"
    assert v["interest_rate_text"] == "7.5% + 2.5%; 11%"
    assert v["loan_tenor_years"] == D("13")  # 150 months, shown in whole years as the bank's schema asks


# ---------------------------------------------------------------- repeating rows

async def test_collateral_insurance_and_shareholders_are_rows_of_their_own(db_session, project):
    db_session.add(LoanAccount(project_id=project.id, finacle_account_id=f"FS-L-{uuid.uuid4().hex[:6]}",
                               sanctioned_amount=D("3000000000"), outstanding_principal=D("2400000000")))
    await db_session.flush()
    await write(db_session, project, groups={
        "collateral": [{"values": {"collateral_type": "mortgage_of_land_and_structures",
                                   "collateral_value_npr_mn": "3000", "collateral_valuation_date": "2026-06-30"}}],
        "shareholders": [{"values": {"shareholder_name": "Promoter Group", "shareholder_role": "promoter",
                                     "shareholding_pct": "70"}},
                         {"values": {"shareholder_name": "Public (IPO)", "shareholder_role": "shareholder",
                                     "shareholding_pct": "30"}}],
    }, provider="developer")
    profile = await field_store.read_profile(db_session, project.id)
    [collateral] = profile["groups"]["collateral"]
    assert collateral["values"]["collateral_value_npr_mn"] == D("3000.00")
    assert profile["calculated"]["collateral_rows"] == [{"id": collateral["id"], "collateral_ltv_pct": D("80.00")}]
    assert profile["calculated"]["collateral_total_npr_mn"] == D("3000.00")
    assert profile["calculated"]["shareholding_total_pct"] == D("100.00")
    assert collateral["provenance"]["collateral_value_npr_mn"]["provider"] == "developer"

    await write(db_session, project, groups={"insurance": [{"values": {
        "insurance_coverage_type": "CAR", "insurer_name": "Himalayan Insurance", "policy_number": "CAR-77",
        "sum_insured_npr_mn": "2500", "policy_expiry_date": "2027-07-15", "insurance_collateral_ref": collateral["id"]}}]})
    policy = (await db_session.execute(select(InsurancePolicy).where(InsurancePolicy.project_id == project.id))).scalar_one()
    assert policy.sum_insured_npr == D("2500000000") and str(policy.collateral_item_id) == collateral["id"]
    assert policy.valid_from_ad is None and policy.status == "active"

    with pytest.raises(FieldErrors) as raised:
        await write(db_session, project, groups={"insurance": [
            {"values": {"insurance_coverage_type": "EAR", "insurer_name": "X", "policy_number": "CAR-77",
                        "policy_expiry_date": "2027-01-01"}},
            {"values": {"insurance_coverage_type": "EAR", "insurer_name": "X", "policy_number": "EAR-1",
                        "insurance_collateral_ref": str(uuid.uuid4())}},
            {"id": str(uuid.uuid4()), "values": {"insurer_name": "Y"}}]})
    errors = raised.value.errors
    assert "already on file" in errors["insurance[0].policy_number"]
    assert "required" in errors["insurance[1].policy_expiry_date"]
    assert "not a collateral item" in errors["insurance[1].insurance_collateral_ref"]
    assert "not a row of this project" in errors["insurance[2]"]

    promoter = next(r for r in profile["groups"]["shareholders"] if r["values"]["shareholder_role"] == "promoter")
    await write(db_session, project, groups={"shareholders": [{"id": promoter["id"], "remove": True}]},
                as_of=date(2026, 12, 1))
    row = await db_session.get(ShareholdingHierarchy, uuid.UUID(promoter["id"]))
    assert row.is_current is False and row.effective_to_ad == date(2026, 12, 1)
    left = (await field_store.read_profile(db_session, project.id))["groups"]["shareholders"]
    assert [r["values"]["shareholder_name"] for r in left] == ["Public (IPO)"]
    gone = (await db_session.execute(select(FieldProvenance).where(FieldProvenance.entity_id == promoter["id"]))).all()
    assert gone == []


# ---------------------------------------------------------------- API

@pytest.fixture
async def api(db_session, registry):
    async def override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = override_get_db
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost") as client:
        yield client
    app.dependency_overrides.pop(get_db, None)


async def login(api, username):
    r = await api.post("/api/v1/auth/login", json={"username": username, "password": f"{username}123"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
async def people(api):
    return {name: await login(api, name) for name in ("maker", "approver", "admin", "admin2", "guest")}


async def propose(api, headers, entity_type, entity_id, changes):
    return await api.post("/api/v1/mutations/submit-with-justification", headers=headers, json={
        "entity_type": entity_type, "entity_id": entity_id, "action": "UPDATE", "changes": changes,
        "justification": REASON})


async def decide(api, headers, request_id):
    return await api.post("/api/v1/mutations/approve", headers=headers, json={"approval_request_id": request_id})


def request_id(response):
    assert response.status_code in (200, 201), response.text
    body = response.json()
    return body.get("approval_request_id") or body["data"]["approval_request_id"]


async def test_the_field_schema_lists_sections_in_order_with_their_choices(api, people):
    r = await api.get("/api/v1/field-schema?module=profile", headers=people["maker"])
    assert r.status_code == 200, r.text
    sections = r.json()["data"]
    assert [s["section"] for s in sections] == ["banner", "1", "2", "3", "4", "5", "6", "7", "8", "9"]
    fields = {f["field_key"]: f for s in sections for f in s["fields"]}
    district = fields["district"]
    assert district["option_parent_field"] == "province" and len(district["options"]) == 77
    assert {"code": "KASKI", "label_en": "Kaski", "label_np": None, "parent_code": "Province 4"} in district["options"]
    assert fields["cif_number"]["read_only"] is True and fields["gross_head_m"]["read_only"] is False
    assert fields["headrace_tunnel_length_m"]["condition"]["field"] == "conveyance_type"
    assert fields["collateral_value_npr_mn"]["repeating_group"] == "collateral"
    assert "storage" not in fields["gross_head_m"]  # where values live is the server's business

    assert (await api.get("/api/v1/field-schema", headers=people["guest"])).status_code == 403
    assert (await api.get("/api/v1/field-schema?include_inactive=true", headers=people["maker"])).status_code == 403
    assert (await api.get("/api/v1/field-schema?module=x", headers=people["maker"])).status_code == 422


async def test_an_administrator_changes_a_field_and_another_administrator_approves(api, db_session, people):
    assert (await propose(api, people["maker"], "FIELD_DEFINITION", "gross_head_m", {"label_en": "Head"})).status_code == 403

    rid = request_id(await propose(api, people["admin"], "FIELD_DEFINITION", "gross_head_m",
                                   {"label_en": "Gross head at design flow", "required": "accept", "max_value": "2000"}))
    assert (await decide(api, people["approver"], rid)).status_code == 200  # recommendation
    assert (await decide(api, people["approver"], rid)).status_code == 403  # final approval is an administrator's
    assert (await decide(api, people["admin2"], rid)).status_code == 200
    field = await db_session.get(FieldDefinition, "gross_head_m")
    await db_session.refresh(field)
    assert field.label_en == "Gross head at design flow" and field.required_rule == {"on": "accept"}
    assert field.max_value == D("2000") and field.is_customised is True and field.version == 2

    for changes, problem in (({"storage": "attr"}, "not a field"), ({"required": "row"}, "repeating section"),
                             ({"condition": {"field": "nope", "in": ["x"]}}, "no field"),
                             ({"pattern": "("}, "only a text field"), ({"min_value": "10", "max_value": "5"}, "above")):
        r = await propose(api, people["admin"], "FIELD_DEFINITION", "gross_head_m", changes)
        assert r.status_code in (400, 404, 422) and problem in r.text, (changes, r.text)


async def test_a_choice_is_added_under_its_group_by_change_request(api, db_session, people):
    refused = await propose(api, people["admin"], "FIELD_OPTION", "institution",
                            {"code": "Hydro Lending DFI", "label_en": "Hydro Lending DFI"})
    assert refused.status_code in (400, 422) and "parent_code" in refused.text
    unknown = await propose(api, people["admin"], "FIELD_OPTION", "no_such_list", {"code": "x", "label_en": "X"})
    assert unknown.status_code in (400, 404, 422)

    rid = request_id(await propose(api, people["admin"], "FIELD_OPTION", "institution",
                                   {"code": "Hydro Lending DFI", "label_en": "Hydro Lending DFI", "parent_code": "dfi"}))
    assert (await decide(api, people["approver"], rid)).status_code == 200
    assert (await decide(api, people["admin2"], rid)).status_code == 200
    option = (await db_session.execute(select(OptionListEntry).where(
        OptionListEntry.list_key == "institution", OptionListEntry.code == "Hydro Lending DFI"))).scalar_one()
    assert option.parent_code == "dfi" and option.is_customised is True


async def test_a_projects_profile_is_read_by_those_who_may_see_the_project(api, db_session, people, project):
    await write(db_session, project, {"gross_head_m": "312.5", "turbine_type": "francis"}, provider="consultant",
                channel="template_upload")
    r = await api.get(f"/api/v1/projects/{project.id}/profile", headers=people["admin"])
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["values"]["gross_head_m"] == "312.5" and data["values"]["district"] == "KASKI"
    assert data["provenance"]["gross_head_m"]["channel"] == "template_upload"
    consultant = data["completeness"]["by_provider"]["consultant"]
    assert consultant["filled"] >= 2 and consultant["verified"] == 0 and consultant["applicable"] > consultant["filled"]
    assert "project_type" in consultant["required_missing"]
    assert data["calculated"]["total_delay_months"] == 6

    # A maker sees only the projects they own; a guest no profile at all
    assert (await api.get(f"/api/v1/projects/{project.id}/profile", headers=people["maker"])).status_code == 404
    maker = (await db_session.execute(select(User).where(User.username == "maker"))).scalar_one()
    db_session.add(ProjectOwner(user_id=maker.id, project_id=project.id, ownership_type="direct"))
    await db_session.flush()
    assert (await api.get(f"/api/v1/projects/{project.id}/profile", headers=people["maker"])).status_code == 200
    assert (await api.get(f"/api/v1/projects/{project.id}/profile", headers=people["guest"])).status_code == 403


async def test_the_demo_profiles_fill_every_financed_project_once(db_session):
    from backend.scripts import seed_demo_profiles, seed_realistic_data

    await seed_realistic_data.seed(db_session, today=date(2026, 10, 1))
    await seed.install(db_session)
    filled = await seed_demo_profiles.seed(db_session)
    assert filled > 0
    assert await seed_demo_profiles.seed(db_session) == 0  # profile values exist: left alone
    financed = (await db_session.execute(select(LoanAccount.project_id))).scalars().first()
    profile = await field_store.read_profile(db_session, financed)
    assert profile["values"]["company_name"] and profile["values"]["turbine_type"]
    assert profile["groups"]["shareholders"] and profile["calculated"]["shareholding_total_pct"] == D("100.00")
    head = profile["values"]
    assert head["net_head_m"] is None or head["gross_head_m"] >= head["net_head_m"]


# ---------------------------------------------------------------- PROFILE change requests

async def owned_by_maker(db_session, project):
    maker = (await db_session.execute(select(User).where(User.username == "maker"))).scalar_one()
    db_session.add(ProjectOwner(user_id=maker.id, project_id=project.id, ownership_type="direct"))
    await db_session.flush()


async def test_profile_values_change_only_after_two_checks_and_count_as_verified(api, db_session, people, project):
    await owned_by_maker(db_session, project)
    await write(db_session, project, groups={"collateral": [{"values": {
        "collateral_type": "fixed_deposit", "collateral_value_npr_mn": "100"}}]})
    [deposit] = (await field_store.read_profile(db_session, project.id))["groups"]["collateral"]

    changes = {"gross_head_m": "312.5", "turbine_type": "francis", "conveyance_type": "combined",
               "headrace_tunnel_length_m": "4200",
               "collateral": [{"collateral_type": "mortgage_of_land_and_structures", "collateral_value_npr_mn": "3000"},
                              {"id": deposit["id"], "remove": True}],
               "source_reference": "Consultant's DPR revision 2", "as_of_ad": "2026-11-30"}
    r = await propose(api, people["maker"], "PROFILE", str(project.id), changes)
    rid = request_id(r)
    queue = (await api.get("/api/v1/mutations/approval-queue", headers=people["approver"])).json()["data"]["approvals"]
    item = next(a for a in queue if a["id"] == rid)
    assert item["entity_label"] == "Profile of Field Khola (FS-001)"
    assert item["previous_values"]["gross_head_m"] is None
    assert item["previous_values"]["collateral"][1]["collateral_value_npr_mn"] == "100"
    assert (await field_store.read_profile(db_session, project.id))["values"]["gross_head_m"] is None  # not yet

    assert (await decide(api, people["approver"], rid)).status_code == 200
    assert (await decide(api, people["admin"], rid)).status_code == 200
    profile = await field_store.read_profile(db_session, project.id)
    assert profile["values"]["gross_head_m"] == D("312.50") and profile["values"]["headrace_tunnel_length_m"] == D("4200.00")
    assert [r["values"]["collateral_type"] for r in profile["groups"]["collateral"]] == ["mortgage_of_land_and_structures"]
    p = profile["provenance"]["gross_head_m"]
    assert (p["provider"], p["channel"], p["status"], p["verified_by"], p["as_of_ad"]) == (
        "consultant", "bank_entry", "verified", "admin", date(2026, 11, 30))


@pytest.mark.parametrize("changes,problem", [
    ({"gross_head_m": "-1", "source_reference": "DPR"}, "at least 0"),
    ({"headrace_tunnel_length_m": "10", "source_reference": "DPR"}, "does not apply"),
    ({"gross_head_m": "300"}, "source_reference"),
    ({"source_reference": "DPR"}, "which profile fields"),
    ({"cif_number": "C-9", "source_reference": "Account opening form"}, "override"),
    ({"project_stage": "under_operation", "source_reference": "DPR"}, "stage change request"),
    ({"gross_head_m": "300", "as_of_ad": "2099-01-01", "source_reference": "DPR"}, "future"),
])
async def test_bad_profile_changes_are_refused_when_proposed(api, db_session, people, project, changes, problem):
    await owned_by_maker(db_session, project)
    r = await propose(api, people["maker"], "PROFILE", str(project.id), changes)
    assert r.status_code == 400 and problem in r.text, r.text


async def test_a_core_banking_value_keyed_by_hand_is_an_override_and_only_on_own_projects(api, db_session, people, project):
    assert (await propose(api, people["maker"], "PROFILE", str(project.id),
                          {"gross_head_m": "300", "source_reference": "DPR"})).status_code in (403, 404)
    await owned_by_maker(db_session, project)
    rid = request_id(await propose(api, people["maker"], "PROFILE", str(project.id), {
        "company_name": "Field Khola Hydropower Ltd", "pan_vat_number": "601234567", "override": True,
        "source_reference": "Company registration certificate"}))
    await decide(api, people["approver"], rid)
    assert (await decide(api, people["admin"], rid)).status_code == 200
    profile = await field_store.read_profile(db_session, project.id)
    assert profile["values"]["company_name"] == "Field Khola Hydropower Ltd"
    assert profile["provenance"]["pan_vat_number"]["status"] == "override"


async def test_the_schema_says_which_fields_a_change_request_may_set(api, people):
    sections = (await api.get("/api/v1/field-schema?module=profile", headers=people["maker"])).json()["data"]
    fields = {f["field_key"]: f for s in sections for f in s["fields"]}
    assert fields["gross_head_m"]["editable"] == "yes" and fields["gross_head_m"]["edit_note"] is None
    assert fields["cif_number"]["editable"] == "override"
    assert fields["project_stage"]["editable"] == "no" and "stage change request" in fields["project_stage"]["edit_note"]
    assert fields["loan_outstanding_npr"]["editable"] == "no"
    assert fields["power_density_w_m2"]["editable"] == "no"
