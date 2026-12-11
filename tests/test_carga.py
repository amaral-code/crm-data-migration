"""A carga sem org: a CLI é trocada por um dublê que registra as chamadas.

O que importa provar aqui é a ordem e a segurança: pai antes de filho, dono e produto
resolvidos pelo Id da org, e o modo migração SEMPRE retirado, mesmo quando a carga quebra.
"""
from pathlib import Path

import pandas as pd
import pytest

from migracao import carga
from migracao.transformar import ORDEM, Lote


class CliFalsa:
    def __init__(self, quebrar_em=None):
        self.chamadas = []
        self.quebrar_em = quebrar_em

    def __call__(self, *args, pasta=None):
        self.chamadas.append(args)
        cmd = " ".join(args[:3])
        if cmd.startswith("org display"):
            return {"result": {"username": "eu@exemplo.invalid", "id": "00D000000000000AAA"}}
        if cmd.startswith("data query"):
            soql = Path(args[3]).read_text(encoding="utf-8")
            if "FROM PermissionSet WHERE" in soql:
                return {"result": {"records": [{"Id": "0PS1"}]}}
            if "FROM PermissionSetAssignment WHERE PermissionSet.Name" in soql:
                return {"result": {"records": [{"Id": "0Pa1"}]}}
            if "FROM User" in soql:
                return {"result": {"records": [{"Id": "005A", "FederationIdentifier": "REP-000001"}]}}
            if "FROM Product2" in soql:
                return {"result": {"records": [{"Id": "01tA", "ProductCode": "PRD-000001"}]}}
            return {"result": {"records": []}}
        if cmd.startswith("data upsert bulk") or cmd.startswith("data import bulk"):
            objeto = args[4]
            if objeto == self.quebrar_em:
                raise carga.ErroDeCarga("rede caiu")
            # o formato real de cada comando (o import devolve o job em outro lugar)
            if args[1] == "import":
                return {"result": {"jobId": f"750{objeto}"}}
            return {"result": {"jobInfo": {"id": f"750{objeto}"}}}
        if cmd.startswith("data bulk results"):
            return {"result": {"processedRecords": 1, "failedRecords": 0}}
        return {"result": {}}


def lotes():
    um = lambda **c: pd.DataFrame({k: [v] for k, v in c.items()})
    return {
        "User": Lote("User", um(FederationIdentifier="REP-000001", CommunityNickname="ana"), "FederationIdentifier"),
        "Product2": Lote("Product2", um(ProductCode="PRD-000001", Name="NovaCRM Pro"), "ProductCode"),
        "Account": Lote("Account", um(ID_NovaTech__c="ACC-000001", Name="da Paz", _rep="REP-000001")),
        "Contact": Lote("Contact", um(ID_NovaTech__c="CON-000001", LastName="Lima", _rep="REP-000001")),
        "Lead": Lote("Lead", um(ID_NovaTech__c="LEA-000001", LastName="Reis", Company="X", _rep="REP-000001")),
        "Opportunity": Lote("Opportunity", um(ID_NovaTech__c="OPP-000001", Name="da Paz · Pro", _rep="REP-000001")),
        "Assinatura__c": Lote("Assinatura__c", um(ID_NovaTech__c="SUB-000001", _produto="PRD-000001", MRR__c=1290.0)),
    }


def test_ordem_dono_e_produto(monkeypatch, tmp_path):
    cli = CliFalsa()
    monkeypatch.setattr(carga, "sf", cli)
    resultado = carga.carregar("org", lotes(), tmp_path)
    enviados = [a[4] for a in cli.chamadas if a[:3] == ("data", "upsert", "bulk")]
    # o vendedor já existia; só ganhou a permissão de vendas
    assert [a[4] for a in cli.chamadas if a[:3] == ("data", "import", "bulk")] == ["PermissionSetAssignment"]
    assert enviados == ORDEM[2:]
    conta = pd.read_csv(tmp_path / "03_Account.csv")
    assert conta.loc[0, "OwnerId"] == "005A" and "_rep" not in conta
    assert pd.read_csv(tmp_path / "07_Assinatura__c.csv").loc[0, "Produto__c"] == "01tA"
    assert all(resultado[o]["falhas"] == 0 for o in ORDEM)


def test_modo_migracao_ligado_antes_e_desligado_no_fim(monkeypatch, tmp_path):
    cli = CliFalsa()
    monkeypatch.setattr(carga, "sf", cli)
    carga.carregar("org", lotes(), tmp_path)
    cmds = [" ".join(a[:3]) for a in cli.chamadas]
    assert cmds.index("org assign permset") < cmds.index("data upsert bulk")
    assert cmds[-1] == "data delete record"


def test_modo_migracao_desligado_mesmo_se_a_carga_quebrar(monkeypatch, tmp_path):
    # esquecer o modo ligado deixaria as 7 regras desligadas para quem fez a carga
    cli = CliFalsa(quebrar_em="Lead")
    monkeypatch.setattr(carga, "sf", cli)
    with pytest.raises(carga.ErroDeCarga, match="rede caiu"):
        carga.carregar("org", lotes(), tmp_path)
    assert " ".join(cli.chamadas[-1][:3]) == "data delete record"


def test_numero_inteiro_sai_sem_decimal(tmp_path):
    # Número(4, 0) recusa "40.0": o pandas guarda inteiro com vazio como decimal
    arq = carga.gravar_csv(pd.DataFrame({"Visitas_ao_Site__c": [40.0, None], "Amount": [1290.5, 10.0]}), tmp_path / "x.csv")
    assert arq.read_text(encoding="utf-8").splitlines() == ["Visitas_ao_Site__c,Amount", "40,1290.5", ",10.0"]


def test_corpo_da_rest_monta_relacionamento_e_pula_vazio():
    linha = pd.Series({"sf__Id": "", "sf__Error": "DUPLICATES_DETECTED", "ID_NovaTech__c": "CON-000001",
                       "Account.ID_NovaTech__c": "ACC-000001", "LastName": "Lima", "Email": float("nan"),
                       "Visitas_ao_Site__c": "9.0", "Phone": "+5514973471048"})
    assert carga._corpo(linha, "ID_NovaTech__c") == {"Account": {"ID_NovaTech__c": "ACC-000001"}, "LastName": "Lima",
                                                     "Visitas_ao_Site__c": 9, "Phone": "+5514973471048"}


def test_valor_com_aspa_nao_quebra_a_consulta():
    # SOQL escapa a aspa e a própria barra com uma barra
    assert carga._lista(["REP-000001", "D'AVILA", r"a\b"]) == r"'REP-000001','D\'AVILA','a\\b'"


def test_conferir_sai_com_1_quando_a_org_nao_bate(monkeypatch, tmp_path):
    from migracao import __main__ as cli
    monkeypatch.setattr(cli, "RAIZ", tmp_path)
    monkeypatch.setattr(cli.carga, "conferir", lambda org, lotes, pasta: {"Lead": (6347, 6346)})
    monkeypatch.setattr(cli.carga, "conferir_negocio", lambda org, o, pasta: [("MRR", 929329.0, 929329.0)])
    assert cli.conferir("org", None, {}) == 1
    r = (tmp_path / "resultados" / "reconciliacao.json").read_text(encoding="utf-8")
    assert "Lead: esperado 6347, na org 6346" in r


def test_conferir_sai_com_0_quando_bate(monkeypatch, tmp_path):
    from migracao import __main__ as cli
    monkeypatch.setattr(cli, "RAIZ", tmp_path)
    monkeypatch.setattr(cli.carga, "conferir", lambda org, lotes, pasta: {"Lead": (6347, 6347)})
    monkeypatch.setattr(cli.carga, "conferir_negocio", lambda org, o, pasta: [("MRR", 929329.0, 929329.004)])
    assert cli.conferir("org", None, {}) == 0
