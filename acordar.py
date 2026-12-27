#!/usr/bin/env python3
"""Robozinho que mantém a API da Luma acordada no Render grátis.

Faz GET no /v1/status (público, sem chave). Rodando a cada 10 minutos,
o serviço nunca fica 15 min sem uso, então não dorme.

Uso:
  python3 acordar.py https://luma-api-XXXX.onrender.com
  LUMA_API_URL=https://luma-api-XXXX.onrender.com python3 acordar.py

Sem URL configurada, sai com erro explicando o que falta.
"""
import os
import sys
import time
import urllib.request
import urllib.error


def main() -> int:
    base = (sys.argv[1] if len(sys.argv) > 1 else os.environ.get("LUMA_API_URL", "")).strip().rstrip("/")
    if not base:
        print("Falta a URL da API. Uso: python3 acordar.py https://luma-api-XXXX.onrender.com")
        print("(ou defina LUMA_API_URL com o endereço .onrender.com)")
        return 2
    if not base.startswith(("http://", "https://")):
        base = "https://" + base
    url = base + "/v1/status"
    inicio = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "luma-acordar/1.0"})
        # Usa o proxy do ambiente quando existir (sem ele a conexão direta é fechada).
        opener = urllib.request.build_opener(urllib.request.ProxyHandler())
        with opener.open(req, timeout=90) as resp:
            corpo = resp.read(200).decode("utf-8", "replace")
            print(f"OK {resp.status} {url} em {time.time()-inicio:.1f}s: {corpo[:120]}")
            return 0
    except urllib.error.HTTPError as e:
        print(f"ERRO HTTP {e.code} {url} em {time.time()-inicio:.1f}s")
        return 1
    except Exception as e:
        print(f"ERRO {url} em {time.time()-inicio:.1f}s: {e}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
