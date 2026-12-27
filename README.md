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
| POST | `/v1/chaves` | dono (`X-Admin-Key`) | cria chave `luma_...` (aparece uma vez só) |
| GET | `/v1/chaves` | dono | lista chaves (prefixo, plano, revogada) |
| DELETE | `/v1/chaves/<id>` | dono | revoga a chave |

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
