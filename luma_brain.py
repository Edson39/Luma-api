"""Cérebro da Luma (leitura): respostas diretas das equipes de agentes +
rede de intenções + busca em trechos (livros e Wikipédia) + lista de livros.
Sem API externa. Lê cerebro.json em modo leitura."""
import json, math, os, random, re, unicodedata
from collections import Counter

STOP = set("a o e de do da dos das em no na nos nas um uma uns umas que se por pelo pela pelos pelas com sem ao aos as os foi era ser sao esta este isso esse essa ele ela eles elas seu sua seus suas ja mais muito como quando onde tambem lhe lhes me te vos eu tu voce voces qual quais quem quanto quanta quantos quantas porque pra para".split())

def norm(s):
    s = unicodedata.normalize("NFD", (s or "").lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.findall(r"[a-z0-9]+", s)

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

    def intencao(self, texto):
        x = [0.0] * len(self.vocab)
        for w in norm(texto):
            if w in self.vocab: x[self.vocab[w]] = 1.0
        if not any(x): return None, 0.0
        h = [math.tanh(self.b1[j] + sum(x[i] * self.W1[i][j] for i in range(len(x)) if x[i]))
             for j in range(len(self.b1))]
        logits = [self.b2[k] + sum(h[j] * self.W2[j][k] for j in range(len(h))) for k in range(len(self.classes))]
        m = max(logits); ex = [math.exp(v - m) for v in logits]; tot = sum(ex)
        probs = [e / tot for e in ex]; k = max(range(len(probs)), key=lambda i: probs[i])
        return self.classes[k], probs[k]

    def buscar_direta(self, texto):
        chave = " ".join(norm(texto))
        if chave in self._exata:
            return self._exata[chave], 1.0
        palavras = [w for w in norm(texto) if w not in STOP and len(w) > 2]
        if not palavras: return None, 0.0
        votos = Counter()
        for w in set(palavras):
            for i in self._idx.get(w, []):
                votos[i] += 1
        if not votos: return None, 0.0
        i, n = votos.most_common(1)[0]
        item = self.diretas[i]
        # exige casar boa parte das palavras de conteúdo da pergunta
        cobertura = n / max(len(set(palavras)), 1)
        pergunta_kw = [w for w in norm(item["pergunta"]) if w not in STOP and len(w) > 2]
        cobertura_p = (len(set(palavras) & set(pergunta_kw)) / max(len(set(pergunta_kw)), 1)) if pergunta_kw else 0
        nota = max(cobertura, cobertura_p)
        if n >= 2 and nota >= 0.34:
            return item, round(nota, 3)
        if n >= 1 and len(set(palavras)) == 1 and cobertura_p >= 0.5:
            return item, round(nota, 3)
        return None, 0.0

    def buscar_livro(self, texto):
        palavras = set(norm(texto)) - STOP
        if not palavras: return None
        melhor, nota = None, 0
        for liv in self.livros:
            titulo = set(norm(liv.get("titulo", ""))) - STOP
            autor = set(norm(liv.get("autor", ""))) - STOP
            n = len(palavras & titulo) * 2 + len(palavras & autor)
            if titulo and palavras >= titulo and n > nota:
                melhor, nota = liv, n
        return melhor

    def buscar_trecho(self, texto):
        palavras = set(norm(texto)) - STOP
        palavras = {w for w in palavras if len(w) > 2}
        if not palavras: return None
        melhor, nota = None, 0
        for t in self.trechos:
            n = len(palavras & set(t.get("kw", [])))
            if n > nota: melhor, nota = t, n
        return melhor if nota >= 2 else None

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

    def responder(self, mensagem):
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
        intencao, conf = self.intencao(mensagem)
        # conversa/intenção forte primeiro (saudação, piada, guardas, livros...)
        conversa = {"saudacao","quem_e_voce","livros_lidos","piada","tchau","agradecimento",
                    "como_esta","pix_guard","atualidade_guard","vender_site","como_aprende",
                    "escrever_estilo"} | {c for c in self.classes if c.startswith("casual_")}
        if intencao in conversa and conf >= 0.45 and intencao in self.respostas:
            return {"resposta": random.choice(self.respostas[intencao]),
                    "intencao": intencao, "confianca": round(conf, 3), "fonte": "rede de intenções"}
        if intencao in ("atualidade_guard","pix_guard") and conf >= 0.35 and intencao in self.respostas:
            return {"resposta": random.choice(self.respostas[intencao]),
                    "intencao": intencao, "confianca": round(conf, 3), "fonte": "rede de intenções"}
        # base de respostas diretas das equipes
        direta, nota = self.buscar_direta(mensagem)
        if direta:
            return {"resposta": direta["resposta"], "intencao": intencao,
                    "confianca": nota, "fonte": "equipes de agentes"}
        # "você leu X?" -> lista real de livros
        if "leu" in norm(mensagem) or "ler" in norm(mensagem):
            liv = self.buscar_livro(mensagem)
            if liv:
                return {"resposta": f"Li sim! \"{liv['titulo']}\", de {liv.get('autor','autor desconhecido')} "
                                     f"({liv.get('idioma','')}), tá na minha lista de {self.stats.get('livros','?')} livros lidos.",
                        "intencao": "livros_lidos", "confianca": 0.95, "fonte": "lista de livros"}
        if intencao and conf >= 0.6 and intencao in self.respostas:
            # porta OOV: se quase nada da pergunta é conhecido, não chuta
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
        return {"resposta": "Isso eu ainda não sei — meu treino é com os livros que li e com o que as equipes "
                            "de agentes me ensinaram. Pergunta de outro jeito ou me ensina na aba Ensinar!",
                "intencao": intencao, "confianca": round(conf, 3), "fonte": None}
