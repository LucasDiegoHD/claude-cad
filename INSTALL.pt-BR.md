[English](INSTALL.md) | **Português**

# Instalar o plugin de CAD (mentores, Windows)

O Claude instala quase tudo. Você aprova os comandos e responde às perguntas. Não precisa saber programar.

**Antes de começar, tenha:**

- uma conta do Claude com plano pago, que inclui o Claude Code;
- uma conta do Onshape.

## 1. Instalar o Claude Code

Abra o **PowerShell**: menu Iniciar, digite `powershell`, Enter. Cole:

```powershell
winget install --id Anthropic.ClaudeCode -e
```

**Feche o PowerShell e abra de novo.** Digite `claude`, aperte Enter e entre na sua conta.

## 2. Pedir para o Claude instalar o plugin

Cole no Claude:

> Instale o plugin de CAD da equipe neste computador Windows. Rode, nesta ordem, e me explique cada passo: `winget install --id Git.Git -e`, `winget install --id astral-sh.uv -e`, `claude plugin marketplace add https://github.com/LucasDiegoHD/claude-cad.git` e `claude plugin install jarvis-onshape-mcp@jarvis-onshape-mcp`. Pule o que já estiver instalado. Se um comando novo não for reconhecido, me peça para fechar e abrir o PowerShell. Não me peça chaves no chat.

O Claude pede permissão para cada comando: leia e aprove. O Windows também pode pedir confirmação.

Para fazer à mão, cole os mesmos quatro comandos no PowerShell, um por vez. Depois dos dois primeiros, feche e abra o PowerShell.

## 3. Conferir

Feche o PowerShell, abra de novo, digite `claude` e depois:

```
/jarvis-onshape-mcp:comecar
```

O Claude confere a instalação e mostra uma placa de exemplo. **Já dá para usar:** planos, desenhos, peso e avisos funcionam sem chave e sem gastar nada.

## 4. Deixar o Claude criar as peças no Onshape

Esta parte é só sua: o Claude não deve ver as chaves.

1. Abra <https://dev-portal.onshape.com/> e entre com a sua conta do Onshape.
2. Em **API keys**, crie uma chave nova. Marque só as permissões de **ler** e **escrever** documentos. Não marque as de apagar nem de compartilhar.
3. O portal mostra a **Access Key** e a **Secret Key**. A Secret Key aparece uma vez só.
4. No Claude Code, digite `/plugin`, abra a aba **Installed**, escolha o plugin e abra a configuração. Cole as duas chaves e ligue **Usar a API do Onshape**.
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

## Idioma

Mensagens, desenhos e nomes de features seguem o idioma do computador: português, ou inglês nos demais. Para escolher, abra a configuração do plugin, como na etapa 4, digite `en` ou `pt` em **Idioma** e reconecte em `/mcp`.

## Atualizar

Não precisa reinstalar. Ligue a atualização automática **uma vez** em cada computador:

1. No Claude Code, digite `/plugin` e abra a aba **Marketplaces**.
2. Escolha `jarvis-onshape-mcp`.
3. Ligue a atualização automática (**auto-update**).

Depois disso, o Claude Code baixa as novidades sozinho, alguns minutos depois de você abrir uma conversa. Elas valem na próxima vez que você abrir o Claude Code. Para usar na hora, digite `/reload-plugins`.

Para atualizar à mão, no mesmo menu clique em **Update marketplace** e depois digite `/reload-plugins`.

## Se der problema

| O que aparece | O que fazer |
|---|---|
| `uv` ou `claude` não é reconhecido | Feche o PowerShell e abra de novo. Se continuar, repita a etapa 1 |
| Erro ao adicionar o marketplace | Falta o Git: rode `winget install --id Git.Git -e`, feche e abra o PowerShell e tente de novo |
| O servidor `onshape` aparece como `failed` | Digite `/mcp` e reconecte. A primeira vez baixa componentes e pode demorar |
| "A API do Onshape está desligada" | Faça a etapa 4 |
| `401` | A chave está errada ou foi apagada: cole de novo na configuração |
| `429 Too Many Requests` | Limite por tempo. Espere os minutos que a mensagem diz. Não gasta a cota |
| `402` | A cota do ano acabou. Planos e desenhos continuam funcionando |

Para qualquer outro erro, digite `/jarvis-onshape-mcp:comecar` ou cole a mensagem no chat do Claude, sem as chaves.
