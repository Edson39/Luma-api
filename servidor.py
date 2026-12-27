#!/usr/bin/env python3
"""API da Luma — servidor real, só biblioteca padrão do Python.
Uso: LUMA_ADMIN_KEY=segredo python3 servidor.py [porta]  (padrão 8791)"""
import hashlib, json, os, secrets, sqlite3, sys, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from luma_brain import Luma

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "luma_api.db")
ADMIN = os.environ.get("LUMA_ADMIN_KEY", "")
PLANOS = {"gratis": {"por_minuto": 10, "por_dia": 200}, "pro": {"por_minuto": 60, "por_dia": 5000}}
luma = Luma()

def db():
    c = sqlite3.connect(DB); c.row_factory = sqlite3.Row
    c.execute("""CREATE TABLE IF NOT EXISTS chaves(
      id INTEGER PRIMARY KEY, nome TEXT, prefixo TEXT, hash TEXT UNIQUE, plano TEXT,
      criada_em INTEGER, revogada INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS uso(
      id INTEGER PRIMARY KEY, chave_id INTEGER, ts INTEGER, endpoint TEXT, status INTEGER)""")
    c.execute("""CREATE TABLE IF NOT EXISTS criacoes_ip(
      id INTEGER PRIMARY KEY, ip TEXT, ts INTEGER)""")
    return c

def ip_cliente(handler):
    # Atrás do Render/Cloudflare o IP real vem no X-Forwarded-For.
    fwd = handler.headers.get("X-Forwarded-For", "")
    return (fwd.split(",")[0].strip() if fwd else handler.client_address[0])[:64]

def hash_chave(chave): return hashlib.sha256(chave.encode()).hexdigest()

def criar_chave(nome, plano="gratis"):
    chave = "luma_" + secrets.token_urlsafe(24)
    c = db(); cur = c.execute("INSERT INTO chaves(nome,prefixo,hash,plano,criada_em) VALUES(?,?,?,?,?)",
        (nome, chave[:12], hash_chave(chave), plano, int(time.time())))
    c.commit(); kid = cur.lastrowid; c.close()
    return {"id": kid, "nome": nome, "plano": plano, "chave": chave,
            "aviso": "Guarde agora: a chave só aparece uma vez. No banco fica só o hash."}

def autenticar(handler):
    chave = handler.headers.get("X-API-Key") or ""
    auth = handler.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "): chave = auth[7:].strip()
    if not chave: return None
    c = db(); row = c.execute("SELECT * FROM chaves WHERE hash=? AND revogada=0", (hash_chave(chave),)).fetchone()
    c.close(); return dict(row) if row else None

def limite_excedido(chave):
    plano = PLANOS.get(chave["plano"], PLANOS["gratis"]); agora = int(time.time())
    c = db()
    minuto = c.execute("SELECT COUNT(*) n FROM uso WHERE chave_id=? AND ts>?", (chave["id"], agora-60)).fetchone()["n"]
    dia = c.execute("SELECT COUNT(*) n FROM uso WHERE chave_id=? AND ts>?", (chave["id"], agora-86400)).fetchone()["n"]
    c.close()
    if minuto >= plano["por_minuto"]: return f"Limite de {plano['por_minuto']} requisições/minuto do plano {chave['plano']} atingido."
    if dia >= plano["por_dia"]: return f"Cota diária de {plano['por_dia']} requisições do plano {chave['plano']} atingida."
    return None

def registrar(chave_id, endpoint, status):
    c = db(); c.execute("INSERT INTO uso(chave_id,ts,endpoint,status) VALUES(?,?,?,?)",
                        (chave_id, int(time.time()), endpoint, status)); c.commit(); c.close()

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def enviar(self, codigo, obj):
        corpo = b"" if codigo == 204 else json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        # CORS liberado pra qualquer site chamar a API do navegador (HTML/JS).
        # Vai em TODAS as respostas, inclusive erros 400/401/403/404/429,
        # senão o navegador bloqueia e o JS nem consegue ler o erro.
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, X-API-Key, Authorization, X-Admin-Key")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS")
        self.send_header("Access-Control-Max-Age", "86400")
        self.send_header("Vary", "Origin")
        self.send_header("Content-Length", str(len(corpo))); self.end_headers()
        if corpo: self.wfile.write(corpo)
    def corpo_json(self):
        try: return json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        except Exception: return {}
    def do_OPTIONS(self): self.enviar(204, {})
    def do_GET(self):
        if self.path in ("/", "/v1/status"):
            return self.enviar(200, {"ok": True, "ia": "Luma", "livros_lidos": luma.stats.get("livros"),
                "meta_livros": luma.stats.get("meta_livros"), "palavras_lidas": luma.stats.get("palavras_lidas"),
                "artigos_internet": luma.stats.get("artigos_internet")})
        if self.path == "/v1/uso":
            chave = autenticar(self)
            if not chave: return self.enviar(401, {"erro": "Chave inválida ou ausente. Use o header X-API-Key."})
            c = db(); agora = int(time.time())
            total = c.execute("SELECT COUNT(*) n FROM uso WHERE chave_id=?", (chave["id"],)).fetchone()["n"]
            hoje = c.execute("SELECT COUNT(*) n FROM uso WHERE chave_id=? AND ts>?", (chave["id"], agora-86400)).fetchone()["n"]
            c.close()
            return self.enviar(200, {"nome": chave["nome"], "plano": chave["plano"],
                "limites": PLANOS[chave["plano"]], "requisicoes_total": total, "requisicoes_24h": hoje})
        if self.path == "/v1/chaves":
            if not ADMIN or self.headers.get("X-Admin-Key") != ADMIN:
                return self.enviar(403, {"erro": "Só o dono (X-Admin-Key) lista chaves."})
            c = db(); rows = [dict(r) for r in c.execute(
                "SELECT id,nome,prefixo,plano,criada_em,revogada FROM chaves ORDER BY id DESC")]
            c.close(); return self.enviar(200, {"chaves": rows})
        return self.enviar(404, {"erro": "Endpoint não existe. Veja o README."})
    def do_POST(self):
        if self.path == "/v1/chat":
            chave = autenticar(self)
            if not chave: return self.enviar(401, {"erro": "Chave inválida ou ausente. Use o header X-API-Key: luma_..."})
            erro = limite_excedido(chave)
            if erro:
                registrar(chave["id"], "/v1/chat", 429)
                return self.enviar(429, {"erro": erro})
            dados = self.corpo_json(); msg = str(dados.get("mensagem", "")).strip()
            # Histórico opcional da conversa:
            # {"mensagem": "...", "historico": [{"role": "user", "content": "..."},
            #                                   {"role": "assistant", "content": "..."}]}
            # Aceita também "messages" (estilo OpenAI) e "papel"/"conteudo".
            hist = dados.get("historico") or dados.get("messages") or []
            turnos = []
            if isinstance(hist, list):
                for item in hist[-20:]:
                    if not isinstance(item, dict): continue
                    papel = str(item.get("role") or item.get("papel") or "").lower()
                    texto = str(item.get("content") or item.get("conteudo") or "").strip()[:1000]
                    if papel in ("user", "usuario", "assistant", "assistente") and texto:
                        turnos.append((papel, texto))
            if not msg and turnos:
                ultimas = [t for p, t in turnos if p in ("user", "usuario")]
                if ultimas: msg = ultimas[-1]
            if not msg: return self.enviar(400, {"erro": 'Envie {"mensagem": "sua pergunta"}'})
            # Pergunta curta que depende do contexto ("e ele?", "por quê?",
            # "continua") é respondida junto da última pergunta do usuário.
            palavras = msg.lower().replace("?", " ").split()
            referencias = {"ele", "ela", "isso", "aquilo", "disso", "dele", "dela",
                           "esse", "essa", "continua", "porque", "porquê"}
            contexto_usado = False
            pergunta = msg
            anteriores = [t for p, t in turnos if p in ("user", "usuario") and t != msg]
            if anteriores and (len(palavras) <= 4 or referencias.intersection(palavras)):
                pergunta = anteriores[-1] + " " + msg
                contexto_usado = True
            r = luma.responder(pergunta[:2000]); registrar(chave["id"], "/v1/chat", 200)
            r["contexto_usado"] = contexto_usado
            return self.enviar(200, r)
        if self.path == "/v1/chaves":
            dados = self.corpo_json()
            eh_dono = bool(ADMIN) and self.headers.get("X-Admin-Key") == ADMIN
            if eh_dono:
                plano = dados.get("plano", "gratis")
                if plano not in PLANOS: return self.enviar(400, {"erro": "plano deve ser gratis ou pro"})
                return self.enviar(201, criar_chave(str(dados.get("nome", "sem nome"))[:60], plano))
            # Criação pública de chave GRÁTIS (pra quem vai usar a API gerar a
            # própria chave sem depender do painel). Anti-abuso: máx. 3
            # chaves por IP a cada 24h. Plano é sempre gratis aqui.
            ip = ip_cliente(self); agora = int(time.time())
            c = db()
            recentes = c.execute("SELECT COUNT(*) n FROM criacoes_ip WHERE ip=? AND ts>?",
                                 (ip, agora - 86400)).fetchone()["n"]
            if recentes >= 3:
                c.close()
                return self.enviar(429, {"erro": "Limite de 3 chaves grátis por dia neste IP atingido. "
                                                 "Use uma chave que você já criou ou tente amanhã."})
            c.execute("INSERT INTO criacoes_ip(ip,ts) VALUES(?,?)", (ip, agora)); c.commit(); c.close()
            return self.enviar(201, criar_chave(str(dados.get("nome", "sem nome"))[:60], "gratis"))
        return self.enviar(404, {"erro": "Endpoint não existe. Veja o README."})
    def do_DELETE(self):
        if self.path.startswith("/v1/chaves/"):
            if not ADMIN or self.headers.get("X-Admin-Key") != ADMIN:
                return self.enviar(403, {"erro": "Só o dono (X-Admin-Key) revoga chaves."})
            kid = self.path.rsplit("/", 1)[-1]
            c = db(); c.execute("UPDATE chaves SET revogada=1 WHERE id=?", (kid,)); c.commit(); c.close()
            return self.enviar(200, {"ok": True, "revogada": kid})
        return self.enviar(404, {"erro": "Endpoint não existe."})

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "criar-chave":
        print(json.dumps(criar_chave(sys.argv[2] if len(sys.argv) > 2 else "teste",
              sys.argv[3] if len(sys.argv) > 3 else "gratis"), ensure_ascii=False, indent=1)); sys.exit()
    porta = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", "8791"))
    print(f"API da Luma em http://localhost:{porta}  (admin {'ligado' if ADMIN else 'DESLIGADO: defina LUMA_ADMIN_KEY'})")
    ThreadingHTTPServer(("0.0.0.0", porta), H).serve_forever()
