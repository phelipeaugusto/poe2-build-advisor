"""Leitura de builds do Path of Building (PoE 2).

Aceita: código PoB (o texto longo que o poe.ninja e o Mobalytics exportam),
link do pobb.in (o "Copy Code" do Mobalytics copia um desses) ou um arquivo
.txt contendo qualquer um dos dois.
"""

from __future__ import annotations

import base64
import os
import re
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass, field

import httpx

USER_AGENT = "poe-build-advisor/1.0"
POBB_RE = re.compile(r"https?://pobb\.in/([A-Za-z0-9_-]+)")

# Slots que importam para a análise (ignora "Weapon 1 Swap", "Ring 3" vazio etc.).
SLOTS_IGNORADOS = re.compile(r"Swap|Set 3|Graft", re.I)

# Linhas do texto do item que só fazem barulho para a IA.
LINHAS_IGNORADAS = re.compile(
    r"^(Unique ID|Item Level|LevelReq|Implicits|Sockets|Rune|Quality|Radius|"
    r"Limited to|Has Alt Variant|Selected Variant|Variant|League|Source|"
    r"Catalyst|Talisman Tier|Prefix|Suffix|Crafted|Corrupted: false)\b",
    re.I,
)


@dataclass
class Gema:
    nome: str
    nivel: int
    qualidade: int
    suporte: bool
    ativa: bool


@dataclass
class GrupoSkill:
    gemas: list[Gema]
    ativo: bool
    origem: str  # "Tree:..." / "Item:..." quando a skill vem da árvore ou de um item

    def texto(self) -> str:
        principais = [g for g in self.gemas if not g.suporte]
        suportes = [g for g in self.gemas if g.suporte]
        if not principais:
            principais, suportes = self.gemas[:1], self.gemas[1:]
        cab = ", ".join(f"{g.nome} (nv {g.nivel}{f', q{g.qualidade}' if g.qualidade else ''})" for g in principais)
        sup = ", ".join(g.nome + ("" if g.ativa else " [desligada]") for g in suportes)
        extra = f"  [vem de {self.origem}]" if self.origem else ""
        estado = "" if self.ativo else " [grupo desligado]"
        return f"{cab}{(' + ' + sup) if sup else ''}{extra}{estado}"


@dataclass
class Variante:
    titulo: str
    itens: dict[str, str] = field(default_factory=dict)  # slot -> texto do item
    skills: list[GrupoSkill] = field(default_factory=list)


@dataclass
class Build:
    classe: str
    ascendencia: str
    nivel: int
    stats: dict[str, float]
    variantes: list[Variante]
    notas: str
    variante_ativa: str

    def variante(self, titulo: str | None) -> Variante:
        if titulo:
            for v in self.variantes:
                if titulo.lower() in v.titulo.lower():
                    return v
            nomes = ", ".join(v.titulo for v in self.variantes)
            raise SystemExit(f"Variante '{titulo}' não existe. Variantes da build: {nomes}")
        for v in self.variantes:
            if v.titulo == self.variante_ativa:
                return v
        return self.variantes[0]


# ---------------------------------------------------------------- entrada

def obter_codigo(entrada: str) -> str:
    """Transforma link pobb.in, caminho de arquivo ou código em código PoB."""
    entrada = entrada.strip().strip('"')
    if not entrada:
        raise SystemExit("Entrada vazia: cole o código PoB ou o link do pobb.in.")
    if len(entrada) < 500 and os.path.isfile(entrada):
        with open(entrada, encoding="utf-8") as f:
            return obter_codigo(f.read())
    if re.search(r"mobalytics\.gg", entrada, re.I):
        raise SystemExit(
            "Esse é o link da página do Mobalytics, e o site não deixa o programa ler a página. "
            "Na página do guia, clique em 'Path of Building Code' e depois em 'Copy Code': "
            "isso copia um link https://pobb.in/... Cole esse link aqui."
        )
    if re.search(r"poe\.ninja", entrada, re.I):
        raise SystemExit(
            "Esse é o link da página do poe.ninja. Na página do personagem, copie o campo "
            "'Import Code for Path of Building' (o texto longo que começa com eN...) e cole aqui."
        )
    m = POBB_RE.search(entrada)
    if not m and re.match(r"https?://", entrada, re.I):
        raise SystemExit("Link não reconhecido. Use um link https://pobb.in/... ou cole o código do Path of Building.")
    if m:
        r = httpx.get(
            f"https://pobb.in/{m.group(1)}/raw",
            headers={"User-Agent": USER_AGENT},
            timeout=30,
            follow_redirects=True,
        )
        r.raise_for_status()
        return r.text.strip()
    return entrada


def decodificar(codigo: str) -> str:
    s = re.sub(r"\s+", "", codigo).replace("-", "+").replace("_", "/")
    s += "=" * (-len(s) % 4)
    try:
        return zlib.decompress(base64.b64decode(s)).decode("utf-8")
    except Exception as e:  # noqa: BLE001 - qualquer falha aqui é "código inválido"
        raise SystemExit(f"Não consegui ler o código PoB ({e}). Confira se copiou o código inteiro.") from e


# ---------------------------------------------------------------- parsing

def _limpar_item(texto: str) -> str:
    linhas = [l.strip() for l in texto.strip().splitlines() if l.strip()]
    variante = None
    for l in linhas:
        m = re.match(r"Selected Variant:\s*(\d+)", l)
        if m:
            variante = m.group(1)
    saida = []
    for l in linhas:
        m = re.search(r"\{variant:([\d,]+)\}", l)
        if m and variante and variante not in m.group(1).split(","):
            continue  # linha de outra variante do único
        if LINHAS_IGNORADAS.match(l):
            continue
        l = l.replace("{enchant}{rune}", "[runa] ").replace("{crafted}", "[craft] ")
        l = l.replace("{fractured}", "[fractured] ").replace("{desecrated}", "[desecrated] ")
        l = re.sub(r"\{[^}]*\}", "", l).strip()
        if l.startswith("Rarity:"):
            l = l.replace("Rarity: ", "Raridade: ")
        if l:
            saida.append(l)
    return "\n".join(saida)


def _limpar_notas(notas: str) -> str:
    notas = re.sub(r"\^x[0-9A-Fa-f]{6}", "", notas)
    notas = re.sub(r"\^\d", "", notas)
    notas = re.sub(r"[ \t]+", " ", notas)
    notas = re.sub(r"\n\s*\n+", "\n", notas)
    return notas.strip()


def _ler_skills(skillset: ET.Element) -> list[GrupoSkill]:
    grupos = []
    for sk in skillset.findall("Skill"):
        gemas = []
        for g in sk.findall("Gem"):
            gem_id = g.get("gemId", "") + g.get("skillId", "")
            gemas.append(
                Gema(
                    nome=g.get("nameSpec") or g.get("skillId") or "?",
                    nivel=int(float(g.get("level") or 0)),
                    qualidade=int(float(g.get("quality") or 0)),
                    suporte="Support" in gem_id,
                    ativa=g.get("enabled", "true") == "true",
                )
            )
        if gemas:
            grupos.append(GrupoSkill(gemas, sk.get("enabled", "true") == "true", sk.get("source", "")))
    return grupos


def ler_build(codigo_ou_link: str) -> Build:
    raiz = ET.fromstring(decodificar(obter_codigo(codigo_ou_link)))
    b = raiz.find("Build")
    if b is None:
        raise SystemExit("O código não parece ser um export do Path of Building.")

    stats = {}
    for ps in b.findall("PlayerStat"):
        try:
            stats[ps.get("stat")] = float(ps.get("value"))
        except (TypeError, ValueError):
            pass

    # Itens: lista global (id -> texto) + conjuntos (ItemSet) apontando para eles.
    itens_xml = raiz.find("Items")
    textos = {}
    conjuntos: dict[str, dict[str, str]] = {}
    ativo_itens = None
    if itens_xml is not None:
        textos = {it.get("id"): _limpar_item(it.text or "") for it in itens_xml.findall("Item")}
        ativo_itens = itens_xml.get("activeItemSet")
        for iset in itens_xml.findall("ItemSet"):
            titulo = iset.get("title") or "Atual"
            slots = {}
            for s in iset.findall("Slot"):
                item_id = s.get("itemId", "0")
                nome = s.get("name", "")
                if item_id != "0" and item_id in textos and not SLOTS_IGNORADOS.search(nome):
                    slots[nome] = textos[item_id]
            conjuntos[titulo] = slots
            if iset.get("id") == ativo_itens:
                ativo_itens = titulo

    skills_xml = raiz.find("Skills")
    conj_skills: dict[str, list[GrupoSkill]] = {}
    ativo_skills = None
    if skills_xml is not None:
        sets = skills_xml.findall("SkillSet") or [skills_xml]
        for ss in sets:
            titulo = ss.get("title") or "Atual"
            conj_skills[titulo] = _ler_skills(ss)
            if ss.get("id") == skills_xml.get("activeSkillSet"):
                ativo_skills = titulo

    if len(conjuntos) <= 1 and len(conj_skills) <= 1:
        # Personagem (poe.ninja): um conjunto só de cada, com títulos diferentes
        # ("Default" nos itens, sem título nas skills). Junta numa variante.
        titulo = "Atual"
        conjuntos = {titulo: next(iter(conjuntos.values()), {})}
        conj_skills = {titulo: next(iter(conj_skills.values()), [])}
        ativo_itens = ativo_skills = titulo
    titulos = list(dict.fromkeys(list(conjuntos) + list(conj_skills)))
    variantes = [Variante(t, conjuntos.get(t, {}), conj_skills.get(t, [])) for t in titulos]
    if not variantes:
        raise SystemExit("A build não tem itens nem skills.")

    notas_el = raiz.find("Notes")
    return Build(
        classe=b.get("className", "?"),
        ascendencia=b.get("ascendClassName", "?"),
        nivel=int(b.get("level", "0")),
        stats=stats,
        variantes=variantes,
        notas=_limpar_notas(notas_el.text or "") if notas_el is not None else "",
        variante_ativa=ativo_itens or ativo_skills or variantes[0].titulo,
    )


# ---------------------------------------------------------------- texto p/ IA

STATS_RESUMO = [
    ("Life", "Vida"), ("EnergyShield", "Energy Shield"), ("Mana", "Mana"), ("Spirit", "Spirit"),
    ("SpiritUnreserved", "Spirit livre"), ("Armour", "Armour"), ("Evasion", "Evasion"),
    ("FireResist", "Res Fire %"), ("ColdResist", "Res Cold %"), ("LightningResist", "Res Lightning %"),
    ("ChaosResist", "Res Chaos %"), ("LifeRegenRecovery", "Life regen/s"), ("ManaRegenRecovery", "Mana regen/s"),
    ("TotalEHP", "EHP total"), ("PhysicalMaximumHitTaken", "Max hit físico"),
    ("FireMaximumHitTaken", "Max hit fire"), ("ColdMaximumHitTaken", "Max hit cold"),
    ("LightningMaximumHitTaken", "Max hit lightning"), ("ChaosMaximumHitTaken", "Max hit chaos"),
    ("CombinedDPS", "DPS (skill principal)"), ("Str", "Str"), ("Dex", "Dex"), ("Int", "Int"),
]


def resumo_stats(stats: dict[str, float]) -> str:
    partes = [f"{rotulo}: {stats[k]:.0f}" for k, rotulo in STATS_RESUMO if k in stats]
    return " | ".join(partes) if partes else "(sem stats calculados no export)"


def texto_variante(v: Variante) -> str:
    linhas = [f"### Variante: {v.titulo}", "Itens:"]
    for slot, item in v.itens.items():
        linhas.append(f"- [{slot}]\n  " + item.replace("\n", "\n  "))
    linhas.append("Skills (gema principal + suportes):")
    for g in v.skills:
        linhas.append(f"- {g.texto()}")
    return "\n".join(linhas)
