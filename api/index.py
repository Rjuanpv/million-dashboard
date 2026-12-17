"""
Versão web (Vercel) do painel do MilionCRM, protegida por senha.

Variáveis de ambiente (Vercel → Settings → Environment Variables):
  CRM_API_TOKEN   token da API do MilionCRM (obrigatório)
  PAINEL_SENHA    senha para abrir o painel (obrigatório)
  CRON_SECRET     opcional: permite a atualização automática diária (vercel.json → crons)
Armazenamento: um Blob Store PRIVADO ligado ao projeto (Vercel → Storage → Blob).

Rotas (tudo em "/"):
  GET  /                 painel (ou tela de senha)
  POST /                 envia a senha
  GET  /?acao=atualizar  busca os dados no CRM e volta ao painel
  GET  /?acao=sair       esquece a senha neste navegador
"""
import hashlib
import hmac
import json
import os
import sys
import time
import traceback
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import million_dashboard as M  # noqa: E402
from vercel.blob import sync as blob  # noqa: E402

SENHA = os.environ.get("PAINEL_SENHA", "")
CRON = os.environ.get("CRON_SECRET", "")
COOKIE = "painel_sessao"
K_DADOS, K_CACHE = "painel/dados.json", "painel/cache_mensagens.json"
LIMITE_SEG = 200  # tempo máx. baixando mensagens numa atualização (a função tem até 300 s)


def ficha():
    return hmac.new(SENHA.encode(), b"million-painel-v1", hashlib.sha256).hexdigest()


def ler_json(chave):
    try:
        return json.loads(blob.get_blob(chave, access="private").body)
    except blob.BlobNotFoundError:
        return None


def gravar_json(chave, obj):
    blob.put_blob(chave, json.dumps(obj, ensure_ascii=False).encode(), access="private",
                  content_type="application/json", allow_overwrite=True, cache_control_max_age=60)


def atualizar():
    M.definir_datas()
    d = M.coletar(cache=ler_json(K_CACHE) or {}, prazo=time.monotonic() + LIMITE_SEG)
    dados = M.montar(d)
    dados["faltando"] = d["faltando"]
    gravar_json(K_CACHE, d["cache"])
    gravar_json(K_DADOS, dados)
    return dados


PAGINA = """<!DOCTYPE html><html lang="pt-BR"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<title>Painel · Dr Luciano Grisotto</title>
<style>body{{margin:0;min-height:100vh;display:grid;place-items:center;background:#1c1917;color:#f5f0e6;
font:16px system-ui,sans-serif}}.c{{width:min(340px,90vw);text-align:center}}h1{{font-size:20px;font-weight:600}}
input,button,a.b{{display:block;box-sizing:border-box;width:100%;padding:12px;border-radius:10px;font:inherit;margin-top:10px}}
input{{border:1px solid #57534e;background:#292524;color:inherit}}button,a.b{{border:0;background:#f5f0e6;color:#1c1917;
font-weight:600;cursor:pointer;text-decoration:none}}p{{color:#a8a29e;font-size:14px}}.e{{color:#fca5a5}}</style></head>
<body><div class="c"><h1>Dr Luciano Grisotto</h1>{corpo}</div></body></html>"""

FORM = """<p>Painel do MilionCRM</p>{erro}<form method="post" action="/">
<input type="password" name="senha" placeholder="Senha" autofocus required autocomplete="current-password">
<button>Entrar</button></form>"""

TOPO = (' · <a href="/?acao=atualizar" onclick="this.textContent=\'atualizando… (até 4 min)\'" '
        'style="color:inherit">Atualizar agora</a> · <a href="/?acao=sair" style="color:inherit">Sair</a>{aviso}')


class handler(BaseHTTPRequestHandler):
    def responder(self, codigo, corpo="", tipo="text/html; charset=utf-8", cabecalhos=()):
        dados = corpo.encode("utf-8")
        self.send_response(codigo)
        self.send_header("Content-Type", tipo)
        self.send_header("Cache-Control", "private, no-store")
        self.send_header("X-Robots-Tag", "noindex")
        for k, v in cabecalhos:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(dados)))
        self.end_headers()
        self.wfile.write(dados)

    def pagina(self, corpo, codigo=200):
        self.responder(codigo, PAGINA.format(corpo=corpo))

    def ir_para_inicio(self, cabecalhos=()):
        self.responder(303, "", cabecalhos=[("Location", "/"), *cabecalhos])

    def logado(self):
        for parte in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = parte.strip().partition("=")
            if k == COOKIE and hmac.compare_digest(v, ficha()):
                return True
        return False

    def do_POST(self):
        if not SENHA:
            return self.pagina('<p class="e">Defina PAINEL_SENHA nas variáveis de ambiente da Vercel.</p>', 500)
        n = int(self.headers.get("Content-Length") or 0)
        senha = parse_qs(self.rfile.read(min(n, 4096)).decode("utf-8", "replace")).get("senha", [""])[0]
        if hmac.compare_digest(senha.encode(), SENHA.encode()):
            return self.ir_para_inicio([("Set-Cookie", f"{COOKIE}={ficha()}; Path=/; Max-Age=2592000; "
                                                       "HttpOnly; Secure; SameSite=Lax")])
        time.sleep(1)
        self.pagina(FORM.format(erro='<p class="e">Senha incorreta.</p>'), 401)

    def do_GET(self):
        try:
            self.rotear()
        except Exception:
            traceback.print_exc()
            self.pagina('<p class="e">Algo deu errado ao buscar os dados. Veja os logs na Vercel.</p>'
                        '<a class="b" href="/">Voltar</a>', 500)

    def rotear(self):
        if not SENHA:
            return self.pagina('<p class="e">Defina PAINEL_SENHA nas variáveis de ambiente da Vercel.</p>', 500)
        acao = parse_qs(urlparse(self.path).query).get("acao", [""])[0]
        cron = bool(CRON) and hmac.compare_digest(self.headers.get("Authorization") or "", f"Bearer {CRON}")

        if acao == "atualizar" and cron:
            atualizar()
            return self.responder(200, "ok", "text/plain; charset=utf-8")
        if acao == "sair":
            return self.ir_para_inicio([("Set-Cookie", f"{COOKIE}=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax")])
        if not self.logado():
            return self.pagina(FORM.format(erro=""))
        if not M.HEADERS["api_access_token"]:
            return self.pagina('<p class="e">Defina CRM_API_TOKEN nas variáveis de ambiente da Vercel.</p>', 500)

        if acao == "atualizar":
            atualizar()
            return self.ir_para_inicio()
        dados = ler_json(K_DADOS)
        if dados is None:
            return self.pagina('<p>Ainda não há dados. A primeira busca pode levar até 4 minutos.</p>'
                               '<a class="b" href="/?acao=atualizar" onclick="this.textContent=\'Buscando…\'">'
                               'Buscar dados agora</a>')
        falta = dados.get("faltando") or 0
        aviso = (f' · <b>{falta} conversas ainda não lidas — clique em Atualizar de novo</b>' if falta else "")
        self.responder(200, M.gerar_html(dados, TOPO.format(aviso=aviso)))
