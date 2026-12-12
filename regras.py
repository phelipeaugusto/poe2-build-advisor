"""Análise automática, sem IA: compara peça a peça e gem a gem com o guia.

Gera o mesmo formato da análise do Claude (ia.py), então o relatório e a
interface usam os dois do mesmo jeito.
"""

from __future__ import annotations

import math
import re

import pob

CAP_RES = 75

# chave -> (texto no trade, rótulo em português, peso por ponto)
STATS = {
    "life": ("+# total maximum Life", "vida", 1.0),
    "fire": ("+#% total to Fire Resistance", "res. fire", 2.0),
    "cold": ("+#% total to Cold Resistance", "res. cold", 2.0),
    "lightning": ("+#% total to Lightning Resistance", "res. lightning", 2.0),
    "chaos": ("+#% total to Chaos Resistance", "res. chaos", 0.5),
    "regen": ("# Life Regeneration per second", "life regen", 3.0),
    "lok": ("Gain # Life per enemy killed", "vida por kill", 2.0),
    "ms": ("#% increased Movement Speed", "velocidade de movimento", 3.0),
    "spirit": ("# to Spirit", "Spirit", 2.0),
    "cast": ("#% increased Cast Speed", "cast speed", 2.0),
    "es": ("+# total maximum Energy Shield", "energy shield", 0.4),
    "minion_lvl": ("# to Level of all Minion Skills", "nível de minion skills", 12.0),
    "spell_lvl": ("# to Level of all Spell Skills", "nível de spell skills", 18.0),
    "instant": ("#% of Recovery applied Instantly", "recuperação instantânea", 2.0),
    "str": ("+# total to Strength", "Strength", 0.3),
    "int": ("+# total to Intelligence", "Intelligence", 0.3),
    "dex": ("+# total to Dexterity", "Dexterity", 0.3),
}
RES = ("fire", "cold", "lightning")

PADROES = [
    (r"^\+?(-?[\d.]+) to maximum Life$", ["life"]),
    (r"^\+?(-?[\d.]+)% to Fire Resistance$", ["fire"]),
    (r"^\+?(-?[\d.]+)% to Cold Resistance$", ["cold"]),
    (r"^\+?(-?[\d.]+)% to Lightning Resistance$", ["lightning"]),
    (r"^\+?(-?[\d.]+)% to Chaos Resistance$", ["chaos"]),
    (r"^\+?(-?[\d.]+)% to all Elemental Resistances$", list(RES)),
    (r"^\+?(-?[\d.]+)% to Fire and Cold Resistances$", ["fire", "cold"]),
    (r"^\+?(-?[\d.]+)% to Fire and Lightning Resistances$", ["fire", "lightning"]),
    (r"^\+?(-?[\d.]+)% to Cold and Lightning Resistances$", ["cold", "lightning"]),
    (r"^([\d.]+) Life Regeneration per second$", ["regen"]),
    (r"^Gain ([\d.]+) Life per enemy killed$", ["lok"]),
    (r"^([\d.]+)% increased Movement Speed$", ["ms"]),
    (r"^\+?([\d.]+) to Spirit$", ["spirit"]),
    (r"^([\d.]+)% increased Cast Speed$", ["cast"]),
    (r"^\+?([\d.]+) to maximum Energy Shield$", ["es"]),
    (r"^\+?(\d+) to Level of all Minion Skills$", ["minion_lvl"]),
    (r"^\+?(\d+) to Level of all Spell Skills$", ["spell_lvl"]),
    (r"^([\d.]+)% of Recovery applied Instantly$", ["instant"]),
    (r"^\+?([\d.]+) to Strength$", ["str"]),
    (r"^\+?([\d.]+) to Intelligence$", ["int"]),
    (r"^\+?([\d.]+) to Dexterity$", ["dex"]),
    (r"^\+?([\d.]+) to Strength and Intelligence$", ["str", "int"]),
    (r"^\+?([\d.]+) to all Attributes$", ["str", "int", "dex"]),
]
PADROES = [(re.compile(p, re.I), ks) for p, ks in PADROES]

CATEGORIA_SLOT = {
    "Helmet": "armour.helmet", "Body Armour": "armour.chest", "Gloves": "armour.gloves",
    "Boots": "armour.boots", "Amulet": "accessory.amulet", "Belt": "accessory.belt",
    "Ring 1": "accessory.ring", "Ring 2": "accessory.ring",
}
SLOTS_PT = {
    "Helmet": "Helmet", "Body Armour": "Body Armour", "Gloves": "Gloves", "Boots": "Boots",
    "Amulet": "Amulet", "Belt": "Belt", "Ring 1": "Ring 1", "Ring 2": "Ring 2",
    "Weapon 1": "Arma", "Weapon 2": "Off-hand", "Flask 1": "Life Flask", "Flask 2": "Mana Flask",
}

# Skills que não contam na comparação de gems.
SKILLS_IGNORADAS = {"Mace Strike", "Spear Throw", "Punch", "Default Attack"}


# ---------------------------------------------------------------- passo a passo

RUNAS_RES = {"fire": "Desert Rune", "cold": "Glacial Rune", "lightning": "Storm Rune"}


def passos_comprar_raro(piores_res: list[str]) -> list[str]:
    passos = [
        "Clique em 'Buscar no trade' na opção que cabe no seu bolso. A busca já abre filtrada e ordenada pelo mais barato.",
        "Confira o preço e se o nível de requisito do item é menor ou igual ao seu.",
        "Use o botão do anúncio para falar com o vendedor (ou ir ao hideout dele) e feche a compra no jogo.",
        "Equipe o item e, se ele tiver socket vazio, coloque uma runa.",
    ]
    if piores_res:
        r = piores_res[0]
        passos[-1] += f" Sua resistência mais baixa é {r}: use {RUNAS_RES[r]} (Lesser/normal/Greater conforme o nível)."
    passos.append(
        "Alternativa sem trade: pegue uma base com nível de item alto, use Orb of Transmutation e Augmentation, "
        "depois Regal Orb, e Exalted Orb para adicionar mods até ter vida e resistência."
    )
    return passos


def passos_unico(nome: str) -> list[str]:
    return [
        f"Clique em 'Buscar no trade' na opção {nome}. A busca já procura o único pelo nome.",
        "Compare os rolls dos anúncios: os mais baratos costumam ter os valores mais baixos.",
        "Use o botão do anúncio para falar com o vendedor (ou ir ao hideout dele) e feche a compra.",
        f"{nome} também pode cair de qualquer monstro, mas não dá para farmar direto: comprar é o caminho certo.",
    ]


def passos_gem(acao: str, skill: str) -> list[str]:
    if acao.startswith("Adicionar"):
        return [
            f"Consiga um Uncut Skill Gem (ou Uncut Spirit Gem, se {skill} reservar Spirit) do nível que você consegue usar. Cai de monstros e vende no trade e no Currency Exchange.",
            f"Clique com o botão direito no Uncut Gem e escolha {skill}.",
            "Para cada suporte listado, use um Uncut Support Gem e escolha o suporte.",
            f"No painel de skills, encaixe os suportes no {skill}.",
        ]
    if acao.startswith("Não está no guia"):
        return [f"Abra o painel de skills e remova {skill}. Isso libera Spirit e sockets de suporte."]
    passos = []
    if "colocar" in acao.lower():
        passos.append("Use um Uncut Support Gem para criar cada suporte que falta e encaixe no skill.")
    if "tirar" in acao.lower():
        passos.append("Remova os suportes que sobram: eles ocupam lugar dos que o guia usa.")
    if "subir" in acao.lower():
        passos.append("Use um Uncut Skill Gem de nível maior e escolha a mesma skill, ou deixe a gem ganhar experiência.")
    return passos


# ---------------------------------------------------------------- itens


class Item:
    def __init__(self, slot: str, texto: str):
        self.slot = slot
        self.texto = texto
        linhas = texto.splitlines()
        self.raridade = linhas[0].replace("Raridade: ", "").upper() if linhas else ""
        self.unico = self.raridade == "UNIQUE"
        self.nome = linhas[1] if len(linhas) > 1 else ""
        self.base = linhas[2] if len(linhas) > 2 else ""
        inicio = 3
        if self.raridade in ("MAGIC", "NORMAL"):
            self.base = self.nome  # mágico/normal: o nome já é a base, mods começam na linha 2
            inicio = 2
        self.stats = _stats(linhas[inicio:])

    @property
    def titulo(self) -> str:
        if self.unico:
            return f"{self.nome} ({self.base})"
        if self.raridade == "RARE" and self.nome != "New Item":
            return f"{self.nome} ({self.base})"
        return self.base


def _stats(linhas: list[str]) -> dict[str, float]:
    s: dict[str, float] = {}
    for bruta in linhas:
        l = re.sub(r"^\[(runa|craft|fractured|desecrated)\]\s*", "", bruta)
        l = re.sub(r"^Bonded:\s*", "", l)
        l = re.sub(r"\((-?[\d.]+)-(-?[\d.]+)\)", lambda m: f"{(float(m.group(1)) + float(m.group(2))) / 2:g}", l)
        m = re.match(r"^Energy Shield:\s*(\d+)", l)
        if m:
            s["es_base"] = float(m.group(1))
            continue
        for rx, chaves in PADROES:
            m = rx.match(l)
            if m:
                for k in chaves:
                    s[k] = s.get(k, 0) + float(m.group(1))
                break
    return s


def _categoria(slot: str, item: Item | None) -> str | None:
    if slot in CATEGORIA_SLOT:
        return CATEGORIA_SLOT[slot]
    if slot.startswith("Flask") and item:
        return "flask.mana" if "Mana" in item.base else "flask.life"
    if slot.startswith("Weapon") and item:
        b = item.base.lower()
        for chave, cat in [("wand", "weapon.wand"), ("sceptre", "weapon.sceptre"), ("staff", "weapon.staff"),
                           ("focus", "armour.focus"), ("shield", "armour.shield"), ("greathammer", "weapon.twomace"),
                           ("maul", "weapon.twomace"), ("hammer", "weapon.onemace"), ("mace", "weapon.onemace"),
                           ("quarterstaff", "weapon.warstaff"), ("bow", "weapon.bow"), ("spear", "weapon.spear")]:
            if chave in b:
                return cat
    return None


def _peso(chave: str, meus_stats: dict[str, float]) -> float:
    w = STATS[chave][2]
    if chave in RES:
        atual = meus_stats.get({"fire": "FireResist", "cold": "ColdResist", "lightning": "LightningResist"}[chave], 0)
        return w if atual < CAP_RES else 0.3
    return w


def _fmt(v: float) -> str:
    v = round(v, 1)
    return str(int(v)) if v == int(v) else f"{v:g}"


def _top(stats: dict[str, float], meus: dict[str, float], n: int = 4) -> list[str]:
    chaves = [k for k in STATS if stats.get(k, 0) > 0]
    return sorted(chaves, key=lambda k: stats[k] * _peso(k, meus), reverse=True)[:n]


def _base_gem(nome: str) -> str:
    return re.sub(r"\s+(I|II|III|IV|V)$", "", nome)


def _descr(stats: dict[str, float], chaves: list[str]) -> str:
    pct = {"fire", "cold", "lightning", "chaos", "ms", "cast", "instant"}
    partes = [f"{_fmt(stats[k])}{'%' if k in pct else ''} {STATS[k][1]}" for k in chaves if stats.get(k)]
    return ", ".join(partes) if partes else "nada relevante"


def _opcoes_raro(g: Item, meus: dict[str, float], piores_res: list[str], categoria: str,
                 atual: dict[str, float] | None = None) -> list[dict]:
    chaves = [k for k in STATS if g.stats.get(k, 0) > 0 and k not in ("str", "int", "dex")]
    chaves.sort(key=lambda k: g.stats[k] * _peso(k, meus), reverse=True)

    if categoria.startswith("flask"):
        v = g.stats.get("instant", 0)
        if not v:
            return []
        return [
            {"tier": "perfeito", "descricao": f"Igual ao guia: {_fmt(v)}% de recuperação instantânea.", "unico": "",
             "mods": [{"texto": STATS["instant"][0], "minimo": math.floor(v * 0.9)}]},
            {"tier": "intermediario", "descricao": "Recuperação instantânea menor.", "unico": "",
             "mods": [{"texto": STATS["instant"][0], "minimo": math.floor(v * 0.6)}]},
            {"tier": "barato", "descricao": "Qualquer roll do prefixo. Já ajuda.", "unico": "",
             "mods": [{"texto": STATS["instant"][0], "minimo": 1}]},
        ]
    if not chaves:
        return []

    perf = [{"texto": STATS[k][0], "minimo": math.floor(g.stats[k] * 0.85)} for k in chaves[:4]]
    # Não deixar a troca piorar uma resistência que já está abaixo do cap.
    for k in piores_res:
        valor = math.floor((atual or {}).get(k, 0))
        if valor <= 0:
            continue
        mod = next((m for m in perf if m["texto"] == STATS[k][0]), None)
        if mod:
            mod["minimo"] = max(mod["minimo"], valor)
        elif len(perf) < 4:
            perf.append({"texto": STATS[k][0], "minimo": valor})
        else:
            perf[-1] = {"texto": STATS[k][0], "minimo": valor}
    opcoes = [{"tier": "perfeito", "descricao": f"Como o do guia: {_descr(g.stats, chaves[:4])}.", "unico": "", "mods": perf}]

    soma_res = sum(g.stats.get(k, 0) for k in RES)
    extra = [k for k in chaves if k not in RES and k != "life"]
    inter = []
    if g.stats.get("life"):
        inter.append({"texto": STATS["life"][0], "minimo": math.floor(g.stats["life"] * 0.7)})
    if soma_res:
        inter.append({"texto": "+#% total Elemental Resistance", "minimo": math.floor(soma_res * 0.6)})
    if extra:
        inter.append({"texto": STATS[extra[0]][0], "minimo": math.floor(g.stats[extra[0]] * 0.7)})
    if inter:
        desc = ("Valores menores e resistência somada, sem exigir qual." if soma_res
                else "Os mesmos mods principais com valores menores.")
        opcoes.append({"tier": "intermediario", "descricao": desc, "unico": "", "mods": inter[:3]})

    barato = []
    if categoria == "armour.boots" and g.stats.get("ms"):
        barato.append({"texto": STATS["ms"][0], "minimo": 10})
    res_alvo = next((k for k in piores_res if g.stats.get(k)), piores_res[0] if soma_res and piores_res else None)
    if res_alvo:
        barato.append({"texto": STATS[res_alvo][0], "minimo": 20})
    if g.stats.get("life"):
        barato.append({"texto": STATS["life"][0], "minimo": math.floor(g.stats["life"] * 0.4)})
    if not barato and chaves:
        barato.append({"texto": STATS[chaves[0]][0], "minimo": math.floor(g.stats[chaves[0]] * 0.5)})
    opcoes.append({"tier": "barato", "descricao": "O mínimo que já resolve o principal.", "unico": "", "mods": barato[:3]})
    return opcoes


def _comparar_itens(guia_v: pob.Variante, meu_v: pob.Variante, meus: dict[str, float], nivel: int) -> list[dict]:
    piores_res = sorted((k for k in RES), key=lambda k: meus.get({"fire": "FireResist", "cold": "ColdResist", "lightning": "LightningResist"}[k], 0))
    piores_res = [k for k in piores_res if meus.get({"fire": "FireResist", "cold": "ColdResist", "lightning": "LightningResist"}[k], 0) < CAP_RES]
    itens = []
    for slot, texto_g in guia_v.itens.items():
        if slot.startswith("Charm"):
            continue
        g = Item(slot, texto_g)
        m = Item(slot, meu_v.itens[slot]) if slot in meu_v.itens else None
        categoria = _categoria(slot, g)
        if not categoria:
            continue
        nome_slot = SLOTS_PT.get(slot, slot)

        if g.unico:
            if m and m.unico and m.nome == g.nome:
                continue
            motivo = f"O guia usa {g.nome} nesta etapa e você está com {m.titulo if m else 'o slot vazio'}."
            opcoes = [{"tier": "perfeito", "descricao": f"{g.nome}: peça-chave da build nesta etapa.", "unico": g.nome, "mods": []}]
            if not slot.startswith("Weapon"):
                alt = _opcoes_raro(g, meus, piores_res, categoria)
                for o in alt[1:]:
                    o["descricao"] = "Enquanto não tem o único: " + o["descricao"][0].lower() + o["descricao"][1:]
                opcoes += alt[1:]
            itens.append({"slot": nome_slot, "categoria": categoria, "nivel_max": nivel, "motivo": motivo,
                          "pontos": 150, "opcoes": opcoes, "_slot_pob": slot,
                          "como_conseguir": passos_unico(g.nome)})
            continue

        mst = m.stats if m else {}
        ganhos = {k: g.stats.get(k, 0) - mst.get(k, 0) for k in STATS if g.stats.get(k, 0) > mst.get(k, 0)}
        perdas = {k: mst.get(k, 0) - g.stats.get(k, 0) for k in STATS if mst.get(k, 0) > g.stats.get(k, 0)}
        pontos = sum(v * _peso(k, meus) for k, v in ganhos.items())
        pontos -= sum(v * _peso(k, meus) for k, v in perdas.items())
        if m is None:
            pontos += 30
        if pontos < 35:
            continue
        opcoes = _opcoes_raro(g, meus, piores_res, categoria, mst)
        if not opcoes:
            continue
        top_ganhos = sorted(ganhos, key=lambda k: ganhos[k] * _peso(k, meus), reverse=True)[:3]
        top_perdas = [k for k in sorted(perdas, key=lambda k: perdas[k] * _peso(k, meus), reverse=True)[:2]
                      if perdas[k] * _peso(k, meus) >= 10]
        seu = f"Seu {m.titulo}: {_descr(mst, _top(mst, meus))}." if m else "Você não tem nada nesse slot."
        motivo = f"{seu} O do guia: {_descr(g.stats, _top(g.stats, meus))}. Você ganha {_descr(ganhos, top_ganhos)}."
        if top_perdas:
            motivo += f" Atenção: o seu tem {_descr(perdas, top_perdas)} a mais; reponha isso em outra peça."
        itens.append({"slot": nome_slot, "categoria": categoria, "nivel_max": nivel, "motivo": motivo,
                      "pontos": pontos, "opcoes": opcoes, "_slot_pob": slot,
                      "como_conseguir": passos_comprar_raro(piores_res)})

    itens.sort(key=lambda i: i["pontos"], reverse=True)
    for i, it in enumerate(itens[:8], 1):
        it["prioridade"] = i
    return itens[:8]


# ---------------------------------------------------------------- gems

def _chave(g: pob.GrupoSkill) -> str:
    principais = [x.nome for x in g.gemas if not x.suporte]
    return principais[0] if principais else g.gemas[0].nome


def _comparar_gems(guia_v: pob.Variante, meu_v: pob.Variante) -> list[dict]:
    def validos(v):
        return {
            _chave(g): g for g in v.skills
            if _chave(g) not in SKILLS_IGNORADAS and not g.origem.startswith(("Default", "Item"))
        }

    guia, meu = validos(guia_v), validos(meu_v)
    saida = []
    for nome, g in guia.items():
        sup_g = [x.nome for x in g.gemas if x.suporte]
        outras_g = [x.nome for x in g.gemas if not x.suporte][1:]
        if nome not in meu:
            junto = " + ".join(outras_g + sup_g)
            saida.append({"skill": nome, "acao": f"Adicionar{f' com {junto}' if junto else ''}. Está no guia e você não usa."})
            continue
        m = meu[nome]
        sup_m = [x.nome for x in m.gemas if x.suporte]
        bases_m = {_base_gem(x.nome) for x in m.gemas}
        bases_g = {_base_gem(x) for x in sup_g}
        faltam = [s for s in sup_g + outras_g if _base_gem(s) not in bases_m]
        sobram = [s for s in sup_m if _base_gem(s) not in bases_g]
        partes = []
        if faltam:
            partes.append("colocar " + ", ".join(faltam))
        if sobram:
            partes.append("tirar " + ", ".join(sobram))
        nivel_g = max((x.nivel for x in g.gemas if not x.suporte), default=0)
        nivel_m = max((x.nivel for x in m.gemas if not x.suporte), default=0)
        if nivel_g - nivel_m >= 3:
            partes.append(f"subir a gem do nível {nivel_m} para perto do {nivel_g} (Uncut Gems)")
        if partes:
            saida.append({"skill": nome, "acao": "; ".join(p[0].upper() + p[1:] for p in partes) + "."})
    for nome in meu:
        if nome not in guia:
            saida.append({"skill": nome, "acao": "Não está no guia nesta etapa. Pode tirar e liberar o socket ou o Spirit."})
    for item in saida:
        item["como_conseguir"] = passos_gem(item["acao"], item["skill"])
    return saida


# ---------------------------------------------------------------- variante

def escolher_variante(guia: pob.Build, meu: pob.Build) -> pob.Variante:
    """Escolhe a etapa do guia mais parecida com o personagem."""
    meu_v = meu.variante(None)
    meus_unicos = {Item(s, t).nome for s, t in meu_v.itens.items() if Item(s, t).unico}
    minhas_skills = {_chave(g) for g in meu_v.skills}
    melhor, nota_melhor = guia.variantes[0], -1e9
    for v in guia.variantes:
        unicos = {Item(s, t).nome for s, t in v.itens.items() if Item(s, t).unico}
        tem = len(unicos & meus_unicos)
        falta = len(unicos - meus_unicos)
        skills = {_chave(g) for g in v.skills}
        sobreposicao = len(skills & minhas_skills) / max(1, len(skills))
        nota = tem * 3 - falta * 1.5 + sobreposicao * 2
        if nota > nota_melhor:
            melhor, nota_melhor = v, nota
    return melhor


# ---------------------------------------------------------------- principal

def analisar(guia: pob.Build, meu: pob.Build, variante: str | None = None) -> dict:
    alvo = guia.variante(variante) if variante else escolher_variante(guia, meu)
    meu_v = meu.variante(None)
    s = meu.stats
    itens = _comparar_itens(alvo, meu_v, s, meu.nivel)
    gems = _comparar_gems(alvo, meu_v)

    prioridades = []
    res_atual = {"Fire": s.get("FireResist"), "Cold": s.get("ColdResist"), "Lightning": s.get("LightningResist")}
    faltando = {k: CAP_RES - v for k, v in res_atual.items() if v is not None and v < CAP_RES}
    if faltando:
        total = sum(faltando.values())
        lista = ", ".join(f"{k} {_fmt(res_atual[k])}%" for k in faltando)
        mais_baixa = min(faltando, key=lambda k: res_atual[k])
        runa = {"Fire": "Desert Rune", "Cold": "Glacial Rune", "Lightning": "Storm Rune"}[mais_baixa]
        prioridades.append({"titulo": "Resistências fora do cap",
                            "detalhe": f"{lista}. Faltam {_fmt(total)}% no total para 75%. Resistência baixa é o que mais mata no PoE 2.",
                            "como_conseguir": [
                                "Se ainda não fez, pegue as recompensas de +5% de Fire, Cold e Lightning no Halls of the Dead (Act 4).",
                                f"Troque runas de outras resistências por {runa} nas peças com socket: sua resistência mais baixa é {mais_baixa}.",
                                "Compre as peças da lista de itens abaixo começando pela opção Barato: quase todas trazem resistência.",
                                "Depois de cada troca, confira as resistências no painel do personagem até todas chegarem a 75%.",
                            ]})
    if s.get("SpiritUnreserved", 0) < 0:
        prioridades.append({"titulo": "Spirit negativo",
                            "detalhe": f"Faltam {_fmt(-s['SpiritUnreserved'])} de Spirit: alguma aura ou minion está desligada. Tire as skills que não estão no guia.",
                            "como_conseguir": [
                                "No painel de skills, remova as skills que reservam Spirit e não estão no guia (veja a lista de gems).",
                                "Se o guia pede quality numa gem de Spirit, use Gemcutter's Prism nela até 20%: botão direito na prism, clique na gem.",
                                "Itens com '+# to Spirit' (body armour, arma) também resolvem. Não troque uma peça com Spirit sem repor esse valor.",
                            ]})
    if s.get("LifeRegenRecovery", 0) < 0:
        prioridades.append({"titulo": "Vida drenando",
                            "detalhe": f"Life regen em {_fmt(s['LifeRegenRecovery'])}/s. Procure life regen, vida por kill e flask com recuperação instantânea, como nos itens do guia.",
                            "como_conseguir": [
                                "Compre uma Life Flask com o prefixo '% of Recovery applied Instantly' (é barata no trade) ou role uma com Orb of Alteration.",
                                "Nas peças novas, priorize 'Life Regeneration per second' (amulet, belt, boots) e 'Gain # Life per enemy killed' (gloves, arma).",
                                "Se sua arma tiver socket, coloque uma runa com vida por kill.",
                            ]})
    vida_g = sum(Item(sl, t).stats.get("life", 0) for sl, t in alvo.itens.items())
    vida_m = sum(Item(sl, t).stats.get("life", 0) for sl, t in meu_v.itens.items())
    if vida_g and vida_m < vida_g * 0.8:
        prioridades.append({"titulo": "Pouca vida nos itens",
                            "detalhe": f"Seus itens somam {_fmt(vida_m)} de vida. Os do guia nesta etapa somam {_fmt(vida_g)}.",
                            "como_conseguir": [
                                "Em toda peça nova, exija '+# to maximum Life' no trade (as buscas da lista já fazem isso).",
                                "Peças com socket aceitam runas de vida: confira as opções no Currency Exchange.",
                            ]})
    unicos_faltando = [it["opcoes"][0]["unico"] for it in itens if it["opcoes"] and it["opcoes"][0]["unico"]]
    if unicos_faltando:
        prioridades.append({"titulo": "Itens-chave faltando", "detalhe": "O guia usa nesta etapa: " + ", ".join(unicos_faltando) + ".",
                            "como_conseguir": ["Veja o card de cada um na lista de itens: tem o link do trade e o passo a passo."]})
    if gems:
        prioridades.append({"titulo": "Gems diferentes do guia", "detalhe": f"{len(gems)} ajustes de skill e suporte (veja a lista de gems).",
                            "como_conseguir": ["Cada ajuste na lista de gems tem o passo a passo."]})

    idx = guia.variantes.index(alvo)
    if idx + 1 < len(guia.variantes):
        prox = guia.variantes[idx + 1]
        novos = sorted({Item(sl, t).nome for sl, t in prox.itens.items() if Item(sl, t).unico}
                       - {Item(sl, t).nome for sl, t in alvo.itens.items() if Item(sl, t).unico})
        proxima = f"Depois desta, a etapa do guia é {prox.titulo}." + (f" Itens novos: {', '.join(novos)}." if novos else "")
    else:
        proxima = "Você está na última etapa do guia: agora é melhorar os valores dos itens."

    partes = [f"Comparei seu personagem (nível {meu.nivel}) com a etapa {alvo.titulo} do guia."]
    if faltando:
        partes.append(f"O maior problema é resistência: faltam {_fmt(sum(faltando.values()))}% no total.")
    if itens:
        partes.append(f"Separei {len(itens)} peças para trocar, da mais urgente para a menos urgente.")
    if gems:
        partes.append(f"Há {len(gems)} ajustes de gems.")
    if not (faltando or itens or gems):
        partes.append("Você já está bem perto do guia nesta etapa.")

    for it in itens:
        it.pop("pontos", None)
    return {
        "resumo": " ".join(partes),
        "variante_alvo": alvo.titulo,
        "proxima_etapa": proxima,
        "prioridades": prioridades,
        "gems": gems,
        "itens": itens,
        "passivas": [],
        "outras_dicas": [],
    }
