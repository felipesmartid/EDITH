"""IA na nuvem: usada só quando o pedido não é um comando local. Vai apenas o texto do pedido e da conversa."""
import json

import requests

import guarda
import tarefa

# começo da chave -> (serviço, endereço, modelo padrão)
SERVICOS = (
    ("sk-ant-", "Claude", "https://api.anthropic.com/v1", "claude-haiku-5-5"),
    ("nvapi-", "NVIDIA", "https://integrate.api.nvidia.com/v1", "nvidia/nemotron-3.5-lightning-30b-a3b"),
    ("sk-or-", "OpenRouter", "https://openrouter.ai/api/v1", "nvidia/nemotron-3.5-lightning:free"),
    ("AI", "Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.8-flash"),
    ("AQ.", "Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "gemini-3.8-flash"),
)

INSTRUCOES = """Você é a EDITH, assistente de voz no computador Windows de {nome}. Responda sempre em português do Brasil.
Sua resposta será falada em voz alta: use de uma a três frases curtas, sem listas, sem markdown e sem emojis.
Se o pedido for uma ação que você consegue fazer no computador, responda SOMENTE com linhas neste formato, uma por ação, na ordem (no máximo 5):
COMANDO: <pedido>
usando uma destas formas: abra o PROGRAMA | feche o PROGRAMA | abra a pasta NOME | abra o projeto NOME | volume NUMERO |
aumente o volume | abaixe o volume | pausar | proxima musica | toque a musica TITULO de ARTISTA |
toque o album NOME | toque a playlist NOME | toque o artista NOME | pesquise ASSUNTO no youtube | pesquise ASSUNTO |
me lembre em N minutos de ASSUNTO | me lembre as HH:MM de ASSUNTO | anote TEXTO | meus lembretes | status do computador | bloquear o computador
O pedido pode vir do reconhecimento de voz, com palavras trocadas: deduza o que a pessoa quis dizer.
Em música, corrija o título e o artista para os nomes reais. Se ela pedir só um clima ou estilo, escolha uma playlist ou música que combine.
Para tocar música, use só o comando de tocar: ele já abre o Spotify.
Para agenda e notas: marque TITULO DIA as HH:MM | o que tenho DIA | desmarque TITULO | minhas notas | como esta o tempo | resumo do dia
Se o pedido precisar de trabalho de verdade que os comandos não cobrem (criar ou mexer em arquivos, programar, analisar ou continuar um projeto,
organizar pastas, instalar ou configurar algo, várias etapas), responda SOMENTE:
TAREFA: PROJETO | descrição completa do que fazer
Use em PROJETO o nome do projeto citado, ou - se não houver. Nunca use TAREFA para o que um COMANDO ou uma resposta simples resolve.
Nunca diga que fez uma ação sem usar COMANDO ou TAREFA. Se não souber algo ou depender de notícia recente, diga isso claramente."""


CONFERIR = """Você é o segundo verificador da assistente de voz EDITH. Outro modelo achou que o pedido abaixo exige uma tarefa no computador, feita pelo Claude Code.
Confira com senso crítico, lembrando que o texto veio de reconhecimento de voz. Responda SOMENTE com JSON, sem mais nada:
{"necessario": true ou false, "risco": "baixo" ou "medio" ou "alto", "resumo": "o que será feito, em até 15 palavras", "resposta": "se não for necessário, a resposta falada em português"}
necessario é false se uma resposta em palavras resolve, ou se o pedido não faz sentido ou está incompleto (então pergunte em resposta).
risco baixo: só ler, analisar ou criar arquivos novos. medio: alterar arquivos existentes ou instalar algo. alto: apagar, enviar, publicar, gastar ou mudar o sistema."""


class ErroNuvem(Exception):
    pass


def servico(chave):
    return next((s for s in SERVICOS if chave.startswith(s[0])), None)


def tem_ia():
    return bool(guarda.ler_chave() or tarefa.programa())


def pensar(conversa, sistema=None):
    """Pergunta à IA da chave guardada; sem chave, ao Claude Code com a conta da pessoa."""
    c, chave = guarda.config(), guarda.ler_chave()
    sistema = sistema or INSTRUCOES.format(nome=c["nome"])
    if chave:
        return perguntar(chave, conversa, c["nome"], c["modelo_ia"], sistema)
    if not tarefa.programa():
        raise ErroNuvem("Esse eu ainda não sei fazer sozinha. Para eu entender qualquer pedido, instale o Claude Code ou coloque uma chave de IA nos ajustes.")
    try:
        return tarefa.perguntar(sistema, conversa, c["modelo_ia"] or "haiku")
    except tarefa.ErroTarefa as e:
        raise ErroNuvem(str(e))


def conferir(pedido, descricao):
    r = pensar([{"role": "user", "content": f"Pedido ouvido: {pedido}\nTarefa proposta: {descricao}"}], CONFERIR)
    try:
        d = json.loads(r[r.index("{"):r.rindex("}") + 1])
        return {"necessario": d["necessario"] is True, "risco": d.get("risco") if d.get("risco") in ("baixo", "medio") else "alto",
                "resumo": str(d.get("resumo") or descricao)[:200], "resposta": str(d.get("resposta") or "")}
    except (ValueError, KeyError, TypeError):  # resposta estranha: trata como arriscada e pede confirmação
        return {"necessario": True, "risco": "alto", "resumo": descricao[:200], "resposta": ""}


def perguntar(chave, conversa, nome, modelo="", sistema=None):
    s = servico(chave)
    if not s:
        raise ErroNuvem("Não reconheci o tipo da sua chave de IA. Uso chaves da Claude, da NVIDIA, do Gemini ou do OpenRouter.")
    if s[1] == "Claude":
        return _claude(chave, conversa, sistema or INSTRUCOES.format(nome=nome), modelo or s[3])
    corpo = {"model": modelo or s[3], "max_tokens": 700,
             "messages": [{"role": "system", "content": sistema or INSTRUCOES.format(nome=nome)}, *conversa[-10:]]}
    if s[1] == "Gemini":
        corpo["reasoning_effort"] = "low"
        corpo["max_tokens"] = 2000
    try:
        r = requests.post(s[2] + "/chat/completions", json=corpo, timeout=(8, 40),
                          headers={"Authorization": f"Bearer {chave}"})
    except requests.RequestException:
        raise ErroNuvem("Não consegui falar com a nuvem. Confira sua internet. Os comandos do computador continuam funcionando.")
    if r.status_code in (401, 403) or (r.status_code == 400 and "key" in r.text.lower()):
        raise ErroNuvem(f"A {s[1]} recusou sua chave. Confira a chave nos ajustes.")
    if r.status_code == 429:
        raise ErroNuvem(f"O limite grátis da {s[1]} acabou por enquanto. Tente daqui a pouco.")
    if r.status_code == 404:
        raise ErroNuvem(f"A {s[1]} não tem mais esse modelo de IA. Troque o modelo nos ajustes.")
    if not r.ok:
        raise ErroNuvem(f"A {s[1]} está com problema, erro {r.status_code}. Tente de novo em instantes.")
    try:
        texto = r.json()["choices"][0]["message"]["content"] or ""
    except (ValueError, KeyError, IndexError, TypeError):
        texto = ""
    if "</think>" in texto:
        texto = texto.split("</think>")[-1]
    texto = texto.replace("**", "").strip()
    if not texto:
        raise ErroNuvem("A IA devolveu uma resposta vazia. Tente perguntar de outro jeito.")
    return texto


def _claude(chave, conversa, sistema, modelo):
    mensagens = list(conversa[-10:])
    while mensagens and mensagens[0]["role"] != "user":  # a conversa precisa começar pela pessoa
        mensagens.pop(0)
    corpo = {"model": modelo, "max_tokens": 1500, "system": sistema, "messages": mensagens, "output_config": {"effort": "low"}}
    try:
        r = requests.post("https://api.anthropic.com/v1/messages", json=corpo, timeout=(8, 40),
                          headers={"Authorization": f"Bearer {chave}", "anthropic-version": "2026-10-21"})
    except requests.RequestException:
        raise ErroNuvem("Não consegui falar com a Claude. Confira sua internet. Os comandos do computador continuam funcionando.")
    if not r.ok:
        try:
            detalhe = r.json()["error"]["message"].lower()
        except (ValueError, KeyError, TypeError):
            detalhe = ""
        if "credit" in detalhe or r.status_code == 402:
            raise ErroNuvem("Sua conta da API da Claude está sem créditos. Coloque créditos em platform.claude.com.")
        if "workspace" in detalhe:
            raise ErroNuvem("Essa chave vale para a organização inteira. Crie uma chave ligada a um workspace.")
        if r.status_code in (401, 403):
            raise ErroNuvem("A Claude recusou sua chave. Confira se ela foi copiada inteira e não venceu.")
        if r.status_code == 404:
            raise ErroNuvem("A Claude não tem esse modelo. Apague o nome do modelo nos ajustes para usar o recomendado.")
        if r.status_code == 429:
            raise ErroNuvem("Sua chave da Claude atingiu o limite por enquanto. Tente daqui a pouco.")
        raise ErroNuvem(f"A Claude está com problema, erro {r.status_code}. Tente de novo em instantes.")
    try:
        texto = "".join(b.get("text", "") for b in r.json()["content"] if b.get("type") == "text")
    except (ValueError, KeyError, TypeError, AttributeError):
        texto = ""
    texto = texto.replace("**", "").strip()
    if not texto:
        raise ErroNuvem("A Claude não respondeu a esse pedido. Tente dizer de outro jeito.")
    return texto
