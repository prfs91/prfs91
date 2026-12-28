#!/usr/bin/env python3
"""Mantém o README do perfil vivo. Só usa a biblioteca padrão do Python.

Cada parte só é desenhada se o trecho dela existir no README.

  perfil.py atualiza  data, estrelas, grafo de colaboradores, livro de visitas,
                      inspirações e o robô das contribuições
  perfil.py recebe    etiqueta e agradece uma visita nova (issue aberta)

Para incluir um colaborador ou uma inspiração, edite dados/perfil.json.
"""
import base64
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import urllib.request
from collections import Counter
from datetime import datetime
from html import escape
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
ASSETS = RAIZ / "assets"
READMES = {i: a for i, a in (("pt", RAIZ / "README.md"), ("en", RAIZ / "README.en.md")) if a.exists()}
DADOS = json.loads((RAIZ / "dados" / "perfil.json").read_text(encoding="utf-8"))
USUARIO = DADOS["usuario"]
REPO = os.environ.get("GITHUB_REPOSITORY", f"{USUARIO}/{USUARIO}")

FUNDO, BORDA, TEXTO, CINZA = "#0d1117", "#30363d", "#f0f6fc", "#9198a1"
AZUL, ROXO, VERDE = "#6495ED", "#A45BF0", "#14B8A6"
FONTE = "font-family=\"'Segoe UI',Ubuntu,'Helvetica Neue',Arial,sans-serif\""
LARGURA = 1200


# ------------------------------------------------------------------ GitHub ---

def pede(url, dados=None, metodo=None):
    cab = {"User-Agent": "perfil-prfs91", "Accept": "application/vnd.github+json"}
    if url.startswith("https://api.github.com") and os.environ.get("GH_TOKEN"):
        cab["Authorization"] = f"Bearer {os.environ['GH_TOKEN']}"
    corpo = json.dumps(dados).encode() if dados is not None else None
    req = urllib.request.Request(url, corpo, cab, method=metodo)
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read(), r.headers.get_content_type()


def api(caminho, dados=None, metodo=None):
    corpo, _ = pede(f"https://api.github.com/{caminho}", dados, metodo)
    return json.loads(corpo) if corpo else None


def foto(login, _cache={}):
    """Foto do perfil embutida no desenho, ou None se não der para baixar."""
    if login not in _cache:
        try:
            corpo, tipo = pede(f"https://github.com/{login}.png?size=160")
            _cache[login] = f"data:{tipo};base64,{base64.b64encode(corpo).decode()}"
        except OSError as erro:
            print(f"::warning::Sem a foto de {login}: {erro}")
            _cache[login] = None
    return _cache[login]


# ------------------------------------------------------------------ desenho ---

def texto(x, y, s, tam, cor=TEXTO, peso=400, ancora="middle"):
    return (f'<text x="{x:g}" y="{y:g}" font-size="{tam}" font-weight="{peso}" '
            f'fill="{cor}" text-anchor="{ancora}" {FONTE}>{escape(s)}</text>')


def etiqueta(x, y, s, tam, cor):
    """Nome em uma cápsula escura, legível no tema claro e no escuro."""
    w, h = len(s) * tam * .56 + 28, tam * 1.65
    return (f'<rect x="{x - w / 2:g}" y="{y - h / 2:g}" width="{w:g}" height="{h:g}" rx="{h / 2:g}" '
            f'fill="#161b22" stroke="{cor}" stroke-width="2"/>' + texto(x, y + tam * .35, s, tam, peso=600))


def curva(x1, y1, x2, y2, cor, grossura=3):
    m = (y1 + y2) / 2
    return (f'<path d="M{x1:g} {y1:g}C{x1:g} {m:g} {x2:g} {m:g} {x2:g} {y2:g}" '
            f'fill="none" stroke="{cor}" stroke-width="{grossura}" stroke-opacity=".85"/>')


def bolinha(login, x, y, r, cor):
    """Foto redonda com aro colorido; sem foto, mostra a inicial."""
    aro = f'<circle cx="{x:g}" cy="{y:g}" r="{r + 3.5:g}" fill="{FUNDO}" stroke="{cor}" stroke-width="4"/>'
    img = foto(login)
    if not img:
        return "<!--sem foto-->" + aro + texto(x, y + r * .32, login[0].upper(), int(r * .9), cor, 700)
    ident = re.sub(r"\W", "", login)
    return (f'<clipPath id="c{ident}"><circle cx="{x:g}" cy="{y:g}" r="{r:g}"/></clipPath>{aro}'
            f'<image href="{img}" x="{x - r:g}" y="{y - r:g}" width="{2 * r:g}" height="{2 * r:g}" '
            f'clip-path="url(#c{ident})" preserveAspectRatio="xMidYMid slice"/>')


def salva(caminho, svg):
    if "<!--sem foto-->" in svg and caminho.exists():
        return  # a foto não baixou agora: mantém o desenho anterior
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(svg + "\n", encoding="utf-8")


def salva_versao(pasta, nome, desenho):
    """Salva com um código do conteúdo no nome e devolve o nome do arquivo.

    Desenho novo ganha nome novo, e o navegador não mostra a imagem antiga.
    O código vem na frente para o Git comprimir bem as versões do mesmo desenho.
    """
    anterior = next(pasta.glob(f"???????-{nome}.svg"), None)
    if "<!--sem foto-->" in desenho and anterior:
        return anterior.name  # a foto não baixou agora: mantém o desenho anterior
    arquivo = f"{hashlib.sha1(desenho.encode()).hexdigest()[:7]}-{nome}.svg"
    pasta.mkdir(parents=True, exist_ok=True)
    (pasta / arquivo).write_text(desenho + "\n", encoding="utf-8")
    return arquivo


def svg(x, y, w, h, miolo, rotulo=""):
    nome = f' role="img" aria-label="{escape(rotulo)}"' if rotulo else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:g}" height="{h:g}" '
            f'viewBox="{x:g} {y:g} {w:g} {h:g}"{nome}>{miolo}</svg>')


class Quadro:
    """Desenho grande cortado em fatias: no README, cada fatia é um link.

    O fundo é transparente para as emendas não aparecerem em nenhum tema.
    """

    def __init__(self, pasta, altura):
        self.pasta, self.altura, self.itens, self.usados = ASSETS / pasta, altura, [], set()

    def poe(self, x1, y1, x2, y2, item):
        self.itens.append((min(x1, x2), y1, max(x1, x2), y2, item))

    def fatia(self, nome, x, y, w, h, link, rotulo, dica=""):
        miolo = "".join(i for x1, y1, x2, y2, i in self.itens
                        if x1 < x + w and x2 > x and y1 < y + h and y2 > y)
        arquivo = salva_versao(self.pasta, nome, svg(x, y, w, h, miolo, rotulo))
        self.usados.add(arquivo)
        pct = math.floor(w / LARGURA * 1e5) / 1e3
        origem = f"assets/{self.pasta.name}/{arquivo}"
        return (f'<a href="{link}"><img src="{origem}" align="top" width="{pct:g}%" '
                f'alt="{escape(rotulo)}"' + (f' title="{escape(dica)}"' if dica else "") + "></a>")

    def limpa(self):
        for f in self.pasta.glob("*.svg"):
            if f.name not in self.usados:
                f.unlink()


def linha(fatias):
    # Sem espaços entre as fatias, para as linhas do desenho se encontrarem
    return "<div>" + "".join(fatias) + "</div>"


def tem(trecho):
    """Algum README usa este trecho? Se não, a parte dele nem é desenhada."""
    return any(trecho in a.read_text(encoding="utf-8") for a in READMES.values())


def bloco(nome, conteudo):
    """Troca o trecho entre <!--nome:inicio--> e <!--nome:fim--> em cada README."""
    for idioma, arquivo in READMES.items():
        s = arquivo.read_text(encoding="utf-8")
        if f"<!--{nome}:inicio-->" not in s:
            continue
        novo = conteudo[idioma] if isinstance(conteudo, dict) else conteudo
        s, n = re.subn(rf"(<!--{nome}:inicio-->\n).*?(\n?<!--{nome}:fim-->)",
                       lambda m: m[1] + novo + "\n" + m[2].lstrip("\n"), s, flags=re.S)
        if n != 1:
            sys.exit(f"::error::Não achei o bloco '{nome}' em {arquivo.name}.")
        arquivo.write_text(s, encoding="utf-8")


# ------------------------------------------------------------------- partes ---

def data():
    """Data e hora do último commit feito por uma pessoa (ignora o robô)."""
    iso = subprocess.run(
        ["git", "log", "-1", "--perl-regexp", r"--author=^(?!github-actions\[bot\])",
         "--date=format-local:%Y-%m-%d %H:%M", "--format=%cd"],
        cwd=RAIZ, env={**os.environ, "TZ": "America/Belem"},
        capture_output=True, text=True, check=True).stdout.strip()
    d = datetime.strptime(iso, "%Y-%m-%d %H:%M")
    linhas = {
        "pt": (r"^\*\*Última modificação em:\*\*.*$", f"**Última modificação em:** {d:%d/%m/%Y} às {d:%H:%M} (Belém, UTC-3)"),
        "en": (r"^\*\*Last updated:\*\*.*$", f"**Last updated:** {d:%Y-%m-%d} at {d:%H:%M} (Belém, UTC-3)"),
    }
    for idioma in READMES:
        padrao, nova = linhas[idioma]
        s = READMES[idioma].read_text(encoding="utf-8")
        s, n = re.subn(padrao, lambda _: nova, s, flags=re.M)
        if n != 1:
            sys.exit(f"::error::Não achei a linha da data em {READMES[idioma].name}.")
        READMES[idioma].write_text(s, encoding="utf-8")
    print("Data:", linhas["pt"][1])


def estrelas():
    """Lê as estrelas, escreve nos READMEs e devolve {repo: total}."""
    padrao = r"(<!--estrelas:([\w.-]+?)-->)<kbd>⭐ (\d+)</kbd>"
    textos = {i: a.read_text(encoding="utf-8") for i, a in READMES.items()}
    total = {m[2]: int(m[3]) for s in textos.values() for m in re.finditer(padrao, s)}
    repos = set(total) | {p["repo"] for p in DADOS["colaboradores"]["projetos"]}
    for repo in sorted(repos):
        try:
            total[repo] = api(f"repos/{USUARIO}/{repo}")["stargazers_count"]
        except OSError as erro:
            print(f"::warning::Sem as estrelas de {repo}: {erro}")
    for i, a in READMES.items():
        a.write_text(re.sub(padrao, lambda m: f"{m[1]}<kbd>⭐ {total[m[2]]}</kbd>", textos[i]), encoding="utf-8")
    print("Estrelas:", total)
    return total


def grafo(total):
    """Roberta em cima, projetos no meio, pessoas embaixo."""
    projetos = DADOS["colaboradores"]["projetos"]
    nomes, papeis = DADOS["colaboradores"]["nomes"], DADOS["colaboradores"].get("papeis", {})
    projetos = sorted(projetos, key=lambda p: -total.get(p["repo"], 0))
    pessoas = list(dict.fromkeys(l for p in projetos for l in p["pessoas"]))
    q = Quadro("grafo", 530)

    larg = [len(p["repo"]) * 10.4 + 40 for p in projetos]
    vao = (LARGURA - sum(larg)) / (len(projetos) + 1)
    centros, x = [], vao
    for w in larg:
        centros.append(x + w / 2)
        x += w + vao
    passo = LARGURA / len(pessoas)
    lugar = {l: passo * (i + .5) for i, l in enumerate(pessoas)}

    for p, cx in zip(projetos, centros):
        q.poe(600, 150, cx, 220, curva(600, 158, cx, 220, p["cor"], 4))
        for l in p["pessoas"]:
            q.poe(cx, 284, lugar[l], 380, curva(cx, 284, lugar[l], 378, p["cor"]))
    q.poe(400, 0, 800, 170, bolinha(USUARIO, 600, 62, 54, ROXO) + etiqueta(600, 134, DADOS["nome"], 24, ROXO))
    for p, cx, w in zip(projetos, centros, larg):
        q.poe(cx - w / 2, 218, cx + w / 2, 286,
              f'<rect x="{cx - w / 2:g}" y="220" width="{w:g}" height="64" rx="18" fill="#161b22" '
              f'stroke="{p["cor"]}" stroke-width="3"/>'
              + texto(cx, 247, p["repo"], 18.5, peso=600)
              + texto(cx, 272, f'{p["emoji"]} ★ {total.get(p["repo"], 0)}', 16.5, CINZA))
    for l in pessoas:
        dono = next(p for p in projetos if l in p["pessoas"])
        q.poe(lugar[l] - passo / 2 + 1, 372, lugar[l] + passo / 2 - 1, 520,
              bolinha(l, lugar[l], 425, 45, dono["cor"]) + etiqueta(lugar[l], 487, nomes.get(l, l), 19.5, dono["cor"]))

    cortes = [0] + [(a + b) / 2 for a, b in zip(
        [c + w / 2 for c, w in zip(centros, larg)], [c - w / 2 for c, w in zip(centros[1:], larg[1:])])] + [LARGURA]
    linhas = [linha([q.fatia("topo", 0, 0, LARGURA, 190, f"https://github.com/{USUARIO}", DADOS["nome"])])]
    linhas.append(linha(
        q.fatia(f'projeto-{p["repo"]}', a, 190, b - a, 120, f'https://github.com/{USUARIO}/{p["repo"]}', p["repo"])
        for p, a, b in zip(projetos, cortes, cortes[1:])))
    gente = {idioma: linha(
        q.fatia(f"pessoa-{l}", passo * i, 310, passo, 220, f"https://github.com/{l}", nomes.get(l, l),
                f"{nomes.get(l, l)}: {papeis[l][idioma]}" if l in papeis else "")
        for i, l in enumerate(pessoas)) for idioma in READMES}
    q.limpa()
    bloco("grafo", {idioma: "\n".join(linhas + [g]) for idioma, g in gente.items()})
    print("Grafo:", len(projetos), "projetos e", len(pessoas), "pessoas")


# --- livro de visitas ---

ORIGENS = {"🔗": "LinkedIn", "💻": "commit ou PR", "📦": "projeto", "🗣": "recomendação",
           "🎓": "UFPA ou evento", "🔎": "pesquisa", "✨": "outro"}
ORIGENS_EN = {"commit ou PR": "commit or PR", "projeto": "project", "recomendação": "referral",
              "UFPA ou evento": "university or event", "pesquisa": "search", "outro": "other"}
NOS = {"matemática": AZUL, "dados": "#7C8CF8", "IA": ROXO, "inclusão": VERDE, "sensores": "#38BDF8", "robótica": "#F472B6"}
NOS_EN = {"matemática": "math", "dados": "data", "IA": "AI", "inclusão": "inclusion", "sensores": "sensors", "robótica": "robotics"}
NOS_PT = {en: pt for pt, en in NOS_EN.items()}
NOVA = f"https://github.com/{REPO}/issues/new?template="
FORMULARIOS = {"pt": NOVA + "livro-de-visitas.yml", "en": NOVA + "guestbook.yml"}
# Perguntas dos dois formulários que o script precisa ler
PERGUNTAS = {
    "Como você me achou?": "origem", "How did you find me?": "origem",
    "Em qual nó da minha mente você se conecta?": "tema", "Which node of my mind do you connect with?": "tema",
    "Posso te mostrar no grafo?": "mostrar", "May I show you in the graph?": "mostrar",
}
POR_LINHA, LINHAS_POR_NO = 6, 3  # tamanho de cada árvore: 17 pessoas e o convite


def respostas(corpo):
    """Lê o formulário da issue, em português ou inglês: {campo: resposta}."""
    partes = re.split(r"^### +(.+?)\s*$", corpo or "", flags=re.M)[1:]
    r = {}
    for pergunta, resposta in zip(partes[::2], partes[1::2]):
        campo = PERGUNTAS.get(pergunta.split(" / ")[0].strip())
        if campo:
            r.setdefault(campo, resposta.strip())
    return r


def origem(r):
    escolha = r.get("origem", "")
    return next((nome for emoji, nome in ORIGENS.items() if escolha.startswith(emoji)), "outro")


def visitas():
    """Quem assinou e foi aprovado (etiqueta 'aprovado') vira um nó."""
    try:
        issues = api(f"repos/{REPO}/issues?labels=aprovado&state=all&per_page=100")
    except OSError as erro:
        print(f"::warning::Não consegui ler o livro de visitas: {erro}")
        return
    lista, vieram = {}, Counter()
    for i in issues:
        r = respostas(i["body"])
        if "pull_request" in i or "origem" not in r or i["user"]["login"] in lista:
            continue
        vieram[origem(r)] += 1
        if "[x]" in r.get("mostrar", "").lower():
            no = r.get("tema", "").split(" / ")[0]
            no = NOS_PT.get(no, no)
            lista[i["user"]["login"]] = no if no in NOS else "dados"
    # Cada nó é uma árvore, com quem o escolheu embaixo, por ordem de chegada
    nos = {no: [l for l, escolhido in reversed(lista.items()) if escolhido == no] for no in NOS}

    usados, desenhos = set(), {i: desenha_visitas(nos, i) for i in READMES}
    for q, _ in desenhos.values():
        usados |= q.usados
    for q, _ in desenhos.values():
        q.usados = usados
        q.limpa()
    conteudo = {i: d for i, (_, d) in desenhos.items()}
    if vieram:
        pt = " · ".join(f"{o} ({n})" for o, n in vieram.most_common())
        en = " · ".join(f"{ORIGENS_EN.get(o, o)} ({n})" for o, n in vieram.most_common())
        rodape = {"pt": f"Como chegaram até aqui: {pt}", "en": f"How they got here: {en}"}
        conteudo = {i: f"{d}\n<p><sub>{rodape[i]}</sub></p>" for i, d in conteudo.items()}
    bloco("visitas", conteudo)
    print("Visitas aprovadas:", sum(vieram.values()))


def desenha_visitas(nos, idioma):
    """Desenha uma árvore por nó, uma embaixo da outra, e devolve (quadro, HTML).

    O nó fica no meio e as pessoas, embaixo dele. Quando a fileira enche, a
    árvore ganha outra: o tronco desce pelo vão entre a terceira e a quarta foto.
    """
    en = idioma == "en"
    fim, convite, oi = (".en", "you?", "Say hi") if en else ("", "você?", "Deixar um oi")
    w, meio, maximo = LARGURA / POR_LINHA, LARGURA / 2, POR_LINHA * LINHAS_POR_NO - 1
    alto_no, alto_fileira, tronco = 58, 172, meio + 2
    fileiras = {no: [(v[-maximo:] + [None])[i:i + POR_LINHA] for i in range(0, min(len(v), maximo) + 1, POR_LINHA)]
                for no, v in nos.items()}

    usados, html = set(), []
    for c, (no, arvore) in enumerate(fileiras.items()):
        # Um quadro por árvore: uma visita nova não mexe nos desenhos das outras
        q = Quadro("visitas", alto_no + alto_fileira * len(arvore))
        cor, nome_no = NOS[no], NOS_EN[no] if en else no
        rotulo = nome_no + (f" · {len(nos[no])}" if len(nos[no]) > maximo else "")
        larg, base = len(rotulo) * 10.5 + 34, alto_no
        q.poe(meio - larg / 2, 17, meio + larg / 2, base,
              f'<rect x="{meio - larg / 2:g}" y="17" width="{larg:g}" height="40" rx="20" fill="#161b22" stroke="{cor}" stroke-width="2.5"/>'
              + texto(meio, 43.5, rotulo, 18.5, peso=600))
        cortes = [[(f"no_{c}", 0, 0, LARGURA, alto_no, FORMULARIOS[idioma], nome_no)]]
        if len(arvore) > 1:
            fundo = base + alto_fileira * (len(arvore) - 1)
            q.poe(tronco - 2, base, tronco + 2, fundo, f'<path d="M{tronco:g} {base}V{fundo}" stroke="{cor}" stroke-width="3" stroke-opacity=".85"/>')
        for n, fileira in enumerate(arvore):
            topo, x0, fatias = base + alto_fileira * n, meio - w * len(fileira) / 2, []
            cy, origem_x = topo + 82, tronco if n else meio
            for k, login in enumerate(fileira):
                x = x0 + w * (k + .5)
                q.poe(origem_x, topo, x, cy - 45, curva(origem_x, topo, x, cy - 45, cor))
                if login:
                    nome = login if len(login) <= 17 else login[:16] + "…"
                    item = bolinha(login, x, cy, 41, cor) + etiqueta(x, cy + 61, "@" + nome, 16.5, cor)
                else:
                    item = (f'<circle cx="{x:g}" cy="{cy}" r="43" fill="none" stroke="{cor}" stroke-width="3" stroke-dasharray="7 8" stroke-opacity=".75"/>'
                            f'<path d="M{x - 13:g} {cy}h26M{x:g} {cy - 13}v26" stroke="{cor}" stroke-width="4" stroke-linecap="round"/>'
                            + texto(x, cy + 74, convite, 18.5, "#848d97"))
                q.poe(x - w / 2 + 1, cy - 45, x + w / 2 - 1, cy + 80, item)
                fatias.append((login or f"vaga_{c}", x0 + w * k, topo, w, alto_fileira,
                               f"https://github.com/{login}" if login else FORMULARIOS[idioma], f"@{login}" if login else oi))
            cortes.append(fatias)
        # As fatias são cortadas só depois de a árvore estar toda desenhada
        html += [linha(q.fatia(nome + fim, *resto) for nome, *resto in fatias).replace("<div>", '<div align="center">', 1)
                 for fatias in cortes]
        usados |= q.usados
    q.usados = usados
    return q, "\n".join(html)


def recebe():
    """Visita nova: põe as etiquetas e agradece. Nada vai para o README ainda."""
    issue = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))["issue"]
    r = respostas(issue["body"])
    if "origem" not in r:
        print("Não é uma visita.")
        return
    api(f"repos/{REPO}/issues/{issue['number']}/labels", {"labels": ["visita", f"veio: {origem(r)}"]})
    if "How did you find me?" in issue["body"]:
        recado = ("💙 So glad you stopped by! Your visit was recorded, and Roberta will read your message.\n\n"
                  "If you agreed to appear, your photo joins the graph once she approves it.\n\n"
                  "<sub>🤖 Automatic message</sub>")
    else:
        recado = ("💙 Que bom ter você por aqui! Sua visita foi registrada, e a Roberta vai ler o seu recado.\n\n"
                  "Se você marcou que pode aparecer, sua foto entra no grafo assim que ela aprovar.\n\n"
                  "<sub>🤖 Mensagem automática</sub>")
    api(f"repos/{REPO}/issues/{issue['number']}/comments", {"body": recado})
    print("Visita registrada.")


def inspiracoes():
    """Foto, nome do perfil e @usuário de quem inspirou, com link para o perfil."""
    usados, cartoes = set(), []
    for n, p in enumerate(DADOS["inspiracoes"]):
        login, nome, cor = p["login"], p["nome"], [AZUL, ROXO, VERDE][n % 3]
        try:
            nome = api(f"users/{login}").get("name") or nome
        except OSError as erro:
            print(f"::warning::Sem o nome atual de {login}: {erro}")
        curto = nome if len(nome) <= 28 else nome[:27] + "…"
        rotulo = f"{nome} (@{login})"
        miolo = (f'<rect x="1.5" y="1.5" width="397" height="77" rx="38.5" fill="{FUNDO}" stroke="{cor}" stroke-width="2.5"/>'
                 + bolinha(login, 42, 40, 26, cor)
                 + texto(84, 36, curto, 19, peso=700, ancora="start")
                 + texto(84, 60, "@" + login, 16.5, "#b7bfc8", ancora="start"))
        salva(ASSETS / "inspiracoes" / f"{login}.svg", svg(0, 0, 400, 80, miolo, rotulo))
        usados.add(f"{login}.svg")
        cartoes.append(f'<a href="https://github.com/{login}"><img src="assets/inspiracoes/{login}.svg" width="32%" alt="{escape(rotulo)}"></a>')
    bloco("inspiracoes", "\n".join(cartoes))
    for f in (ASSETS / "inspiracoes").glob("*.svg"):
        if f.name not in usados:
            f.unlink()


# --- robô seguidor de linha ---

def robo(destino):
    """As contribuições do ano desenham a pista; o robô segue e recolhe cada uma."""
    consulta = ("query($u:String!){user(login:$u){contributionsCollection{contributionCalendar{"
                "totalContributions weeks{contributionDays{weekday contributionCount contributionLevel}}}}}}")
    resposta = api("graphql", {"query": consulta, "variables": {"u": USUARIO}})
    cal = resposta["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    destino.mkdir(parents=True, exist_ok=True)
    n = cal["totalContributions"]
    salva(destino / "robo.svg", desenha_robo(
        cal, f"{n} contribuições no último ano viraram energia", "Robô seguidor de linha percorre as contribuições da Roberta"))
    salva(destino / "robo-en.svg", desenha_robo(
        cal, f"{n} contributions in the last year turned into energy", "Line-following robot drives over Roberta's contributions"))
    print("Robô:", cal["totalContributions"], "contribuições")


def desenha_robo(cal, legenda, rotulo):
    niveis = ["NONE", "FIRST_QUARTILE", "SECOND_QUARTILE", "THIRD_QUARTILE", "FOURTH_QUARTILE"]
    cores = ["#161b22", "#27498f", "#4a78d6", "#7fa8f5", "#c3d8ff"]
    P, L, X0, Y0, R = 16, 12.5, 40, 34, 7
    semanas = cal["weeks"]
    centro = lambda c, l: (X0 + c * P + L / 2, Y0 + l * P + L / 2)
    dias = {(c, d["weekday"]): (niveis.index(d["contributionLevel"]), d["contributionCount"])
            for c, s in enumerate(semanas) for d in s["contributionDays"]}
    ativos = {k: v[1] for k, v in dias.items() if v[1]}

    # Pista: passa por todos os dias com contribuição, coluna por coluna
    celulas, l = [(-1.6, 3)], 3
    colunas = sorted({c for c, _ in ativos})
    for i, c in enumerate(colunas):
        com = [a for b, a in ativos if b == c]
        a, b = min(com), max(com)
        alvo, fim = (a, b) if abs(l - a) <= abs(l - b) else (b, a)
        if l != alvo:
            antes = c - 1 if i == 0 or colunas[i - 1] < c - 1 else c
            celulas += [(antes, l), (antes, alvo)]
        celulas += [(c, alvo), (c, fim)]
        l = fim
    celulas.append((len(semanas) + .8, l))
    pontos = []
    for p in (centro(*c) for c in celulas):
        if not pontos or math.dist(p, pontos[-1]) > .01:
            # junta trechos retos seguidos
            if len(pontos) > 1:
                (ax, ay), (bx, by) = pontos[-2], pontos[-1]
                if abs((bx - ax) * (p[1] - by) - (by - ay) * (p[0] - bx)) < .01 and (bx - ax) * (p[0] - bx) + (by - ay) * (p[1] - by) > 0:
                    pontos.pop()
            pontos.append(p)

    d, comp, marcos = f"M{pontos[0][0]:g} {pontos[0][1]:g}", 0.0, []
    ini = pontos[0]
    for i in range(1, len(pontos)):
        p, ultimo = pontos[i], i == len(pontos) - 1
        r = 0
        if not ultimo:
            n = pontos[i + 1]
            volta = (p[0] - pontos[i - 1][0]) * (n[0] - p[0]) + (p[1] - pontos[i - 1][1]) * (n[1] - p[1]) < 0
            r = 0 if volta else min(R, math.dist(pontos[i - 1], p) / 2, math.dist(p, n) / 2)
        t = math.dist(ini, p)
        ux, uy = ((p[0] - ini[0]) / t, (p[1] - ini[1]) / t) if t else (0, 0)
        ate = (p[0] - ux * r, p[1] - uy * r)
        marcos.append((comp, ini, ate))
        comp += math.dist(ini, ate)
        d += f"L{ate[0]:.1f} {ate[1]:.1f}"
        ini = ate
        if r:
            t2 = math.dist(p, n)
            sai = (p[0] + (n[0] - p[0]) / t2 * r, p[1] + (n[1] - p[1]) / t2 * r)
            giro = 1 if ux * (n[1] - p[1]) - uy * (n[0] - p[0]) > 0 else 0
            d += f"A{r:g} {r:g} 0 0 {giro} {sai[0]:.1f} {sai[1]:.1f}"
            marcos.append((comp, ate, sai))
            comp += math.pi * r / 2
            ini = sai

    def quando(p):
        """Distância percorrida até o ponto da pista mais perto do dia p."""
        melhor = (1e9, 0)
        for s, a, b in marcos:
            t = math.dist(a, b)
            f = 0 if not t else max(0, min(1, ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / t ** 2))
            q = (a[0] + f * (b[0] - a[0]), a[1] + f * (b[1] - a[1]))
            melhor = min(melhor, (round(math.dist(p, q), 1), s + f * t))
        return melhor[1]

    anda, para = max(14, comp / 75), 3
    dur = anda + para
    fr = lambda s: s / comp * anda / dur
    repete = f'dur="{dur:.1f}s" repeatCount="indefinite"'
    LG, AL = X0 * 2 + len(semanas) * P, 214
    s = [f'<rect x="1" y="1" width="{LG - 2}" height="{AL - 2}" rx="18" fill="{FUNDO}" stroke="{BORDA}" stroke-width="1.6"/>',
         f'<defs><linearGradient id="g" x1="0" x2="1"><stop stop-color="{AZUL}"/><stop offset=".5" stop-color="{ROXO}"/><stop offset="1" stop-color="{VERDE}"/></linearGradient></defs>']
    for (c, w), (nivel, _) in sorted(dias.items()):
        if (c, w) not in ativos:
            x, y = centro(c, w)
            s.append(f'<rect x="{x - L / 2:g}" y="{y - L / 2:g}" width="{L}" height="{L}" rx="3" fill="{cores[0]}"/>')
    s.append(f'<path d="{d}" fill="none" stroke="#3d444d" stroke-width="2.5" stroke-linejoin="round"/>')
    ordem = sorted((quando(centro(*k)), k) for k in ativos)
    carga, soma, tot = [(0, 0)], 0, sum(ativos.values()) or 1
    for quanto, k in ordem:
        x, y = centro(*k)
        f = max(.0005, min(.985, fr(quanto)))
        cor = cores[max(1, dias[k][0])]
        s.append(f'<rect x="{x - L / 2:g}" y="{y - L / 2:g}" width="{L}" height="{L}" rx="3" fill="{cor}">'
                 f'<animate attributeName="fill" values="{cor};#ffffff;#2a1c4a;#2a1c4a" keyTimes="0;{f:.4f};{min(.99, f + .012):.4f};1" calcMode="discrete" {repete}/></rect>')
        soma += ativos[k]
        carga.append((f, soma / tot))
    s.append(f'<path d="{d}" fill="none" stroke="{ROXO}" stroke-width="3.5" stroke-linejoin="round" pathLength="1" stroke-dasharray="1 1.02">'
             f'<animate attributeName="stroke-dashoffset" values="1;0;0" keyTimes="0;{anda / dur:.4f};1" {repete}/></path>')
    # Bateria que carrega com cada contribuição
    bx, by, bl = X0, 168, 300
    limpa = [c for i, c in enumerate(carga) if i == 0 or c[0] > carga[i - 1][0]]
    s.append(f'<rect x="{bx}" y="{by}" width="{bl}" height="20" rx="6" fill="#161b22" stroke="#3d444d" stroke-width="1.6"/>'
             f'<rect x="{bx + bl + 2}" y="{by + 6}" width="5" height="8" rx="2" fill="#3d444d"/>'
             f'<rect x="{bx + 3}" y="{by + 3}" width="{bl - 6}" height="14" rx="4" fill="url(#g)">'
             f'<animate attributeName="width" calcMode="discrete" values="{";".join(f"{(bl - 6) * v:.1f}" for _, v in limpa)}" '
             f'keyTimes="{";".join(f"{t:.4f}" for t, _ in limpa)}" {repete}/></rect>')
    s.append(texto(bx + bl + 22, by + 15.5, "🔋 " + legenda, 14.5, "#b7bfc8", ancora="start"))
    # O robô, de frente para a direita
    s.append('<g><g transform="scale(1.12)">'
             '<rect x="-9" y="-12.5" width="8" height="4.6" rx="1.8" fill="#0b0d12" stroke="#8b949e" stroke-width="1"/>'
             '<rect x="-9" y="7.9" width="8" height="4.6" rx="1.8" fill="#0b0d12" stroke="#8b949e" stroke-width="1"/>'
             '<rect x="-12" y="-8.5" width="22" height="17" rx="5" fill="#8A2BE2" stroke="#d9c2ff" stroke-width="1.4"/>'
             '<rect x="-8" y="-4.5" width="9" height="9" rx="2" fill="#2a1c4a"/>'
             '<rect x="10" y="-7.5" width="4.5" height="15" rx="2" fill="#0b0d12" stroke="#5eead4" stroke-width="1"/>'
             '<g fill="#5eead4"><circle cx="12.3" cy="-4.4" r="1.4"/><circle cx="12.3" cy="0" r="1.4"/><circle cx="12.3" cy="4.4" r="1.4"/>'
             '<animate attributeName="opacity" values="1;.35;1" dur=".9s" repeatCount="indefinite"/></g></g>'
             f'<animateMotion path="{d}" rotate="auto" calcMode="linear" keyPoints="0;1;1" keyTimes="0;{anda / dur:.4f};1" {repete}/></g>')
    return svg(0, 0, LG, AL, "".join(s), rotulo)


def atualiza():
    data()
    total = estrelas()
    if tem("<!--grafo:inicio-->"):
        grafo(total)
    if tem("<!--visitas:inicio-->"):
        visitas()
    if tem("<!--inspiracoes:inicio-->"):
        inspiracoes()
    if os.environ.get("SAIDA") and tem("/output/robo"):
        try:
            robo(Path(os.environ["SAIDA"]))
        except (OSError, KeyError, TypeError) as erro:
            print(f"::warning::O robô ficou como estava: {erro}")


if __name__ == "__main__":
    {"atualiza": atualiza, "recebe": recebe}[sys.argv[1]]()
