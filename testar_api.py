#!/usr/bin/env python3
"""Testes da API da Luma. Uso: python3 testar_api.py [base_url]
Sem argumento testa um servidor local temporário (sobe e derruba).
Com base_url (ex.: https://luma-api-beiv.onrender.com) testa ao vivo.
Não imprime nenhuma chave."""
import json, os, subprocess, sys, time, urllib.request, urllib.error

BASE = sys.argv[1].rstrip("/") if len(sys.argv) > 1 else None
proc = None
if not BASE:
    env = dict(os.environ, LUMA_ADMIN_KEY="admin-de-teste")
    proc = subprocess.Popen([sys.executable, "servidor.py", "8799"],
                            cwd=os.path.dirname(os.path.abspath(__file__)), env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    BASE = "http://localhost:8799"
    for _ in range(50):
        try:
            urllib.request.urlopen(BASE + "/health", timeout=2); break
        except Exception:
            time.sleep(0.3)

falhas = []
def req(metodo, rota, corpo=None, headers=None, bruto=None):
    dados = bruto if bruto is not None else (
        json.dumps(corpo).encode() if corpo is not None else None)
    r = urllib.request.Request(BASE + rota, data=dados, method=metodo,
                               headers={"Content-Type": "application/json",
                                        "Origin": "https://exemplo.com", **(headers or {})})
    try:
        with urllib.request.urlopen(r, timeout=90) as resp:
            texto = resp.read().decode()
            return resp.status, resp.headers, (json.loads(texto) if texto else {})
    except urllib.error.HTTPError as e:
        texto = e.read().decode()
        try: obj = json.loads(texto)
        except Exception: obj = {"_texto": texto}
        return e.code, e.headers, obj

def checa(nome, cond, detalhe=""):
    print(("OK  " if cond else "FALHA ") + nome + (f" — {detalhe}" if detalhe and not cond else ""))
    if not cond: falhas.append(nome)

# status / health / models
for rota in ("/", "/health", "/v1/status"):
    s, h, d = req("GET", rota)
    checa(f"GET {rota}", s == 200 and d.get("ok") and d.get("modelo") == "luma", str((s, d))[:200])
s, h, d = req("GET", "/v1/status")
print("   livros_lidos =", d.get("livros_lidos"))
s, h, d = req("GET", "/v1/models")
checa("GET /v1/models", s == 200 and d["data"][0]["id"] == "luma")
s, h, d = req("GET", "/v1/models/luma-1.0")
checa("GET /v1/models/luma-1.0", s == 200 and d["id"] == "luma")
s, h, d = req("GET", "/v1/models/gpt-4")
checa("modelo desconhecido 404 padronizado", s == 404 and "codigo" in d["erro"])

# CORS preflight
s, h, d = req("OPTIONS", "/v1/chat", headers={
    "Access-Control-Request-Method": "POST",
    "Access-Control-Request-Headers": "content-type, x-api-key"})
checa("CORS preflight", s == 204 and h.get("Access-Control-Allow-Origin") == "*")

# erros sem chave / rota / método / json
s, h, d = req("POST", "/v1/chat", {"mensagem": "oi"})
checa("sem chave 401 + CORS no erro", s == 401 and d["erro"]["codigo"] == "chave_invalida"
      and h.get("Access-Control-Allow-Origin") == "*")
s, h, d = req("GET", "/nao-existe")
checa("rota errada 404", s == 404 and d["erro"]["codigo"] == "rota_desconhecida")
s, h, d = req("GET", "/v1/chat")
checa("método errado 405", s == 405 and "POST" in (h.get("Allow") or ""))
s, h, d = req("PUT", "/v1/chat", {"mensagem": "oi"})
checa("PUT 405", s == 405)

# chave pública (pode bater no limite de 3/dia/IP ao vivo: aí usa admin local)
s, h, d = req("POST", "/v1/chaves", {"nome": "teste-automatico"})
if s == 201:
    chave = d["chave"]
    checa("criar chave pública", chave.startswith("luma_"))
elif not proc:
    print("AVISO: limite de chaves/dia neste IP; pulando testes com chave nova")
    chave = None
else:
    chave = None; checa("criar chave pública", False, str((s, d))[:200])

if chave:
    A = {"X-API-Key": chave}
    s, h, d = req("POST", "/v1/chat", {"mensagem": "quem é você?"}, A)
    checa("chat simples", s == 200 and bool(d.get("resposta")), str((s, d))[:200])
    checa("headers rate limit", h.get("X-RateLimit-Limit") is not None)
    s, h, d = req("POST", "/v1/chat", {"message": "quanto é 12 x 8?"}, A)
    checa("chat campo 'message' + conta", s == 200 and "96" in d["resposta"])
    s, h, d = req("POST", "/v1/chat",
                  {"mensagem": "e ela?", "historico": [
                      {"role": "user", "content": "quem é a Capitu?"},
                      {"role": "assistant", "content": "Personagem de Dom Casmurro."}]}, A)
    checa("chat com histórico", s == 200 and d.get("contexto_usado") is True)
    s, h, d = req("POST", "/v1/chat/completions",
                  {"model": "luma", "messages": [{"role": "user", "content": "oi"}]},
                  {"Authorization": f"Bearer {chave}"})
    checa("OpenAI chat/completions", s == 200 and d["model"] == "luma"
          and bool(d["choices"][0]["message"]["content"]), str((s, d))[:200])
    s, h, d = req("POST", "/v1/chat/completions",
                  {"model": "luma-1.0", "messages": [
                      {"role": "user", "content": "quem é a Capitu?"},
                      {"role": "assistant", "content": "Personagem de Dom Casmurro."},
                      {"role": "user", "content": "e ela?"}]}, A)
    checa("OpenAI com histórico", s == 200 and d["luma"]["contexto_usado"] is True)
    s, h, d = req("POST", "/v1/chat/completions",
                  {"model": "gpt-4", "messages": [{"role": "user", "content": "oi"}]}, A)
    checa("OpenAI modelo errado 400", s == 400 and d["erro"]["codigo"] == "modelo_desconhecido")
    s, h, d = req("POST", "/v1/chat", {}, A)
    checa("mensagem vazia 400", s == 400 and d["erro"]["codigo"] == "mensagem_vazia")
    s, h, d = req("POST", "/v1/chat", None, A, bruto=b"{quebrado")
    checa("JSON quebrado 400", s == 400 and d["erro"]["codigo"] == "json_invalido")
    s, h, d = req("POST", "/v1/chat", None, A, bruto=b"x" * (300 * 1024))
    checa("corpo gigante 413", s == 413)
    s, h, d = req("POST", "/v1/chat", {"mensagem": "oi"}, {"X-API-Key": "luma_errada"})
    checa("chave errada 401", s == 401)
    s, h, d = req("GET", "/v1/uso", headers=A)
    checa("GET /v1/uso", s == 200 and d["plano"] == "gratis")
    # stream
    r = urllib.request.Request(BASE + "/v1/chat/completions",
        data=json.dumps({"model": "luma", "stream": True,
                         "messages": [{"role": "user", "content": "oi"}]}).encode(),
        headers={"Content-Type": "application/json", **A}, method="POST")
    with urllib.request.urlopen(r, timeout=90) as resp:
        corpo = resp.read().decode()
    checa("OpenAI stream SSE", "[DONE]" in corpo and "chat.completion.chunk" in corpo)
    # imagens: chave própria (a principal já gastou o limite/minuto)
    _, _, dk = req("POST", "/v1/chaves", {"nome": "teste-imagens"})
    AK = {"X-API-Key": dk["chave"]}
    s, h, d = req("POST", "/v1/imagens",
                  {"prompt": "desenha uma moto vermelha no sertão",
                   "procedural": True, "seed": 5}, AK)
    checa("imagem procedural svg", s == 200 and d["data"][0]["formato"] == "svg"
          and "<svg" in d["data"][0]["svg"] and "procedural" in d["fonte"])
    s, h, d = req("POST", "/v1/imagens", {}, AK)
    checa("imagem prompt vazio 400", s == 400 and d["erro"]["codigo"] == "prompt_vazio")
    s, h, d = req("POST", "/v1/imagens", {"prompt": "praia"})
    checa("imagem sem chave 401", s == 401)
    # limite por minuto (10/min no grátis): estoura de propósito
    codigos = [req("POST", "/v1/chat", {"mensagem": "oi"}, A)[0] for _ in range(12)]
    checa("limite 429", 429 in codigos, str(codigos))

if proc:
    proc.terminate()
print("\nRESULTADO:", "TODOS PASSARAM" if not falhas else f"FALHARAM: {falhas}")
sys.exit(1 if falhas else 0)
