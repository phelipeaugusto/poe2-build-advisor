"""Links prontos para o site de trade da GGG (PoE 2).

Baixa da própria GGG a lista de stats/itens (com cache de 1 dia) para
transformar texto de mod ("+# to maximum Life") no ID que o trade usa.
O link gerado usa ?q=<busca em JSON>, então abre a busca já filtrada no
seu navegador sem depender de nenhuma chamada extra.
"""

from __future__ import annotations

import difflib
import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import httpx

from pob import USER_AGENT

API = "https://www.pathofexile.com/api/trade2/data/"
CACHE_DIR = Path.home() / ".poe_build_advisor" / "cache"
CACHE_HORAS = 24

# Categorias aceitas pelo filtro "category" do trade2 (conferidas em /data/filters).
CATEGORIAS = [
    "accessory.amulet", "accessory.ring", "accessory.belt",
    "armour.helmet", "armour.chest", "armour.gloves", "armour.boots",
    "armour.focus", "armour.shield", "armour.buckler", "armour.quiver",
    "weapon.wand", "weapon.sceptre", "weapon.staff", "weapon.twomace", "weapon.onemace",
    "weapon.warstaff", "weapon.bow", "weapon.crossbow", "weapon.spear", "weapon.dagger",
    "weapon.claw", "weapon.onesword", "weapon.twosword", "weapon.oneaxe", "weapon.twoaxe",
    "weapon.flail", "weapon.talisman",
    "flask.life", "flask.mana", "flask.charm", "jewel",
    "gem.activegem", "gem.supportgem", "gem.metagem", "currency.rune", "currency.soulcore",
]

# Textos que a IA deve preferir: os "pseudo" somam o mod de todas as fontes
# (implícito, explícito, runa), que é o que importa para bater resistência/vida.
STATS_SUGERIDOS = [
    "+#% total to Fire Resistance", "+#% total to Cold Resistance",
    "+#% total to Lightning Resistance", "+#% total to Chaos Resistance",
    "+#% total Elemental Resistance", "+#% total Resistance",
    "+# total maximum Life", "+# total maximum Mana", "+# total maximum Energy Shield",
    "+# total to Strength", "+# total to Dexterity", "+# total to Intelligence",
    "+# total to all Attributes", "#% increased Movement Speed",
    "# Life Regeneration per second", "Gain # Life per enemy killed",
    "#% increased Cast Speed", "#% increased Spell Damage", "# to Spirit",
    "# to Level of all Minion Skills", "# to Level of all Spell Skills",
    "Minions deal #% increased Damage", "#% increased maximum Energy Shield",
    "#% increased Energy Shield", "#% increased maximum Life",
]

# Usado só se a GGG estiver fora do ar e não houver cache.
STATS_RESERVA = {
    "pseudo.pseudo_total_fire_resistance": "+#% total to Fire Resistance",
    "pseudo.pseudo_total_cold_resistance": "+#% total to Cold Resistance",
    "pseudo.pseudo_total_lightning_resistance": "+#% total to Lightning Resistance",
    "pseudo.pseudo_total_chaos_resistance": "+#% total to Chaos Resistance",
    "pseudo.pseudo_total_elemental_resistance": "+#% total Elemental Resistance",
    "pseudo.pseudo_total_resistance": "+#% total Resistance",
    "pseudo.pseudo_total_life": "+# total maximum Life",
    "pseudo.pseudo_total_mana": "+# total maximum Mana",
    "pseudo.pseudo_total_energy_shield": "+# total maximum Energy Shield",
    "pseudo.pseudo_total_strength": "+# total to Strength",
    "pseudo.pseudo_total_dexterity": "+# total to Dexterity",
    "pseudo.pseudo_total_intelligence": "+# total to Intelligence",
    "pseudo.pseudo_total_all_attributes": "+# total to all Attributes",
    "pseudo.pseudo_increased_movement_speed": "#% increased Movement Speed",
    "explicit.stat_3325883026": "# Life Regeneration per second",
    "explicit.stat_3695891184": "Gain # Life per enemy killed",
    "explicit.stat_2891184298": "#% increased Cast Speed",
    "explicit.stat_2974417149": "#% increased Spell Damage",
    "explicit.stat_3981240776": "# to Spirit",
    "explicit.stat_2162097452": "# to Level of all Minion Skills",
    "explicit.stat_1589917703": "Minions deal #% increased Damage",
    "explicit.stat_2482852589": "#% increased maximum Energy Shield",
    "explicit.stat_4015621042": "#% increased Energy Shield",
    "explicit.stat_983749596": "#% increased maximum Life",
}

# Ordem de preferência quando o mesmo texto existe em vários grupos.
ORDEM_GRUPOS = ["pseudo", "explicit", "implicit", "rune", "crafted", "desecrated", "fractured", "enchant"]


def _baixar(nome: str) -> dict | None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    arq = CACHE_DIR / f"{nome}.json"
    if arq.exists() and time.time() - arq.stat().st_mtime < CACHE_HORAS * 3600:
        return json.loads(arq.read_text(encoding="utf-8"))
    try:
        r = httpx.get(API + nome, headers={"User-Agent": USER_AGENT}, timeout=30)
        r.raise_for_status()
        dados = r.json()
        arq.write_text(json.dumps(dados), encoding="utf-8")
        return dados
    except (httpx.HTTPError, ValueError):
        if arq.exists():  # cache velho é melhor que nada
            return json.loads(arq.read_text(encoding="utf-8"))
        return None


def _normalizar(texto: str) -> str:
    t = texto.lower().replace("(local)", "").replace("+", "")
    t = re.sub(r"\d+(\.\d+)?", "#", t)
    return re.sub(r"\s+", " ", t).strip()


@dataclass
class ModResolvido:
    texto_pedido: str
    minimo: float
    stat_id: str | None
    texto_trade: str | None


class Trade:
    def __init__(self, liga: str | None = None, site: str = "br"):
        self.site = site
        self.indice: dict[str, list[tuple[str, str, str]]] = {}  # normalizado -> [(grupo, id, texto)]
        stats = _baixar("stats")
        if stats:
            for grupo in stats.get("result", []):
                for e in grupo.get("entries", []):
                    self.indice.setdefault(_normalizar(e["text"]), []).append((grupo["id"], e["id"], e["text"]))
        else:
            for sid, texto in STATS_RESERVA.items():
                self.indice.setdefault(_normalizar(texto), []).append((sid.split(".")[0], sid, texto))
        self.online = bool(stats)

        self.unicos: dict[str, str] = {}  # nome -> base
        itens = _baixar("items")
        for grupo in (itens or {}).get("result", []):
            for e in grupo.get("entries", []):
                nome = e.get("name")
                if nome and e.get("flags", {}).get("unique"):
                    base = e.get("type", "")
                    # prefere a base "normal" (sem Runemastered/Runeforged)
                    if nome not in self.unicos or not re.match(r"Rune(mastered|forged)", base):
                        self.unicos[nome] = base

        ligas = [l["id"] for l in ((_baixar("leagues") or {}).get("result", [])) if l.get("realm") == "poe2"]
        self.ligas = ligas
        self.liga = liga or (ligas[0] if ligas else "Standard")

    # ------------------------------------------------------------ stats
    def resolver(self, texto: str, minimo: float) -> ModResolvido:
        chave = _normalizar(texto)
        candidatos = self.indice.get(chave)
        if not candidatos:
            perto = difflib.get_close_matches(chave, self.indice.keys(), n=1, cutoff=0.86)
            candidatos = self.indice.get(perto[0]) if perto else None
        if not candidatos:
            return ModResolvido(texto, minimo, None, None)
        candidatos = sorted(
            candidatos,
            key=lambda c: ORDEM_GRUPOS.index(c[0]) if c[0] in ORDEM_GRUPOS else 99,
        )
        grupo, sid, txt = candidatos[0]
        return ModResolvido(texto, minimo, sid, f"{txt} ({grupo})")

    # ------------------------------------------------------------ link
    def link(self, categoria: str, mods: list[dict], unico: str = "", nivel_max: int = 0) -> tuple[str, list[ModResolvido]]:
        query: dict = {"status": {"option": "online"}}
        filtros: dict = {}
        resolvidos: list[ModResolvido] = []

        if unico:
            query["name"] = unico
            if unico in self.unicos:
                query["type"] = self.unicos[unico]
        elif categoria:
            filtros["type_filters"] = {"filters": {"category": {"option": categoria}}}

        # Só nos raros: o único é a meta da próxima etapa, pode ter nível maior.
        if nivel_max and nivel_max > 0 and not unico:
            filtros["req_filters"] = {"filters": {"lvl": {"max": int(nivel_max)}}}

        stat_filtros = []
        for m in mods:
            r = self.resolver(m["texto"], m.get("minimo", 0) or 0)
            resolvidos.append(r)
            if r.stat_id:
                f = {"id": r.stat_id}
                if r.minimo:
                    f["value"] = {"min": r.minimo}
                stat_filtros.append(f)
        if stat_filtros:
            query["stats"] = [{"type": "and", "filters": stat_filtros}]
        if filtros:
            query["filters"] = filtros

        busca = {"query": query, "sort": {"price": "asc"}}
        host = "www" if self.site == "www" else self.site
        url = (
            f"https://{host}.pathofexile.com/trade2/search/poe2/{quote(self.liga)}"
            f"?q={quote(json.dumps(busca, separators=(',', ':')))}"
        )
        return url, resolvidos
