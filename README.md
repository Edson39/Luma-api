# API da Luma 5.0 📚

API da nossa IA treinada do zero com livros de domínio público, pra outras
pessoas usarem nos sites e apps delas. Sem dependências: só Python 3.

**Endereço público:** https://luma-api-beiv.onrender.com
**Modelo principal:** `luma-5.0` (aliases aceitos: `luma` e `luma-1.0` —
quem já usava continua funcionando sem mudar nada) · **API v2.0.0**.
IA própria, **não é OpenAI nem Gemini**.
Treinada com livros/textos de domínio público (fontes: Project Gutenberg,
Wikisource PT e Internet Archive), artigos da Wikipédia PT, centenas de
milhões de palavras e respostas ensinadas por equipes de agentes — os
números exatos e atuais estão em `GET /v1/status` (o cérebro continua
crescendo; na última medição: 3.973 livros/textos, 3.771 artigos,
254 milhões de palavras e 13.544 respostas ensinadas) (incluindo linguagens de programação:
Python, JavaScript, Java, C, C++, C#, PHP, Go, Rust, Kotlin, Swift,
HTML/CSS e SQL). Também faz contas, porcentagem, juros simples, conversão
de unidades, data/hora, gera senha, sorteia número, traduz frases comuns
pt→en/es, corrige ortografia comum, resume trechos e inventa
história/poema e **cria imagens** (ver abaixo). Ela admite quando não sabe, não sabe notícias de hoje,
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
  -d '{"model":"luma-5.0","messages":[{"role":"user","content":"oi"}]}'
```

## Endpoints
| Método | Rota | Quem | O que faz |
|---|---|---|---|
| GET | `/`, `/health`, `/v1/status` | qualquer um | status, modelo, livros lidos |
| GET | `/v1/models` | qualquer um | lista `luma-5.0` + aliases `luma`/`luma-1.0` (formato OpenAI) |
| GET | `/v1/models/luma-5.0` | qualquer um | detalhes do modelo (aliases também) |
| POST | `/v1/chat` | chave | `{"mensagem":"oi"}` → `{"resposta":..., "intencao":..., "confianca":..., "fonte":...}` |
| POST | `/v1/chat/completions` | chave | formato OpenAI: `{"model":"luma-5.0","messages":[...]}` → `choices[0].message.content` (aceita `"stream": true`) |
| POST | `/v1/completions` | chave | formato OpenAI antigo: `{"model":"luma-5.0","prompt":"oi"}` |
| POST | `/v1/imagens` | chave | `{"prompt":"pôr do sol na praia"}` → imagem em `data[0].b64_json` (jpeg da IA gratuita ou svg procedural) |
| POST | `/v1/videos` | chave | `{"prompt":"uma moto vermelha no sertão"}` → vídeo MP4 em `data[0].b64_json` (animação da Luma; ver abaixo) |
| GET | `/v1/uso` | chave | plano, limites e requisições da chave |
| POST | `/v1/chaves` | qualquer um | cria chave **grátis** `luma_...` (uma vez só; máx. 10/dia por IP) |
| GET | `/v1/chaves` | dono | lista chaves (prefixo, plano, revogada) |
| DELETE | `/v1/chaves/<id>` | dono | revoga a chave |

Autenticação: header `X-API-Key: luma_...` **ou** `Authorization: Bearer luma_...`.
No banco fica só o **hash SHA-256** da chave, nunca a chave em claro.
⚠️ Chave criada no painel/Space da Luma API **não** vale neste servidor
(bancos separados) — gere a chave aqui, neste endereço.

## Criar imagens 🎨
```bash
curl -X POST https://luma-api-beiv.onrender.com/v1/imagens \
  -H "X-API-Key: luma_SUA_CHAVE" -H "Content-Type: application/json" \
  -d '{"prompt":"desenha uma moto vermelha no sertão"}'
```
Resposta: `{"fonte": ..., "prompt_en": ..., "data": [{"b64_json": "...", "formato": "jpeg"}]}`
— monte a imagem com `data:image/jpeg;base64,<b64_json>` (ou `image/svg+xml` se
`formato` for `svg`; nesse caso o campo `svg` traz o vetor pronto).
O pedido em português é traduzido automaticamente pra prompt em inglês.
**Fonte honesta:** a imagem bonita vem de um modelo de IA **externo e gratuito**
(Pollinations.ai, modelo Sana) ligado à Luma — não é modelo próprio dela nem o
DALL-E do ChatGPT, e traz a marca do serviço no canto. O plano grátis permite
**1 imagem a cada 45 segundos**; se estiver no limite ou fora do ar, a Luma
responde com o **desenho procedural dela mesma** (SVG em camadas: praia, sertão,
cidade, moto, carro, casa, gato, pizza, cartaz com texto legível etc.).
Opções: `{"seed": 42}` pra repetir a mesma imagem, `{"esperar": true}` pra
esperar a vez da IA gratuita em vez de cair no desenho, `{"procedural": true}`
pra forçar o desenho dela. Pedir imagem no `/v1/chat` ("desenha um gato")
também funciona: a resposta traz o campo `imagem`. Texto dentro da imagem da
IA pode sair borrado/errado (limite conhecido); no cartaz procedural o nome
sai certinho.

## Criar vídeos 🎬
```bash
curl -X POST https://luma-api-beiv.onrender.com/v1/videos \
  -H "X-API-Key: luma_SUA_CHAVE" -H "Content-Type: application/json" \
  -d '{"prompt":"cria um vídeo de uma moto vermelha no sertão"}'
```
Resposta: `{"fonte": ..., "aviso": ..., "data": [{"b64_json": "...", "formato": "mp4",
"duracao_seg": 5}]}` — monte com `data:video/mp4;base64,<b64_json>`.
Opções: `{"duracao": 3..8}`, `{"seed": 42}`, `{"esperar": true}` (espera a vez
da IA de imagem), `{"desenho": true}` (força o desenho animado dela).
Pedir vídeo no `/v1/chat` ("cria um vídeo de um barco na praia") também
funciona: a resposta traz o campo `video`.
**Fonte honesta:** o vídeo é **animação feita pela própria Luma** — ela gera a
imagem (IA gratuita de imagem ou desenho procedural dela, com elementos se
mexendo: sol, nuvens, mar, moto atravessando a tela) e anima com **parallax
3D de profundidade real**: um modelo de estimativa de profundidade
(Depth Anything V2 Small, Apache-2.0) separa o assunto do fundo e cada
plano anda no seu ritmo, como uma câmera de verdade se mexendo na cena
(sem o modelo disponível, cai pra heurística própria de profundidade).
Poeira em profundidade, legenda e assinatura, MP4 a 24fps. Um vídeo por
vez no servidor (memória do plano grátis): pedidos simultâneos esperam
na fila. Não é
vídeo de IA tipo Sora/ChatGPT: a IA de vídeo externa (Pollinations) hoje
**exige chave** (sem chave responde 401). Se o dono criar uma chave gratuita
em enter.pollinations.ai e colocar na variável `POLLINATIONS_API_KEY` do
servidor, a Luma passa a tentar gerar o vídeo lá primeiro (modelo wan-fast),
com crédito à fonte na resposta, e cai pra animação dela se falhar.

## Entrada flexível (sem erro de formato)
O chat aceita vários jeitos de mandar a pergunta:
`{"mensagem": "..."}`, `{"message": "..."}`, `{"prompt": "..."}` ou
`{"messages": [{"role": "user", "content": "..."}]}`.
Histórico **longo**: campo `historico` (ou `messages`) com até **100 turnos**
`{"role": "user"|"assistant", "content": "..."}` (corpo até 1 MB) — também
aceita `papel`/`conteudo`. Pergunta curta que depende do contexto ("e ela?")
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
`405` método errado, `413` corpo maior que 1 MB, `429` limite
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
    body: JSON.stringify({model: "luma-5.0",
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
    json={"model": "luma-5.0", "messages": [{"role": "user", "content": "oi"}]})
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

## Texto pronto pra colar no ChatGPT (ou em outra IA)
Cole isto numa conversa pra outra IA entender e usar a API da Luma:

```text
Use a API da Luma 5.0, uma IA própria (não é OpenAI nem Gemini), treinada
do zero com livros de domínio público + ensinamentos de agentes.
Base: https://luma-api-beiv.onrender.com
1) Gere uma chave grátis: POST /v1/chaves com {"nome":"meu app"}
   (a chave luma_... aparece uma vez só; guarde).
2) Chat no formato OpenAI: POST /v1/chat/completions com header
   Authorization: Bearer luma_SUA_CHAVE e corpo
   {"model":"luma-5.0","messages":[{"role":"user","content":"oi"}]}
   (aliases "luma" e "luma-1.0" também funcionam; aceita histórico de
   até 100 turnos e "stream": true).
3) Imagem: POST /v1/imagens {"prompt":"..."} → data[0].b64_json
   (IA gratuita externa Pollinations/Sana, com desenho próprio de reserva).
4) Vídeo: POST /v1/videos {"prompt":"..."} → MP4 em data[0].b64_json
   (animação própria da Luma com parallax de profundidade real; não é
   vídeo de IA tipo Sora).
Erros vêm como {"erro":{"codigo","mensagem","dica"}}. Limite grátis:
10 req/min e 200/dia. CORS liberado. Status e números do cérebro:
GET /v1/status. Modelos: GET /v1/models.
```

## Limites honestos
- A Luma é uma IA pequena: rede de intenções + respostas ensinadas + busca
  em trechos dos livros que leu. Não é ChatGPT/Gemini e admite quando não sabe.
- Hospedagem grátis no Render: pode demorar ~1 min pra acordar se dormir
  (um robozinho pinga a cada 2 min pra manter acordada) e o banco de chaves
  pode apagar em reinícios — se a chave parar, gere outra grátis.
- Planos são vitrine: não há pagamento ligado.
