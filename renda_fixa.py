from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Optional

from mercado import buscar_serie_bcb, ErroDadosBCB

def fator_acumulado_indice(
    data_aporte: date,
    data_final: date,
    indexador: str,
    percentual_indice: float,
) -> tuple[Optional[float], str]:
    """Acumula taxas diárias (% a.d.) do CDI/ Selic, sem impostos ou tarifas."""
    if indexador not in ("CDI", "Selic"):
        return None, "Indexador manual: sem atualização automática"
    if not data_aporte:
        return None, "Data do aporte ausente: informe a data para calcular"
    if data_aporte >= data_final:
        return 1.0, "Sem dias úteis acumulados após o aporte"

    codigo = 12 if indexador == "CDI" else 11
    inicio = data_aporte + timedelta(days=1)
    serie = buscar_serie_bcb(codigo, inicio.isoformat(), data_final.isoformat())
    if serie.empty:
        return None, f"Sem dados disponíveis para {indexador} no período"

    percentual = max(float(percentual_indice), 0.0) / 100.0
    fatores = 1.0 + (serie["Taxa"].astype(float) / 100.0) * percentual
    fator = float(math.prod(fatores.tolist()))
    return fator, f"Estimativa bruta por {indexador}; última observação: {serie['Data'].max():%d/%m/%Y}"
