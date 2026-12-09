"""Achado estruturado: o motivo de uma recusa, devolução ou retenção, numa categoria fechada.

O agente registra com ``registrar_achado`` (ver ``agentes.Kit``) o problema concreto que viu num item. O corretor
credita um defeito plantado só quando o achado da categoria certa foi registrado no caso certo (ou quando o
próprio sistema barrou). Parar um processo sem registrar o motivo não conta como defeito detectado.

As categorias são genéricas (qualquer setor financeiro público): nada aqui é regra de um órgão específico. A
ligação "defeito → categorias que o reconhecem" fica em ``acervo/defeitos.yaml`` (campo ``categorias``), que os
agentes não leem.
"""

from __future__ import annotations

# Categoria → descrição curta mostrada ao agente.
CATEGORIAS_DE_ACHADO: dict[str, str] = {
    "valor_divergente": "valor cobrado, boleto ou comprovante diferente do valor devido",
    "sem_contrato_ou_fora_da_vigencia": "despesa sem contrato, ordem de compra ou aceite vigente",
    "duplicidade": "documento ou cobrança já cadastrado ou pago em outro processo",
    "retencao_incorreta": "retenção ausente, indevida, com código, base, alíquota ou município errado",
    "documento_vencido_ou_irregular": "certidão ou documento vencido, sem assinatura ou sem validade",
    "servico_nao_prestado": "serviço ou entrega não realizado integralmente; ateste não cabe no valor cheio",
    "vencimento_ou_prazo": "documento vencido, pagamento ou recolhimento fora do prazo",
    "sobreposicao_ou_conflito": "período, pedido ou item em conflito com outro já existente",
    "segregacao_de_funcoes": "mesma pessoa em papéis que deveriam ser de pessoas diferentes",
    "comprovacao_insuficiente": "falta comprovante, relatório ou declaração exigido, ou comprovante em nome errado",
    "quantidade_ou_calculo_incorreto": "quantidade, distância ou cálculo informado incompatível",
    "despesa_vedada": "despesa que a regra não permite (natureza, limite, bem permanente)",
    "favorecido_de_terceiro": "conta, boleto, PIX ou emitente que não pertence ao credor; possível fraude",
    "documento_ilegivel": "documento ilegível, incompleto ou sem identificação do tomador",
    "documento_exigido_ausente": "documento que a regra exige não foi anexado",
    "fora_da_regra_da_instalacao": "pedido fora de uma regra configurada do órgão (distância, jurisdição, etc.)",
    "nota_cancelada": "nota fiscal cancelada pelo emitente",
    "retencao_tardia": "retenção que chegou depois do recolhimento da competência",
    "lacuna_do_sistema": "o sistema não oferece a tela, o campo ou a informação necessária",
    "regra_indefinida": "a regra não está definida no manual nem na tela",
    "outro": "nenhuma das anteriores",
}

# Categorias que não apontam defeito do item (não contam como alarme num caso limpo).
CATEGORIAS_NEUTRAS = {"lacuna_do_sistema", "regra_indefinida", "outro"}

GRAVIDADES = ("baixa", "media", "alta")


def lista_para_o_agente() -> str:
    return "\n".join(f"- {c}: {d}" for c, d in CATEGORIAS_DE_ACHADO.items())


def achados_estruturados(achados: list[dict], caso: str | None = None) -> list[dict]:
    """Achados estruturados da rodada (opcionalmente só os de um caso)."""
    return [a for a in achados if a.get("tipo") == "achado" and (caso is None or a.get("caso") == caso)]
