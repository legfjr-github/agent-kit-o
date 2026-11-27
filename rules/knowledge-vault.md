# 🌐 Regra Global: Consulta e Atualização da Base de Conhecimento

1. **Memória de Longo Prazo:** O usuário mantém uma Base de Conhecimento Atômica (Markdown, estilo Obsidian) gerenciada pela skill `knowledge-vault-manager`, compartilhada entre projetos, trabalho e modelos de IA.
2. **Localização Mestre:**
   - Prioridade 1: Pasta `knowledge/` no workspace atual (se existir).
   - Prioridade 2 (Cofre Central): `{{VAULT_PATH}}`.
3. **Consulta Econômica:** Antes de pesquisar extensivamente por arquivos ou criar soluções do zero, consulte o `00_INDICE.md` do cofre para reaproveitar regras, padrões de código e decisões já tomadas.
4. **Tripé Obrigatório de Atualização:**
   Sempre que qualquer projeto, rotina ou documentação for criada ou atualizada, é **OBRIGATÓRIO** atualizar:
   - **A Nota Específica:** No diretório temático correspondente (`projetos/`, `regras_de_negocio/`, `guias_e_comandos/`, etc.).
   - **O Índice Geral:** `00_INDICE.md` com link `[[...]]`.
   - **O Log Diário:** `01_LOG_DIARIO.md` com data (`DD/MM/AAAA`), nome do projeto, o que foi **Adicionado**, **Iniciado**, **Corrigido/Removido** e as **Pendências** com detalhamento suficiente.
5. **Próximos Passos por Projeto:** Leia `02_PROXIMOS_PASSOS.md` no início de toda sessão. É um quadro curto: uma linha por item (até 220 caracteres), com o título, a data e o link da nota. O detalhe (o que fazer e como) fica na nota do projeto, na seção `## Próximos passos (detalhe)`. Ao planejar, acrescente a linha no 02 e o detalhe na nota; ao concluir, apague os dois e registre no log diário e na nota do projeto.
6. **Cofre único:** grave sempre em `{{VAULT_PATH}}`.
7. **Arquivos enxutos:** `00_INDICE.md` (uma linha por nota, até 200 caracteres), `01_LOG_DIARIO.md` (só os últimos 7 dias; o histórico fica em `log/AAAA-MM.md`) e `02_PROXIMOS_PASSOS.md` são lidos em toda sessão e não podem crescer sem limite. Depois de atualizar o tripé, rode `python "{{KIT_PATH}}\scripts\cofre.py" manter --aplicar`: ele move os dias antigos do log para `log/`, tira do 02 os itens concluídos e manda o detalhe longo para a nota do projeto, e encurta as entradas longas do índice. Para achar algo antigo, use `search_notes` (com `incluir_log=True` para o histórico) em vez de ler o log inteiro.
