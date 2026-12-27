#!/usr/bin/env python3
"""API da Luma — servidor real, só biblioteca padrão do Python.

Modelo principal: "luma-5.0" (aliases aceitos: "luma", "luma-1.0",
"luma-1", "luma-latest" — todos apontam pro mesmo cérebro). IA própria
treinada do zero com livros de domínio público + ensinamentos das
equipes de agentes. Não é OpenAI nem Gemini. Imagem/vídeo vêm de
serviços gratuitos externos e/ou animação própria (ver /v1/models).
Compatível com o formato OpenAI em /v1/chat/completions.

Uso: LUMA_ADMIN_KEY=segredo python3 servidor.py [porta]  (padrão 8791)
"""
import hashlib, json, os, secrets, sqlite3, sys, time, traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, unquote
from luma_brain import Luma
from imagens import criar_imagem, eh_pedido_imagem
from videos import criar_video, eh_pedido_video

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "luma_api.db")
ADMIN = os.environ.get("LUMA_ADMIN_KEY", "")
API_VERSAO = "2.0.0"  # Luma 5.0: modelo principal novo, aliases antigos mantidos
MODELO = "luma-5.0"
MODELO_ALIASES = ["luma", "luma-1.0"]
MODELOS_ACEITOS = {MODELO, *MODELO_ALIASES, "luma-1", "luma-latest"}
PLANOS = {"gratis": {"por_minuto": 10, "por_dia": 200},
          "pro": {"por_minuto": 60, "por_dia": 5000}}
MAX_CORPO = 1024 * 1024         # 1 MB por requisição (histórico longo)
MAX_MENSAGEM = 8000             # caracteres da pergunta
MAX_HISTORICO = 100             # turnos usados do histórico
MAX_TURNO = 2000                # caracteres guardados por turno do histórico
INICIO = int(time.time())

# Cérebro carregado UMA vez na subida do servidor.
luma = Luma()


def modelo_info(modelo_id=MODELO):
    s = luma.stats
    return {
        "id": modelo_id,
        "object": "model",
        "created": INICIO,
        "owned_by": "luma",
        "aliases": [a for a in [MODELO, *MODELO_ALIASES] if a != modelo_id],
        "modelo_principal": MODELO,
        "descricao": ("Luma 5.0: IA própria treinada do zero com livros/textos "
                      "de domínio público (Project Gutenberg, Wikisource PT, "
                      "Internet Archive), artigos da Wikipédia PT e ensinamentos "
                      "de equipes de agentes. Não é OpenAI, Gemini nem outro "
                      "modelo de terceiros. Imagens vêm de IA gratuita externa "
                      "(Pollinations/Sana) com desenho procedural próprio de "
                      "reserva; vídeos são animação própria da Luma (parallax "
                      "com profundidade estimada) ou, com chave no servidor, "
                      "IA de vídeo externa gratuita."),
        "capacidades": ["chat em português", "histórico longo de conversa (até 100 turnos)",
                        "respostas sobre os livros lidos", "contas simples",
                        "criar imagens (POST /v1/imagens): IA gratuita externa "
                        "Pollinations/Sana ligada à Luma, com desenho procedural "
                        "próprio de reserva",
                        "criar vídeos (POST /v1/videos): animação própria da "
                        "Luma (parallax com profundidade real estimada por "
                        "Depth Anything V2 Small quando disponível, senão "
                        "heurística própria; MP4); com chave Pollinations "
                        "no servidor, vídeo de IA externa",
                        "formato compatível com OpenAI (/v1/chat/completions)"],
        "limites": ["não sabe notícias de hoje", "não navega na internet",
                    "admite quando não sabe", "respostas curtas, sem texto longo"],
        "treino": {"livros_lidos": s.get("livros"), "meta_livros": s.get("meta_livros"),
                   "livros_por_idioma": s.get("livros_por_idioma"),
                   "artigos_internet": s.get("artigos_internet"),
                   "palavras_lidas": s.get("palavras_lidas"),
                   "respostas_ensinadas": s.get("respostas_diretas"),
                   "intencoes": s.get("intencoes")},
    }


# ---------------------------------------------------------------- banco
def db():
    c = sqlite3.connect(DB, timeout=10)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("PRAGMA busy_timeout=5000")
    c.execute("""CREATE TABLE IF NOT EXISTS chaves(
      id INTEGER PRIMARY KEY, nome TEXT, prefixo TEXT, hash TEXT UNIQUE, plano TEXT,
      criada_em INTEGER, revogada INTEGER DEFAULT 0)""")
    c.execute("""CREATE TABLE IF NOT EXISTS uso(
      id INTEGER PRIMARY KEY, chave_id INTEGER, ts INTEGER, endpoint TEXT, status INTEGER)""")
    c.execute("""CREATE TABLE IF NOT EXISTS criacoes_ip(
      id INTEGER PRIMARY KEY, ip TEXT, ts INTEGER)""")
    return c


def ip_cliente(handler):
    fwd = handler.headers.get("X-Forwarded-For", "")
    return (fwd.split(",")[0].strip() if fwd else handler.client_address[0])[:64]


def hash_chave(chave):
    return hashlib.sha256(chave.encode()).hexdigest()


def criar_chave(nome, plano="gratis"):
    chave = "luma_" + secrets.token_urlsafe(24)
    c = db()
    cur = c.execute(
        "INSERT INTO chaves(nome,prefixo,hash,plano,criada_em) VALUES(?,?,?,?,?)",
        (nome, chave[:12], hash_chave(chave), plano, int(time.time())))
    c.commit(); kid = cur.lastrowid; c.close()
    return {"id": kid, "nome": nome, "plano": plano, "chave": chave,
            "modelo": MODELO,
            "aviso": "Guarde agora: a chave só aparece uma vez. No banco fica só o hash."}


def autenticar(handler):
    chave = (handler.headers.get("X-API-Key") or "").strip()
    auth = handler.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        chave = auth[7:].strip()
    if not chave:
        return None
    c = db()
    row = c.execute("SELECT * FROM chaves WHERE hash=? AND revogada=0",
                    (hash_chave(chave),)).fetchone()
    c.close()
    return dict(row) if row else None


def uso_atual(chave):
    agora = int(time.time())
    c = db()
    minuto = c.execute("SELECT COUNT(*) n FROM uso WHERE chave_id=? AND ts>?",
                       (chave["id"], agora - 60)).fetchone()["n"]
    dia = c.execute("SELECT COUNT(*) n FROM uso WHERE chave_id=? AND ts>?",
                    (chave["id"], agora - 86400)).fetchone()["n"]
    c.close()
    return minuto, dia


def registrar(chave_id, endpoint, status):
    try:
        c = db()
        c.execute("INSERT INTO uso(chave_id,ts,endpoint,status) VALUES(?,?,?,?)",
                  (chave_id, int(time.time()), endpoint, status))
        c.commit(); c.close()
    except Exception:
        pass  # registro de uso nunca derruba a resposta


# ---------------------------------------------------------------- entrada
def texto_de_conteudo(conteudo):
    """Aceita content como texto ou lista de partes estilo OpenAI."""
    if isinstance(conteudo, str):
        return conteudo
    if isinstance(conteudo, list):
        partes = []
        for p in conteudo:
            if isinstance(p, str):
                partes.append(p)
            elif isinstance(p, dict):
                partes.append(str(p.get("text") or p.get("texto") or ""))
        return " ".join(x for x in partes if x)
    return ""


def extrair_conversa(dados):
    """Aceita mensagem/message/prompt/messages/historico em vários formatos.
    Retorna (mensagem_atual, turnos_anteriores[(papel, texto)])."""
    if not isinstance(dados, dict):
        return "", []
    bruto = dados.get("historico") or dados.get("history") or dados.get("messages") or []
    turnos = []
    if isinstance(bruto, list):
        for item in bruto[-(MAX_HISTORICO + 1):]:
            if isinstance(item, str):
                turnos.append(("user", item.strip()[:MAX_TURNO])); continue
            if not isinstance(item, dict):
                continue
            papel = str(item.get("role") or item.get("papel") or "user").lower()
            papel = {"usuario": "user", "usuário": "user", "assistente": "assistant",
                     "system": "system", "sistema": "system"}.get(papel, papel)
            texto = texto_de_conteudo(
                item.get("content", item.get("conteudo", item.get("texto", "")))).strip()[:MAX_TURNO]
            if papel in ("user", "assistant", "system") and texto:
                turnos.append((papel, texto))
    msg = ""
    for campo in ("mensagem", "message", "prompt", "pergunta", "texto", "input"):
        v = dados.get(campo)
        if isinstance(v, str) and v.strip():
            msg = v.strip(); break
        if isinstance(v, list):  # prompt estilo OpenAI antigo
            msg = texto_de_conteudo(v).strip()
            if msg: break
    if not msg:
        usuarios = [t for p, t in turnos if p == "user"]
        if usuarios:
            msg = usuarios[-1]
            # a última fala do usuário É a pergunta atual, não histórico
            for i in range(len(turnos) - 1, -1, -1):
                if turnos[i][0] == "user":
                    del turnos[i]; break
    return msg[:MAX_MENSAGEM], turnos[-MAX_HISTORICO:]


REFERENCIAS = {"ele", "ela", "isso", "aquilo", "disso", "dele", "dela",
               "esse", "essa", "continua", "porque", "porquê", "eles", "elas"}


def responder_com_contexto(msg, turnos):
    # Luma 5.0: o cerebro usa o historico de verdade (follow-ups como
    # "e ele?", "continua", "resume isso"); aqui so repassamos os turnos.
    try:
        r = luma.responder(msg[:2000], historico=turnos[-12:])
        if not isinstance(r, dict) or not r.get("resposta"):
            raise ValueError("resposta vazia do cérebro")
    except Exception:
        traceback.print_exc()
        r = {"resposta": "Isso eu ainda não sei responder — pergunta de outro jeito?",
             "intencao": None, "confianca": 0.0, "fonte": None}
    r.setdefault("contexto_usado", bool(turnos))
    r["modelo"] = MODELO
    return r


# ---------------------------------------------------------------- HTTP
ROTAS = {
    "/": {"GET"}, "/health": {"GET"}, "/v1/status": {"GET"},
    "/v1/models": {"GET"}, "/v1/uso": {"GET"},
    "/v1/chat": {"POST"}, "/v1/chat/completions": {"POST"},
    "/v1/imagens": {"POST"}, "/v1/images": {"POST"},
    "/v1/images/generations": {"POST"},
    "/v1/videos": {"POST"}, "/v1/video": {"POST"},
    "/v1/videos/generations": {"POST"},
    "/v1/completions": {"POST"},
    "/v1/chaves": {"GET", "POST"},
}


class H(BaseHTTPRequestHandler):
    timeout = 30
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass  # log próprio, curto e sem chave, em _log()

    def _log(self, codigo, inicio):
        ms = int((time.time() - inicio) * 1000)
        print(f"{self.command} {self._rota()} -> {codigo} ({ms}ms)", flush=True)

    def _rota(self):
        rota = unquote(urlparse(self.path).path)
        if len(rota) > 1 and rota.endswith("/"):
            rota = rota.rstrip("/")
        return rota or "/"

    def enviar(self, codigo, obj, extras=None, inicio=None):
        self.close_connection = True
        corpo = b"" if codigo == 204 else json.dumps(obj, ensure_ascii=False).encode()
        try:
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            # CORS em TODAS as respostas, inclusive erros — senão o navegador
            # bloqueia e o JS do HTML nem consegue ler o erro.
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers",
                             "Content-Type, X-API-Key, Authorization, X-Admin-Key")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS, HEAD")
            self.send_header("Access-Control-Expose-Headers",
                             "X-RateLimit-Limit, X-RateLimit-Remaining, Retry-After")
            self.send_header("Access-Control-Max-Age", "86400")
            self.send_header("Vary", "Origin")
            self.send_header("X-API-Version", API_VERSAO)
            self.send_header("Connection", "close")
            for k, v in (extras or {}).items():
                self.send_header(k, str(v))
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            if corpo and self.command != "HEAD":
                self.wfile.write(corpo)
        except (BrokenPipeError, ConnectionResetError):
            pass
        if inicio is not None:
            self._log(codigo, inicio)

    def erro(self, codigo, cod, mensagem, dica, extras=None, inicio=None):
        """Erro padronizado: {"erro": {codigo, mensagem, dica}} (+ espelho
        "error" estilo OpenAI pra clientes que esperam esse formato)."""
        return self.enviar(codigo, {
            "erro": {"codigo": cod, "mensagem": mensagem, "dica": dica},
            "error": {"message": mensagem, "type": cod, "code": cod, "param": None},
        }, extras, inicio)

    def corpo_json(self):
        """Retorna (dados, erro_http) — nunca levanta exceção."""
        try:
            tamanho = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            return None, (400, "corpo_invalido", "Content-Length inválido.",
                          "Envie um JSON válido no corpo da requisição.")
        if tamanho > MAX_CORPO:
            return None, (413, "corpo_muito_grande",
                          f"Corpo maior que {MAX_CORPO // 1024} KB.",
                          "Encurte a mensagem/histórico e tente de novo.")
        if tamanho <= 0:
            return {}, None
        try:
            bruto = self.rfile.read(tamanho)
        except Exception:
            return None, (400, "corpo_invalido", "Não consegui ler o corpo.",
                          "Envie um JSON válido no corpo da requisição.")
        if not bruto.strip():
            return {}, None
        try:
            dados = json.loads(bruto.decode("utf-8", "replace"))
        except Exception:
            return None, (400, "json_invalido", "O corpo não é um JSON válido.",
                          'Exemplo: {"mensagem": "oi"} com Content-Type: application/json.')
        if not isinstance(dados, dict):
            return None, (400, "json_invalido", "O JSON precisa ser um objeto { ... }.",
                          'Exemplo: {"mensagem": "oi"}.')
        return dados, None

    # -- autenticação + limite, com headers de rate limit
    def exigir_chave(self, rota, inicio):
        """Retorna (chave, headers_rate) ou (None, None) já tendo respondido."""
        chave = autenticar(self)
        if not chave:
            self.erro(401, "chave_invalida",
                      "Chave inválida ou ausente.",
                      "Gere uma chave grátis com POST /v1/chaves e envie no header "
                      "X-API-Key: luma_... ou Authorization: Bearer luma_...",
                      inicio=inicio)
            return None, None
        plano = PLANOS.get(chave["plano"], PLANOS["gratis"])
        minuto, dia = uso_atual(chave)
        headers = {"X-RateLimit-Limit": plano["por_minuto"],
                   "X-RateLimit-Remaining": max(plano["por_minuto"] - minuto, 0),
                   "X-RateLimit-Limit-Day": plano["por_dia"],
                   "X-RateLimit-Remaining-Day": max(plano["por_dia"] - dia, 0)}
        if minuto >= plano["por_minuto"] or dia >= plano["por_dia"]:
            registrar(chave["id"], rota, 429)
            espera = 60 if minuto >= plano["por_minuto"] else 3600
            self.erro(429, "limite_excedido",
                      f"Limite do plano {chave['plano']} atingido "
                      f"({plano['por_minuto']}/minuto, {plano['por_dia']}/dia).",
                      f"Espere {espera} segundos e tente de novo.",
                      {**headers, "Retry-After": espera}, inicio)
            return None, None
        return chave, headers

    def status_obj(self):
        s = luma.stats
        return {"ok": True, "ia": "Luma", "modelo": MODELO, "aliases": MODELO_ALIASES,
                "api_versao": API_VERSAO,
                "livros_lidos": s.get("livros"), "meta_livros": s.get("meta_livros"),
                "livros_por_idioma": s.get("livros_por_idioma"),
                "palavras_lidas": s.get("palavras_lidas"),
                "artigos_internet": s.get("artigos_internet"),
                "respostas_ensinadas": s.get("respostas_diretas"),
                "intencoes": s.get("intencoes")}

    # ------------------------------------------------------------ métodos
    def do_OPTIONS(self):
        self.enviar(204, {}, inicio=time.time())

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        inicio = time.time(); rota = self._rota()
        try:
            if rota in ("/", "/health", "/v1/status"):
                return self.enviar(200, self.status_obj(), inicio=inicio)
            if rota == "/v1/models":
                dados = [modelo_info(MODELO)] + [modelo_info(a) for a in MODELO_ALIASES]
                return self.enviar(200, {"object": "list", "data": dados},
                                   inicio=inicio)
            if rota.startswith("/v1/models/"):
                nome = rota.rsplit("/", 1)[-1]
                if nome in MODELOS_ACEITOS:
                    return self.enviar(200, modelo_info(nome), inicio=inicio)
                return self.erro(404, "modelo_desconhecido",
                                 f"Modelo '{nome}' não existe nesta API.",
                                 f"Use o modelo '{MODELO}'. Veja GET /v1/models.",
                                 inicio=inicio)
            if rota == "/v1/uso":
                chave, headers = self.exigir_chave(rota, inicio)
                if not chave: return
                minuto, dia = uso_atual(chave)
                c = db()
                total = c.execute("SELECT COUNT(*) n FROM uso WHERE chave_id=?",
                                  (chave["id"],)).fetchone()["n"]
                c.close()
                return self.enviar(200, {"nome": chave["nome"], "plano": chave["plano"],
                    "modelo": MODELO, "limites": PLANOS[chave["plano"]],
                    "requisicoes_total": total, "requisicoes_24h": dia,
                    "requisicoes_ultimo_minuto": minuto}, headers, inicio)
            if rota == "/v1/chaves":
                if not ADMIN or self.headers.get("X-Admin-Key") != ADMIN:
                    return self.erro(403, "sem_permissao",
                                     "Só o dono lista as chaves.",
                                     "Use o header X-Admin-Key do dono, ou crie uma "
                                     "chave grátis com POST /v1/chaves.", inicio=inicio)
                c = db()
                rows = [dict(r) for r in c.execute(
                    "SELECT id,nome,prefixo,plano,criada_em,revogada FROM chaves ORDER BY id DESC")]
                c.close()
                return self.enviar(200, {"chaves": rows}, inicio=inicio)
            if rota in ROTAS:
                return self.erro(405, "metodo_nao_permitido",
                                 f"{rota} não aceita GET.",
                                 f"Métodos aceitos: {', '.join(sorted(ROTAS[rota]))}.",
                                 {"Allow": ", ".join(sorted(ROTAS[rota]))}, inicio)
            return self.erro(404, "rota_desconhecida", f"A rota {rota} não existe.",
                             "Rotas: GET /v1/status, GET /v1/models, POST /v1/chat, "
                             "POST /v1/chat/completions, POST /v1/imagens, POST /v1/videos, POST /v1/chaves.", inicio=inicio)
        except Exception:
            traceback.print_exc()
            return self.erro(500, "erro_interno", "Erro interno do servidor.",
                             "Tente de novo em alguns segundos.", inicio=inicio)

    def do_POST(self):
        inicio = time.time(); rota = self._rota()
        try:
            if rota in ("/v1/chat", "/v1/chat/completions", "/v1/completions"):
                return self._chat(rota, inicio)
            if rota in ("/v1/imagens", "/v1/images", "/v1/images/generations"):
                return self._imagens(rota, inicio)
            if rota in ("/v1/videos", "/v1/video", "/v1/videos/generations"):
                return self._videos(rota, inicio)
            if rota == "/v1/chaves":
                return self._criar_chave(inicio)
            if rota in ROTAS:
                return self.erro(405, "metodo_nao_permitido",
                                 f"{rota} não aceita POST.",
                                 f"Métodos aceitos: {', '.join(sorted(ROTAS[rota]))}.",
                                 {"Allow": ", ".join(sorted(ROTAS[rota]))}, inicio)
            return self.erro(404, "rota_desconhecida", f"A rota {rota} não existe.",
                             "Rotas: GET /v1/status, GET /v1/models, POST /v1/chat, "
                             "POST /v1/chat/completions, POST /v1/imagens, POST /v1/videos, POST /v1/chaves.", inicio=inicio)
        except Exception:
            traceback.print_exc()
            return self.erro(500, "erro_interno", "Erro interno do servidor.",
                             "Tente de novo em alguns segundos.", inicio=inicio)

    def do_DELETE(self):
        inicio = time.time(); rota = self._rota()
        try:
            if rota.startswith("/v1/chaves/"):
                if not ADMIN or self.headers.get("X-Admin-Key") != ADMIN:
                    return self.erro(403, "sem_permissao",
                                     "Só o dono revoga chaves.",
                                     "Use o header X-Admin-Key do dono.", inicio=inicio)
                kid = rota.rsplit("/", 1)[-1]
                if not kid.isdigit():
                    return self.erro(400, "id_invalido", "O id da chave precisa ser número.",
                                     "Exemplo: DELETE /v1/chaves/3.", inicio=inicio)
                c = db()
                cur = c.execute("UPDATE chaves SET revogada=1 WHERE id=?", (int(kid),))
                c.commit(); mudou = cur.rowcount; c.close()
                if not mudou:
                    return self.erro(404, "chave_desconhecida",
                                     f"Não existe chave com id {kid}.",
                                     "Liste as chaves com GET /v1/chaves (dono).",
                                     inicio=inicio)
                return self.enviar(200, {"ok": True, "revogada": int(kid)}, inicio=inicio)
            return self.erro(404, "rota_desconhecida", f"A rota {rota} não existe.",
                             "Veja GET /v1/models ou o README.", inicio=inicio)
        except Exception:
            traceback.print_exc()
            return self.erro(500, "erro_interno", "Erro interno do servidor.",
                             "Tente de novo em alguns segundos.", inicio=inicio)

    # outros métodos -> 405 padronizado em vez de 501 do BaseHTTPRequestHandler
    def _metodo_errado(self):
        inicio = time.time(); rota = self._rota()
        aceitos = ROTAS.get(rota)
        if aceitos:
            return self.erro(405, "metodo_nao_permitido",
                             f"{rota} não aceita {self.command}.",
                             f"Métodos aceitos: {', '.join(sorted(aceitos))}.",
                             {"Allow": ", ".join(sorted(aceitos))}, inicio)
        return self.erro(404, "rota_desconhecida", f"A rota {rota} não existe.",
                         "Veja GET /v1/models ou o README.", inicio=inicio)
    do_PUT = _metodo_errado
    do_PATCH = _metodo_errado

    # ------------------------------------------------------------ ações
    def _criar_chave(self, inicio):
        dados, falha = self.corpo_json()
        if falha:
            return self.erro(falha[0], falha[1], falha[2], falha[3], inicio=inicio)
        nome = str(dados.get("nome") or dados.get("name") or "sem nome")[:60]
        eh_dono = bool(ADMIN) and self.headers.get("X-Admin-Key") == ADMIN
        if eh_dono:
            plano = dados.get("plano") or dados.get("plan") or "gratis"
            if plano not in PLANOS:
                return self.erro(400, "plano_invalido", "Plano deve ser 'gratis' ou 'pro'.",
                                 'Exemplo: {"nome": "cliente", "plano": "pro"}.',
                                 inicio=inicio)
            return self.enviar(201, criar_chave(nome, plano), inicio=inicio)
        # Criação pública de chave GRÁTIS. Anti-abuso: 10 chaves/IP/24h.
        ip = ip_cliente(self); agora = int(time.time())
        c = db()
        recentes = c.execute("SELECT COUNT(*) n FROM criacoes_ip WHERE ip=? AND ts>?",
                             (ip, agora - 86400)).fetchone()["n"]
        if recentes >= 10:
            c.close()
            return self.erro(429, "limite_chaves",
                             "Limite de 10 chaves grátis por dia neste IP atingido.",
                             "Use uma chave que você já criou ou tente amanhã.",
                             {"Retry-After": 3600}, inicio)
        c.execute("INSERT INTO criacoes_ip(ip,ts) VALUES(?,?)", (ip, agora))
        c.commit(); c.close()
        return self.enviar(201, criar_chave(nome, "gratis"), inicio=inicio)

    def _chat(self, rota, inicio):
        dados, falha = self.corpo_json()  # lê o corpo antes de qualquer erro
        chave, headers = self.exigir_chave(rota, inicio)
        if not chave:
            return
        if falha:
            registrar(chave["id"], rota, falha[0])
            return self.erro(falha[0], falha[1], falha[2], falha[3], headers, inicio)
        modelo_pedido = str(dados.get("model") or dados.get("modelo") or MODELO)
        if modelo_pedido not in MODELOS_ACEITOS:
            registrar(chave["id"], rota, 400)
            return self.erro(400, "modelo_desconhecido",
                             f"Modelo '{modelo_pedido}' não existe nesta API.",
                             f"Use \"model\": \"{MODELO}\". Veja GET /v1/models.",
                             headers, inicio)
        msg, turnos = extrair_conversa(dados)
        if not msg:
            registrar(chave["id"], rota, 400)
            return self.erro(400, "mensagem_vazia", "Nenhuma mensagem foi enviada.",
                             'Envie {"mensagem": "oi"} ou, no formato OpenAI, '
                             '{"model": "luma-5.0", "messages": [{"role": "user", "content": "oi"}]}.',
                             headers, inicio)
        r = responder_com_contexto(msg, turnos)
        if eh_pedido_video(msg):
            vid = criar_video(msg, esperar=bool(dados.get("esperar")))
            r["video"] = vid
            r["resposta"] = ("Pronto, criei seu vídeo! " +
                             ("Ele veio da IA de vídeo externa ligada em mim."
                              if "externo" in vid["fonte"] else
                              "Animei eu mesma: gerei a imagem e botei movimento "
                              "de câmera e legenda."))
            r["intencao"] = "criar_video"; r["fonte"] = vid["fonte"]
        elif eh_pedido_imagem(msg):
            img = criar_imagem(msg, esperar=bool(dados.get("esperar")))
            r["imagem"] = img
            r["resposta"] = ("Pronto, criei sua imagem! " +
                             ("Ela veio da IA gratuita ligada em mim (Pollinations/Sana)."
                              if img["formato"] != "svg" else
                              "A IA gratuita estava no limite, então desenhei eu mesma."))
            r["intencao"] = "criar_imagem"; r["fonte"] = img["fonte"]
        registrar(chave["id"], rota, 200)

        if rota == "/v1/chat":
            return self.enviar(200, r, headers, inicio)

        # Formato OpenAI (/v1/chat/completions e /v1/completions)
        texto = r["resposta"]
        uso = {"prompt_tokens": max(len(msg.split()), 1),
               "completion_tokens": max(len(texto.split()), 1)}
        uso["total_tokens"] = uso["prompt_tokens"] + uso["completion_tokens"]
        if dados.get("stream"):
            return self._stream_openai(rota, texto, headers, inicio)
        if rota == "/v1/completions":
            corpo = {"id": "cmpl-" + secrets.token_hex(12), "object": "text_completion",
                     "created": int(time.time()), "model": MODELO,
                     "choices": [{"text": texto, "index": 0, "finish_reason": "stop"}],
                     "usage": uso}
        else:
            corpo = {"id": "chatcmpl-" + secrets.token_hex(12),
                     "object": "chat.completion", "created": int(time.time()),
                     "model": MODELO,
                     "choices": [{"index": 0,
                                  "message": {"role": "assistant", "content": texto},
                                  "finish_reason": "stop"}],
                     "usage": uso,
                     "luma": {"intencao": r.get("intencao"),
                              "confianca": r.get("confianca"),
                              "fonte": r.get("fonte"),
                              "contexto_usado": r.get("contexto_usado")}}
        return self.enviar(200, corpo, headers, inicio)

    def _imagens(self, rota, inicio):
        dados, falha = self.corpo_json()
        chave, headers = self.exigir_chave(rota, inicio)
        if not chave:
            return
        if falha:
            registrar(chave["id"], rota, falha[0])
            return self.erro(falha[0], falha[1], falha[2], falha[3], headers, inicio)
        modelo_pedido = str(dados.get("model") or dados.get("modelo") or MODELO)
        if modelo_pedido not in MODELOS_ACEITOS:
            registrar(chave["id"], rota, 400)
            return self.erro(400, "modelo_desconhecido",
                             f"Modelo '{modelo_pedido}' não existe nesta API.",
                             f"Use \"model\": \"{MODELO}\". Veja GET /v1/models.",
                             headers, inicio)
        prompt = ""
        for campo in ("prompt", "mensagem", "message", "descricao", "texto"):
            v = dados.get(campo)
            if isinstance(v, str) and v.strip():
                prompt = v.strip()[:500]; break
        if not prompt:
            registrar(chave["id"], rota, 400)
            return self.erro(400, "prompt_vazio", "Nenhum prompt de imagem foi enviado.",
                             'Envie {"prompt": "pôr do sol na praia com um barco"}.',
                             headers, inicio)
        seed = dados.get("seed", dados.get("semente"))
        seed = seed if isinstance(seed, int) else None
        img = criar_imagem(prompt, seed=seed, esperar=bool(dados.get("esperar")),
                           forcar_procedural=bool(dados.get("procedural")))
        registrar(chave["id"], rota, 200)
        corpo = {"created": int(time.time()), "modelo": MODELO,
                 "prompt": img["prompt"], "prompt_en": img.get("prompt_en"),
                 "semente": img["semente"], "fonte": img["fonte"],
                 "aviso": img["aviso"],
                 "data": [{"b64_json": img["base64"], "formato": img["formato"],
                           "largura": img["largura"], "altura": img["altura"]}]}
        if img["formato"] == "svg":
            corpo["data"][0]["svg"] = img["svg"]
        return self.enviar(200, corpo, headers, inicio)

    def _videos(self, rota, inicio):
        dados, falha = self.corpo_json()
        chave, headers = self.exigir_chave(rota, inicio)
        if not chave:
            return
        if falha:
            registrar(chave["id"], rota, falha[0])
            return self.erro(falha[0], falha[1], falha[2], falha[3], headers, inicio)
        modelo_pedido = str(dados.get("model") or dados.get("modelo") or MODELO)
        if modelo_pedido not in MODELOS_ACEITOS:
            registrar(chave["id"], rota, 400)
            return self.erro(400, "modelo_desconhecido",
                             f"Modelo '{modelo_pedido}' não existe nesta API.",
                             f'Use "model": "{MODELO}". Veja GET /v1/models.',
                             headers, inicio)
        prompt = ""
        for campo in ("prompt", "mensagem", "message", "descricao", "texto"):
            v = dados.get(campo)
            if isinstance(v, str) and v.strip():
                prompt = v.strip()[:500]; break
        if not prompt:
            registrar(chave["id"], rota, 400)
            return self.erro(400, "prompt_vazio", "Nenhum prompt de vídeo foi enviado.",
                             'Envie {"prompt": "uma moto vermelha no sertão"}.',
                             headers, inicio)
        seed = dados.get("seed", dados.get("semente"))
        seed = seed if isinstance(seed, int) else None
        duracao = dados.get("duracao", dados.get("duration", 5))
        duracao = duracao if isinstance(duracao, (int, float)) else 5
        vid = criar_video(prompt, seed=seed, duracao=int(duracao),
                          esperar=bool(dados.get("esperar")),
                          forcar_desenho=bool(dados.get("desenho")))
        registrar(chave["id"], rota, 200)
        corpo = {"created": int(time.time()), "modelo": MODELO,
                 "prompt": vid["prompt"], "prompt_en": vid.get("prompt_en"),
                 "semente": vid.get("semente"), "fonte": vid["fonte"],
                 "fonte_imagem": vid.get("fonte_imagem"), "aviso": vid["aviso"],
                 "data": [{"b64_json": vid["base64"], "formato": vid["formato"],
                           "largura": vid["largura"], "altura": vid["altura"],
                           "duracao_seg": vid["duracao_seg"]}]}
        return self.enviar(200, corpo, headers, inicio)

    def _stream_openai(self, rota, texto, headers, inicio):
        """Streaming SSE estilo OpenAI: um chunk com o texto + [DONE]."""
        cid = ("chatcmpl-" if rota == "/v1/chat/completions" else "cmpl-") + secrets.token_hex(12)
        criado = int(time.time())
        if rota == "/v1/chat/completions":
            chunk = {"id": cid, "object": "chat.completion.chunk", "created": criado,
                     "model": MODELO,
                     "choices": [{"index": 0,
                                  "delta": {"role": "assistant", "content": texto},
                                  "finish_reason": None}]}
            fim = {"id": cid, "object": "chat.completion.chunk", "created": criado,
                   "model": MODELO,
                   "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
        else:
            chunk = {"id": cid, "object": "text_completion", "created": criado,
                     "model": MODELO,
                     "choices": [{"text": texto, "index": 0, "finish_reason": None}]}
            fim = {"id": cid, "object": "text_completion", "created": criado,
                   "model": MODELO,
                   "choices": [{"text": "", "index": 0, "finish_reason": "stop"}]}
        corpo = (f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
                 f"data: {json.dumps(fim, ensure_ascii=False)}\n\n"
                 "data: [DONE]\n\n").encode()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers",
                             "Content-Type, X-API-Key, Authorization, X-Admin-Key")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, DELETE, OPTIONS, HEAD")
            for k, v in headers.items():
                self.send_header(k, str(v))
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
        except (BrokenPipeError, ConnectionResetError):
            pass
        self._log(200, inicio)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "criar-chave":
        print(json.dumps(criar_chave(sys.argv[2] if len(sys.argv) > 2 else "teste",
              sys.argv[3] if len(sys.argv) > 3 else "gratis"), ensure_ascii=False, indent=1))
        sys.exit()
    porta = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", "8791"))
    print(f"API da Luma (modelo {MODELO}, v{API_VERSAO}) em http://localhost:{porta} "
          f"(admin {'ligado' if ADMIN else 'DESLIGADO: defina LUMA_ADMIN_KEY'})", flush=True)
    ThreadingHTTPServer(("0.0.0.0", porta), H).serve_forever()
