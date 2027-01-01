---
name: comecar
description: Primeiro uso do plugin de CAD. Confere a instalação e a configuração sem gastar chamadas do Onshape, explica o que falta em linguagem simples e mostra uma placa de exemplo. Use quando a pessoa acabou de instalar, perguntar como configurar, disser que o plugin não funciona ou perguntar o que ele faz.
---

[English](SKILL.md) | **Português**

# Primeiro uso

A pessoa pode não programar. Escreva no idioma dela, com palavras simples, um passo
por vez, e diga onde clicar. Nada aqui gasta chamada do Onshape.

1. **Servidor.** Chame `get_api_usage`. Se a ferramenta não existir ou falhar:
   - rode `uv --version`. Sem resposta, falta o uv: passe o comando do
     `INSTALL.pt-BR.md` e peça para fechar e abrir o Claude Code;
   - com o uv instalado, peça `/mcp` e reconectar. A primeira vez baixa os
     componentes e pode passar do tempo de espera.
2. **API.** A mesma resposta diz se a API está ligada.
   - Desligada: planos e desenhos funcionam; criar no Onshape, não. Explique
     como ligar em `/plugin`, aba **Installed**, mas não ligue pela pessoa.
   - Ligada: diga quantas chamadas este computador já contou no ano e o limite
     do plano da conta. Não confira a chave com uma chamada sem permissão.
3. **Exemplo.** Chame `generate_plate` sem documento, com
   `{"name": "Placa de exemplo", "thickness": "0.25 in", "holes": [{"id": "A",
   "diameter": "0.196 in", "at": [["0 in", "0 in"], ["5 in", "0 in"], ["0 in",
   "3 in"], ["5 in", "3 in"]]}, {"id": "B", "diameter": "1.125 in", "at":
   [["2.5 in", "1.5 in"]]}], "ribs": [["A1", "B1", "A4"], ["A2", "B1", "A3"]]}`.
   Mostre massa e avisos. Se o desenho não aparecer para a pessoa, descreva-o.
4. **Próximo passo.** Diga o que está pronto, o que falta e um pedido para
   testar, como "faça o plano de uma placa com 4 furos de 0.196 polegada".

Nunca peça as chaves no chat. Elas vão só na tela de configuração do plugin. Se
a pessoa colar uma chave na conversa, peça para apagar esse par no portal do
Onshape e criar outro.
