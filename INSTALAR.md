# Instalar o plugin de CAD (mentores, Windows)

Leva quatro etapas. Você copia, cola e responde às perguntas. Não precisa saber programar.

**Antes de começar, tenha:**

- uma conta do Claude com plano pago, que inclui o Claude Code;
- uma conta do Onshape;
- uma conta do GitHub com acesso a este repositório. Se você está lendo esta página logado, já tem.

## 1. Instalar os programas

Abra o **PowerShell**: menu Iniciar, digite `powershell`, Enter. Cole tudo de uma vez:

```powershell
winget install --id Git.Git -e
winget install --id GitHub.cli -e
winget install --id astral-sh.uv -e
winget install --id Anthropic.ClaudeCode -e
```

Se algum já estiver instalado, o Windows avisa e segue. **Feche o PowerShell e abra de novo.**

## 2. Entrar no GitHub

```powershell
gh auth login --web --git-protocol https
```

Copie o código que aparecer, aperte Enter e termine no navegador.

## 3. Instalar o plugin

Digite `claude` e aperte Enter. Na primeira vez, ele pede para entrar na sua conta. Depois, cole uma linha por vez:

```
/plugin marketplace add LucasDiegoHD/claude-cad
```

```
/plugin install jarvis-onshape-mcp@jarvis-onshape-mcp
```

O Claude Code pergunta três coisas:

| Campo | O que pôr |
|---|---|
| Onshape: Access Key e Secret Key | As chaves da etapa 4. Pode deixar vazio agora |
| Ligar a API do Onshape | Deixe desligado até ter as chaves |

Feche o Claude Code, abra de novo e digite:

```
/jarvis-onshape-mcp:comecar
```

O Claude confere a instalação e mostra uma placa de exemplo. **Já dá para usar:** planos, desenhos, peso e avisos funcionam sem chave e sem gastar nada.

## 4. Deixar o Claude criar as peças no Onshape

1. Abra <https://dev-portal.onshape.com/> e entre com a sua conta do Onshape.
2. Em **API keys**, crie uma chave nova. Marque só as permissões de **ler** e **escrever** documentos. Não marque as de apagar nem de compartilhar.
3. O portal mostra a **Access Key** e a **Secret Key**. A Secret Key aparece uma vez só.
4. No Claude Code, digite `/plugin`, abra a aba **Installed**, escolha o plugin e abra a configuração. Cole as duas chaves e ligue **Ligar a API do Onshape**.
5. Digite `/mcp`, escolha `onshape` e reconecte.

**Cuidados:**

- Cada pessoa usa a própria chave. Nunca cole uma chave no chat, no WhatsApp ou em arquivo.
- A conta de estudante tem 2.500 chamadas por ano. Uma placa gasta 6; um conjunto pequeno, cerca de 20.
- O plugin para sozinho em 20 chamadas. Para liberar mais 20, reconecte em `/mcp`.
- O Claude só cria uma peça depois que você aprova o plano.

## Como pedir

> Faça o plano de um gusset de 1/8" com 6 furos de 0.196".

> Quero duas placas iguais com um tubo de 1x1 no meio e espaçadores de 1 polegada nos cantos.

Para criar no Onshape, abra um Part Studio vazio e mande o link da aba.

## Atualizar

Digite `/plugin`, abra a aba **Marketplaces**, escolha `jarvis-onshape-mcp` e clique em **Update marketplace**. No mesmo menu dá para ligar a atualização automática. Depois, digite `/reload-plugins`.

## Se der problema

| O que aparece | O que fazer |
|---|---|
| `uv` ou `claude` não é reconhecido | Feche o PowerShell e abra de novo. Se continuar, repita a etapa 1 |
| Erro ao adicionar o marketplace | Refaça a etapa 2 e confira se você consegue abrir este repositório no navegador |
| O servidor `onshape` aparece como `failed` | Digite `/mcp` e reconecte. A primeira vez baixa componentes e pode demorar |
| "A API do Onshape está desligada" | Faça a etapa 4 |
| `401` | A chave está errada ou foi apagada: cole de novo na configuração |
| `429 Too Many Requests` | Limite por tempo. Espere os minutos que a mensagem diz. Não gasta a cota |
| `402` | A cota do ano acabou. Planos e desenhos continuam funcionando |

Para qualquer outro erro, digite `/jarvis-onshape-mcp:comecar` ou cole a mensagem no chat do Claude, sem as chaves.
