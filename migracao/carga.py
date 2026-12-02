"""Carga na org pela Salesforce CLI (Bulk API 2.0), na ordem de `transformar.ORDEM`.

Durante a carga o usuário recebe o conjunto NovaTech_Migracao (projeto 02): as regras de
validação e os Flows de distribuição e follow-up deixam passar o histórico. Ele é retirado no
`finally`, aconteça o que acontecer: esquecer o modo ligado deixaria as regras desligadas para
quem fez a carga.

Tudo é upsert pelo id externo: rodar de novo atualiza os mesmos registros, não duplica.
"""
import json
import re
import shutil
import subprocess
import time
from pathlib import Path

import pandas as pd

from .transformar import ORDEM, Lote

SF = shutil.which("sf") or "sf"
PERMISSAO_CARGA = "NovaTech_Migracao"
PERMISSAO_VENDAS = "NovaTech_Vendas"


class ErroDeCarga(RuntimeError):
    pass


def sf(*args, pasta: Path | None = None) -> dict:
    """Roda a CLI com --json e devolve o resultado. Falha de registro não é exceção aqui:
    quem chama decide pelo número de falhas."""
    r = subprocess.run([SF, *args, "--json"], capture_output=True, text=True, encoding="utf-8", cwd=pasta)
    try:
        saida = json.loads(r.stdout)
    except json.JSONDecodeError:
        raise ErroDeCarga(f"sf {args[0]} {args[1]}: {r.stderr.strip() or r.stdout.strip()}") from None
    if saida.get("status", 1) != 0 and saida.get("name") != "FailedRecordDetailsError":
        raise ErroDeCarga(f"sf {' '.join(args[:2])}: {saida.get('message')}")
    return saida


def consulta(org: str, soql: str, pasta: Path) -> list[dict]:
    # a consulta vai por arquivo: aspas na linha de comando passam por cmd.exe no Windows
    arq = pasta / "_consulta.soql"
    arq.write_text(soql, encoding="utf-8")
    return sf("data", "query", "--file", str(arq), "--target-org", org, pasta=pasta)["result"]["records"]


def gravar_csv(df: pd.DataFrame, caminho: Path) -> Path:
    df = df.copy()
    for c in df.columns:
        if pd.api.types.is_float_dtype(df[c]) and (df[c].dropna() % 1 == 0).all():
            df[c] = df[c].astype("Int64")  # 40.0 vira 40: campo Número(4, 0) recusa decimal
    caminho.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(caminho, index=False, encoding="utf-8", lineterminator="\n")
    return caminho


def enviar(org: str, objeto: str, arquivo: Path, pasta: Path, chave: str | None) -> dict:
    """Upsert (ou insert, sem chave) em lote. Devolve processados, falhas e o motivo de cada falha."""
    if chave:
        args = ["data", "upsert", "bulk", "--sobject", objeto, "--file", str(arquivo), "--external-id", chave]
    else:
        args = ["data", "import", "bulk", "--sobject", objeto, "--file", str(arquivo)]
    saida = sf(*args, "--target-org", org, "--wait", "30", "--line-ending", "LF", pasta=pasta)
    # cada comando devolve o job num lugar: upsert em result.jobInfo.id, import em result.jobId,
    # e os dois, quando há linha recusada, só em data.jobId
    r = saida.get("result") or {}
    job = r.get("jobInfo", {}).get("id") or r.get("jobId") or (saida.get("data") or {}).get("jobId")
    if not job:
        raise ErroDeCarga(f"{objeto}: a CLI não devolveu o job ({saida.get('message')})")
    # o resultado do job é a fonte única dos números, nos dois casos; grava os CSVs de sucesso e falha
    r = sf("data", "bulk", "results", "--job-id", job, "--target-org", org, pasta=pasta)["result"]
    motivos, salvos = {}, set()
    if r["failedRecords"]:
        falhas = pd.read_csv(pasta / r["failedFilePath"], dtype=str)
        alerta = falhas["sf__Error"].str.startswith(ALERTA_DUPLICATA)
        if chave and alerta.any():
            salvos = salvar_apesar_do_alerta(org, objeto, chave, falhas[alerta], pasta)
            falhas = falhas[~falhas[chave].isin(salvos)]
        motivos = falhas["sf__Error"].value_counts().to_dict()
    return {"processados": int(r["processedRecords"]), "falhas": sum(motivos.values()), "motivos": motivos,
            "salvos_com_alerta": len(salvos), "job": job}


# a regra padrão de duplicata do Salesforce compara nome e empresa por semelhança e, na Bulk API,
# o ALERTA dela vira recusa. A deduplicação daqui já decidiu que a linha é outra pessoa
# (precisão de 100% contra o gabarito), então ela vai pela REST com allowSave. Regra que
# BLOQUEIA continua bloqueando: o cabeçalho só vale para alerta.
ALERTA_DUPLICATA = "DUPLICATES_DETECTED"


def _corpo(linha: pd.Series, chave: str) -> dict:
    corpo = {}
    for coluna, valor in linha.items():
        if coluna.startswith("sf__") or coluna == chave or pd.isna(valor):
            continue
        if "." in coluna:  # Account.ID_NovaTech__c -> {"Account": {"ID_NovaTech__c": ...}}
            rel, campo = coluna.split(".", 1)
            corpo[rel] = {campo: valor}
        elif isinstance(valor, str) and re.fullmatch(r"-?\d+\.0", valor):
            corpo[coluna] = int(float(valor))  # o arquivo de falhas devolve 9 como "9.0"
        else:
            corpo[coluna] = valor
    return corpo


def salvar_apesar_do_alerta(org: str, objeto: str, chave: str, linhas: pd.DataFrame, pasta: Path) -> set[str]:
    """Reenvia uma a uma e devolve as chaves que a org aceitou."""
    salvos = set()
    for _, linha in linhas.iterrows():
        arq = pasta / "_corpo.json"
        arq.write_text(json.dumps(_corpo(linha, chave), ensure_ascii=False), encoding="utf-8")
        # sem a barra inicial: com ela a CLI responde NOT_FOUND
        caminho = f"services/data/v68.0/sobjects/{objeto}/{chave}/{linha[chave]}"
        r = subprocess.run([SF, "api", "request", "rest", caminho, "--method", "PATCH", "--body", f"@{arq}",  # com @ é arquivo; sem, é o texto
                            "--header", "Sforce-Duplicate-Rule-Header: allowSave=true",
                            "--header", "Content-Type: application/json", "--target-org", org],
                           capture_output=True, text=True, encoding="utf-8", cwd=pasta)
        resposta = r.stdout.strip()
        if r.returncode == 0 and "errorCode" not in resposta:
            salvos.add(linha[chave])
    return salvos


def _ids(org, pasta, soql, chave) -> dict[str, str]:
    return {r[chave]: r["Id"] for r in consulta(org, soql, pasta)}


def _lista(valores) -> str:
    # aspa simples escapada: um código como D'AVILA quebraria a consulta (ou mudaria o filtro)
    return ",".join("'" + str(v).replace("\\", r"\\").replace("'", r"\'") + "'" for v in valores)


def preparar_usuarios(org: str, lote: Lote, pasta: Path) -> dict[str, str]:
    """Cria os vendedores que ainda não existem e devolve rep_id -> Id do usuário."""
    dados = lote.dados
    existentes = _ids(org, pasta, "SELECT Id, FederationIdentifier FROM User WHERE FederationIdentifier IN "
                      f"({_lista(dados['FederationIdentifier'])})", "FederationIdentifier")
    novos = dados[~dados["FederationIdentifier"].isin(existentes)]
    if len(novos):
        perfil = consulta(org, "SELECT Id FROM Profile WHERE Name IN ('Usuário Padrão', 'Standard User') LIMIT 1", pasta)
        org_id = sf("org", "display", "--target-org", org)["result"]["id"]
        # nome de usuário é único no Salesforce INTEIRO: o id da org evita colidir com outra carga
        novos = novos.assign(ProfileId=perfil[0]["Id"],
                             Username=novos["CommunityNickname"] + f"@novatech-{org_id[-6:].lower()}.example")
        r = enviar(org, "User", gravar_csv(novos, pasta / "01_User.csv"), pasta, None)
        if r["falhas"]:
            raise ErroDeCarga(f"usuários: {r['motivos']}")
    ids = _ids(org, pasta, "SELECT Id, FederationIdentifier FROM User WHERE FederationIdentifier IN "
               f"({_lista(dados['FederationIdentifier'])})", "FederationIdentifier")
    # o vendedor enxerga os campos da NovaTech como qualquer outro do time
    ps = consulta(org, f"SELECT Id FROM PermissionSet WHERE Name = '{PERMISSAO_VENDAS}'", pasta)[0]["Id"]
    com = {r["AssigneeId"] for r in consulta(
        org, f"SELECT AssigneeId FROM PermissionSetAssignment WHERE PermissionSetId = '{ps}'", pasta)}
    faltam = [i for i in ids.values() if i not in com]
    if faltam:
        enviar(org, "PermissionSetAssignment",
               gravar_csv(pd.DataFrame({"AssigneeId": faltam, "PermissionSetId": ps}), pasta / "01b_Permissao.csv"),
               pasta, None)
    return ids


def preparar_produtos(org: str, lote: Lote, pasta: Path) -> dict[str, str]:
    dados = lote.dados
    soql = f"SELECT Id, ProductCode FROM Product2 WHERE ProductCode IN ({_lista(dados['ProductCode'])})"
    existentes = _ids(org, pasta, soql, "ProductCode")
    novos = dados[~dados["ProductCode"].isin(existentes)]
    if len(novos):
        r = enviar(org, "Product2", gravar_csv(novos, pasta / "02_Product2.csv"), pasta, None)
        if r["falhas"]:
            raise ErroDeCarga(f"produtos: {r['motivos']}")
    return _ids(org, pasta, soql, "ProductCode")


def carregar(org: str, lotes: dict[str, Lote], pasta: Path) -> dict:
    pasta.mkdir(parents=True, exist_ok=True)
    eu = sf("org", "display", "--target-org", org)["result"]["username"]
    permissao = consulta(org, f"SELECT Id FROM PermissionSet WHERE Name = '{PERMISSAO_CARGA}'", pasta)
    if not permissao:
        raise ErroDeCarga(f"a org não tem o conjunto {PERMISSAO_CARGA}: faça o deploy do projeto 02 antes")
    sf("org", "assign", "permset", "--name", PERMISSAO_CARGA, "--target-org", org)
    resultado = {}
    try:
        inicio = time.time()
        dono = preparar_usuarios(org, lotes["User"], pasta)
        resultado["User"] = {"processados": len(dono), "falhas": 0, "motivos": {}}
        produto = preparar_produtos(org, lotes["Product2"], pasta)
        resultado["Product2"] = {"processados": len(produto), "falhas": 0, "motivos": {}}
        for n, objeto in enumerate(ORDEM[2:], start=3):
            dados = lotes[objeto].dados.copy()
            if "_rep" in dados:
                dados["OwnerId"] = dados.pop("_rep").map(dono)
            if "_produto" in dados:
                dados["Produto__c"] = dados.pop("_produto").map(produto)
            t = time.time()
            arquivo = gravar_csv(dados, pasta / f"{n:02d}_{objeto}.csv")
            resultado[objeto] = enviar(org, objeto, arquivo, pasta, lotes[objeto].chave)
            resultado[objeto]["segundos"] = round(time.time() - t, 1)
        resultado["_segundos"] = round(time.time() - inicio, 1)
    finally:
        atribuicao = consulta(org, "SELECT Id FROM PermissionSetAssignment WHERE PermissionSet.Name = "
                                   f"'{PERMISSAO_CARGA}' AND Assignee.Username = '{eu}'", pasta)
        for a in atribuicao:
            sf("data", "delete", "record", "--sobject", "PermissionSetAssignment", "--record-id", a["Id"],
               "--target-org", org)
    return resultado


def conferir(org: str, lotes: dict[str, Lote], pasta: Path) -> dict[str, tuple[int, int]]:
    """Esperado no lote x encontrado na org, por objeto."""
    out = {}
    for objeto in ORDEM[2:]:
        achados = consulta(org, f"SELECT COUNT(Id) n FROM {objeto} WHERE ID_NovaTech__c != null", pasta)[0]["n"]
        out[objeto] = (len(lotes[objeto].dados), int(achados))
    return out


def conferir_negocio(org: str, origem, pasta: Path) -> list[tuple[str, float, float]]:
    """Os números que o gerente olha, na origem e na org: contar linhas não prova que o valor veio certo."""
    s, op = origem.limpo["subscriptions"], origem.limpo["opportunities"]
    ativas = s[s["status"] == "ativa"]
    q = lambda soql: consulta(org, soql, pasta)[0]
    mrr = q("SELECT SUM(MRR_Ativo__c) v, COUNT(Id) n FROM Account WHERE MRR_Ativo__c > 0")
    out = [("MRR ativo (soma das assinaturas ativas)", float(ativas["mrr"].sum()), float(mrr["v"] or 0)),
           ("Contas com MRR ativo", float(ativas["account_id"].nunique()), float(mrr["n"]))]
    for etapa in ("Fechada Ganha", "Fechada Perdida"):
        r = q(f"SELECT COUNT(Id) n, SUM(Amount) v FROM Opportunity WHERE ID_NovaTech__c != null AND StageName = '{etapa}'")
        sel = op[op["stage"] == etapa]
        out += [(f"{etapa}: quantidade", float(len(sel)), float(r["n"])),
                (f"{etapa}: valor", float(sel["amount"].sum()), float(r["v"] or 0))]
    abertas = q("SELECT COUNT(Id) n FROM Opportunity WHERE ID_NovaTech__c != null AND IsClosed = false")
    out.append(("Oportunidades abertas", float((~op["stage"].str.startswith("Fechada")).sum()), float(abertas["n"])))
    return out
