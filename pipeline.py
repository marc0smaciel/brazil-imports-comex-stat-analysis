# -*- coding: utf-8 -*-
"""
Pipeline ETL — Brazil Imports Analysis (Comex Stat / MDIC)
============================================================
Extract : Official Comex Stat API (api-comexstat.mdic.gov.br), flow = import,
          NCM chapter 85 (electrical machinery & electronics), 2021-2025.
Transform: tidy tables by (year, country, state), (year, transport mode),
          (year, NCM code) and (year, transport mode, NCM code), plus two
          combined series that fix SH2022 code breaks (solar panels and
          telephone parts — see notes below).
Load    : SQLite database + CSV/XLSX tidy files in ./dados

Run:  python3 pipeline.py
Data source: Comex Stat — Ministério do Desenvolvimento, Indústria,
             Comércio e Serviços (MDIC), Brazil. Public official data.
"""
import json
import sqlite3
import urllib.request
from pathlib import Path

import pandas as pd

BASE = Path(__file__).parent
DADOS = BASE / "dados"
API = "https://api-comexstat.mdic.gov.br/general?language=pt"
PERIOD = {"from": "2021-01", "to": "2025-12"}
CHAPTER = 85

# Solar panels (photovoltaic cells assembled in modules or panels) changed
# NCM code in the SH2022 revision: until 2021 they were classified under
# 85414032; from 2022 under 85414300 (both codes coexist in the 2022
# transition year). A 2021-2025 series for "solar panels" must SUM both.
SOLAR_CODES = ["85414300", "85414032"]  # API returns coNcm as string

# Telephone parts had the same kind of SH2022 code break: until 2021 the
# bulk of phone parts was classified under 85177099; from 2022 the successor
# code is 85177900. A 2021-2025 series for "telephone parts" must SUM both.
TEL_PARTS_CODES = ["85177900", "85177099"]

# The Comex Stat API still returns the PRE-SH2022 description text for
# 85249100 ("Outros suportes gravados, para reprodução de fenômeno
# diferente de som ou imagem" — the old recorded-media heading). In the
# SH2022 revision, heading 8524 was redefined as flat panel display
# modules and 8524.91 covers liquid crystal display (LCD) modules, which
# is also consistent with the data (the code only appears from 2022 on).
# The tidy outputs therefore use the SH2022 label below; the raw API
# JSONs in ./dados keep the original text for audit.
NCM_LABEL_OVERRIDES = {
    "85249100": "Módulos de tela plana de cristal líquido (LCD)",
}


def fetch(details, name):
    """POST to the Comex Stat API and cache the raw JSON."""
    payload = {
        "flow": "import",
        "monthDetail": False,
        "period": PERIOD,
        "filters": [{"filter": "chapter", "values": [CHAPTER]}],
        "details": details,
        "metrics": ["metricFOB", "metricKG"],
    }
    req = urllib.request.Request(
        API,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    (DADOS / f"raw_{name}.json").write_text(
        json.dumps(data, ensure_ascii=False), encoding="utf-8"
    )
    return pd.DataFrame(data["data"]["list"])


def main():
    DADOS.mkdir(exist_ok=True)

    # ---- Extract ------------------------------------------------------
    df_pais_uf = fetch(["country", "state"], "pais_uf")
    df_via = fetch(["via"], "via")
    df_ncm = fetch(["ncm"], "ncm")
    df_via_ncm = fetch(["via", "ncm"], "via_ncm")

    # ---- Transform ----------------------------------------------------
    for df in (df_pais_uf, df_via, df_ncm, df_via_ncm):
        df["year"] = df["year"].astype(int)
        df["metricFOB"] = df["metricFOB"].astype(float)
        df["metricKG"] = df["metricKG"].astype(float)
    for df in (df_ncm, df_via_ncm):
        df["coNcm"] = df["coNcm"].astype(str).str.zfill(8)

    pais_uf = df_pais_uf.rename(
        columns={"country": "pais_origem", "state": "uf", "metricFOB": "fob_usd", "metricKG": "peso_kg"}
    )[["year", "pais_origem", "uf", "fob_usd", "peso_kg"]]

    via = df_via.rename(
        columns={"via": "via_transporte", "metricFOB": "fob_usd", "metricKG": "peso_kg"}
    )[["year", "via_transporte", "fob_usd", "peso_kg"]]

    ncm = df_ncm.rename(
        columns={"coNcm": "ncm_codigo", "ncm": "ncm_descricao", "metricFOB": "fob_usd", "metricKG": "peso_kg"}
    )[["year", "ncm_codigo", "ncm_descricao", "fob_usd", "peso_kg"]]

    via_ncm = df_via_ncm.rename(
        columns={"via": "via_transporte", "coNcm": "ncm_codigo", "ncm": "ncm_descricao",
                 "metricFOB": "fob_usd", "metricKG": "peso_kg"}
    )[["year", "via_transporte", "ncm_codigo", "ncm_descricao", "fob_usd", "peso_kg"]]

    # SH2022 label overrides (see NCM_LABEL_OVERRIDES note above)
    for df in (ncm, via_ncm):
        mask = df["ncm_codigo"].isin(NCM_LABEL_OVERRIDES)
        df.loc[mask, "ncm_descricao"] = df.loc[mask, "ncm_codigo"].map(NCM_LABEL_OVERRIDES)

    # Consistency check: the four extractions are different breakdowns of
    # the SAME universe (chapter 85 imports, 2021-2025), so their FOB and
    # weight totals must coincide.
    totais_fob = [t["fob_usd"].sum() for t in (pais_uf, via, ncm, via_ncm)]
    totais_kg = [t["peso_kg"].sum() for t in (pais_uf, via, ncm, via_ncm)]
    assert max(totais_fob) - min(totais_fob) < 1.0, f"Totais FOB divergem: {totais_fob}"
    assert max(totais_kg) - min(totais_kg) < 1.0, f"Totais de peso divergem: {totais_kg}"

    # Combined solar-panel series: SH2022 code break (85414032 -> 85414300)
    paineis_solares = (
        ncm[ncm["ncm_codigo"].isin(SOLAR_CODES)]
        .groupby("year", as_index=False)[["fob_usd", "peso_kg"]]
        .sum()
    )
    paineis_solares.insert(1, "serie", "paineis_solares_85414300+85414032")

    # Combined telephone-parts series: SH2022 code break (85177099 -> 85177900)
    partes_telefonia = (
        ncm[ncm["ncm_codigo"].isin(TEL_PARTS_CODES)]
        .groupby("year", as_index=False)[["fob_usd", "peso_kg"]]
        .sum()
    )
    partes_telefonia.insert(1, "serie", "partes_telefonia_85177900+85177099")

    # ---- Load ---------------------------------------------------------
    pais_uf.to_csv(DADOS / "importacoes_cap85_pais_uf.csv", index=False)
    via.to_csv(DADOS / "importacoes_cap85_via.csv", index=False)
    ncm.to_csv(DADOS / "importacoes_cap85_ncm.csv", index=False)
    via_ncm.to_csv(DADOS / "importacoes_cap85_via_ncm.csv", index=False)
    paineis_solares.to_csv(DADOS / "importacoes_cap85_paineis_solares.csv", index=False)
    partes_telefonia.to_csv(DADOS / "importacoes_cap85_partes_telefonia.csv", index=False)
    with pd.ExcelWriter(DADOS / "base_importacoes_cap85.xlsx") as xw:
        pais_uf.to_excel(xw, sheet_name="pais_uf", index=False)
        via.to_excel(xw, sheet_name="via", index=False)
        ncm.to_excel(xw, sheet_name="ncm", index=False)
        via_ncm.to_excel(xw, sheet_name="via_ncm", index=False)
        paineis_solares.to_excel(xw, sheet_name="paineis_solares", index=False)
        partes_telefonia.to_excel(xw, sheet_name="partes_telefonia", index=False)

    db = BASE / "comex_stat_cap85.db"
    if db.exists():
        db.unlink()
    con = sqlite3.connect(db)
    pais_uf.to_sql("imp_pais_uf", con, index=False)
    via.to_sql("imp_via", con, index=False)
    ncm.to_sql("imp_ncm", con, index=False)
    via_ncm.to_sql("imp_via_ncm", con, index=False)
    paineis_solares.to_sql("imp_paineis_solares", con, index=False)
    partes_telefonia.to_sql("imp_partes_telefonia", con, index=False)
    con.close()

    # ---- KPIs ---------------------------------------------------------
    total_fob = pais_uf["fob_usd"].sum()
    total_kg = pais_uf["peso_kg"].sum()
    print(f"Total FOB 2021-2025: US$ {total_fob:,.0f}")
    print(f"Total peso: {total_kg:,.0f} kg")
    print("\nEvolução anual (FOB US$ bi):")
    print((pais_uf.groupby("year")["fob_usd"].sum() / 1e9).round(2).to_string())
    print("\nTop 5 países de origem (FOB):")
    print(pais_uf.groupby("pais_origem")["fob_usd"].sum().nlargest(5).to_string())
    print("\nTop 5 UFs (FOB):")
    print(pais_uf.groupby("uf")["fob_usd"].sum().nlargest(5).to_string())
    print("\nVia de transporte (FOB, período todo):")
    print(via.groupby("via_transporte")["fob_usd"].sum().sort_values(ascending=False).to_string())
    print("\nTop 5 NCM (FOB):")
    t = ncm.groupby(["ncm_codigo", "ncm_descricao"])["fob_usd"].sum().nlargest(5)
    print(t.to_string())
    print("\nPainéis solares — série combinada (85414300 + 85414032):")
    print(paineis_solares.to_string(index=False))
    solar_total = paineis_solares["fob_usd"].sum()
    # Compare the combined series against the largest individual code
    # OUTSIDE the series itself (comparing against a group that includes
    # 85414300 would be tautological).
    fora_serie = ncm[~ncm["ncm_codigo"].isin(SOLAR_CODES)].groupby("ncm_codigo")["fob_usd"].sum()
    top_single = fora_serie.max()
    top_single_code = fora_serie.idxmax()
    print(f"Total combinado painéis solares: US$ {solar_total:,.0f}")
    print(f"Maior NCM individual fora da série solar: {top_single_code} "
          f"US$ {top_single:,.0f} -> painéis solares seguem nº 1: {solar_total > top_single}")
    print("\nPartes de telefonia — série combinada (85177900 + 85177099):")
    print(partes_telefonia.to_string(index=False))
    print(f"Total combinado partes de telefonia: US$ {partes_telefonia['fob_usd'].sum():,.0f}")
    print("\nTop 5 NCM da via AÉREA (FOB e % do total aéreo):")
    aereo = via_ncm[via_ncm["via_transporte"] == "AEREA"]
    total_aereo = aereo["fob_usd"].sum()
    top_aereo = aereo.groupby(["ncm_codigo", "ncm_descricao"])["fob_usd"].sum().nlargest(5)
    for (cod, desc), val in top_aereo.items():
        print(f"{cod}  US$ {val / 1e9:,.2f} bi  ({100 * val / total_aereo:.1f}%)  {desc[:70]}")


if __name__ == "__main__":
    main()
