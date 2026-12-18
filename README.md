# Newsletter de tecnologia com IA

Script em Python que coleta notícias de tecnologia por RSS, usa o Grok (API da xAI) para agrupar as melhores em tópicos, valida a resposta com Pydantic e gera uma página HTML com uma aba por tópico. Roda em Docker.

Desenvolvido em janeiro de 2026.

![Página gerada pela newsletter](docs/capturas/topicos.png)

## O que o projeto faz

1. **Coleta.** Lê os feeds RSS configurados (no exemplo, buscas do Google Notícias por site e assunto), descarta notícias mais antigas que `LOOKBACK_DAYS`, mantém só as que contêm algum termo de `TOPICS` e remove links repetidos.
2. **Preparação.** Simplifica cada item (título, link, veículo, data e resumo sem HTML) e corta a lista em 160 itens. Se pelo menos 10 deles forem de sites preferidos, fica só com esses.
3. **Curadoria com o Grok.** Envia até 120 itens ao modelo usando saída estruturada do `xai-sdk`: o formato da resposta é um schema Pydantic montado na hora, que exige até `MAX_TOPICS` tópicos com exatamente `ITEMS_PER_TOPIC` notícias cada e, para cada notícia, um "por que importa" em linguagem simples.
4. **Validação.** A resposta passa de novo pelo Pydantic (`model_validate_json`) antes de ser salva.
5. **Saída.** Grava `topics.json` e renderiza `topics.html` com Jinja2.

Numa execução real em 29 de janeiro de 2026, a coleta trouxe 604 notícias de 8 feeds, a preparação reduziu a lista para 160 itens e o modelo devolveu 5 tópicos com 5 destaques cada. Esse resultado está em `examples/topics.json` e é o que o modo de demonstração mostra.

## Arquitetura

```mermaid
flowchart LR
    R[(Feeds RSS<br/>Google Notícias)] --> C[Coleta<br/>feedparser]
    C -->|data, termos e<br/>links repetidos| S[Preparação<br/>até 160 itens]
    S -->|até 120 itens<br/>e schema Pydantic| G[Grok via xai-sdk<br/>saída estruturada]
    G --> V[Validação<br/>Pydantic]
    V --> J[topics.json]
    V --> H[topics.html<br/>Jinja2]
```

O código está em `app/collector_rss.py` (coleta) e `app/main.py` (preparação, chamada ao modelo, validação e saída). O visual da página fica em `templates/topics.html.j2`.

## Stack

| Parte | Tecnologias |
|---|---|
| Linguagem | Python 3.11 |
| Coleta | feedparser |
| IA | Grok pela API da xAI (`xai-sdk`, saída estruturada) |
| Validação | Pydantic 2 |
| Saída | Jinja2, HTML e CSS |
| Execução | Docker e Docker Compose |

## Como rodar

Precisa de Docker com Compose.

```bash
cp .env.example .env
docker compose build
docker compose run --rm newsletter
```

Depois abra `out/topics.html` no navegador. Cada tópico fica numa aba:

![Aba de um tópico](docs/capturas/topico-google.png)

O `.env.example` já vem com `DEMO_MODE=true`. Nesse modo o script não coleta RSS nem chama a API: lê a execução real salva em `examples/topics.json` e só gera o HTML. Serve para ver o resultado sem chave e sem custo.

Para rodar de verdade, mude `DEMO_MODE=false` no `.env`, preencha `XAI_API_KEY` e rode `docker compose run --rm newsletter` de novo. Cada execução faz uma chamada ao modelo, com até 120 notícias no texto enviado, e gasta crédito da xAI. No modo real a pasta `out/` recebe também `sources.json` (coleta bruta) e `sources_simplified.json` (o que foi enviado para a preparação).

## Variáveis de ambiente

| Variável | Padrão no código | Para que serve |
|---|---|---|
| `DEMO_MODE` | `false` | `true` gera o HTML a partir do exemplo salvo, sem RSS e sem API |
| `XAI_API_KEY` | | chave da API da xAI, obrigatória no modo real |
| `XAI_MODEL` | `grok-4-1-fast` | modelo usado na curadoria |
| `LOOKBACK_DAYS` | `7` | idade máxima das notícias, em dias |
| `MAX_TOPICS` | `6` | número máximo de tópicos |
| `ITEMS_PER_TOPIC` | `5` | notícias por tópico (exatas) |
| `TOPICS` | `ia,llm` | termos que a notícia precisa conter, separados por vírgula |
| `PREFERRED_SITES` | vazio | domínios priorizados, separados por vírgula |
| `RSS_FEEDS` | arXiv cs.AI, Hacker News e blog da OpenAI | feeds, um por linha |
| `OUT_DIR` | `out/` do projeto | pasta de saída |
| `TEMPLATES_DIR` | `templates/` do projeto | pasta do template Jinja2 |
| `DEMO_FILE` | `examples/topics.json` | arquivo usado no modo de demonstração |

## Limitações conhecidas

- O filtro de `TOPICS` procura trechos de texto, não palavras inteiras. O termo "ia" aparece em "notícia" e em "Índia", então o filtro deixa passar quase tudo.
- Os cortes em 160 e em 120 itens seguem a ordem dos feeds, não a relevância. Na execução de exemplo, todos os destaques saíram dos 50 primeiros itens da lista.
- O modelo copia os links do texto de entrada e às vezes erra. Na execução de exemplo, 1 dos 25 links voltou com caracteres trocados e não abre, e uma mesma notícia apareceu duas vezes no tópico de games, apesar da regra no prompt. O código ainda não confere os links contra a entrada nem remove repetidas depois da resposta.
- Os links do Google Notícias são redirecionamentos, não o endereço final da matéria.
- Execução única: não há agendamento nem envio por e-mail.
- `app/xai_client.py` (cliente HTTP direto da API) e `templates/newsletter.html.j2` são de uma versão anterior e não são usados pelo fluxo atual. A pasta `data/` também não é usada.
- Não há testes automatizados.

## Próximos passos

- Enviar ao modelo um identificador por notícia em vez do link e montar os links depois, o que elimina link alterado.
- Remover notícias repetidas depois da resposta.
- Filtrar por palavra inteira e ordenar por relevância antes dos cortes.
- Resolver o endereço final das matérias do Google Notícias.
- Agendar a execução e enviar o HTML por e-mail.
- Testes com a resposta do modelo simulada.

## English summary

Python pipeline that collects tech news from RSS feeds, asks Grok (xAI API) to group the best items into topics using structured output, validates the response with Pydantic and renders an HTML page with Jinja2. In a real run (January 2026) it collected 604 articles from 8 feeds, trimmed the list to 160 items and produced 5 topics with 5 highlights each. To try it, run `cp .env.example .env`, `docker compose build` and `docker compose run --rm newsletter`, then open `out/topics.html`. The default demo mode renders that saved run and needs no API key. Built in January 2026.
