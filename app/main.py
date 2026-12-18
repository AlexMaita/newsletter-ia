from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from jinja2 import Environment, FileSystemLoader
from pydantic import BaseModel, Field, conlist

from xai_sdk import Client
from xai_sdk.chat import system, user

from app.collector_rss import collect_rss_items

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _strip_html(s: str) -> str:
    if not s:
        return ""
    # remove tags comuns e entidades mais chatas do Google News
    s = s.replace("&nbsp;", " ")
    s = re.sub(r"<[^>]+>", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _guess_publisher(item: dict) -> str:
    """
    Google News RSS às vezes coloca o publisher dentro do summary em <font>Publisher</font>.
    Vamos tentar extrair, senão cair para 'source'.
    """
    summary = item.get("summary", "") or ""
    m = re.search(r"<font[^>]*>(.*?)</font>", summary, flags=re.IGNORECASE)
    if m:
        return _strip_html(m.group(1))
    src = item.get("source", "") or ""
    return _strip_html(src)[:80] if src else ""


def _simplify_sources(raw_sources: list[dict], max_n: int = 120) -> list[dict]:
    """
    Reduz o payload enviado ao LLM (menos tokens, menos ruído).
    """
    out: list[dict] = []
    for it in raw_sources[:max_n]:
        title = (it.get("title") or "").strip()
        url = (it.get("link") or it.get("url") or "").strip()
        published = (it.get("published") or it.get("pubDate") or "").strip()
        publisher = _guess_publisher(it)
        summary = _strip_html(it.get("summary") or it.get("description") or "")

        if not title or not url:
            continue

        out.append(
            {
                "title": title,
                "url": url,
                "published": published,
                "publisher": publisher,
                "summary": summary,
            }
        )
    return out


def _apply_preferred_sites(sources: list[dict], preferred_csv: str) -> list[dict]:
    preferred = [p.strip().lower() for p in (preferred_csv or "").split(",") if p.strip()]
    if not preferred:
        return sources

    filtered: list[dict] = []
    for it in sources:
        hay = " ".join(
            [
                str(it.get("url", "")),
                str(it.get("publisher", "")),
                str(it.get("title", "")),
                str(it.get("summary", "")),
            ]
        ).lower()
        if any(p in hay for p in preferred):
            filtered.append(it)

    # não zera sua coleta: se filtrar demais, volta pro original
    return filtered if len(filtered) >= 10 else sources


def _render_topics_html(out_dir: Path, title: str, date: str, topics: list[dict]) -> None:
    """
    Renderiza via Jinja (templates/topics.html.j2). Se não existir, gera um HTML simples embutido.
    """
    tpl_dir = Path(os.getenv("TEMPLATES_DIR", str(PROJECT_ROOT / "templates")))
    tpl_file = tpl_dir / "topics.html.j2"

    if tpl_file.exists():
        env = Environment(loader=FileSystemLoader(str(tpl_dir)))
        tpl = env.get_template("topics.html.j2")
        html = tpl.render(title=title, date=date, topics=topics)
        (out_dir / "topics.html").write_text(html, encoding="utf-8")
        return

    # fallback simples (se você apagar o template sem querer)
    parts = [
        "<!doctype html><html><head><meta charset='utf-8'/>",
        "<meta name='viewport' content='width=device-width,initial-scale=1'/>",
        f"<title>{title}</title>",
        "<style>body{font-family:Arial;margin:24px;} .tabs{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:16px}"
        ".tab{padding:8px 12px;border:1px solid #ccc;border-radius:999px;cursor:pointer}"
        ".tab.active{background:#111;color:#fff;border-color:#111}"
        ".topic{display:none} .topic.active{display:block} .card{border:1px solid #ddd;border-radius:12px;padding:14px;margin:12px 0}"
        "a{color:#0b5cff}</style></head><body>",
        f"<h1>{title}</h1><p>{date}</p>",
        "<div class='tabs' id='tabs'></div><div id='content'></div>",
        "<script>",
        "const topics = " + json.dumps(topics, ensure_ascii=False) + ";",
        "const tabs = document.getElementById('tabs'); const content = document.getElementById('content');",
        "topics.forEach((t,idx)=>{"
        "  const b=document.createElement('button'); b.className='tab'+(idx===0?' active':''); b.textContent=t.name;"
        "  b.onclick=()=>{document.querySelectorAll('.tab').forEach(x=>x.classList.remove('active'));"
        "              document.querySelectorAll('.topic').forEach(x=>x.classList.remove('active'));"
        "              b.classList.add('active'); document.getElementById('topic-'+idx).classList.add('active');};"
        "  tabs.appendChild(b);"
        "  const div=document.createElement('div'); div.className='topic'+(idx===0?' active':''); div.id='topic-'+idx;"
        "  div.innerHTML = `<p><b>Por que importa:</b> ${t.rationale}</p>` + t.items.map(i=>"
        "    `<div class='card'><b>${i.title}</b><div>${i.why_it_matters}</div>"
        "     <div><a href='${i.url}' target='_blank'>Leia mais</a> · <small>${i.publisher||''}</small></div></div>`"
        "  ).join('');"
        "  content.appendChild(div);"
        "});",
        "</script></body></html>",
    ]
    (out_dir / "topics.html").write_text("".join(parts), encoding="utf-8")


def main() -> None:
    load_dotenv()

    out_dir = Path(os.getenv("OUT_DIR", str(PROJECT_ROOT / "out")))
    out_dir.mkdir(parents=True, exist_ok=True)

    lookback_days = int(os.getenv("LOOKBACK_DAYS", "14"))
    max_topics = int(os.getenv("MAX_TOPICS", "6"))
    items_per_topic = int(os.getenv("ITEMS_PER_TOPIC", "5"))
    preferred_sites = os.getenv("PREFERRED_SITES", "").strip()

    # Modo de demonstração: renderiza o HTML a partir de uma execução real salva,
    # sem coletar RSS e sem chamar a API do Grok (não precisa de chave).
    demo_mode = os.getenv("DEMO_MODE", "false").strip().lower() in ("1", "true", "yes", "sim")
    if demo_mode:
        demo_file = Path(os.getenv("DEMO_FILE", str(PROJECT_ROOT / "examples" / "topics.json")))
        data = json.loads(demo_file.read_text(encoding="utf-8"))
        (out_dir / "topics.json").write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        items_demo = len(data["topics"][0]["items"]) if data.get("topics") else items_per_topic
        _render_topics_html(
            out_dir=out_dir,
            title=f"Radar IA/Tech: tópicos e {items_demo} notícias por tópico",
            date=data.get("date", ""),
            topics=data.get("topics", []),
        )
        print(f"✅ Modo de demonstração: {out_dir / 'topics.html'} gerado a partir de {demo_file.name}")
        return

    api_key = os.getenv("XAI_API_KEY", "").strip()
    model = os.getenv("XAI_MODEL", "grok-4-1-fast").strip()
    if not api_key:
        raise RuntimeError("Defina XAI_API_KEY no .env")

    # 1) Coleta RSS
    raw_sources = collect_rss_items()
    (out_dir / "sources.json").write_text(
        json.dumps(raw_sources, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if not raw_sources:
        print("⚠️ Nenhuma notícia coletada. Ajuste RSS_FEEDS/TOPICS/LOOKBACK_DAYS.")
        return

    # 2) Simplifica + (opcional) filtra por sites preferidos
    simplified = _simplify_sources(raw_sources, max_n=160)
    simplified = _apply_preferred_sites(simplified, preferred_sites)

    (out_dir / "sources_simplified.json").write_text(
        json.dumps(simplified, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    today = datetime.now().strftime("%Y-%m-%d")

    # 3) Schema dinâmico: garante "até MAX_TOPICS" e "exatamente ITEMS_PER_TOPIC" por tópico
    class NewsItem(BaseModel):
        title: str = Field(description="Título curto e claro")
        url: str = Field(description="Link da notícia (clicável)")
        publisher: str = Field(default="", description="Veículo/fonte (ex.: TecMundo, Exame, UOL)")
        published: str = Field(default="", description="Data/hora se disponível")
        why_it_matters: str = Field(description="Explicação simples (1-2 frases) para público geral")

    class Topic(BaseModel):
        name: str = Field(description="Nome do tópico (curto)")
        rationale: str = Field(description="Por que esse tópico é importante nesta semana (1 frase)")
        items: conlist(NewsItem, min_length=items_per_topic, max_length=items_per_topic)  # exatamente N

    class TopicsPayload(BaseModel):
        date: str = Field(description="Data da edição (YYYY-MM-DD)")
        topics: conlist(Topic, min_length=1, max_length=max_topics)

    # 4) Chamada ao Grok com Structured Outputs
    client = Client(api_key=api_key)
    chat = client.chat.create(
        model=model,
        response_format=TopicsPayload,  # trava a saída no schema
    )

    chat.append(
        system(
            "Você é um editor/curador de notícias de tecnologia e IA para LinkedIn (público geral). "
            "Seja claro, sem hype, sem inventar fatos. Use apenas o que estiver nas entradas."
        )
    )

    prompt = f"""
Organize as notícias em tópicos importantes e selecione as melhores.

Regras:
- Gere no máximo {max_topics} tópicos.
- Em cada tópico, retorne exatamente {items_per_topic} notícias.
- NÃO repita a mesma URL em tópicos diferentes.
- Linguagem simples para público geral.
- Se houver rumor/especulação, deixe isso claro em why_it_matters.
- Preencha publisher/published quando possível a partir das entradas (publisher pode ser o campo publisher ou inferido).

Entradas (lista):
{json.dumps(simplified[:120], ensure_ascii=False, indent=2)}

Retorne no formato estruturado solicitado (schema).
"""

    chat.append(user(prompt))

    # `sample()` retorna response.content como JSON válido conforme o schema
    response = chat.sample()
    content = response.content

    # 5) Valida/parseia no Pydantic (extra segurança)
    data_obj = TopicsPayload.model_validate_json(content)
    data: dict[str, Any] = data_obj.model_dump()

    # 6) Salva JSON final + HTML
    (out_dir / "topics.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"✅ Gerado: {out_dir / 'topics.json'}")

    _render_topics_html(
        out_dir=out_dir,
        title=f"Radar IA/Tech: tópicos e {items_per_topic} notícias por tópico",
        date=data.get("date", today),
        topics=data.get("topics", []),
    )
    print(f"✅ Gerado: {out_dir / 'topics.html'}")


if __name__ == "__main__":
    main()
