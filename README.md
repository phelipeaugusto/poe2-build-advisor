# PoE 2 Build Advisor

Compara seu personagem com uma build guia e gera um relatório em HTML com:

- resumo do que falta e em que etapa do guia você está;
- prioridades do que melhorar, em ordem;
- para cada item a trocar, **3 opções**: Perfeito, Intermediário e Barato. Cada uma tem um botão que abre o trade oficial da GGG em português, já filtrado (online, mais barato primeiro);
- ajustes de gems e suportes, passivas e outras dicas;
- passo a passo de como conseguir cada coisa.

A análise pode ser automática (regras, sem IA e sem custo) ou feita pelo Claude (API da Anthropic), se você tiver credencial.

## Instalação (uma vez)

```powershell
pip install -r requirements.txt
```

Opcional, só para a análise com IA. Credencial da Anthropic, uma das duas:

```powershell
ant auth login
```

ou defina a variável de ambiente `ANTHROPIC_API_KEY` com uma chave do console da Anthropic.

## Uso (interface no navegador)

Dê dois cliques em `rodar.bat` (ou rode `python app.py`). O navegador abre em `http://127.0.0.1:8765`.

1. Clique em **Analisar minha build**.
2. Na janela que abre, cole a build guia e a sua (veja abaixo onde copiar cada uma).
3. Escolha a etapa do guia ou deixe no automático, e clique em **Analisar**.

O resultado mostra o resumo, o que melhorar primeiro, cada item com o **por quê**, as 3 opções de compra com link do trade, a comparação do seu item com o do guia e o **passo a passo de como conseguir** cada coisa.

Quem analisa:

- **Automático (sem IA):** sempre disponível e instantâneo. Compara peça a peça e gem a gem com a etapa do guia.
- **Claude (IA):** aparece como opção quando existe credencial da Anthropic (`ant auth login` ou `ANTHROPIC_API_KEY`). A análise é mais completa e usa o texto do guia, se você colar.

## Uso (linha de comando)

Rode `python advisor.py`. O programa pede três coisas, lendo da área de transferência:

1. **Build guia:** na página do guia no Mobalytics, clique em *Path of Building Code > Copy Code*. Isso copia um link `pobb.in`.
2. **Seu personagem:** no poe.ninja, copie o *Import Code for Path of Building*.
3. **Opcional, mas melhora muito:** na página do guia, Ctrl+A e Ctrl+C. O texto do autor explica a progressão.

O relatório abre no navegador e fica salvo na pasta `relatorios`.

### Com argumentos

```powershell
python advisor.py --guia https://pobb.in/XXXX --meu meu.txt --guia-texto guia.txt
```

| Opção | Para que serve |
|---|---|
| `--guia` | Link pobb.in, código PoB ou arquivo .txt com um deles |
| `--meu` | Código PoB do poe.ninja, link pobb.in ou arquivo .txt |
| `--guia-texto` | Arquivo .txt com o texto da página do guia |
| `--variante` | Força uma etapa do guia, ex. `--variante Reverie`. Sem ela, a IA escolhe pelo seu nível |
| `--liga` | Liga do trade. Padrão: a liga atual |
| `--site www` | Trade em inglês. Padrão: `br` |
| `--modelo` | Modelo do Claude. Padrão: `claude-opus-5-5` |
| `--so-prompt` | Não chama a IA, só salva o texto que seria enviado |
| `--de-json` | Refaz o relatório a partir de uma análise `.json` salva, sem gastar API |

### Sem chave de API (análise feita pelo Claude Code)

1. Rode com `--so-prompt`. O programa salva um `_prompt.txt` com o guia e o seu personagem, sem enviar nada.
2. Peça ao Claude Code para ler esse arquivo e escrever a análise em `.json`, no formato do `SCHEMA` em `ia.py`.
3. Gere o relatório com `--de-json`:

```powershell
python advisor.py --guia https://pobb.in/XXXX --meu meu.txt --de-json relatorios/analise.json
```

## Custo

A análise automática não custa nada. Com IA, cada análise manda uns 5 a 15 mil tokens (mais se colar o texto do guia) e custa alguns centavos de dólar na API.

## Aviso

Projeto de fã, sem ligação com a Grinding Gear Games, o Mobalytics, o poe.ninja ou o pobb.in. Os links abrem o trade oficial em `pathofexile.com`; confira preço e item antes de comprar.
