"""Decide o que fazer com cada pedido: comando local, confirmação ou nuvem."""
import logging
import re
import time
from datetime import datetime, timedelta

import acoes
import entender
import guarda
import nuvem
import spotify
import tarefa

log = logging.getLogger("edith")
AJUDA = ("Peça do seu jeito. Posso abrir e fechar programas, pastas e projetos, controlar volume e música, criar lembretes e notas, "
         "cuidar da agenda, tocar música, pesquisar e, com o Claude Code, fazer tarefas mais difíceis nos seus projetos.")
DIAS = "segunda-feira terça-feira quarta-feira quinta-feira sexta-feira sábado domingo".split()
MESES = "janeiro fevereiro março abril maio junho julho agosto setembro outubro novembro dezembro".split()
# o que a nuvem pode pedir; o resto só vale quando vem da pessoa
DA_NUVEM = {"abrir", "fechar", "pasta", "projeto", "volume", "volume_passo", "mudo", "midia", "musica", "youtube", "google",
            "lembrete", "anotar", "listar_lembretes", "status", "bloquear", "hora", "data",
            "agendar", "ver_agenda", "desmarcar", "ler_notas", "buscar_notas", "clima", "resumo"}


def dizer_quando(iso, agora=None):
    q, agora = datetime.fromisoformat(iso) if isinstance(iso, str) else iso, agora or datetime.now()
    dias = (q.date() - agora.date()).days
    hora = f"{q:%H:%M}"
    return f"hoje às {hora}" if dias == 0 else f"amanhã às {hora}" if dias == 1 else f"dia {q.day} às {hora}"


class Cerebro:
    PRAZO = 30  # segundos para responder a uma confirmação

    def __init__(self, ao_sair=lambda: None, ao_calar=lambda: None, ao_parar_escuta=lambda: None, ao_mudar=lambda: None, ao_sentinela=lambda ligar: "",
                 ao_terminar=lambda texto: None):
        self.conversa, self.pendente, self.pergunta = [], None, 0.0
        self.ao_ajustes = lambda aba: None
        self.ao_sentinela, self.executor = ao_sentinela, tarefa.Executor(ao_terminar)
        self.ao_sair, self.ao_calar, self.ao_parar_escuta, self.ao_mudar = ao_sair, ao_calar, ao_parar_escuta, ao_mudar

    @property
    def esperando(self):
        return bool(self.pendente and time.monotonic() < self.pendente[2]) or time.monotonic() < self.pergunta

    def _confirmar(self, pergunta, fazer):
        self.pendente = (pergunta, fazer, time.monotonic() + self.PRAZO)
        return pergunta + " Diga sim ou não."

    def tratar(self, texto, por_voz=False):
        """Recebe o pedido e devolve a resposta para mostrar e falar ('' = nada a dizer)."""
        try:
            resposta = self._tratar(texto, por_voz)
        except (acoes.Falha, nuvem.ErroNuvem, spotify.ErroSpotify) as e:
            resposta = str(e)
        except Exception:
            log.exception("pedido")
            resposta = "Algo deu errado ao fazer isso. O detalhe ficou no registro da EDITH."
        self.conversa += [{"role": "user", "content": texto}, {"role": "assistant", "content": resposta or "Feito."}]
        del self.conversa[:-12]
        return resposta

    def _tratar(self, texto, por_voz=False):
        if time.monotonic() < self.pergunta:
            r = self._plano(texto)
            if r is not None:
                return r
        if self.pendente and time.monotonic() < self.pendente[2]:
            decisao = entender.sim_ou_nao(texto)
            _, fazer, _ = self.pendente
            self.pendente = None
            if decisao is True:
                return fazer()
            if decisao is False:
                return "Tudo bem, não fiz nada."
        self.pendente = None  # outro pedido desiste da confirmação

        ensinado = guarda.config()["atalhos"].get(entender.normalizar(texto))
        pedido = entender.interpretar(ensinado or texto)
        if pedido and not ensinado and nuvem.tem_ia():
            nome = pedido[1].get("nome", "")
            # a IA conserta títulos de música ouvidos errado e separa pedidos duplos ("abra o Excel e aumente o volume")
            if (pedido[0] == "musica" and por_voz) or (pedido[0] == "abrir" and not acoes.conhece(nome)) or (" e " in nome and pedido[0] != "musica"):
                try:
                    return self._nuvem(texto)
                except nuvem.ErroNuvem:
                    log.info("nuvem indisponível; usando o comando local")
        if pedido:
            return self._fazer(*pedido)
        return self._nuvem(texto)

    def _nuvem(self, texto):
        r = nuvem.pensar(self.conversa + [{"role": "user", "content": texto}])
        if m := re.search(r"^\s*TAREFA:\s*(.+)", r, re.S | re.I | re.M):
            return self._tarefa(texto, m[1])
        linhas = [x.split(":", 1)[1] for x in r.splitlines() if x.strip().upper().startswith("COMANDO:")][:5]
        if not linhas:
            return r
        feitos = []
        for linha in linhas:
            pedido = entender.interpretar(linha)
            if not pedido or pedido[0] not in DA_NUVEM:
                feitos.append("Entendi o que você quer, mas uma parte eu ainda não sei fazer no computador.")
                continue
            try:
                feitos.append(self._fazer(*pedido))
            except (acoes.Falha, spotify.ErroSpotify) as e:
                feitos.append(str(e))
            if self.pendente:  # precisa do seu sim: o resto não anda sem ele
                break
        return " ".join(f for f in feitos if f)

    def _tarefa(self, pedido, linha):
        """Duas etapas: um modelo propõe, outro confere se precisa mesmo e qual o risco. Só então o Claude Code trabalha."""
        if not tarefa.programa():
            return "Isso precisa do Claude Code, e não achei ele neste computador."
        if self.executor.ocupado:
            return f"Ainda estou nesta tarefa: {self.executor.resumo}. Diga cancelar tarefa se quiser parar."
        projeto, _, descricao = linha.partition("|")
        projeto, descricao = (projeto.strip(), descricao.strip()) if descricao else ("-", projeto.strip())
        pasta = acoes.projetos().get(entender.mais_parecido(projeto, acoes.projetos(), 0.6) or "") if projeto != "-" else None
        if projeto != "-" and not pasta:
            return f"Não achei o projeto {projeto}. Diga: meus projetos, para ouvir a lista."
        v = nuvem.conferir(pedido, descricao)
        if not v["necessario"]:
            return v["resposta"] or "Não entendi bem. Pode explicar de outro jeito?"
        resumo = v["resumo"].rstrip(".")
        completo = f"Pedido original, ouvido por voz: {pedido}\n\nTarefa: {descricao}"

        def comecar():
            self.executor.comecar(completo, resumo, pasta or tarefa.pasta_de_trabalho())
            return f"Começando: {resumo}. Aviso quando terminar."
        if v["risco"] == "baixo":
            return comecar()
        onde = f" no projeto {pasta.name}" if pasta else ""
        return self._confirmar(f"{resumo}{onde}. Risco {'médio' if v['risco'] == 'medio' else 'alto'}. Posso fazer?", comecar)

    # ------------------------------------------------------------ rotina do dia
    def _agenda_falada(self, dia, dias=1):
        ls = guarda.eventos(dia, dia + timedelta(days=dias))
        partes = []
        for x in ls[:6]:
            q = datetime.fromisoformat(x["quando"])
            quando = f"às {q:%H:%M}" if not x["dia_todo"] else "o dia todo"
            partes.append(f"{x['titulo']}, {DIAS[q.weekday()].removesuffix('-feira') + ' ' if dias > 1 else ''}{quando}")
        return "; ".join(partes) + (f"; e mais {len(ls) - 6}" if len(ls) > 6 else "")

    def resumo(self, com_pergunta=True):
        h, c = datetime.now(), guarda.config()
        oi = "Bom dia" if 5 <= h.hour < 12 else "Boa tarde" if 12 <= h.hour < 18 else "Boa noite"
        volta = c["resumo_do_dia"] == h.date().isoformat()  # já demos bom dia hoje: vai direto ao ponto
        partes = [f"Bem-vindo de volta, {c['nome']}. São {h:%H:%M}." if volta else f"{oi}, {c['nome']}. São {h:%H:%M} de {DIAS[h.weekday()]}."]
        if c["cidade"] and not volta:
            try:
                partes.append(acoes.clima())
            except acoes.Falha:
                pass
        ag = self._agenda_falada(h.replace(hour=0, minute=0, second=0, microsecond=0))
        partes.append(f"Na agenda de hoje: {ag}." if ag else "Sua agenda de hoje está livre.")
        lem = [x for x in guarda.lembretes() if x["quando"][:10] == h.date().isoformat()]
        if lem:
            partes.append(f"{'Um lembrete' if len(lem) == 1 else f'{len(lem)} lembretes'} para hoje.")
        guarda.salvar_config(resumo_do_dia=h.date().isoformat())
        if com_pergunta:
            ult = c["ultimo_projeto"]
            partes.append(("O que vamos fazer agora" if volta else "Você tem algum plano para hoje") + (f", ou quer continuar o projeto {ult}?" if ult else ", ou quer abrir algum projeto?"))
            self.pergunta = time.monotonic() + 75
        return " ".join(partes)

    def _plano(self, texto):
        """Resposta à pergunta do dia: abre projeto, guarda o plano, ou None se for outro assunto."""
        self.pergunta = 0.0
        t = entender.normalizar(texto)
        if entender.interpretar(texto):
            return None
        if entender.sim_ou_nao(texto) is False or re.fullmatch(r"(nada|nenhum|hoje nao|por enquanto nao)( .*)?", t):
            return "Tudo bem. Estou por aqui."
        todos = acoes.projetos()
        if entender.sim_ou_nao(texto) is True:
            ult = guarda.config()["ultimo_projeto"]
            if ult in todos:
                return acoes.abrir_projeto(ult)
            self.pergunta = time.monotonic() + 40
            return "Qual?"
        if m := re.search(r"\bprojeto (?:d[oae] |chamado )?(.+)$", t):
            return acoes.abrir_projeto(m[1])
        nome = re.sub(r"^(?:(?:eu|vou|quero|vamos|continuar|abrir|trabalhar|mexer|no|na|o|a|em) )+", "", t)
        if achado := entender.mais_parecido(nome, todos, 0.8):
            return acoes.abrir_projeto(achado)
        if "?" in texto or re.match(r"(o que|qual|quais|quem|como|onde|quando|quanto|por que)\b", t):
            return None
        guarda.anotar("Plano do dia: " + texto)
        return "Anotei seu plano. Se tiver hora marcada, diga: marque, com o dia e a hora."

    def _fazer(self, acao, d):
        nome = guarda.config()["nome"]
        if acao == "saudar":
            return f"Estou aqui, {nome}. Como posso ajudar?"
        if acao == "ajuda":
            return AJUDA
        if acao == "hora":
            return f"Agora são {datetime.now():%H:%M}."
        if acao == "data":
            h = datetime.now()
            return f"Hoje é {DIAS[h.weekday()]}, {h.day} de {MESES[h.month - 1]} de {h.year}."
        if acao == "calar":
            self.ao_calar()
            return ""
        if acao == "parar_escuta":
            self.ao_parar_escuta()
            return "Microfone desligado."
        if acao == "sair":
            self.ao_sair()
            return f"Até logo, {nome}."
        if acao == "volume":
            return acoes.volume(nivel=d["nivel"])
        if acao == "volume_passo":
            return acoes.volume(passo=d["passo"])
        if acao == "mudo":
            return acoes.mudo(d["ligar"])
        if acao == "midia":
            return acoes.midia(d["tecla"])
        if acao == "musica":
            return spotify.tocar(d["nome"], d["tipo"])
        if acao == "abrir":
            return acoes.abrir(d["nome"])
        if acao == "projeto":
            return acoes.abrir_projeto(d["nome"])
        if acao == "pasta":
            return acoes.abrir_pasta(d["nome"])
        if acao == "listar_projetos":
            p = sorted(acoes.projetos())
            if not p:
                return "Não achei projetos nas pastas configuradas."
            return f"Achei {len(p)}: " + ", ".join(p[:8]) + ("." if len(p) <= 8 else f" e mais {len(p) - 8}.")
        if acao == "youtube":
            return acoes.youtube(d["busca"])
        if acao == "google":
            return acoes.google(d["busca"])
        if acao == "status":
            return acoes.status()
        if acao == "area_de_trabalho":
            return acoes.area_de_trabalho()
        if acao == "bloquear":
            return acoes.bloquear()
        if acao == "cancelar_desligamento":
            return acoes.cancelar_desligamento()
        if acao == "fechar":
            falado, exe = acoes.achar_processo(d["nome"])
            return self._confirmar(f"Quer que eu feche {falado}?", lambda: acoes.fechar(exe, falado))
        if acao in ("desligar", "reiniciar"):
            return self._confirmar(f"Quer mesmo {acao} o computador?", lambda: acoes.desligar(acao == "reiniciar"))
        if acao == "lembrete":
            if not d["quando"]:
                return "Para quando? Diga, por exemplo: me lembre em 20 minutos de tirar o bolo do forno."
            guarda.novo_lembrete(d["quando"], d["texto"] or "seu lembrete")
            self.ao_mudar()
            quando = dizer_quando(d["quando"])
            return f"Combinado, aviso {quando}" + (f": {d['texto']}." if d["texto"] and d["texto"] != "tempo encerrado" else ".")
        if acao == "listar_lembretes":
            ls = guarda.lembretes()
            return ("Você tem " + "; ".join(f"{x['texto']}, {dizer_quando(x['quando'])}" for x in ls[:5]) + ".") if ls else "Nenhum lembrete marcado."
        if acao == "apagar_lembretes":
            n = len(guarda.lembretes())
            if not n:
                return "Nenhum lembrete marcado."

            def apagar():
                guarda.apagar_lembretes()
                self.ao_mudar()
                return "Lembretes apagados."
            return self._confirmar(f"Apago {'o lembrete' if n == 1 else f'os {n} lembretes'}?", apagar)
        if acao == "anotar":
            if not d["texto"]:
                return "O que devo anotar? Diga: anote, e o texto em seguida."
            guarda.anotar(d["texto"])
            return "Anotado."
        if acao == "apagar_notas":
            n = len(guarda.notas())
            if not n:
                return "Você não tem notas."

            def limpar():
                guarda.apagar_notas()
                return "Notas apagadas. Guardei uma cópia na pasta dados."
            return self._confirmar(f"Apago {'a nota' if n == 1 else f'as {n} notas'}?", limpar)
        if acao == "buscar_notas":
            alvo = entender.normalizar(d["busca"])
            ns = [x.split("] ", 1)[-1] for x in guarda.notas() if alvo in entender.normalizar(x)]
            return "Achei: " + "; ".join(ns[-3:]) + "." if ns else f"Nenhuma nota fala de {d['busca']}."
        if acao == "agendar":
            if not d["texto"]:
                return "O que devo marcar? Diga, por exemplo: marque dentista sexta às 15 horas."
            if not d["quando"]:
                return "Para que dia e hora? Diga, por exemplo: marque dentista sexta às 15 horas."
            guarda.novo_evento(d["quando"], d["texto"], d["dia_todo"])
            self.ao_mudar()
            q = d["quando"]
            dia = "hoje" if q.date() == datetime.now().date() else f"{DIAS[q.weekday()]}, dia {q.day}"
            return f"Marcado: {d['texto']}, {dia}" + ("." if d["dia_todo"] else f" às {q:%H:%M}. Aviso dez minutos antes.")
        if acao == "ver_agenda":
            ag = self._agenda_falada(d["dia"], d["dias"])
            nome_dia = "esta semana" if d["dias"] > 1 else "hoje" if d["dia"].date() == datetime.now().date() else f"{DIAS[d['dia'].weekday()]}, dia {d['dia'].day}"
            return f"Para {nome_dia}: {ag}." if ag else f"Nada marcado para {nome_dia}."
        if acao == "desmarcar":
            ls = {x["titulo"]: x for x in reversed(guarda.eventos(datetime.now() - timedelta(hours=12)))}
            achado = entender.mais_parecido(entender.dia_falado(entender.normalizar(d["nome"]), datetime.now())[1].strip(), ls, 0.55)
            if not achado:
                return f"Não achei {d['nome']} na agenda."

            def desmarcar():
                guarda.apagar_evento(ls[achado]["id"])
                self.ao_mudar()
                return "Desmarcado."
            return self._confirmar(f"Desmarco {achado}, {dizer_quando(ls[achado]['quando'])}?", desmarcar)
        if acao == "resumo":
            return self.resumo()
        if acao == "clima":
            return acoes.clima()
        if acao == "ajustes":
            self.ao_ajustes(d["aba"])
            return {"rosto": "Vamos lá. Olhe para a câmera, com luz no rosto.", "voz": "Vamos lá. Leia em voz alta as frases que aparecem na tela.",
                    "spotify": "Abri a conexão do Spotify. Siga os três passos da tela."}.get(d["aba"], "Abrindo os ajustes.")
        if acao == "sentinela":
            return self.ao_sentinela(d["ligar"])
        if acao == "cancelar_tarefa":
            return "Parando a tarefa." if self.executor.cancelar() else "Não há tarefa em andamento."
        if acao == "ler_notas":
            ns = guarda.notas()
            return ("Suas últimas notas: " + "; ".join(x.split("] ", 1)[-1] for x in ns[-3:]) + ".") if ns else "Você ainda não tem notas."
        if acao == "ensinar":
            if not entender.interpretar(d["pedido"]):
                return "Não reconheci o comando desse atalho."
            guarda.salvar_config(atalhos={**guarda.config()["atalhos"], entender.normalizar(d["frase"]): d["pedido"]})
            return f"Aprendi. Quando você disser {d['frase']}, eu faço: {d['pedido']}."
        raise ValueError(acao)
