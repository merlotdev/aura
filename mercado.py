from __future__ import annotations

from datetime import date, timedelta
from typing import Optional

import pandas as pd
import requests
import streamlit as st
import yfinance as yf

BCB_API = "https://api.bcb.gov.br/dados/serie/bcdata.sgs.{codigo}/dados"

class ErroDadosBCB(RuntimeError):
    """Erro ao consultar ou interpretar dados do Banco Central."""

@st.cache_data(ttl=24 * 60 * 60, show_spinner=False)
def buscar_serie_bcb(codigo: int, data_inicio_iso: str, data_fim_iso: str) -> pd.DataFrame:
    """Consulta série diária no SGS, em blocos inferiores ao limite de 10 anos."""
    inicio = date.fromisoformat(data_inicio_iso)
    fim = date.fromisoformat(data_fim_iso)
    if inicio > fim:
        return pd.DataFrame(columns=["Data", "Taxa"])

    partes: list[pd.DataFrame] = []
    cursor = inicio
    headers = {"User-Agent": "AuraPatrimonio/2.0 (consulta de dados publicos)"}

    while cursor <= fim:
        fim_bloco = min(cursor + timedelta(days=9 * 365), fim)
        params = {
            "formato": "json",
            "dataInicial": cursor.strftime("%d/%m/%Y"),
            "dataFinal": fim_bloco.strftime("%d/%m/%Y"),
        }
        url = BCB_API.format(codigo=codigo)
        try:
            resposta = requests.get(url, params=params, headers=headers, timeout=30)
            resposta.raise_for_status()
            payload = resposta.json()
        except (requests.RequestException, ValueError) as exc:
            raise ErroDadosBCB(f"Falha na consulta da série SGS {codigo}: {exc}") from exc

        if not isinstance(payload, list):
            raise ErroDadosBCB(f"Resposta inesperada da série SGS {codigo}.")

        if payload:
            bloco = pd.DataFrame(payload)
            if not {"data", "valor"}.issubset(bloco.columns):
                raise ErroDadosBCB(f"Formato inesperado na série SGS {codigo}.")
            bloco["Data"] = pd.to_datetime(bloco["data"], format="%d/%m/%Y", errors="coerce").dt.date
            # O SGS pode entregar decimal com vírgula ou ponto.
            bloco["Taxa"] = pd.to_numeric(
                bloco["valor"].astype(str).str.replace(",", ".", regex=False),
                errors="coerce",
            )
            partes.append(bloco[["Data", "Taxa"]].dropna())

        cursor = fim_bloco + timedelta(days=1)

    if not partes:
        return pd.DataFrame(columns=["Data", "Taxa"])

    resultado = pd.concat(partes, ignore_index=True)
    return resultado.drop_duplicates(subset=["Data"]).sort_values("Data").reset_index(drop=True)

@st.cache_data(ttl=4 * 60 * 60, show_spinner=False)
def cotacao_brl_por_usd(data_referencia_iso: str) -> tuple[Optional[float], Optional[str]]:
    """Série SGS 1: câmbio USD venda, em BRL por USD."""
    fim = date.fromisoformat(data_referencia_iso)
    inicio = fim - timedelta(days=20)
    serie = buscar_serie_bcb(1, inicio.isoformat(), fim.isoformat())
    if serie.empty:
        return None, None
    linha = serie.iloc[-1]
    return float(linha["Taxa"]), linha["Data"].isoformat()

@st.cache_data(ttl=15 * 60, show_spinner=False)
def buscar_cotacao_yahoo(ativo: str, classe: str) -> tuple[Optional[float], Optional[str], str]:
    ativo = str(ativo).strip().upper()
    if not ativo:
        return None, None, "Código do ativo vazio"

    if classe in ("Ações", "FIIs"):
        ticker = ativo if ativo.endswith(".SA") else f"{ativo}.SA"
    elif classe == "Cripto":
        ticker = ativo if ativo.endswith("-BRL") else f"{ativo}-BRL"
    elif classe == "Exterior":
        ticker = ativo
    else:
        return None, None, "Classe sem cotação Yahoo"

    try:
        historico = yf.Ticker(ticker).history(period="5d", auto_adjust=False)
        if historico.empty or "Close" not in historico:
            return None, None, f"Sem cotação para {ticker}"
        historico = historico.dropna(subset=["Close"])
        if historico.empty:
            return None, None, f"Cotação indisponível para {ticker}"
        valor = float(historico["Close"].iloc[-1])
        data_cotacao = historico.index[-1].date().isoformat()
        return valor, data_cotacao, f"Yahoo Finance: {ticker}"
    except Exception as exc:
        return None, None, f"Falha na cotação {ticker}: {exc}"
