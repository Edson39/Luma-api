# API da Luma 📚

API da nossa IA treinada do zero com livros de domínio público, pra outras
pessoas usarem nos sites e apps delas. Sem dependências: só Python 3.

**Endereço público:** https://luma-api-beiv.onrender.com
**Modelo:** `luma` (alias `luma-1.0`) — IA própria, **não é OpenAI nem Gemini**.
Treinada com 3.368 livros/textos de domínio público (971 pt + 871 es +
1.526 en; fontes: Project Gutenberg, Wikisource PT e Internet Archive),
3.271 artigos da Wikipédia PT, 211 milhões de palavras e 9.728 respostas
ensinadas por equipes de agentes (incluindo linguagens de programação:
Python, JavaScript, Java, C, C++, C#, PHP, Go, Rust, Kotlin, Swift,
HTML/CSS e SQL). Também faz contas, porcentagem, juros simples, conversão
de unidades, data/hora, gera senha, sorteia número, traduz frases comuns
pt→en/es, corrige ortografia comum, resume trechos e inventa
história/poema. Ela admite quando não sabe, não sabe notícias de hoje,
não tem cotação ao vivo e não cria linguagem de programação.

## Começo rápido (3 passos)

1. **Gere sua chave grátis** (aparece uma vez só, guarde):
```bash
curl -X POST https://luma-api-beiv.onrender.com/v1/chaves \
  -H "Content-Type: application/json" -d '{"nome":"meu site"}'
```
2. **Pergunte** (formato simples):
```bash
curl -X POST https://luma-api-beiv.onrender.com/v1/chat \
  -H "X-API-Key: luma_SUA_CHAVE" -H "Content-Type: application/json" \
  -d '{"mensagem":"quem é a Capitu?"}'
```
3. Ou use o **formato OpenAI** (funciona em clientes/HTMLs feitos pra OpenAI,
   só trocar a URL base e o modelo):
```bash
curl -X POST https://luma-api-beiv.onrender.com/v1/chat/completions \
  -H "Authorization: Bearer luma_SUA_CHAVE" -H "Content-Type: application/json" \
  -d '{"model":"luma","messages":[{"role":"user","content":"oi"}]}'
```

## Endpoints
| Método | Rota | Quem | O que faz |
|---|---|---|---|
| GET | `/`, `/health`, `/v1/status` | qualquer um | status, modelo, livros lidos |
| GET | `/v1/models` | qualquer um | lista o modelo `luma` (formato OpenAI) |
| GET | `/v1/models/luma` | qualquer um | detalhes do modelo |
| POST | `/v1/chat` | chave | `{"mensagem":"oi"}` → `{"resposta":..., "intencao":..., "confianca":..., "fonte":...}` |
| POST | `/v1/chat/completions` | chave | formato OpenAI: `{"model":"luma","messages":[...]}` → `choices[0].message.content` (aceita `"stream": true`) |
| POST | `/v1/completions` | chave | formato OpenAI antigo: `{"model":"luma","prompt":"oi"}` |
| GET | `/v1/uso` | chave | plano, limites e requisições da chave |
| POST | `/v1/chaves` | qualquer um | cria chave **grátis** `luma_...` (uma vez só; máx. 10/dia por IP) |
| GET | `/v1/chaves` | dono | lista chaves (prefixo, plano, revogada) |
| DELETE | `/v1/chaves/<id>` | dono | revoga a chave |

Autenticação: header `X-API-Key: luma_...` **ou** `Authorization: Bearer luma_...`.
No banco fica só o **hash SHA-256** da chave, nunca a chave em claro.
⚠️ Chave criada no painel/Space da Luma API **não** vale neste servidor
(bancos separados) — gere a chave aqui, neste endereço.

## Entrada flexível (sem erro de formato)
O chat aceita vários jeitos de mandar a pergunta:
`{"mensagem": "..."}`, `{"message": "..."}`, `{"prompt": "..."}` ou
`{"messages": [{"role": "user", "content": "..."}]}`.
Histórico: campo `historico` (ou `messages`) com turnos
`{"role": "user"|"assistant", "content": "..."}` — também aceita
`papel`/`conteudo`. Pergunta curta que depende do contexto ("e ela?")
usa a última pergunta do usuário; a resposta traz `"contexto_usado": true/false`.

## Erros padronizados
Toda falha responde JSON no mesmo formato, com a dica de como consertar:
```json
{"erro": {"codigo": "chave_invalida",
          "mensagem": "Chave inválida ou ausente.",
          "dica": "Gere uma chave grátis com POST /v1/chaves e envie no header X-API-Key: luma_..."}}
```
Códigos: `400` validação (`mensagem_vazia`, `json_invalido`,
`modelo_desconhecido`), `401` chave, `403` só dono, `404` rota/modelo,
`405` método errado, `413` corpo maior que 256 KB, `429` limite
(com header `Retry-After`), `500` erro interno (sem vazar detalhes).

## Limites por plano
- **Grátis:** 10 requisições/minuto, 200/dia
- **Pro:** 60/minuto, 5.000/dia (vitrine — cobrança ainda não existe)

Toda resposta autenticada traz `X-RateLimit-Limit` e `X-RateLimit-Remaining`.

## CORS (chamar de um HTML no navegador)
Liberado pra qualquer origem: toda resposta (inclusive erros) traz
`Access-Control-Allow-Origin: *` e o preflight `OPTIONS` responde 204.
Um HTML em qualquer site chama a API com `fetch` direto do navegador.

## Exemplos

JavaScript (navegador, com histórico):
```html
<script>
const historico = [];
async function perguntar(texto) {
  const r = await fetch("https://luma-api-beiv.onrender.com/v1/chat/completions", {
    method: "POST",
    headers: {"Content-Type": "application/json",
              "Authorization": "Bearer luma_SUA_CHAVE"},
    body: JSON.stringify({model: "luma",
      messages: [...historico, {role: "user", content: texto}]})
  });
  const d = await r.json();
  const resposta = d.choices[0].message.content;
  historico.push({role: "user", content: texto},
                 {role: "assistant", content: resposta});
  return resposta;
}
</script>
```

Python:
```python
import requests
r = requests.post("https://luma-api-beiv.onrender.com/v1/chat/completions",
    headers={"Authorization": "Bearer luma_SUA_CHAVE"},
    json={"model": "luma", "messages": [{"role": "user", "content": "oi"}]})
print(r.json()["choices"][0]["message"]["content"])
```

## ⚠️ Chave em HTML público fica visível
Se a chave `luma_...` estiver escrita num HTML/JS que outras pessoas abrem,
**qualquer um consegue ver e copiar a chave** e gastar a cota dela. Pra uso
próprio/teste, tudo bem. Pra publicar pra outras pessoas, o certo é um
**backend/proxy seu** guardando a chave no servidor: o HTML chama o seu
backend, e o backend chama esta API com a chave escondida. Nunca coloque a
`LUMA_ADMIN_KEY` em HTML — ela é só do dono.

## Rodar local (teste)
```bash
cd ~/workspace/luma-api
LUMA_ADMIN_KEY=um-segredo-seu python3 servidor.py 8791
python3 testar_api.py          # suíte de testes local
python3 testar_api.py https://luma-api-beiv.onrender.com   # testes ao vivo
```

## Limites honestos
- A Luma é uma IA pequena: rede de intenções + respostas ensinadas + busca
  em trechos dos livros que leu. Não é ChatGPT/Gemini e admite quando não sabe.
- Hospedagem grátis no Render: pode demorar ~1 min pra acordar se dormir
  (um robozinho pinga a cada 2 min pra manter acordada) e o banco de chaves
  pode apagar em reinícios — se a chave parar, gere outra grátis.
- Planos são vitrine: não há pagamento ligado.
