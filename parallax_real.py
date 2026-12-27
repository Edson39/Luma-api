#!/usr/bin/env python3
"""Parallax com profundidade REAL pra Luma — arquivo único, pronto pra
copiar pra luma-api/ quando a outra missão liberar o videos.py.

Uso no videos.py (substituindo _preparar_parallax/_quadro_foto quando der):
    from parallax_real import preparar_cena, quadro_cena
    cena = preparar_cena(base, os.environ.get("LUMA_MODELO_PROFUNDIDADE",
                                              "modelos/depth-anything-v2-small-quantized.onnx"),
                         W, H)
    if cena: quadros = (quadro_cena(cena, i, total, prompt) for i in range(total))
    else:    ... caminho atual (heurística) — nunca quebra o vídeo

Modelo: Depth Anything V2 Small quantizado (Apache-2.0, 27 MB)
  https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/main/onnx/model_quantized.onnx
  sha256 fcf51f1b230362b28690bb9d1809bf0431f29cad20534e3f589bd7285547f20d
Dependência nova: onnxruntime (requirements.txt). Sem ele/sem modelo,
preparar_cena devolve None.
Medido (imagem da moto, 1 thread, arena desligada): inferência 336x252
~0,78 s e RSS pico ~169 MB em processo isolado; quadro 768x576 ~52 ms CPU.
"""
import math, os, random
import numpy as np
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont


# ---------------------------------------------------------- profundidade
def _mapa_profundidade(img, caminho_modelo, largura=336):
    try:
        import onnxruntime as ort
    except Exception:
        return None
    if not caminho_modelo or not os.path.exists(caminho_modelo):
        return None
    try:
        w = max(14, round(largura / 14) * 14)
        h = max(14, round(w * img.height / img.width / 14) * 14)
        a = np.asarray(img.resize((w, h), Image.BILINEAR)).astype(np.float32) / 255.0
        mean = np.array([0.485, 0.456, 0.406], np.float32)
        std = np.array([0.229, 0.224, 0.225], np.float32)
        entrada = ((a - mean) / std).transpose(2, 0, 1)[None].astype(np.float32)
        so = ort.SessionOptions()
        so.intra_op_num_threads = 1
        so.inter_op_num_threads = 1
        so.enable_cpu_mem_arena = False     # pico de RAM menor (Render 512 MB)
        so.enable_mem_pattern = False
        so.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
        sess = ort.InferenceSession(caminho_modelo, so,
                                    providers=["CPUExecutionProvider"])
        saida = sess.run(None, {sess.get_inputs()[0].name: entrada})[0]
        del sess                            # libera pesos antes dos quadros
        d = np.squeeze(saida).astype(np.float32)
        lo, hi = np.percentile(d, 2), np.percentile(d, 98)
        d = np.clip((d - lo) / max(hi - lo, 1e-6), 0, 1)
        d = np.asarray(Image.fromarray((d * 255).astype(np.uint8)).resize(
            img.size, Image.BICUBIC)).astype(np.float32) / 255.0
        return _filtro_guiado(img, d)
    except Exception:
        return None


def _caixa(a, raio=6):
    def eixo(x, ax):
        x = np.moveaxis(x, ax, 0)
        c = np.cumsum(np.pad(x, ((raio + 1, raio),) + ((0, 0),) * (x.ndim - 1),
                             mode="edge"), axis=0)
        return np.moveaxis((c[2 * raio + 1:] - c[:-(2 * raio + 1)])
                           / (2 * raio + 1), 0, ax)
    return eixo(eixo(a, 0), 1)


def _filtro_guiado(img, d, eps=0.02):
    """Cola as bordas da profundidade nas bordas da foto (sem halo)."""
    guia = np.asarray(img.convert("L")).astype(np.float32) / 255.0
    mg, md = _caixa(guia), _caixa(d)
    cov = _caixa(guia * d) - mg * md
    var = _caixa(guia * guia) - mg * mg
    a = cov / (var + eps)
    b = md - a * mg
    return np.clip(_caixa(a) * guia + _caixa(b), 0, 1).astype(np.float32)


# --------------------------------------------------------------- utilidades
def _suave(a, b, x):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def _dilatar(m, tam, blur):
    return np.asarray(Image.fromarray((np.clip(m, 0, 1) * 255).astype(np.uint8))
                      .filter(ImageFilter.MaxFilter(tam))
                      .filter(ImageFilter.GaussianBlur(blur))
                      ).astype(np.float32) / 255.0


def _inpaint(arr, mascara, pw, ph):
    """Difusão multiescala + textura enxertada. Máscara JUSTA (dilatar
    muito destrói o fundo real ao redor e vira halo)."""
    img = Image.fromarray(arr)
    m = Image.fromarray((mascara * 255).astype(np.uint8))
    niveis, im, mm = [], img, m
    while min(im.size) > 90:
        niveis.append((im.size, mm))
        im = im.resize((im.width // 2, im.height // 2), Image.BILINEAR)
        mm = mm.resize(im.size, Image.BILINEAR)
    a = np.asarray(im).astype(np.float32)
    buraco = np.asarray(mm).astype(np.float32) / 255.0 > 0.25
    if buraco.any():
        a[buraco] = a[~buraco].mean(0)
    for _ in range(250):
        media = (np.roll(a, 1, 0) + np.roll(a, -1, 0) +
                 np.roll(a, 1, 1) + np.roll(a, -1, 1)) / 4
        a[buraco] = media[buraco]
    atual = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    for tamanho, mm in reversed(niveis):
        atual = atual.resize(tamanho, Image.BICUBIC)
        a = np.asarray(atual).astype(np.float32)
        orig = np.asarray(img.resize(tamanho, Image.BILINEAR)).astype(np.float32)
        buraco = np.asarray(mm).astype(np.float32) / 255.0 > 0.25
        for _ in range(50):
            media = (np.roll(a, 1, 0) + np.roll(a, -1, 0) +
                     np.roll(a, 1, 1) + np.roll(a, -1, 1)) / 4
            a[buraco] = media[buraco]
        a[~buraco] = orig[~buraco]
        atual = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    fundo = np.asarray(atual.resize((pw, ph), Image.BICUBIC)).astype(np.float32)
    detalhe = arr.astype(np.float32) - np.asarray(
        img.filter(ImageFilter.GaussianBlur(3))).astype(np.float32)
    detalhe = np.roll(detalhe, (-24, 90), axis=(0, 1))
    peso = np.asarray(m.resize((pw, ph), Image.BILINEAR)
                      .filter(ImageFilter.GaussianBlur(6))
                      ).astype(np.float32)[..., None] / 255.0
    return np.clip(fundo + detalhe * peso * 0.55, 0, 255).astype(np.uint8)


def _fonte(tam):
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, tam)
    return ImageFont.load_default()


# ------------------------------------------------------------------- cena
def preparar_cena(base, caminho_modelo, W=768, H=576, largura_modelo=336):
    """base: PIL RGB (qualquer tamanho). None = usar o caminho atual."""
    pw, ph = int(W * 1.10) // 2 * 2, int(H * 1.10) // 2 * 2
    img = base.convert("RGB").resize((pw, ph), Image.LANCZOS)
    img = ImageEnhance.Color(img).enhance(1.08)
    img = ImageEnhance.Contrast(img).enhance(1.06)
    img = ImageEnhance.Brightness(img).enhance(1.03)
    r, g, b = img.split()
    img = Image.merge("RGB", (r.point(lambda v: min(255, int(v * 1.04))), g,
                              b.point(lambda v: int(v * 0.96))))
    prof = _mapa_profundidade(img, caminho_modelo, largura_modelo)
    if prof is None:
        return None
    prof = np.clip(prof ** 1.25, 0, 1)
    arr = np.asarray(img).astype(np.uint8)
    # assunto = plano perto, recorte justo. Se quase tudo/nada for "perto",
    # a foto não tem assunto separável: devolve None (heurística atual).
    a_perto = _suave(0.46, 0.55, prof)
    fracao = float((a_perto > 0.5).mean())
    if fracao < 0.03 or fracao > 0.75:
        return None
    a_perto = np.asarray(Image.fromarray((a_perto * 255).astype(np.uint8))
                         .filter(ImageFilter.MinFilter(3))
                         .filter(ImageFilter.GaussianBlur(1.0))
                         ).astype(np.float32) / 255.0
    fundo = _inpaint(arr, _dilatar(a_perto, 5, 1.5) > 0.4, pw, ph)
    assunto = Image.fromarray(np.dstack(
        [arr, (a_perto * 255).astype(np.uint8)]), "RGBA")
    prof_fundo = np.asarray(
        Image.fromarray((np.minimum(prof, 0.32) * 255).astype(np.uint8))
        .filter(ImageFilter.GaussianBlur(3))).astype(np.float32) / 255.0
    ox, oy = (pw - W) // 2, (ph - H) // 2
    pf = prof_fundo[oy:oy + H, ox:ox + W]
    passo = 16
    gx = list(range(0, W + 1, passo)); gy = list(range(0, H + 1, passo))
    grade = pf[np.ix_([min(y, H - 1) for y in gy], [min(x, W - 1) for x in gx])]
    # nuvens só no céu (longe + topo + azulado), recortadas uma vez
    azul = arr[..., 2].astype(np.float32) - arr[..., 0].astype(np.float32)
    yy = np.linspace(0, 1, ph)[:, None]
    ceu = _suave(0.22, 0.05, prof) * _suave(0.52, 0.30, yy) * _suave(-18, 12, azul)
    rng = random.Random(7)
    nuvens = Image.new("RGBA", (pw, ph), (0, 0, 0, 0))
    dn = ImageDraw.Draw(nuvens)
    for _ in range(20):
        cx, cy = rng.uniform(0, pw), rng.uniform(0, ph * 0.30)
        rx, ry = rng.uniform(pw * 0.09, pw * 0.21), rng.uniform(14, 34)
        dn.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=(255, 246, 230, 20))
    nuvens = nuvens.filter(ImageFilter.GaussianBlur(30))
    nuvens.putalpha(Image.composite(
        nuvens.getchannel("A"), Image.new("L", (pw, ph), 0),
        Image.fromarray((ceu * 255).astype(np.uint8))))
    xs, ys = np.meshgrid(np.linspace(-1, 1, W), np.linspace(-1, 1, H))
    alfa = 0.30 * np.clip(xs ** 2 + ys ** 2 - 0.40, 0, 1) ** 1.4
    grad = np.zeros((H, 1), np.float32)
    gh = int(H * 0.21)
    grad[H - gh:, 0] = np.linspace(0, 0.80, gh) ** 1.5
    overlay = Image.fromarray(np.dstack([
        np.zeros((H, W, 3), np.uint8),
        (np.clip(alfa + grad, 0, 1) * 255).astype(np.uint8)]), "RGBA")
    poeira = [(rng.random(), rng.random(), rng.random(), rng.uniform(0.5, 1.5))
              for _ in range(80)]
    return dict(W=W, H=H, pw=pw, ph=ph, fundo=Image.fromarray(fundo).convert("RGBA"),
                assunto=assunto, grade=grade, gx=gx, gy=gy, nuvens=nuvens,
                overlay=overlay, poeira=poeira)


def _transformar(cena, img, dx, dy, escala):
    W, H, pw, ph = cena["W"], cena["H"], cena["pw"], cena["ph"]
    fx, fy = pw * 0.44, ph * 0.56
    ox, oy = (pw - W) / 2, (ph - H) / 2
    a = 1.0 / escala
    return img.transform((W, H), Image.AFFINE,
                         (a, 0, fx + (ox - dx - fx) * a,
                          0, a, fy + (oy - dy - fy) * a),
                         resample=Image.BILINEAR)


def quadro_cena(cena, i, total, legenda="", fps=24):
    W, H, pw, ph = cena["W"], cena["H"], cena["pw"], cena["ph"]
    esc_px = W / 960.0                      # amplitudes pensadas em 960px
    p = i / max(total - 1, 1)
    e = p * p * p * (p * (p * 6 - 15) + 10)
    t = i / fps
    esc = 1.0 + 0.055 * e
    ox, oy = (pw - W) / 2, (ph - H) / 2
    gx, gy, gp = cena["gx"], cena["gy"], cena["grade"]
    sx = ox + (np.array(gx)[None, :] - W * 0.44) / esc + W * 0.44 \
        + 52 * esc_px * e * (gp - 0.06)
    sy = oy + (np.array(gy)[:, None] - H * 0.56) / esc + H * 0.56 \
        + 16 * esc_px * e * (gp - 0.06)
    malha = [((gx[k], gy[j], gx[k + 1], gy[j + 1]),
              (sx[j, k], sy[j, k], sx[j + 1, k], sy[j + 1, k],
               sx[j + 1, k + 1], sy[j + 1, k + 1], sx[j, k + 1], sy[j, k + 1]))
             for j in range(len(gy) - 1) for k in range(len(gx) - 1)]
    img = cena["fundo"].transform((W, H), Image.MESH, malha,
                                  resample=Image.BILINEAR)
    img.alpha_composite(_transformar(cena, cena["nuvens"],
                                     (-3 * e + 30 * p) * esc_px, 0, 1.0 + 0.03 * e))
    img.alpha_composite(_transformar(cena, cena["assunto"],
                                     -34 * esc_px * e, -10 * esc_px * e,
                                     1.0 + 0.095 * e))
    sobre = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ds = ImageDraw.Draw(sobre)
    for (px, py, z, vel) in cena["poeira"]:
        x = ((px + t * 0.016 * vel * (0.4 + z)) % 1.05) * W - 20
        y = (py + math.sin(t * 0.9 + px * 20) * 0.008) * H
        r = (0.7 + z * 2.0) * esc_px
        ds.ellipse([x - r, y - r, x + r, y + r],
                   fill=(255, 226, 170, int(22 + z * 58)))
    img.alpha_composite(sobre)
    img.alpha_composite(cena["overlay"])
    img = img.convert("RGB")
    fade = min(1.0, 0.35 + 0.65 * i / 9, 0.60 + 0.40 * (total - 1 - i) / 12)
    if fade < 1.0:
        img = ImageEnhance.Brightness(img).enhance(fade)
    if legenda:
        alfa = int(255 * min(1.0, p * 5))
        d = ImageDraw.Draw(img, "RGBA")
        tam = int(42 * esc_px)
        f = _fonte(tam)
        while d.textlength(legenda, font=f) > W * 0.72 and tam > 18:
            tam -= 2; f = _fonte(tam)
        d.text((int(42 * esc_px), H - int(78 * esc_px)), legenda, font=f,
               fill=(255, 255, 255, alfa), stroke_width=2,
               stroke_fill=(0, 0, 0, alfa // 2))
        d.text((W - int(168 * esc_px), H - int(70 * esc_px)), "▶ Luma",
               font=_fonte(int(34 * esc_px)), fill=(255, 210, 90, alfa),
               stroke_width=2, stroke_fill=(0, 0, 0, alfa // 2))
    return img
