"""
Detecta, para cada conversa/lead, se o paciente veio por indicação e quem indicou.

Fontes, em ordem de confiança:
  1. Campo "fonte"/"origem" = "Indicação" no CRM.
  2. Respostas do formulário de cadastro ("Como conheceu o Dr. Luciano?" /
     "qual o nome da pessoa que indicou você?").
  3. Frases da paciente: "vim por indicação", "fulana me indicou", "indicação da X"...
  4. Resposta da paciente logo após a equipe perguntar "indicação de quem?".
"""
import re

FLAGS = re.I | re.U

# ---- rótulos do formulário (retirados do texto antes de procurar "indicação")
R_COMO = re.compile(r"como conheceu o\s+d(?:r|ra)\.?\s*luciano\s*\??\s*(?:\((?:redes sociais|redes)[^)]*\))?\s*[:\-–]?", FLAGS)
R_QUEM = re.compile(r"\(?\s*caso tenha sido por indica[çc][ãa]o,?\s*qual (?:o|é o) nome da pessoa que (?:te |lhe )?indicou(?: voc[êe])?\s*\??\s*\)?\s*[:\-–]?"
                    r"|nome (?:da pessoa )?(?:de quem|que) (?:te |lhe )?indicou\s*[:\-–]?", FLAGS)
R_FIM_FORM = re.compile(r"^\s*(desde j[áa]|obrigad|agrade[çc]o|aguardamos|segue|chave pix|pix\b|comprovante|valor da consulta)", FLAGS)
R_CAMPO = re.compile(r"^\s*(nome completo|data de nascimento|e-?mail|rg|cpf|estado civil|profiss[ãa]o|endere[çc]o)\b[^:]*:", FLAGS)

# ---- frases de indicação
R_NAO_REFERRAL = re.compile(
    r"contraindica|t[ée]cnicas? indicad|indicad[ao]s? (?:para|pra|no|na|ao|à|pós|pos)\b|indica[çc][õo]es da cirurgia|qual seria a indica|"
    r"(?:dr\.?|doutor|m[ée]dico|ele)\s+(?:at[ée]\s+)?(?:me\s+)?indic(?:ou|a|aria|ar)\b(?!\s+(?:o|a)\s+(?:dr|doutor))|"
    r"(?:me|nos|vcs?|voc[êe]s?)\s+indica(?:r|sse|m)?\b(?!\w)|"
    r"(?:pode|podem|poderia|poderiam)\s+(?:me\s+|nos\s+)?indicar|o que (?:vc|voc[êe]) indica|oque vc indica|indica[çc][ãa]o,?\s+etc|,\s*indica[çc][ãa]o\s*,", FLAGS)
R_SIM = re.compile(
    r"(?<!contra)\bindica[çc](?:ã|a)o\b|\bindica[çc]ao\b|\bindiccao\b|"
    r"\b(?:me|a|o|que|quem|ela|ele|qm)\s+(?:me\s+)?(?:o\s+|a\s+)?indicou\b|"
    r"\bindicad[ao]\s+(?:pel[ao]s?|por)\b|\bfui indicad[ao]\b|\bme indicaram\b", FLAGS)
R_NEG = re.compile(r"\b(?:n[ãa]o|nao|sem)\s+(?:foi\s+|fui\s+|tenho\s+|tive\s+|houve\s+)?(?:por\s+)?(?:uma\s+)?indica", FLAGS)
R_CANAL = re.compile(r"instagram|instragram|\binsta\b|google|an[úu]ncio|facebook|internet|redes? socia|\bsite\b|tik ?tok|youtube|pesquis", FLAGS)

R_QUEM_TXT = [
    re.compile(r"quem (?:me )?indicou (?:foi|é)\s+(.{2,70})", FLAGS),
    re.compile(r"indica[çc][ãa]o\s*(?:[:\-–,]\s*|d[aoe]s?\s+|\(\s*|\s+(?=(?-i:[A-ZÀ-Ú])))(.{2,70})", FLAGS),
    re.compile(r"indicad[ao]\s+(?:pel[ao]s?|por)\s+(.{2,70})", FLAGS),
    re.compile(r"(?:foi|é)\s+(?:a|o)\s+(.{2,45}?)\s+que\s+(?:me\s+)?(?:o\s+|a\s+)?indicou", FLAGS),
    re.compile(r"(?:^|[.!?\n]\s*)((?:minha|meu|uma|um|a|o)\s.{2,45}?)\s+me\s+indicou", FLAGS),
    re.compile(r"conheci (?:atrav[ée]s|por meio|pel[ao]) d?[aoe]?\s*(.{2,60})", FLAGS),
]
# Indicação dita sem a palavra "indicação"
R_PARENTE = re.compile(
    r"\b(amig[ao]s?|irm[ãa]s?|prim[ao]s?|sobrinh[ao]s?|cunhad[ao]s?|colegas?|vizinh[ao]s?|tias?|m[ãa]e|filh[ao]s?|nora|sogr[ao]|"
    r"conhecid[ao]s?|esposa|namorad[ao]|marido|chefe|patroa|cliente)\b[^.!?\n]{0,45}?\b(fez|fizeram|operou|operaram|é paciente|foi paciente|"
    r"se consultou|consultou|tratou|faz acompanhamento)\b[^.!?\n]{0,35}?(\bcom (ele|voc[êe]s|vcs|o dr\.?|o doutor|o luciano|a equipe)\b|\ba[ií]\b|\baqui\b|na cl[íi]nica)", FLAGS)
R_RECOMENDA = re.compile(r"\b(vim|venho|cheguei|foi|por|tive|recebi)\s+(uma\s+|a\s+)?recomenda[çc][ãa]o\b|\brecomend(ou|aram)\s+(ele|o dr|o doutor|voc|vcs|a cl[íi]nica|o luciano)|"
                         r"\b(muito\s+)?bem recomendad[ao]|me passou (o |seu |teu )?(contato|n[úu]mero|whats)|me deu (o |seu )?(contato|n[úu]mero)", FLAGS)
# Equipe registrando a indicação na conversa ("como você veio por indicação da Ana…")
R_EQUIPE_IND = re.compile(r"(?:voc[êe]|vc)\s+(?:veio|chegou|é)\s+(?:por |uma |de )?indica[çc][ãa]o(?:\s+d[aoe]s?\s+([^,.!?\n]{2,40}))?|por (?:voc[êe] )?ter vindo por indica[çc][ãa]o", FLAGS)
R_JA_PACIENTE = re.compile(r"\b(sou|fui|j[áa] sou|j[áa] fui)\s+(ex[- ]?)?paciente\b|\bex[- ]paciente\b|j[áa] (fiz|operei|consultei) com (ele|o dr|voc)", FLAGS)
R_NOME = re.compile(r"^(?:(?:a|o)\s+)?(?:d(?:r|ra)\.?\s+)?(?-i:[A-ZÀ-Ú])[\wÀ-ú]+(?:\s+(?:d[aeo]s?\s+)?(?-i:[A-ZÀ-Ú(])[\wÀ-ú()]*){0,5}\s*(?:\([^)]*\))?$", FLAGS)
R_NAO_NOME = re.compile(r"^(redes?|pesquis|academia|amig|ningu|nenhum|n[ãa]o|nao|sim|ok|google|insta|face|site|tik|you|internet|an[úu]ncio|vi\b|conhe[çc]o)", FLAGS)

# Origem pela primeira mensagem (mensagens prontas dos anúncios / bio / site)
R_MSG_INSTA = re.compile(r"conheci o d(?:r|ra)\.?\s*luciano(?: grisotto)?\s+(?:no|pelo) instagram", FLAGS)
R_MSG_ANUNCIO = re.compile(r"^ol[áa]!? tenho interesse em|posso ter mais informa[çc][õo]es sobre isso|quais s[ãa]o os pre[çc]os dos procedimentos|"
                           r"mais informa[çc][õo]es sobre o planejamento cir[úu]rgico", FLAGS)
R_MSG_SITE = re.compile(r"vim atrav[ée]s do site|vim pelo site|pelo seu site|no site", FLAGS)


def origem_primeira_mensagem(mensagens):
    for m in mensagens:
        if m.get("message_type") == 0 and not m.get("private") and (m.get("content") or "").strip():
            t = m["content"].strip()
            if R_MSG_INSTA.search(t):
                return "Instagram"
            if R_MSG_ANUNCIO.search(t):
                return "Meta Ads - Mensagem"
            if R_MSG_SITE.search(t):
                return "Site"
            return ""
    return ""


R_PERGUNTA = re.compile(r"indica[çc][ãa]o de quem|quem (?:te |lhe |a |o )?indicou|nome de quem (?:te |lhe )?indicou|veio por indica[^?]*\?|"
                        r"como (?:voc[êe] |vc )?(?:conheceu|chegou at[ée]|ficou sabendo|nos encontrou)", FLAGS)


def _limpa(s, n=70):
    s = re.sub(r"\s+", " ", s or "").strip(" .,:;-–()!?\"'")
    s = re.split(r"(?<!\bdr)(?<!\bdra)[.!?\n]|,\s*e\s|,\s*mas\s|,\s*que\s| e gostaria| gostaria| queria| e queria| para | pra | fez | e estava", s, maxsplit=1)[0].strip(" .,:;-–!?")
    if s.count("(") > s.count(")"):
        s += ")"
    return s[:n].strip()


def parse_formulario(texto):
    """Devolve (como_conheceu, quem_indicou) se a mensagem contém o formulário."""
    if not (R_COMO.search(texto) or R_QUEM.search(texto)):
        return None
    t = R_QUEM.sub("\n<<QUEM>>", R_COMO.sub("\n<<COMO>>", texto))
    out = {"COMO": "", "QUEM": ""}
    for parte in re.split(r"(?=<<(?:COMO|QUEM)>>)", t):
        m = re.match(r"<<(COMO|QUEM)>>(.*)", parte, re.S)
        if not m:
            continue
        linhas = []
        for l in m.group(2).splitlines():
            if R_FIM_FORM.match(l) or R_CAMPO.match(l):
                break
            if l.strip():
                linhas.append(l.strip())
        out[m.group(1)] = " ".join(linhas)[:150].strip(" :-–()")
    return out["COMO"], out["QUEM"]


def quem_de(texto):
    for r in R_QUEM_TXT:
        m = r.search(texto)
        if m:
            q = _limpa(m.group(1))
            if q and not R_CANAL.search(q) and not re.match(r"^(o\s+)?d(?:r|ra|outor)\.?\s*luciano", q, FLAGS) and not re.match(r"^(n[ãa]o|nao|etc|desconto|tem|j[áa]|queria|gostaria|quero|pode|podem|vim|sou|mas|e|estou|tenho|qual|quanto|valor|sim)\b", q, FLAGS):
                return q
    return ""


def classificar(mensagens, fonte=""):
    """
    mensagens: lista cronológica de dicts {message_type (0=paciente,1=equipe), private, content}.
    Retorna dict: status ('Sim'|'Não'|'Sem informação'), quem, como, evidencia.
    """
    res = {"status": "Sem informação", "quem": "", "como": "", "evidencia": ""}
    if fonte and "indica" in fonte.lower():
        res.update(status="Sim", evidencia=f"Campo do CRM: {fonte}")
    elif fonte:
        res["como"] = fonte

    def sim(quem, ev):
        if quem and re.fullmatch(r"\W*(por\s+)?indica[çc][ãa]o\W*", quem, FLAGS):
            quem = ""
        res["status"] = "Sim"
        if quem and not res["quem"]:
            res["quem"] = quem
        if not res["evidencia"] or res["evidencia"].startswith("Campo"):
            res["evidencia"] = ev[:220]

    pergunta_pendente = False
    for msg in mensagens:
        txt = msg.get("content") or ""
        if msg.get("private") or msg.get("message_type") == 1:
            # equipe: nota interna ou resposta que registra a indicação
            for f in re.split(r"(?<=[.!\n])", txt):
                m = R_EQUIPE_IND.search(f)
                if m and "?" not in f:
                    q = _limpa(m.group(1) or "")
                    sim("" if re.match(r"^(quem|algu[ée]m)\b", q, FLAGS) else q,
                        ("Nota interna" if msg.get("private") else "Mensagem da equipe") + f": “{f.strip()[:170]}”")
                    break
                if msg.get("private") and R_SIM.search(f) and not R_NEG.search(f) and not R_NAO_REFERRAL.search(f):
                    sim(quem_de(f), f"Nota interna: “{f.strip()[:170]}”")
                    break
            if msg.get("message_type") == 1 and not msg.get("private"):
                pergunta_pendente = bool(R_PERGUNTA.search(txt)) and not re.search(r"nome completo", txt, FLAGS)
            continue
        if msg.get("message_type") != 0 or not txt.strip():
            continue

        form = parse_formulario(txt)
        if form:
            como, quem = form
            if como:
                res["como"] = _limpa(como, 90)
            if como and re.search(r"indica|amig|conhecid|paciente|irm[ãa]|m[ãa]e|tia|prima|filh|colega", como, FLAGS) and not R_NEG.search(como):
                quem_ok = quem and not re.match(r"^(n[ãa]o|nao)\b", quem, FLAGS)
                q = (quem_de(quem) or _limpa(quem)) if quem_ok else quem_de(como)
                sim(q, f"Formulário: “{como}” / quem indicou: “{quem or '—'}”")
                if re.match(r"^(n[ãa]o|nao)\s+(me\s+)?lembr", quem or "", FLAGS):
                    res["quem"] = res["quem"] or "(não lembra o nome)"
            elif quem and not R_CANAL.search(quem) and not re.match(r"^(n[ãa]o|nao)\b", quem, FLAGS):
                sim(quem_de(quem) or _limpa(re.sub(r"^(conheci (atrav[ée]s|por meio) d[aoe]\s*|minha amiga\s*)", "", quem, flags=FLAGS) or quem),
                    f"Formulário: quem indicou: “{quem}”")
            elif como and not R_CANAL.search(como) and R_NOME.match(como.strip(" .")) and not R_NAO_NOME.match(como.strip()):
                sim(_limpa(como), f"Formulário: “Como conheceu?” → “{como}”")
            elif (como and R_CANAL.search(como)) or (quem and R_CANAL.search(quem)) or (como and not quem):
                if res["status"] != "Sim":
                    res["status"] = "Não"
                    res["como"] = _limpa(como or quem, 90)
                    res["evidencia"] = f"Formulário: “{como or quem}”"
            pergunta_pendente = False
            continue

        if pergunta_pendente:
            pergunta_pendente = False
            resp = txt.strip()
            if R_JA_PACIENTE.search(resp):
                if res["status"] != "Sim":
                    res.update(status="Não", como="Já é paciente", evidencia=f"Resposta: “{resp[:150]}”")
                continue
            if re.match(r"^(n[ãa]o|nao)\b", resp, FLAGS) or R_CANAL.search(resp):
                if res["status"] != "Sim":
                    res.update(status="Não", como=_limpa(resp, 90), evidencia=f"Resposta à pergunta de indicação: “{resp[:150]}”")
            elif len(resp) <= 120:
                sim(quem_de(resp) or _limpa(re.sub(r"^(foi\s+)?(a|o)\s+", "", resp, flags=FLAGS)),
                    f"Resposta à pergunta “indicação de quem?”: “{resp[:150]}”")
                continue

        if R_JA_PACIENTE.search(txt) and res["status"] == "Sem informação":
            res.update(status="Não", como="Já é paciente", evidencia=f"Mensagem da paciente: “{txt.strip()[:180]}”")
        m2 = R_PARENTE.search(txt) or R_RECOMENDA.search(txt)
        if m2 and not R_NEG.search(txt):
            f = next((f for f in re.split(r"(?<=[.!?\n])", txt) if (R_PARENTE.search(f) or R_RECOMENDA.search(f))), txt).strip()
            mp = R_PARENTE.search(f)
            sim(quem_de(f) or (_limpa(re.sub(r"^.*?\b(?=(minha|meu|uma|um)\s)", "", f[:mp.end(1)], flags=FLAGS)) if mp else ""),
                f"Mensagem da paciente: “{f[:180]}”")
        if R_SIM.search(txt) and not R_NEG.search(txt):
            frases = [f for f in re.split(r"(?<=[.!?\n])", txt) if R_SIM.search(f)]
            frases = [f for f in frases if not R_NAO_REFERRAL.search(f)]
            if frases:
                f = frases[0].strip()
                sim(quem_de(f), f"Mensagem da paciente: “{f[:180]}”")
        elif R_NEG.search(txt) and res["status"] == "Sem informação":
            res.update(status="Não", evidencia=f"Mensagem da paciente: “{txt.strip()[:180]}”")
    return res
