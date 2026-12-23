"""Modelos de dados do classificador.

`Classificacao` é enviado ao Gemini como `response_schema`, então mantenha-o
simples: sem valores default, sem dicts livres, só str / list[str] / Optional / Enum.
"""
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field

from app import config

# As categorias vêm de config/taxonomia.yaml (ou taxonomia.local.yaml): personalize lá.
Categoria = Enum("Categoria", {nome: nome for nome in config.taxonomia()}, type=str)


class ConteudoExtraido(BaseModel):
    """O que a etapa de extração entrega ao classificador."""
    url: str
    plataforma: str = "web"              # instagram | tiktok | youtube | web
    titulo: Optional[str] = None
    texto: Optional[str] = None          # legenda/descrição completa ou texto principal do artigo
    autor: Optional[str] = None          # perfil / canal / site
    data_publicacao: Optional[str] = None  # AAAA-MM-DD quando disponível
    nota: Optional[str] = None           # sua observação enviada no Telegram
    imagem_url: Optional[str] = None     # miniatura/capa (yt-dlp) ou og:image; vai junto para o Gemini


class PlanoPesquisa(BaseModel):
    """1ª chamada (modo busca gratuita): o que procurar na web."""
    mencoes: list[str] = Field(description="Sites, ferramentas, artigos, estudos, eventos ou editais citados no post, pelo nome")
    consultas: list[str] = Field(description="De 0 a 3 consultas curtas de busca web para achar a fonte original de cada menção")


class DadosEvento(BaseModel):
    nome_evento: Optional[str] = Field(description="Nome oficial do evento ou chamada")
    data_evento: Optional[str] = Field(description="Data(s) de realização, ex.: 2027-03-10 a 2027-03-12")
    deadline: Optional[str] = Field(description="Prazo de inscrição/submissão, AAAA-MM-DD se possível")
    local_formato: Optional[str] = Field(description="Cidade/instituição e se é presencial, online ou híbrido")
    link_inscricao: Optional[str] = Field(description="URL do edital, inscrição ou site oficial")


class CampoPersonalizado(BaseModel):
    campo: str = Field(description="Nome interno do campo, exatamente como listado na categoria")
    valor: str = Field(description="Texto da célula; vazio se não houver informação")


class Classificacao(BaseModel):
    categoria: Categoria = Field(description="Identificador de uma das categorias listadas")
    motivo_categoria: str = Field(description="Uma frase em português explicando a escolha")
    descricao_pt: str = Field(description="Resumo em português: do que se trata e possíveis usos (2 a 4 frases)")
    descricao_en: Optional[str] = Field(description="Mesmo resumo em inglês. Preencher SOMENTE se a categoria pedir `descricao_en`")
    titulo_resumo: Optional[str] = Field(description="Título curto + 1 frase de resumo. Preencher SOMENTE se a categoria pedir `titulo_resumo`")
    tags: list[str] = Field(description="Tags escolhidas APENAS da lista permitida para a categoria")
    fonte_original: Optional[str] = Field(description="URL real da fonte original (site, ferramenta, artigo, edital) encontrada na pesquisa")
    links_relacionados: list[str] = Field(description="Outras URLs relevantes encontradas na pesquisa")
    data_publicacao: Optional[str] = Field(description="Data de publicação do post/artigo, AAAA-MM-DD")
    evento: Optional[DadosEvento] = Field(description="Preencher SOMENTE se a categoria pedir `evento`")
    personalizados: list[CampoPersonalizado] = Field(description="Campos personalizados da categoria escolhida; lista vazia se não houver")


class ResultadoClassificacao(BaseModel):
    """Saída final do classificador, já validada e pronta para a fila de triagem."""
    classificacao: Classificacao
    pesquisa: str                      # texto da pesquisa web (para conferência na triagem)
    fontes_pesquisa: list[dict]        # [{"titulo": ..., "url": ...}] vindas do grounding
    campos: dict[str, str]             # campo interno -> valor da célula (ver taxonomia.yaml)
    avisos: list[str] = []             # mostrados no card da triagem (ex.: link removido por não abrir)
