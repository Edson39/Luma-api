# Publicar a API da Luma no Render (grátis) 🚀

O Render **não aceita subir zip** de web service: ele puxa o código de um
repositório Git (GitHub). Então são duas contas grátis: GitHub + Render.
Leva uns 10 minutos. Ninguém precisa da tua senha — tu mesmo cria as contas.

## 1) Botar o código no GitHub
1. Cria conta em **github.com** (ou entra na tua).
2. Clica em **New repository**, nome: `luma-api`, marca **Private**
   (privado, pra ninguém copiar o cérebro da Luma) e cria.
3. Na página do repositório vazio, clica em **uploading an existing file**.
4. Descompacta o `luma-api-render.zip` no celular/PC e arrasta **todos os
   arquivos de dentro** (servidor.py, luma_brain.py, cerebro.json,
   render.yaml, requirements.txt e os .md) pra página do GitHub.
5. Clica em **Commit changes**.

## 2) Ligar no Render
1. Cria conta em **render.com** entrando com o GitHub ("Get Started" →
   GitHub). Não pede cartão no plano grátis.
2. No painel: **New +** → **Blueprint**.
3. Escolhe o repositório `luma-api` e clica em **Connect**. O Render lê o
   `render.yaml` sozinho: já vem plano **Free**, comando de start e a
   variável `LUMA_ADMIN_KEY` gerada automaticamente (senha forte do dono).
4. Clica em **Apply** / **Deploy** e espera o build (uns 2–5 min).
5. Quando ficar verde ("Live"), tua API está em
   `https://luma-api-XXXX.onrender.com` (o endereço aparece no topo).

## 3) Testar
- Abre no navegador: `https://SEU-ENDERECO.onrender.com/v1/status`
  → tem que mostrar os livros que a Luma leu.
- Pra criar chave pra alguém: no Render, abre o serviço → **Environment**
  → copia o valor de `LUMA_ADMIN_KEY` (é a tua senha de dono: **nunca
  manda pra ninguém**). Com ela:
  ```bash
  curl -X POST https://SEU-ENDERECO.onrender.com/v1/chaves \
    -H "X-Admin-Key: SUA_LUMA_ADMIN_KEY" -H "Content-Type: application/json" \
    -d '{"nome":"nome da pessoa","plano":"gratis"}'
  ```
  A resposta traz a chave `luma_...` da pessoa (aparece uma vez só).
- A pessoa usa assim, de qualquer site/HTML:
  ```bash
  curl -X POST https://SEU-ENDERECO.onrender.com/v1/chat \
    -H "X-API-Key: luma_chave_da_pessoa" -H "Content-Type: application/json" \
    -d '{"mensagem":"quem é a Capitu?"}'
  ```

## Avisos honestos do plano grátis
- **Dorme:** sem uso por 15 minutos, o serviço apaga. A primeira chamada
  depois disso demora **~1 minuto** pra acordar; as seguintes são rápidas.
- **Disco efêmero:** o banco das chaves (`luma_api.db`) é apagado quando o
  serviço reinicia/republica. Na prática: **as chaves criadas podem parar
  de funcionar** depois de um reinício, e tu cria de novo. Pra chave que
  nunca cai, precisa plano pago ou banco externo — depois a gente vê.
- 512 MB de RAM e 750 horas grátis/mês: sobra pra Luma.
- O `cerebro.json` vai junto no repositório (5,5 MB). Quando a Luma ler
  mais livros, é só subir o `cerebro.json` novo no GitHub que o Render
  republica sozinho.

## 4) Robozinho pra ela não dormir 🤖
No grátis, 15 min sem uso = dorme. A solução é um "ping" a cada
**10 minutos** no endereço público `/v1/status` (não precisa de chave).
Tem o script pronto: `acordar.py`.

**Opção A — o Jarvis liga pra ti (mais fácil):**
Assim que publicar, manda pro Jarvis a tua URL
(`https://luma-api-XXXX.onrender.com`) que ele agenda o ping a cada
10 minutos daqui. Tu não cadastra nada.

**Opção B — serviço grátis de monitor (tu cadastra):**
- **UptimeRobot** (uptimerobot.com) ou **cron-job.org**: cria conta
  grátis, adiciona um monitor HTTP apontando pra
  `https://SEU-ENDERECO.onrender.com/v1/status` a cada 5–10 minutos.
  (No UptimeRobot grátis o intervalo mínimo é 5 min — serve.)

**A conta honesta das horas:** o Render grátis dá **750 horas/mês**.
Acordada 24h por dia, a Luma consome ~**744 horas num mês de 31 dias**
— cabe por pouco, mas **só pra 1 serviço**. Se um dia tiver outro
serviço grátis acordado junto, estoura e o Render suspende até virar
o mês. Com o ping só em horário de uso (ex.: 8h–23h), sobra folga.

**O que o robozinho NÃO resolve:** o disco efêmero. Se o Render
reiniciar/republicar o serviço, o banco das chaves apaga do mesmo
jeito — ping mantém acordada, não guarda as chaves. Pra chave
permanente: plano pago ou banco externo, depois.
