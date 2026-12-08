"""Semeia o banco com o "mundo" do acervo: catálogos, grupos, usuários, credores e códigos de imposto.

Tudo vem do acervo (configuração do órgão simulado). O código não conhece nomes de pessoas,
empresas nem alíquotas.
"""

from __future__ import annotations

import io
import re
from dataclasses import dataclass, field
from decimal import Decimal

from django.contrib.auth.models import Group, User
from django.core.management import call_command

from apps.cadastros.models import CargosFuncoes, ContasBancarias, Credor
from apps.pagamentos.domain_models import SubtiposPagamento
from apps.retencoes.models import CodigosImposto, DadosContribuinte
from apps.verbas_indenizatorias.models import (
    MeiosDeTransporte,
    Tabela_Valores_Unitarios_Verbas_Indenizatorias,
    TiposDeVerbasIndenizatorias,
)

from .carga import Acervo

SENHA_PERSONAS = "simulacao"  # só para entrar no GeCap de dev e olhar o resultado (--manter-banco)


@dataclass
class Mundo:
    """Objetos do banco criados para o acervo, por chave do acervo."""

    usuarios: dict[str, User] = field(default_factory=dict)
    credores: dict[str, Credor] = field(default_factory=dict)
    codigos_imposto: list[tuple[dict, CodigosImposto]] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    meios_de_transporte: dict[str, MeiosDeTransporte] = field(default_factory=dict)  # termo do pedido → meio

    def usuario(self, chave: str) -> User:
        return self.usuarios[chave]

    def chave_do_usuario(self, usuario: User) -> str:
        return next((c for c, u in self.usuarios.items() if u.pk == usuario.pk), usuario.username)


def _so_digitos(valor: str) -> str:
    return re.sub(r"\D", "", valor or "")


def _conta(dados: dict | None, titular: Credor) -> ContasBancarias | None:
    if not dados:
        return None
    return ContasBancarias.objects.create(
        titular=titular, banco=dados.get("banco"), agencia=dados.get("agencia"), conta=dados.get("conta"),
    )


def semear(acervo: Acervo) -> Mundo:
    call_command("setup_headstart", stdout=io.StringIO())
    mundo = Mundo()

    diarias = acervo.parametros.get("diarias", {}) or {}
    tipo_diaria, _ = TiposDeVerbasIndenizatorias.objects.get_or_create(tipo_de_verba_indenizatoria="DIÁRIA")
    cargos = {}
    for cargo_nome, valor in (diarias.get("valor_unitario_por_cargo") or {}).items():
        cargo, _ = CargosFuncoes.objects.get_or_create(grupo="SIMULAÇÃO", cargo_funcao=cargo_nome.upper())
        Tabela_Valores_Unitarios_Verbas_Indenizatorias.objects.create(
            tipo=tipo_diaria, cargo_funcao=cargo, valor_unitario=Decimal(str(valor)))
        cargos[cargo_nome] = cargo
    for termo, meio in (diarias.get("meios_de_transporte") or {}).items():
        objeto, _ = MeiosDeTransporte.objects.get_or_create(meio_de_transporte=meio["nome"])
        if objeto.gera_reembolso_combustivel != bool(meio.get("gera_reembolso")):
            objeto.gera_reembolso_combustivel = bool(meio.get("gera_reembolso"))
            objeto.save(update_fields=["gera_reembolso_combustivel"])
        mundo.meios_de_transporte[termo] = objeto

    for chave, pessoa in acervo.pessoas.items():
        primeiro, *resto = pessoa["nome"].split(" ")
        usuario = User.objects.create_user(
            username=chave, password=SENHA_PERSONAS, first_name=primeiro, last_name=" ".join(resto),
            email=f"{chave}@simulacao.invalid",
        )
        for nome_grupo in pessoa.get("grupos", []):
            grupo = Group.objects.filter(name=nome_grupo).first()
            if grupo is None:
                # Grupo citado no acervo que o setup_headstart não cria (ex.: FISCAL DE CONTRATO):
                # cria vazio e registra, porque o fiscal age pelo vínculo na nota, não pelo grupo.
                grupo = Group.objects.create(name=nome_grupo)
                mundo.avisos.append(f"Grupo '{nome_grupo}' não existe no setup_headstart; criado sem permissões.")
            usuario.groups.add(grupo)
        mundo.usuarios[chave] = usuario
        if pessoa.get("credor_pf"):
            credor = Credor.objects.create(
                nome=pessoa["nome"][:50], cpf_cnpj=_so_digitos(pessoa["cpf"]), tipo="PF", usuario=usuario,
                cargo_funcao=cargos.get(pessoa.get("cargo", "")),
            )
            credor.conta = _conta(pessoa.get("conta"), credor)
            credor.save(update_fields=["conta"])
            mundo.credores[chave] = credor

    for chave, dados in acervo.credores.items():
        if dados.get("cadastrado_no_gecap") is False:
            continue
        credor = Credor.objects.create(
            nome=dados["nome"][:50], cpf_cnpj=_so_digitos(dados["cnpj"]), tipo="PJ",
            chave_pix=(dados.get("pix") or None),
        )
        credor.conta = _conta(dados.get("conta"), credor)
        credor.save(update_fields=["conta"])
        mundo.credores[chave] = credor

    recolhimento = acervo.parametros.get("recolhimento_de_retencoes") or {}
    arrecadadores = {}
    for chave, dados in (recolhimento.get("orgaos_arrecadadores") or {}).items():
        arrecadadores[chave] = Credor.objects.create(nome=dados["nome"][:50], cpf_cnpj=_so_digitos(dados["cnpj"]),
                                                     tipo="PJ")
    prazos = recolhimento.get("prazos") or {}
    for dados in acervo.parametros.get("codigos_imposto", []):
        subtipo = None
        if dados.get("subtipo"):
            subtipo = SubtiposPagamento.objects.filter(subtipo_pagamento=dados["subtipo"]).first()
            if subtipo is None:
                mundo.avisos.append(f"Subtipo '{dados['subtipo']}' não existe no catálogo.")
        codigo = CodigosImposto.objects.create(
            codigo=dados["codigo"],
            serie_reinf=dados.get("serie_reinf", "NONE"),
            regra_competencia=dados.get("regra_competencia", "emissao"),
            aliquota=Decimal(str(dados["aliquota"])) if dados.get("aliquota") is not None else None,
            subtipo_pagamento=subtipo,
            natureza_rendimento=str(dados["natureza_rendimento"]) if dados.get("natureza_rendimento") else None,
            # Configuração do recolhimento no código (admin): quem recebe a guia e o dia do vencimento legal.
            credor_recolhimento=arrecadadores.get((prazos.get(str(dados["codigo"])) or {}).get("credor")),
            dia_vencimento_recolhimento=(prazos.get(str(dados["codigo"])) or {}).get("dia"),
        )
        mundo.codigos_imposto.append((dados, codigo))
    # Identificação do órgão na EFD-Reinf (Dados do Contribuinte), a partir de mundo/orgao.yaml.
    orgao = acervo.orgao or {}
    if orgao.get("cnpj") and not DadosContribuinte.objects.exists():
        DadosContribuinte.objects.create(cnpj=_so_digitos(orgao["cnpj"]), razao_social=orgao.get("nome", "")[:255])
    return mundo


def codigo_imposto_para(mundo: Mundo, chave_na_nota: str, municipio: str | None) -> CodigosImposto | None:
    """Código cadastrado para uma retenção destacada na nota (ISS depende do município)."""
    candidatos = [(d, c) for d, c in mundo.codigos_imposto if d.get("chave_na_nota") == chave_na_nota]
    for dados, codigo in candidatos:
        if not dados.get("municipio") or dados["municipio"] == municipio:
            return codigo
    return None
