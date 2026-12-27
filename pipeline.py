# -*- coding: utf-8 -*-
"""
Pipeline ETL — Brazil Imports Analysis (Comex Stat / MDIC)
============================================================
Extract : Official Comex Stat API (api-comexstat.mdic.gov.br), flow = import,
          NCM chapter 85 (electrical machinery & electronics), 2021-2025.
Transform: tidy tables by (year, country, state), (year, transport mode)
          and (year, NCM code).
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

    # ---- Transform ----------------------------------------------------
    for df in (df_pais_uf, df_via, df_ncm):
        df["year"] = df["year"].astype(int)
        df["metricFOB"] = df["metricFOB"].astype(float)
        df["metricKG"] = df["metricKG"].astype(float)

    pais_uf = df_pais_uf.rename(
        columns={"country": "pais_origem", "state": "uf", "metricFOB": "fob_usd", "metricKG": "peso_kg"}
    )[["year", "pais_origem", "uf", "fob_usd", "peso_kg"]]

    via = df_via.rename(
        columns={"via": "via_transporte", "metricFOB": "fob_usd", "metricKG": "peso_kg"}
    )[["year", "via_transporte", "fob_usd", "peso_kg"]]

    ncm = df_ncm.rename(
        columns={"coNcm": "ncm_codigo", "ncm": "ncm_descricao", "metricFOB": "fob_usd", "metricKG": "peso_kg"}
    )[["year", "ncm_codigo", "ncm_descricao", "fob_usd", "peso_kg"]]

    # ---- Load ---------------------------------------------------------
    pais_uf.to_csv(DADOS / "importacoes_cap85_pais_uf.csv", index=False)
    via.to_csv(DADOS / "importacoes_cap85_via.csv", index=False)
    ncm.to_csv(DADOS / "importacoes_cap85_ncm.csv", index=False)
    with pd.ExcelWriter(DADOS / "base_importacoes_cap85.xlsx") as xw:
        pais_uf.to_excel(xw, sheet_name="pais_uf", index=False)
        via.to_excel(xw, sheet_name="via", index=False)
        ncm.to_excel(xw, sheet_name="ncm", index=False)

    db = BASE / "comex_stat_cap85.db"
    if db.exists():
        db.unlink()
    con = sqlite3.connect(db)
    pais_uf.to_sql("imp_pais_uf", con, index=False)
    via.to_sql("imp_via", con, index=False)
    ncm.to_sql("imp_ncm", con, index=False)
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


if __name__ == "__main__":
    main()
