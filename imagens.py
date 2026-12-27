#!/usr/bin/env python3
"""Motor de imagens da Luma — desenho procedural próprio, sem API externa.

Interpreta o pedido em português (cenário, objeto, cor, texto de cartaz) e
desenha uma cena em camadas como SVG: céu em degradê, sol/lua com brilho,
nuvens, montanhas, chão/mar, objeto em destaque com sombra, vinheta e
assinatura. Cada semente gera uma variação diferente.

Honestidade: é desenho vetorial procedural dela — não é DALL-E/Midjourney
nem foto realista. Só biblioteca padrão do Python (roda no Render grátis).
"""
import base64, html, math, random, re, threading, time, unicodedata
import urllib.parse, urllib.request

W, H = 1200, 900

CORES = {
    "vermelho": "#e63946", "vermelha": "#e63946", "azul": "#2a7fff",
    "verde": "#2fbf71", "amarelo": "#ffc93c", "amarela": "#ffc93c",
    "rosa": "#ff6fa5", "roxo": "#8b5cf6", "roxa": "#8b5cf6",
    "laranja": "#ff8c42", "preto": "#23232b", "preta": "#23232b",
    "branco": "#f5f7fa", "branca": "#f5f7fa", "dourado": "#e8b64c",
    "dourada": "#e8b64c", "turquesa": "#2ec4b6", "marrom": "#8a5a3b",
    "cinza": "#8d99ae", "lilás": "#c39bd3", "lilas": "#c39bd3",
}

CENARIOS = [
    ("praia", ["praia", "mar", "oceano", "ilha", "litoral", "areia"]),
    ("sertao", ["sertao", "caatinga", "mandacaru", "nordeste", "cactus", "cacto"]),
    ("cidade", ["cidade", "rua", "predio", "predios", "urbano", "avenida"]),
    ("montanha", ["montanha", "montanhas", "serra", "pico", "neve"]),
    ("floresta", ["floresta", "mata", "selva", "bosque"]),
    ("campo", ["campo", "fazenda", "roca", "grama", "jardim", "parque"]),
]

OBJETOS = [
    ("moto", ["moto", "motocicleta", "grau"]),
    ("carro", ["carro", "automovel", "fusca"]),
    ("casa", ["casa", "casinha", "cabana", "lar"]),
    ("arvore", ["arvore", "ipe", "umbuzeiro"]),
    ("coracao", ["coracao", "amor"]),
    ("pizza", ["pizza"]),
    ("barco", ["barco", "navio", "vela", "jangada"]),
    ("aviao", ["aviao", "aeronave"]),
    ("foguete", ["foguete", "espaco", "astronauta", "planeta"]),
    ("gato", ["gato", "gatinho"]),
    ("cachorro", ["cachorro", "cachorrinho", "cao"]),
    ("flor", ["flor", "flores", "girassol", "rosa "]),
    ("bicicleta", ["bicicleta", "bike"]),
    ("sol", ["sol"]),
    ("lua", ["lua"]),
    ("estrela", ["estrela", "estrelas"]),
]

# céu: (topo, meio, horizonte, cor do astro, é noite)
CEUS = {
    "dia":        ("#2f7fe0", "#7ec3f2", "#dff3ff", "#ffd94d", False),
    "por_do_sol": ("#3b2a6d", "#c94f7c", "#ffb35c", "#ffdf6b", False),
    "amanhecer":  ("#5b7fc4", "#f2a6a0", "#ffe3b3", "#fff0a0", False),
    "noite":      ("#070d2b", "#16255c", "#2c3e70", "#f4f1de", True),
    "sertao":     ("#2e8fd6", "#8fd0f0", "#ffe8bd", "#ffd94d", False),
}


def _sem_acento(s):
    s = unicodedata.normalize("NFD", (s or "").lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn")


def interpretar(prompt):
    """Lê o pedido e devolve o plano da cena."""
    p = " " + _sem_acento(prompt) + " "
    cenario = next((nome for nome, chaves in CENARIOS
                    if any(k in p for k in chaves)), "campo")
    objeto = next((nome for nome, chaves in OBJETOS
                   if any(k in p for k in chaves)), None)
    cor = next((v for k, v in CORES.items() if " " + _sem_acento(k) in p), None)
    if any(k in p for k in ("noite", "noturno", "lua cheia", "estrelado")):
        ceu = "noite"
    elif any(k in p for k in ("por do sol", "entardecer", "sunset", "crepusculo")):
        ceu = "por_do_sol"
    elif any(k in p for k in ("amanhecer", "nascer do sol", "manha")):
        ceu = "amanhecer"
    elif cenario == "sertao":
        ceu = "sertao"
    else:
        ceu = "dia"
    if objeto == "lua":
        ceu = "noite"
    if objeto == "foguete":
        ceu = "noite"
    cartaz = any(k in p for k in ("cartaz", "poster", "logo", "capa", "banner"))
    texto = None
    m = re.search(r'["“\']([^"”\']{1,40})["”\']', prompt or "")
    if m:
        texto = m.group(1).strip()
    elif "meu nome" in p:
        texto = "Edson"
    else:
        m = re.search(r"(?:escrito|com o nome|nome|texto)\s+([A-Za-zÀ-ÿ][\wÀ-ÿ]{0,24}"
                      r"(?:\s+[A-Za-zÀ-ÿ][\wÀ-ÿ]{0,24})?)", prompt or "", re.I)
        if m and _sem_acento(m.group(1)).split()[0] not in (
                "numa", "num", "na", "no", "de", "do", "da", "em", "com"):
            texto = m.group(1).strip(" .!").title()
    if cartaz and not texto:
        texto = "LUMA"
    return {"cenario": cenario, "objeto": objeto, "cor": cor, "ceu": ceu,
            "cartaz": cartaz, "texto": texto}


def _esc(s):
    return html.escape(str(s), quote=True)


class Cena:
    def __init__(self, prompt, seed=None):
        self.prompt = (prompt or "uma paisagem bonita").strip()[:300]
        self.seed = seed if seed is not None else random.randrange(1, 10 ** 9)
        self.r = random.Random(self.seed)
        self.plano = interpretar(self.prompt)
        self.partes = []

    # ---------------------------------------------------------- peças
    def ceu(self):
        topo, meio, horiz, astro, noite = CEUS[self.plano["ceu"]]
        r = self.r
        self.partes.append(f"""
<defs>
 <linearGradient id="ceu" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="{topo}"/><stop offset=".55" stop-color="{meio}"/>
  <stop offset="1" stop-color="{horiz}"/></linearGradient>
 <radialGradient id="brilho"><stop offset="0" stop-color="{astro}" stop-opacity=".85"/>
  <stop offset=".4" stop-color="{astro}" stop-opacity=".35"/>
  <stop offset="1" stop-color="{astro}" stop-opacity="0"/></radialGradient>
 <radialGradient id="vinheta" cx=".5" cy=".45" r=".85">
  <stop offset=".62" stop-color="#000" stop-opacity="0"/>
  <stop offset="1" stop-color="#000" stop-opacity=".28"/></radialGradient>
 <linearGradient id="mar" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="#1b9aaa"/><stop offset="1" stop-color="#0b5e7a"/></linearGradient>
 <linearGradient id="areia" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="#ffe9b8"/><stop offset="1" stop-color="#f2c879"/></linearGradient>
 <linearGradient id="campo" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="#7ed37e"/><stop offset="1" stop-color="#2e7d46"/></linearGradient>
 <linearGradient id="terra" x1="0" y1="0" x2="0" y2="1">
  <stop offset="0" stop-color="#e8b877"/><stop offset="1" stop-color="#b5713d"/></linearGradient>
 <filter id="suave" x="-40%" y="-40%" width="180%" height="180%">
  <feGaussianBlur stdDeviation="10"/></filter>
 <filter id="sombra" x="-40%" y="-40%" width="180%" height="180%">
  <feGaussianBlur stdDeviation="7"/></filter>
</defs>
<rect width="{W}" height="{H}" fill="url(#ceu)"/>""")
        if noite:
            estrelas = []
            for _ in range(150):
                x, y = r.uniform(0, W), r.uniform(0, H * .62)
                estrelas.append(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{r.uniform(.8,2.4):.1f}" '
                                f'fill="#fff" opacity="{r.uniform(.35,1):.2f}"/>')
            self.partes.append("".join(estrelas))
        # astro (sol ou lua) com brilho
        ax = r.uniform(W * .62, W * .84) if self.plano["ceu"] != "por_do_sol" else W * .5
        ay = H * .58 if self.plano["ceu"] == "por_do_sol" else r.uniform(H * .16, H * .3)
        raio = 74 if self.plano["ceu"] == "por_do_sol" else 56
        self.partes.append(f'<circle cx="{ax:.0f}" cy="{ay:.0f}" r="{raio*3.4:.0f}" fill="url(#brilho)"/>')
        if noite:
            self.partes.append(
                f'<circle cx="{ax:.0f}" cy="{ay:.0f}" r="{raio}" fill="{astro}"/>'
                f'<circle cx="{ax-raio*.42:.0f}" cy="{ay-raio*.25:.0f}" r="{raio*.86:.0f}" '
                f'fill="{topo}" opacity=".92"/>')
        else:
            self.partes.append(f'<circle cx="{ax:.0f}" cy="{ay:.0f}" r="{raio}" fill="{astro}"/>')
        self.astro = (ax, ay)
        # nuvens macias
        nuvens = []
        cor_nuvem = "#ffffff" if not noite else "#aebadd"
        for _ in range(r.randint(4, 7)):
            cx, cy, s = r.uniform(60, W - 60), r.uniform(60, H * .34), r.uniform(.7, 1.5)
            op = r.uniform(.5, .92) if not noite else r.uniform(.14, .3)
            bolhas = "".join(
                f'<ellipse cx="{cx+dx*s:.0f}" cy="{cy+dy*s:.0f}" rx="{rx*s:.0f}" ry="{ry*s:.0f}"/>'
                for dx, dy, rx, ry in [(0, 0, 92, 34), (-62, 10, 58, 26), (64, 8, 66, 28),
                                       (-24, -20, 52, 30), (30, -16, 46, 26)])
            nuvens.append(f'<g fill="{cor_nuvem}" opacity="{op:.2f}" filter="url(#suave)">{bolhas}</g>')
        self.partes.append("".join(nuvens))
        # passarinhos
        if not noite:
            aves = []
            for _ in range(r.randint(3, 6)):
                x, y, s = r.uniform(90, W - 90), r.uniform(90, H * .3), r.uniform(9, 16)
                aves.append(f'<path d="M{x-s:.0f} {y:.0f} Q{x-s/2:.0f} {y-s*.7:.0f} {x:.0f} {y:.0f} '
                            f'Q{x+s/2:.0f} {y-s*.7:.0f} {x+s:.0f} {y:.0f}" fill="none" '
                            f'stroke="#243b53" stroke-width="3" stroke-linecap="round" opacity=".65"/>')
            self.partes.append("".join(aves))

    def montanhas(self, base_y, cor, opacidade, altura):
        r = self.r
        pontos, x = [(0, base_y)], 0
        while x < W:
            x += r.uniform(130, 260)
            pontos.append((min(x, W), base_y - r.uniform(altura * .45, altura)))
            x += r.uniform(110, 220)
            pontos.append((min(x, W), base_y - r.uniform(10, altura * .3)))
        d = f"M0 {H} L0 {base_y} " + " ".join(f"L{x:.0f} {y:.0f}" for x, y in pontos) + f" L{W} {H} Z"
        neve = ""
        if self.plano["cenario"] == "montanha":
            for x, y in pontos[1::2]:
                neve += (f'<path d="M{x-34:.0f} {y+44:.0f} L{x:.0f} {y:.0f} L{x+34:.0f} {y+44:.0f} '
                         f'L{x+14:.0f} {y+30:.0f} L{x:.0f} {y+42:.0f} L{x-14:.0f} {y+30:.0f} Z" '
                         f'fill="#ffffff" opacity=".92"/>')
        self.partes.append(f'<path d="{d}" fill="{cor}" opacity="{opacidade}"/>{neve}')

    def arvore(self, x, y, s, cor_folha="#2e8b57"):
        r = self.r
        copas = "".join(
            f'<circle cx="{x+dx*s:.0f}" cy="{y+dy*s:.0f}" r="{rad*s:.0f}" fill="{cor_folha}" '
            f'opacity="{op:.2f}"/>'
            for dx, dy, rad, op in [(0, -150, 78, .95), (-58, -112, 54, .9), (58, -112, 56, .9),
                                    (-30, -182, 50, .85), (34, -180, 48, .85)])
        return (f'<path d="M{x-11*s:.0f} {y:.0f} Q{x-6*s:.0f} {y-80*s:.0f} {x-16*s:.0f} {y-128*s:.0f} '
                f'L{x+16*s:.0f} {y-128*s:.0f} Q{x+6*s:.0f} {y-80*s:.0f} {x+11*s:.0f} {y:.0f} Z" '
                f'fill="#6b4226"/>{copas}')

    def cacto(self, x, y, s):
        return (f'<g fill="#2f8f5b" stroke="#22704a" stroke-width="{3*s:.0f}">'
                f'<rect x="{x-16*s:.0f}" y="{y-190*s:.0f}" width="{32*s:.0f}" height="{190*s:.0f}" rx="{16*s:.0f}"/>'
                f'<path d="M{x-16*s:.0f} {y-120*s:.0f} h{-34*s:.0f} v{-52*s:.0f}" fill="none" '
                f'stroke-width="{24*s:.0f}" stroke-linecap="round"/>'
                f'<path d="M{x+16*s:.0f} {y-96*s:.0f} h{34*s:.0f} v{-64*s:.0f}" fill="none" '
                f'stroke-width="{24*s:.0f}" stroke-linecap="round"/></g>'
                f'<circle cx="{x:.0f}" cy="{y-196*s:.0f}" r="{9*s:.0f}" fill="#ff6fa5"/>')

    def chao(self):
        cenario, r = self.plano["cenario"], self.r
        noite = CEUS[self.plano["ceu"]][4]
        if cenario == "praia":
            self.partes.append(f'<rect y="{H*.58:.0f}" width="{W}" height="{H*.2:.0f}" fill="url(#mar)"/>')
            ondas = []
            for i in range(7):
                y = H * .6 + i * 22
                ondas.append(f'<path d="M-20 {y:.0f} ' + " ".join(
                    f"q60 {-9 if j % 2 else 9} 120 0" for j in range(11)) +
                    f'" fill="none" stroke="#ffffff" stroke-width="3" opacity="{.5-i*.05:.2f}"/>')
            ax, _ = self.astro
            reflexo = "".join(
                f'<rect x="{ax-r.uniform(30,70):.0f}" y="{H*.6+i*20:.0f}" width="{r.uniform(60,140):.0f}" '
                f'height="5" rx="2.5" fill="#ffe9a3" opacity="{.75-i*.09:.2f}"/>' for i in range(7))
            self.partes.append("".join(ondas) + reflexo)
            self.partes.append(
                f'<path d="M0 {H*.78:.0f} Q{W*.5:.0f} {H*.72:.0f} {W} {H*.8:.0f} L{W} {H} L0 {H} Z" '
                f'fill="url(#areia)"/>'
                f'<path d="M0 {H*.78:.0f} Q{W*.5:.0f} {H*.72:.0f} {W} {H*.8:.0f}" fill="none" '
                f'stroke="#ffffff" stroke-width="7" opacity=".8"/>')
            # coqueiro
            x, y = W * .13, H * .92
            folhas = "".join(
                f'<path d="M{x+52:.0f} {y-262:.0f} Q{x+52+dx} {y-262+dy} {x+52+dx*1.9:.0f} {y-262+dy+64:.0f}" '
                f'fill="none" stroke="#2e8b57" stroke-width="13" stroke-linecap="round"/>'
                for dx, dy in [(-95, -38), (-60, -66), (0, -80), (62, -64), (98, -34)])
            self.partes.append(
                f'<path d="M{x:.0f} {y:.0f} Q{x+18:.0f} {y-140:.0f} {x+52:.0f} {y-262:.0f}" fill="none" '
                f'stroke="#8a5a3b" stroke-width="24" stroke-linecap="round"/>{folhas}'
                f'<circle cx="{x+40:.0f}" cy="{y-248:.0f}" r="15" fill="#6b4226"/>'
                f'<circle cx="{x+66:.0f}" cy="{y-244:.0f}" r="13" fill="#6b4226"/>')
            return
        if cenario == "cidade":
            self.partes.append(f'<rect y="{H*.8:.0f}" width="{W}" height="{H*.2:.0f}" fill="#3a4152"/>')
            self.partes.append(f'<rect y="{H*.8:.0f}" width="{W}" height="10" fill="#59637a"/>')
            for i in range(9):
                self.partes.append(f'<rect x="{40+i*135}" y="{H*.9:.0f}" width="72" height="9" '
                                   f'rx="4" fill="#ffd94d" opacity=".85"/>')
            return
        grad = "terra" if cenario == "sertao" else "campo"
        self.montanhas(H * .66, "#5b7fa6" if not noite else "#1d2c52", .55, 210)
        self.montanhas(H * .74, "#3f7d5a" if cenario != "sertao" else "#a9744a", .75, 150)
        self.partes.append(
            f'<path d="M0 {H*.72:.0f} Q{W*.3:.0f} {H*.66:.0f} {W*.55:.0f} {H*.73:.0f} '
            f'T{W} {H*.7:.0f} L{W} {H} L0 {H} Z" fill="url(#{grad})"/>')
        if cenario == "floresta":
            for i in range(16):
                x = 30 + i * (W - 60) / 15 + r.uniform(-16, 16)
                if abs(x - W / 2) < 190:
                    continue
                self.partes.append(self.arvore(x, H * r.uniform(.8, .97), r.uniform(.55, 1.0),
                                               "#1f6b45" if i % 2 else "#2e8b57"))
        elif cenario == "sertao":
            for x, s in [(W * .1, 1.0), (W * .88, 1.25), (W * .76, .7), (W * .22, .62)]:
                self.partes.append(self.cacto(x, H * .94, s))
            pedras = "".join(
                f'<ellipse cx="{r.uniform(30,W-30):.0f}" cy="{r.uniform(H*.84,H*.97):.0f}" '
                f'rx="{r.uniform(16,44):.0f}" ry="{r.uniform(8,18):.0f}" fill="#9c6b4a" opacity=".8"/>'
                for _ in range(9))
            self.partes.append(pedras)
        else:
            flores = "".join(
                f'<circle cx="{r.uniform(20,W-20):.0f}" cy="{r.uniform(H*.8,H*.98):.0f}" '
                f'r="{r.uniform(3,6):.0f}" fill="{r.choice(["#ff6fa5","#ffd94d","#ffffff","#c39bd3"])}" '
                f'opacity=".9"/>' for _ in range(70))
            self.partes.append(flores)
            self.partes.append(self.arvore(W * .1, H * .9, .95))
            self.partes.append(self.arvore(W * .92, H * .92, 1.1))

    def cidade(self):
        r = self.r
        noite = CEUS[self.plano["ceu"]][4]
        for camada, (base, cor, op) in enumerate(
                [(H * .82, "#7d8fb3", .55), (H * .84, "#46536e", .95)]):
            x = -20
            while x < W:
                larg = r.uniform(80, 150)
                alt = r.uniform(180, 430) * (0.75 if camada == 0 else 1.0)
                if camada == 1 and W * .34 < x < W * .62:
                    x += larg + 8
                    continue  # abre espaço pro objeto em destaque
                janelas = ""
                if camada == 1:
                    for jy in range(int(base - alt + 26), int(base - 24), 34):
                        for jx in range(int(x + 14), int(x + larg - 18), 30):
                            acesa = r.random() < (.72 if noite else .25)
                            janelas += (f'<rect x="{jx}" y="{jy}" width="15" height="20" rx="2" '
                                        f'fill="{"#ffd94d" if acesa else "#9fb6d9"}" '
                                        f'opacity="{.95 if acesa else .5}"/>')
                self.partes.append(
                    f'<rect x="{x:.0f}" y="{base-alt:.0f}" width="{larg:.0f}" height="{alt:.0f}" '
                    f'rx="6" fill="{cor}" opacity="{op}"/>{janelas}')
                x += larg + r.uniform(6, 20)

    # ---------------------------------------------------------- objetos
    def sombra(self, cx, cy, rx):
        return (f'<ellipse cx="{cx:.0f}" cy="{cy:.0f}" rx="{rx:.0f}" ry="{rx*.16:.0f}" '
                f'fill="#000" opacity=".3" filter="url(#sombra)"/>')

    def objeto(self):
        nome = self.plano["objeto"]
        if not nome or nome in ("sol", "lua", "estrela"):
            if nome == "estrela":
                self.partes.append(self.estrela(W / 2, H * .42, 150,
                                                self.plano["cor"] or "#ffd94d"))
            return
        cor = self.plano["cor"] or {"moto": "#e63946", "carro": "#2a7fff",
                                    "casa": "#fff3e0", "coracao": "#ff4d6d",
                                    "foguete": "#f5f7fa", "gato": "#3a3a44",
                                    "cachorro": "#c98a4b", "flor": "#ff6fa5",
                                    "bicicleta": "#2ec4b6", "barco": "#8a5a3b",
                                    "aviao": "#f5f7fa", "pizza": "#f4c95d",
                                    "arvore": "#2e8b57"}.get(nome, "#e63946")
        cx, base = W / 2, H * .88
        desenhar = getattr(self, "obj_" + nome, None)
        if desenhar:
            self.partes.append(desenhar(cx, base, cor))

    def estrela(self, cx, cy, r, cor):
        pontos = []
        for i in range(10):
            ang = -math.pi / 2 + i * math.pi / 5
            rad = r if i % 2 == 0 else r * .45
            pontos.append(f"{cx+rad*math.cos(ang):.0f},{cy+rad*math.sin(ang):.0f}")
        return (f'<circle cx="{cx:.0f}" cy="{cy:.0f}" r="{r*1.7:.0f}" fill="url(#brilho)"/>'
                f'<polygon points="{" ".join(pontos)}" fill="{cor}" stroke="#e8a13c" '
                f'stroke-width="6" stroke-linejoin="round"/>')

    def obj_moto(self, cx, base, cor):
        roda = lambda x: (f'<circle cx="{x:.0f}" cy="{base-72:.0f}" r="72" fill="none" '
                          f'stroke="#1c1c22" stroke-width="26"/>'
                          f'<circle cx="{x:.0f}" cy="{base-72:.0f}" r="34" fill="none" '
                          f'stroke="#c7cedb" stroke-width="7"/>'
                          + "".join(f'<line x1="{x:.0f}" y1="{base-72:.0f}" '
                                    f'x2="{x+58*math.cos(a):.0f}" y2="{base-72+58*math.sin(a):.0f}" '
                                    f'stroke="#8d99ae" stroke-width="5"/>'
                                    for a in [i * math.pi / 3 for i in range(6)]))
        return f"""{self.sombra(cx, base+8, 330)}
{roda(cx-215)}{roda(cx+225)}
<path d="M{cx-215:.0f} {base-72:.0f} L{cx-60:.0f} {base-168:.0f} L{cx+120:.0f} {base-178:.0f}
 L{cx+225:.0f} {base-72:.0f}" fill="none" stroke="#2b2b33" stroke-width="17" stroke-linecap="round"/>
<path d="M{cx-150:.0f} {base-196:.0f} Q{cx-40:.0f} {base-268:.0f} {cx+86:.0f} {base-252:.0f}
 Q{cx+196:.0f} {base-238:.0f} {cx+238:.0f} {base-168:.0f} L{cx+150:.0f} {base-128:.0f}
 Q{cx+20:.0f} {base-104:.0f} {cx-96:.0f} {base-128:.0f} Q{cx-168:.0f} {base-150:.0f}
 {cx-150:.0f} {base-196:.0f} Z" fill="{cor}"/>
<path d="M{cx-150:.0f} {base-196:.0f} Q{cx-40:.0f} {base-268:.0f} {cx+86:.0f} {base-252:.0f}
 L{cx+60:.0f} {base-214:.0f} Q{cx-50:.0f} {base-226:.0f} {cx-132:.0f} {base-176:.0f} Z"
 fill="#ffffff" opacity=".28"/>
<path d="M{cx-196:.0f} {base-228:.0f} Q{cx-120:.0f} {base-252:.0f} {cx-40:.0f} {base-244:.0f}
 L{cx-58:.0f} {base-216:.0f} Q{cx-130:.0f} {base-218:.0f} {cx-182:.0f} {base-204:.0f} Z" fill="#23232b"/>
<path d="M{cx+150:.0f} {base-252:.0f} Q{cx+224:.0f} {base-236:.0f} {cx+252:.0f} {base-182:.0f}
 L{cx+196:.0f} {base-196:.0f} Q{cx+172:.0f} {base-228:.0f} {cx+128:.0f} {base-232:.0f} Z"
 fill="#bfe6ff" opacity=".85"/>
<path d="M{cx+196:.0f} {base-238:.0f} l34 -26 M{cx+230:.0f} {base-264:.0f} h-44" stroke="#23232b"
 stroke-width="13" stroke-linecap="round" fill="none"/>
<ellipse cx="{cx+40:.0f}" cy="{base-120:.0f}" rx="86" ry="40" fill="#3a3a44"/>
<circle cx="{cx+40:.0f}" cy="{base-120:.0f}" r="24" fill="#c7cedb"/>
<path d="M{cx-96:.0f} {base-96:.0f} Q{cx-190:.0f} {base-78:.0f} {cx-238:.0f} {base-104:.0f}"
 fill="none" stroke="#c7cedb" stroke-width="17" stroke-linecap="round"/>"""

    def obj_carro(self, cx, base, cor):
        roda = lambda x: (f'<circle cx="{x:.0f}" cy="{base-58:.0f}" r="58" fill="#1c1c22"/>'
                          f'<circle cx="{x:.0f}" cy="{base-58:.0f}" r="30" fill="#c7cedb"/>'
                          f'<circle cx="{x:.0f}" cy="{base-58:.0f}" r="11" fill="#59637a"/>')
        return f"""{self.sombra(cx, base+8, 360)}
<path d="M{cx-340:.0f} {base-58:.0f} Q{cx-352:.0f} {base-150:.0f} {cx-250:.0f} {base-168:.0f}
 L{cx-150:.0f} {base-262:.0f} Q{cx-128:.0f} {base-292:.0f} {cx-70:.0f} {base-294:.0f}
 L{cx+120:.0f} {base-294:.0f} Q{cx+180:.0f} {base-292:.0f} {cx+226:.0f} {base-220:.0f}
 L{cx+310:.0f} {base-186:.0f} Q{cx+356:.0f} {base-168:.0f} {cx+348:.0f} {base-96:.0f}
 Q{cx+344:.0f} {base-58:.0f} {cx+300:.0f} {base-56:.0f} L{cx-290:.0f} {base-56:.0f}
 Q{cx-336:.0f} {base-56:.0f} {cx-340:.0f} {base-58:.0f} Z" fill="{cor}"/>
<path d="M{cx-128:.0f} {base-262:.0f} L{cx-86:.0f} {base-262:.0f} L{cx-86:.0f} {base-186:.0f}
 L{cx-196:.0f} {base-186:.0f} Z M{cx-66:.0f} {base-262:.0f} L{cx+112:.0f} {base-262:.0f}
 Q{cx+156:.0f} {base-260:.0f} {cx+192:.0f} {base-210:.0f} L{cx+204:.0f} {base-186:.0f}
 L{cx-66:.0f} {base-186:.0f} Z" fill="#bfe6ff"/>
<path d="M{cx-340:.0f} {base-118:.0f} L{cx+348:.0f} {base-118:.0f}" stroke="#ffffff"
 stroke-width="7" opacity=".35"/>
<rect x="{cx-52:.0f}" y="{base-168:.0f}" width="46" height="11" rx="5" fill="#23232b" opacity=".65"/>
<ellipse cx="{cx+322:.0f}" cy="{base-140:.0f}" rx="24" ry="14" fill="#ffe9a3"/>
<ellipse cx="{cx-326:.0f}" cy="{base-140:.0f}" rx="17" ry="12" fill="#ff5a5a"/>
{roda(cx-205)}{roda(cx+205)}"""

    def obj_casa(self, cx, base, cor):
        telhado = self.plano["cor"] if self.plano["cor"] not in (None, cor) else "#c9503c"
        return f"""{self.sombra(cx, base+6, 300)}
<rect x="{cx+118:.0f}" y="{base-392:.0f}" width="46" height="110" fill="#9c6b4a"/>
<g fill="#ffffff" opacity=".75" filter="url(#suave)">
 <circle cx="{cx+150:.0f}" cy="{base-424:.0f}" r="24"/><circle cx="{cx+178:.0f}" cy="{base-456:.0f}" r="32"/>
 <circle cx="{cx+216:.0f}" cy="{base-492:.0f}" r="40"/></g>
<rect x="{cx-215:.0f}" y="{base-268:.0f}" width="430" height="268" rx="10" fill="{cor}"/>
<path d="M{cx-262:.0f} {base-252:.0f} L{cx:.0f} {base-428:.0f} L{cx+262:.0f} {base-252:.0f}
 L{cx+216:.0f} {base-252:.0f} L{cx:.0f} {base-382:.0f} L{cx-216:.0f} {base-252:.0f} Z" fill="{telhado}"/>
<rect x="{cx-48:.0f}" y="{base-168:.0f}" width="96" height="168" rx="44" fill="#7a4a2b"/>
<circle cx="{cx+28:.0f}" cy="{base-84:.0f}" r="8" fill="#ffd94d"/>
<g fill="#ffe9a3" stroke="#7a4a2b" stroke-width="7">
 <rect x="{cx-172:.0f}" y="{base-216:.0f}" width="82" height="82" rx="8"/>
 <rect x="{cx+90:.0f}" y="{base-216:.0f}" width="82" height="82" rx="8"/></g>
<path d="M{cx-131:.0f} {base-216:.0f} v82 M{cx-172:.0f} {base-175:.0f} h82
 M{cx+131:.0f} {base-216:.0f} v82 M{cx+90:.0f} {base-175:.0f} h82" stroke="#7a4a2b" stroke-width="6"/>
<path d="M{cx-34:.0f} {base:.0f} L{cx-70:.0f} {H} L{cx+70:.0f} {H} L{cx+34:.0f} {base:.0f} Z"
 fill="#e8dcc3" opacity=".85"/>"""

    def obj_arvore(self, cx, base, cor):
        return self.sombra(cx, base + 6, 240) + self.arvore(cx, base, 2.1, cor)

    def obj_coracao(self, cx, base, cor):
        cy = base - 280
        return f"""{self.sombra(cx, base+4, 210)}
<circle cx="{cx:.0f}" cy="{cy:.0f}" r="330" fill="url(#brilho)"/>
<path d="M{cx:.0f} {cy+210:.0f} C{cx-300:.0f} {cy+30:.0f} {cx-238:.0f} {cy-210:.0f}
 {cx-108:.0f} {cy-210:.0f} C{cx-44:.0f} {cy-210:.0f} {cx:.0f} {cy-158:.0f} {cx:.0f} {cy-118:.0f}
 C{cx:.0f} {cy-158:.0f} {cx+44:.0f} {cy-210:.0f} {cx+108:.0f} {cy-210:.0f}
 C{cx+238:.0f} {cy-210:.0f} {cx+300:.0f} {cy+30:.0f} {cx:.0f} {cy+210:.0f} Z" fill="{cor}"/>
<ellipse cx="{cx-118:.0f}" cy="{cy-104:.0f}" rx="66" ry="40" fill="#ffffff" opacity=".38"
 transform="rotate(-28 {cx-118:.0f} {cy-104:.0f})"/>"""

    def obj_pizza(self, cx, base, cor):
        cy, r = base - 270, 258
        fatias = "".join(
            f'<line x1="{cx:.0f}" y1="{cy:.0f}" x2="{cx+(r-26)*math.cos(a):.0f}" '
            f'y2="{cy+(r-26)*math.sin(a):.0f}" stroke="#d99a3d" stroke-width="7"/>'
            for a in [i * math.pi / 4 for i in range(8)])
        recheio = ""
        for i in range(14):
            a, d = self.r.uniform(0, 6.28), self.r.uniform(40, r - 78)
            x, y = cx + d * math.cos(a), cy + d * math.sin(a)
            recheio += (f'<circle cx="{x:.0f}" cy="{y:.0f}" r="30" fill="#c0392b"/>'
                        f'<circle cx="{x-8:.0f}" cy="{y-8:.0f}" r="9" fill="#e57373" opacity=".8"/>')
        for i in range(16):
            a, d = self.r.uniform(0, 6.28), self.r.uniform(30, r - 66)
            recheio += (f'<ellipse cx="{cx+d*math.cos(a):.0f}" cy="{cy+d*math.sin(a):.0f}" '
                        f'rx="17" ry="10" fill="#2e8b57" transform="rotate({self.r.uniform(0,180):.0f} '
                        f'{cx+d*math.cos(a):.0f} {cy+d*math.sin(a):.0f})"/>')
        return f"""{self.sombra(cx, cy+r+16, 290)}
<circle cx="{cx:.0f}" cy="{cy:.0f}" r="{r}" fill="#e8a94e"/>
<circle cx="{cx:.0f}" cy="{cy:.0f}" r="{r-30}" fill="#f7cf6b"/>
<circle cx="{cx:.0f}" cy="{cy:.0f}" r="{r-30}" fill="#ffdf8e" opacity=".55"/>
{fatias}{recheio}"""

    def obj_barco(self, cx, base, cor):
        y = H * .72 if self.plano["cenario"] == "praia" else base - 120
        return f"""{self.sombra(cx, y+118, 300)}
<path d="M{cx:.0f} {y-330:.0f} L{cx:.0f} {y-30:.0f} L{cx+196:.0f} {y-30:.0f} Z" fill="#ffffff"/>
<path d="M{cx-16:.0f} {y-288:.0f} L{cx-16:.0f} {y-30:.0f} L{cx-158:.0f} {y-30:.0f} Z" fill="#ffe9b8"/>
<rect x="{cx-7:.0f}" y="{y-352:.0f}" width="14" height="330" rx="7" fill="#6b4226"/>
<path d="M{cx:.0f} {y-352:.0f} l74 20 l-74 22 Z" fill="{self.plano['cor'] or '#e63946'}"/>
<path d="M{cx-262:.0f} {y:.0f} L{cx+262:.0f} {y:.0f} L{cx+196:.0f} {y+104:.0f}
 L{cx-196:.0f} {y+104:.0f} Z" fill="{cor}"/>
<rect x="{cx-262:.0f}" y="{y-16:.0f}" width="524" height="24" rx="10" fill="#6b4226"/>
<circle cx="{cx-110:.0f}" cy="{y+48:.0f}" r="19" fill="#ffe9a3" stroke="#6b4226" stroke-width="6"/>
<circle cx="{cx:.0f}" cy="{y+48:.0f}" r="19" fill="#ffe9a3" stroke="#6b4226" stroke-width="6"/>
<circle cx="{cx+110:.0f}" cy="{y+48:.0f}" r="19" fill="#ffe9a3" stroke="#6b4226" stroke-width="6"/>"""

    def obj_aviao(self, cx, base, cor):
        cy = H * .42
        acento = self.plano["cor"] or "#2a7fff"
        return f"""<g transform="rotate(-7 {cx:.0f} {cy:.0f})">
<path d="M{cx-330:.0f} {cy:.0f} Q{cx-330:.0f} {cy-58:.0f} {cx-220:.0f} {cy-62:.0f}
 L{cx+250:.0f} {cy-62:.0f} Q{cx+356:.0f} {cy-58:.0f} {cx+356:.0f} {cy:.0f}
 Q{cx+356:.0f} {cy+58:.0f} {cx+250:.0f} {cy+62:.0f} L{cx-220:.0f} {cy+62:.0f}
 Q{cx-330:.0f} {cy+58:.0f} {cx-330:.0f} {cy:.0f} Z" fill="{cor}"/>
<path d="M{cx-40:.0f} {cy+40:.0f} L{cx-160:.0f} {cy+196:.0f} L{cx-52:.0f} {cy+196:.0f}
 L{cx+86:.0f} {cy+52:.0f} Z" fill="{acento}"/>
<path d="M{cx-300:.0f} {cy-40:.0f} L{cx-384:.0f} {cy-168:.0f} L{cx-308:.0f} {cy-168:.0f}
 L{cx-238:.0f} {cy-52:.0f} Z" fill="{acento}"/>
<path d="M{cx+238:.0f} {cy-58:.0f} Q{cx+330:.0f} {cy-52:.0f} {cx+344:.0f} {cy-14:.0f}
 L{cx+238:.0f} {cy-14:.0f} Z" fill="#243b53"/>
{''.join(f'<circle cx="{cx-210+i*52:.0f}" cy="{cy-14:.0f}" r="14" fill="#9fd8ff"/>' for i in range(8))}
<rect x="{cx-330:.0f}" y="{cy+22:.0f}" width="686" height="15" fill="{acento}" opacity=".8"/></g>"""

    def obj_foguete(self, cx, base, cor):
        cy = H * .46
        acento = self.plano["cor"] or "#e63946"
        return f"""<circle cx="{cx:.0f}" cy="{cy:.0f}" r="360" fill="url(#brilho)"/>
<path d="M{cx:.0f} {cy+300:.0f} Q{cx-56:.0f} {cy+210:.0f} {cx-30:.0f} {cy+150:.0f}
 L{cx+30:.0f} {cy+150:.0f} Q{cx+56:.0f} {cy+210:.0f} {cx:.0f} {cy+300:.0f} Z" fill="#ff8c42"/>
<path d="M{cx:.0f} {cy+238:.0f} Q{cx-30:.0f} {cy+186:.0f} {cx-16:.0f} {cy+150:.0f}
 L{cx+16:.0f} {cy+150:.0f} Q{cx+30:.0f} {cy+186:.0f} {cx:.0f} {cy+238:.0f} Z" fill="#ffd94d"/>
<path d="M{cx-92:.0f} {cy+40:.0f} Q{cx-196:.0f} {cy+150:.0f} {cx-186:.0f} {cy+196:.0f}
 L{cx-84:.0f} {cy+160:.0f} Z M{cx+92:.0f} {cy+40:.0f} Q{cx+196:.0f} {cy+150:.0f}
 {cx+186:.0f} {cy+196:.0f} L{cx+84:.0f} {cy+160:.0f} Z" fill="{acento}"/>
<path d="M{cx:.0f} {cy-300:.0f} Q{cx+104:.0f} {cy-170:.0f} {cx+96:.0f} {cy+20:.0f}
 Q{cx+92:.0f} {cy+128:.0f} {cx+60:.0f} {cy+168:.0f} L{cx-60:.0f} {cy+168:.0f}
 Q{cx-92:.0f} {cy+128:.0f} {cx-96:.0f} {cy+20:.0f} Q{cx-104:.0f} {cy-170:.0f}
 {cx:.0f} {cy-300:.0f} Z" fill="{cor}"/>
<circle cx="{cx:.0f}" cy="{cy-84:.0f}" r="52" fill="#9fd8ff" stroke="#59637a" stroke-width="13"/>
<ellipse cx="{cx-18:.0f}" cy="{cy-104:.0f}" rx="20" ry="12" fill="#ffffff" opacity=".8"
 transform="rotate(-30 {cx-18:.0f} {cy-104:.0f})"/>
<rect x="{cx-72:.0f}" y="{cy+96:.0f}" width="144" height="26" rx="13" fill="{acento}"/>"""

    def _bicho(self, cx, base, cor, gato=True):
        orelhas = (f'<path d="M{cx-96:.0f} {base-356:.0f} L{cx-112:.0f} {base-448:.0f} '
                   f'L{cx-30:.0f} {base-396:.0f} Z M{cx+96:.0f} {base-356:.0f} '
                   f'L{cx+112:.0f} {base-448:.0f} L{cx+30:.0f} {base-396:.0f} Z" fill="{cor}"/>'
                   if gato else
                   f'<ellipse cx="{cx-118:.0f}" cy="{base-322:.0f}" rx="42" ry="96" fill="{cor}" '
                   f'transform="rotate(14 {cx-118:.0f} {base-322:.0f})"/>'
                   f'<ellipse cx="{cx+118:.0f}" cy="{base-322:.0f}" rx="42" ry="96" fill="{cor}" '
                   f'transform="rotate(-14 {cx+118:.0f} {base-322:.0f})"/>')
        rabo = (f'<path d="M{cx+150:.0f} {base-60:.0f} Q{cx+300:.0f} {base-80:.0f} '
                f'{cx+286:.0f} {base-238:.0f}" fill="none" stroke="{cor}" stroke-width="38" '
                f'stroke-linecap="round"/>' if gato else
                f'<path d="M{cx+158:.0f} {base-96:.0f} Q{cx+282:.0f} {base-150:.0f} '
                f'{cx+268:.0f} {base-248:.0f}" fill="none" stroke="{cor}" stroke-width="34" '
                f'stroke-linecap="round"/>')
        bigodes = ""
        if gato:
            bigodes = "".join(
                f'<path d="M{cx+s*36:.0f} {base-282+dy:.0f} L{cx+s*138:.0f} {base-292+dy*2:.0f}" '
                f'stroke="#ffffff" stroke-width="5" stroke-linecap="round" opacity=".85"/>'
                for s in (-1, 1) for dy in (-12, 0, 12))
        return f"""{self.sombra(cx, base+6, 260)}{rabo}
<ellipse cx="{cx:.0f}" cy="{base-110:.0f}" rx="168" ry="122" fill="{cor}"/>
<ellipse cx="{cx-104:.0f}" cy="{base-26:.0f}" rx="62" ry="30" fill="{cor}"/>
<ellipse cx="{cx+104:.0f}" cy="{base-26:.0f}" rx="62" ry="30" fill="{cor}"/>
{orelhas}
<circle cx="{cx:.0f}" cy="{base-316:.0f}" r="118" fill="{cor}"/>
<circle cx="{cx-44:.0f}" cy="{base-330:.0f}" r="15" fill="#1c1c22"/>
<circle cx="{cx+44:.0f}" cy="{base-330:.0f}" r="15" fill="#1c1c22"/>
<circle cx="{cx-39:.0f}" cy="{base-336:.0f}" r="5" fill="#ffffff"/>
<circle cx="{cx+49:.0f}" cy="{base-336:.0f}" r="5" fill="#ffffff"/>
<path d="M{cx-14:.0f} {base-292:.0f} h28 l-14 16 Z" fill="#ff8fab"/>
<path d="M{cx:.0f} {base-276:.0f} q0 16 -20 18 M{cx:.0f} {base-276:.0f} q0 16 20 18"
 fill="none" stroke="#1c1c22" stroke-width="6" stroke-linecap="round"/>
<circle cx="{cx-82:.0f}" cy="{base-286:.0f}" r="19" fill="#ff8fab" opacity=".55"/>
<circle cx="{cx+82:.0f}" cy="{base-286:.0f}" r="19" fill="#ff8fab" opacity=".55"/>{bigodes}"""

    def obj_gato(self, cx, base, cor):
        return self._bicho(cx, base, cor, gato=True)

    def obj_cachorro(self, cx, base, cor):
        return self._bicho(cx, base, cor, gato=False)

    def obj_flor(self, cx, base, cor):
        cy = base - 400
        petalas = ""
        for i in range(8):
            a = i * math.pi / 4
            x, y = cx + 118 * math.cos(a), cy + 118 * math.sin(a)
            petalas += (f'<ellipse cx="{x:.0f}" cy="{y:.0f}" rx="92" ry="54" fill="{cor}" '
                        f'transform="rotate({math.degrees(a):.0f} {x:.0f} {y:.0f})" opacity=".94"/>')
        return f"""{self.sombra(cx, base+6, 190)}
<path d="M{cx:.0f} {base:.0f} Q{cx-14:.0f} {base-190:.0f} {cx:.0f} {cy+60:.0f}" fill="none"
 stroke="#2e8b57" stroke-width="22" stroke-linecap="round"/>
<path d="M{cx-6:.0f} {base-150:.0f} Q{cx-140:.0f} {base-196:.0f} {cx-168:.0f} {base-104:.0f}
 Q{cx-76:.0f} {base-72:.0f} {cx-6:.0f} {base-150:.0f} Z" fill="#2e8b57"/>
<path d="M{cx+6:.0f} {base-104:.0f} Q{cx+140:.0f} {base-150:.0f} {cx+168:.0f} {base-58:.0f}
 Q{cx+76:.0f} {base-26:.0f} {cx+6:.0f} {base-104:.0f} Z" fill="#35a065"/>
{petalas}<circle cx="{cx:.0f}" cy="{cy:.0f}" r="74" fill="#ffd94d"/>
<circle cx="{cx-26:.0f}" cy="{cy-12:.0f}" r="9" fill="#7a4a2b"/>
<circle cx="{cx+26:.0f}" cy="{cy-12:.0f}" r="9" fill="#7a4a2b"/>
<path d="M{cx-28:.0f} {cy+18:.0f} Q{cx:.0f} {cy+44:.0f} {cx+28:.0f} {cy+18:.0f}" fill="none"
 stroke="#7a4a2b" stroke-width="8" stroke-linecap="round"/>"""

    def obj_bicicleta(self, cx, base, cor):
        roda = lambda x: (f'<circle cx="{x:.0f}" cy="{base-84:.0f}" r="84" fill="none" '
                          f'stroke="#23232b" stroke-width="15"/>'
                          + "".join(f'<line x1="{x:.0f}" y1="{base-84:.0f}" '
                                    f'x2="{x+76*math.cos(a):.0f}" y2="{base-84+76*math.sin(a):.0f}" '
                                    f'stroke="#c7cedb" stroke-width="4"/>'
                                    for a in [i * math.pi / 4 for i in range(8)]))
        return f"""{self.sombra(cx, base+8, 300)}
{roda(cx-205)}{roda(cx+215)}
<path d="M{cx-205:.0f} {base-84:.0f} L{cx-66:.0f} {base-252:.0f} L{cx+150:.0f} {base-252:.0f}
 L{cx+215:.0f} {base-84:.0f} L{cx-6:.0f} {base-84:.0f} L{cx-66:.0f} {base-252:.0f}
 M{cx-6:.0f} {base-84:.0f} L{cx+150:.0f} {base-252:.0f}" fill="none" stroke="{cor}"
 stroke-width="17" stroke-linejoin="round" stroke-linecap="round"/>
<circle cx="{cx-6:.0f}" cy="{base-84:.0f}" r="27" fill="none" stroke="#59637a" stroke-width="9"/>
<path d="M{cx-104:.0f} {base-272:.0f} h76" stroke="#23232b" stroke-width="17" stroke-linecap="round"/>
<path d="M{cx+150:.0f} {base-252:.0f} l26 -34 M{cx+176:.0f} {base-286:.0f} q40 -6 44 26"
 fill="none" stroke="#23232b" stroke-width="14" stroke-linecap="round"/>"""

    # ---------------------------------------------------------- montagem
    def render(self):
        self.ceu()
        if self.plano["cenario"] == "cidade":
            self.cidade()
        self.chao()
        self.objeto()
        if self.plano["cartaz"] and self.plano["texto"]:
            texto = self.plano["texto"][:26]
            tam = 118 if len(texto) <= 8 else (84 if len(texto) <= 14 else 58)
            self.partes.append(
                f'<text x="{W/2:.0f}" y="{H*.2:.0f}" text-anchor="middle" '
                f'font-family="Verdana, Arial, sans-serif" font-size="{tam}" font-weight="900" '
                f'letter-spacing="4" fill="#ffffff" stroke="#00000055" stroke-width="2" '
                f'style="paint-order:stroke">{_esc(texto.upper())}</text>')
        self.partes.append(f'<rect width="{W}" height="{H}" fill="url(#vinheta)"/>')
        self.partes.append(
            f'<text x="{W-34}" y="{H-28}" text-anchor="end" '
            f'font-family="Verdana, Arial, sans-serif" font-size="30" font-weight="700" '
            f'fill="#ffffff" opacity=".88" style="paint-order:stroke" '
            f'stroke="#00000066" stroke-width="4">Luma</text>')
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
                f'viewBox="0 0 {W} {H}" role="img" aria-label="{_esc(self.prompt)}">'
                f'<title>{_esc(self.prompt)} — desenho da Luma</title>'
                + "".join(self.partes) + "</svg>")


def gerar_imagem(prompt, seed=None):
    """Desenho procedural da própria Luma (reserva, sempre funciona)."""
    cena = Cena(prompt, seed)
    svg = cena.render()
    return {
        "svg": svg,
        "base64": base64.b64encode(svg.encode("utf-8")).decode(),
        "formato": "svg",
        "largura": W, "altura": H,
        "prompt": cena.prompt,
        "semente": cena.seed,
        "interpretacao": cena.plano,
        "fonte": "desenho procedural da Luma",
        "aviso": ("Desenho procedural criado pela própria Luma (vetor em camadas), "
                  "não é foto realista nem imagem de IA externa."),
    }


# ------------------------------------------------- IA de imagem gratuita
# Pollinations (image.pollinations.ai): serviço público gratuito, sem chave,
# modelo "sana". Limite do plano grátis: 1 imagem a cada 45s por IP — a
# gente respeita esse ritmo e, se estiver no limite ou fora do ar, cai pro
# desenho procedural da Luma. Crédito à fonte vai em toda resposta.
FONTE_IA = "Pollinations.ai (modelo Sana, serviço gratuito externo ligado à Luma)"
_INTERVALO_IA = 46.0
_ultima_ia = [0.0]
_trava_ia = threading.Lock()

# Tradução pt->en por frases/palavras: prompt em inglês rende imagem melhor.
_TRADUCAO = [
    ("por do sol", "sunset"), ("nascer do sol", "sunrise"),
    ("ceu estrelado", "starry sky"), ("lua cheia", "full moon"),
    ("meu nome", "the name Edson"), ("cidade a noite", "city at night"),
    ("a noite", "at night"), ("de noite", "at night"),
    ("sertão", "Brazilian sertao backlands with caatinga cactus"),
    ("sertao", "Brazilian sertao backlands with caatinga cactus"),
    ("praia", "tropical beach"), ("mar", "ocean sea"), ("barco", "small sailboat"),
    ("moto", "motorcycle"), ("carro", "car"), ("casa", "cozy house"),
    ("cidade", "city"), ("montanha", "mountains"), ("floresta", "forest"),
    ("campo", "green countryside field"), ("fazenda", "farm"),
    ("arvore", "big tree"), ("coracao", "glowing heart"), ("pizza", "delicious pizza"),
    ("aviao", "airplane in the sky"), ("foguete", "rocket in space"),
    ("gato", "cute cat"), ("cachorro", "happy dog"), ("flor", "beautiful flower"),
    ("flores", "beautiful flowers"), ("bicicleta", "bicycle"),
    ("sol", "sun"), ("lua", "moon"), ("estrela", "bright star"),
    ("cartaz", "poster"), ("vermelha", "red"), ("vermelho", "red"),
    ("azul", "blue"), ("verde", "green"), ("amarelo", "yellow"),
    ("rosa", "pink"), ("roxo", "purple"), ("laranja", "orange"),
    ("preto", "black"), ("branco", "white"), ("dourado", "golden"),
    ("bonito", "beautiful"), ("bonita", "beautiful"), ("lindo", "beautiful"),
    ("linda", "beautiful"), ("grande", "big"), ("pequeno", "small"),
    ("cavalo", "horse"), ("vaqueiro", "Brazilian cowboy vaqueiro"),
    ("rio", "river"), ("cachoeira", "waterfall"), ("neve", "snow"),
    ("chuva", "rain"), ("fogo", "fire flames"), ("ceu", "sky"),
    ("nuvem", "clouds"), ("nuvens", "clouds"), ("ilha", "island"),
    ("deserto", "desert"), ("jardim", "garden"), ("rua", "street"),
    ("predio", "building"), ("ponte", "bridge"), ("castelo", "castle"),
    ("dragao", "dragon"), ("princesa", "princess"), ("heroi", "hero"),
    ("futebol", "soccer"), ("musica", "music"), ("festa", "party celebration"),
    ("aniversario", "birthday"), ("natal", "Christmas"), ("praca", "town square"),
    ("igreja", "church"), ("escola", "school"), ("crianca", "child"),
    ("homem", "man"), ("mulher", "woman"), ("menino", "boy"), ("menina", "girl"),
    ("passaro", "bird"), ("peixe", "fish"), ("borboleta", "butterfly"),
    ("caminhao", "truck"), ("onibus", "bus"), ("trem", "train"),
    ("computador", "computer"), ("celular", "smartphone"), ("livro", "book"),
    ("cafe", "coffee"), ("bolo", "cake"), ("sorvete", "ice cream"),
]
_REMOVER = re.compile(
    r"\b(cria|criar|crie|desenha|desenhar|desenhe|faz|fazer|faca|gera|gerar|gere|"
    r"monta|montar|pinta|pintar|uma|um|imagem|desenho|foto|arte|ilustracao|de|do|da|"
    r"dos|das|com|pra|para|mim|por favor|quero|me)\b")


def traduzir_prompt(prompt):
    """Pedido em português -> prompt em inglês caprichado pra IA de imagem."""
    plano = interpretar(prompt)
    t = " " + _sem_acento(prompt) + " "
    vistos = set()
    for pt, en in _TRADUCAO:
        chave = _sem_acento(pt)
        if chave in vistos:
            continue
        vistos.add(chave)
        t = re.sub(r"\b" + re.escape(chave) + r"\b", en, t)
    t = _REMOVER.sub(" ", t)
    t = re.sub(r"\b(no|na|nos|nas|num|numa|em|ao|aos|e|o|a|os|as)\b", " ", t)
    t = re.sub(r"\s+", " ", t).strip(" ,.")
    if len(t) < 4:
        t = "beautiful landscape"
    if plano["cartaz"] and plano["texto"]:
        t += (f', poster design with the text "{plano["texto"]}" in bold letters, '
              "graphic design, vibrant colors")
    elif any(k in _sem_acento(prompt) for k in ("desenho", "cartoon", "anime", "ilustra")):
        t += ", digital illustration, vibrant colors, highly detailed"
    else:
        t += ", photorealistic, golden light, highly detailed, sharp focus"
    return t[:400]


def url_imagem_ia(prompt, seed=None, largura=1024, altura=768):
    en = traduzir_prompt(prompt)
    semente = seed if seed is not None else random.randrange(1, 10 ** 9)
    url = ("https://image.pollinations.ai/prompt/" + urllib.parse.quote(en) +
           f"?width={largura}&height={altura}&seed={semente}&safe=true")
    return url, en, semente


def gerar_imagem_ia(prompt, seed=None, esperar=False, timeout=100):
    """Tenta a IA gratuita; devolve dict ou None (limite/falha -> reserva)."""
    with _trava_ia:
        falta = _INTERVALO_IA - (time.time() - _ultima_ia[0])
        if falta > 0:
            if not esperar or falta > 55:
                return None
            time.sleep(falta)
        _ultima_ia[0] = time.time()
    url, en, semente = url_imagem_ia(prompt, seed)
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Luma-API/1.2"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler())
        with opener.open(req, timeout=timeout) as resp:
            dados = resp.read(6 * 1024 * 1024)
            tipo = resp.headers.get_content_type()
    except Exception:
        return None
    if len(dados) < 4000 or not (dados[:2] == b"\xff\xd8" or dados[:4] == b"\x89PNG"):
        return None  # erro/limite do serviço não vira imagem quebrada
    return {
        "base64": base64.b64encode(dados).decode(),
        "formato": "jpeg" if dados[:2] == b"\xff\xd8" else "png",
        "largura": 1024, "altura": 768,
        "prompt": (prompt or "").strip()[:300],
        "prompt_en": en,
        "semente": semente,
        "interpretacao": interpretar(prompt),
        "fonte": FONTE_IA,
        "aviso": ("Imagem gerada por modelo de IA externo gratuito (Pollinations/Sana) "
                  "ligado à Luma — não é modelo próprio dela nem o DALL-E do ChatGPT. "
                  "Qualidade varia e o serviço grátis tem limite de 1 imagem/45s."),
    }


def criar_imagem(prompt, seed=None, esperar=False, forcar_procedural=False):
    """IA gratuita primeiro; desenho procedural da Luma como reserva."""
    if not forcar_procedural:
        img = gerar_imagem_ia(prompt, seed, esperar=esperar)
        if img:
            return img
        reserva = gerar_imagem(prompt, seed)
        reserva["aviso"] += (" (A IA de imagem gratuita estava no limite de "
                             "1 imagem/45s ou fora do ar, então desenhei eu mesma.)")
        return reserva
    return gerar_imagem(prompt, seed)


PEDIDO_IMAGEM = re.compile(
    r"\b(cria|criar|crie|desenha|desenhar|desenhe|faz|fazer|faça|gera|gerar|gere|"
    r"monta|montar|pinta|pintar)\b[^?.!]{0,40}\b(imagem|desenho|foto|cartaz|poster|"
    r"logo|capa|arte|ilustra)", re.I)


def eh_pedido_imagem(texto):
    t = _sem_acento(texto or "")
    if PEDIDO_IMAGEM.search(t):
        return True
    return bool(re.search(r"\b(desenha|desenhe|cria uma imagem|faz uma imagem|"
                          r"gera uma imagem|quero uma imagem|imagem de|desenho de)\b", t))


if __name__ == "__main__":
    import sys
    pedido = " ".join(sys.argv[1:]) or "pôr do sol na praia com um barco"
    img = gerar_imagem(pedido)
    nome = "luma-imagem.svg"
    with open(nome, "w", encoding="utf-8") as f:
        f.write(img["svg"])
    print(nome, img["interpretacao"], "semente", img["semente"])
