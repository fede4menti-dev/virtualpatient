"""Build kb/drafts/physiology_adult_reference.json from three open PMC articles.

The values are extracted by code from the articles' JATS XML (PubMed Central efetch), not
retyped, so a verifier can re-run this script and diff the output. Download the inputs with:

    curl -o schlender.xml "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=5107207&rettype=xml"
    curl -o hurtado.xml   "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=3859249&rettype=xml"
    curl -o wayson.xml    "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi?db=pmc&id=6343858&rettype=xml"
    python -I kb/scripts/build_reference_physiology.py schlender.xml hurtado.xml wayson.xml OUT.json

Sources:
* Schlender et al. 2016 (PMC5107207), Tables 2 and 3: organ masses (including blood
  content), organ blood flows, cardiac index, body weight and height by sex for ages 30 to
  100. The age-30 values derive from the ICRP reference man (table footnotes).
* Hurtado et al. 2012 (PMC3859249), Tables 2 (male) and 3 (female): tissue densities
  (ICRU 46) used to convert organ masses to volumes.
* Wayson et al. 2018 (PMC6343858), Table 2: blood in the aorta and large arteries and in the
  large veins, % of total blood volume (from ICRP Publication 89, section 7.7.2), used to split
  the blood pools between the arterial and venous compartments.
"""

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

AGES = ("30", "40", "50", "60", "70", "80", "90", "100")
SEXES = {"Female": "female", "Male": "male"}

MASS_ROWS = {
    "Blood pools": "blood_pools",
    "Bone": "bone",
    "Brain": "brain",
    "Fat": "adipose",
    "Gonads": "gonads",
    "Heart": "heart",
    "Kidney": "kidney",
    "Liver": "liver",
    "Lung": "lung",
    "Muscle": "muscle",
    "Pancreas": "pancreas",
    "Skin": "skin",
    "Spleen": "spleen",
}
FLOW_ROWS = {
    "Adipose": "adipose",
    "Cerebral": "brain",
    "Gonads": "gonads",
    "Myocardial": "heart",
    "Renal": "kidney",
    "Splanchnic": "splanchnic",
    "Hepatic": "liver_arterial",
    "Muscle": "muscle",
    "Skeleton": "bone",
    "Skin": "skin",
}
GI_FOOTNOTE = {"female": "1274.5", "male": "1304.8"}
"""Schlender Table 2 footnote a, checked against the parsed footnote text below."""

# Hurtado rows -> density record name, per sex table. Lung uses the ICRU-46 average soft
# tissue row: the phantom's own lung density (0.38) includes air (see note on the record).
DENSITY_ROWS = {
    "Liver": "liver",
    "Kidneys (Cortex+Medulla)": "kidney",
    "Heart - wall": "heart",
    "Brain": "brain",
    "Spleen": "spleen",
    "Pancreas": "pancreas",
    "Small Intestine - wall": "gi_wall",
    "Skeletal Muscle": "muscle",
    "Separable Fat": "adipose",
    "Skin": "skin",
    "Bone Tissues": "bone",
    "Blood (large vessels) f": "blood",
}
GONAD_ROW = {"male": "Testes (2)", "female": "Ovaries (2)"}
SOFT_TISSUE_ROW = {"male": "Salivary glands", "female": "Pancreas"}
"""A row whose comment is 'ICRU-46 ave soft tissue' in each sex's table (checked below)."""


DENSITY_COLS = 3  # row, density, comment
BLOOD_COLS = 3  # region, adult male, adult female


def _txt(e: ET.Element) -> str:
    return " ".join("".join(e.itertext()).split())


def _table(root: ET.Element, table_id: str) -> tuple[list[list[str]], str]:
    for tw in root.iter("table-wrap"):
        if tw.get("id") == table_id:
            rows = [[_txt(c) for c in tr] for tr in tw.iter("tr")]
            foot = tw.find("table-wrap-foot")
            return rows, _txt(foot) if foot is not None else ""
    raise KeyError(table_id)


def _sexed_rows(rows: list[list[str]]) -> dict[tuple[str, str], list[str]]:
    """Schlender tables: a labelled female row followed by an unlabelled male row."""
    out: dict[tuple[str, str], list[str]] = {}
    label = ""
    for r in rows:
        if len(r) == len(AGES) + 2:
            label = r[0]
            out[(label, r[1])] = r[2:]
        elif len(r) == len(AGES) + 1 and r[0] in SEXES:
            out[(label, r[0])] = r[1:]
    return out


def _clean(label: str) -> str:
    # Footnote markers are appended letters in the parsed text ("Blood poolsb", "Splanchnica").
    for full in (*MASS_ROWS, *FLOW_ROWS):
        if label.startswith(full) and len(label) - len(full) <= 1:
            return full
    return label


def _num(s: str) -> str:
    return s.replace(",", "")


def _record(key: str, value: str, unit: str, dim: str, **kw: object) -> dict[str, object]:
    return {
        "key": key,
        "value": value,
        "unit": unit,
        "dimension": dim,
        "check": "primary_text",
        **kw,
    }


def schlender(root: ET.Element) -> list[dict[str, object]]:
    t2, foot2 = _table(root, "Tab2")
    t3, foot3 = _table(root, "Tab3")
    if t2[1][: len(AGES)] != ["30c", *AGES[1:]] or t3[1][: len(AGES)] != ["30b", *AGES[1:]]:
        raise ValueError("unexpected age header in Schlender tables")
    for sex, gi in GI_FOOTNOTE.items():
        if f"{sex}s ({gi} g)" not in foot2:
            raise ValueError(f"GI footnote for {sex} not found as expected: {foot2!r}")
    m = {(_clean(k[0]), k[1]): v for k, v in _sexed_rows(t2).items()}
    f = {(_clean(k[0]), k[1]): v for k, v in _sexed_rows(t3).items()}
    recs: list[dict[str, object]] = []
    for sex_label, sex in SEXES.items():
        for i, age in enumerate(AGES):
            ref = f"ref_{sex}_{age}y"
            pop = {
                "sex": sex,
                "age_years": age,
                "health": "healthy",
                "ancestry": "European (North American and Australian data added where sparse)",
                "scope": "PBPK reference individual; the source interpolates linearly between "
                "its 10-year bins",
            }
            icrp = (
                " Age-30 values derive from the ICRP reference man (table footnote)."
                if age == "30"
                else ""
            )
            base = {"population": pop, "source": "schlender_2016"}
            recs.append(
                _record(
                    f"{ref}.body_weight",
                    _num(m[("Body weight, kg", sex_label)][i]),
                    "kg",
                    "[mass]",
                    entity_type="population",
                    dosing_critical=False,
                    source_locator=f"Table 2, row 'Body weight, kg', {sex_label}, age {age}",
                    **base,
                )
            )
            recs.append(
                _record(
                    f"{ref}.height",
                    _num(m[("Height, cm", sex_label)][i]),
                    "cm",
                    "[length]",
                    entity_type="population",
                    dosing_critical=False,
                    source_locator=f"Table 2, row 'Height, cm', {sex_label}, age {age}",
                    **base,
                )
            )
            for row, name in MASS_ROWS.items():
                recs.append(
                    _record(
                        f"{ref}.mass_{name}",
                        _num(m[(row, sex_label)][i]),
                        "g",
                        "[mass]",
                        entity_type="organ",
                        dosing_critical=True,
                        source_locator=f"Table 2, row '{row}', {sex_label}, age {age}",
                        note=(
                            "Organ mass including its blood content."
                            if name != "blood_pools"
                            else "Arterial and venous blood plus blood in the portal vein "
                            "(table footnote b): blood outside the organs."
                        )
                        + icrp,
                        **base,
                    )
                )
            recs.append(
                _record(
                    f"{ref}.mass_gi",
                    GI_FOOTNOTE[sex],
                    "g",
                    "[mass]",
                    entity_type="organ",
                    dosing_critical=True,
                    source_locator=(
                        "Table 2, footnote a: GI organ mass kept constant over 30 to 100 years"
                    ),
                    note="Gastrointestinal organs; the source holds this constant over age." + icrp,
                    **base,
                )
            )
            for row, name in FLOW_ROWS.items():
                note = {
                    "splanchnic": "Combines gastrointestinal, pancreatic and splenic flow; "
                    "describes portal flow (table footnote a).",
                    "liver_arterial": "Hepatic arterial flow; total liver flow is this plus the "
                    "splanchnic (portal) flow.",
                }.get(name, "Organ blood flow.")
                recs.append(
                    _record(
                        f"{ref}.flow_{name}",
                        _num(f[(row, sex_label)][i]),
                        "mL/min",
                        "[length] ** 3 / [time]",
                        entity_type="organ",
                        dosing_critical=True,
                        source_locator=f"Table 3, row '{row}', {sex_label}, age {age}",
                        note=note + icrp,
                        **base,
                    )
                )
            recs.append(
                _record(
                    f"{ref}.cardiac_index",
                    _num(f[("Cardiac index, L/m2", sex_label)][i]),
                    "L/min/m**2",
                    "[length] / [time]",
                    entity_type="population",
                    dosing_critical=False,
                    source_locator=f"Table 3, row 'Cardiac index', {sex_label}, age {age}",
                    note="The table header prints the unit as 'L/m2'. Recorded as L/min/m² because "
                    "cardiac index is cardiac output per body surface area, and the sum of the "
                    "organ flows equals cardiac index x BSA (Mosteller) within 1.1% at every age "
                    "and sex. Used only as a consistency check; verifier to confirm the unit.",
                    **base,
                )
            )
    if "Splanchnic" not in foot3 and "splanchnic" not in foot3:
        raise ValueError("Schlender Table 3 footnote changed")
    return recs


def hurtado(root: ET.Element) -> list[dict[str, object]]:
    recs: list[dict[str, object]] = []
    for sex, tid in (("male", "T2"), ("female", "T3")):
        rows, _ = _table(root, tid)
        by = {r[0]: r for r in rows if len(r) >= DENSITY_COLS}
        wanted = {**DENSITY_ROWS, GONAD_ROW[sex]: "gonads"}
        for row, name in wanted.items():
            r = by[row]
            recs.append(
                _record(
                    f"density_{sex}.{name}",
                    r[1],
                    "g/cm**3",
                    "[mass] / [length] ** 3",
                    entity_type="tissue",
                    dosing_critical=True,
                    population={
                        "sex": sex,
                        "age": "adult",
                        "scope": "reference adult (ICRP 89) phantom tissue density",
                    },
                    source="hurtado_2012",
                    source_locator=(
                        f"Table {tid[1]}, row '{row}', column 'Density (g/cm3)', comment '{r[2]}'"
                    ),
                    note="Converts the organ mass to volume: V = mass / density.",
                )
            )
        soft = by[SOFT_TISSUE_ROW[sex]]
        if soft[2] != "ICRU-46 ave soft tissue":
            raise ValueError(f"{SOFT_TISSUE_ROW[sex]!r} is not the ICRU-46 average soft tissue row")
        recs.append(
            _record(
                f"density_{sex}.lung_tissue",
                soft[1],
                "g/cm**3",
                "[mass] / [length] ** 3",
                entity_type="tissue",
                dosing_critical=True,
                population={
                    "sex": sex,
                    "age": "adult",
                    "scope": "reference adult (ICRP 89) phantom tissue density",
                },
                source="hurtado_2012",
                source_locator=(
                    f"Table {tid[1]}, row '{SOFT_TISSUE_ROW[sex]}', "
                    "comment 'ICRU-46 ave soft tissue'"
                ),
                note="ASSUMPTION (MODEL_ASSUMPTIONS A-0021): lung tissue is given the ICRU-46 "
                "average "
                "soft-tissue density. The phantom's own lung density (0.38 g/cm3) includes air, "
                "which is not part of the drug distribution volume.",
            )
        )
    return recs


def wayson(root: ET.Element) -> list[dict[str, object]]:
    rows, foot = _table(root, "T2")
    if "ICRP Publication 89, Section 7.7.2" not in foot:
        raise ValueError("Wayson Table 2 footnote changed")
    by = {r[0]: r for r in rows if len(r) == BLOOD_COLS}
    recs: list[dict[str, object]] = []
    for row, name in (
        ("Aorta and Large Arteries", "large_arteries"),
        ("Large Veins", "large_veins"),
    ):
        for col, sex in ((1, "male"), (2, "female")):
            recs.append(
                _record(
                    f"blood_distribution_{sex}.{name}",
                    by[row][col],
                    "percent",
                    "[]",
                    entity_type="population",
                    dosing_critical=True,
                    population={"sex": sex, "age": "adult", "scope": "ICRP reference adult"},
                    source="wayson_2018",
                    source_locator=(
                        f"Table 2, row '{row}', column 'Adult {sex.title()}' "
                        "(source: ICRP 89 section 7.7.2)"
                    ),
                    note="% of total blood volume. Used for the arterial share of the blood pools: "
                    "large arteries / (large arteries + large veins) (MODEL_ASSUMPTIONS A-0022).",
                )
            )
    return recs


SOURCES = [
    {
        "key": "schlender_2016",
        "kind": "doi",
        "identifier": "10.1007/s40262-016-0422-3",
        "pmid": "27351180",
        "title": "Development of a Whole-Body Physiologically Based Pharmacokinetic Approach "
        "to Assess the "
        "Pharmacokinetics of Drugs in Elderly Individuals",
        "year": 2016,
        "url": "https://doi.org/10.1007/s40262-016-0422-3",
        "full_text_access": "PMC5107207 (open access, CC BY-NC 4.0: commercial use needs "
        "legal review); "
        "JATS XML parsed by kb/scripts/build_reference_physiology.py",
    },
    {
        "key": "hurtado_2012",
        "kind": "doi",
        "identifier": "10.1097/HP.0b013e318235163f",
        "pmid": "22315022",
        "title": "Hybrid Computational Phantoms Representing the Reference Adult Male and "
        "Adult Female: "
        "Construction and Applications for Retrospective Dosimetry",
        "year": 2012,
        "url": "https://doi.org/10.1097/HP.0b013e318235163f",
        "full_text_access": "PMC3859249 (NIH author manuscript; text mining and fair use); "
        "JATS XML parsed by kb/scripts/build_reference_physiology.py",
    },
    {
        "key": "wayson_2018",
        "kind": "doi",
        "identifier": "10.1088/1361-6560/aad313",
        "pmid": "29999494",
        "title": "Suggested reference values for regional blood volumes in children and "
        "adolescents",
        "year": 2018,
        "url": "https://doi.org/10.1088/1361-6560/aad313",
        "full_text_access": "PMC6343858 (NIH author manuscript; text mining and fair use); "
        "JATS XML parsed by kb/scripts/build_reference_physiology.py",
    },
]


def main() -> None:
    s_xml, h_xml, w_xml, out = (Path(a) for a in sys.argv[1:5])
    recs = [
        *schlender(ET.parse(s_xml).getroot()),  # noqa: S314
        *hurtado(ET.parse(h_xml).getroot()),  # noqa: S314
        *wayson(ET.parse(w_xml).getroot()),  # noqa: S314
    ]
    bundle = {
        "bundle_id": "physiology_adult_reference",
        "extracted_by": "claude-assisted-draft",
        "extraction_method": "assisted",
        "sources": SOURCES,
        "records": recs,
    }
    out.write_text(json.dumps(bundle, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(recs)} records -> {out}")


if __name__ == "__main__":
    main()
