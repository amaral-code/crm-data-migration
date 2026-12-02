"""Cada regra de limpeza, com os formatos sujos que o gerador produz e os que um cadastro real tem."""
import pytest

from migracao.limpeza import caixa, email, espacos, telefone


@pytest.mark.parametrize("sujo, limpo", [
    ("  Siqueira S/A ", "Siqueira S/A"),
    ("Casa  Grande ", "Casa Grande"),
    ("\tMaria\n", "Maria"),
    ("   ", None),
    (None, None),
])
def test_espacos(sujo, limpo):
    assert espacos(sujo) == limpo


@pytest.mark.parametrize("sujo, limpo", [
    ("DA ROCHA DA CUNHA - ME", "da Rocha da Cunha - ME"),
    ("da rocha da cunha - me", "da Rocha da Cunha - ME"),
    ("SIQUEIRA S/A", "Siqueira S/A"),
    ("PEIXOTO MONTEIRO S.A.", "Peixoto Monteiro S.A."),
    ("CARLOS EDUARDO", "Carlos Eduardo"),
    ("joão pedro", "João Pedro"),
    # caixa mista já está como a pessoa quis: não há como saber mais
    ("da Paz", "da Paz"),
    ("McDonald", "McDonald"),
])
def test_caixa(sujo, limpo):
    assert caixa(sujo) == limpo


@pytest.mark.parametrize("sujo", ["(47) 97064-7395", "47 97064 7395", "04797064 7395", "+55 47 97064-7395",
                                  "+5547970647395", "47970647395"])
def test_telefone_vira_e164(sujo):
    assert telefone(sujo) == "+5547970647395"


@pytest.mark.parametrize("sujo", ["123", "+1 415 555 0100", None, ""])
def test_telefone_fora_do_padrao_fica_vazio(sujo):
    assert telefone(sujo) is None


@pytest.mark.parametrize("sujo, limpo", [
    ("Milena.Ramos@Sampaio.example", "milena.ramos@sampaio.example"),
    ("milena.ramos@@sampaio.example", "milena.ramos@sampaio.example"),
    ("milena.ramos@sampaio,example", "milena.ramos@sampaio.example"),
    (" MILENA.RAMOS@SAMPAIO.EXAMPLE ", "milena.ramos@sampaio.example"),
])
def test_email_com_conserto_certo(sujo, limpo):
    assert email(sujo) == limpo


def test_email_sem_arroba_nao_e_inventado():
    # não dá para saber onde o @ ficava: vazio é melhor que um e-mail errado no CRM
    assert email("milena.ramossampaio.example") is None


def test_arroba_volta_pelo_dominio_dos_colegas_da_conta():
    import pandas as pd

    from migracao.limpeza import recuperar_arroba
    original = pd.Series(["ana.lima.51alves.example", "bia.reis@alves.example", "caio.dias@alves.example",
                          "davi.sousa.9pires.example"])
    limpo = original.map(email)
    conta = pd.Series(["ACC-1", "ACC-1", "ACC-1", "ACC-2"])
    out = recuperar_arroba(original, limpo, conta)
    assert out[0] == "ana.lima.51@alves.example"
    assert pd.isna(out[3])  # conta sem colega com e-mail válido: não há de onde tirar o domínio
