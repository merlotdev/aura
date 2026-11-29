from __future__ import annotations

import hashlib
from datetime import date, datetime
from typing import Optional
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st
from streamlit_gsheets import GSheetsConnection

SHEET_CARTEIRA = "Carteira"
SHEET_COLHEITA = "Colheita"

COLUNAS_CARTEIRA = [
    "ID", "Data_Aporte", "Ativo", "Classe", "Quantidade", "Preco_Medio",
    "Indexador", "Percentual_Indice", "Observacoes",
]
COLUNAS_COLHEITA = ["ID", "Data", "Ativo", "Tipo", "Valor"]
CLASSES = ["Renda Fixa", "Ações", "FIIs", "Cripto", "Exterior"]
INDEXADORES = ["Manual", "CDI", "Selic"]
FUSO_BRASIL = ZoneInfo("America/Sao_Paulo")

class ErroLeituraPlanilha(RuntimeError):
    """Erro de leitura: nunca deve ser tratado como planilha vazia."""

def hoje_brasil() -> date:
    return datetime.now(FUSO_BRASIL).date()

def data_preenchida(valor: object) -> bool:
    """Retorna False também para pandas.NaT (que pode se comportar como datetime)."""
    try:
        return not bool(pd.isna(valor))
    except (TypeError, ValueError):
        return False

def formatar_data_segura(valor: object, formato: str = "%d/%m/%Y", ausente: str = "Sem data") -> str:
    """Formata datas sem chamar strftime em NaT ou em valores inválidos."""
    if not data_preenchida(valor):
        return ausente
    try:
        return pd.Timestamp(valor).strftime(formato)
    except (TypeError, ValueError, OverflowError):
        return ausente

def autenticar() -> None:
    if "autenticado" not in st.session_state:
        st.session_state.autenticado = False

    try:
        senha_correta = st.secrets["APP_PASSWORD"]
    except Exception:
        st.error("Configure APP_PASSWORD nos Secrets do Streamlit antes de executar o Aura.")
        st.stop()

    if not st.session_state.autenticado:
        st.title("✨ Aura")
        st.caption("Acesso privado ao seu painel patrimonial")
        senha = st.text_input("Digite sua senha de acesso", type="password")
        if st.button("Entrar", type="primary", use_container_width=True):
            if senha and senha == senha_correta:
                st.session_state.autenticado = True
                st.rerun()
            st.error("Senha incorreta.")
        st.stop()

def conectar_google_sheets() -> GSheetsConnection:
    try:
        return st.connection("gsheets", type=GSheetsConnection)
    except Exception as exc:
        st.error(f"Não foi possível conectar ao Google Sheets: {exc}")
        st.stop()

def ler_aba(conn: GSheetsConnection, nome_aba: str, colunas: list[str]) -> pd.DataFrame:
    """Lê uma aba. Erro de conexão é propagado e não vira DataFrame vazio."""
    try:
        df = conn.read(worksheet=nome_aba, ttl=0)
    except Exception as exc:
        raise ErroLeituraPlanilha(
            f"Falha ao ler a aba '{nome_aba}'. Nenhum dado será gravado para evitar sobrescrita. Detalhe: {exc}"
        ) from exc

    if df is None:
        df = pd.DataFrame(columns=colunas)
    else:
        df = df.dropna(how="all").copy()

    for coluna in colunas:
        if coluna not in df.columns:
            df[coluna] = pd.NA

    return df[colunas].copy()

def id_legado_estavel(row: pd.Series, indice: int) -> str:
    """Cria ID repetível para linhas antigas até que sejam gravadas com ID."""
    conteudo = "|".join(
        "" if pd.isna(row.get(c)) else str(row.get(c))
        for c in ["Ativo", "Classe", "Quantidade", "Preco_Medio", "Data_Aporte"]
    )
    digest = hashlib.sha256(f"{indice}|{conteudo}".encode("utf-8")).hexdigest()[:16]
    return f"LEG-{digest}"

def normalizar_carteira(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for coluna in COLUNAS_CARTEIRA:
        if coluna not in df.columns:
            df[coluna] = pd.NA

    # Linhas antigas não tinham ID. O ID legado é estável enquanto a ordem
    # da planilha não for alterada e será persistido na próxima gravação.
    ids = []
    for indice, row in df.iterrows():
        valor_id = row.get("ID")
        if pd.isna(valor_id) or not str(valor_id).strip():
            ids.append(id_legado_estavel(row, int(indice)))
        else:
            ids.append(str(valor_id).strip())
    df["ID"] = ids

    df["Ativo"] = df["Ativo"].fillna("").astype(str).str.strip().str.upper()
    df["Classe"] = df["Classe"].fillna("").astype(str).str.strip()
    df["Indexador"] = df["Indexador"].fillna("Manual").astype(str).str.strip()
    df["Observacoes"] = df["Observacoes"].fillna("").astype(str)

    df["Quantidade"] = pd.to_numeric(df["Quantidade"], errors="coerce")
    df["Preco_Medio"] = pd.to_numeric(df["Preco_Medio"], errors="coerce")
    df["Percentual_Indice"] = pd.to_numeric(df["Percentual_Indice"], errors="coerce")
    df["Percentual_Indice"] = df["Percentual_Indice"].fillna(100.0)
    df["Data_Aporte"] = pd.to_datetime(df["Data_Aporte"], errors="coerce").dt.date

    # Compatibilidade com os registros da versão anterior.
    df.loc[df["Indexador"].eq(""), "Indexador"] = "Manual"
    return df[COLUNAS_CARTEIRA]

def normalizar_colheita(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    for coluna in COLUNAS_COLHEITA:
        if coluna not in df.columns:
            df[coluna] = pd.NA

    ids = []
    for indice, row in df.iterrows():
        valor_id = row.get("ID")
        if pd.isna(valor_id) or not str(valor_id).strip():
            base = "|".join(str(row.get(c, "")) for c in ["Data", "Ativo", "Tipo", "Valor"])
            digest = hashlib.sha256(f"{indice}|{base}".encode("utf-8")).hexdigest()[:16]
            ids.append(f"LEG-{digest}")
        else:
            ids.append(str(valor_id).strip())
    df["ID"] = ids

    df["Data"] = pd.to_datetime(df["Data"], errors="coerce").dt.date
    df["Ativo"] = df["Ativo"].fillna("").astype(str).str.strip().str.upper()
    df["Tipo"] = df["Tipo"].fillna("").astype(str).str.strip()
    df["Valor"] = pd.to_numeric(df["Valor"], errors="coerce")
    return df[COLUNAS_COLHEITA]

def preparar_gravacao(df: pd.DataFrame, tipo: str) -> pd.DataFrame:
    """Converte datas/ausências em valores serializáveis para o Sheets."""
    resultado = df.copy()
    if tipo == "carteira":
        resultado = resultado[COLUNAS_CARTEIRA]
        resultado["Data_Aporte"] = resultado["Data_Aporte"].map(
            lambda valor: formatar_data_segura(valor, "%Y-%m-%d", "")
        )
    else:
        resultado = resultado[COLUNAS_COLHEITA]
        resultado["Data"] = resultado["Data"].map(
            lambda valor: formatar_data_segura(valor, "%Y-%m-%d", "")
        )
    return resultado.where(pd.notna(resultado), "")

def gravar_aba(conn: GSheetsConnection, nome_aba: str, df: pd.DataFrame, tipo: str) -> None:
    """Atualiza a aba somente com DataFrame já lido com sucesso nesta sessão."""
    dados = preparar_gravacao(df, tipo)
    try:
        conn.update(worksheet=nome_aba, data=dados)
    except Exception as exc:
        raise RuntimeError(
            f"Não foi possível gravar a aba '{nome_aba}'. Confira permissões e conexão. Detalhe: {exc}"
        ) from exc
