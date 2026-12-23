"""Prompts do classificador (duas chamadas: pesquisa com Google Search -> classificação estruturada)."""
from app.config import CAMPOS_EVENTO, CAMPOS_PADRAO, campos_da, perfil, taxonomia
from app.classify.schemas import ConteudoExtraido


def _bloco_conteudo(c: ConteudoExtraido) -> str:
    texto = (c.texto or "").strip()
    return (
        f"URL do post: {c.url}\n"
        f"Plataforma: {c.plataforma}\n"
        f"Título: {c.titulo or '-'}\n"
        f"Autor/perfil: {c.autor or '-'}\n"
        f"Data de publicação: {c.data_publicacao or '-'}\n"
        f"Nota de quem salvou: {c.nota or '(nenhuma)'}\n"
        f"--- Texto/legenda ---\n{texto or '(sem texto extraído)'}\n"
    )


PESQUISA_SYSTEM = (
    f"Você é um assistente de pesquisa para a curadoria de {perfil()}. "
    "Recebe o conteúdo de um post de rede social ou de uma página web. Sua tarefa é usar a busca do Google "
    "para localizar a FONTE ORIGINAL de tudo o que o post menciona: site, ferramenta, artigo, estudo, "
    "notícia, curso, evento, edital ou chamada de trabalhos. Responda em português."
)


def prompt_pesquisa(c: ConteudoExtraido) -> str:
    return (
        _bloco_conteudo(c)
        + "\n\nFaça a pesquisa e responda com:\n"
        "1. Quais sites/ferramentas/artigos/eventos o post menciona (mesmo que só pelo nome ou por '@').\n"
        "2. Para cada um, a URL oficial/original encontrada. Prefira o site do criador, o repositório, "
        "o artigo ou o edital, nunca agregadores ou outro post sobre o assunto.\n"
        "3. Se for evento/chamada: nome oficial, datas de realização, prazo de inscrição/submissão, "
        "local/formato e link do edital, conforme a página oficial.\n"
        "4. Data de publicação do conteúdo original, se encontrar.\n"
        "Se o post não menciona nada externo, diga isso claramente. Não invente URLs."
    )


PLANO_SYSTEM = (
    f"Você prepara buscas na web para a curadoria de {perfil()}. "
    "Lê um post de rede social ou uma página e decide o que pesquisar para achar a FONTE ORIGINAL "
    "do que ele menciona. Responda em JSON seguindo o schema."
)


def prompt_plano(c: ConteudoExtraido) -> str:
    return (
        _bloco_conteudo(c)
        + "\n\nListe em `mencoes` tudo de externo que o post cita: site, ferramenta, app, artigo, estudo, "
        "notícia, curso, evento, edital, chamada de trabalhos, perfil de criador. Vale mesmo se citado só pelo nome ou por '@'.\n"
        "Em `consultas`, escreva até 3 buscas CURTAS (3 a 6 palavras), cada uma para achar o site oficial ou a página "
        "original de uma menção. Use só o nome próprio + o autor/instituição principal (ex.: 'Evolution of Trust Nicky Case'), "
        "sem palavras genéricas como 'jogo', 'site' ou 'incrível'. Para eventos: nome do evento + 'call for papers' "
        "(ex.: 'Art Machines 4 call for papers').\n"
        "Se o post não cita nada externo (ex.: inspiração visual pura), devolva `consultas` vazia."
    )


EVENTO_SYSTEM = (
    "Você extrai dados de eventos e chamadas de trabalhos a partir do texto da página oficial. "
    "Responda em JSON seguindo o schema. Use null quando a informação não estiver no texto; nunca invente datas."
)


def prompt_evento(pagina: str, url_pagina: str, atual: dict) -> str:
    return (
        f"Página oficial: {url_pagina}\n"
        f"Dados já conhecidos (podem estar incompletos): {atual}\n\n"
        "Extraia da página: nome oficial do evento, data(s) de realização, prazo de inscrição/submissão "
        "(o mais próximo ainda relevante, se houver vários), local/formato (presencial, online ou híbrido) "
        "e o link de inscrição/edital, se aparecer no texto. Datas em AAAA-MM-DD; intervalos como "
        "'AAAA-MM-DD a AAAA-MM-DD'.\n\n"
        f"--- Texto da página ---\n{pagina}"
    )


def _bloco_categorias() -> str:
    linhas = []
    for nome, cat in taxonomia().items():
        tags = ", ".join(f'"{t}"' for t in cat["tags"])
        limite = " (escolha EXATAMENTE 1)" if cat.get("max_tags") == 1 else ""
        linhas.append(f'- {nome} (aba "{cat["aba"]}"): {cat["descricao"]}\n  Tags permitidas{limite}: {tags or "(nenhuma)"}')
        campos = campos_da(nome)
        pedidos = [c for c in ("titulo_resumo", "descricao_en") if c in campos]
        if campos & CAMPOS_EVENTO:
            pedidos.append("evento")
        if pedidos:
            linhas.append("  Preencha também: " + ", ".join(f"`{c}`" for c in pedidos))
        for col in cat["colunas"]:
            if col["campo"] not in CAMPOS_PADRAO and col.get("instrucao"):
                linhas.append(f'  Campo personalizado `{col["campo"]}` ({col["coluna"]}): {col["instrucao"]}')
        if cat.get("so_com_nota"):
            linhas.append("  Use esta categoria SOMENTE se a nota de quem salvou pedir; sem isso, escolha outra.")
        if cat.get("instrucoes"):
            linhas.append(f'  Orientação: {cat["instrucoes"]}')
    return "\n".join(linhas)


CLASSIFICACAO_SYSTEM = (
    f"Você classifica itens salvos para a curadoria de {perfil()} e devolve JSON "
    "seguindo o schema. Todas as descrições são em português do Brasil, exceto `descricao_en`."
)


def prompt_classificacao(c: ConteudoExtraido, pesquisa: str, fontes: list[dict], com_imagem: bool = False) -> str:
    fontes_txt = "\n".join(f"- {f['titulo']}: {f['url']}" for f in fontes) or "(nenhuma)"
    imagem = ("## Imagem\nA miniatura/capa do post está anexada a esta mensagem.\n\n" if com_imagem
              else "## Imagem\n(nenhuma imagem disponível)\n\n")
    return imagem + (
        "## Categorias\n" + _bloco_categorias() + "\n\n"
        "## Regras\n"
        "- `tags`: use somente valores da lista da categoria escolhida, escritos exatamente como na lista.\n"
        "- `descricao_pt`: explique do que se trata e possíveis usos para a curadoria (2 a 4 frases). "
        "- `descricao_en`, `titulo_resumo` e `evento`: preencha só quando a categoria escolhida pedir; "
        "caso contrário null. `titulo_resumo` no formato 'Título curto — resumo de 1 frase'. Datas em AAAA-MM-DD quando possível.\n"
        "- `personalizados`: um item para cada campo personalizado da categoria escolhida, seguindo a orientação dele. "
        "Se a informação não existir, deixe o valor vazio; nunca invente.\n"
        "- `fonte_original` e `links_relacionados`: use APENAS URLs que aparecem na pesquisa ou nas fontes abaixo. "
        "Não invente. Prefira o site oficial/do criador/do edital a matérias sobre o assunto e ignore resultados "
        "que não correspondem ao que o post cita. Se não houver fonte externa, `fonte_original` = null.\n"
        "- `links_relacionados`: no máximo 3, e só links realmente úteis (repositório oficial, artigo, edital, "
        "página de inscrição). Nunca inclua cópias, forks, espelhos ou outros posts sobre o mesmo assunto.\n"
        "- A nota de quem salvou tem prioridade sobre sua interpretação.\n"
        "- Aspectos visuais (cores, tipografia, composição, enquadramento): descreva SOMENTE o que estiver na "
        "imagem anexada. Se não houver imagem anexada, não afirme nada sobre a aparência: "
        "descreva só o que a nota e o texto indicam para observar.\n\n"
        "## Item\n" + _bloco_conteudo(c) + "\n"
        "## Resultado da pesquisa web\n" + (pesquisa.strip() or "(sem resultado)") + "\n\n"
        "## Fontes encontradas pela busca\n" + fontes_txt + "\n"
    )
