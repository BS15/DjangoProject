"""Sinais do domínio de retenções.

``encargos_de_atraso``: a guia anexada a um recolhimento cobra multa e juros (valor da guia maior que o
imposto retido). A guia é paga inteira no processo de recolhimento, com a sua documentação; como órgão
público não arca com encargos de atraso, o valor deve ser ressarcido pelo servidor responsável. O
registro desse ressarcimento é do fluxo de valores a receber, que se conecta a este sinal.

Argumentos: ``recolhimento`` (DocumentoPagamentoImposto), ``valor`` (Decimal: multa e juros; 0 quando a
guia foi trocada por uma sem encargos), ``usuario``.
"""

from django.dispatch import Signal

encargos_de_atraso = Signal()
