"""Análise da build com o Claude (API da Anthropic).

Credenciais: `ant auth login` (login pelo navegador) ou a variável de
ambiente ANTHROPIC_API_KEY. O cliente encontra as duas sozinho.
"""

from __future__ import annotations

import json

import anthropic

import pob
from trade import CATEGORIAS, STATS_SUGERIDOS

MODELO_PADRAO = "claude-opus-5-5"

SCHEMA = {
    "type": "object",
    "properties": {
        "resumo": {"type": "string"},
        "variante_alvo": {"type": "string"},
        "proxima_etapa": {"type": "string"},
        "prioridades": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"titulo": {"type": "string"}, "detalhe": {"type": "string"}, "como_conseguir": {"type": "array", "items": {"type": "string"}}},
                "required": ["titulo", "detalhe", "como_conseguir"],
                "additionalProperties": False,
            },
        },
        "gems": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"skill": {"type": "string"}, "acao": {"type": "string"}, "como_conseguir": {"type": "array", "items": {"type": "string"}}},
                "required": ["skill", "acao", "como_conseguir"],
                "additionalProperties": False,
            },
        },
        "itens": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "slot": {"type": "string"},
                    "prioridade": {"type": "integer"},
                    "motivo": {"type": "string"},
                    "categoria": {"type": "string", "enum": CATEGORIAS},
                    "nivel_max": {"type": "integer"},
                    "como_conseguir": {"type": "array", "items": {"type": "string"}},
                    "opcoes": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "tier": {"type": "string", "enum": ["perfeito", "intermediario", "barato"]},
                                "descricao": {"type": "string"},
                                "unico": {"type": "string"},
                                "mods": {
                                    "type": "array",
                                    "items": {
                                        "type": "object",
                                        "properties": {"texto": {"type": "string"}, "minimo": {"type": "number"}},
                                        "required": ["texto", "minimo"],
                                        "additionalProperties": False,
                                    },
                                },
                            },
                            "required": ["tier", "descricao", "unico", "mods"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["slot", "prioridade", "motivo", "categoria", "nivel_max", "como_conseguir", "opcoes"],
                "additionalProperties": False,
            },
        },
        "passivas": {"type": "array", "items": {"type": "string"}},
        "outras_dicas": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["resumo", "variante_alvo", "proxima_etapa", "prioridades", "gems", "itens", "passivas", "outras_dicas"],
    "additionalProperties": False,
}

SISTEMA = """Você é um especialista em Path of Exile 2 que orienta jogadores brasileiros.
Você recebe a build GUIA (export do Path of Building, com variantes por etapa) e o PERSONAGEM atual do jogador.
Compare os dois e diga, em português do Brasil, o que o jogador precisa melhorar para a build funcionar.

Regras:
- Escolha a variante do guia que corresponde ao momento do personagem (nível, itens que já tem). Se o jogador forçou uma variante, use essa.
- Os stats calculados do guia (vida, resistências etc.) são só da variante ativa no export; use como referência, não como meta exata para outra etapa.
- Priorize o que mais impede a build de funcionar: resistências fora do cap (75%), sustain, itens-chave (únicos) que faltam, gems e suportes errados ou faltando, Spirit.
- Nomes de itens, gems, mods e passivas ficam em inglês, como no jogo e no PoB.
- Seja direto: frases curtas, sem enrolação.
- "motivo" de cada item: compare o item atual com o do guia em números (vida, resistências etc.) e diga o que o jogador ganha e o que perde.
- "como_conseguir" (em prioridades, gems e itens): passo a passo numerado no jogo, de 2 a 5 passos curtos e concretos.
  Ex.: que orb ou currency usar e onde, que Uncut Gem cortar, que runa colocar, qual recompensa de quest pegar, como comprar pelo link do trade.
  Não invente mecânica: se não tiver certeza de um detalhe, descreva o passo de forma geral.

Campo "itens" (cada opção vira um link de busca no trade):
- Um registro por peça que vale trocar, em ordem de prioridade (1 = mais urgente). Máximo 8.
- "categoria": a categoria do trade para o slot.
- "nivel_max": nível do personagem (para ele conseguir equipar o item); 0 se a meta for só um único de nível alto que ele vai usar mais tarde.
- "opcoes": exatamente 3 opções, nesta ordem:
  1. "perfeito": o item ideal da build (o do guia ou melhor): mods completos e valores altos. Pode ser caro.
  2. "intermediario": resolve o essencial com valores menores ou um mod a menos. Bem mais barato.
  3. "barato": o mínimo que já resolve o problema principal (ex.: só a resistência que falta + vida). Deve ser fácil de achar por quase nada.
  Se o perfeito for um único, as opções mais baratas podem ser o mesmo único com roll pior ou um raro que cubra a função.
- Em cada opção:
  - "descricao": uma frase dizendo o que essa opção entrega e o que abre mão.
  - "unico": nome exato do único (ex.: "Reverie") ou "" para raro.
  - "mods": 1 a 4 mods com valor mínimo. Use de preferência os textos desta lista, escritos exatamente assim (os "total" somam todas as fontes do item):
{stats}
    Fora da lista, escreva o mod como aparece no trade em inglês, com # no lugar do número. Em único, deixe vazio ou só com o mod que define um roll bom.
  - Não exija mods demais: busca com filtros demais não encontra nada.
"""


def montar_prompt(guia: pob.Build, meu: pob.Build, variante: str | None, texto_guia: str) -> str:
    partes = [
        "# BUILD GUIA",
        f"{guia.classe} / {guia.ascendencia}. Variantes: {', '.join(v.titulo for v in guia.variantes)}.",
        f"Stats calculados (variante ativa no export: {guia.variante_ativa}): {pob.resumo_stats(guia.stats)}",
    ]
    if variante:
        partes.append(f"O jogador pediu para comparar com a variante: {guia.variante(variante).titulo}")
        variantes = [guia.variante(variante)]
    else:
        variantes = guia.variantes
    partes += [pob.texto_variante(v) for v in variantes]
    if guia.notas:
        partes += ["## Notas do autor (do PoB)", guia.notas[:15000]]
    if texto_guia:
        partes += ["## Texto do guia (página do autor)", texto_guia[:40000]]

    atual = meu.variante(None)
    partes += [
        "",
        "# MEU PERSONAGEM",
        f"{meu.classe} / {meu.ascendencia}, nível {meu.nivel}.",
        f"Stats: {pob.resumo_stats(meu.stats)}",
        pob.texto_variante(atual),
        "",
        "Compare e responda no formato pedido.",
    ]
    return "\n".join(partes)


def analisar(prompt: str, modelo: str = MODELO_PADRAO) -> dict:
    client = anthropic.Anthropic()
    sistema = SISTEMA.replace("{stats}", "\n".join(f"  - {s}" for s in STATS_SUGERIDOS))
    try:
        with client.beta.messages.stream(
            model=modelo,
            max_tokens=32000,
            system=sistema,
            messages=[{"role": "user", "content": prompt}],
            output_config={
                "effort": "high",
                "format": {"type": "json_schema", "schema": SCHEMA},
            },
            # Se o modelo recusar por engano, a própria API refaz com um modelo de reserva.
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
        ) as stream:
            resposta = stream.get_final_message()
    except anthropic.AuthenticationError:
        raise SystemExit(
            "Sem credencial da Anthropic. Rode `ant auth login` ou defina ANTHROPIC_API_KEY."
        ) from None
    except anthropic.PermissionDeniedError as e:
        raise SystemExit(f"A chave não tem permissão para esse modelo: {e.message}") from None
    except anthropic.NotFoundError:
        raise SystemExit(f"Modelo '{modelo}' não encontrado.") from None
    except anthropic.RateLimitError:
        raise SystemExit("Limite de uso da API atingido. Tente de novo em alguns minutos.") from None
    except anthropic.APIStatusError as e:
        raise SystemExit(f"Erro da API ({e.status_code}): {e.message}") from None
    except anthropic.APIConnectionError:
        raise SystemExit("Sem conexão com a API da Anthropic.") from None

    if resposta.stop_reason == "refusal":
        raise SystemExit("O modelo recusou a análise. Tente de novo.")
    if resposta.stop_reason == "max_tokens":
        raise SystemExit("A resposta ficou grande demais e foi cortada. Tente com --variante para focar numa etapa.")
    texto = next(b.text for b in resposta.content if b.type == "text")
    return json.loads(texto)
