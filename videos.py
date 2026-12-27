#!/usr/bin/env python3
"""Motor de vídeos da Luma.

Dois caminhos, sempre honestos na resposta ("fonte"/"aviso"):

1. IA de vídeo externa (Pollinations, modelos tipo wan/veo): hoje o serviço
   EXIGE chave (testado em 2026-12-27: sem chave responde HTTP 401). Se a
   variável de ambiente POLLINATIONS_API_KEY existir (chave gratuita criada
   pelo dono em enter.pollinations.ai), a Luma tenta gerar o vídeo lá.
2. Animação própria da Luma (reserva que funciona sempre): ela gera a
   imagem (IA gratuita de imagem ou desenho procedural dela) e ANIMA de
   verdade — parallax com profundidade real estimada por Depth Anything
   V2 Small (parallax_real.py; sem o modelo/onnxruntime cai pra heurística
   própria), partículas de luz, legenda com o pedido e assinatura. Se a
   imagem cair no desenho
   dela, a cena é desenhada quadro a quadro com elementos se mexendo
   (sol subindo, nuvens andando, mar ondulando, moto atravessando a tela).

Saída: MP4 (H.264) codificado com ffmpeg (do sistema ou do pacote
imageio-ffmpeg). Sem ffmpeg/Pillow, devolve GIF animado ou SVG animado —
nunca vídeo quebrado. Não é Sora nem o vídeo do ChatGPT.
"""
import base64, io, math, os, random, re, shutil, subprocess, tempfile, threading, time
import urllib.parse, urllib.request

from imagens import (criar_imagem, interpretar, traduzir_prompt, _sem_acento, CEUS)

W, H, FPS = 768, 576, 24  # leve pro Render grátis (512 MB), 24fps = cinema
FONTE_IA_VIDEO = "Pollinations.ai (modelo de vídeo externo ligado à Luma)"
FONTE_ANIMACAO = "animação da própria Luma (imagem animada por ela)"
BASE = os.path.dirname(os.path.abspath(__file__))
# Um vídeo por vez: no Render grátis (512 MB) dois renders juntos estouram
# a memória. Quem chegar depois espera na fila (a requisição fica aberta).
_TRAVA_VIDEO = threading.Lock()


def eh_pedido_video(texto):
    t = _sem_acento(texto or "")
    if re.search(r"\b(video|filme|animacao|clipe)\b", t) and re.search(
            r"\b(cria|criar|crie|faz|fazer|faca|gera|gerar|gere|monta|montar|"
            r"anima|animar|quero|produz|grava)\b", t):
        return True
    return bool(re.search(r"\b(cria um video|faz um video|gera um video|"
                          r"quero um video|video de|anima essa|anima a imagem)\b", t))


# ------------------------------------------------------- IA de vídeo externa
def gerar_video_ia(prompt, duracao=4, timeout=240):
    """Pollinations vídeo: só com chave do dono no ambiente. None = reserva."""
    chave = os.environ.get("POLLINATIONS_API_KEY", "").strip()
    if not chave:
        return None
    en = traduzir_prompt(prompt).replace(
        "photorealistic, golden light, highly detailed, sharp focus",
        "cinematic motion, smooth camera movement, highly detailed")
    url = ("https://gen.pollinations.ai/video/" + urllib.parse.quote(en) +
           f"?model=wan-fast&duration={max(2, min(int(duracao), 8))}&aspectRatio=4:3")
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "Luma-API/2.0", "Authorization": "Bearer " + chave})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler())
        with opener.open(req, timeout=timeout) as resp:
            dados = resp.read(30 * 1024 * 1024)
    except Exception:
        return None
    if len(dados) < 20000 or dados[4:8] != b"ftyp":
        return None
    return {
        "base64": base64.b64encode(dados).decode(), "formato": "mp4",
        "largura": W, "altura": H, "duracao_seg": int(duracao),
        "prompt": (prompt or "").strip()[:300], "prompt_en": en,
        "fonte": FONTE_IA_VIDEO,
        "aviso": ("Vídeo gerado por modelo de IA externo (Pollinations) ligado "
                  "à Luma — não é modelo próprio dela nem o Sora/ChatGPT."),
    }


# ------------------------------------------------------------------ utilidades
def _ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _fonte(tamanho, negrito=True):
    from PIL import ImageFont
    nomes = (["DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf"] if negrito
             else ["DejaVuSans.ttf", "LiberationSans-Regular.ttf"])
    for base in ("/usr/share/fonts/truetype/dejavu/", "/usr/share/fonts/truetype/liberation/"):
        for n in nomes:
            if os.path.exists(base + n):
                return ImageFont.truetype(base + n, tamanho)
    return ImageFont.load_default()


def _hex(cor):
    cor = cor.lstrip("#")
    return tuple(int(cor[i:i + 2], 16) for i in (0, 2, 4))


def _mistura(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _ceu(desenho_img, ceu):
    from PIL import ImageDraw
    topo, meio, horizonte = (_hex(CEUS[ceu][0]), _hex(CEUS[ceu][1]), _hex(CEUS[ceu][2]))
    d = ImageDraw.Draw(desenho_img)
    for y in range(H):
        t = y / H
        cor = _mistura(topo, meio, t * 2) if t < 0.5 else _mistura(meio, horizonte, (t - 0.5) * 2)
        d.line([(0, y), (W, y)], fill=cor)
    return d


def _texto_legenda(prompt):
    texto = (prompt or "").strip()
    texto = re.sub(r"^(cria|faz|gera|monta|anima)\s+(um\s+)?(vídeo|video|filme|clipe)\s+(de\s+|da\s+|do\s+)?",
                   "", texto, flags=re.I).strip(" .") or "Vídeo da Luma"
    return texto[0].upper() + texto[1:]


def _legenda(img, prompt, progresso):
    """Barra inferior com o pedido + assinatura, entrando suave."""
    from PIL import Image, ImageDraw
    texto = _texto_legenda(prompt)
    alfa = int(190 * min(1.0, progresso * 4))
    camada = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(camada)
    d.rectangle([0, H - 92, W, H], fill=(8, 10, 24, alfa))
    tamanho = 34
    f = _fonte(tamanho)
    while d.textlength(texto, font=f) > W - 220 and tamanho > 20:
        tamanho -= 2
        f = _fonte(tamanho)
    while d.textlength(texto, font=f) > W - 220 and len(texto) > 10:
        texto = texto[:-2]
    d.text((36, H - 66), texto, font=f, fill=(255, 255, 255, 255))
    d.text((W - 150, H - 58), "▶ Luma", font=_fonte(28), fill=(255, 210, 90, 255))
    img.paste(Image.alpha_composite(img.convert("RGBA"), camada).convert("RGB"), (0, 0))


def _particulas(d, rng, t, n=26):
    for i in range(n):
        x = (rng.random() * W + t * (18 + i * 3)) % W
        y = (rng.random() * H * 0.8 + math.sin(t * 2 + i) * 14) % H
        r = 1.5 + (i % 3)
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 240, 190))


# ------------------------------------------- cena desenhada e animada por ela
def _quadro_desenho(plano, rng, t, progresso):
    """Um quadro da cena procedural com tudo se mexendo. t em segundos."""
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (W, H))
    d = _ceu(img, plano["ceu"])
    noite = CEUS[plano["ceu"]][4]
    # estrelas piscando / sol subindo devagar
    if noite:
        for i in range(90):
            x, y = rng.random() * W, rng.random() * H * 0.55
            brilho = 150 + int(105 * abs(math.sin(t * 1.7 + i)))
            d.ellipse([x, y, x + 3, y + 3], fill=(brilho, brilho, 230))
        mx, my = W * 0.78, H * 0.2 - progresso * 26
        d.ellipse([mx - 46, my - 46, mx + 46, my + 46], fill=(244, 241, 222))
        d.ellipse([mx - 20, my - 58, mx + 58, my + 34], fill=_hex(CEUS[plano["ceu"]][1]))
    else:
        sx, sy = W * (0.2 + progresso * 0.16), H * (0.34 - progresso * 0.17)
        for r, cor in ((92, (255, 236, 160)), (66, (255, 224, 110)), (48, (255, 212, 77))):
            d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=cor)
    # nuvens andando
    for i in range(5):
        cx = ((rng.random() * (W + 320) + t * (26 + i * 9)) % (W + 320)) - 160
        cy = 56 + i * 44 + math.sin(t + i) * 6
        cor = (240, 246, 255) if not noite else (70, 84, 130)
        for dx, dy, r in ((0, 0, 42), (44, 8, 34), (-46, 10, 30), (8, -18, 30)):
            d.ellipse([cx + dx - r, cy + dy - r * 0.62, cx + dx + r, cy + dy + r * 0.62], fill=cor)
    # montanhas / prédios ao fundo (parallax lento)
    fundo = plano["cenario"]
    desloc = progresso * 46
    if fundo == "cidade":
        for i in range(9):
            bx = i * 128 - desloc
            bh = 190 + (i * 67) % 210
            d.rectangle([bx, H * 0.72 - bh, bx + 104, H * 0.72], fill=(38, 44, 78))
            for wy in range(int(H * 0.72 - bh) + 18, int(H * 0.72) - 16, 34):
                for wx in range(int(bx) + 14, int(bx) + 92, 28):
                    acesa = (int(wx * 7 + wy * 13) % 5) != 0
                    d.rectangle([wx, wy, wx + 13, wy + 17],
                                fill=(255, 214, 110) if acesa else (24, 30, 58))
    else:
        for camada, cor, alt in ((0, (96, 120, 170), 0.52), (1, (70, 100, 140), 0.62)):
            pontos = []
            for x in range(-40, W + 60, 40):
                y = H * alt - abs(math.sin((x + desloc * (camada + 1) * 0.6) / 190.0 + camada * 2)) * 130
                pontos.append((x, y))
            d.polygon(pontos + [(W + 40, H), (-40, H)], fill=cor)
    # chão / mar
    if fundo == "praia":
        d.rectangle([0, H * 0.66, W, H * 0.88], fill=(24, 122, 184))
        for i in range(4):
            y = H * (0.69 + i * 0.045) + math.sin(t * 2.2 + i) * 4
            for x in range(0, W, 64):
                ox = (x + t * 42) % (W + 64) - 32
                d.arc([ox, y, ox + 44, y + 16], 0, 180, fill=(190, 230, 255), width=3)
        d.rectangle([0, H * 0.88, W, H], fill=(240, 214, 160))
    elif fundo == "sertao":
        d.rectangle([0, H * 0.72, W, H], fill=(196, 132, 74))
        d.polygon([(0, H), (W * 0.42, H * 0.74), (W * 0.58, H * 0.74), (W, H)], fill=(150, 96, 58))
        for i in range(6):  # mandacarus passando (parallax)
            cx = ((i * 260 - progresso * 420) % (W + 200)) - 100
            cy = H * 0.78
            d.rounded_rectangle([cx - 9, cy - 96, cx + 9, cy], 9, fill=(46, 130, 74))
            d.rounded_rectangle([cx - 40, cy - 74, cx - 24, cy - 30], 8, fill=(46, 130, 74))
            d.rounded_rectangle([cx + 24, cy - 84, cx + 40, cy - 38], 8, fill=(46, 130, 74))
            d.rectangle([cx - 40, cy - 40, cx, cy - 28], fill=(46, 130, 74))
            d.rectangle([cx, cy - 48, cx + 40, cy - 36], fill=(46, 130, 74))
    else:
        d.rectangle([0, H * 0.72, W, H], fill=(62, 150, 84) if fundo != "montanha" else (120, 140, 120))
        for i in range(26):  # matinhos balançando
            gx = rng.random() * W
            bal = math.sin(t * 3 + i) * 5
            d.line([(gx, H * 0.94), (gx + bal, H * 0.94 - 26)], fill=(40, 120, 64), width=4)
    # objeto em destaque se mexendo
    objeto = plano.get("objeto")
    cor_obj = _hex(plano["cor"]) if plano.get("cor") else (230, 57, 70)
    if objeto == "moto":
        mx = -180 + progresso * (W + 360)
        my = H * 0.8 + math.sin(t * 14) * 3
        for wx in (mx - 74, mx + 78):  # rodas girando
            d.ellipse([wx - 40, my - 40, wx + 40, my + 40], outline=(24, 24, 30), width=13)
            for a in range(0, 360, 60):
                ang = math.radians(a + t * 420)
                d.line([(wx, my), (wx + 34 * math.cos(ang), my + 34 * math.sin(ang))],
                       fill=(200, 205, 215), width=4)
        d.line([(mx - 74, my), (mx - 6, my - 58), (mx + 78, my)], fill=cor_obj, width=17)
        d.line([(mx - 6, my - 58), (mx + 46, my - 66), (mx + 78, my)], fill=cor_obj, width=15)
        d.line([(mx - 44, my - 72), (mx + 8, my - 76)], fill=(24, 24, 30), width=13)  # banco
        d.line([(mx + 52, my - 96), (mx + 78, my)], fill=(24, 24, 30), width=10)      # guidão
        # piloto
        d.ellipse([mx - 2, my - 152, mx + 40, my - 110], fill=(255, 205, 90))          # capacete
        d.line([(mx + 14, my - 112), (mx - 16, my - 66)], fill=(32, 48, 96), width=19)  # tronco
        d.line([(mx + 8, my - 104), (mx + 54, my - 92)], fill=(32, 48, 96), width=12)   # braço
        d.line([(mx - 16, my - 66), (mx + 22, my - 34)], fill=(24, 28, 44), width=14)   # perna
        for i in range(7):  # poeira atrás
            px = mx - 130 - i * 26 - (t * 90 % 26)
            py = my + 22 - i * 5 + math.sin(t * 6 + i) * 6
            r = 9 + i * 4
            d.ellipse([px - r, py - r, px + r, py + r], fill=(216, 178, 132))
    elif objeto in ("barco",):
        bx = W * (0.3 + progresso * 0.4)
        by = H * 0.76 + math.sin(t * 2.4) * 9
        d.polygon([(bx - 92, by), (bx + 92, by), (bx + 58, by + 42), (bx - 58, by + 42)], fill=(138, 90, 59))
        d.line([(bx, by), (bx, by - 150)], fill=(90, 60, 36), width=8)
        d.polygon([(bx + 8, by - 146), (bx + 8, by - 16), (bx + 84, by - 16)], fill=(250, 250, 246))
        d.polygon([(bx - 8, by - 130), (bx - 8, by - 16), (bx - 66, by - 16)], fill=cor_obj)
    elif objeto in ("gato", "cachorro"):
        gx = W * 0.5 + math.sin(t * 1.6) * 60
        gy = H * 0.82 - abs(math.sin(t * 5)) * 22
        d.ellipse([gx - 84, gy - 64, gx + 84, gy + 30], fill=cor_obj)
        d.ellipse([gx + 52, gy - 118, gx + 138, gy - 32], fill=cor_obj)
        for ex in (gx + 66, gx + 112):
            d.polygon([(ex, gy - 104), (ex + 16, gy - 146), (ex + 30, gy - 100)], fill=cor_obj)
        d.ellipse([gx + 104, gy - 84, gx + 118, gy - 70], fill=(20, 20, 26))
        cauda = math.sin(t * 7) * 26
        d.arc([gx - 150, gy - 96 + cauda * 0.3, gx - 60, gy + 6], 200, 330, fill=cor_obj, width=15)
        for lx in (gx - 56, gx + 44):
            d.line([(lx, gy + 24), (lx + math.sin(t * 5) * 12, gy + 66)], fill=cor_obj, width=15)
    elif objeto == "coracao":
        pulso = 1 + 0.09 * math.sin(t * 4.4)
        cx, cy, s = W / 2, H * 0.46, 150 * pulso
        pts = []
        for i in range(80):
            a = i / 80 * 2 * math.pi
            x = 16 * math.sin(a) ** 3
            y = 13 * math.cos(a) - 5 * math.cos(2 * a) - 2 * math.cos(3 * a) - math.cos(4 * a)
            pts.append((cx + x * s / 16, cy - y * s / 16))
        d.polygon(pts, fill=cor_obj)
    elif objeto in ("aviao", "foguete"):
        ax = -140 + progresso * (W + 280)
        ay = H * 0.3 + math.sin(t * 2) * 18
        d.ellipse([ax - 96, ay - 26, ax + 96, ay + 26], fill=(245, 247, 250))
        d.polygon([(ax - 96, ay), (ax - 140, ay - 52), (ax - 128, ay + 6)], fill=cor_obj)
        d.polygon([(ax + 6, ay + 8), (ax - 38, ay + 72), (ax + 52, ay + 12)], fill=cor_obj)
        for i in range(6):
            d.ellipse([ax + 18 + i * 24, ay - 10, ax + 32 + i * 24, ay + 4], fill=(90, 160, 220))
        for i in range(8):  # rastro
            px = ax - 150 - i * 34
            r = 7 + i * 3
            d.ellipse([px - r, ay - r // 2, px + r, ay + r // 2], fill=(235, 242, 250))
    elif objeto == "pizza":
        cx, cy = W / 2, H * 0.5
        d.ellipse([cx - 190, cy - 190, cx + 190, cy + 190], fill=(232, 184, 96))
        d.ellipse([cx - 164, cy - 164, cx + 164, cy + 164], fill=(246, 196, 84))
        for i in range(9):
            a = math.radians(i * 40 + t * 36)
            px, py = cx + 104 * math.cos(a), cy + 104 * math.sin(a)
            d.ellipse([px - 30, py - 30, px + 30, py + 30], fill=(196, 48, 49))
            d.ellipse([px - 30, py - 30, px + 30, py + 30], outline=(150, 32, 34), width=5)
        d.ellipse([cx - 30, cy - 30, cx + 30, cy + 30], fill=(196, 48, 49))
    elif objeto == "casa":
        hx, hy = W / 2, H * 0.74
        d.rectangle([hx - 150, hy - 170, hx + 150, hy], fill=(250, 240, 222))
        d.polygon([(hx - 180, hy - 170), (hx, hy - 286), (hx + 180, hy - 170)], fill=cor_obj)
        d.rectangle([hx - 38, hy - 104, hx + 38, hy], fill=(110, 72, 44))
        for wx in (hx - 122, hx + 74):
            d.rectangle([wx, hy - 140, wx + 52, hy - 88], fill=(255, 214, 110))
        for i in range(5):  # fumaça da chaminé subindo
            fy = hy - 300 - ((t * 46 + i * 34) % 170)
            fx = hx + 96 + math.sin(t * 2 + i) * 16 + (hy - 300 - fy) * 0.14
            r = 13 + (hy - 300 - fy) * 0.1
            d.ellipse([fx - r, fy - r, fx + r, fy + r], fill=(238, 240, 244))
    elif objeto == "carro":
        mx = -220 + progresso * (W + 440)
        my = H * 0.82
        d.rounded_rectangle([mx - 150, my - 74, mx + 150, my - 6], 26, fill=cor_obj)
        d.polygon([(mx - 92, my - 72), (mx - 48, my - 128), (mx + 66, my - 128), (mx + 112, my - 72)], fill=cor_obj)
        d.polygon([(mx - 76, my - 78), (mx - 40, my - 118), (mx - 4, my - 118), (mx - 4, my - 78)], fill=(180, 222, 248))
        d.polygon([(mx + 8, my - 78), (mx + 8, my - 118), (mx + 58, my - 118), (mx + 94, my - 78)], fill=(180, 222, 248))
        for wx in (mx - 94, mx + 94):
            d.ellipse([wx - 38, my - 38, wx + 38, my + 38], fill=(24, 24, 30))
            d.ellipse([wx - 17, my - 17, wx + 17, my + 17], fill=(205, 212, 222))
            a = math.radians(t * 480)
            d.line([(wx - 15 * math.cos(a), my - 15 * math.sin(a)),
                    (wx + 15 * math.cos(a), my + 15 * math.sin(a))], fill=(90, 98, 112), width=6)
    if plano.get("cartaz") and plano.get("texto"):
        f = _fonte(96)
        texto = plano["texto"]
        larg = d.textlength(texto, font=f)
        escala = min(1.0, (W - 120) / max(larg, 1))
        if escala < 1:
            f = _fonte(int(96 * escala))
            larg = d.textlength(texto, font=f)
        y = H * 0.4 + math.sin(t * 2) * 8
        d.text(((W - larg) / 2 + 4, y + 4), texto, font=f, fill=(10, 12, 30))
        d.text(((W - larg) / 2, y), texto, font=f, fill=(255, 255, 255))
    _particulas(d, rng, t)
    return img


def _preparar_parallax(base):
    """Mapa de profundidade estimado (sem GPU/ML): baixo da foto = perto,
    detalhe nítido = perto, cor saturada = perto. Inspirado no efeito do
    DepthFlow (parallax 3D), mas leve pra CPU/Render grátis. None sem numpy."""
    try:
        import numpy as np
        from PIL import Image, ImageFilter
    except Exception:
        return None
    mw, mh = int(W * 1.14), int(H * 1.14)
    grande = base.resize((mw, mh), Image.LANCZOS)
    arr = np.asarray(grande).astype(np.float32)
    cinza = arr.mean(2)
    borrado = np.asarray(grande.convert("L").filter(
        ImageFilter.GaussianBlur(6))).astype(np.float32)
    detalhe = np.clip(np.abs(cinza - borrado) / 28.0, 0, 1)
    yy = np.linspace(0, 1, mh)[:, None] * np.ones((1, mw), np.float32)
    vertical = np.clip((yy - 0.30) / 0.70, 0, 1) ** 1.4
    saturacao = (arr.max(2) - arr.min(2)) / 255.0
    profundidade = 0.60 * vertical + 0.27 * detalhe + 0.13 * saturacao
    img = Image.fromarray((np.clip(profundidade, 0, 1) * 255).astype(np.uint8))
    profundidade = np.asarray(img.filter(ImageFilter.GaussianBlur(9))).astype(np.float32) / 255.0
    profundidade = (profundidade - profundidade.min()) / (
        profundidade.max() - profundidade.min() + 1e-6)
    ox, oy = (mw - W) // 2, (mh - H) // 2
    xs, ys = np.meshgrid(np.arange(W, dtype=np.float32),
                         np.arange(H, dtype=np.float32))
    return {"arr": arr, "prof": profundidade[oy:oy + H, ox:ox + W],
            "xs": xs, "ys": ys, "ox": ox, "oy": oy, "mw": mw, "mh": mh}


def _quadro_foto(base, rng, t, progresso, parallax=None):
    """Parallax 3D: câmera orbita devagar e cada profundidade anda num
    ritmo (perto anda mais) — dá sensação de 3D. Sem numpy, Ken Burns."""
    from PIL import Image, ImageDraw
    if parallax is not None:
        import numpy as np
        p = parallax
        suave = progresso * progresso * (3 - 2 * progresso)  # ease in-out
        camx = math.sin(suave * math.pi * 2) * 30
        camy = math.cos(suave * math.pi * 2) * 11 - suave * 9
        zoom = 1.0 + suave * 0.11
        prof = p["prof"] - 0.35
        # em faixas de linhas: poucos temporários (Render grátis tem 512 MB
        # e o cérebro já ocupa boa parte — quadro inteiro estourava a memória)
        arr = p["arr"]
        saida = np.empty((H, W, 3), np.float32)
        for y_ini in range(0, H, 72):
            y_fim = min(y_ini + 72, H)
            prof_f = prof[y_ini:y_fim]
            sx = p["ox"] + (p["xs"][y_ini:y_fim] - W / 2) / zoom + W / 2 - camx * prof_f * 1.7
            sy = p["oy"] + (p["ys"][y_ini:y_fim] - H / 2) / zoom + H / 2 - camy * prof_f * 1.25
            np.clip(sx, 0, p["mw"] - 1.001, out=sx)
            np.clip(sy, 0, p["mh"] - 1.001, out=sy)
            x0, y0 = sx.astype(np.int32), sy.astype(np.int32)
            fx, fy = (sx - x0)[..., None], (sy - y0)[..., None]
            faixa = (arr[y0, x0] * (1 - fx) * (1 - fy) + arr[y0, x0 + 1] * fx * (1 - fy)
                     + arr[y0 + 1, x0] * (1 - fx) * fy + arr[y0 + 1, x0 + 1] * fx * fy)
            media = faixa.mean(2, keepdims=True)
            faixa = (media + (faixa - media) * 1.10 - 128) * 1.05 + 128
            saida[y_ini:y_fim] = faixa
        img = Image.fromarray(np.clip(saida, 0, 255).astype(np.uint8))
    else:
        zoom = 1.02 + progresso * 0.16
        lw, lh = int(W * zoom), int(H * zoom)
        grande = base.resize((lw, lh), Image.LANCZOS)
        max_x, max_y = lw - W, lh - H
        x = int(max_x * (0.18 + 0.64 * progresso))
        y = int(max_y * (0.65 - 0.4 * progresso))
        img = grande.crop((x, y, x + W, y + H))
    d = ImageDraw.Draw(img, "RGBA")
    # poeira/luz em profundidade: partículas grandes e rápidas na frente,
    # pequenas e lentas atrás
    for i in range(34):
        perto = (i % 3 == 0)
        vel = 46 if perto else 16
        x = (rng.random() * W + t * vel + i * 37) % W
        y = (rng.random() * H + math.sin(t * 1.8 + i) * 16) % H
        r = 3.4 if perto else 1.6
        alfa = 120 if perto else 80
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 238, 190, alfa))
    # varredura de luz suave atravessando a cena
    lx = -W * 0.4 + progresso * W * 1.8
    for i in range(26):
        alfa = int(34 * (1 - abs(i - 13) / 13))
        d.line([(lx + i * 7, 0), (lx + i * 7 - H * 0.35, H)],
               fill=(255, 244, 205, alfa), width=7)
    # vinheta suave
    for i in range(46):
        alfa = int(90 * (1 - i / 46))
        d.rectangle([i, i, W - i, H - i], outline=(0, 0, 0, alfa))
    return img


def _codificar_mp4(quadros):
    exe = _ffmpeg()
    if not exe:
        return None
    with tempfile.TemporaryDirectory() as tmp:
        saida = os.path.join(tmp, "luma.mp4")
        cmd = [exe, "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
               "-an", "-c:v", "libx264", "-pix_fmt", "yuv420p",
               "-crf", "23", "-preset", "veryfast", "-threads", "1", "-movflags", "+faststart", saida]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for q in quadros:
                proc.stdin.write(q.tobytes())
            proc.stdin.close()
            proc.wait(timeout=180)
        except Exception:
            proc.kill()
            return None
        if proc.returncode != 0 or not os.path.exists(saida):
            return None
        with open(saida, "rb") as f:
            return f.read()


def _criar_video(prompt, seed=None, duracao=5, esperar=False, forcar_desenho=False):
    """IA de vídeo externa (se houver chave) -> animação própria da Luma."""
    duracao = max(3, min(int(duracao or 5), 8))
    if not forcar_desenho:
        vid = gerar_video_ia(prompt, duracao)
        if vid:
            return vid
    plano = interpretar(prompt)
    semente = seed if seed is not None else random.randrange(1, 10 ** 9)
    base = None
    fonte_img = "desenho procedural da Luma"
    if not forcar_desenho:
        img = criar_imagem(prompt, seed=semente, esperar=esperar)
        if img["formato"] in ("jpeg", "png"):
            try:
                from PIL import Image
                base = Image.open(io.BytesIO(base64.b64decode(img["base64"]))).convert("RGB")
                # recorta pra 4:3 sem deformar
                alvo = W / H
                bw, bh = base.size
                if bw / bh > alvo:
                    corte = int(bh * alvo)
                    base = base.crop(((bw - corte) // 2, 0, (bw + corte) // 2, bh))
                else:
                    corte = int(bw / alvo)
                    base = base.crop((0, (bh - corte) // 2, bw, (bh + corte) // 2))
                fonte_img = img["fonte"]
            except Exception:
                base = None
    try:
        from PIL import Image  # noqa: F401
    except Exception:
        # Sem Pillow: SVG animado da cena (SMIL) — ainda se mexe.
        from imagens import gerar_imagem
        svg = gerar_imagem(prompt, semente)["svg"].replace(
            "</svg>", '<animateTransform attributeName="transform" type="scale" '
                      'values="1;1.06;1" dur="5s" repeatCount="indefinite"/></svg>')
        return {"base64": base64.b64encode(svg.encode()).decode(), "formato": "svg",
                "svg": svg, "largura": W, "altura": H, "duracao_seg": duracao,
                "prompt": (prompt or "").strip()[:300], "semente": semente,
                "fonte": FONTE_ANIMACAO,
                "aviso": "Animação feita pela própria Luma (SVG animado)."}
    total = FPS * duracao
    cena_real = None
    if base is not None:
        try:
            from parallax_real import preparar_cena
            caminho = os.environ.get(
                "LUMA_MODELO_PROFUNDIDADE",
                os.path.join(BASE, "modelos",
                             "depth-anything-v2-small-quantized.onnx"))
            cena_real = preparar_cena(base, caminho, W, H)
        except Exception:
            cena_real = None  # qualquer falha: heurística atual, sem quebrar
    parallax = (_preparar_parallax(base)
                if base is not None and cena_real is None else None)

    def gerar_quadros():
        # Gerador: um quadro por vez direto pro ffmpeg (não guarda todos na
        # memória — no Render grátis isso derrubava o servidor).
        from PIL import ImageEnhance
        for i in range(total):
            progresso = i / max(total - 1, 1)
            t = i / FPS
            rng = random.Random(semente)  # mesma cena em todo quadro
            if cena_real is not None:
                from parallax_real import quadro_cena
                # já traz fade + legenda + assinatura próprios
                yield quadro_cena(cena_real, i, total,
                                  _texto_legenda(prompt), FPS)
                continue
            if base is not None:
                q = _quadro_foto(base, rng, t, progresso, parallax)
            else:
                q = _quadro_desenho(plano, rng, t, progresso)
            fade = min(1.0, i / 8, (total - 1 - i) / 8)
            if fade < 1.0:
                q = ImageEnhance.Brightness(q).enhance(max(fade, 0.0))
            _legenda(q, prompt, progresso)
            yield q

    mp4 = _codificar_mp4(gerar_quadros())
    if mp4:
        dados, formato = mp4, "mp4"
    else:  # sem ffmpeg: GIF animado de verdade (quadros reduzidos)
        quadros = [q.resize((W // 2, H // 2)) for q in gerar_quadros()]
        buf = io.BytesIO()
        quadros[0].save(buf, "GIF", save_all=True, append_images=quadros[1:],
                        duration=int(1000 / FPS), loop=0)
        dados, formato = buf.getvalue(), "gif"
    tecnica = ("parallax 3D com profundidade real estimada por IA "
               "(Depth Anything V2 Small): o assunto anda num ritmo, o fundo "
               "noutro" if cena_real is not None else
               "parallax 3D (câmera orbitando, perto anda mais que longe)")
    aviso = ("Vídeo animado pela própria Luma: ela gerou a imagem e animou com "
             + tecnica + " e legenda. "
             "Não é vídeo de IA tipo Sora/ChatGPT — "
             "a IA de vídeo externa hoje exige chave; com uma chave gratuita do "
             "Pollinations no servidor, ela passa a gerar vídeo de IA de verdade.")
    return {
        "base64": base64.b64encode(dados).decode(), "formato": formato,
        "largura": W, "altura": H, "duracao_seg": duracao,
        "prompt": (prompt or "").strip()[:300],
        "prompt_en": traduzir_prompt(prompt), "semente": semente,
        "interpretacao": plano, "fonte": FONTE_ANIMACAO,
        "fonte_imagem": fonte_img, "aviso": aviso,
    }


def criar_video(prompt, seed=None, duracao=5, esperar=False, forcar_desenho=False):
    """Um vídeo por vez (memória do Render grátis); os demais esperam."""
    with _TRAVA_VIDEO:
        return _criar_video(prompt, seed=seed, duracao=duracao,
                            esperar=esperar, forcar_desenho=forcar_desenho)


if __name__ == "__main__":
    import sys
    pedido = " ".join(sys.argv[1:]) or "cria um vídeo de uma moto vermelha no sertão"
    vid = criar_video(pedido, forcar_desenho="--desenho" in sys.argv)
    nome = "luma-video." + vid["formato"]
    with open(nome, "wb") as f:
        f.write(base64.b64decode(vid["base64"]))
    print(nome, vid["fonte"], "| imagem:", vid.get("fonte_imagem"))
