"""Cérebro da Luma (leitura) — Luma 5.0: respostas diretas das equipes de
agentes + rede de intenções + busca em trechos (livros e Wikipédia) +
lista de livros + histórico de conversa (follow-ups) + tolerância a erro
de digitação. Sem API externa. Lê cerebro.json em modo leitura.
Honestidade: fora do que aprendeu, admite que não sabe — não inventa."""
import json, math, os, random, re, unicodedata
from collections import Counter

STOP = set("a o e de do da dos das em no na nos nas um uma uns umas que se por pelo pela pelos pelas com sem ao aos as os foi era ser sao esta este isso esse essa ele ela eles elas seu sua seus suas ja mais muito como quando onde tambem lhe lhes me te vos eu tu voce voces qual quais quem quanto quanta quantos quantas porque pra para".split())

def norm(s):
    s = unicodedata.normalize("NFD", (s or "").lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.findall(r"[a-z0-9]+", s)

def _dist(a, b, teto=2):
    """Distância de edição com teto (para corrigir digitação)."""
    if abs(len(a) - len(b)) > teto:
        return teto + 1
    anterior = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        atual = [i]
        for j, cb in enumerate(b, 1):
            atual.append(min(anterior[j] + 1, atual[j - 1] + 1,
                             anterior[j - 1] + (ca != cb)))
        if min(atual) > teto:
            return teto + 1
        anterior = atual
    return anterior[-1]

class Luma:
    def __init__(self, path=None):
        base = os.path.dirname(os.path.abspath(__file__))
        path = path or os.environ.get("LUMA_CEREBRO") or os.path.join(base, "cerebro.json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                d = json.load(f)
        else:
            partes, i = [], 1
            while os.path.exists(os.path.join(base, f"cerebro.json.part{i}")):
                with open(os.path.join(base, f"cerebro.json.part{i}"), encoding="utf-8") as f:
                    partes.append(f.read())
                i += 1
            if partes:
                d = json.loads("".join(partes))
            else:
                with open(os.path.expanduser("~/workspace/nossa-ia/cerebro.json"), encoding="utf-8") as f:
                    d = json.load(f)
        self.stats, self.respostas, self.trechos = d["stats"], d["respostas"], d["trechos"]
        self.diretas = d.get("respostas_diretas", [])
        self.livros = d.get("livros", [])
        r = d["rede"]; self.vocab = {w: i for i, w in enumerate(r["vocab"])}
        self.classes, self.W1, self.b1, self.W2, self.b2 = r["classes"], r["W1"], r["b1"], r["W2"], r["b2"]
        self.trigramas = d.get("trigramas", {})
        # índice invertido das respostas diretas (palavra -> itens)
        self._idx = {}
        for i, item in enumerate(self.diretas):
            for w in set(item.get("kw", [])):
                self._idx.setdefault(w, []).append(i)
        self._exata = {" ".join(norm(it["pergunta"])): it for it in self.diretas}
        # vocabulário conhecido p/ correção de digitação, agrupado por 1ª letra
        conhecidas = set(self._idx) | set(self.vocab)
        for t in self.trechos:
            conhecidas.update(t.get("kw", []))
        self._conhecidas = conhecidas
        self._por_letra = {}
        for w in conhecidas:
            if len(w) > 2:
                self._por_letra.setdefault(w[0], []).append(w)
        self._cache_correcao = {}

    # ---------- tolerância a erro de digitação ----------
    def _corrigir(self, palavra):
        """'assiis' -> 'assis', 'bentinhu' -> 'bentinho'. Só corrige se a
        palavra é desconhecida e há candidata próxima e única o bastante."""
        if palavra in self._conhecidas or len(palavra) < 4 or palavra.isdigit():
            return palavra
        if palavra in self._cache_correcao:
            return self._cache_correcao[palavra]
        teto = 1 if len(palavra) <= 5 else 2
        melhor, melhor_d = None, teto + 1
        for cand in self._por_letra.get(palavra[0], []):
            if abs(len(cand) - len(palavra)) > teto:
                continue
            dist = _dist(palavra, cand, teto)
            if dist < melhor_d or (dist == melhor_d and melhor and
                                   len(self._idx.get(cand, [])) > len(self._idx.get(melhor, []))):
                melhor, melhor_d = cand, dist
                if dist == 1 and len(palavra) > 5:
                    pass  # continua: pode haver outra a distância 1 mais comum
        resultado = melhor if (melhor and melhor_d <= teto) else palavra
        self._cache_correcao[palavra] = resultado
        return resultado

    GENERICAS = set("explica explique explicando fala fale conta conte jeito simples "
                    "sobre resume resuma detalha detalhe ensina ensine mostra mostre "
                    "diz diga quero saber pode poderia favor".split())
    def _palavras_conteudo(self, texto):
        return [self._corrigir(w) for w in norm(texto)
                if w not in STOP and w not in self.GENERICAS and len(w) > 2]

    def intencao(self, texto):
        x = [0.0] * len(self.vocab)
        for w in norm(texto):
            w = w if w in self.vocab else self._corrigir(w)
            if w in self.vocab: x[self.vocab[w]] = 1.0
        if not any(x): return None, 0.0
        h = [math.tanh(self.b1[j] + sum(x[i] * self.W1[i][j] for i in range(len(x)) if x[i]))
             for j in range(len(self.b1))]
        logits = [self.b2[k] + sum(h[j] * self.W2[j][k] for j in range(len(h))) for k in range(len(self.classes))]
        m = max(logits); ex = [math.exp(v - m) for v in logits]; tot = sum(ex)
        probs = [e / tot for e in ex]; k = max(range(len(probs)), key=lambda i: probs[i])
        return self.classes[k], probs[k]

    def buscar_direta(self, texto, excluir_resposta=None):
        excluidas = {excluir_resposta} if isinstance(excluir_resposta, str) else set(excluir_resposta or [])
        chave = " ".join(norm(texto))
        if chave in self._exata and self._exata[chave]["resposta"] not in excluidas:
            return self._exata[chave], 1.0
        palavras = self._palavras_conteudo(texto)
        if not palavras: return None, 0.0
        votos = Counter()
        for w in set(palavras):
            for i in self._idx.get(w, []):
                votos[i] += 1
        if not votos: return None, 0.0
        # ranqueia por cobertura dos dois lados, não só por votos brutos
        candidatos = []
        for i, n in votos.most_common(400):
            item = self.diretas[i]
            if item["resposta"] in excluidas:
                continue
            pergunta_kw = [w for w in norm(item["pergunta"]) if w not in STOP and len(w) > 2]
            cobertura = n / max(len(set(palavras)), 1)
            cobertura_p = (len(set(palavras) & set(pergunta_kw)) / max(len(set(pergunta_kw)), 1)) if pergunta_kw else 0
            # peso por raridade: casar "buraco/negro" vale mais que "explica/jeito"
            peso = lambda w: 1.0 / math.log(2 + len(self._idx.get(w, [])))
            casadas = set(palavras) & set(item.get("kw", []))
            cobertura_peso = (sum(peso(w) for w in casadas) /
                              max(sum(peso(w) for w in set(palavras)), 1e-9))
            nota = cobertura_peso + 0.3 * cobertura_p
            candidatos.append((nota, n, cobertura_p, i))
        if not candidatos: return None, 0.0
        candidatos.sort(reverse=True)
        nota, n, cobertura_p, i = candidatos[0]
        if n >= 2 and nota >= 0.34:
            return self.diretas[i], round(min(nota, 1.0), 3)
        if n >= 1 and len(set(palavras)) == 1 and cobertura_p >= 0.5:
            return self.diretas[i], round(min(nota, 1.0), 3)
        return None, 0.0

    def buscar_livro(self, texto):
        alias = {"quixote": "quijote", "dom": "don"}
        palavras = {alias.get(w, w) for w in self._palavras_conteudo(texto)}
        if not palavras: return None
        melhor, nota = None, 0
        for liv in self.livros:
            titulo = {alias.get(w, w) for w in norm(liv.get("titulo", ""))} - STOP
            autor = set(norm(liv.get("autor", ""))) - STOP
            n = len(palavras & titulo) * 2 + len(palavras & autor)
            if titulo and palavras >= titulo and n > nota:
                melhor, nota = liv, n
        return melhor

    def buscar_trecho(self, texto, min_kw=2):
        palavras = set(self._palavras_conteudo(texto))
        if not palavras: return None
        melhor, nota = None, 0
        for t in self.trechos:
            n = len(palavras & set(t.get("kw", [])))
            if n > nota: melhor, nota = t, n
        return melhor if nota >= min_kw else None

    def _conta(self, texto):
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*([+\-x×*/])\s*(\d+(?:[.,]\d+)?)", texto.lower())
        if not m and "vezes" in texto.lower():
            m2 = re.search(r"(\d+)\s*vezes\s*(\d+)", texto.lower())
            if m2: m = (m2.group(1), "x", m2.group(2))
            else: return None
            a, op, b = m
        elif m:
            a, op, b = m.group(1), m.group(2), m.group(3)
        else:
            return None
        a = float(a.replace(",", ".")); b = float(b.replace(",", "."))
        if op == "+": r = a + b
        elif op == "-": r = a - b
        elif op in ("x", "×", "*"): r = a * b
        elif op == "/":
            if b == 0: return "Dividir por zero não dá, mano — nem a matemática aceita!"
            r = a / b
        else: return None
        fmt = lambda v: str(int(v)) if v == int(v) else str(round(v, 4)).replace(".", ",")
        return f"{fmt(a)} {op} {fmt(b)} = {fmt(r)}. Essa eu aprendi a fazer!"

    # ---------- histórico / follow-ups ----------
    @staticmethod
    def _normalizar_historico(historico):
        turnos = []
        for item in (historico or [])[-12:]:
            if isinstance(item, (list, tuple)) and len(item) == 2:
                papel, texto = item
            elif isinstance(item, dict):
                papel = item.get("role") or item.get("papel") or "user"
                texto = item.get("content") or item.get("conteudo") or item.get("texto") or ""
                if isinstance(texto, list):
                    texto = " ".join(str(p.get("text", "")) for p in texto if isinstance(p, dict))
            elif isinstance(item, str):
                papel, texto = "user", item
            else:
                continue
            papel = {"usuario": "user", "usuário": "user", "assistente": "assistant"}.get(
                str(papel).lower(), str(papel).lower())
            if papel in ("user", "assistant") and str(texto).strip():
                turnos.append((papel, str(texto).strip()))
        return turnos

    def _resumir_texto(self, texto, max_frases=2):
        frases = [f.strip() for f in re.split(r"(?<=[.!?])\s+", texto.strip()) if len(f.strip()) > 15]
        if not frases:
            return texto.strip()[:300]
        return " ".join(frases[:max_frases])

    def _entidades(self, texto):
        """Nomes próprios (sequências capitalizadas) citados num texto."""
        achados = re.findall(r"\b(?:[A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-záéíóúâêôãõç]+)(?:\s+(?:de|da|do|das|dos)\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-záéíóúâêôãõç]+|\s+[A-ZÁÉÍÓÚÂÊÔÃÕÇ][a-záéíóúâêôãõç]+)*", texto or "")
        vistos, saida = set(), []
        for nome in achados:
            chave = " ".join(norm(nome))
            if chave and chave not in vistos and chave not in ("luma", "edson"):
                vistos.add(chave); saida.append(nome)
        return saida

    def _followup(self, mensagem, turnos):
        """Trata 'continua', 'e ele?', 'resume isso', 'por quê?' etc. usando
        o histórico real. Retorna dict de resposta ou None."""
        if not turnos:
            return None
        palavras = norm(mensagem)
        texto_norm = " ".join(palavras)
        usuarios = [t for p, t in turnos if p == "user"]
        assistente = [t for p, t in turnos if p == "assistant"]
        curtos = ("continua", "e ele", "e ela", "resume isso", "por que", "porque",
                  "fala mais", "e depois", "explica melhor", "conta mais", "pq")
        substantivos = [t for t in usuarios
                        if " ".join(norm(t)) not in curtos and len(norm(t)) > 2]
        ultimo_topico = substantivos[-1] if substantivos else (usuarios[-1] if usuarios else "")
        ultima_resposta = assistente[-1] if assistente else ""
        respostas_anteriores = set(assistente)
        if not ultimo_topico and not ultima_resposta:
            return None

        # resume isso / resume aí (sem texto novo colado)
        if re.search(r"\b(resume|resuma|resumir|resumo)\b", texto_norm) and len(palavras) <= 5:
            substantivas = [t for t in assistente if len(t) > 80 and not t.startswith(
                ("Resumindo", "Isso é o que eu sei", "Boa pergunta"))]
            base = (substantivas[-1] if substantivas else ultima_resposta) or ultimo_topico
            if base:
                return {"resposta": "Resumindo o que eu disse: " + self._resumir_texto(base),
                        "intencao": "followup_resumo", "confianca": 0.9,
                        "fonte": "histórico da conversa", "contexto_usado": True}

        # e ele? / quem é ela? / e esse aí?
        if re.search(r"^(e )?(ele|ela|eles|elas|esse|essa|isso|aquele|aquela)\b", texto_norm) \
                or re.search(r"\bquem (e|foi|era) (ele|ela|esse|essa)\b", texto_norm):
            for nome in self._entidades(ultimo_topico + " " + ultima_resposta):
                direta, nota = self.buscar_direta(f"quem foi {nome}",
                                                  excluir_resposta=respostas_anteriores)
                if direta and set(norm(nome)) & set(norm(direta["pergunta"])):
                    return {"resposta": direta["resposta"], "intencao": "followup_entidade",
                            "confianca": nota, "fonte": "equipes de agentes (via histórico)",
                            "contexto_usado": True}
            if ultima_resposta:
                return {"resposta": "Do que a gente estava falando: " +
                        self._resumir_texto(ultima_resposta, 1) +
                        " Se quiser, pergunta o nome direto que eu procuro no que aprendi.",
                        "intencao": "followup_entidade", "confianca": 0.6,
                        "fonte": "histórico da conversa", "contexto_usado": True}
            return None

        # continua / fala mais / e depois? / explica melhor
        if re.search(r"\b(continua|continue|fala mais|e depois|explica melhor|detalha|aprofunda|conta mais)\b", texto_norm) \
                and len(palavras) <= 6:
            # procura algo NOVO sobre o mesmo tópico (não repete a última resposta)
            direta, nota = self.buscar_direta(ultimo_topico,
                                              excluir_resposta=respostas_anteriores)
            if direta and direta["resposta"] not in ultima_resposta:
                return {"resposta": "Continuando: " + direta["resposta"],
                        "intencao": "followup_continua", "confianca": nota,
                        "fonte": "equipes de agentes (via histórico)", "contexto_usado": True}
            trecho = self.buscar_trecho(ultimo_topico, min_kw=2)
            if trecho and trecho["texto"][:80] not in ultima_resposta:
                return {"resposta": f'Continuando com o que li em "{trecho["livro"]}": '
                                    f'"{trecho["texto"][:420]}"',
                        "intencao": "followup_continua", "confianca": 0.7,
                        "fonte": trecho["livro"], "contexto_usado": True}
            return {"resposta": "Isso é o que eu sei desse assunto por enquanto — meu treino "
                                "não tem mais detalhe disso e eu não vou inventar. "
                                "Pergunta outra parte dele ou me ensina na aba Ensinar!",
                    "intencao": "followup_continua", "confianca": 0.8,
                    "fonte": "histórico da conversa", "contexto_usado": True}

        # por quê? (curto, referindo-se à resposta anterior)
        if texto_norm in ("porque", "por que", "pq", "e porque", "mas porque") and ultima_resposta:
            direta, nota = self.buscar_direta(ultimo_topico + " porque",
                                              excluir_resposta=respostas_anteriores)
            if direta:
                return {"resposta": direta["resposta"], "intencao": "followup_porque",
                        "confianca": nota, "fonte": "equipes de agentes (via histórico)",
                        "contexto_usado": True}
            return {"resposta": "Boa pergunta — o motivo mais fundo disso eu não tenho no meu "
                                "treino, e não vou inventar uma explicação. O que eu sei é: " +
                    self._resumir_texto(ultima_resposta, 1),
                    "intencao": "followup_porque", "confianca": 0.7,
                    "fonte": "histórico da conversa", "contexto_usado": True}

        # pergunta curta com pronome/referência: expande com o tópico anterior
        referencias = {"ele", "ela", "isso", "disso", "dele", "dela", "esse", "essa",
                       "aquilo", "nele", "nela", "nisso"}
        if len(palavras) <= 7 and referencias & set(palavras) and ultimo_topico:
            expandida = ultimo_topico + " " + mensagem
            direta, nota = self.buscar_direta(expandida,
                                              excluir_resposta=respostas_anteriores)
            if direta:
                return {"resposta": direta["resposta"], "intencao": "followup_contexto",
                        "confianca": nota, "fonte": "equipes de agentes (via histórico)",
                        "contexto_usado": True}
            trecho = self.buscar_trecho(expandida, min_kw=3)
            if trecho:
                return {"resposta": f'Achei isto em "{trecho["livro"]}": "{trecho["texto"][:420]}"',
                        "intencao": "followup_contexto", "confianca": 0.65,
                        "fonte": trecho["livro"], "contexto_usado": True}
        return None

    def _completar_com_trecho(self, mensagem, resposta):
        """Em pergunta aberta, soma um trecho real de livro/Wikipédia à
        resposta direta — só quando o trecho casa bem com a pergunta."""
        palavras = norm(mensagem)
        aberta = bool(re.search(r"\b(me fala|fala|explica|explique|conta|conte|o que e|quem foi|quem e|sobre)\b",
                                " ".join(palavras))) or len(palavras) >= 6
        if not aberta or len(resposta) > 700:
            return resposta, None
        trecho = self.buscar_trecho(mensagem, min_kw=3)
        if not trecho or trecho["texto"][:60] in resposta:
            return resposta, None
        return (resposta + f'\n\nNos textos que li, achei isto em "{trecho["livro"]}": '
                f'"{trecho["texto"][:340]}"'), trecho["livro"]

    def _frase_estilo(self):
        """Gera uma frase com os trigramas aprendidos nos livros."""
        inicios = [k for k in self.trigramas if k.split()[0] in
                   ("o", "a", "era", "na", "no", "um", "uma", "eu", "ele", "ela")]
        if not inicios:
            return None
        melhor = None
        for _tentativa in range(12):
            frase = self._gerar_frase(inicios)
            if frase and (melhor is None or len(frase) > len(melhor)):
                melhor = frase
            if melhor and len(melhor.split()) >= 12:
                break
        return melhor

    def _gerar_frase(self, inicios):
        chave = random.choice(inicios)
        palavras = chave.split()
        for _ in range(22):
            opcoes = self.trigramas.get(" ".join(palavras[-2:]))
            if not opcoes:
                break
            total = sum(n for _, n in opcoes)
            sorteio, acumulado, escolhida = random.uniform(0, total), 0, opcoes[0][0]
            for palavra, n in opcoes:
                acumulado += n
                if sorteio <= acumulado:
                    escolhida = palavra; break
            palavras.append(escolhida)
        frase = " ".join(palavras).strip()
        return frase[:1].upper() + frase[1:] + "." if len(frase) > 15 else None

    def responder(self, mensagem, historico=None):
        turnos = self._normalizar_historico(historico)
        # follow-up curto depende do histórico: trata antes de tudo
        if turnos and len(norm(mensagem)) <= 7:
            r = self._followup(mensagem, turnos)
            if r:
                return r
        try:
            from ferramentas import ferramenta
            f = ferramenta(mensagem, trigramas=self.trigramas,
                           buscar_trecho=self.buscar_trecho)
        except Exception:
            f = None
        if f:
            return {"resposta": f, "intencao": "ferramenta", "confianca": 1.0,
                    "fonte": "ferramentas da Luma"}
        conta = self._conta(mensagem)
        if conta:
            return {"resposta": conta, "intencao": "conta", "confianca": 1.0, "fonte": "calculadora"}
        palavras = norm(mensagem)
        # combinações claras de conversa (tchau + obrigado etc.)
        if "tchau" in palavras and any(p in palavras for p in ("obrigado", "obrigada", "valeu")):
            return {"resposta": "Tchau, Edson! De nada — foi bom conversar. "
                                "Quando voltar, me ensina uma coisa nova!",
                    "intencao": "tchau", "confianca": 1.0, "fonte": "rede de intenções"}
        intencao, conf = self.intencao(mensagem)
        texto_norm = " ".join(palavras)
        # perguntas sobre ela mesma/livros: resposta dinamica da intencao
        # (a base direta tem respostas evasivas genericas p/ essas)
        if re.search(r"\bquantos? livros?\b|\bque livros\b|\bquais livros\b|leu todos os livros", texto_norm) \
                and "livros_lidos" in self.respostas:
            return {"resposta": random.choice(self.respostas["livros_lidos"]),
                    "intencao": "livros_lidos", "confianca": 1.0, "fonte": "rede de intenções"}
        if re.search(r"\bqual (e )?(o )?seu nome\b|\bcomo voce se chama\b", texto_norm) \
                and "quem_e_voce" in self.respostas:
            return {"resposta": "Meu nome é Luma. " + random.choice(self.respostas["quem_e_voce"]),
                    "intencao": "quem_e_voce", "confianca": 1.0, "fonte": "rede de intenções"}
        # pedido explicito de trecho: trecho real dos livros, nao resumo
        if "trecho" in palavras:
            trecho = self.buscar_trecho(mensagem, min_kw=2)
            if trecho:
                return {"resposta": f'Trecho de "{trecho["livro"]}": "{trecho["texto"]}"',
                        "intencao": "trecho", "confianca": 0.9, "fonte": trecho["livro"]}
        # "voce leu X?": lista real antes da base direta
        if "leu" in palavras or "ler" in palavras:
            liv = self.buscar_livro(mensagem)
            if liv:
                return {"resposta": f"Li sim! \"{liv['titulo']}\", de {liv.get('autor','autor desconhecido')} "
                                     f"({liv.get('idioma','')}), tá na minha lista de {self.stats.get('livros','?')} livros lidos.",
                        "intencao": "livros_lidos", "confianca": 0.95, "fonte": "lista de livros"}
        # guardas primeiro: Pix e atualidade nunca são inventados
        if intencao in ("atualidade_guard", "pix_guard") and conf >= 0.55 \
                and intencao in self.respostas and not self.buscar_direta(mensagem)[0]:
            return {"resposta": random.choice(self.respostas[intencao]),
                    "intencao": intencao, "confianca": round(conf, 3), "fonte": "rede de intenções"}
        # base de respostas diretas das equipes (antes da conversa genérica,
        # senão "quantos planetas..." cai em "quem é você")
        direta, nota = self.buscar_direta(mensagem)
        # mas saudação/piada/tchau curtos são conversa, não busca
        conversa_curta = {"saudacao", "piada", "tchau", "agradecimento", "como_esta"} | \
            {c for c in self.classes if c.startswith("casual_")}
        if direta and not (intencao in conversa_curta and conf >= 0.5 and len(palavras) <= 5):
            resposta, fonte_trecho = self._completar_com_trecho(mensagem, direta["resposta"])
            return {"resposta": resposta, "intencao": intencao,
                    "confianca": nota,
                    "fonte": "equipes de agentes" + (f" + {fonte_trecho}" if fonte_trecho else "")}
        conversa = {"saudacao", "quem_e_voce", "livros_lidos", "piada", "tchau", "agradecimento",
                    "como_esta", "pix_guard", "atualidade_guard", "vender_site", "como_aprende",
                    "escrever_estilo"} | {c for c in self.classes if c.startswith("casual_")}
        if intencao in conversa and conf >= 0.45 and intencao in self.respostas:
            # porta de conteúdo: pergunta com assunto de verdade não vira conversa
            conteudo = self._palavras_conteudo(mensagem)
            if intencao in ("quem_e_voce", "livros_lidos") and len(conteudo) >= 3 \
                    and not ({"voce", "luma", "livros", "livro", "leu", "chatgpt"} & set(palavras)):
                pass  # cai para trecho/não-sei abaixo, sem chutar
            else:
                resposta = random.choice(self.respostas[intencao])
                if intencao == "escrever_estilo":
                    frase = self._frase_estilo()
                    if frase:
                        resposta = resposta.rstrip(":") + f': "{frase}"'
                return {"resposta": resposta,
                        "intencao": intencao, "confianca": round(conf, 3), "fonte": "rede de intenções"}
        # "você leu X?" -> lista real de livros
        if "leu" in palavras or "ler" in palavras:
            liv = self.buscar_livro(mensagem)
            if liv:
                return {"resposta": f"Li sim! \"{liv['titulo']}\", de {liv.get('autor','autor desconhecido')} "
                                     f"({liv.get('idioma','')}), tá na minha lista de {self.stats.get('livros','?')} livros lidos.",
                        "intencao": "livros_lidos", "confianca": 0.95, "fonte": "lista de livros"}
        if intencao and conf >= 0.6 and intencao in self.respostas:
            conteudo = [w for w in norm(mensagem) if w not in STOP and len(w) > 2]
            conhecidos = [w for w in conteudo if w in self.vocab]
            if not conteudo or len(conhecidos) / len(conteudo) >= 0.34:
                return {"resposta": random.choice(self.respostas[intencao]),
                        "intencao": intencao, "confianca": round(conf, 3), "fonte": "rede de intenções"}
        trecho = self.buscar_trecho(mensagem)
        if trecho:
            rotulo = trecho["livro"]
            return {"resposta": f'Achei isto em "{rotulo}": "{trecho["texto"]}"',
                    "intencao": intencao, "confianca": round(conf, 3), "fonte": rotulo}
        # não sabe: admite e, se houver assunto próximo, oferece sem inventar
        sugestao = ""
        conteudo = self._palavras_conteudo(mensagem)
        votos = Counter()
        for w in set(conteudo):
            for i in self._idx.get(w, []):
                votos[i] += 1
        if votos:
            i, _ = votos.most_common(1)[0]
            sugestao = (f" O mais perto que eu sei é: \"{self.diretas[i]['pergunta']}\""
                        " — quer que eu responda isso?")
        return {"resposta": "Isso eu ainda não sei — meu treino é com os livros que li e com o que as equipes "
                            "de agentes me ensinaram, e eu não vou inventar." + sugestao +
                            " Pergunta de outro jeito ou me ensina na aba Ensinar!",
                "intencao": intencao, "confianca": round(conf, 3), "fonte": None}
