"""Entende os pedidos em português. Só texto entra e só dados saem: nada é executado aqui."""
import difflib
import re
import unicodedata
from datetime import datetime, timedelta


def normalizar(texto):
    texto = unicodedata.normalize("NFD", texto.lower().replace("-", " ").replace("_", " "))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    texto = re.sub(r"(?<=\d)h(?=\d)", ":", texto)
    texto = re.sub(r"(?<=\d)h(?:rs?|s)?\b", " horas", texto)
    texto = re.sub(r"[^\w\s:%./]", " ", texto)
    texto = re.sub(r"[.:/]+(?=\s|$)", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


# ---------------------------------------------------------------- números falados
_UNID = {p: i for i, p in enumerate(
    "zero um dois tres quatro cinco seis sete oito nove dez onze doze treze quatorze quinze "
    "dezesseis dezessete dezoito dezenove".split())}
_UNID.update(uma=1, duas=2, catorze=14, meia=6)
_DEZ = {p: (i + 2) * 10 for i, p in enumerate(
    "vinte trinta quarenta cinquenta sessenta setenta oitenta noventa".split())}
_DEZ.update(cem=100)


def trocar_numeros(texto):
    """'volume quarenta e cinco' -> 'volume 45'. 'um'/'uma' só viram número antes de unidade de tempo."""
    p, saida, i = texto.split(), [], 0
    while i < len(p):
        atual, prox = p[i], p[i + 1] if i + 1 < len(p) else ""
        if atual in _DEZ:
            n = _DEZ[atual]
            if n < 100 and prox == "e" and i + 2 < len(p) and 0 < _UNID.get(p[i + 2], 0) < 10:
                n, i = n + _UNID[p[i + 2]], i + 2
            saida.append(str(n))
        elif atual in ("um", "uma", "meia"):
            if re.match(r"(minuto|hora|segundo)", prox) and atual != "meia":
                saida.append("1")
            else:
                saida.append(atual)
        elif atual in _UNID:
            saida.append(str(_UNID[atual]))
        else:
            saida.append(atual)
        i += 1
    return " ".join(saida)


# ---------------------------------------------------------------- palavra de ativação
_NOMES = r"(?:edith|edite|edit|edita|e dite|idite)"
_ATIVA = re.compile(rf"^(?:(?:ei|oi|ola|hey) )?{_NOMES}\b\s*(.*)$")


def separar_ativacao(texto):
    """None se não chamou a EDITH; senão, o pedido que veio depois do nome ('' se só chamou)."""
    m = _ATIVA.match(normalizar(texto))
    return None if not m else m.group(1).strip()


# ---------------------------------------------------------------- confirmação
def sim_ou_nao(texto):
    t = normalizar(texto)
    t = re.sub(rf"^{_NOMES}\s+", "", t)
    if re.search(r"\b(nao|cancela|cancelar|para|deixa|esquece|negativo)\b", t):
        return False
    if re.fullmatch(r"(sim|isso|claro|confirmo|confirma|confirmar|pode|pode sim|pode ir|pode fazer|positivo|"
                    r"com certeza|sim pode|sim confirmo|isso mesmo|ok)( por favor)?", t):
        return True
    return None


# ---------------------------------------------------------------- horários
def _quando(t, agora):
    """(datetime, texto sem o horário) ou (None, t)."""
    if m := re.search(r"(?<!\bas )\b(?:daqui a |em |daqui |)(meia hora|(\d+) (segundo|minuto|hora)s?(?: e (meia|(\d+)(?: minutos?)?))?)\b", t):
        if m[1] == "meia hora":
            d = timedelta(minutes=30)
        else:
            d = {
                "segundo": timedelta(seconds=1), "minuto": timedelta(minutes=1), "hora": timedelta(hours=1)}[m[3]] * int(m[2])
            if m[4] and m[3] == "hora":
                d += timedelta(minutes=30 if m[4] == "meia" else int(m[5]))
        return agora + d, (t[:m.start()] + " " + t[m.end():])
    dia = 1 if re.search(r"\bamanha\b", t) and not re.search(r"\b(da|de) amanha\b", t) else None
    if m := re.search(r"\b(?:as|a|ao|para as|pras) (meio dia|meia noite|(\d{1,2})(?::(\d{2})| e (meia|\d{1,2}))?)"
                      r"(?: horas?)?(?: e (meia|\d{1,2})(?: minutos?)?)?(?: (?:da|de) (manha|tarde|noite))?\b", t):
        if m[1] == "meio dia":
            h, mi = 12, 0
        elif m[1] == "meia noite":
            h, mi = 0, 0
        else:
            h = int(m[2])
            extra = m[3] or m[4] or m[5] or "0"
            mi = 30 if extra == "meia" else int(extra)
            if m[6] in ("tarde", "noite") and h < 12:
                h += 12
        if h == 24:
            h = 0
        if h > 23 or mi > 59:
            return None, t
        alvo = agora.replace(hour=h, minute=mi, second=0, microsecond=0)
        if dia:
            alvo += timedelta(days=1)
        elif alvo <= agora:
            # "às 7" dito às 15h: hoje às 19h, se ninguém falou o período; senão, amanhã
            tarde = alvo + timedelta(hours=12)
            alvo = tarde if (h < 12 and m[1] != "meia noite" and not m[6] and tarde > agora
                             and tarde.date() == agora.date()) else alvo + timedelta(days=1)
        resto = t[:m.start()] + " " + t[m.end():]
        return alvo, re.sub(r"\b(amanha|hoje)\b", " ", resto)
    return None, t


_SEMANA = {"segunda": 0, "terca": 1, "quarta": 2, "quinta": 3, "sexta": 4, "sabado": 5, "domingo": 6}
_MES = {m: i + 1 for i, m in enumerate("janeiro fevereiro marco abril maio junho julho agosto setembro outubro novembro dezembro".split())}


def dia_falado(t, agora):
    """(meia-noite do dia citado, texto sem a data) ou (None, t)."""
    hoje = agora.replace(hour=0, minute=0, second=0, microsecond=0)
    if m := re.search(r"\b(?:para |pra |de )?(depois de amanha|amanha|hoje)\b(?! de manha)?", re.sub(r"(da|de) amanha\b", "de xmanha", t)):
        n = {"hoje": 0, "amanha": 1}.get(m[1], 2)
        t = re.sub(r"\b(?:para |pra |de )?" + m[1] + r"\b", " ", t, count=1)
        return hoje + timedelta(days=n), t
    if m := re.search(r"\b(?:(?:para|pra|na|no|nesta|neste|essa|esse|a|o|proxima|proximo) )*(segunda|terca|quarta|quinta|sexta|sabado|domingo)(?: feira)?(?: que vem)?\b", t):
        n = (_SEMANA[m[1]] - hoje.weekday()) % 7 or 7
        return hoje + timedelta(days=n), t[:m.start()] + " " + t[m.end():]
    if m := re.search(r"\b(?:para |pra |no )?(?:o )?dia (\d{1,2})(?: (?:de|do) (" + "|".join(_MES) + r"|\d{1,2}))?\b", t):
        dia, mes, ano = int(m[1]), hoje.month, hoje.year
        if m[2]:
            mes = _MES.get(m[2]) or int(m[2])
        elif dia < hoje.day:
            mes += 1
        if mes > 12:
            mes, ano = mes - 12, ano + 1
        try:
            alvo = hoje.replace(year=ano, month=mes, day=dia)
        except ValueError:
            return None, t
        if alvo < hoje:
            alvo = alvo.replace(year=ano + 1)
        return alvo, t[:m.start()] + " " + t[m.end():]
    return None, t


def _compromisso(t, agora):
    """(quando, dia inteiro?, título)"""
    dia, resto = dia_falado(t, agora)
    if dia and dia.date() != agora.date():
        quando, resto2 = _quando(resto, dia)
        if quando and quando.date() != dia.date():
            quando = quando.replace(year=dia.year, month=dia.month, day=dia.day)
        if quando and quando.hour < 7 and not re.search(r"\b(manha|madrugada)\b", t):
            quando += timedelta(hours=12)  # "amanhã às 3" quase nunca é de madrugada
    else:
        quando, resto2 = _quando(resto, agora)
    titulo = re.sub(r"\b(?:na|no|em|a|para a|pra) (?:minha |meu )?(?:agenda|calendario)\b", " ", resto2 if quando else resto)
    titulo = _limpar_lembrete(re.sub(r"\b(?:da|de) (?:manha|tarde|noite)\b", " ", titulo))
    if quando:
        return quando, False, titulo
    return (dia.replace(hour=9), True, titulo) if dia else (None, False, titulo)


def _limpar_lembrete(t):
    t = re.sub(r"\s+", " ", t).strip()
    return re.sub(r"^(?:(?:de|para|pra|que|que eu|eu) )+|(?: (?:de|para|pra|que))+$", "", t).strip()


# ---------------------------------------------------------------- pedidos
_CORTESIA = re.compile(r"^(?:(?:por favor|por gentileza|voce pode|voce poderia|pode|poderia|consegue|quero que voce|eu quero que voce|agora) )+")
_FIM = re.compile(r"(?: (?:por favor|por gentileza|para mim|pra mim|ai|agora|edith))+$")
_ABRIR = r"(?:abra|abre|abrir|inicie|inicia|iniciar|execute|executa|executar)"
_FECHAR = r"(?:feche|fecha|fechar|encerre|encerra)"


def _com_acentos(original, trecho):
    """Devolve ao trecho os acentos e maiúsculas que a pessoa usou."""
    palavras = {}
    for w in re.findall(r"[\w%]+", original):
        palavras.setdefault(normalizar(w), w)
    return " ".join(palavras.get(w, w) for w in trecho.split())


def interpretar(texto, agora=None):
    """Como _interpretar, com os textos livres do jeito que a pessoa escreveu."""
    r = _interpretar(texto, agora)
    if r:
        for k in ("texto", "busca", "frase", "pedido", "nome"):
            if r[0] == "anotar":  # nota: do jeito que foi escrita, com pontuação
                partes = texto.strip().split(None, 1)
                if len(partes) > 1 and normalizar(partes[1]) == normalizar(r[1]["texto"]):
                    r[1]["texto"] = partes[1]
                    break
            if r[1].get(k) and r[1][k] != "tempo encerrado":
                r[1][k] = _com_acentos(texto, r[1][k])
    return r


def _interpretar(texto, agora=None):
    """Devolve (acao, dados) ou None quando não é um comando local."""
    agora = agora or datetime.now()
    bruto = normalizar(texto)
    bruto = re.sub(rf"^(?:(?:ei|oi|ola) )?{_NOMES} ", "", bruto)
    bruto = re.sub(r"^abril (?=(?:o|os|a|as) )", "abre ", bruto)  # "abre o" costuma ser ouvido como "abril o"
    bruto = re.sub(r"\bcomputadores\b", "computador", bruto)
    t = _FIM.sub("", _CORTESIA.sub("", bruto))
    n = trocar_numeros(t)

    def eh(p, s=n):
        return re.fullmatch(p, s)

    if eh(r"(oi|ola|bom dia|boa tarde|boa noite|voce esta ai|esta ai|tudo bem)"):
        return "saudar", {}
    if eh(r"(ajuda|o que voce (sabe|consegue) fazer|quais( sao)?( os)?( seus)? comandos|comandos)"):
        return "ajuda", {}
    if eh(r"(me diga |me fala |diga )?(que horas sao|qual( e)? o horario|que hora e|horas|qual( e)? a hora)"):
        return "hora", {}
    if eh(r"(me diga |me fala )?(que dia (e hoje|e|da semana e hoje)|qual( e)? a data( de hoje)?|data de hoje|hoje e que dia)"):
        return "data", {}
    if eh(r"(silencio|quieta|pare de falar|para de falar|cala a boca|cale se)"):
        return "calar", {}
    if eh(r"(pare de ouvir|para de ouvir|pare de escutar|para de escutar|desligue o microfone|desliga o microfone)"):
        return "parar_escuta", {}
    if eh(r"(encerrar|encerre|desligar|desligue|fechar|feche)( o| a)? (assistente|sistema|edith|aplicativo)|tchau|ate logo"):
        return "sair", {}

    # volume e música
    vol = r"(?:o )?(?:volume|som)"
    if m := eh(rf"(?:(?:coloca|coloque|bota|deixa|deixe|ponha|poe|aumenta|aumente|abaixa|abaixe|baixa|baixe|diminui|diminua|ajuste|ajusta|mude|muda) )?{vol}(?: (?:em|no|para|pra|a|ate|para o|pro))? (\d{{1,3}})(?: ?%| por cento)?"):
        return "volume", {"nivel": min(int(m[1]), 100)}
    if eh(rf"(coloca|coloque|bota|deixa|deixe|ponha|poe )?\s*{vol} no maximo"):
        return "volume", {"nivel": 100}
    if eh(rf"(aumenta|aumente|aumentar|sobe|suba|levanta|mais) {vol}|volume mais alto|mais alto"):
        return "volume_passo", {"passo": 10}
    if eh(rf"(abaixa|abaixe|abaixar|baixa|baixe|diminui|diminua|diminuir|reduz|reduza|menos) {vol}|volume mais baixo|mais baixo"):
        return "volume_passo", {"passo": -10}
    if eh(rf"(tira|tire|corta|corte|muta|mute|silencia|silencie|desliga|desligue|ativa|ative|volta|volte|liga|ligue) {vol}|mudo|mutar|sem som"):
        return "mudo", {"ligar": not re.match(r"(ativa|ative|volta|volte|liga|ligue)", n)}
    mus = r"(?:a |uma |o |essa )?(?:musica|faixa|cancao|video|midia)"
    if eh(rf"(pausa|pause|pausar|para|pare|parar|continua|continue|continuar|retoma|retome|volta|volte|toca|toque|tocar|da play|play)(n?a)?( (?:n?a |uma |o |essa )?(?:musica|faixa|cancao|video|midia))|pausa|pause|pausar|play"):
        return "midia", {"tecla": "tocar"}
    if eh(rf"(proxima|pula|pule|pular|avanca|avance|passa|passe|troca|troque)( {mus})?|proxima (musica|faixa)"):
        return "midia", {"tecla": "proxima"}
    if eh(rf"((musica|faixa) anterior|anterior)( {mus})?"):
        return "midia", {"tecla": "anterior"}

    # lembretes e notas
    if m := re.match(r"(?:me )?(?:lembre|lembra|lembrar|lembre me|avise|avisa|avisar|me avise|crie um lembrete|cria um lembrete|criar um lembrete|criar lembrete|novo lembrete|lembrete|coloca um lembrete)\b(?: me| de me)?\s*(.*)$", n):
        quando, resto = _quando(m[1], agora)
        o_que = _limpar_lembrete(resto)
        if eh(r"(quais|meus|minha lista|lista).*") is None and (quando or o_que):
            return "lembrete", {"quando": quando, "texto": o_que}
    if m := re.match(r"(?:coloca |coloque |bota |cria |crie |inicia |inicie |marca |marque )?(?:um |o )?(?:timer|temporizador|cronometro|alarme|despertador)\b(?: (?:de|para|pra))?\s*(.*)$", n):
        s = m[1] if re.match(r"(em|daqui|as|a|para as|pras|amanha|ao)\b", m[1]) else "em " + m[1]
        quando, _ = _quando(s, agora)
        return "lembrete", {"quando": quando, "texto": "tempo encerrado"}
    if eh(r"(quais( sao)?( os)?( meus)? lembretes|meus lembretes|(lista|liste|listar|mostra|mostre|ler|leia|le)( os)?( meus)? lembretes)"):
        return "listar_lembretes", {}
    if eh(r"(apaga|apague|apagar|cancela|cancele|cancelar|remove|remova|limpa|limpe)( todos)?( os)?( meus)? (lembretes|lembrete)"):
        return "apagar_lembretes", {}
    # agenda
    if m := eh(r"(?:(?:o que|que) (?:eu )?(?:tenho|tem|vou fazer)|(?:quais|qual)(?: sao| e)?(?: os| o)?(?: meus| meu)? compromissos?|(?:abre|abra|mostra|mostre|le|leia|ler|ver|veja|como esta)(?: a| o)?(?: minha| meu)? (?:agenda|calendario)|(?:minha |meu )?(?:agenda|calendario)|meus compromissos)(?: (?:para|pra|na|no|de|da|do|marcado))*(?: (?:minha |meu )?(?:agenda|calendario|fazer))?(?: (?:para|pra|na|no|de|da|do))?(?: (.+))?"):
        p = m[1] or "hoje"
        if "semana" in p:
            return "ver_agenda", {"dias": 7, "dia": agora.replace(hour=0, minute=0, second=0, microsecond=0)}
        dia, sobra = dia_falado(p, agora)
        if dia and not _limpar_lembrete(sobra):
            return "ver_agenda", {"dias": 1, "dia": dia}
    if m := re.match(r"(?:marca|marque|marcar|agenda|agende|agendar|(?:adiciona|adicione|coloca|coloque|bota|bote|cria|crie|poe|ponha)(?= .*\b(?:agenda|calendario|compromisso|evento|reuniao)\b))\s+(?:um |uma |o |a )?(?:(?:compromisso|evento)(?: (?:de|do|da|com|para))? )?(.+)$", n):
        quando, dia_todo, titulo = _compromisso(m[1], agora)
        return "agendar", {"quando": quando, "dia_todo": dia_todo, "texto": titulo}
    if m := re.match(r"(?:desmarca|desmarque|desmarcar|(?:cancela|cancele|cancelar|apaga|apague|remove|remova|tira|tire)(?= .*\b(?:agenda|compromisso|evento|reuniao)\b))\s+(?:o |a |meu |minha )*(?:(?:compromisso|evento)(?: (?:de|do|da|com))? )?(.+?)(?: (?:da|do) (?:minha |meu )?(?:agenda|calendario))?$", n):
        return "desmarcar", {"nome": m[1]}
    if eh(r"(?:apaga|apague|apagar|limpa|limpe)(?: todas)?(?: as)?(?: minhas)? (?:notas|anotacoes)"):
        return "apagar_notas", {}
    if m := re.match(r"(?:procura|procure|busca|busque|acha|ache)(?: nas| em)?(?: minhas)? (?:notas|anotacoes)(?: por| sobre)? (.+)$", t):
        return "buscar_notas", {"busca": m[1]}

    # rotina e sentinela
    if eh(r"(?:me da |me de |faz |faca )?(?:o )?(?:resumo|briefing)(?: do(?: meu)? dia| de hoje)?|como (?:esta|vai ser) (?:o )?meu dia"):
        return "resumo", {}
    if eh(r"(?:como (?:esta|vai estar|ta) o (?:tempo|clima)|previsao do tempo|vai chover|qual a temperatura|quantos graus)(?: (?:hoje|agora|la fora|ai fora))?"):
        return "clima", {}
    if eh(r"(?:liga|ligue|ativa|ative|ativar)(?: a| o)?(?: modo)? sentinela"):
        return "sentinela", {"ligar": True}
    if eh(r"(?:desliga|desligue|desativa|desative|desativar|pausa|pause)(?: a| o)?(?: modo)? sentinela"):
        return "sentinela", {"ligar": False}
    if m := eh(r"(?:cadastra|cadastre|cadastrar|registra|registre|registrar|aprenda|aprende|reconheca)(?: o| a)?(?: meu| minha)? (rosto|cara|face|voz)"):
        return "ajustes", {"aba": "voz" if m[1] == "voz" else "rosto"}
    if eh(r"(?:conecta|conecte|conectar|configura|configure|configurar)(?: o| a)?(?: meu| minha)?(?: conta do)? spotify"):
        return "ajustes", {"aba": "spotify"}
    if eh(r"(?:abre|abra|abrir)(?: os| as)?(?: seus| suas| teus)? (?:ajustes|preferencias)|(?:abre|abra|abrir)(?: as)? configuracoes da edith"):
        return "ajustes", {"aba": ""}
    if eh(r"(?:cancela|cancele|cancelar|para|pare|interrompe|interrompa)(?: a| essa)? tarefa"):
        return "cancelar_tarefa", {}

    if m := re.match(r"(?:anota|anote|anotar|toma nota|tome nota|escreva uma nota|cria uma nota|crie uma nota)(?: ai| isso| que| de que)*\b\s*(.*)$", t):
        return "anotar", {"texto": m[1]}
    if eh(r"((lista|liste|listar|mostra|mostre|ler|leia|le|abre|abra|abrir)( as)?( minhas)? (notas|anotacoes)|minhas (notas|anotacoes)|quais( sao)?( as)?( minhas)? (notas|anotacoes))"):
        return "ler_notas", {}

    # computador
    if eh(r"(como (esta|ta) (o )?(meu )?(computador|pc|sistema)|status( do (computador|pc|sistema))?|quanta memoria.*|uso d[ae] (memoria|processador|cpu)|(como (esta|ta) )?(a |minha )?bateria|quanto tem de bateria|nivel da bateria)"):
        return "status", {}
    if eh(r"(bloqueia|bloqueie|bloquear|trava|trave|travar|tranca|tranque)( o| a| meu| minha)? (computador|pc|tela|notebook)"):
        return "bloquear", {}
    if eh(r"(cancela|cancele|cancelar|aborta|aborte)( o)? (desligamento|reinicio)"):
        return "cancelar_desligamento", {}
    if eh(r"(desliga|desligue|desligar)( o| meu)*( )?(computador|pc|notebook)"):
        return "desligar", {}
    if eh(r"(reinicia|reinicie|reiniciar)( o| meu)*( )?(computador|pc|notebook)"):
        return "reiniciar", {}
    if eh(r"(mostra|mostre|mostrar|vai para|va para)( a)? area de trabalho|minimiza(r)? tudo|minimize tudo"):
        return "area_de_trabalho", {}

    # ensinar atalhos: "quando eu disser modo foco, abra o vscode"
    if m := re.match(r"quando eu (?:disser|falar|dizer) (.+?) (?:faca |faz )?((?:abra|abre|abrir|feche|fecha|pesquise|pesquisa|procure|toque|toca|coloque|coloca|aumente|abaixe|volume)\b.+)$", t):
        return "ensinar", {"frase": m[1], "pedido": m[2]}

    # pesquisa
    if m := re.match(r"(?:procura|procure|procurar|pesquisa|pesquise|pesquisar|busca|busque|buscar|toca|toque|tocar|coloca|coloque|abre|abra)\s+(.+?) (?:no|do|na) (?:youtube|you tube|iutube)$", t):
        return "youtube", {"busca": m[1]}
    if m := re.match(r"(?:procura|procure|procurar|pesquisa|pesquise|pesquisar|busca|busque|buscar)(?: no google| na internet| na web)?(?: por| sobre| pelo| pela)?\s+(.+?)(?: no google| na internet| na web)?$", t):
        return "google", {"busca": m[1]}

    # música pelo nome: "toque tempo perdido", "abra o spotify e coloque a playlist treino"
    if m := re.match(rf"(?:{_ABRIR} (?:o |meu |o meu )?spotify e )?(?:toque|toca|tocar|(?:eu )?quero (?:ouvir|escutar)|(?:coloca|coloque|colocar|bota|bote|ponha|poe)(?= (?:a |o |uma |um )?(?:musica|cancao|album|playlist|artista|banda)\b|.* no spotify$))"
                     rf"(?: (?:para |pra )?(?:a |o |uma |um |as |os )?(musicas?|cancao|album|playlist|artista|cantora?|banda)(?: (?:chamada|do|da|de|dos|das))?)? (.+?)(?: (?:no|do|pelo) spotify)?$", t):
        tipo = {"album": "album", "playlist": "playlist", "artista": "artista", "cantor": "artista", "cantora": "artista", "banda": "artista",
                "musicas": "artista"}.get(m[1], "musica")
        if m[2] not in ("spotify", "no spotify"):
            return "musica", {"nome": m[2], "tipo": tipo}

    # projetos, pastas, programas
    if eh(r"(quais( sao)?( os)?( meus)? projetos|meus projetos|(lista|liste|listar|mostra|mostre)( os)?( meus)? projetos)"):
        return "listar_projetos", {}
    if m := re.match(rf"{_ABRIR}(?: o| meu| a)*(?: pasta do)? projeto\s+(.+)$", t):
        return "projeto", {"nome": m[1]}
    if m := re.match(rf"{_ABRIR}(?: a| minha| o)* (?:pasta|diretorio)(?: de| do| da| dos)?\s+(.+)$", t):
        return "pasta", {"nome": m[1]}
    if m := re.match(rf"{_ABRIR}(?: o| a| os| as| um| uma| meu| minha)*\s+(.+)$", t):
        return "abrir", {"nome": m[1]}
    if m := re.match(rf"{_FECHAR}(?: o| a| os| as| meu| minha)*\s+(.+)$", t):
        return "fechar", {"nome": m[1]}
    return None


# ---------------------------------------------------------------- nomes parecidos
def _som(s):
    """Aproxima palavras estrangeiras do jeito que o reconhecedor em português escreve."""
    s = normalizar(s).replace(" ", "")
    for a, b in (("sch", "x"), ("sh", "x"), ("ch", "x"), ("ph", "f"), ("th", "t"), ("ck", "k"), ("qu", "k"),
                 ("c", "k"), ("q", "k"), ("w", "u"), ("y", "i"), ("z", "s"), ("ss", "s"), ("ee", "i"), ("oo", "u"),
                 ("h", ""), ("rr", "r"), ("tt", "t"), ("ll", "l")):
        s = s.replace(a, b)
    return s


def mais_parecido(nome, opcoes, minimo=0.72):
    """A opção que mais soa como `nome`, ou None."""
    alvo = normalizar(nome)
    normais = {normalizar(o): o for o in opcoes}
    if alvo in normais:
        return normais[alvo]
    inteiras = [o for k, o in normais.items() if len(alvo) >= 4 and re.search(rf"\b{re.escape(alvo)}\b", k)]
    if inteiras:
        return min(inteiras, key=len)
    melhor, nota = None, minimo
    for k, o in normais.items():
        r = max(difflib.SequenceMatcher(None, alvo, k).ratio(), difflib.SequenceMatcher(None, _som(nome), _som(k)).ratio())
        if r > nota:
            melhor, nota = o, r
    return melhor
