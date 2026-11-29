from __future__ import annotations

from typing import Optional

import pandas as pd
import streamlit as st

from dados import hoje_brasil, formatar_data_segura
from mercado import buscar_cotacao_yahoo, cotacao_brl_por_usd, ErroDadosBCB
from renda_fixa import fator_acumulado_indice

def calcular_carteira(df_origem: pd.DataFrame) -> tuple[pd.DataFrame, list[str]]:
    df = df_origem.copy()
    avisos: list[str] = []
    if df.empty:
        return df, avisos

    validos = (
        df["Ativo"].ne("")
        & df["Quantidade"].notna()
        & df["Preco_Medio"].notna()
        & df["Quantidade"].gt(0)
        & df["Preco_Medio"].gt(0)
    )
    invalidos = int((~validos).sum())
    if invalidos:
        avisos.append(f"{invalidos} lançamento(s) têm ativo, quantidade ou preço inválido e foram excluídos dos cálculos.")
    df = df.loc[validos].copy()
    if df.empty:
        return df, avisos

    df["Total_Aplicado"] = df["Quantidade"] * df["Preco_Medio"]
    df["Preco_Atual"] = pd.NA
    df["Saldo_Atual"] = pd.NA
    df["Lucro_R$"] = pd.NA
    df["Lucro_%"] = pd.NA
    df["Data_Cotacao"] = ""
    df["Status_Cotacao"] = ""

    hoje = hoje_brasil()
    precisa_fx = bool(df["Classe"].eq("Exterior").any())
    fx_atual: Optional[float] = None
    fx_data: Optional[str] = None
    if precisa_fx:
        try:
            fx_atual, fx_data = cotacao_brl_por_usd(hoje.isoformat())
        except ErroDadosBCB as exc:
            avisos.append(str(exc))

    cache_indices: dict[tuple[str, str, float], tuple[Optional[float], str]] = {}

    for indice, row in df.iterrows():
        classe = str(row["Classe"])
        quantidade = float(row["Quantidade"])
        preco_medio = float(row["Preco_Medio"])
        total_aplicado = float(row["Total_Aplicado"])

        if classe == "Renda Fixa":
            aporte_data = row["Data_Aporte"]
            indexador = str(row["Indexador"] or "Manual")
            percentual_bruto = row["Percentual_Indice"]
            percentual = 100.0 if pd.isna(percentual_bruto) else float(percentual_bruto)
            if pd.isna(aporte_data):
                fator, status = None, "Data do aporte ausente; informe a data para calcular"
            elif indexador in ("CDI", "Selic"):
                chave = (aporte_data.isoformat(), indexador, percentual)
                if chave not in cache_indices:
                    try:
                        cache_indices[chave] = fator_acumulado_indice(aporte_data, hoje, indexador, percentual)
                    except ErroDadosBCB as exc:
                        cache_indices[chave] = (None, str(exc))
                fator, status = cache_indices[chave]
            else:
                fator, status = None, "Indexador manual: sem atualização automática"

            if fator is None:
                # Sem data, índice ou resposta da API não existe valor atualizado confiável.
                # Não usamos o principal como se fosse saldo atual.
                df.at[indice, "Status_Cotacao"] = status
                continue

            saldo = total_aplicado * fator
            preco_atual = saldo / quantidade
            df.at[indice, "Preco_Atual"] = preco_atual
            df.at[indice, "Saldo_Atual"] = saldo
            df.at[indice, "Lucro_R$"] = saldo - total_aplicado
            df.at[indice, "Lucro_%"] = ((saldo / total_aplicado) - 1.0) * 100.0 if total_aplicado else 0.0
            df.at[indice, "Status_Cotacao"] = status
            df.at[indice, "Data_Cotacao"] = hoje.isoformat()
            continue

        try:
            cotacao, data_cotacao, status = buscar_cotacao_yahoo(row["Ativo"], classe)
        except Exception as exc:
            cotacao, data_cotacao, status = None, None, f"Erro ao buscar cotação: {exc}"

        if cotacao is None:
            df.at[indice, "Status_Cotacao"] = status
            # Não substitui cotação desconhecida pelo preço médio de compra.
            continue

        if classe == "Exterior":
            if fx_atual is None:
                df.at[indice, "Status_Cotacao"] = "Cotação em USD, mas câmbio USD/BRL indisponível"
                continue
            cotacao *= fx_atual
            status += f" • USD/BRL {fx_atual:.4f} ({fx_data})"

        saldo = quantidade * float(cotacao)
        df.at[indice, "Preco_Atual"] = float(cotacao)
        df.at[indice, "Saldo_Atual"] = saldo
        df.at[indice, "Lucro_R$"] = saldo - total_aplicado
        df.at[indice, "Lucro_%"] = ((float(cotacao) / preco_medio) - 1.0) * 100.0 if preco_medio else 0.0
        df.at[indice, "Data_Cotacao"] = data_cotacao or ""
        df.at[indice, "Status_Cotacao"] = status

    # Conversão explícita das colunas numéricas preenchidas no loop.
    for coluna in ["Preco_Atual", "Saldo_Atual", "Lucro_R$", "Lucro_%"]:
        df[coluna] = pd.to_numeric(df[coluna], errors="coerce")

    return df, avisos

def consolidar_ativos(df_calculado: pd.DataFrame) -> pd.DataFrame:
    """Agrupa ativos iguais e calcula preço médio ponderado por quantidade."""
    if df_calculado.empty:
        return pd.DataFrame()

    df = df_calculado.copy()
    df = df[df["Saldo_Atual"].notna()].copy()
    if df.empty:
        return pd.DataFrame()

    df["Ativo_Grupo"] = df["Ativo"].astype(str).str.strip().str.upper()
    resumo = (
        df.groupby(["Ativo_Grupo", "Classe"], as_index=False)
        .agg(
            Quantidade=("Quantidade", "sum"),
            Total_Aplicado=("Total_Aplicado", "sum"),
            Saldo_Atual=("Saldo_Atual", "sum"),
        )
    )
    resumo["Preco_Medio_Ponderado"] = resumo.apply(
        lambda r: r["Total_Aplicado"] / r["Quantidade"] if r["Quantidade"] else 0.0,
        axis=1,
    )
    resumo["Lucro_R$"] = resumo["Saldo_Atual"] - resumo["Total_Aplicado"]
    resumo["Lucro_%"] = resumo.apply(
        lambda r: (r["Lucro_R$"] / r["Total_Aplicado"] * 100.0) if r["Total_Aplicado"] else 0.0,
        axis=1,
    )
    return resumo.sort_values(["Classe", "Ativo_Grupo"]).reset_index(drop=True)

def encontrar_duplicados(df: pd.DataFrame) -> pd.DataFrame:
    """Identifica aportes idênticos nos campos de negócio, ignorando o ID."""
    if df.empty:
        return pd.DataFrame()
    copia = df.copy()
    copia["Data_Comparacao"] = copia["Data_Aporte"].map(
        lambda x: formatar_data_segura(x, "%Y-%m-%d", "SEM_DATA")
    )
    copia["Quantidade_Comparacao"] = copia["Quantidade"].round(8)
    copia["Preco_Comparacao"] = copia["Preco_Medio"].round(8)
    chaves = [
        "Ativo", "Classe", "Data_Comparacao", "Quantidade_Comparacao",
        "Preco_Comparacao", "Indexador", "Percentual_Indice",
    ]
    contagem = copia.groupby(chaves, dropna=False)["ID"].transform("size")
    return copia.loc[contagem > 1, ["ID", "Data_Aporte", "Ativo", "Classe", "Quantidade", "Preco_Medio", "Indexador"]].copy()

def moeda_br(valor: Optional[float]) -> str:
    if valor is None or pd.isna(valor):
        return "Não disponível"
    texto = f"{float(valor):,.2f}"
    texto = texto.replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {texto}"

def formatar_tabela(df: pd.DataFrame, mapa: dict[str, str]) -> pd.io.formats.style.Styler:
    return df.style.format(mapa, na_rep="—")
