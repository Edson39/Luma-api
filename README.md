# API da Luma 📚

API da nossa IA treinada do zero com livros de domínio público, pra outras
pessoas usarem nos sites e apps delas. Sem dependências: só Python 3.

## Rodar aqui (teste)
```bash
cd ~/workspace/luma-api
LUMA_ADMIN_KEY=um-segredo-seu python3 servidor.py 8791
```
Criar uma chave sem servidor: `python3 servidor.py criar-chave "nome da pessoa" gratis`

## Endpoints
| Método | Rota | Quem | O que faz |
|---|---|---|---|
| GET | `/v1/status` | qualquer um | livros lidos, meta, palavras |
| POST | `/v1/chat` | chave | `{"mensagem":"oi"}` → `{"resposta":..., "intencao":..., "confianca":..., "fonte":...}` |
| GET | `/v1/uso` | chave | plano, limites e requisições da chave |
| POST | `/v1/chaves` | qualquer um | cria chave **grátis** `luma_...` (aparece uma vez só; máx. 3/dia por IP). Com `X-Admin-Key` do dono, pode escolher o plano |
| GET | `/v1/chaves` | dono | lista chaves (prefixo, plano, revogada) |
| DELETE | `/v1/chaves/<id>` | dono | revoga a chave |

## Pegar sua chave grátis
```bash
curl -X POST https://luma-api-beiv.onrender.com/v1/chaves \
  -H "Content-Type: application/json" -d '{"nome":"meu site"}'
```
Resposta: `{"id":..., "plano":"gratis", "chave":"luma_...", ...}` — a chave
aparece **uma vez só**, guarde na hora. Limite anti-abuso: 3 chaves por IP
a cada 24h. Atenção: chave criada no painel/Space da Luma API **não** vale
neste servidor (são bancos separados) — gere a chave aqui, neste endereço.

Autenticação: header `X-API-Key: luma_...` ou `Authorization: Bearer luma_...`.
No banco (`luma_api.db`, SQLite) fica só o **hash SHA-256** da chave, nunca a chave em claro.

## Limites por plano
- **Grátis:** 10 requisições/minuto, 200/dia
- **Pro:** 60/minuto, 5.000/dia (vitrine — cobrança ainda não existe)

Estourou: HTTP 429 com a explicação. Sem chave/errada: 401.

## Exemplo
```bash
curl -X POST https://SEU-DOMINIO/v1/chat \
  -H "X-API-Key: luma_sua_chave" -H "Content-Type: application/json" \
  -d '{"mensagem":"quem é a Capitu?"}'
```

## CORS (chamar de um HTML no navegador)
Liberado pra qualquer origem: toda resposta (inclusive erros 401/429) traz
`Access-Control-Allow-Origin: *`, `Access-Control-Allow-Headers: Content-Type,
X-API-Key, Authorization` e `Access-Control-Allow-Methods: GET, POST, DELETE,
OPTIONS`. O preflight `OPTIONS` responde 204. Ou seja: um HTML em qualquer
site consegue chamar a API com `fetch` direto do navegador.

## Histórico da conversa
O `POST /v1/chat` aceita um campo opcional `historico` com os turnos
anteriores (máx. 20 itens usados; aceita também `messages`, e
`papel`/`conteudo` no lugar de `role`/`content`):

```json
{
  "mensagem": "e ele?",
  "historico": [
    {"role": "user", "content": "quem é a Capitu?"},
    {"role": "assistant", "content": "Capitu é a personagem de Dom Casmurro..."}
  ]
}
```

Uso do contexto (simples e honesto): se a pergunta nova é curta ou tem
referência ("e ele?", "por quê?", "continua"), a Luma responde levando em
conta a última pergunta do usuário no histórico. A resposta traz
`"contexto_usado": true/false` dizendo se o histórico entrou na resposta.
Ela não é um modelo de linguagem grande: o histórico ajuda na referência,
não vira memória de conversa longa.

## Exemplo completo: HTML + JS com histórico
```html
<script>
const historico = [];
async function perguntar(texto) {
  const r = await fetch("https://luma-api-beiv.onrender.com/v1/chat", {
    method: "POST",
    headers: {"Content-Type": "application/json", "X-API-Key": "luma_SUA_CHAVE"},
    body: JSON.stringify({mensagem: texto, historico})
  });
  const d = await r.json();
  historico.push({role: "user", content: texto});
  historico.push({role: "assistant", content: d.resposta});
  return d.resposta;
}
</script>
```

## ⚠️ Chave em HTML público fica visível
Se a chave `luma_...` estiver escrita num HTML/JS que outras pessoas abrem,
**qualquer um consegue ver e copiar a chave** (basta abrir o código-fonte da
página) e gastar a cota dela. Pra uso próprio/teste, tudo bem. Pra publicar
pra outras pessoas, o certo é um **backend/proxy seu** guardando a chave no
servidor: o HTML chama o seu backend, e o backend chama esta API com a
chave escondida. Nunca coloque a `LUMA_ADMIN_KEY` em HTML — ela é só do dono.

## Publicar pra valer (pra qualquer pessoa na internet)
Este servidor roda no computador do Jarvis só pra teste — ele não fica no ar
pra estranhos. Pra valer, hospede os arquivos `servidor.py` + `luma_brain.py`
+ uma cópia do `cerebro.json` (aponte `LUMA_CEREBRO=/caminho/cerebro.json`) num
serviço como Render, Railway ou uma VPS, defina `LUMA_ADMIN_KEY` forte nas
variáveis de ambiente e ligue um domínio. Aí as chaves funcionam de verdade
pra qualquer pessoa, 24h.

## Limites honestos
- A Luma é uma IA pequena: rede de intenções + busca em trechos dos livros que
  leu. Não é ChatGPT/Gemini e admite quando não sabe.
- Sem HTTPS próprio aqui — quem hospedar precisa pôr HTTPS na frente
  (Render/Railway já fazem isso).
- Planos são vitrine: não há pagamento ligado. Pra cobrar, falta ligar um
  meio de pagamento (ex.: Pix) e só então liberar plano Pro.
