# Peneira Links

**Triagem de Links e Posts salvos**

Envie os links e posts que você salva no celular direto para o computador e deixe tudo pronto para ler, conferir e avaliar com calma depois. Você compartilha um post do Instagram, TikTok, YouTube ou qualquer site com um bot do Telegram. O programa lê o conteúdo, procura a fonte original na internet, classifica o item com IA e mostra tudo em uma tela de triagem no seu computador. O que você aprova vai para a aba certa de uma planilha do Google.

Antes de você começar a avaliar, o programa já lê o texto do post, pesquisa na internet para encontrar a fonte original mencionada e usa o Gemini para gerar um resumo, sugerir tags e indicar a categoria mais adequada. Depois, tudo aparece reunido em uma tela de triagem local no seu navegador, onde você pode revisar as informações, editar o que precisar, descartar o que não serve e enviar apenas o que vale a pena guardar para a aba certa da sua planilha no Google Sheets.

```
Celular → bot do Telegram → fila local → leitura do post + busca na web → IA (Gemini)
                                                                              ↓
                       Google Sheets ← você aprova, edita ou descarta ← tela de triagem
```

- **Triagem:** revise título, resumo, tags e destino antes de qualquer coisa ir para a planilha.
- **Acervo:** consulte o que já foi aprovado em cards, com busca e filtro por tags.
- **Categorias suas:** abas, colunas, tags e cores ficam em [um único arquivo](#personalize-a-taxonomia).
- **Sem repetição:** o mesmo post compartilhado de jeitos diferentes conta como um só.

## O que você vai precisar

| Requisito | Para quê | Custo |
|---|---|---|
| Computador com **Python 3.10 ou mais novo** | Rodar o programa. Testado no Windows 10 com Python 3.12 | Gratuito |
| Conta no **Telegram** | Criar o bot que recebe os links | Gratuito |
| Conta **Google** com chave do **Gemini** (AI Studio) | Classificar e resumir | Há plano gratuito, com limite diário |
| Projeto no **Google Cloud** com uma conta de serviço | Escrever na sua planilha do **Google Sheets** | Gratuito |

A busca na web usa o DuckDuckGo e não precisa de conta nem de chave.

**Conteúdo:** [Por que existe](#por-que-este-projeto-existe) · [Instalação](#instalação) · [Como usar](#como-usar) · [Personalize](#personalize-a-taxonomia) · [Decisões](#por-que-foi-feito-assim) · [Privacidade](#privacidade-e-segurança) · [Problemas comuns](#problemas-comuns) · [Código](#estrutura-do-código)

## Por que este projeto existe

Eu sempre voltava aos posts salvos nas redes sociais em busca de referências para pesquisa e produção de conteúdo, mas raramente conseguia dar a atenção devida ao que guardava ali. Como me recusava a deixar esses materiais esquecidos dentro da própria plataforma, passei a compartilhar comigo mesma os links que valiam a pena, com a intenção de abri-los depois no computador, com tempo para verificar fontes e aprofundar a leitura.

O acúmulo desses endereços sem contexto, no entanto, dificultava a retomada. Ferramentas, artigos, ideias de pauta e chamadas de eventos com prazo ficavam misturados no mesmo fluxo, exigindo um esforço manual constante para identificar onde havia parado e organizar cada referência fora da rede.

Desenvolvi o Peneira Links para dar continuidade a esse hábito de curadoria de forma mais estruturada. A captura pelo celular permanece simples, mas a leitura inicial, a busca pelas fontes originais e a pré-classificação passam a acontecer no computador, preservando a minha autonomia para decidir o que merece permanecer no acervo.

Leia também [Por que foi feito assim](#por-que-foi-feito-assim), que explica a escolha do Telegram e das outras ferramentas usadas no processo.

---

## Instalação

São cinco passos. Os comandos são para o PowerShell do Windows; no macOS e no Linux, troque `.venv\Scripts\python.exe` por `.venv/bin/python`.

### 1. Baixe e instale o programa

1. Instale o [Python](https://www.python.org/downloads/). No Windows, marque **"Add python.exe to PATH"** no instalador.
2. Nesta página do GitHub, clique em **Code → Download ZIP** e extraia a pasta (ou use `git clone`).
3. Abra o PowerShell **dentro da pasta do projeto** e rode, um por vez:

```powershell
python -m venv .venv
```
```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
```
```powershell
copy .env.example .env
```

O arquivo `.env` guarda as suas chaves. Abra-o no Bloco de Notas e preencha nos próximos passos. Edite sempre o `.env`, nunca o `.env.example`.

### 2. Crie o bot do Telegram

1. No Telegram, procure **@BotFather** e envie `/newbot`.
2. Escolha um nome e um nome de usuário terminado em `bot`.
3. Copie o token que ele enviar para `TELEGRAM_BOT_TOKEN`, no `.env`.
4. Abra a conversa com o seu bot e mande um "oi".
5. Rode a verificação abaixo. Ela mostra o seu `chat_id`, e é normal que o restante ainda apareça como `FALHOU`:

```powershell
.venv\Scripts\python.exe scripts\check_setup.py
```

6. Copie o número para `TELEGRAM_ALLOWED_CHAT_ID`, no `.env`. O bot ignora mensagens de qualquer outra conversa.

### 3. Pegue a chave do Gemini

1. Entre no [Google AI Studio](https://aistudio.google.com/) com a sua conta Google.
2. Clique em **Get API key → Create API key**.
3. Copie a chave para `GEMINI_API_KEY`, no `.env`.

Sem faturamento ativado, a conta fica no plano gratuito. Se o limite diário acabar, os links esperam na fila até a próxima vez.

### 4. Conecte o Google Sheets

1. Crie uma planilha vazia no [Google Sheets](https://sheets.google.com/).
2. O ID dela é o trecho do endereço entre `/d/` e `/edit`. Copie-o para `GOOGLE_SHEET_ID`, no `.env`.
3. No [Google Cloud Console](https://console.cloud.google.com/), crie um projeto.
4. Em **APIs e serviços → Biblioteca**, ative a **Google Sheets API** e a **Google Drive API**.
5. Em **APIs e serviços → Credenciais → Criar credenciais → Conta de serviço**, dê um nome qualquer e conclua. Não precisa de papéis.
6. Abra a conta criada e vá em **Chaves → Adicionar chave → Criar nova chave → JSON**. Um arquivo será baixado.
7. Renomeie o arquivo para `service_account.json` e coloque-o na pasta `credentials`.
8. Abra o arquivo e copie o endereço que está em `client_email`.
9. Na planilha, clique em **Compartilhar**, cole esse endereço e dê acesso de **Editor**.

Se quiser categorias próprias, [personalize a taxonomia](#personalize-a-taxonomia) agora. Depois crie as abas e os cabeçalhos automaticamente:

```powershell
.venv\Scripts\python.exe scripts\criar_abas.py
```

O script não altera abas que já têm conteúdo.

### 5. Confira tudo

```powershell
.venv\Scripts\python.exe scripts\check_setup.py
```

Se todas as linhas mostrarem `[OK]`, está pronto.

---

## Como usar

### No celular

- No Instagram, TikTok, YouTube ou navegador, toque em **Compartilhar → Telegram → seu bot**.
- **Para anotar algo,** escreva junto com o link ou mande um texto até 3 minutos depois. A nota tem prioridade sobre a interpretação da IA.
- **Para escolher o destino,** use uma palavra-chave na nota. Por exemplo, "inspiração estética" manda o item direto para essa aba.
- `/fila` mostra quantos itens há em cada etapa e `/start` mostra a ajuda.

> ⚠️ O Telegram guarda mensagens não lidas por apenas **24 horas**. Abra o programa e busque os links pelo menos uma vez por dia.

### No computador

No Windows, dê dois cliques em **`abrir_triagem.bat`**. Em qualquer sistema, você também pode rodar:

```powershell
.venv\Scripts\python.exe scripts\run_ui.py
```

O navegador abre em <http://127.0.0.1:8765>. Deixe a janela do terminal aberta: fechá-la desliga o programa.

1. Clique em **↻ Buscar novos links** para ler o Telegram e classificar o que chegou.
2. Revise cada card. Você pode trocar a aba de destino e editar os campos; o rascunho é salvo sozinho.
3. Clique em **✓ Aprovar e enviar** ou em **Descartar**. Descartados podem ser restaurados.

**Já tem links em planilhas ou cadernos?** Clique em **＋ Adicionar links** e cole o texto. O programa encontra os links, e o resto de cada linha vira a nota.

**▦ Acervo** mostra o que está na planilha. É só para consulta: edite ou apague na planilha e clique em **↻ Atualizar da planilha**.

### Pelo terminal (opcional)

| Comando | O que faz |
|---|---|
| `scripts\run_capture.py` | Lê o Telegram uma vez. Com `--loop`, fica escutando |
| `scripts\run_worker.py` | Classifica a fila. `--erros` tenta de novo os que falharam |
| `scripts\ver_fila.py --detalhe` | Mostra os itens para avaliação, coluna por coluna |
| `atualizar_fila.bat` | No Windows, faz as três coisas em sequência |

---

## Personalize a taxonomia

Categorias, abas, colunas, tags e cores ficam em **[`config/taxonomia.yaml`](config/taxonomia.yaml)**, com todas as opções explicadas no próprio arquivo. Não é preciso mexer no código.

1. Copie o arquivo para `config/taxonomia.local.yaml` e edite a cópia. Ela tem prioridade e fica fora do Git:

```powershell
copy config\taxonomia.yaml config\taxonomia.local.yaml
```

2. Edite as categorias.
3. Rode `scripts\criar_abas.py` para criar na planilha as abas que faltam.
4. Feche e abra o programa.

O projeto vem com seis categorias:

| Categoria | Para quê |
|---|---|
| **Eventos** | Congressos, cursos, chamadas e editais, com data e prazo |
| **Sites interativos e recursos** | Ferramentas e sites, com resumo em português e inglês |
| **Temas para conteúdo** | Pautas, notícias e artigos, com a fonte |
| **Inspiração estética** | Referências visuais. Para garantir esse destino, peça na nota |
| **Categoria personalizada 1 e 2** | Modelos com colunas genéricas, para você criar as suas |

As tags que vêm no arquivo são só exemplos. Troque pelas suas.

**Exemplo de categoria nova:**

```yaml
  receita:
    aba: "Receitas"
    cor: "#ff9f1c"
    descricao: "Receitas e técnicas de cozinha."
    colunas:
      - { coluna: "Link",      campo: url_post }
      - { coluna: "Receita",   campo: titulo_resumo }
      - { coluna: "Tempo",     campo: tempo, instrucao: "Tempo total de preparo, em minutos" }
      - { coluna: "Já testei", campo: testei }
      - { coluna: "Tags",      campo: tags }
    tags: [doce, salgado, rápido]
```

- `descricao` é o que mais influencia a classificação. Seja específico.
- Uma coluna com `instrucao` é preenchida pela IA. Foi assim que "Tempo" virou um campo novo.
- Uma coluna com campo novo e sem `instrucao`, como "Já testei", fica vazia para você preencher.
- `perfil`, no começo do arquivo, conta à IA quem você é, para que os resumos sejam úteis para você.

**Quer ir além?** As instruções enviadas à IA estão em [`app/classify/prompts.py`](app/classify/prompts.py) e as cores gerais da interface, em [`app/web/static/style.css`](app/web/static/style.css).

---

## Por que foi feito assim

- **Telegram para capturar.** Ele aparece no menu de compartilhar do celular, e a API de bots é gratuita. Assim não foi preciso criar um aplicativo.
- **DuckDuckGo para buscar.** Nos testes, a busca do Google integrada ao Gemini não tinha cota no plano gratuito. O DuckDuckGo funciona sem chave e sem custo. Em troca, às vezes limita muitas buscas seguidas, e o card avisa quando isso acontece. Com faturamento ativo no Google, use `BUSCA_WEB=google` no `.env`.
- **Gemini para classificar.** Tem plano gratuito, lê imagens e devolve dados em formato estruturado. O modelo pode ser trocado em `GEMINI_MODEL`.
- **Uma pessoa aprova tudo.** A IA erra. Por isso nada vai para a planilha sem revisão, e links que não vieram da busca são testados e sinalizados.
- **Google Sheets como destino.** A planilha abre em qualquer aparelho e é fácil de editar, filtrar e compartilhar. Ela é a versão oficial, e o Acervo apenas a lê.
- **Tudo roda no seu computador.** Não há servidor para pagar ou manter. A fila é um arquivo SQLite, e a interface é HTML, CSS e JavaScript puros.
- **Só metadados dos vídeos.** O yt-dlp lê legenda, autor, data e miniatura, sem baixar o vídeo.
- **Espera de 3 minutos.** Um link do Telegram só é classificado depois desse tempo, para dar chance de a nota chegar. Ajuste em `NOTE_WINDOW_SECONDS`.

## Privacidade e segurança

- **Nunca publique** o arquivo `.env`, a pasta `credentials` nem a pasta `data`. O `.gitignore` já os deixa de fora, assim como a sua `taxonomia.local.yaml`.
- A fila e as miniaturas ficam só no seu computador. A interface responde apenas em `127.0.0.1`.
- O texto dos posts, a miniatura e as suas notas são enviados ao Gemini. No plano gratuito, o Google pode usar esse conteúdo para melhorar os produtos dele. Não salve nada confidencial.
- As consultas de busca são enviadas ao DuckDuckGo.
- Se uma chave vazar, revogue-a: no @BotFather (`/revoke`), no AI Studio ou no Google Cloud.

## Problemas comuns

| O que acontece | O que fazer |
|---|---|
| A página não abre | O programa está desligado. Abra o `abrir_triagem.bat` e deixe a janela aberta |
| Links ficam em "Na fila" | O limite diário do Gemini acabou. Clique em **Buscar novos links** no dia seguinte |
| Um link enviado não apareceu | Passou de 24 horas no Telegram. Envie de novo |
| Erro ao acessar a planilha | Confira se ela foi compartilhada, como Editor, com o `client_email` |
| "Aba não existe" ou o Acervo não carrega | Rode `scripts\criar_abas.py` |
| O modelo do Gemini não está disponível | Troque `GEMINI_MODEL` no `.env` por um modelo atual do AI Studio |
| Cada conexão demora cerca de 20 segundos | Use `FORCAR_IPV4=1` no `.env` |
| O Instagram não entrega a legenda | Exporte os cookies do navegador para `credentials/cookies_instagram.txt` e indique o caminho em `YTDLP_COOKIES_FILE`. Esse arquivo dá acesso à sua conta: não compartilhe |

## Estrutura do código

```
config/taxonomia.yaml     categorias, abas, colunas e tags  ← personalize aqui
.env.example              modelo das chaves e opções
app/
  config.py               lê o .env e a taxonomia
  db.py                   fila SQLite, limpeza de links e duplicatas
  capture/                leitura do Telegram
  extract/                leitura de posts (yt-dlp) e sites (trafilatura)
  classify/               busca na web, instruções da IA e classificação
  export/                 leitura e escrita no Google Sheets
  web/                    servidor local e interface (triagem e acervo)
scripts/                  verificação, criação das abas e execução
```

Cada item passa por: `novo → processando → para_avaliacao → aprovado` ou `descartado`. Falhas ficam em `erro` e podem ser reprocessadas.

---

## Autoria

Criado por **Laura Barros**, do **Laura Lab**.

- Site: [laurabarros.neocities.org](https://laurabarros.neocities.org)
- GitHub: [@laurabarros5](https://github.com/laurabarros5)

## Licença

Distribuído sob a [licença MIT](LICENSE): você pode usar, modificar e compartilhar, desde que mantenha o aviso de autoria.
