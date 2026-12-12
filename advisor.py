"""PoE 2 Build Advisor: compara seu personagem com uma build guia e gera
um relatório com o que melhorar e links prontos para o trade da GGG.

Uso rápido (modo interativo, lê da área de transferência):
    python advisor.py

Uso com argumentos:
    python advisor.py --guia https://pobb.in/XXXX --meu meu_personagem.txt
"""

from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import sys
import webbrowser
from pathlib import Path

import ia
import pob
from trade import Trade

sys.stdout.reconfigure(encoding="utf-8")

ROTULOS = {"perfeito": "Perfeito", "intermediario": "Intermediário", "barato": "Barato"}


def nome_raro(categoria: str) -> str:
    return "Mágico ou raro" if categoria.startswith("flask") else "Raro"


# ---------------------------------------------------------------- entrada

def ler_clipboard() -> str:
    try:
        import tkinter

        r = tkinter.Tk()
        r.withdraw()
        texto = r.clipboard_get()
        r.destroy()
        return texto
    except Exception:  # noqa: BLE001 - sem tkinter ou clipboard vazio
        return ""


def perguntar(msg: str, opcional: bool = False) -> str:
    print(msg)
    input("   Copie (Ctrl+C) e aperte Enter aqui... " if not opcional else "   Copie e aperte Enter (ou só Enter para pular)... ")
    texto = ler_clipboard().strip()
    if not texto and not opcional:
        texto = input("   Não consegui ler a área de transferência. Cole aqui: ").strip()
    return texto


# ---------------------------------------------------------------- relatório

def _e(t) -> str:
    return html.escape(str(t))


def montar_html(analise: dict, guia: pob.Build, meu: pob.Build, links: list[dict], liga: str) -> str:
    prio = "".join(f"<li><b>{_e(p['titulo'])}</b>: {_e(p['detalhe'])}</li>" for p in analise["prioridades"])
    gems = "".join(f"<li><b>{_e(g['skill'])}</b>: {_e(g['acao'])}</li>" for g in analise["gems"])
    passivas = "".join(f"<li>{_e(p)}</li>" for p in analise["passivas"])
    dicas = "".join(f"<li>{_e(d)}</li>" for d in analise["outras_dicas"])
    cards = []
    for it in links:
        colunas = []
        for op in it["opcoes"]:
            mods = "".join(
                f"<li>{_e(m.texto_pedido)}{f' ≥ {m.minimo:g}' if m.minimo else ''}"
                + ("" if m.stat_id else " <span class='aviso'>(não achei no trade, filtre à mão)</span>")
                + "</li>"
                for m in op["mods"]
            )
            nome = op["unico"] or nome_raro(it["categoria"])
            colunas.append(
                f"<div class='op {op['tier']}'><div class='tier'>{ROTULOS[op['tier']]}</div>"
                f"<h4>{_e(nome)}</h4><p>{_e(op['descricao'])}</p><ul>{mods}</ul>"
                f"<a class='botao' href='{_e(op['url'])}' target='_blank'>Buscar no trade ↗</a></div>"
            )
        cards.append(
            f"<div class='card'><div class='slot'>#{it['prioridade']} · {_e(it['slot'])} · {_e(it['categoria'])}</div>"
            f"<p>{_e(it['motivo'])}</p><div class='ops'>{''.join(colunas)}</div></div>"
        )
    return f"""<!DOCTYPE html>
<html lang="pt-BR"><head><meta charset="utf-8">
<title>Build Advisor · {_e(meu.ascendencia)} nv {meu.nivel}</title>
<style>
body {{ font-family: system-ui, sans-serif; background:#14110f; color:#e8e2d6; max-width:980px; margin:32px auto; padding:0 16px; line-height:1.5; }}
h1 {{ color:#d9a441; margin-bottom:4px; }} h2 {{ color:#d9a441; border-bottom:1px solid #3a322a; padding-bottom:4px; margin-top:32px; }}
.sub {{ color:#a89f90; }} .resumo {{ background:#1e1a16; border-left:3px solid #d9a441; padding:12px 16px; }}
.grid {{ display:flex; flex-direction:column; gap:16px; }}
.card {{ background:#1e1a16; border:1px solid #3a322a; border-radius:8px; padding:14px; }}
.card > p {{ margin:4px 0 10px; color:#cfc6b6; }}
.ops {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(240px,1fr)); gap:10px; }}
.op {{ background:#171411; border:1px solid #3a322a; border-top:3px solid; border-radius:6px; padding:10px; display:flex; flex-direction:column; }}
.op.perfeito {{ border-top-color:#d9a441; }} .op.intermediario {{ border-top-color:#7fa8d9; }} .op.barato {{ border-top-color:#7fc28a; }}
.op h4 {{ margin:2px 0; color:#f0d28c; }} .op p {{ margin:4px 0; color:#cfc6b6; font-size:14px; }} .op ul {{ padding-left:18px; flex:1; font-size:14px; }}
.tier {{ font-size:12px; text-transform:uppercase; letter-spacing:.06em; color:#a89f90; }}
.slot {{ color:#a89f90; font-size:13px; }} .aviso {{ color:#e07b5f; font-size:13px; }}
.botao {{ display:inline-block; text-align:center; background:#d9a441; color:#14110f; font-weight:600; text-decoration:none; padding:8px 12px; border-radius:6px; }}
.botao:hover {{ background:#f0c060; }}
</style></head><body>
<h1>{_e(meu.classe)} / {_e(meu.ascendencia)} · nível {meu.nivel}</h1>
<div class="sub">Guia: {_e(guia.ascendencia)} · variante alvo: <b>{_e(analise['variante_alvo'])}</b> · liga: {_e(liga)} · {dt.datetime.now():%d/%m/%Y %H:%M}</div>
<h2>Resumo</h2><div class="resumo">{_e(analise['resumo'])}</div>
<p><b>Próxima etapa:</b> {_e(analise['proxima_etapa'])}</p>
<h2>O que melhorar (em ordem)</h2><ol>{prio}</ol>
<h2>Itens para comprar</h2><div class="grid">{''.join(cards)}</div>
<h2>Gems e skills</h2><ul>{gems}</ul>
<h2>Passivas</h2><ul>{passivas}</ul>
<h2>Outras dicas</h2><ul>{dicas}</ul>
<p class="sub">Os links abrem o trade oficial já filtrado (online, mais barato primeiro). Confira o preço antes de comprar.</p>
</body></html>"""


def imprimir(analise: dict, links: list[dict]) -> None:
    print("\n=== RESUMO ===\n" + analise["resumo"])
    print(f"\nVariante alvo: {analise['variante_alvo']}")
    print(f"Próxima etapa: {analise['proxima_etapa']}")
    print("\n=== O QUE MELHORAR ===")
    for i, p in enumerate(analise["prioridades"], 1):
        print(f"{i}. {p['titulo']}: {p['detalhe']}")
    print("\n=== ITENS ===")
    for it in links:
        print(f"\n#{it['prioridade']} {it['slot']} ({it['categoria']}): {it['motivo']}")
        for op in it["opcoes"]:
            print(f"  [{ROTULOS[op['tier']]}] {op['unico'] or nome_raro(it['categoria'])}: {op['descricao']}")
            for m in op["mods"]:
                flag = "" if m.stat_id else "  (não achei no trade)"
                print(f"     {m.texto_pedido}{f' >= {m.minimo:g}' if m.minimo else ''}{flag}")
            print(f"     {op['url']}")
    print("\n=== GEMS ===")
    for g in analise["gems"]:
        print(f"- {g['skill']}: {g['acao']}")


# ---------------------------------------------------------------- main

def main() -> None:
    ap = argparse.ArgumentParser(description="Compara seu personagem de PoE 2 com uma build guia.")
    ap.add_argument("--guia", help="Build guia: link pobb.in (Copy Code do Mobalytics), código PoB ou arquivo .txt")
    ap.add_argument("--meu", help="Seu personagem: código PoB do poe.ninja (Import Code), link pobb.in ou arquivo .txt")
    ap.add_argument("--guia-texto", help="Opcional: arquivo .txt com o texto da página do guia")
    ap.add_argument("--variante", help="Força uma variante do guia (ex.: Reverie). Padrão: a IA escolhe pelo seu nível")
    ap.add_argument("--liga", help="Liga do trade. Padrão: a liga atual")
    ap.add_argument("--site", default="br", choices=["br", "www"], help="br = trade em português (padrão)")
    ap.add_argument("--modelo", default=ia.MODELO_PADRAO, help=f"Modelo do Claude (padrão {ia.MODELO_PADRAO})")
    ap.add_argument("--saida", default="relatorios", help="Pasta dos relatórios")
    ap.add_argument("--so-prompt", action="store_true", help="Não chama a IA: só salva o texto que seria enviado")
    ap.add_argument("--de-json", help="Refaz o relatório a partir de uma análise .json salva (sem chamar a IA)")
    ap.add_argument("--nao-abrir", action="store_true", help="Não abre o relatório no navegador")
    a = ap.parse_args()

    guia_in = a.guia or perguntar("1) Build GUIA: no Mobalytics clique em 'Path of Building Code > Copy Code'.")
    meu_in = a.meu or perguntar("2) SEU personagem: no poe.ninja copie o 'Import Code for Path of Building'.")
    texto_guia = ""
    if a.guia_texto:
        texto_guia = Path(a.guia_texto).read_text(encoding="utf-8")
    elif not a.guia:
        texto_guia = perguntar(
            "3) Opcional, deixa a análise bem melhor: na página do guia aperte Ctrl+A e Ctrl+C.", opcional=True
        )
        if texto_guia in (guia_in, meu_in):
            texto_guia = ""

    print("\nLendo builds...")
    guia = pob.ler_build(guia_in)
    meu = pob.ler_build(meu_in)
    print(f"  Guia: {guia.classe}/{guia.ascendencia} · variantes: {', '.join(v.titulo for v in guia.variantes)}")
    print(f"  Você: {meu.classe}/{meu.ascendencia} nível {meu.nivel}")

    saida = Path(a.saida)
    saida.mkdir(parents=True, exist_ok=True)
    base = re.sub(r"\W+", "_", f"{meu.ascendencia}_nv{meu.nivel}_{dt.datetime.now():%Y%m%d_%H%M}")

    if a.de_json:
        analise = json.loads(Path(a.de_json).read_text(encoding="utf-8"))
    else:
        prompt = ia.montar_prompt(guia, meu, a.variante, texto_guia)
        if a.so_prompt:
            arq = saida / f"{base}_prompt.txt"
            arq.write_text(prompt, encoding="utf-8")
            print(f"Prompt salvo em {arq} ({len(prompt):,} caracteres). Nada foi enviado.")
            return
        print(f"Analisando com {a.modelo} (pode levar 1-3 minutos)...")
        analise = ia.analisar(prompt, a.modelo)
        (saida / f"{base}.json").write_text(json.dumps(analise, ensure_ascii=False, indent=2), encoding="utf-8")

    print("Montando links do trade...")
    trade = Trade(a.liga, a.site)
    links = []
    for it in sorted(analise["itens"], key=lambda x: x["prioridade"]):
        opcoes = []
        for op in sorted(it["opcoes"], key=lambda o: list(ROTULOS).index(o["tier"])):
            url, mods = trade.link(it["categoria"], op["mods"], op["unico"], it["nivel_max"])
            opcoes.append({**op, "url": url, "mods": mods})
        links.append({**it, "opcoes": opcoes})

    imprimir(analise, links)
    arq = saida / f"{base}.html"
    arq.write_text(montar_html(analise, guia, meu, links, trade.liga), encoding="utf-8")
    print(f"\nRelatório: {arq.resolve()}")
    if not a.nao_abrir:
        webbrowser.open(arq.resolve().as_uri())


if __name__ == "__main__":
    main()
