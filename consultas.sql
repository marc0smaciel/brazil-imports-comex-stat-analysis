-- ============================================================
-- Consultas SQL — Brazil Imports Analysis (Comex Stat / MDIC)
-- Banco: comex_stat_cap85.db (gerado por pipeline.py)
-- Tabelas: imp_pais_uf (year, pais_origem, uf, fob_usd, peso_kg)
--          imp_via     (year, via_transporte, fob_usd, peso_kg)
--          imp_ncm     (year, ncm_codigo, ncm_descricao, fob_usd, peso_kg)
-- Recorte: importações brasileiras, capítulo NCM 85, 2021-2025
-- ============================================================

-- 1) Total importado no período (FOB US$ e peso)
SELECT SUM(fob_usd) AS fob_total_usd, SUM(peso_kg) AS peso_total_kg
FROM imp_pais_uf;

-- 2) Evolução anual do FOB com variação ano a ano (%)
SELECT year,
       ROUND(SUM(fob_usd) / 1e9, 2) AS fob_bi_usd,
       ROUND(100.0 * (SUM(fob_usd) - LAG(SUM(fob_usd)) OVER (ORDER BY year))
             / LAG(SUM(fob_usd)) OVER (ORDER BY year), 1) AS variacao_pct
FROM imp_pais_uf
GROUP BY year
ORDER BY year;

-- 3) Top 10 países de origem por FOB, com participação (%)
SELECT pais_origem,
       ROUND(SUM(fob_usd) / 1e9, 2) AS fob_bi_usd,
       ROUND(100.0 * SUM(fob_usd) / (SELECT SUM(fob_usd) FROM imp_pais_uf), 1) AS share_pct
FROM imp_pais_uf
GROUP BY pais_origem
ORDER BY fob_usd DESC
LIMIT 10;

-- 4) Concentração na China: participação chinesa por ano (%)
SELECT year,
       ROUND(100.0 * SUM(CASE WHEN pais_origem = 'China' THEN fob_usd ELSE 0 END)
             / SUM(fob_usd), 1) AS china_share_pct
FROM imp_pais_uf
GROUP BY year
ORDER BY year;

-- 5) Top 10 UFs importadoras por FOB
SELECT uf, ROUND(SUM(fob_usd) / 1e9, 2) AS fob_bi_usd
FROM imp_pais_uf
GROUP BY uf
ORDER BY fob_usd DESC
LIMIT 10;

-- 6) Matriz UF x ano para os 3 maiores estados (SP, AM, SC)
SELECT uf, year, ROUND(SUM(fob_usd) / 1e9, 2) AS fob_bi_usd
FROM imp_pais_uf
WHERE uf IN ('São Paulo', 'Amazonas', 'Santa Catarina')
GROUP BY uf, year
ORDER BY uf, year;

-- 7) Modal de transporte: FOB x peso (mostra o perfil valor/peso de cada via)
SELECT via_transporte,
       ROUND(SUM(fob_usd) / 1e9, 2) AS fob_bi_usd,
       ROUND(SUM(peso_kg) / 1e9, 2) AS peso_bi_kg,
       ROUND(SUM(fob_usd) / SUM(peso_kg), 2) AS usd_por_kg
FROM imp_via
GROUP BY via_transporte
ORDER BY fob_usd DESC;

-- 8) Top 10 códigos NCM por FOB no período
SELECT ncm_codigo, substr(ncm_descricao, 1, 80) AS descricao,
       ROUND(SUM(fob_usd) / 1e9, 2) AS fob_bi_usd
FROM imp_ncm
GROUP BY ncm_codigo, ncm_descricao
ORDER BY fob_usd DESC
LIMIT 10;

-- 9) Preço médio implícito (US$/kg) dos 5 principais NCMs
SELECT ncm_codigo,
       ROUND(SUM(fob_usd) / SUM(peso_kg), 2) AS usd_por_kg
FROM imp_ncm
GROUP BY ncm_codigo
ORDER BY SUM(fob_usd) DESC
LIMIT 5;
