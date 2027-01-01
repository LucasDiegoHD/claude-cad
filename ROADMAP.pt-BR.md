[English](ROADMAP.md) | **Português**

# Roadmap

Fonte: itens em aberto do `BUGS.md`, mais velocidade, auditoria e a feature
"chat de modelagem". O estado de cada item fica em `PROGRESS.md`.

## Itens do BUGS.md

| Id | Item | Pronto quando |
|----|------|---------------|
| R1 | Sinal das cotas ponto-ponto | Teste real mostra o lado resolvido; builder corrigido ou combinação rejeitada com mensagem; skill atualizada |
| R2 | FeatureScript em modo versão | describe em modo versão mostra bbox (via GET boundingboxes) |
| R3 | Campo v9 culpado | Reclassificado: os dois campos ficam removidos, sem investigar |
| R4 | Builders sem teste real | thicken/pattern sem campos vazios de query; BUGS lista o que foi validado de verdade |
| R5 | Tipos de restrição | Cada tipo "confirmado" ou "rejeitado com mensagem" |
| R6 | search_documents e limite 20 | Nenhum GET sai com limit > 20 |
| R7 | Leitura /m/ | Ferramentas de leitura aceitam microversionId (mock) |
| R8 | copiar_documento sem teste real | Passos de teste e hipótese do 403 documentados |
| R9 | Editar descrição | Ferramenta editar_documento com testes |
| R10 | Schema em cache | Documentado no README |
| R11 | Lint em server.py | 3 avisos do ruff resolvidos |
| R12 | Chat de modelagem | Skill modelar-peca com parada obrigatória de aprovação, teste de frontmatter |

## Velocidade

| Id | Item | Pronto quando |
|----|------|---------------|
| S1 | Snapshots em paralelo | bodydetails + massproperties rodam juntos (teste com Event) |
| S2 | Menos requisições | Part Studio vazio pula o massproperties de antes |
| S3 | 429 / Retry-After | GET tenta de novo uma vez; POST nunca |

## Auditoria

| Id | Item | Pronto quando |
|----|------|---------------|
| A1 | Auditoria do plugin | AUDIT.md commitado; achados altos (até 5) corrigidos com teste |
