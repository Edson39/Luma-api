"""Ferramentas determinísticas da Luma: coisas que ela FAZ de verdade,
sem fingir. Conversões, porcentagem, juros simples, tabuada, senha,
sorteio, data/hora, tradução básica de frases comuns, corretor simples,
resumo de trecho, história/poema dos trigramas, lista de tarefas.
Sem internet: moeda só converte com a taxa que o usuário informar."""
import random, re, secrets, string, unicodedata
from datetime import datetime, timedelta

def _norm(s):
    s = unicodedata.normalize("NFD", (s or "").lower())
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return s

def _num(s):
    return float(str(s).replace(".", "").replace(",", ".")
                 if str(s).count(",") == 1 and str(s).count(".") >= 1
                 else str(s).replace(",", "."))

def _fmt(v):
    if abs(v - round(v)) < 1e-9:
        return f"{int(round(v)):,}".replace(",", ".")
    return f"{v:,.4f}".rstrip("0").rstrip(".").replace(",", "X").replace(".", ",").replace("X", ".")

UNIDADES = {  # unidade -> (fator pra base, base)
    "km": (1000, "m"), "quilometro": (1000, "m"), "quilometros": (1000, "m"),
    "m": (1, "m"), "metro": (1, "m"), "metros": (1, "m"),
    "cm": (0.01, "m"), "centimetro": (0.01, "m"), "centimetros": (0.01, "m"),
    "mm": (0.001, "m"), "milimetro": (0.001, "m"), "milimetros": (0.001, "m"),
    "kg": (1000, "g"), "quilo": (1000, "g"), "quilos": (1000, "g"),
    "g": (1, "g"), "grama": (1, "g"), "gramas": (1, "g"),
    "l": (1000, "ml"), "litro": (1000, "ml"), "litros": (1000, "ml"),
    "ml": (1, "ml"),
    "h": (3600, "s"), "hora": (3600, "s"), "horas": (3600, "s"),
    "min": (60, "s"), "minuto": (60, "s"), "minutos": (60, "s"),
    "s": (1, "s"), "segundo": (1, "s"), "segundos": (1, "s"),
    "dia": (86400, "s"), "dias": (86400, "s"),
    "semana": (604800, "s"), "semanas": (604800, "s"),
    "mb": (1024, "kb"), "gb": (1024 * 1024, "kb"), "kb": (1, "kb"),
}
ALIAS = {"m": "metros", "g": "gramas", "ml": "ml", "s": "segundos", "kb": "KB"}

TRADUCOES = {
    "bom dia": ("good morning", "buenos días"), "boa tarde": ("good afternoon", "buenas tardes"),
    "boa noite": ("good night", "buenas noches"), "obrigado": ("thank you", "gracias"),
    "obrigada": ("thank you", "gracias"), "por favor": ("please", "por favor"),
    "como voce esta": ("how are you?", "¿cómo estás?"), "tudo bem": ("how are you? / all good", "¿todo bien?"),
    "meu nome e": ("my name is", "mi nombre es"), "eu te amo": ("I love you", "te quiero"),
    "ate logo": ("see you later", "hasta luego"), "tchau": ("bye", "adiós"),
    "sim": ("yes", "sí"), "nao": ("no", "no"), "desculpa": ("sorry", "perdón"),
    "quanto custa": ("how much does it cost?", "¿cuánto cuesta?"),
    "onde fica": ("where is", "¿dónde está?"), "eu quero": ("I want", "yo quiero"),
    "agua": ("water", "agua"), "comida": ("food", "comida"), "casa": ("house", "casa"),
    "amigo": ("friend", "amigo"), "familia": ("family", "familia"),
    "trabalho": ("work", "trabajo"), "dinheiro": ("money", "dinero"),
    "feliz aniversario": ("happy birthday", "feliz cumpleaños"),
    "parabens": ("congratulations", "felicidades"), "boa sorte": ("good luck", "buena suerte"),
    "com licenca": ("excuse me", "con permiso"), "de nada": ("you're welcome", "de nada"),
    "eu nao sei": ("I don't know", "no sé"), "onde e o banheiro": ("where is the bathroom?", "¿dónde está el baño?"),
    "quanto e isso": ("how much is this?", "¿cuánto es esto?"), "me ajuda": ("help me", "ayúdame"),
    "estou com fome": ("I am hungry", "tengo hambre"), "estou cansado": ("I am tired", "estoy cansado"),
    "boa viagem": ("have a good trip", "buen viaje"), "feliz natal": ("merry Christmas", "feliz Navidad"),
    "ano novo": ("new year", "año nuevo"), "saude": ("health / bless you", "salud"),
}
ORTOGRAFIA = {
    "voce": "você", "nao": "não", "tambem": "também", "entao": "então",
    "porque": "porque (motivo) / por que (pergunta)", "atravez": "através",
    "concerteza": "com certeza", "de repente": "de repente (separado)",
    "menas": "menos", "seje": "seja", "esteje": "esteja", "houveram": "houve",
    "pra mim fazer": "para eu fazer", "a gente vamos": "a gente vai",
    "excessao": "exceção", "excessão": "exceção", "analise": "análise",
    "historia": "história", "familia": "família", "musica": "música",
    "facil": "fácil", "dificil": "difícil", "util": "útil", "possivel": "possível",
    "ja": "já", "so": "só", "ate": "até", "tres": "três", "mes": "mês",
    "portugues": "português", "ingles": "inglês", "obrigado": "obrigado (homem) / obrigada (mulher)",
    "agente": "a gente (nós) / agente (pessoa)", "mas": "mas (porém) / mais (quantidade)",
    "mau": "mau (ruim) / mal (contrário de bem)", "onde": "onde (lugar fixo) / aonde (movimento)",
}
DIAS = ["segunda-feira", "terça-feira", "quarta-feira", "quinta-feira",
        "sexta-feira", "sábado", "domingo"]
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
         "agosto", "setembro", "outubro", "novembro", "dezembro"]

def _agora():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/Sao_Paulo"))
    except Exception:
        return datetime.utcnow() - timedelta(hours=3)

def _gerar_texto(trigramas, inicio, n_palavras=60):
    if not trigramas:
        return None
    chaves = [k for k in trigramas if k.split()[0] == inicio] or list(trigramas)
    chave = random.choice(chaves)
    palavras = chave.split()
    for _ in range(n_palavras):
        opcoes = trigramas.get(" ".join(palavras[-2:]))
        if not opcoes:
            break
        prox = random.choices([o[0] for o in opcoes], weights=[o[1] for o in opcoes])[0]
        palavras.append(prox)
        if len(palavras) > 25 and prox in ("fim",):
            break
    texto = " ".join(palavras)
    return texto[:1].upper() + texto[1:] + "."

def ferramenta(texto, trigramas=None, buscar_trecho=None):
    """Retorna resposta (str) se alguma ferramenta casar, senão None."""
    t = _norm(texto).strip()
    # --- data / hora / dia da semana ---
    if re.search(r"\b(que dia (e|eh) hoje|dia da semana|data de hoje|que horas|hora agora|horario agora)\b", t):
        a = _agora()
        return (f"Hoje é {DIAS[a.weekday()]}, {a.day} de {MESES[a.month-1]} de {a.year}, "
                f"e agora são {a.hour:02d}:{a.minute:02d} (horário de Brasília).")
    m = re.search(r"daqui a (\d+) dias? (que dia|vai ser|cai)", t)
    if m:
        a = _agora() + timedelta(days=int(m.group(1)))
        return f"Daqui a {m.group(1)} dias vai ser {DIAS[a.weekday()]}, {a.day} de {MESES[a.month-1]} de {a.year}."
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4}) (cai|e|eh|foi) (em )?que dia", t)
    if m:
        try:
            d = datetime(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            return f"{m.group(1)}/{m.group(2)}/{m.group(3)} cai numa {DIAS[d.weekday()]}."
        except ValueError:
            return "Essa data não existe no calendário, confere aí!"
    # --- senha ---
    if re.search(r"\b(gera|cria|faz|me da).{0,20}senha\b|\bsenha (forte|aleatoria)\b", t):
        n = 16
        mn = re.search(r"(\d{1,2}) (caracteres|letras|digitos)", t)
        if mn:
            n = max(8, min(64, int(mn.group(1))))
        alfabeto = string.ascii_letters + string.digits + "!@#$%&*"
        senha = "".join(secrets.choice(alfabeto) for _ in range(n))
        return f"Senha gerada ({n} caracteres): {senha}\nGuarda num lugar seguro e não manda pra ninguém!"
    # --- sorteio / aleatório ---
    m = re.search(r"(sorteia|escolhe|numero aleatorio|aleatorio).{0,30}?(\d+)\s*(a|ate|e|-)\s*(\d+)", t)
    if m:
        a, b = sorted((int(m.group(2)), int(m.group(4))))
        return f"Sorteado entre {a} e {b}: {random.randint(a, b)} 🎲"
    if re.search(r"\b(cara ou coroa|joga a moeda)\b", t):
        return f"Deu {random.choice(['cara', 'coroa'])}! 🪙"
    if re.search(r"\b(rola|joga).{0,10}dado\b", t):
        return f"O dado caiu no {random.randint(1, 6)} 🎲"
    # --- tabuada ---
    m = re.search(r"tabuada (do|da|de) (\d+)", t)
    if m:
        n = int(m.group(2))
        return f"Tabuada do {n}:\n" + "\n".join(f"{n} × {i} = {n*i}" for i in range(1, 11))
    # --- porcentagem ---
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*%\s*de\s*(\d+(?:[.,]\d+)?)", t)
    if m:
        p, v = _num(m.group(1)), _num(m.group(2))
        return f"{_fmt(p)}% de {_fmt(v)} = {_fmt(v * p / 100)}."
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(com|mais)\s*(\d+(?:[.,]\d+)?)\s*%\s*(de )?(desconto|aumento|juros)?", t)
    if m and m.group(5):
        v, p = _num(m.group(1)), _num(m.group(3))
        if m.group(5) == "desconto":
            return f"{_fmt(v)} com {_fmt(p)}% de desconto = {_fmt(v * (1 - p/100))} (desconto de {_fmt(v*p/100)})."
        return f"{_fmt(v)} com {_fmt(p)}% de {m.group(5)} = {_fmt(v * (1 + p/100))}."
    # --- juros simples ---
    m = re.search(r"juros.{0,40}?(\d+(?:[.,]\d+)?).{0,30}?(\d+(?:[.,]\d+)?)\s*%.{0,20}?(\d+)\s*(meses|anos|mes|ano)", t)
    if m:
        capital, taxa, tempo = _num(m.group(1)), _num(m.group(2)), int(m.group(3))
        meses = tempo * 12 if m.group(4).startswith("ano") else tempo
        juros = capital * taxa / 100 * meses
        return (f"Juros simples: {_fmt(capital)} a {_fmt(taxa)}% ao mês por {meses} meses "
                f"rende {_fmt(juros)} de juros. Total: {_fmt(capital + juros)}.")
    # --- conversão de unidades ---
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*([a-z]+)\s+(em|para|pra|equivale a|e quantos?|sao quantos?)\s+([a-z]+)", t)
    if m and m.group(2) in UNIDADES and m.group(4) in UNIDADES:
        v = _num(m.group(1)); f1, b1 = UNIDADES[m.group(2)]; f2, b2 = UNIDADES[m.group(4)]
        if b1 == b2:
            return f"{_fmt(v)} {m.group(2)} = {_fmt(v * f1 / f2)} {m.group(4)}."
        return "Essas unidades são de coisas diferentes, não dá pra converter uma na outra."
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(graus\s*)?(celsius|centigrados|c)\s+(em|para|pra)\s+(fahrenheit|f)\b", t)
    if m:
        v = _num(m.group(1))
        return f"{_fmt(v)}°C = {_fmt(v * 9/5 + 32)}°F."
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(graus\s*)?(fahrenheit|f)\s+(em|para|pra)\s+(celsius|centigrados|c)\b", t)
    if m:
        v = _num(m.group(1))
        return f"{_fmt(v)}°F = {_fmt((v - 32) * 5/9)}°C."
    # --- moeda (sem cotação ao vivo: usa taxa informada) ---
    if re.search(r"\b(dolar|dolares|euro|euros|real|reais)\b", t) and re.search(r"\b(converte|quanto|vale|em|taxa)\b", t):
        m = re.search(r"(\d+(?:[.,]\d+)?)\s*(dolares|dolar|euros|euro|reais|real).{0,40}?taxa\s*(de\s*)?(\d+(?:[.,]\d+)?)", t)
        if m:
            v, taxa = _num(m.group(1)), _num(m.group(4))
            if m.group(2).startswith(("dolar", "euro")):
                return f"{_fmt(v)} × taxa {_fmt(taxa)} = R$ {_fmt(v * taxa)}. (Usei a taxa que você passou; não tenho cotação ao vivo.)"
            return f"R$ {_fmt(v)} ÷ taxa {_fmt(taxa)} = {_fmt(v / taxa)}. (Usei a taxa que você passou; não tenho cotação ao vivo.)"
        return ("Não tenho cotação ao vivo da moeda. Me passa a taxa que eu converto na hora: "
                "ex.: \"100 dólares com taxa 5,40\".")
    # --- tradução básica ---
    m = re.search(r"(como (se )?(fala|diz)|traduz|traduza)\s+['\"]?([^'\"?]+?)['\"]?\s+(em|para|pra)\s+(ingles|espanhol)", t)
    if m:
        frase = m.group(4).strip(" '\".,")
        if frase in TRADUCOES:
            en, es = TRADUCOES[frase]
            alvo = en if m.group(6) == "ingles" else es
            return f"\"{frase}\" em {m.group(6)} é \"{alvo}\"."
        return ("Essa frase eu ainda não sei traduzir — meu dicionário é básico, de frases comuns. "
                "Tenta \"bom dia\", \"obrigado\", \"quanto custa\"...")
    # --- corretor simples ---
    m = re.search(r"(como (se )?escreve|esta certo|tá certo|ta certo|corrige)\s+\"?([^\"?]+)\"?", t)
    if m:
        palavra = m.group(3).strip()
        if palavra in ORTOGRAFIA:
            return f"O certo é: {ORTOGRAFIA[palavra]}."
        return f"\"{palavra}\" não está na minha listinha de erros comuns — pode estar certo, mas confere num dicionário pra garantir."
    # --- resumo de trecho dos livros ---
    m = re.search(r"(resume|resumo|resumir).{0,30}?(?:de|sobre|do livro|da obra)\s+(.+)", t)
    if m and buscar_trecho:
        trecho = buscar_trecho(m.group(2))
        if trecho:
            frases = re.split(r"(?<=[.!?])\s+", trecho["texto"])
            resumo = " ".join(frases[:2])
            return f"Resumo do trecho que achei em \"{trecho['livro']}\": {resumo}"
        return "Não achei trecho disso nos livros que li pra resumir."
    # --- história / poema dos trigramas ---
    if re.search(r"\b(inventa|cria|conta|faz).{0,20}(historia|conto)\b", t):
        historia = _gerar_texto(trigramas, random.choice(["era", "o", "a", "um", "na"]), 70)
        if historia:
            return f"Inventei com as palavras dos livros que li:\n{historia}"
    if re.search(r"\b(inventa|cria|faz|escreve).{0,20}(poema|poesia|verso)\b", t):
        versos = [_gerar_texto(trigramas, random.choice(["o", "a", "meu", "minha", "no"]), 9)
                  for _ in range(4)]
        versos = [v for v in versos if v]
        if versos:
            return "Um poeminha com as palavras dos livros que li:\n" + "\n".join(versos)
    # --- lista de tarefas ---
    if re.search(r"\b(organiza|monta|faz).{0,20}lista\b", t) and (":" in texto or "," in texto):
        resto = texto.split(":", 1)[1] if ":" in texto else texto
        itens = [i.strip(" .-") for i in re.split(r",| e ", resto) if len(i.strip()) > 2]
        if len(itens) >= 2:
            return "Sua lista organizada:\n" + "\n".join(f"☐ {i}" for i in itens[:30])
    # --- o que ela faz ---
    if re.search(r"\b(o que voce (sabe|consegue) fazer|quais (sao )?suas (funcoes|capacidades|ferramentas)|voce faz tudo)\b", t):
        return ("Faço bastante coisa de verdade: conto o que aprendi nos livros e com os agentes, "
                "faço contas, porcentagem e juros simples, converto unidades, digo data/hora, "
                "gero senha, sorteio número, traduzo frases comuns, corrijo ortografia comum, "
                "resumo trechos dos livros, invento história/poema com as palavras que li, "
                "explico linguagens de programação e organizo listas. "
                "O que eu não faço: não sou o ChatGPT, não navego na internet sozinha, "
                "não tenho cotação/notícia ao vivo e não crio linguagem de programação.")
    return None
