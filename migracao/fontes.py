"""Dados de origem: o gerador do projeto 01 na versão fixada em requirements.txt.

Os três cadastros sujos (contas, contatos e leads) são a entrada da migração. As tabelas
limpas e o gabarito de sujeira servem SÓ para medir a limpeza depois; nenhuma função de
limpeza os recebe.
"""
from dataclasses import dataclass
from functools import lru_cache

import pandas as pd
from novatech.config import Config
from novatech.dirty import dirty
from novatech.generate import generate

SEED = 42


@dataclass(frozen=True)
class Origem:
    bruto: dict[str, pd.DataFrame]   # o que o sistema antigo exporta
    limpo: dict[str, pd.DataFrame]   # referência, só para medir
    gabarito: pd.DataFrame           # cada sujeira injetada, só para medir


@lru_cache(maxsize=2)
def carregar(seed: int = SEED) -> Origem:
    cfg = Config(seed=seed)
    limpo = generate(cfg)
    sujo, gabarito = dirty(cfg, limpo)
    # o sistema antigo exporta tudo; só contas, contatos e leads chegam sujos
    bruto = {nome: sujo.get(nome, df).copy() for nome, df in limpo.items()}
    return Origem(bruto=bruto, limpo=limpo, gabarito=gabarito)
