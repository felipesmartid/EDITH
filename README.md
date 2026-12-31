# EDITH

Assistente de voz para Windows, em português. Roda como janela nativa (Qt), entende os comandos no próprio computador (Vosk) e usa o Claude Code para pedidos livres e tarefas difíceis.

## O que ela faz

- Abre com o Windows, cumprimenta, conta o dia e pergunta dos planos
- Abre e fecha programas, pastas e projetos; controla volume e música
- Agenda, lembretes e notas
- Toca músicas pelo nome no Spotify (conta Premium)
- Tarefas difíceis em duas etapas: uma IA propõe, outra confere a necessidade e o risco, e o Claude Code executa
- Sentinela: bloqueia o Windows quando seu rosto some da câmera

## Instalar

Precisa de Windows 10 ou 11, Python 3.12 e a extensão Claude Code no VS Code, com a conta conectada.

```bat
git clone https://github.com/felipesmartid/EDITH.git Sexta-Feira
cd Sexta-Feira
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python EDITH\baixar_modelos.py
```

Baixe também o modelo de fala [vosk-model-small-pt-0.3](https://alphacephei.com/vosk/models) e extraia em `models\vosk-model-small-pt-0.3`. Depois, abra `EDITH\Abrir EDITH.cmd` e troque o nome "Felipe" pelo seu em **Ajustes**.

No primeiro uso, a EDITH passa a abrir junto com o Windows. Dá para desligar em **Ajustes**.

## Privacidade

Agenda, notas, ajustes e cadastros de rosto e voz ficam em `EDITH\dados`, fora do Git. As chaves ficam no Cofre de Credenciais do Windows. O texto dos pedidos livres vai para a IA; o áudio só sai do computador se você ligar a transcrição da Groq.

## Limites

É um projeto pessoal, feito e testado em um único computador. A Sentinela é um hobby, não segurança de verdade: uma foto pode enganar a câmera.

## Arquivos

| Arquivo | Função |
|---|---|
| `edith.pyw`, `tela.py` | janela e visual |
| `guardiao.pyw` | mantém a EDITH sempre ativa |
| `cerebro.py`, `entender.py` | decisões e português |
| `acoes.py`, `spotify.py` | Windows e música |
| `voz.py`, `transcricao.py` | ouvir e falar |
| `sentinela.py` | rosto e voz |
| `nuvem.py`, `tarefa.py` | IA e Claude Code |
| `guarda.py` | agenda, notas e ajustes |

Na raiz ficam os arquivos da Sexta-Feira, a primeira versão do projeto.

## Licença

[MIT](LICENSE)
