[LEIA-ME.md](https://github.com/user-attachments/files/35564420/LEIA-ME.md)
# Aura — estrutura modular inicial

Esta versão separa o aplicativo em cinco arquivos Python, mantendo `app.py` como único ponto de entrada do Streamlit.

## Arquivos

- `app.py`: interface e navegação Streamlit.
- `dados.py`: acesso ao Google Sheets, normalização, validação e datas.
- `carteira.py`: cálculos e consolidação de posições.
- `mercado.py`: cotações Yahoo Finance e consultas ao Banco Central.
- `renda_fixa.py`: acumulação estimada de CDI e Selic.
- `requirements.txt`: dependências.

## Instalação / execução

```bash
pip install -r requirements.txt
streamlit run app.py
```

No Streamlit Community Cloud, mantenha `app.py` como Main file path e `requirements.txt` na raiz do repositório.

## Configuração

Mantenha nos Secrets do Streamlit a chave `APP_PASSWORD` e a configuração existente do Google Sheets (`gsheets`). Não envie credenciais ao GitHub.

## Importante: compatibilidade dos dados

Esta primeira separação modular preserva o esquema de dados da versão anterior: abas `Carteira` e `Colheita`, com as colunas existentes. Ela **não migra automaticamente** a estrutura para moeda original, câmbio histórico ou custo em USD. A migração cambial será uma etapa posterior, após backup e validação dos dados atuais.

A versão atual ainda trata os ativos da classe `Exterior` conforme a lógica antiga: custo de aquisição informado em BRL e cotação de mercado convertida para BRL. Não cadastre novos lotes internacionais em USD até a migração específica de moeda estar pronta.

## Segurança de dados

- Falha na leitura do Google Sheets interrompe o fluxo antes de qualquer gravação.
- Faça backup das abas antes de substituir a versão em produção.
- A aba `Carteira` deve manter as colunas legadas; colunas adicionais são normalizadas em memória, mas não são preenchidas automaticamente na planilha até uma migração explícita.

## Validação

A sintaxe foi verificada localmente. A conexão com Google Sheets, Secrets, API do BCB e Yahoo Finance precisa ser validada no ambiente Streamlit Cloud, pois depende das credenciais e da rede desse ambiente.
