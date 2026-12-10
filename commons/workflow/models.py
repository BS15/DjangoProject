"""Modelos do motor: trilha de transições e mixin para entidades com workflow (ADR-0003)."""

from __future__ import annotations

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import ValidationError
from django.db import models


class TransicaoRegistro(models.Model):
    """Uma linha por transição executada: quem moveu o quê, de onde, para onde, com que papel."""

    content_type = models.ForeignKey(ContentType, on_delete=models.PROTECT)
    object_id = models.PositiveBigIntegerField()
    workflow = models.CharField(max_length=60)
    workflow_versao = models.CharField(max_length=40)
    transicao = models.CharField(max_length=60)
    estado_origem = models.CharField(max_length=60, blank=True)
    estado_destino = models.CharField(max_length=60)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                related_name="transicoes_workflow")
    papel = models.CharField(max_length=60, blank=True)
    justificativa = models.TextField(blank=True)
    dados = models.JSONField(default=dict, blank=True)
    criado_em = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "Registro de transição"
        verbose_name_plural = "Registros de transição"
        ordering = ["criado_em", "id"]
        indexes = [models.Index(fields=["content_type", "object_id", "criado_em"])]

    def __str__(self):
        return f"{self.workflow}:{self.transicao} #{self.object_id} {self.estado_origem}→{self.estado_destino}"

    @classmethod
    def do_objeto(cls, obj):
        """Histórico de transições de um objeto, em ordem cronológica."""
        return cls.objects.filter(content_type=ContentType.objects.get_for_model(obj), object_id=obj.pk)


class WorkflowQuerySet(models.QuerySet):
    """Impede que mutações em massa alterem ``estado`` sem passar pelo motor."""

    def update(self, **kwargs):
        if "estado" in kwargs or "workflow_versao" in kwargs:
            raise ValidationError("O estado só muda por transição do motor de workflow (update() bloqueado).")
        return super().update(**kwargs)

    def bulk_update(self, objs, fields, batch_size=None):
        if "estado" in fields or "workflow_versao" in fields:
            raise ValidationError("O estado só muda por transição do motor de workflow (bulk_update() bloqueado).")
        return super().bulk_update(objs, fields, batch_size=batch_size)


class DominioSeladoQuerySet(WorkflowQuerySet):
    """Bloqueia toda mutação em massa: o domínio só muda por entidade (save/clean) e pelo motor.

    Usado por modelos cujos invariantes vivem em ``save()`` (selo pós-pagamento, ``full_clean``):
    ``update``/``bulk_update``/``bulk_create`` contornariam essas regras.
    """

    def update(self, **kwargs):
        raise ValidationError(
            "Mutações em massa via update() são proibidas neste domínio. "
            "Use métodos de entidade/serviço com validações de negócio."
        )

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError(
            "Mutações em massa via bulk_update() são proibidas neste domínio. "
            "Use métodos de entidade/serviço com validações de negócio."
        )

    def bulk_create(self, objs, batch_size=None, ignore_conflicts=False, update_conflicts=False, update_fields=None,
                    unique_fields=None):
        raise ValidationError(
            "Inserções em massa via bulk_create() são proibidas neste domínio. "
            "Use criação canônica por entidade para garantir invariantes."
        )


class ObjetoComWorkflow(models.Model):
    """Mixin abstrato para entidades com ciclo de vida governado pelo motor.

    A subclasse define ``WORKFLOW = "<nome>"``. Atribuir ``estado`` diretamente e salvar levanta
    erro: a única forma de mudar estado é ``get_workflow(obj).executar(...)`` (ou ``iniciar``).
    """

    WORKFLOW: str = ""
    # True: um registro novo salvo sem estado entra no estado inicial (com ``__inicio__`` na trilha),
    # para modelos criados por formulários e serviços que só chamam ``save()``.
    INICIAR_AO_CRIAR: bool = False

    estado = models.CharField("Estado", max_length=60, db_index=True, blank=True, default="")
    workflow_versao = models.CharField("Versão do workflow", max_length=40, blank=True, default="")

    objects = WorkflowQuerySet.as_manager()

    class Meta:
        abstract = True

    @classmethod
    def from_db(cls, db, field_names, values):
        instancia = super().from_db(db, field_names, values)
        instancia._estado_carregado = instancia.__dict__.get("estado")
        return instancia

    def save(self, *args, **kwargs):
        if self.INICIAR_AO_CRIAR and self.pk is None and not self.estado and not getattr(self, "_transicao_em_curso", False):
            from .api import get_workflow

            get_workflow(self).iniciar(self, getattr(self, "_usuario_workflow", None))  # chama save() de novo
            return
        if not getattr(self, "_transicao_em_curso", False):
            carregado = getattr(self, "_estado_carregado", None)
            if self.pk is not None and carregado is not None and self.estado != carregado:
                raise ValidationError({"estado": "O estado só muda por transição do motor de workflow."})
            if self.pk is None and self.estado:
                raise ValidationError({"estado": "Use get_workflow(obj).iniciar(obj, usuario) para criar no estado inicial."})
        super().save(*args, **kwargs)
        self._estado_carregado = self.estado

    # -- atalhos ----------------------------------------------------------------
    def iniciar_fluxo(self, usuario=None, *, estado=None):
        """Salva o registro novo no estado inicial (ou num estado de entrada) e registra o início."""
        from .api import get_workflow

        return get_workflow(self).iniciar(self, usuario, estado=estado)

    def transicionar(self, transicao, usuario, *, justificativa="", dados=None, automatica=False):
        """Executa a transição pelo motor (papel, origem, guardas, efeitos e trilha)."""
        from .api import get_workflow

        return get_workflow(self).executar(
            self, transicao, usuario, justificativa=justificativa, dados=dados, automatica=automatica,
        )

    @property
    def rotulo_estado(self) -> str:
        """Rótulo do estado atual na definição (o código, se o estado não estiver nela)."""
        from .api import get_workflow

        if not self.estado:
            return ""
        estado = get_workflow(self).definicao.estados.get(self.estado)
        return estado.rotulo if estado else self.estado


    @property
    def workflow(self):
        from .api import get_workflow
        return get_workflow(self)

    @property
    def estado_def(self):
        """``Estado`` da definição (rótulo, bloqueio, selado, marco, fila...)."""
        return self.workflow.estado(self)


class AvisoReconhecido(models.Model):
    """Aviso que não bloqueia e que o usuário reconheceu ("Estou ciente") para seguir.

    Fica ligado ao objeto de negócio (processo, suprimento, valor a receber...) para a auditoria, o
    painel de risco do Conselho Fiscal e o manual do setor (avisos recorrentes viram caminho modelado).
    """

    content_type = models.ForeignKey(ContentType, on_delete=models.PROTECT)
    object_id = models.PositiveBigIntegerField()
    codigo = models.CharField(max_length=60, db_index=True)
    mensagem = models.TextField()
    contexto = models.CharField(max_length=80, blank=True, help_text="Tela ou ação em que o aviso foi reconhecido.")
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                                related_name="avisos_reconhecidos")
    criado_em = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        verbose_name = "Aviso reconhecido"
        verbose_name_plural = "Avisos reconhecidos"
        ordering = ["criado_em", "id"]
        indexes = [models.Index(fields=["content_type", "object_id"])]

    def __str__(self):
        return f"{self.codigo} #{self.object_id}"

    @classmethod
    def do_objeto(cls, obj):
        return cls.objects.filter(content_type=ContentType.objects.get_for_model(obj), object_id=obj.pk)
