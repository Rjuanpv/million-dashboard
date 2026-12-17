"""
Painel diário do MilionCRM (Chatwoot) – Dr Luciano Grisotto · Intelligence MSArplo.

Uso:  python -X utf8 million_dashboard.py [--abrir]
Gera: dashboard.html (abre no navegador, sem servidor) e um retrato do dia em historico/.
Configuração (token, conta, funil, janelas) em config.json.
Layout/visual: painel.html (modelo) – os dados entram no lugar de /*__DADOS__*/.
"""
import base64
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import indicacoes as IND

PASTA = os.path.dirname(os.path.abspath(__file__))


def _config():
    """config.json (uso local) ou variáveis de ambiente (Vercel). O token nunca vai para o repositório."""
    cfg = {"base_url": "https://milioncrm.agmilionario.com.br", "account_id": 17, "funnel_id": 15,
           "utc_offset_hours": -3, "dias_historico": 90, "dias_indicacoes": 90}
    arq = os.path.join(PASTA, "config.json")
    if os.path.exists(arq):
        cfg.update(json.load(open(arq, encoding="utf-8")))
    for chave, env in [("base_url", "CRM_BASE_URL"), ("api_token", "CRM_API_TOKEN"),
                       ("account_id", "CRM_ACCOUNT_ID"), ("funnel_id", "CRM_FUNNEL_ID")]:
        if os.environ.get(env):
            cfg[chave] = os.environ[env]
    return cfg


CFG = _config()
BASE = CFG["base_url"].rstrip("/")
ACC = int(CFG["account_id"])
FUNIL = int(CFG["funnel_id"])
OFFSET = CFG.get("utc_offset_hours", -3)
TZ = timezone(timedelta(hours=OFFSET))
DIAS = int(CFG.get("dias_historico", 90))
DIAS_IND = max(int(CFG.get("dias_indicacoes", 90)), DIAS)
HEADERS = {"api_access_token": CFG.get("api_token", ""), "Content-Type": "application/json",
           "Accept": "application/json", "User-Agent": "million-dashboard/2.0"}


# ----------------------------------------------------------------- API
def api(path, metodo="GET", corpo=None, tentativas=3):
    url = BASE + path
    dados = json.dumps(corpo).encode() if corpo is not None else None
    for t in range(tentativas):
        try:
            req = urllib.request.Request(url, data=dados, headers=HEADERS, method=metodo)
            with urllib.request.urlopen(req, timeout=60) as r:
                txt = r.read().decode("utf-8")
                return json.loads(txt) if txt.strip().startswith(("{", "[")) else txt
        except (urllib.error.URLError, TimeoutError) as e:
            if t == tentativas - 1:
                raise RuntimeError(f"Falha em {metodo} {path}: {e}")
            time.sleep(2 * (t + 1))


def v1(p, **kw):
    return api(f"/api/v1/accounts/{ACC}{p}", **kw)


def v2(p, **kw):
    return api(f"/api/v2/accounts/{ACC}{p}", **kw)


# ----------------------------------------------------------------- datas
def definir_datas():
    """Recalcula 'agora' e as janelas (no servidor o módulo fica carregado entre um acesso e outro)."""
    global agora, hoje0, ontem0, inicio
    agora = datetime.now(TZ)
    hoje0 = agora.replace(hour=0, minute=0, second=0, microsecond=0)
    ontem0 = hoje0 - timedelta(days=1)
    inicio = hoje0 - timedelta(days=DIAS - 1)


definir_datas()
ts = lambda d: int(d.timestamp())
dia_de = lambda epoch: datetime.fromtimestamp(epoch, TZ).date()


def iso_para_dt(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(TZ) if s else None


def e_grupo(sender):
    s = sender or {}
    return str(s.get("identifier") or "").endswith("@g.us") or (s.get("name") or "").lstrip("~").startswith("#")


# ----------------------------------------------------------------- coleta
def coletar(cache=None, prazo=None):
    """cache: dict das mensagens já baixadas (None = usa historico/cache_mensagens.json).
    prazo: time.monotonic() limite para baixar mensagens (no servidor); o que faltar fica para a próxima."""
    print("Buscando dados do MilionCRM...")
    d = {"agentes": {a["id"]: a["name"] for a in v1("/agents")}}
    d["resumo_hoje"] = v2(f"/reports/summary?type=account&since={ts(hoje0)}&until={ts(agora)}")
    d["resumo_ontem"] = v2(f"/reports/summary?type=account&since={ts(ontem0)}&until={ts(hoje0) - 1}")
    d["resumo_ontem_mh"] = v2(f"/reports/summary?type=account&since={ts(ontem0)}&until={ts(agora - timedelta(days=1))}")
    d["situacao"] = v2("/reports/conversations?type=account")

    serie = {}
    for m in ["incoming_messages_count", "outgoing_messages_count", "avg_first_response_time"]:
        r = v2(f"/reports?metric={m}&type=account&since={ts(inicio)}&until={ts(agora)}&group_by=day&timezone_offset={OFFSET}")
        serie[m] = {datetime.fromtimestamp(x["timestamp"], TZ).date().isoformat(): x["value"] for x in r}
    d["serie"] = serie
    horas = {}
    for m in ["incoming_messages_count", "outgoing_messages_count"]:
        r = v2(f"/reports?metric={m}&type=account&since={ts(ontem0)}&until={ts(agora)}&group_by=hour&timezone_offset={OFFSET}")
        horas[m] = {datetime.fromtimestamp(x["timestamp"], TZ).strftime("%Y-%m-%d %H"): x["value"] for x in r}
    d["horas"] = horas
    d["agentes_hoje"] = v2(f"/summary_reports/agent?since={ts(hoje0)}&until={ts(agora)}")
    d["agentes_7d"] = v2(f"/summary_reports/agent?since={ts(hoje0 - timedelta(days=6))}&until={ts(agora)}")
    d["agentes_30d"] = v2(f"/summary_reports/agent?since={ts(hoje0 - timedelta(days=29))}&until={ts(agora)}")

    convs, pagina = {}, 1
    filtro = {"payload": [{"attribute_key": "created_at", "filter_operator": "is_greater_than",
                           "values": [(inicio - timedelta(days=1)).date().isoformat()], "query_operator": None}]}
    while True:
        lote = v1(f"/conversations/filter?page={pagina}", metodo="POST", corpo=filtro).get("payload", [])
        for c in lote:
            convs[c["id"]] = c
        if len(lote) < 25 or pagina > 400:
            break
        pagina += 1
    d["conversas"] = [c for c in convs.values() if c["created_at"] >= ts(inicio) and not e_grupo(c["meta"].get("sender"))]
    print(f"  {len(d['conversas'])} leads nos últimos {DIAS} dias")

    d["funil"] = v1(f"/funnels/{FUNIL}")
    itens, pagina = [], 1
    while True:
        r = v1(f"/kanban_items?funnel_id={FUNIL}&page={pagina}")
        itens += r.get("items", [])
        if not r.get("pagination", {}).get("has_more") or pagina > 100:
            break
        pagina += 1
    d["kanban"] = [i for i in itens if not i.get("archived")]
    print(f"  {len(d['kanban'])} cards no funil")
    if cache is None:
        caminho = os.path.join(PASTA, "historico", "cache_mensagens.json")
        os.makedirs(os.path.dirname(caminho), exist_ok=True)
        try:
            cache = json.load(open(caminho, encoding="utf-8"))
        except (OSError, ValueError):
            cache = {}
        d["mensagens"], cache, _ = coletar_mensagens(d["conversas"], cache)
        with open(caminho, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
    else:
        d["mensagens"], d["cache"], d["faltando"] = coletar_mensagens(d["conversas"], cache, prazo)
    return d


def coletar_mensagens(convs, cache, prazo=None, threads=6):
    """Conversa completa de cada lead (para achar indicação em qualquer mensagem, nota interna ou formulário).
    Só baixa de novo a conversa que teve atividade nova. Devolve (mensagens, cache, conversas que faltaram)."""
    enxuta = lambda x: {"id": x["id"], "message_type": x.get("message_type"), "private": x.get("private"),
                        "content": x.get("content") or "", "created_at": x.get("created_at"),
                        "sender": {"type": (x.get("sender") or {}).get("type"), "name": (x.get("sender") or {}).get("name")}}

    def baixar(c):
        out, antes = [], None
        for _ in range(25):
            r = v1(f"/conversations/{c['id']}/messages" + (f"?before={antes}" if antes else ""))
            p = r.get("payload") or [] if isinstance(r, dict) else []
            if not p:
                break
            out = [enxuta(x) for x in p] + out
            antes = p[0]["id"]
            if len(p) < 20:
                break
        return str(c["id"]), {"la": c.get("last_activity_at") or 0, "msgs": out}

    pendentes = [c for c in convs if cache.get(str(c["id"]), {}).get("la") != (c.get("last_activity_at") or 0)]
    baixadas = 0
    with ThreadPoolExecutor(threads) as ex:
        for i in range(0, len(pendentes), threads * 10):
            if prazo and time.monotonic() > prazo:
                break
            for k, v in ex.map(baixar, pendentes[i:i + threads * 10]):
                cache[k] = v
                baixadas += 1
    vivos = {str(c["id"]) for c in convs}
    cache = {k: v for k, v in cache.items() if k in vivos}
    faltando = len(pendentes) - baixadas
    print(f"  mensagens: {baixadas} conversas baixadas, {len(convs) - len(pendentes)} do cache, {faltando} para depois "
          f"({sum(len(v['msgs']) for v in cache.values())} mensagens)")
    return {int(k): v["msgs"] for k, v in cache.items()}, cache, faltando


# ----------------------------------------------------------------- montagem dos dados do painel
def origem_de(c):
    ca = c.get("custom_attributes") or {}
    sa = (c.get("meta", {}).get("sender") or {}).get("custom_attributes") or {}
    return ca.get("origem") or sa.get("fonte") or "Não informado"


def nome_de(s):
    n = (s or {}).get("name") or ""
    if not n or re.fullmatch(r"~?\s*(indica[çc][ãa]o|\.|-)?\s*", n, re.I):
        return (s or {}).get("phone_number") or n or "—"
    return n


def montar(d):
    etapas = sorted(d["funil"]["stages"].items(), key=lambda kv: kv[1]["position"])
    nome_etapa = {k: v["name"] for k, v in etapas}
    etapa_conv = {i["conversation_display_id"]: i["funnel_stage"] for i in d["kanban"]}
    por_etapa = Counter(i["funnel_stage"] for i in d["kanban"])
    entrou_hoje = Counter(i["funnel_stage"] for i in d["kanban"]
                          if (iso_para_dt(i.get("stage_entered_at")) or ontem0) >= hoje0)

    leads = []
    for c in sorted(d["conversas"], key=lambda c: -c["created_at"]):
        s = c["meta"].get("sender") or {}
        f = origem_de(c)
        msgs = d["mensagens"].get(c["id"], [])
        i = IND.classificar(msgs, "" if f == "Não informado" else f)
        # Campos preenchidos pela equipe no MilionCRM têm prioridade sobre a leitura da conversa
        ca = c.get("custom_attributes") or {}
        quem_crm, origem_crm = (ca.get("quem_indicou") or "").strip(), (ca.get("origem") or "").strip()
        i["crm"] = False
        if quem_crm:
            i.update(status="Sim", quem=quem_crm, crm=True, evidencia=f"Campo do CRM: Quem indicou = {quem_crm}"
                     + (f" · Origem do Cliente = {origem_crm}" if origem_crm else ""))
        elif origem_crm == "Indicação":
            i.update(status="Sim", crm=True, evidencia="Campo do CRM: Origem do Cliente = Indicação"
                     + (f" · nome achado na conversa: {i['quem']}" if i["quem"] else ""))
        elif origem_crm:
            i.update(status="Não", quem="", como=origem_crm, crm=True, evidencia=f"Campo do CRM: Origem do Cliente = {origem_crm}")
        inferida = f == "Não informado" and IND.origem_primeira_mensagem(msgs)
        if inferida:
            f = inferida
        leads.append({
            "id": c["id"], "ts": c["created_at"], "d": dia_de(c["created_at"]).isoformat(),
            "nome": nome_de(s), "tel": s.get("phone_number") or "",
            "origem": f, "origem_inf": bool(inferida), "etapa": nome_etapa.get(etapa_conv.get(c["id"]), "—"),
            "resp": (c["meta"].get("assignee") or {}).get("name") or "Sem responsável",
            "respondido": bool(c.get("first_reply_created_at")),
            "espera": c.get("waiting_since") or 0,   # >0: última mensagem é da paciente, sem resposta (equipe ou I.A.)
            "st": i["status"], "crm": i["crm"], "quem": i["quem"], "como": i["como"], "evid": i["evidencia"],
        })

    dias = []
    for k in range(DIAS):
        x = (inicio + timedelta(days=k)).date().isoformat()
        dias.append({"d": x,
                     "msg_in": d["serie"]["incoming_messages_count"].get(x, 0) or 0,
                     "msg_out": d["serie"]["outgoing_messages_count"].get(x, 0) or 0,
                     "frt": d["serie"]["avg_first_response_time"].get(x) or 0})

    def por_hora(dia0):
        h = d.get("horas") or {}
        return [{"h": k, "msg_in": (h.get("incoming_messages_count") or {}).get((dia0 + timedelta(hours=k)).strftime("%Y-%m-%d %H"), 0) or 0,
                 "msg_out": (h.get("outgoing_messages_count") or {}).get((dia0 + timedelta(hours=k)).strftime("%Y-%m-%d %H"), 0) or 0}
                for k in range(24)]

    def agentes(lst):
        out = [{"nome": d["agentes"].get(r["id"], f"#{r['id']}"), "conversas": r["conversations_count"],
                "resolvidas": r["resolved_conversations_count"], "primeira": r.get("avg_first_response_time"),
                "resposta": r.get("avg_reply_time")}
               for r in lst if r["conversations_count"] or r["resolved_conversations_count"] or r.get("avg_reply_time")]
        return sorted(out, key=lambda x: -x["conversas"])

    agendados = sorted(iso_para_dt(i["stage_entered_at"]).date().isoformat()
                       for i in d["kanban"] if i["funnel_stage"] == "agendado" and i.get("stage_entered_at"))
    return {
        "gerado_em": agora.strftime("%d/%m/%Y, %H:%M"), "hoje": hoje0.date().isoformat(), "hora": agora.strftime("%Hh%M"), "gerado_ts": ts(agora),
        "conversa_url": f"{BASE}/app/accounts/{ACC}/conversations/", "dias_ind": DIAS_IND,
        "utc_offset": OFFSET, "hora_n": agora.hour, "horas": {"hoje": por_hora(hoje0), "ontem": por_hora(ontem0)},
        "dias": dias, "leads": leads, "agendados": agendados,
        "funil": [{"nome": v["name"], "n": por_etapa.get(k, 0), "hoje": entrou_hoje.get(k, 0)} for k, v in etapas],
        "situacao": d["situacao"],
        "resumo": {"hoje": d["resumo_hoje"], "ontem": d["resumo_ontem"], "ontem_mh": d["resumo_ontem_mh"]},
        "agentes": {"hoje": agentes(d["agentes_hoje"]), "7d": agentes(d["agentes_7d"]), "30d": agentes(d["agentes_30d"])},
    }


def salvar_retrato(dados):
    pasta = os.path.join(PASTA, "historico")
    os.makedirs(pasta, exist_ok=True)
    hoje = [l for l in dados["leads"] if l["d"] == dados["hoje"]]
    retrato = {"gerado_em": agora.isoformat(), "leads_dia": len(hoje),
               "indicacoes_dia": sum(1 for l in hoje if l["st"] == "Sim"),
               "funil": {f["nome"]: f["n"] for f in dados["funil"]}, "situacao": dados["situacao"]}
    with open(os.path.join(pasta, f"{dados['hoje']}.json"), "w", encoding="utf-8") as f:
        json.dump(retrato, f, ensure_ascii=False, indent=1)


def gerar_html(dados, extra_topo=""):
    """extra_topo: HTML acrescentado ao lado de "Atualizado em" (na versão web: botão Atualizar / Sair)."""
    modelo = open(os.path.join(PASTA, "painel.html"), encoding="utf-8").read()
    logo = os.path.join(PASTA, "brand", "msarplo-mark-cream.png")
    logo_uri = "data:image/png;base64," + base64.b64encode(open(logo, "rb").read()).decode() if os.path.exists(logo) else ""
    js = json.dumps(dados, ensure_ascii=False).replace("</", "<\\/")
    html = modelo.replace("/*__DADOS__*/null", js).replace("__LOGO__", logo_uri)
    if extra_topo:
        html = html.replace('Atualizado em <span id="atual"></span>', 'Atualizado em <span id="atual"></span>' + extra_topo, 1)
    return html


def main():
    if "--so-html" in sys.argv and os.path.exists(os.path.join(PASTA, "historico", "_dados.json")):
        dados = json.load(open(os.path.join(PASTA, "historico", "_dados.json"), encoding="utf-8"))
    else:
        dados = montar(coletar())
        salvar_retrato(dados)
        with open(os.path.join(PASTA, "historico", "_dados.json"), "w", encoding="utf-8") as f:
            json.dump(dados, f, ensure_ascii=False)
    saida = os.path.join(PASTA, "dashboard.html")
    with open(saida, "w", encoding="utf-8") as f:
        f.write(gerar_html(dados))
    print(f"Dashboard gerado: {saida}")
    if "--abrir" in sys.argv:
        os.startfile(saida)


if __name__ == "__main__":
    main()
