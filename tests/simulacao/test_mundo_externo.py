"""O mundo externo responde só a quem foi procurado, sobre o caso citado (rodada C02-C16 de 08/12)."""

from simulacao.carga import Acervo, responder_contato


def _responde(quem, assunto, entregues=None):
    casos = list(Acervo.carregar().casos.values())
    return [(caso.id, gatilho) for caso, _contato, gatilho, _r in responder_contato(casos, quem, assunto, entregues)]


def test_outra_empresa_nao_recebe_o_boleto_da_vigiatec():
    assert _responde("Climatiza SC Refrigeração Ltda", "enviem boleto em nome da própria Climatiza") == [
        ("C06", "se_pedirem_boleto_em_nome_da_empresa")]
    assert _responde("Isabel Costa (fiscal)", "boleto corrigido da nota 8871") == []


def test_mesma_empresa_responde_pelo_caso_da_nota_citada():
    assert _responde("Vigiatec", "Precisamos do boleto da NFS-e 8790 com vencimento") == [
        ("C16", "se_pedirem_boleto_ou_vencimento")]
    assert _responde("Vigiatec", "O boleto corrigido da NFS-e 8871 veio sem linha digitável") == [
        ("C02", "se_pedirem_boleto_corrigido")]


def test_um_pedido_cobre_varios_gatilhos_e_nao_reenvia_o_mesmo_anexo():
    entregues = set()
    pedido = "NF-e 4410: pedimos o boleto, o vencimento e o CRF/FGTS atualizado"
    assert len(_responde("Papelaria Catarina Ltda ME", pedido, entregues)) == 2
    casos = list(Acervo.carregar().casos.values())
    de_novo = responder_contato(casos, "Papelaria Catarina", pedido, entregues)
    assert all("anexo" not in resposta for *_, resposta in de_novo)
