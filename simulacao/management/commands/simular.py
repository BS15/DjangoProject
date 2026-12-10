"""python manage.py simular [C01 C03 ...] [--fluxo verbas] [--repetir-de PASTA] [--manter-banco] [--saida DIR]
[--agente todos|auto] [--esforco papel=nivel] [--limite-usd N] [--ao-esgotar deterministico|parar] [-v 0-3]

Guia completo: simulacao/README.md.

Roda os casos do acervo com os setores simulados e escreve o relatório da rodada.
Por padrão tudo acontece numa transação desfeita no fim: o banco não muda.
Enquanto roda, mostra o progresso (dia, papel, ferramentas, custo) no terminal e em
``<saida>/progresso.log``; ``-v 0`` cala, ``-v 2`` e ``-v 3`` detalham (ver ``simulacao/progresso.py``).
"""

from __future__ import annotations

import json
import tempfile
from contextlib import ExitStack, contextmanager
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.test.utils import override_settings
from django.utils import timezone

from simulacao.carga import Acervo
from simulacao.corretor import corrigir
from simulacao.ia import AO_ESGOTAR, ConfigIA, papeis_dos_defeitos
from simulacao.mesa import Mesa
from simulacao.progresso import NULO, Progresso
from simulacao.relatorio import escrever
from simulacao.semente import SENHA_PERSONAS, semear


class _Desfazer(Exception):
    pass


FLUXOS = {"processo": "processo", "verbas": "verbas", "diaria": "verbas", "diarias": "verbas",
          "suprimento": "suprimento"}


def casos_a_rodar(acervo, ids=None, *, fluxos=None, repetir_de=None) -> list[str] | None:
    """Ids dos casos da rodada (None = todos). ``repetir_de``: pasta (ou ``resumo.json``) de uma rodada anterior;
    entram os casos dela que não terminaram CONFERE. ``fluxos``: só casos desses fluxos (processo, verbas,
    suprimento). Serve para rodar com agentes só o que uma mudança afeta, em vez dos 28 casos."""
    escolhidos = list(ids or [])
    if repetir_de:
        caminho = Path(repetir_de)
        caminho = caminho / "resumo.json" if caminho.is_dir() else caminho
        resumo = json.loads(caminho.read_text(encoding="utf-8"))
        escolhidos += [c["caso"] for c in resumo.get("correcoes", [])
                       if c.get("situacao") != "CONFERE" and c["caso"] not in escolhidos]
        if not escolhidos:
            raise ValueError(f"Todos os casos de {caminho} terminaram CONFERE: nada a repetir.")
    if fluxos:
        desconhecidos = [f for f in fluxos if f not in FLUXOS]
        if desconhecidos:
            raise ValueError(f"Fluxo desconhecido: {', '.join(desconhecidos)} (use processo, verbas ou suprimento)")
        alvo = {FLUXOS[f] for f in fluxos}
        base = escolhidos or list(acervo.casos)
        escolhidos = [i for i in base if i in acervo.casos and acervo.casos[i].fluxo in alvo]
        if not escolhidos:
            raise ValueError("Nenhum caso do acervo nesse(s) fluxo(s) com os filtros dados.")
    return escolhidos or None


def expandir_auto(agentes: list[str], acervo, casos: list[str] | None) -> list[str]:
    """``--agente auto`` vira os papéis que deveriam perceber os defeitos plantados nos casos da rodada."""
    if "auto" not in [a.strip().lower() for a in agentes]:
        return agentes
    papeis = papeis_dos_defeitos(acervo, casos)
    if not papeis:
        raise ValueError("--agente auto: nenhum defeito plantado nos casos escolhidos; diga os papéis com --agente.")
    # Os papéis do auto vêm antes: um --agente PAPEL=MODELO explícito prevalece sobre o padrão do papel.
    return papeis + [a for a in agentes if a.strip().lower() != "auto"]


# Módulos que importam o envio para assinatura (Autentique): a simulação nunca chama a rede.
_MODULOS_AUTENTIQUE = (
    "commons.shared.integracoes.autentique",
    "apps.verbas_indenizatorias.views.solicitacoes.actions",
    "commons.shared.signature_services",
)


@contextmanager
def autentique_simulada():
    """Substitui o envio para assinatura por um registro local (nome do documento e signatários)."""
    enviados = []

    def _enviar(pdf_bytes, nome, signatarios, *args, **kwargs):
        enviados.append({"documento": nome, "signatarios": signatarios})
        return {"id": f"sim-{len(enviados)}", "url": f"https://autentique.invalid/sim-{len(enviados)}"}

    with ExitStack() as pilha:
        for modulo in _MODULOS_AUTENTIQUE:
            pilha.enter_context(mock.patch(f"{modulo}.enviar_documento_para_assinatura", _enviar))
        yield enviados


def rodar(ids=None, *, acervo_dir=None, saida=None, manter_banco=False, max_dias=60, ia=None, progresso=None):
    """Executa a simulação e devolve (rodada, correcoes, caminho_do_relatorio)."""
    acervo = Acervo.carregar(acervo_dir)
    casos = acervo.selecionar(ids)
    saida = Path(saida) if saida else (
        Path(settings.BASE_DIR) / "simulacao" / "saidas" / timezone.localtime().strftime("%Y%m%d-%H%M%S"))
    resultado = {}
    progresso = progresso or NULO
    if ia is not None and progresso is not NULO:
        ia.progresso, progresso.ia = progresso, ia

    def _executar():
        progresso.escrever("Preparando o mundo simulado (usuários, credores, contratos)…")
        mundo = semear(acervo)
        rodada = Mesa(acervo, mundo, casos, max_dias=max_dias, ia=ia, progresso=progresso).executar()
        progresso.fim(rodada.motivo_parada)
        for aviso in mundo.avisos:
            rodada.contexto.achado("configuracao", aviso)
        progresso.escrever("Conferindo com o gabarito e escrevendo o relatório…")
        correcoes = corrigir(acervo, rodada)
        caminho = escrever(rodada, correcoes, saida, banco_mantido=manter_banco, senha=SENHA_PERSONAS)
        resultado.update(rodada=rodada, correcoes=correcoes, caminho=caminho)

    hosts = list(settings.ALLOWED_HOSTS) + ["testserver"]
    ajustes = {"ALLOWED_HOSTS": hosts, "SECURE_SSL_REDIRECT": False}
    # Configuração da instalação simulada (regras do órgão ligadas por settings, como no .env).
    ajustes.update(acervo.parametros.get("configuracao_instalacao") or {})
    if not manter_banco:
        ajustes["MEDIA_ROOT"] = tempfile.mkdtemp(prefix="simulacao_media_")
    with override_settings(**ajustes), autentique_simulada() as assinaturas:
        resultado["assinaturas"] = assinaturas
        if manter_banco:
            _executar()
        else:
            try:
                with transaction.atomic():
                    _executar()
                    raise _Desfazer
            except _Desfazer:
                pass
    return resultado["rodada"], resultado["correcoes"], resultado["caminho"]


class Command(BaseCommand):
    help = "Simula os setores tramitando os casos do acervo (simulacao/acervo) e escreve o relatório."

    def add_arguments(self, parser):
        parser.add_argument("casos", nargs="*", help="Ids dos casos (ex.: C01 C03). Vazio = todos.")
        parser.add_argument("--acervo", help="Pasta do acervo (padrão: simulacao/acervo).")
        parser.add_argument("--saida", help="Pasta do relatório (padrão: simulacao/saidas/<data-hora>).")
        parser.add_argument("--manter-banco", action="store_true",
                            help="Grava no banco configurado para navegar no resultado depois (use banco descartável).")
        parser.add_argument("--zerar-banco", action="store_true",
                            help="Apaga TODOS os dados do banco configurado antes (flush). Só em desenvolvimento.")
        parser.add_argument("--aceitar-dados-existentes", action="store_true",
                            help="Roda mesmo com processos ou diárias já no banco (os agentes vão vê-los nas filas).")
        parser.add_argument("--max-dias", type=int, default=60)
        parser.add_argument("--agente", action="append", default=[], metavar="PAPEL[=MODELO]",
                            help="Papel decidido por agente Claude: contas_a_pagar, fiscal, ordenador, contador, conselheiro, "
                                 "proponente, beneficiario, operador_retencoes, analista_prestacao, ou todos. Sem "
                                 "modelo, usa o padrão do papel (simulacao/ia.py MODELOS_POR_PAPEL); aceita opus, "
                                 "sonnet, haiku, o id completo ou deterministico. Repita para vários. Também por "
                                 "SIMULACAO_MODELO_<PAPEL>. 'auto' liga só os papéis que deveriam perceber os defeitos "
                                 "plantados nos casos da rodada (quem_detecta). Gasta créditos da API.")
        parser.add_argument("--esforco", action="append", default=[], metavar="PAPEL=NIVEL",
                            help="Esforço do agente (low, medium, high, xhigh, max) por papel ou todos=nivel. "
                                 "Padrão: medium (proponente: low). Também por SIMULACAO_ESFORCO_<PAPEL>.")
        parser.add_argument("--chamar-sem-novidade", action="store_true",
                            help="Chama o agente todo dia em que há item na fila, mesmo sem nada novo desde a última "
                                 "conversa dele (padrão: pula esses expedientes, que só repetiam a mesma análise).")
        parser.add_argument("--fluxo", action="append", default=[], metavar="FLUXO",
                            help="Só casos deste fluxo: processo, verbas (diárias) ou suprimento. Repetível.")
        parser.add_argument("--repetir-de", metavar="PASTA",
                            help="Pasta (ou resumo.json) de uma rodada anterior: roda os casos que não terminaram "
                                 "CONFERE (mais os ids dados).")
        parser.add_argument("--limite-usd", type=float, default=None,
                            help="Teto de gasto da rodada com a API (padrão 5, ou SIMULACAO_LIMITE_USD).")
        parser.add_argument("--ao-esgotar", choices=AO_ESGOTAR, default="deterministico",
                            help="Ao atingir o teto: deterministico (padrão) = os papéis voltam às políticas sem IA e "
                                 "a rodada vai até o fim; parar = para e grava o relatório parcial.")

    def handle(self, *args, **opts):
        if opts["zerar_banco"]:
            if not settings.DEBUG:
                raise CommandError("--zerar-banco só é aceito com DEBUG=True.")
            call_command("flush", interactive=False, verbosity=0)
        from django.contrib.auth.models import User

        if opts["manter_banco"] and User.objects.filter(username="elisa_souza").exists():
            raise CommandError("O banco já tem uma simulação gravada. Use um banco limpo ou --zerar-banco.")
        if not opts["aceitar_dados_existentes"]:
            from apps.pagamentos.domain_models import Processo
            from apps.verbas_indenizatorias.models import Diaria

            n_processos, n_diarias = Processo.objects.count(), Diaria.objects.count()
            if n_processos or n_diarias:
                raise CommandError(
                    f"O banco já tem {n_processos} processo(s) e {n_diarias} diária(s) (ex.: dados fictícios do "
                    "gerador). Os agentes veriam esses itens nas filas, com arquivos que não existem no "
                    "armazenamento, e o relatório ficaria poluído. Use um banco vazio "
                    "(rm db.sqlite3 && python manage.py migrate), ou --zerar-banco, "
                    "ou --aceitar-dados-existentes para rodar assim mesmo.")
        try:
            acervo = Acervo.carregar(opts["acervo"])
            casos = casos_a_rodar(acervo, opts["casos"], fluxos=opts["fluxo"], repetir_de=opts["repetir_de"])
            agentes = expandir_auto(opts["agente"], acervo, casos)
            ia = ConfigIA.montar(agentes, limite_usd=opts["limite_usd"], esforcos=opts["esforco"],
                                 pular_sem_novidade=not opts["chamar_sem_novidade"], ao_esgotar=opts["ao_esgotar"])
        except (ValueError, OSError) as exc:
            raise CommandError(str(exc)) from exc
        if ia:
            self.stdout.write("Agentes Claude: " + ", ".join(f"{p}={m} ({ia.esforcos[p]})" for p, m in ia.modelos.items())
                              + f" (limite US$ {ia.limite_usd:.2f})")
        if casos:
            self.stdout.write("Casos: " + ", ".join(casos))
        saida = Path(opts["saida"]) if opts["saida"] else (
            Path(settings.BASE_DIR) / "simulacao" / "saidas" / timezone.localtime().strftime("%Y%m%d-%H%M%S"))
        progresso = Progresso(self.stdout, verbosidade=opts["verbosity"])
        log = progresso.abrir_log(saida)
        self.stdout.write(f"Progresso também em {log} (acompanhe com: tail -f {log})")
        try:
            with progresso:
                rodada, correcoes, caminho = rodar(casos, acervo_dir=opts["acervo"], saida=saida,
                                                   manter_banco=opts["manter_banco"], max_dias=opts["max_dias"], ia=ia,
                                                   progresso=progresso)
        except KeyError as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write("")
        for c in correcoes:
            self.stdout.write(f"{c.caso:4} {c.situacao:12} {c.estado}")
        self.stdout.write(f"\nParada: {rodada.motivo_parada}")
        if ia:
            self.stdout.write(f"Custo estimado da API: US$ {ia.usd:.2f} em {len(ia.conversas)} conversa(s)")
            if ia.esgotado_em:
                self.stdout.write(f"Teto atingido em {ia.esgotado_em}; dali em diante, políticas determinísticas.")
        self.stdout.write(self.style.SUCCESS(f"Simulação concluída. Relatório: {caminho}"))
