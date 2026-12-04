"""Give each financed demo project a synthetic profile, so the Profile tab shows what the bank's fields look like.

Everything is invented and written through the field store, so the values carry provenance as real ones would:
company details as if fetched from the core banking system, technical data from the consultant, licences,
PPA, ownership and insurance from the developer, ratings and financing from the bank. Some projects are
complete and verified, others half-filled, so completeness and gaps show. Deterministic: the same projects
get the same values every time. Nothing comes from the bank.

Run after seed_realistic_data and seed_field_registry (the demo reset runs it automatically):
    python -m backend.scripts.seed_demo_profiles
"""

import asyncio
import random
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.app.models.field_registry import FieldProvenance, OptionListEntry
from backend.app.models.financial import LoanAccount
from backend.app.models.project import Project, RCODEvent
from backend.app.services import field_store

SEED = 20261202
ACTOR = "seed_demo_profiles"
TODAY = date(2026, 11, 30)
# Invented names only: no real insurer, contractor or rating agency appears in demo data
INSURERS = ["Himal Shield Insurance", "Annapurna Cover Insurance", "Trishul General Insurance", "Kanchan Assurance"]
EPC = ["Rapti Builders", "Seti Infra Construction", "Gandaki Tunnel Works", "Dudh Koshi Civil Works"]


def _d(days_back: int) -> str:
    return (TODAY - timedelta(days=days_back)).isoformat()


async def _codes(db: AsyncSession, list_key: str) -> List[str]:
    return list((await db.execute(select(OptionListEntry.code).where(
        OptionListEntry.list_key == list_key, OptionListEntry.is_active.is_(True))
        .order_by(OptionListEntry.sort_order))).scalars())


async def seed(db: AsyncSession) -> int:
    """Fill the demo profiles. Returns how many projects got one; 0 when any profile value already exists."""
    if (await db.execute(select(FieldProvenance.id).limit(1))).first():
        return 0
    if not await _codes(db, "turbine_type"):
        return 0  # the field registry is not loaded
    rng = random.Random(SEED)
    lists = {key: await _codes(db, key) for key in (
        "delay_reason", "delay_attributable_to", "collateral_type", "cost_overrun_reason", "institution")}
    projects = list((await db.execute(
        select(Project).join(LoanAccount, LoanAccount.project_id == Project.id)
        .order_by(Project.project_code))).scalars().unique())
    with_rcod = set((await db.execute(select(RCODEvent.project_id))).scalars())
    done = 0
    for index, project in enumerate(projects):
        level = (index % 4)  # 0: complete and verified ... 3: barely started
        mw = Decimal(project.installed_capacity_mw)
        operating = project.project_stage == "operation"
        name = project.name_en.replace(" Hydropower Project", "").replace(" HEP", "")
        verified = level == 0

        async def put(values: Dict[str, Any], provider: str, channel: str, groups=None, **kw):
            values = {k: v for k, v in values.items() if v is not None}
            await field_store.write(db, project.id, values, groups, actor=ACTOR, provider=provider, channel=channel,
                                    as_of=TODAY, verified=kw.get("verified", verified))

        # Section 1, 5, 7 from the core banking system (as a fetch by CIF would bring them)
        await put({
            "company_name": f"{name} Hydropower Ltd", "cif_number": f"DEMO{100000 + index * 37}",
            "registration_number": f"{rng.randint(100, 999)}/{rng.randint(65, 79)}/{rng.randint(66, 80)}",
            "date_of_incorporation": _d(rng.randint(2500, 5000)), "pan_vat_number": str(rng.randint(300000000, 699999999)),
            "external_rating": rng.choice(["BBB", "BBB+", "BBB-", None]),
            "total_debt_npr_mn": None,
        }, "bank", "cbs_sync", verified=True)

        discharge = (mw * Decimal(rng.uniform(0.25, 0.6))).quantize(Decimal("0.01"))
        conveyance = rng.choice(["underground_tunnel", "combined", "combined", "surface_penstock"])
        tunnel = conveyance in ("underground_tunnel", "combined")
        penstock = conveyance in ("surface_penstock", "combined")
        stored = (await field_store.read_profile(db, project.id))["values"].get("net_head_m")
        gross = (Decimal(stored) / Decimal("0.95")).quantize(Decimal("1")) if stored else Decimal(rng.randint(80, 700))
        surge = tunnel and rng.random() < 0.8
        consultant = {
            "project_type": "storage" if "Kulekhani" in project.name_en else rng.choice(
                ["run_of_river", "run_of_river", "peaking_run_of_river"]),
            "design_discharge_m3s": str(discharge), "gross_head_m": str(gross),
            "net_head_m": str((gross * Decimal("0.95")).quantize(Decimal("0.01"))),
            "turbine_type": "pelton" if gross > 350 else "francis",
            "design_energy_gwh": str((mw * Decimal(rng.uniform(5.2, 6.4))).quantize(Decimal("0.01"))),
            "river_water_source": f"{name.split()[0]} Khola", "watershed_basin": rng.choice(
                ["Koshi", "Gandaki", "Karnali", "Mahakali"]),
            "number_of_units": str(2 if mw < 30 else 3), "transmission_voltage_kv": rng.choice(["33", "132", "132", "220"]),
            "conveyance_type": conveyance,
            "headrace_tunnel_length_m": str(rng.randint(1200, 8000)) if tunnel else None,
            "headrace_tunnel_diameter_m": str(Decimal(rng.randint(28, 52)) / 10) if tunnel else None,
            "penstock_length_m": str(rng.randint(300, 1600)) if penstock else None,
            "penstock_material": "steel" if penstock else None,
            "surge_shaft_present": surge, "surge_shaft_height_m": str(rng.randint(30, 90)) if surge else None,
            "underground_powerhouse": rng.random() < 0.2,
            "elevation_masl": f"Headworks {rng.randint(900, 2400)} masl; powerhouse {rng.randint(500, 1400)} masl",
            "latitude_n": f"{rng.uniform(27.3, 29.6):.4f}", "longitude_e": f"{rng.uniform(81.0, 88.0):.4f}",
            "road_accessibility": rng.choice(["All-season road to the powerhouse", "8 km earthen road, closed in monsoon",
                                              "Black-topped road to headworks"]),
            "construction_progress_pct": "100" if operating else str(rng.randint(15, 92)),
            "iee_eia_status": "approved_eia" if mw > 50 else "approved_iee",
            "iee_eia_approval_date": _d(rng.randint(2200, 3600)),
            "env_social_risk_rating": rng.choice(["low", "medium", "medium", "high"]),
            "original_project_cost_npr_mn": str((mw * Decimal(rng.randint(170, 210))).quantize(Decimal("1"))),
        }
        if level >= 2:  # the consultant's return is still partial
            for key in ("design_energy_gwh", "watershed_basin", "road_accessibility", "elevation_masl",
                        "iee_eia_approval_date"):
                consultant.pop(key)
        if level == 3:
            for key in ("transmission_voltage_kv", "number_of_units", "latitude_n", "longitude_e"):
                consultant.pop(key)
        await put(consultant, "consultant", "template_upload")

        signed = rng.randint(1800, 3200)
        developer = {
            "registration_entity": rng.choice(["public_limited", "public_limited", "private_limited"]),
            "registered_office_address": f"{rng.choice(['Baneshwor', 'Kamaladi', 'Lazimpat', 'Pokhara-8'])}, "
                                         f"{rng.choice(['Kathmandu', 'Kaski', 'Lalitpur'])}",
            "contact_person_name": rng.choice(["Ram Shrestha", "Sita Gurung", "Hari Thapa", "Maya Rai"]),
            "contact_person_designation": "Chief Executive Officer",
            "email_address": f"info@{name.split()[0].lower()}hydro.com.np",
            "contact_number": f"+977-1-{rng.randint(4000000, 5999999)}",
            "ward_no": str(rng.randint(1, 12)), "tole_street": rng.choice(["Bazaar", "Thulo Gaun", "Dobhan", None]),
            "generation_license_number": f"DoED/GL/{rng.randint(70, 81)}/{rng.randint(100, 999)}",
            "generation_license_issue_date": _d(signed + 400), "generation_license_expiry_date": _d(signed + 400 - 35 * 365),
            "issuing_authority": "DoED",
            "forest_land_use_approval": rng.choice(["obtained", "obtained", "pending"]),
            "water_use_right_clearance": "obtained", "local_level_recommendation": "obtained",
            "pollution_control_certificate": rng.choice(["obtained", "not_required"]),
            "ppa_offtaker": "NEA", "ppa_status": "active", "ppa_signing_date": _d(signed),
            "ppa_duration_years": "30", "ppa_tariff_wet_npr_kwh": "4.80", "ppa_tariff_dry_npr_kwh": "8.40",
            "financial_closure_date": None, "construction_start_date": _d(rng.randint(900, 1800)),
            "acod": None,
            "epc_contractor_name": rng.choice(EPC), "om_contractor_name": rng.choice(EPC) if operating else None,
            "ceo_md_name": rng.choice(["Bishnu Adhikari", "Gita Karki", "Suresh Pandey", "Anita Lama"]),
            "cfo_name_contact": rng.choice(["Rajan KC, +977-9851012345", "Nirmala Joshi, +977-9841023456"]),
            "promoter_pct": "70", "ipo_public_pct": "30", "government_stake_pct": "0",
        }
        if rng.random() < 0.4:
            revised = Decimal(consultant["original_project_cost_npr_mn"]) * Decimal(rng.uniform(1.05, 1.35))
            developer["revised_project_cost_npr_mn"] = str(revised.quantize(Decimal("1")))
            developer["cost_overrun_reason"] = rng.choice(lists["cost_overrun_reason"])
        cost = Decimal(developer.get("revised_project_cost_npr_mn") or consultant["original_project_cost_npr_mn"])
        developer["total_equity_npr_mn"] = str((cost * Decimal("0.3")).quantize(Decimal("1")))
        if level == 3:
            for key in ("ppa_tariff_dry_npr_kwh", "ppa_duration_years", "cfo_name_contact", "contact_number",
                        "pollution_control_certificate", "water_use_right_clearance", "local_level_recommendation"):
                developer.pop(key)
        await put(developer, "developer", "template_upload")
        await put({"total_debt_npr_mn": str((cost * Decimal("0.7")).quantize(Decimal("1")))}, "bank", "cbs_sync",
                  verified=True)

        bank = {"lead_bank": None, "last_kyc_update_date": _d(rng.randint(30, 400)),
                "financial_closure_date": _d(rng.randint(1500, 2200))}
        if project.id in with_rcod:
            bank["delay_reason"] = rng.choice(lists["delay_reason"])
            bank["delay_attributable_to"] = rng.choice(lists["delay_attributable_to"])
        await put(bank, "bank", "bank_entry")

        shares = [("Promoter Group", "promoter", "51"), ("Institutional Investors", "shareholder", "19"),
                  ("General Public (IPO)", "shareholder", "30")]
        groups = {
            "shareholders": [{"values": {"shareholder_name": n, "shareholder_role": r, "shareholding_pct": p}}
                             for n, r, p in shares],
            "collateral": [
                {"values": {"collateral_type": "mortgage_of_land_and_structures",
                            "collateral_description": "Project land and civil structures",
                            "collateral_value_npr_mn": str((cost * Decimal("0.55")).quantize(Decimal("1"))),
                            "collateral_valuation_date": _d(rng.randint(60, 500))}},
                {"values": {"collateral_type": "hypothecation_of_plant_and_machinery",
                            "collateral_description": "Turbines, generators and switchyard",
                            "collateral_value_npr_mn": str((cost * Decimal("0.3")).quantize(Decimal("1"))),
                            "collateral_valuation_date": _d(rng.randint(60, 500))}},
            ],
        }
        if level < 3:
            existing = (await field_store.read_profile(db, project.id))["groups"]
            groups = {name: rows for name, rows in groups.items() if not existing[name]}  # keep what the seed has
            if groups:
                await put({}, "developer", "template_upload", groups=groups)
            profile = await field_store.read_profile(db, project.id)
            if profile["groups"]["insurance"] or not profile["groups"]["collateral"]:
                done += 1
                continue
            land = profile["groups"]["collateral"][0]["id"]
            policies = [{"values": {
                "insurance_coverage_type": "operational_all_risk" if operating else "CAR",
                "insurance_collateral_ref": land, "insurer_name": rng.choice(INSURERS),
                "policy_number": f"{'OAR' if operating else 'CAR'}-{project.project_code}-{rng.randint(10, 99)}",
                "sum_insured_npr_mn": str((cost * Decimal("0.8")).quantize(Decimal("1"))),
                "policy_expiry_date": (TODAY + timedelta(days=rng.randint(-20, 300))).isoformat()}}]
            await put({}, "developer", "template_upload", groups={"insurance": policies})
        done += 1
    await db.flush()
    return done


async def main() -> int:
    from backend.app.database import engine
    from backend.app.services.demo_reset import holds_bank_data

    async with AsyncSession(engine, expire_on_commit=False) as session:
        if await holds_bank_data(session):
            raise SystemExit("This database holds data loaded from the bank; demo profiles are not added to it")
        count = await seed(session)
        await session.commit()
    return count


if __name__ == "__main__":
    print(f"Filled the profile of {asyncio.run(main())} demo projects")
