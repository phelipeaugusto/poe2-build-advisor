"""Interface web local do PoE 2 Build Advisor.

    python app.py

Abre http://127.0.0.1:8765 no navegador. Só aceita conexões deste computador.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import traceback
import webbrowser
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pob
import regras
from trade import Trade

HOST, PORTA = "127.0.0.1", 8765
PASTA = Path(__file__).resolve().parent
WEB = PASTA / "web"

_trade: Trade | None = None
_trade_lock = threading.Lock()
_builds: dict[str, pob.Build] = {}


def trade() -> Trade:
    global _trade
    with _trade_lock:
        if _trade is None:
            _trade = Trade()
        return _trade


def ler(entrada: str) -> pob.Build:
    chave = entrada.strip()
    if chave not in _builds:
        _builds[chave] = pob.ler_build(chave)
    return _builds[chave]


def ia_disponivel() -> bool:
    if os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN"):
        return True
    return (Path.home() / ".config" / "anthropic").exists()


SLOTS_POR_PALAVRA = [
    ("glove", "Gloves"), ("luva", "Gloves"), ("boot", "Boots"), ("bota", "Boots"),
    ("helm", "Helmet"), ("elmo", "Helmet"), ("body", "Body Armour"), ("chest", "Body Armour"),
    ("amulet", "Amulet"), ("belt", "Belt"), ("cinto", "Belt"), ("ring 2", "Ring 2"),
    ("ring", "Ring 1"), ("anel", "Ring 1"), ("life flask", "Flask 1"), ("flask", "Flask 1"),
    ("off", "Weapon 2"), ("focus", "Weapon 2"), ("weapon", "Weapon 1"), ("arma", "Weapon 1"),
]


def slot_pob(item: dict) -> str | None:
    if item.get("_slot_pob"):
        return item["_slot_pob"]
    s = item.get("slot", "").lower()
    for palavra, slot in SLOTS_POR_PALAVRA:
        if palavra in s:
            return slot
    return None


def montar_itens(analise: dict, alvo: pob.Variante | None, meu: pob.Build) -> list[dict]:
    t = trade()
    meu_v = meu.variante(None)
    saida = []
    for it in sorted(analise.get("itens", []), key=lambda x: x.get("prioridade", 99)):
        opcoes = []
        for op in it.get("opcoes", []):
            url, mods = t.link(it["categoria"], op.get("mods", []), op.get("unico", ""), it.get("nivel_max", 0))
            opcoes.append({**op, "url": url, "mods": [asdict(m) for m in mods]})
        slot = slot_pob(it)
        saida.append({
            **{k: v for k, v in it.items() if not k.startswith("_")},
            "opcoes": opcoes,
            "item_atual": meu_v.itens.get(slot, "") if slot else "",
            "item_guia": alvo.itens.get(slot, "") if (alvo and slot) else "",
        })
    return saida


def resumo_build(b: pob.Build) -> dict:
    s = b.stats
    return {
        "classe": b.classe, "ascendencia": b.ascendencia, "nivel": b.nivel,
        "vida": s.get("Life"), "es": s.get("EnergyShield"),
        "fire": s.get("FireResist"), "cold": s.get("ColdResist"), "lightning": s.get("LightningResist"),
        "chaos": s.get("ChaosResist"), "spirit_livre": s.get("SpiritUnreserved"),
    }


# ---------------------------------------------------------------- rotas

def api_status(_: dict) -> dict:
    return {"ia": ia_disponivel()}


def api_variantes(dados: dict) -> dict:
    guia = ler(dados["guia"])
    resp = {"variantes": [v.titulo for v in guia.variantes], "guia": resumo_build(guia), "sugerida": None}
    if dados.get("meu"):
        meu = ler(dados["meu"])
        resp["sugerida"] = regras.escolher_variante(guia, meu).titulo
        resp["meu"] = resumo_build(meu)
    return resp


def api_analisar(dados: dict) -> dict:
    guia = ler(dados["guia"])
    meu = ler(dados["meu"])
    variante = dados.get("variante") or None
    motor = dados.get("motor", "auto")
    if motor == "auto":
        motor = "ia" if ia_disponivel() else "regras"

    if motor == "ia":
        import ia  # só carrega o SDK quando for usar

        prompt = ia.montar_prompt(guia, meu, variante, dados.get("texto_guia", ""))
        analise = ia.analisar(prompt)
    else:
        analise = regras.analisar(guia, meu, variante)

    alvo = None
    for v in guia.variantes:
        if v.titulo == analise.get("variante_alvo") or (variante and variante == v.titulo):
            alvo = v
            break
    return {
        "motor": motor,
        "liga": trade().liga,
        "guia": resumo_build(guia),
        "meu": resumo_build(meu),
        "analise": {k: v for k, v in analise.items() if k != "itens"},
        "itens": montar_itens(analise, alvo, meu),
    }


ROTAS = {"/api/status": api_status, "/api/variantes": api_variantes, "/api/analisar": api_analisar}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # silencia o log padrão
        pass

    def _json(self, codigo: int, corpo: dict) -> None:
        dados = json.dumps(corpo, ensure_ascii=False).encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            dados = (WEB / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(dados)))
            self.end_headers()
            self.wfile.write(dados)
        elif self.path == "/api/status":
            self._json(200, api_status({}))
        else:
            self.send_error(404)

    def do_POST(self):
        rota = ROTAS.get(self.path)
        if not rota:
            self.send_error(404)
            return
        try:
            tamanho = int(self.headers.get("Content-Length", 0))
            dados = json.loads(self.rfile.read(tamanho) or b"{}")
            self._json(200, rota(dados))
        except SystemExit as e:  # erros amigáveis de pob.py / ia.py
            self._json(400, {"erro": str(e)})
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self._json(500, {"erro": f"Erro inesperado: {e}"})


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    servidor = ThreadingHTTPServer((HOST, PORTA), Handler)
    url = f"http://{HOST}:{PORTA}"
    print(f"Build Advisor rodando em {url}  (feche esta janela para parar)")
    if "--nao-abrir" not in sys.argv:
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
