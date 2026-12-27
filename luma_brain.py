"""Cérebro da Luma (leitura): rede de intenções + busca em trechos dos livros.
Sem API externa. Lê cerebro.json em modo leitura."""
import json, math, os, random, re, unicodedata

def norm(s):
    s = unicodedata.normalize("NFD", s.lower())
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
            # cerebro.json dividido em partes (limite de upload do GitHub)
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
        r = d["rede"]; self.vocab = {w: i for i, w in enumerate(r["vocab"])}
        self.classes, self.W1, self.b1, self.W2, self.b2 = r["classes"], r["W1"], r["b1"], r["W2"], r["b2"]
        self.trigramas = d.get("trigramas", {})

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

    def buscar_trecho(self, texto):
        palavras = set(norm(texto)) - {"o","a","de","que","e","do","da","em","um","uma","quem","qual","como","me","fala","sobre"}
        if not palavras: return None
        melhor, nota = None, 0
        for t in self.trechos:
            n = len(palavras & set(t.get("kw", [])))
            if n > nota: melhor, nota = t, n
        return melhor if nota >= 2 else None

    def responder(self, mensagem):
        intencao, conf = self.intencao(mensagem)
        if intencao and conf >= 0.55 and intencao in self.respostas:
            return {"resposta": random.choice(self.respostas[intencao]),
                    "intencao": intencao, "confianca": round(conf, 3), "fonte": "rede de intenções"}
        trecho = self.buscar_trecho(mensagem)
        if trecho:
            return {"resposta": f'Nos livros que li, achei isto em "{trecho["livro"]}": "{trecho["texto"]}"',
                    "intencao": intencao, "confianca": round(conf, 3), "fonte": trecho["livro"]}
        return {"resposta": "Isso eu ainda não sei — meu treino é com livros clássicos de domínio público. "
                            "Pergunta de um livro, autor ou personagem que eu li!",
                "intencao": intencao, "confianca": round(conf, 3), "fonte": None}
