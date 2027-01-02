# Guia de Referência em Design, UX e OOUX para o Projeto ATL (Code Atlas)

> **Escopo e Governança**: Documento canônico de arquitetura de experiência do usuário, modelagem orientada a objetos (OOUX / ORCA), visualização analítica de grafos, engenharia de performance percebida e acessibilidade (WCAG 2.2 Nível AA) para o Cockpit do **ATL (Code Atlas)**.
> **Fontes Primárias**: Corpus local KBB Capítulo `04 Frontend & User Experience` (20 arquivos, 518 fontes indexadas em `references.db`) e NotebookLM `KBB: Kernel Bit to BFO` (`c8112dba-46eb-490f-92ca-98c4b40681c2`), cruzados com auditoria direta do código vivo em `src/atl/publishing/infrastructure/web_assets/` (`atlas_template.html`, `atlas.js`, `atlas.css`) e das decisões arquiteturais `ADR-0011` a `ADR-0028`.


## Sumário

1. [Modelo Conceitual: Por Que OOUX + Visual Analytics no ATL](#1-modelo-conceitual-por-que-ooux--visual-analytics-no-atl)
2. [OOUX e o Processo ORCA Aplicados ao ATL](#2-ooux-e-o-processo-orca-aplicados-ao-atl)
3. [Hierarquia de Informação, Densidade de Dados e Foco Dominante](#3-hierarquia-de-informação-densidade-de-dados-e-foco-dominante)
4. [Divulgação Progressiva e Economia Cognitiva](#4-divulgação-progressiva-e-economia-cognitiva)
5. [Canvas de Exploração de Grafos e Visualização Analítica](#5-canvas-de-exploração-de-grafos-e-visualização-analítica)
6. [Painéis de Inspeção, Controles, Filtros e Legendas](#6-painéis-de-inspeção-controles-filtros-e-legendas)
7. [Status em Background, Transições e Performance Percebida](#7-status-em-background-transições-e-performance-percebida)
8. [Responsividade e Acessibilidade (WCAG 2.2 AA e WAI-ARIA 1.2)](#8-responsividade-e-acessibilidade-wcag-22-aa-e-wai-aria-12)
9. [Catálogo de Referência de Antipadrões de UX a Evitar no ATL](#9-catálogo-de-referência-de-antipadrões-de-ux-a-evitar-no-atl)
10. [Auditoria Atual do Cockpit ATL e Checklist de Revisão de Wave / PR](#10-auditoria-atual-do-cockpit-atl-e-checklist-de-revisão-de-wave--pr)
11. [Referências Bibliográficas e Rastreabilidade no KBB](#11-referências-bibliográficas-e-rastreabilidade-no-kbb)


## 1. Modelo Conceitual: Por Que OOUX + Visual Analytics no ATL

O **ATL (Code Atlas)** opera como uma aplicação analítica de **postura soberana** (*Sovereign Posture*, Alan Cooper, *About Face*, 2014): o engenheiro permanece em sessão contínua de investigação arquitetural sobre grafos densos de código, histórico Git e evidências determinísticas por dezenas de minutos. Nesse regime de uso intensivo, cada atrito estrutural se acumula de forma recursiva. Quando uma interface organiza a navegação por telas isoladas ou por listas de verbos desconectados, cada nova funcionalidade exige componentes duplicados, obriga o analista a reaprender onde os atributos residem e amplia o custo de manutenção do frontend. A partir desse acúmulo, equipes tendem a inserir textos explicativos, alertas e botões extras para compensar a perda de clareza, o que reduz ainda mais a área útil do canvas e aprofunda a fragmentação visual.

A combinação de **Object-Oriented UX (OOUX / ORCA)** (Sophia V. Prater) com **Visual Analysis** (Ben Shneiderman, Jeffrey Heer, Tamara Munzner, Colin Ware) interrompe esse ciclo ao estabelecer uma arquitetura análoga à de um **atlas cartográfico**: o território subjacente (os **Objetos** e suas **Relações** estruturais) permanece invariante, enquanto as **Projeções** (`Blueprint`, `Treemap`, `DSM Matrix`, `Forest Tree`, `Analytics`, `Investigate`) e as **Lentes** (`Architecture`, `Diff`, `Hotspots`, `Quality`, `ADR / SPEC`, `Effects`, `Configuration`, `Persistence`, `Errors`, `Concurrency`, `Ownership`, `Runtime Overlay`) funcionam como camadas temáticas sobre o mesmo sistema de coordenadas (o hash da URL) e a mesma legenda cartográfica. Quando um território mantém forma, identidade e relações consistentes entre todos os mapas temáticos, o usuário transfere o aprendizado espacial de uma vista para a outra com custo cognitivo próximo de zero.


## 2. OOUX e o Processo ORCA Aplicados ao ATL

O OOUX parte do princípio cognitivo de **substantivos antes de verbos** (*nouns before verbs*): seres humanos identificam as entidades do domínio primeiro e, em seguida, selecionam ações sobre essas entidades. Enquanto a Programação Orientada a Objetos (OOP) estrutura o comportamento interno do código, o OOUX estrutura o que o usuário reconhece como objeto na interface, atuando como um **terceiro diamante** (*Triple Diamond*) posicionado entre a descoberta de domínio e o desenho de telas.

```mermaid
flowchart LR
    R["Pesquisa e Domínio ATL (AST, Git, ADRs)"] --> O["ORCA: O (Objects + SIP)"]
    O --> REL["ORCA: R (NOM + Cardinalidade + MCSFD)"]
    REL --> CTA["ORCA: C (CTA Matrix por Papel)"]
    CTA --> ATT["ORCA: A (Object Map: Core vs Metadata)"]
    ATT --> REP["Representação Coerente (Canvas, Inspetor, Tabelas, URL)"]
    REP -. "Auditoria de Shapeshifters e Testes" .-> O
```

### 2.1 Os 4 Elementos do ORCA

1. **O: Objects (Objetos)**
   * **Definição**: Os substantivos centrais com valor direto para o usuário e para o propósito analítico do sistema. São identificados por meio de *Noun Foraging* (extração sistemática de substantivos recorrentes em glossários, ADRs, SPECs, entrevistas e casos de uso). Para manter a carga cognitiva controlada no início da modelagem, Prater recomenda iniciar com no máximo **5 objetos centrais** antes de derivar objetos secundários.
   * **Critério SIP de validação**: Um substantivo candidato qualifica como objeto de interface quando satisfaz três condições simultâneas:
     * **S (Structure / Estrutura)**: possui atributos próprios estáveis e mensuráveis.
     * **I (Instances / Instâncias)**: possui instâncias concretas enumeráveis no payload ou armazenamento (objetos conceituais como *Lente* ou *Regra* também passam em SIP quando possuem estrutura, instâncias e propósito).
     * **P (Purpose / Propósito)**: responde a uma necessidade real de decisão ou navegação do usuário.

2. **R: Relationships (Relações)**
   * **Definição**: As conexões estruturais entre objetos e sua **cardinalidade** expressa em linguagem natural com o verbo *"tem"* (*has*). Essa declaração define regras de interface e engenharia antes do primeiro wireframe:
     * *"tem exatamente um"* (`1:1`): origina um campo ou vínculo obrigatório na interface.
     * *"tem zero a um"* (`0..1`): exige especificação explícita de estado vazio (*empty state*) ou ausência declarada.
     * *"tem zero a muitos"* ou *"um a muitos"* (`0..N` / `1..N`): origina coleção navegável com ordenação, filtragem e contagem visível.
     * *"muitos para muitos"* (`N:N`): exige navegação bidirecional ou objeto de junção (*junction object*, como `Aresta de Evidência` conectando dois nós com linhas exatas de importação).
   * **Nested-Object Matrix (NOM)**: Para impedir que diagramas de caixas e setas degenerem em emaranhados ilegíveis quando o sistema ultrapassa uma dezena de objetos, a NOM posiciona todos os objetos nos eixos X e Y. Cada célula documenta uma direção da relação com cartões empilháveis, e a **diagonal principal** captura autorrelações (como um `Módulo` que importa outros `Módulos` ou um `Commit` que referencia `Commits` pais no DAG). No *Object Map*, essas relações viram **objetos aninhados** (*nested objects*), definindo diretamente os caminhos de navegação e expondo antecipadamente onde ocorrerão estados vazios.
   * **Checklist MCSFD por relação**: Na rodada de requisitos, toda relação passa pela verificação **MCSFD** (*"My Cat Saving Fire Department"*): **M**echanics (mecanismo de criação do vínculo: estático via AST, histórico via Git, manual pelo analista), **C**ardinality (média e máximo esperados de conexões), **S**orting & **F**iltering (critérios de ordenação e filtragem da lista aninhada) e **D**ependency (o que ocorre se um objeto vinculado for removido ou filtrado).

3. **C: Calls-to-Action (CTAs)**
   * **Definição**: Verbos fortes que representam operações executáveis diretamente sobre um objeto específico (por exemplo: `Inspecionar Evidência`, `Simular Corte`, `Fixar no Notebook`, `Priorizar Backfill`, `Comparar A vs B`), descartando verbos genéricos como *visualizar*.
   * **CTA Matrix (Objetos × Papéis/Modos)**: Cruza os Objetos (colunas) com os Papéis ou Modos de Operação distintos (linhas) definidos por grupos de capacidade real (no ATL: `Leitor Estático Offline` em `atlas.html`, `Operador Live` via `Workspace Server` e `Auditor de Arquitetura`). Cada célula especifica quem executa qual ação em qual objeto, produzindo ao mesmo tempo o inventário de interações e a matriz de capacidades/restrições (como o encaminhamento transparente para `#static-mode-dialog` no modo offline).

4. **A: Attributes (Atributos)**
   * **Definição**: Os dados carregados por cada objeto no **Object Map** (mantido como fonte estrutural viva para dezenas de atributos), divididos em duas categorias funcionais:
     * **Core Content (Conteúdo Principal)**: informação essencial que torna cada instância única e legível (identificador canônico, nome/título, caminho relativo, assinatura, docstring, trecho de código, corpo de ADR/SPEC). Todo objeto exige ao menos um item de *Core Content*.
     * **Metadata (Metadados)**: campos estruturados sobre o objeto usados para **ordenar, filtrar, agrupar e escanear** (tipo/kind, linguagem, camada declarada, `LOC`, `max_cc`, `churn`, `recent_churn`, `fan_in`, `fan_out`, `ingestion_state`, `payload_generation`, denominadores analisados).

### 2.2 As 4 Rodadas do Processo ORCA (15 a 16 Passos) Adaptadas às Waves do ATL

O processo ORCA refina os quatro pilares em resolução crescente ao longo de quatro rodadas iterativas, integrando diretamente o ciclo governado de Waves do ATL (`ADR -> SPEC -> Red -> Green+Refactor`):

| Rodada ORCA | Foco Estrutural | Passos Essenciais (O, R, C, A) | Artefato Resultante e Integração no ATL |
| :--- | :--- | :--- | :--- |
| **1. Discovery (Descoberta)** | Mapear o sistema e expor lacunas (*unknown unknowns*) | O1: *Noun Foraging* em `GLOSSARY.md` e ADRs; R1: NOM inicial; C1: *CTA Matrix* inicial por modo; A1: *Object Map* inicial separando *Core Content* e *Metadata*. | Mapa inicial de objetos e lista de perguntas técnicas antes de redigir uma nova `ADR-XXXX`. |
| **2. Requirements (Requisitos)** | Detalhar regras sob rigor de engenharia e negócio | O2: **Object Guide** (glossário completo com **estimativa de volume de instâncias**: ex., 1 a 20 contextos, 50 a 5.000 módulos, 500 a 50.000 símbolos); R2: auditoria **MCSFD** + herança/*tree systems*; C2: *object-oriented user stories* (quem + ação + objeto + porquê + quando/condições); A2: tipos, unidades, regras de ausência e redação segura. | Alimenta diretamente a seção *Domain Model* da `ADR-XXXX`, o contrato JSON em `SPEC-XXXX` e os termos canônicos em `docs/GLOSSARY.md`. |
| **3. Prioritization (Priorização)** | Ranquear valor de usuário/negócio e cortar escopo com coerência | O3, R3, C3, A3: ranqueamento de objetos, relações, CTAs e atributos entre entrega atual e ondas futuras. Aplicação do ***trickle-out effect*** (efeito cascata): adiar um objeto remove automaticamente suas relações, CTAs e atributos dependentes do escopo da Wave, mantendo o registro preservado para ondas futuras. | Define escopo exato da Wave e dos checkpoints (ex.: Checkpoints 1 a 4 da `ADR-0028`), eliminando telas órfãs ou ações sem objeto. |
| **4. Representation (Representação)** | Traduzir estrutura priorizada em interface consistente | O4: identidade visual única por tipo de objeto; R4: fluxos de navegação e aninhamento (*Navigation Flow*); C4: posicionamento de CTAs no objeto (canvas, inspetor, menu); A4: *OOUX-style sketching*, layout de cartões/tabelas/inspetor e auditoria de *shapeshifting budget*. | Especificação de DOM/ARIA/CSS em `atlas_template.html`, `atlas.css` e `atlas.js` com testes determinísticos de contrato. |

### 2.3 Validação SIP dos Objetos do Projeto ATL

A tabela abaixo aplica o critério **SIP** (*Structure, Instances, Purpose*) ao domínio real do ATL (`schema_version = "1.1"`, `docs/GLOSSARY.md`, `ADR-0001` a `ADR-0028`):

| Objeto Canônico ATL | Estrutura (Core Content + Metadata) | Instâncias Concretas no ATL | Propósito para o Usuário | Prioridade ORCA |
| :--- | :--- | :--- | :--- | :--- |
| **1. Projeto / Repositório** (`Project`) | Core: `repo_name`, `slug`, caminho/URL, `README.md`, `CONTEXT-MAP.md`. Metadata: linguagens detectadas, `status` (`ready`, `updating`, `stale`, `failed`, `not_built`), tamanho real de cache, `last_checked_at`, `payload_generation`. | `atl`, `PES`, repositórios locais em `Continue` / `Discovered locally` e remotos em `Remote repositories`. | Selecionar qual base de código analisar, acompanhar saúde de ingestão e alternar projetos sem mistura de estado. | Núcleo (MVP) |
| **2. Branch** (`BranchRecord`) | Core: `name`, `branch_code` (`#b1`, `#b2`, ...). Metadata: `tip_ts`, `is_default`, divergência `+X vs main`, índices de commits na raia. | `#b1 wave-31-p1-hover-reading-engine`, `#b2 main`. | Isolar linhagens evolutivas e comparar entregas entre ramos no Git-Graph Timeline e no Diff A/B. | Núcleo (MVP) |
| **3. Snapshot / Commit** (`CommitRecord`) | Core: `sha`, `short_sha`, assunto completo, timestamp, autor, refs `ADR/SPEC`. Metadata: `parents[]`, `ingestion_state` (`ready`, `queued`, `partial`, `failed`), `provisional_metrics`, contadores de delta (`+A / ~M / -R`). | `1461ea1`, `9fd6fb6`, cada nó no `#timeline-graph-svg`. | Ancorar toda métrica, documento e topologia a um ponto exato e auditável no tempo; priorizar backfill ao clique. | Núcleo (MVP) |
| **4. Entidade Estrutural / Nó** (`Context`, `Module`, `Class`, `Function`, `Method`) | Core: `id`, nome completo, caminho `RepoRelPath`, assinatura, docstring, trecho de fonte. Metadata: `kind` (`CON`, `MOD`, `CLS`, `FN`, `MTH`), zona declarada (`ZonePolicy` ou `Undeclared`), `LOC`, `complexity_max` + `max_cc_owner`, `churn`, `recent_churn`, `fan_in`, `fan_out`, `is_stub`, `is_generated`, `doc_coverage`, `mapped_tests`, `purity_state`, `config_role`, `persistence_role`. | `atl.publishing`, `payload_builder.py`, `SynthesizeAtlasUseCase`, `renderBlueprintGraph`. | Investigar arquitetura, acoplamento, hotspots, qualidade, efeitos, configuração e risco de mudança do nível macro (Z0) ao símbolo folha (Z3). | Núcleo (MVP) |
| **5. Relação / Aresta de Evidência** (`ImportEvidence` / `CallEdge`) | Core: par `(source, target)`, tipo de relação (`imports`, `calls`, `inherits`), lista de `ImportEvidence` (`file:line`, `symbols[]`). Metadata: direção unificada (`A → B` significa `A` depende de `B`), peso, escopo (`internal` vs `cross-context`), `in_cycle` (SCC Tarjan), `rule_state` (`allowed`, `forbidden`, `expected_missing`, `undeclared`). | `publishing -> contracts (14 imports)`, arestas clicáveis no Blueprint e células na DSM Matrix. | Provar acoplamento com rastreabilidade vertical até a linha exata do código, diagnosticar ciclos e auditar regras arquiteturais. | Núcleo (MVP) |
| **6. Lente / Projeção** (`Lens` / `Projection`) | Core: nome da lente/projeção, pergunta analítica respondida, fonte determinística. Metadata: `natural_level` (`Z0..Z3`), fórmula/escala, `analysis_scope` (denominadores analisados), versão de tabela (`EFFECTS_TABLE_VERSION`, `COMPAT_RULES_VERSION`), limitações declaradas. | 6 Projeções (`Blueprint`, `Treemap`, `DSM`, `Forest Tree`, `Analytics`, `Investigate`) e 12 Lentes (`Architecture` até `Runtime Overlay`). | Reprojetar o mesmo grafo subjacente sob uma pergunta analítica específica com transparência total sobre escala, baseline e limites. | Núcleo (MVP) |
| **7. Regra / Documento** (`ArchitectureRule` / `ADR` / `SPEC` / `ProjectDoc`) | Core: `id` (`ADR-0028`, `SPEC-0028`, `README.md`), título, corpo Markdown sanitizado, proveniência `path @ sha`. Metadata: `status`, `date`, `truncated`, `total_chars`, lista de `ref_evidences[]` (`commit_message`, `docstring`, `document_index`). | `ADR-0028`, `SPEC-0027`, regras em `.atl-rules.json` ou `[tool.importlinter]`. | Ligar decisões arquiteturais e políticas declaradas diretamente aos símbolos e arestas afetados, sem depender de ferramentas externas. | Núcleo (MVP) |
| **8. Visão Salva / Notebook** (`SavedView` / `InvestigationNotebook`) | Core: rótulo textual, pergunta de investigação, notas declaradas do autor (separadas de fatos coletados), URL hash `#v=1&...`, evidências fixadas. Metadata: proveniência `(repo, branch, sha)`, estado de deriva (`checkInvestigationDrift`). | Bookmarks em `#saved-views-popover` e cadernos em `#inv-pane-notebook`. | Registrar, auditar e compartilhar recortes analíticos reproduzíveis e Evidence Packs portáteis. | Secundário (Wave 19+) |

### 2.4 Nested-Object Matrix (NOM) do ATL

A NOM abaixo elimina diagramas emaranhados e formaliza todas as relações direcionadas (leitura: **Linha "tem" Coluna**). A **diagonal principal** explicita as autorrelações críticas do grafo de código e do DAG Git.

| Objeto (Origem ↓) \ Destino → | Projeto | Branch | Snapshot / Commit | Entidade Estrutural (Nó) | Aresta de Evidência | Lente / Projeção | Regra / Documento | Visão Salva / Notebook |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Projeto** | *Diagonal*: `0..N` projetos irmãos no Workspace (desambiguados por caminho em homônimos) | `1..N` branches ordenadas (`#b1..#bN`) | `1..N` commits no DAG global | `0..N` entidades via snapshot ativo | `0..N` arestas via snapshot ativo | `12` lentes e `6` projeções aplicáveis | `0..N` docs (`README`, `CONTEXT-MAP`, `GLOSSARY`, ADRs, regras) | `0..N` visões salvas e notebooks vinculados ao slug |
| **Branch** | `1:1` projeto proprietário | *Diagonal*: `0..N` bifurcações/merges com outras branches (`+X vs main`) | `1..N` commits na raia (ordenados cronologicamente) | `0..N` entidades na linhagem da branch | `0..N` arestas no tip ou histórico | Estado de leitura via URL | `0..N` refs citadas nos commits da branch | `0..N` visões ancoradas na branch |
| **Snapshot / Commit** | `1:1` projeto | `1..N` branches que contêm este commit | *Diagonal*: `0..N` `parents[]` e `0..N` filhos no Commit DAG; `0..1` par de comparação `Base A ↔ Target B` | `0..N` contextos, módulos, classes e funções extraídos | `0..N` arestas AST (`context_deps`, `module_deps`, `calls`) | `1` estado `ingestion_state` que governa completude das lentes | `0..N` `project_docs` versionados (`path @ sha`) e `ref_evidences[]` | `0..N` evidências fixadas com detecção de drift entre commits |
| **Entidade Estrutural (Nó)** | `1:1` projeto | `1..N` branches onde existe | `1..N` snapshots na sua *Lineage* | *Diagonal*: `0..1` pai hierárquico (`Z0 > Z1 > Z2 > Z3`); `0..N` filhos; `0..N` `Dependents (↑)` e `Dependencies (↓)` | `0..N` arestas incidentes de entrada e saída (com `file:line`) | `1` conjunto de métricas por lente ativa (ou `N/A` explícito) | `0..N` `ref_evidences[]`, `0..1` zona declarada (`ZonePolicy`) | `0..N` fixações em Notebooks ou seleções em Visões Salvas |
| **Aresta de Evidência** | `1:1` projeto | Via commit | `1:1` snapshot (ou delta em Diff A/B) | Exatamente `2` extremidades ordenadas (`source -> target`, `source` depende de `target`) | *Diagonal*: `0..N` arestas que compõem um mesmo ciclo SCC (Tarjan) | `1` classificação visual por lente (`allowed`, `forbidden`, `cycle`, `runtime`) | `0..N` regras arquiteturais avaliadas (`undeclared` quando `0`) | `0..N` evidências fixadas com saltos `file:line` |
| **Lente / Projeção** | Aplicada ao projeto ativo | Aplicada à branch ativa | Aplicada ao commit ativo (declara `provisional` se backfill incompleto) | Reclassifica `0..N` entidades conforme `natural_level` e `analysis_scope` | Reclassifica `0..N` arestas (ciclos, violações, runtime) | *Diagonal*: `1` combinação ativa `(tab, lens, z)` na URL; `0..1` lente em *Reversible Preview* | `0..N` tabelas versionadas (`EFFECTS_TABLE_VERSION`, `QUALITY_RULES`) | Serializada em `#v=1&tab=...&lens=...&z=...` |
| **Regra / Documento** | `1:1` projeto | Via commit | `1..N` commits com versão própria (`path @ sha`) | `0..N` entidades referenciadas via `ref_evidences[]` | `0..N` arestas avaliadas pela regra | Filtra e colore a lente `Architecture` e `ADR / SPEC` | *Diagonal*: `0..N` ADRs/SPECs relacionadas (`related[]`, `supersedes[]`) | `0..N` documentos fixados no Notebook |
| **Visão Salva / Notebook** | `1:1` projeto | `1:1` branch de referência | `1:1` commit de proveniência (`sha`) | `0..N` entidades selecionadas ou fixadas | `0..N` arestas/caminhos fixados | `1` recorte completo `(tab, lens, z, filtros)` | `0..N` refs fixadas | *Diagonal*: exporta `0..N` *Evidence Packs* (Markdown/JSON) |

### 2.5 CTA Matrix do ATL (Objetos × Modos de Operação)

Todos os verbos fortes pertencem diretamente a um objeto e respeitam o contrato do `ADR-0028` (**hover lê e pré-visualiza; clique executa e confirma**):

| Objeto | Modo 1: Leitor Estático Offline (`atlas.html`) | Modo 2: Operador Live (`Workspace Server`) | Modo 3: Auditor de Arquitetura (Investigação) | Onde Ancorar na UI (Prevenção de *Broken Objects*) |
| :--- | :--- | :--- | :--- | :--- |
| **Projeto** | Inspecionar identidade e modo (`Static`); exportar SVG/PNG; tentar ação live abre `#static-mode-dialog` explicativo | Trocar projeto (`Switch Project`); adicionar local/Git URL/pasta (`+ Add`); `Rebuild Index`; `Cancel` backfill; `Rename`; `Remove from list` vs `Remove list & cache`; `Export Offline HTML` | Auditar frescor de cache (`#cache-status-popover`), `payload_generation` e `cache_stats` | Menu `Project actions`, modal `#project-picker-dialog` (overflow por linha) e `#reading-status-btn` |
| **Branch** | Alternar branch (`#branch-select`); inspecionar divergência `+X vs main` | Alternar branch e acionar verificação remota (`ls-remote`) | Comparar tips de branches distintas no modo `Diff A → B` | `#branch-select`, raia no `#timeline-graph-svg` e `#diff-pickers` |
| **Snapshot / Commit** | Navegar commit (`←`, `→`, clique no nó, `Home`, `End`); reproduzir evolução (`Play`/`Pause`); ativar `Diff A → B`; expandir assunto truncado | **Priorizar ingestão** de commit `queued`/`partial` ao clique (`POST /api/projects/<slug>/prioritize`); retentar commit `failed` | Inspecionar delta, pais, símbolos e proveniência (`#commit-hash-popover`) | Nós do `#timeline-graph-svg`, `#timeline-transport`, `#btn-diff-toggle` e `#commit-summary` |
| **Entidade Estrutural (Nó)** | Selecionar (`Click` -> *Blast Radius*); multi-selecionar (`Ctrl/Cmd+Click` -> *Union Blast Radius*); desselecionar (re-clique, `Escape`, fundo vazio); aprofundar nível (`Double-Click` Z0→Z1→Z2→Z3); copiar caminho; abrir no editor (URI validada) | Todas as ações do modo estático com atualização reativa conforme backfill finaliza métricas provisionais | `Compare` (A vs B), `Find Path` (BFS/DFS), `Simulate Cut` (what-if em memória), `Pin to Notebook`, filtrar em `Deterministic Query` | Diretamente no nó do canvas, no cabeçalho do Permanent Inspector e no menu de ações da entidade |
| **Aresta de Evidência** | Inspecionar lista de `ImportEvidence` (`file:line`, símbolos importados) no Inspector; filtrar `Cycles only` ou `Violations only` | Idem | `Simulate Cut` na aresta (`cut_edge` / `replace_edge`); `Pin to Notebook`; rastrear caminho mínimo | Clique direto na aresta no Blueprint, célula da DSM Matrix e seção de relações no Inspector |
| **Lente / Projeção** | Alternar projeção (tabs / `Cmd+K`); alternar lente (`#lens-select`); *Reversible Lens Preview* no hover (`400ms`); consultar `#lens-guide-popover` no rótulo `LENS`; filtrar pela Legenda Interativa | Idem | Carregar `runtime_overlay.json` (client-side `FileReader`); verificar `analysis_scope` e `natural_level` | `.axis-bar` (Lente à esquerda + abas de projeção), `#universal-legend-bar` interativa |
| **Regra / Documento** | Ler `README`, `CONTEXT-MAP`, `GLOSSARY` e `ADR/SPEC` no leitor sanitizado in-Inspector; filtrar grafo por `Ref` (`ADR-XXXX`) | Idem + reindexar se documento faltar em cache legado | Auditar violações, `undeclared` e `expected_missing` por regra | `Project Home` (abas/links de docs), lista `ref_evidences[]` no Inspector, `#rules-status-pill` |
| **Visão Salva / Notebook** | Salvar visão (`localStorage`), copiar link `#v=1&...`, abrir visão salva; criar notas, fixar evidências, exportar *Evidence Pack* (MD/JSON) | Idem | Executar `checkInvestigationDrift` ao trocar de commit | `Tools -> Saved Views` e `#inv-pane-notebook` |

### 2.6 Object Map Consolidado do ATL e As 4 Leis do OOUX

Para sustentar consistência estrutural absoluta entre Blueprint Graph, Treemap, DSM, Forest Tree, Investigate e Permanent Inspector, todo componente que representa uma **Entidade Estrutural** obedece a um único *Object Map*:

* **Core Content (sempre presente na representação detalhada e acessível no cartão rápido)**: `kind` (ícone + forma + sigla legível), nome canônico completo (sem truncamento irreversível), caminho ancestral (`Context > Module > Class`), descrição declarada (docstring ou `Undeclared`).
* **Metadata (sempre padronizada com unidade, fórmula e denominador)**: `LOC`, `complexity_max` + `max_cc_owner`, `churn` / `recent_churn`, `Dependents (↑)` / `Dependencies (↓)` (contagens diretas e transitivas), `doc_coverage` (`doc/total`), `mapped_tests`, `is_stub` / `is_generated`, estado da lente ativa.
* **Nested Objects (navegáveis em 1 clique)**: filhos do próximo nível Z, arestas incidentes (`ImportEvidence`), `ref_evidences[]` (`ADR/SPEC`), testes mapeados, consumidores de configuração/persistência.
* **CTAs ancoradas no objeto**: `Drill down` (quando possui filhos), `Compare`, `Find Path`, `Simulate Cut`, `Pin to Notebook`, `Copy path`, `Open in Editor`.

Esse contrato operacionaliza diretamente **as 4 Leis do OOUX** (Sophia Prater):
1. **Law of Objects** (*objetos diferentes parecem diferentes*): contextos, módulos, classes, funções, stubs, pacotes externos e ciclos recebem formas/glifos e ícones distintos (evitando *Masked Objects*).
2. **Law of Relationships** (*objetos conectados na mente do usuário são conectados na interface*): toda menção a um contexto, módulo, símbolo, aresta ou ADR no Inspector, na busca ou em tabelas funciona como link navegável com destaque sincronizado no canvas (evitando *Isolated Objects*).
3. **Law of CTAs** (*quem deseja agir sobre um objeto alcança a ação no próprio objeto*): `Compare`, `Find Path`, `Simulate Cut`, `Open in Editor` e `Prioritize` residem no objeto ou no seu Inspector acoplado (evitando *Broken Objects*).
4. **Law of Attributes** (*objetos iguais mantêm identidade e atributos consistentes entre vistas*): um módulo exibe as mesmas métricas, unidades, direção `A → B` e convenção de ausência no Blueprint, no Treemap, na DSM, no Forest Tree, no Investigate e no Inspector. Variações intencionais (*Intentional Shapeshifting*, como resumo compacto no hover vs tabela completa no Inspector) consomem um **orçamento restrito de variação** (*shapeshifting budget*) justificado apenas por mudança explícita de nível de detalhe.


## 3. Hierarquia de Informação, Densidade de Dados e Foco Dominante

### 3.1 Princípios Fundamentais do Corpus KBB

* **Razão Dados-Tinta e Razão Sinal-Ruído**: Edward Tufte (*The Visual Display of Quantitative Information*, 1983/2001) estabelece a maximização do *data-ink ratio*, dedicando os pixels visíveis aos dados e removendo molduras, sombras pesadas e ornamentos decorativos. Cole Nussbaumer Knaflic (*Storytelling with Data*) e Nancy Duarte (*Resonate*) traduzem essa regra para a cognição: cada elemento supérfluo consome memória de trabalho com **carga cognitiva extrínseca**, dentro de uma janela inicial de **3 a 8 segundos** em que o leitor decide se consegue orientar a leitura na tela.
* **Alta Densidade Sustentada por Hierarquia**: Produtos analíticos densos como **Palantir Foundry (`Blueprint.js`, `Workshop`, `Vertex`)** e **Linear** operam sob a premissa de que cada troca de página gera atrito cognitivo. A densidade legível apoia-se em três pilares concretos documentados no KBB:
  1. **Tipografia funcional compacta**: família sem serifa de alta legibilidade (`Inter` / `Geist` entre `11px` e `13px` em controles densos; alinhamento numérico obrigatório via `font-variant-numeric: tabular-nums` em todas as tabelas e cartões de métricas; piso de legibilidade de `12px` a `14px` em rótulos de eixos e tabelas em telas desktop).
  2. **Hierarquia por contraste sutil**: superfícies neutras, bordas finas (`1px solid #cbd5e1` ou `#e2e8f0`) e variações discretas de fundo delimitam regiões, reservando saturação cromática para sinais analíticos e exceções (como ciclos, violações, conflitos de pureza ou desvios relevantes).
  3. **Espaçamento intencional**: *padding* compacto em listas e tabelas analíticas e margens generosas em superfícies de leitura longa (como o leitor de `README` e `ADR/SPEC` no Inspector).
* **Atributos Pré-Atentivos (Colin Ware e Stephen Few)**: Segundo Colin Ware (*Information Visualization: Perception for Design*), atributos processados a uma taxa **inferior a 10 ms por item** disparam detecção pré-atentiva imediata (*pop-out*), enquanto buscas seriais não pré-atentivas exigem **40 ms ou mais por item**. Empurrar o cromo estrutural para tons neutros de cinza e aplicar no máximo um ou dois atributos pré-atentivos (posição espacial, contorno destacado, matiz de exceção, marca adicionada) cria uma ordem de leitura explícita validável pelo teste prático de Knaflic: *"Where are your eyes drawn?"* (desviar o olhar e registrar exatamente o primeiro, segundo e terceiro pontos de pouso visual).
* **Postura Soberana e Eliminação de *Excise* (Alan Cooper, *About Face*)**: Em aplicações de postura soberana, qualquer esforço de gerenciamento de janela, troca de aba para ler propriedades ou repetição de controles constitui ***excise*** (fricção operacional). Manter o canvas analítico acoplado a um **Permanent Inspector** redimensionável elimina o *excise* de navegação entre lista e detalhe.

### 3.2 As Três Famílias de Tela e a Arquitetura de Vistas do ATL

O guia de painéis densos no KBB (`04 Frontend & User Experience 06.md`, Brasil GEO) demonstra que misturar diferentes ritmos de leitura na mesma tela degrada todas as tarefas simultaneamente. Cada família de tela cumpre um contrato próprio:

| Família de Tela | Ritmo e Objetivo | Nível de Interação | Correspondência Correta no ATL |
| :--- | :--- | :--- | :--- |
| **1. Relatório de Leitura** | Leitura sequencial, conclusão explícita, auditoria assíncrona | Mínima; foco em texto, evidências e tabelas estáticas | Dossiers Markdown gerados (`atl rebuild --markdown`), *Evidence Packs* exportados do `Investigation Notebook` e leitor de `ADR/SPEC` no Inspector. |
| **2. Painel de Monitoramento** | Detecção rápida de desvios e saúde geral em uma única dobra (estilo Stephen Few: até 3 faixas nomeadas, 1 indicador herói, leitura da manchete em 5 s) | Período/commit na URL e 1 clique para aprofundar | Visão `Analytics & Lineage` (tendência temporal, hotspots consolidados, denominadores de cobertura/dormência) e cabeçalho de resumo de estado (`#reading-status-btn`, `#config-collapsed-summary`). |
| **3. Painel de Exploração** | Investigação causal, filtros combinados, *drill-down* e simulação | Alta: zoom semântico, seleção múltipla, *Blast Radius*, filtros, comparações | `Blueprint Graph`, `Treemap`, `DSM Matrix`, `Forest-to-Leaf Tree` e `Investigate` (Query, Compare, Path Finder, Simulate Cut). |

### 3.3 Foco / Herói Dominante e Orçamento da Primeira Dobra no ATL

No Cockpit do ATL, **existe um único herói dominante: o canvas principal dentro de `#content-stage` (`#cy-container`, `#treemap-svg`, `#dsm-svg`)**. Toda decisão de layout deve obedecer às seguintes métricas verificáveis:

* **Orçamento vertical em `1280×800`**: O cromo acima do canvas (`.topbar-primary`, linha colapsada `#config-collapsed-summary`, `.axis-bar` e barra compacta de controles) deve consumir no máximo **20% a 24% da altura da viewport** (~160 px a 192 px com `#config-strip` colapsado por padrão em sessões recorrentes), garantindo que **≥ 75% da área vertical acima da dobra** pertença ao canvas de exploração e ao Permanent Inspector.
* **Proporção horizontal Canvas × Inspector**: Em `1280 px`, o canvas retém entre **66% e 74% da largura** e o Permanent Inspector ocupa **26% a 34%** (`320 px` a `440 px` iniciais, redimensionável entre `280 px` e `56vw` via `#inspector-resizer`, persistido em `localStorage` com `cyInstance.resize()` sincronizado).
* **Ordem de leitura alinhada à decisão**:
  1. **Ponto 1 (Herói)**: Topologia e destaques pré-atentivos da lente ativa no canvas.
  2. **Ponto 2 (Enquadramento mínimo)**: Título de leitura em 1 linha (`#content-view-title`: projeto, commit, projeção, nível Z, lente) + estado de frescor (`#reading-status-btn`).
  3. **Ponto 3 (Aprofundamento sob demanda)**: Permanent Inspector exibindo o objeto selecionado (ou `Project Home` focado em documentação e pontos de entrada, eliminando repetição do cabeçalho).


## 4. Divulgação Progressiva e Economia Cognitiva

### 4.1 Princípio Operacional e Mecanismo Causal

A **divulgação progressiva** (*Progressive Disclosure*, Nielsen Norman Group; Alan Cooper) exibe inicialmente apenas os dados e controles de uso frequente para agir com precisão e revela detalhes especializados sob demanda (em hover, foco de teclado, seleção ou gaveta expansível). O mecanismo cognitivo que sustenta esse padrão é o limite da memória de trabalho visual e operacional (Colin Ware): ao isolar controles secundários do campo visual primário, reduz-se o tempo de busca visual (Lei de Hick) sem ocultar capacidades avançadas.

Regras normativas do corpus KBB aplicadas ao ATL:

* **Teto de dois níveis**: Estruture a revelação progressiva em no máximo **dois níveis** (Nível 1: superfície primária de trabalho; Nível 2: popover ancorado, gaveta expansível *sticky* ou painel de detalhe no Inspector). Quando uma configuração exige três níveis encadeados, mova-a para uma visão dedicada ou simplifique os padrões (*smart defaults*).
* **Estado expansível persistente (*sticky*)**: Controles como `#config-strip` e seções do Inspector devem memorizar o estado aberto/colapsado em `localStorage`, permitindo que usuários experientes mantenham o espaço de trabalho adaptado ao seu ritmo.
* **Proibição de fluxos em etapas forçadas (*Staged Disclosure* / *Wizards*)**: Conforme documentado por Alan Cooper (*About Face*), *wizards* obrigatórios degradam em interrogatórios lineares para usuários recorrentes e frequentemente encobrem modelos de implementação crus. No ATL, operações como adicionar repositório, configurar filtros, executar `Deterministic Query`, comparar A/B ou simular corte devem oferecer **acesso direto com padrões inteligentes** (*smart defaults*) e pré-validação imediata em uma única superfície.

### 4.2 Arquitetura de Divulgação em 3 Camadas no ATL (Integrada ao `ADR-0028`)

| Camada | Gatilho | Superfície no ATL | O Que Revela | Contrato de Estado |
| :--- | :--- | :--- | :--- | :--- |
| **Camada 0 (Sempre visível)** | Carga inicial | Canvas (herói) + linha de resumo `#config-collapsed-summary` + `.axis-bar` + Permanent Inspector | Topologia do nível Z atual, codificação da lente ativa, legenda interativa compacta e visão `Project Home` (ou objeto selecionado). | Representa o estado comprometido na URL `#v=1&...`. |
| **Camada 1 (Leitura efêmera sob demanda)** | Hover ou foco de teclado com **Hover Intent Delay** | `#atlas-hover-card` (`150ms`), highlight de adjacência (`0ms`), `#lens-guide-popover` (`300ms`), `#config-preview-popover` (`300ms`), *Reversible Lens Preview* (`400ms`) | Métricas primárias, fórmulas, denominadores, texto completo de itens truncados, relações imediatas e pré-visualização reversível de lente/commit. | **Imutável**: zero alteração de URL, seleção, escopo, câmera ou Inspector; dispensável com `Escape`; `CLS = 0`; zero requisições de rede. |
| **Camada 2 (Compromisso e profundidade total)** | Clique, `Enter`, duplo clique ou atalho | Permanent Inspector detalhado, `#config-strip` expandido, `Investigate` sub-panes, modais (`#search-dialog`, `#project-picker-dialog`, `#glossary-dialog`, `#help-dialog`) | Evidências `file:line` completas, código-fonte, Markdown de ADRs/SPECs, edição de filtros, simulação what-if e gerenciamento de projetos. | Atualiza URL, histórico de navegação, canvas e Inspector de forma atômica. |


## 5. Canvas de Exploração de Grafos e Visualização Analítica

### 5.1 Dois Paradigmas Complementares de Exploração

O tamanho e a heterogeneidade do grafo determinam qual paradigma de navegação produz leitura válida:

1. **Grafos pequenos e médios (Z0 Contextos e Z1/Z2 com até ~150 a 300 nós legíveis): Mantra de Shneiderman (1996)**
   * *"Overview first, zoom and filter, details on demand"*, complementado pelas três tarefas estruturais de Shneiderman: **Relate** (exibir conexões entre entidades), **History** (histórico de navegação para desfazer/retornar) e **Extract** (exportar subconjuntos, queries e *Evidence Packs*).
   * No ATL: Z0 (`Contexts`) entrega o panorama arquitetural imediato; clique seleciona vizinhança (*Blast Radius*); duplo clique aprofunda Z0 → Z1 → Z2 → Z3; o Inspector exibe detalhes sob demanda.
2. **Grafos grandes ou densos (Z1/Z2/Z3 em monorepos acima de ~300 nós ou alta densidade de arestas): Paradigma de van Ham & Perer (2009) e Heer & Boyd (2005)**
   * ***"Search / start with what you know, show context, expand on demand"***: quando o panorama completo degenera em *hairball* (como ilustrado por Munzner em redes com milhares de nós e arestas, ou redes heterogêneas com centenas de tipos misturados), a exploração deve iniciar por busca instantânea (`Cmd+K` / `Ctrl+K`), nó focal ou subgrafo de 1 a 2 saltos (*hops*), expandindo vizinhos sob demanda com **atenuação de fundo** (*hop attenuation*) e funções de **Degree-of-Interest (DOI)** que combinam importância estrutural (centralidade, `fan_in`, `hotspot_score`, participação em ciclos) com interesse corrente (seleção, busca, proximidade).

### 5.2 Mapeamento da Taxonomia de Heer & Shneiderman (2012) para o ATL

As 12 tarefas de *Interactive Dynamics for Visual Analysis* (Heer & Shneiderman, CACM 2012) fornecem um checklist completo de completude analítica para o Cockpit do ATL:

| Categoria | Tarefas (Heer & Shneiderman) | Materialização Canônica no ATL |
| :--- | :--- | :--- |
| **Data & View Specification** | `Visualize`, `Filter`, `Sort`, `Derive` | Seleção de 6 Projeções + 12 Lentes + Dual-Channel Sizing (`Visualize`); Legenda interativa + `Show Stubs` + `Attention` + `Deterministic Query` (`Filter`); Ordenação em DSM, Forest Tree e Tabelas (`Sort`); `Hotspot Score`, ciclos Tarjan, `Union Blast Radius`, `Simulate Cut` (`Derive`). |
| **View Manipulation** | `Select`, `Navigate`, `Coordinate`, `Organize` | Seleção única, multi-seleção `Ctrl/Cmd+Click` (`Select`); Zoom semântico Z0 a Z3, pan, fit, `Path Finder`, Git-Graph Timeline (`Navigate`); Sincronização bidirecional Canvas ↔ Inspetor ↔ Tabelas ↔ Minimapa (`Coordinate`); Permanent Inspector redimensionável e `#config-strip` colapsável (`Organize`). |
| **Process & Provenance** | `Record`, `Annotate`, `Share`, `Guide` | Pilha `Navigation History` (`Alt+Left` / `Alt+Right`) e histórico de commits (`Record`); `Investigation Notebook` com separação estrita entre fatos coletados e notas declaradas (`Annotate`); URL `#v=1&...`, `Saved Views`, `Evidence Pack` e `atlas.html` offline (`Share`); `#lens-guide-popover`, `Project Home` (suggested next clicks) e `#glossary-dialog` (`Guide`). |

### 5.3 Canais Visuais, Eficácia Perceptiva e Integridade (Munzner e Colin Ware)

Com base em Tamara Munzner (*Visualization Analysis and Design*, 2014) e Colin Ware (*Information Visualization*, 2004/2008), toda codificação visual no ATL obedece à separação entre **canais de identidade** (para atributos categóricos) e **canais de magnitude** (para atributos ordenados e quantitativos):

* **Ranking de eficácia para atributos categóricos (Identidade)**:
  1. **Região espacial** (territórios/contêineres de `Bounded Context` no Blueprint Z1 e grupos no Treemap).
  2. **Matiz (*hue*)** em paleta daltonismo-segura (máximo 6 a 8 categorias distinguíveis simultaneamente).
  3. **Forma / glifo / ícone** (distinção obrigatória entre `Context`, `Module`, `Class`, `Function`, `Stub`, `External Package`).
  4. **Padrão de borda / traço** (borda tracejada para `stub` ou `.metric-unavailable`; seta espessa com ícone para ciclos SCC e violações).
* **Ranking de eficácia para atributos ordenados/quantitativos (Magnitude)**:
  1. **Posição em escala comum alinhada** (gráficos de evolução temporal, barras comparativas e dispersão de Hotspots).
  2. **Comprimento / ângulo** (microbarras em *Scented Widgets*, barras de cobertura).
  3. **Área** (Treemap squarified e `Dual-Channel Node Sizing` no Blueprint, sempre com escala explícita min/max/unidade na legenda).
  4. **Luminância / saturação** (escalas contínuas perceptualmente uniformes como `viridis` / `cividis`; em escala de cinza sobre fundos não uniformes, limitar a **2 a 4 degraus** devido ao contraste simultâneo descrito por Colin Ware).
* **Separação de canais (Garner 1974 / Ware / Munzner)**:
  * **Pares separáveis (recomendados)**: `Posição espacial + Matiz` e `Matiz (Lente) + Área/Tamanho (Métrica de Escala)`. O ATL adota esse par no *Dual-Channel Node Sizing* (cor codifica a Lente ativa; tamanho codifica uma métrica independente selecionada).
  * **Pares integrais (proibidos para duas variáveis independentes)**: `Largura × Altura` (o sistema visual funde ambas em percepção única de área) e `Vermelho × Verde` no espaço RGB (fundem-se em matizes compostos e falham em ~8% dos homens com deuteranopia/protanopia).
* **Visão 2.05D e Múltiplas Vistas Coordenadas**: Colin Ware demonstra por rastreamento ocular (*eye-tracking*) que a memória visual de trabalho suporta comparações complexas com taxa de erro substancialmente menor em **múltiplas vistas coordenadas** (ex.: Grafo + Inspetor + Tabela ou `Entity Comparator` lado a lado) quando comparadas a interfaces dependentes exclusivamente de zoom repetitivo.

### 5.4 Semantic Zooming, Minimapa e Manipulação Direta

* **Semantic Zooming (Pad / LiveRAC / Sigma.js)**: O zoom no ATL altera progressivamente a densidade informacional e o tipo de representação conforme a aproximação da câmera:
  * **Macro (Z0 ou zoom < 65%)**: exibe contêineres de `Bounded Context`, contagens agregadas, denominadores analisados (`analysis_scope`), rótulos de alto nível e feixes dominantes de arestas (*Dominant Edge Bundles*, conceito do sistema Thovea), suprimindo ruído de micro-rótulos.
  * **Meso (Z1/Z2 ou zoom 65% a 140%)**: exibe módulos/classes com inventário resumido interno, glifos de tipo, badges de atenção e limiar explícito de rótulo (`labelRenderedSizeThreshold` para evitar sobreposição).
  * **Micro (Z3 ou zoom > 140%)**: exibe grafo de chamadas, assinaturas, evidências de efeitos/erros/concorrência no seu **Natural Lens Level** (`ADR-0023`) e arestas individuais clicáveis.
  * **Otimização durante movimento**: em grafos acima de 500 a 1.000 arestas (ou > 5.000 nós em WebGL), aplicar `hideEdgesOnMove` durante arraste/zoom contínuo para preservar 60 FPS.
* **Minimapa (`#graph-minimap`)**: Mantém o padrão *Overview + Detail* sem distorção não linear (técnicas *fisheye* provocam desorientação espacial documentada por Heer & Shneiderman). O minimapa exibe o retângulo exato da viewport atual, marcas periféricas para itens selecionados fora de enquadramento e clique/arraste direto para reposicionamento.
* **Manipulação Direta (Shneiderman, 1983)**: Ações sobre o canvas devem ser físicas, rápidas, incrementais e reversíveis (arrastar, clicar para selecionar, re-clicar para limpar, `Ctrl/Cmd+Click` para união de *Blast Radius*, duplo clique para *drill-down*), sempre pareadas com alternativas de teclado e ponteiro único (WCAG 2.2 SC 2.5.7).

### 5.5 Arquitetura de Renderização e Motores de Layout (Fronteiras de Escala)

Os benchmarks e diretrizes do KBB Capítulo `04` (`Cytoscape.js vs vis-network vs Sigma.js 2026`, `Tornar um grafo de conhecimento navegável`, `ForceAtlas2`) definem fronteiras claras de arquitetura:

| Motor / Tecnologia | Camada de Desenho | Faixa Prática Confortável | Pontos Fortes | Riscos e Mitigação Obrigatória |
| :--- | :--- | :--- | :--- | :--- |
| **SVG (ex.: D3.js)** | DOM vetorial | **50 a 500 nós** | Acessibilidade nativa (`title`, `desc`, ARIA), nitidez em qualquer zoom, ideal para `#timeline-graph-svg`, Treemap e DSM compactos. | Acima de ~500 nós, recálculo de estilo e *garbage collection* degradam FPS. |
| **Canvas 2D (`Cytoscape.js` + `ELK`)** *(stack atual do ATL)* | Canvas 2D na CPU | **Até ~1.000 a 3.000 elementos** (dependente de densidade de arestas e rótulos) | Excelente suporte a nós compostos (`compound nodes` Z0/Z1), formas ricas, estilos declarativos, algoritmos integrados (BFS/DFS) e roteamento ortogonal hierárquico (`ELK layered`). | Layout (`ELK` / `COSE`), *hit-testing* e redesenho competem pela *main thread*. **Obrigatório**: mover `ELK` para **Web Worker** (`elk-worker`) e perfilar com fixture real antes de ultrapassar ~1.000 nós. |
| **WebGL 2 (`Sigma.js v3/v4` + `graphology`)** | GPU shaders (rótulos SDF na v4) | **1.000 a 50.000+ nós a 60 FPS** | Tipagem forte via `graphology`, `nodeReducer`/`edgeReducer` rápidos, `FA2Layout` (ForceAtlas2) em Web Worker com **Barnes-Hut** ativado acima de 2.000 nós. | Menor suporte nativo a caixas compostas ortogonais; exige camada gêmea DOM/tabela para acessibilidade e *shaders* customizados para formas complexas. |
| **GPU Physics (`cosmos.gl`)** | Física + desenho em WebGL 2 | **50.000 a 500.000+ nós** | Escala extrema para grafos massivos. | Adequado apenas para mapas de dispersão/clusters macroscópicos, perdendo hierarquia ortogonal de arquitetura. |

**Complexidade de layout com aproximação Barnes-Hut**: quando um grafo de força ultrapassa 2.000 nós, a repulsão par a par cresce de forma quadrática e trava o navegador. A aproximação quadtree de Barnes-Hut reduz o custo por iteração para a ordem de grandeza `O(N log N)` (ordem de ene vezes o logaritmo de ene), em que `N` representa a quantidade de nós no grafo; na prática, dobrar o tamanho do repositório aumenta o custo de layout em pouco mais que o dobro, mantendo a simulação fluida dentro do Web Worker enquanto a página continua pintando a 60 quadros por segundo.

**Complexidade de destaque em hover**: o destaque de relações incidentes no ATL (`ADR-0028`) opera sobre índices de adjacência pré-computados em tempo `O(deg(v))` (ordem do grau do vértice vê), onde `deg(v)` é o número de arestas ligadas diretamente ao nó focal `v`; passar o ponteiro sobre um nó percorre apenas os seus vizinhos imediatos sem varrer o grafo inteiro, sustentando resposta em `0ms`.

**Recomendação arquitetural específica para o ATL**:
1. **Curto prazo (preservando o bundle offline atual com `Cytoscape.js` + `ELK`)**: executar `elk.bundled.js` dentro de um **Web Worker dedicado** instanciado a partir de um `Blob` inline (compatível com `atlas.html` offline e `file://`, zero CDN) para eliminar o bloqueio da *main thread* durante trocas de Z-level, escopo e regras; implementar pré-cálculo opcional de coordenadas no *build* para snapshots estáticos grandes.
2. **Médio prazo (monorepos acima de ~1.500 nós no mesmo nível)**: aplicar o paradigma *Search, Show Context, Expand on Demand* por padrão em Z2/Z3 acima de um limiar configurável (ex.: 250 nós visíveis) e conduzir benchmark representativo de `Sigma.js v4 + graphology` apenas se a renderização Canvas 2D permanecer instável após o offload do layout para Worker e agregação por contexto.


## 6. Painéis de Inspeção, Controles, Filtros e Legendas

### 6.1 Fonte Única de Verdade na URL ("Um Estado, Uma Origem")

Conforme o padrão arquitetural do KBB (`04 Frontend & User Experience 06.md` e `09.md`), o estado analítico da interface pertence a uma **única fonte de verdade sincronizada na URL**:

```mermaid
flowchart LR
    CTRL["Controles de UI (Lente, Tab, Z, Escopo, Filtros, Commit)"] -->|"1. Grava estado validado"| URL["URL Hash (#v=1&...)"]
    HIST["Voltar / Avançar do Navegador (hashchange / popstate)"] -->|"1. Restaura URL"| URL
    URL -->|"2. Valida contra allowlist e aplica"| RENDER["Renderização Sincronizada (Canvas + Inspetor + Legenda + Tabelas)"]
```

Regras operacionais para o ATL:
* **Unidirecionalidade**: controles gravam na URL (usando `history.pushState` para saltos de navegação intencionais e `history.replaceState` para ajustes contínuos), e a rotina de aplicação a partir da URL dirige simultaneamente Canvas, Inspetor, Legenda e Tabelas.
* **Validação defensiva**: todo parâmetro lido da URL passa por allowlist estrita (pois qualquer usuário pode editar a URL manualmente). Valores inválidos ou inexistentes no commit atual recaem para o padrão seguro e exibem um aviso explicável em `#url-restore-notice`.
* **Completude do recorte na URL do ATL**: além dos 14 parâmetros já serializados em `serializeAtlasHashState` (`v`, `tab`, `lens`, `z`, `ctx`, `mod`, `cls`, `branch`, `sha`, `sel`, `size`, `attn`, `gen`, `stubs`, `inv`), incorporar `mode` (`snapshot` | `diff`), `base`, `target`, `ext` (`external-boundary`), `dep` (`z1-dep-filter`) e filtros ativos da Legenda Interativa para garantir que um link compartilhado ou `Saved View` reproduza **100% da cena analítica**.

### 6.2 Barra de Controles Compacta e *Scented Widgets*

* **Linha única compacta e agrupamento Gestalt**: Controles de filtragem e manipulação da projeção ocupam uma linha compacta imediatamente acima do canvas, agrupados por função com espaçamento menor dentro do mesmo grupo (`4px` a `6px`) e separação maior entre grupos distintos (`12px` a `16px` ou divisor vertical sutil). A ordenação segue o princípio *organizing for inflection* de Alan Cooper:
  * **Uso contínuo (sempre visível na linha compacta)**: `Z0..Z3`, `Breadcrumb de Escopo`, `Legenda Interativa` e `Zoom/Fit`.
  * **Uso frequente contextual (1 clique em popover ou chip com contagem)**: `Filtros de Inclusão` (`Stubs`, `External Boundary`, `Generated`, `Attention`, `Cycles/Violations`) e `Size Metric`.
  * **Uso ocasional ou administrativo (menus topbar)**: `Project actions`, `Tools`, `Export`, `Atlas`.
* **Scented Widgets (Willett, Heer & Agrawala, 2007; Pirolli *Information Scent*)**: Todo controle de filtro e seletor deve carregar pista visual quantitativa embutida (*information scent*) indicando quantos itens existem em cada opção antes do clique. O ATL já aplica esse padrão parcialmente em `#include-generated-label` (`Include assets/generated (N files · M LOC hidden)`). Estender o mesmo contrato para **todos** os controles de filtragem:
  * `Stubs (14)` com estado `aria-pressed` ou checkbox + contagem oculta quando desmarcado;
  * `External Boundary (9 pkgs)` indicando se há pacotes diretos resolvidos;
  * `Attention`: opções exibindo contagem viva (`Hotspots (4)`, `Risk Dormancy (2)`, `Structural Orphans (7)`, `Declared Frozen (1)`);
  * `Dependencies (Z1)`: `All (62)`, `Internal (41)`, `Cross-context (21)`, `Cycles only (2)`;
  * `Timeline` e `Investigate`: mini-histogramas ou contagens em chips de tipo (`Context 6`, `Module 48`, `Class 31`, `Fn 112`).

### 6.3 Legenda Interativa e Codificação Redundante

A legenda do ATL (`#universal-legend-bar`) evolui de faixa informativa passiva para um **controle interativo de filtragem direta** (inspirado em DAViewer e Palantir Vertex):

1. **Filtragem direta com preservação de escala**: cada item categórico da legenda é um `<button type="button" aria-pressed="true|false">` que oculta ou isola aquela categoria no canvas (e grava o filtro na URL) mantendo a escala global estável para evitar distorção comparativa. Passar o ponteiro ou focar um item da legenda destaca os nós correspondentes no grafo (`0ms`) sem alterar o filtro comprometido (`ADR-0028`).
2. **Codificação redundante obrigatória (WCAG 1.4.1)**: cada categoria combina **no mínimo três canais**:
   * **Forma / ícone distinto** (ex.: `✓` sólido para `Declared Pure`, `○` para `No known effect`, `●` para `Has known effects`, `?` tracejado para `Unknown dynamic`, `⚠` borda espessa para `Conflict`);
   * **Rótulo textual explícito + contagem viva** (ex.: `⚠ Purity conflict (3)`);
   * **Matiz daltonismo-seguro** validado sob simulação de deuteranopia, protanopia e tritanopia (`ColorBrewer Set2/Dark2` até 8 categorias, `tableau10`, ou sequenciais perceptualmente uniformes `viridis` / `cividis`).
3. **Regra de cor de texto**: cores categóricas de séries ou preenchimentos de nós pertencem às marcas gráficas (pontos, ícones, bordas, preenchimentos suaves). Todo texto de valor, rótulo ou legenda usa exclusivamente os tokens de tinta do tema (`--text-primary`, `--text-secondary`) com contraste verificado ≥ `4,5:1` nos temas claro e escuro.

### 6.4 Permanent Inspector Orientado a Objetos

Consolidando Palantir Foundry (*Object View* / *Vertex Selection Panel*), Alan Cooper (*Dedicated Property Inspector*) e Sophia Prater (*OOUX Object Map*):

* **Unidade de abstração distinta do cabeçalho**: quando nenhuma entidade está selecionada, `Project Home` foca exclusivamente em **contexto de entrada de maior profundidade** (documentação `README.md` / `CONTEXT-MAP.md` / `GLOSSARY.md` com proveniência `path @ sha`, denominadores acionáveis com link direto e pontos de partida sugeridos), abstendo-se de repetir o bloco de identidade (`Project`, `Commit`, `Branch`, `Languages`) já presente no cabeçalho e em `#content-view-header`.
* **Anatomia fixa por entidade selecionada** (ordem imutável em todas as abas):
  1. **Cabeçalho do Objeto**: glifo + tipo (`CON`/`MOD`/`CLS`/`FN`/`MTH`), nome completo, breadcrumb ancestral clicável, caminho `RepoRelPath:line` com `Copy path` e `Open in Editor` (URI validada) e ações contextuais ancoradas (`Compare`, `Find Path`, `Simulate Cut`, `Pin to Notebook`).
  2. **Pergunta e Veredito da Lente Ativa**: valor principal, fórmula, denominador analisado, versão da tabela de regras e limite declarado.
  3. **Tabela Neutra de Metadados**: uma métrica por linha com `tabular-nums`, unidade explícita, distinção rigorosa entre `0`, `N/A (Stub / Generated)`, `No denominator (0)` e `Insufficient mass`, e definição detalhada no hover.
  4. **Relacionamentos Navegáveis**: listas explícitas e clicáveis de `Dependents (↑)` e `Dependencies (↓)` (onde `A → B` significa sempre "`A` depende de `B`") com highlight sincronizado no canvas no hover e navegação em 1 clique preservando trilha de retorno.
  5. **Seções Analíticas Especializadas**: `ADR / SPEC ref_evidences[]`, `Effects`, `Configuration`, `Persistence`, `Errors`, `Concurrency` e `Ownership`. Seções com contagem zero colapsam para uma única linha informativa exibindo o denominador analisado e explicando a ausência sem jamais declarar pureza comprovada ou ausência de *race condition*.


## 7. Status em Background, Transições e Performance Percebida

### 7.1 Os Quatro Limiares Cognitivos de Latência

A percepção humana de latência opera por degraus cognitivos discretos (Card, Robertson & Mackinlay, 1991; Jakob Nielsen; Tamara Munzner, Tabela 6.1). Cada faixa exige um mecanismo de feedback distinto no ATL:

| Faixa de Latência | Regime Cognitivo | Experiência Esperada | Padrão Obrigatório no ATL |
| :--- | :--- | :--- | :--- |
| **≤ 0,1 s (`100 ms`)** | Processamento perceptual (manipulação direta) | Ação parece resposta física direta do objeto, sem atraso perceptível (referência Linear: *"velocidade é uma funcionalidade"*). | Highlight de vizinhos em hover (`0ms`), seleção local, alternância de abas em memória, busca incremental em `Cmd+K`, pan e zoom do canvas. |
| **0,1 s a 1 s** | Continuidade do fluxo de pensamento | O usuário nota leve latência enquanto mantém o raciocínio intacto; indicadores invasivos distraem mais do que ajudam. | Troca de lente com recoloração em memória, aplicação de filtros locais, transição de layout ELK em grafos pequenos/médios no Worker (com opacidade `0.55` se ultrapassar ~150 ms). |
| **1 s a 10 s** | Limite de atenção sustentada | O usuário entra em estado de espera consciente; exige indicador contínuo de progresso e estágio nomeado. | Re-layout de grafo grande em Worker, exportação PNG 2x, ingestão rápida de HEAD (`Fast-Path HEAD Ingestion`): exibir barra `<progress>` determinada ou estágio nomeado com tempo decorrido (`elapsed_s`) e preservação da tela anterior quando aplicável. |
| **> 10 s** | Mudança de foco / trabalho paralelo | O usuário alterna atenção para outra tarefa. Travar a tela produz abandono ou recarregamentos em loop. | **Execução em background obrigatória** (`Live Priority Backfill Worker`, `ADR-0027`): liberar o Cockpit no commit alvo (`payload_generation = 1`), exibir `#backfill-status-strip` não bloqueante (`CLS = 0`) com **estágio nomeado**, contador monotônico `ready / known`, `current_item`, taxa observada (`rate_commits_per_sec`), **ETA honesto** (`None` / `"ETA: measuring..."` até ≥ 2 commits medidos) e botão de **cancelamento cooperativo** (`POST /api/projects/<slug>/cancel`). |

### 7.2 Transições de Refetch sem Flicker e sem Layout Shift

O padrão de carregamento do KBB (`04 Frontend & User Experience 06.md`, Brasil GEO; TanStack Query `keepPreviousData` / *stale-while-revalidate*) separa rigorosamente dois estados:

1. **Primeira carga sem dados anteriores (Cold Start antes da `Gen 1`)**: exibe card estruturado de estágios nomeados (ou *skeleton* com altura reservada idêntica ao layout final), zero tela em branco e cancelamento ativo. Nunca manter o projeto anterior visível atrás de um overlay como se fosse o projeto recém-aberto (`ADR-0027`).
2. **Atualização / *Refetch* (troca de lente, `scope`, `rules`, commit ou backfill incremental)**:
   * **Preservar o quadro anterior visível** com opacidade reduzida (`opacity: 0.55`, validada nos temas claro e escuro) até o novo quadro completar.
   * Aplicar `aria-busy="true"` no contêiner atualizado (`#graph-frame` / `#stage`) e anunciar o estado em região viva (`role="status"`, `aria-live="polite"`, ex.: *"Atualizando grafo para Z1 Modules · Hotspots..."*).
   * **Proibir pulsação contínua** (nenhum indicador animado pisca por mais de 3 ciclos; respeitar `@media (prefers-reduced-motion: reduce)`).
   * Ao concluir o layout no Worker, realizar troca atômica de cena preservando âncora de câmera quando o recorte espacial for equivalente.

### 7.3 Core Web Vitals e Orçamento de Frame (CrUX p75)

| Métrica CWV | Meta Oficial (Bom) | Alerta Interno ATL | Mecanismo Técnico e Diagnóstico no ATL |
| :--- | :--- | :--- | :--- |
| **INP** (*Interaction to Next Paint*) | ≤ 200 ms | > 160 ms | Mede atraso de entrada + processamento + apresentação do próximo quadro. Evitar *Long Tasks* (> 50 ms): mover ELK/força para Web Worker, fatiar construções longas de DOM com `scheduler.yield()`, aplicar *debounce* de `100` a `150 ms` em buscas textuais, agrupar leituras antes de escritas de layout (zero *forced synchronous layout*) e auditar com a **Long Animation Frames API (LoAF)**. |
| **CLS** (*Cumulative Layout Shift*) | ≤ 0,1 | 0,0 (meta estrita no Cockpit) | Calcula-se pela equação $\text{CLS} = \text{impact fraction} \times \text{distance fraction}$ (o índice de deslocamento acumulado equivale à fração de impacto multiplicada pela fração de distância), medindo que proporção da tela se deslocou vezes a distância percorrida por esse deslocamento. Garantir altura reservada para `#backfill-status-strip` e banners, renderizar popovers em `popover` top-layer ou overlay absoluto com `max-height`, e animar apenas propriedades compostas na GPU (`transform` e `opacity`). |
| **LCP** (*Largest Contentful Paint*) | ≤ 2,5 s | ≤ 1,5 s em cache local | Garantido no modo live pela **Fast-Path HEAD Ingestion** (`ADR-0027`), entrega de assets locais sem CDN e renderização imediata da cena Z0 assim que a `Gen 1` é publicada. |


## 8. Responsividade e Acessibilidade (WCAG 2.2 AA e WAI-ARIA 1.2)

Acessibilidade no ATL cumpre um requisito normativo (WCAG 2.2 Nível AA) e simultaneamente melhora a eficiência de engenheiros que operam com teclado, telas divididas, alto zoom ou baixa iluminação.

### 8.1 Contraste de Texto, Componentes Gráficos e Foco (SC 1.4.3, SC 1.4.11, SC 2.4.7)

* **SC 1.4.3 (Contrast Minimum, AA)**: razão mínima de **4,5:1** para texto normal (rótulos, metadados, tabela do Inspector, legenda, tooltips) e **3:1** para texto grande (≥ 24 px regular ou ≥ 18,67 px negrito). A razão de contraste deriva da luminância relativa pela fórmula $\frac{L_1 + 0{,}05}{L_2 + 0{,}05}$ (luminância relativa mais clara éle um somada a zero vírgula zero cinco, dividida pela luminância mais escura éle dois somada a zero vírgula zero cinco), quantificando o quanto duas cores se distinguem em brilho sob baixa visão ou reflexo de tela.
* **SC 1.4.11 (Non-text Contrast, AA)**: razão mínima de **3:1** contra cores adjacentes para bordas de botões e seletores, ícones informativos, arestas essenciais, glifos de nós e anéis de foco.
* **Foco visível de alta robustez (SC 2.4.7 + Técnica C40 + SC 2.4.11)**: aplicar indicador de foco com contraste ≥ `3:1` (idealmente contorno duplo claro/escuro via `outline` + `box-shadow` para funcionar sobre qualquer preenchimento de nó ou cartão), preservar suporte a `@media (forced-colors: active)` e `@media (prefers-contrast: more)`, e usar `scroll-padding` (Técnica `C43`) para que cabeçalhos fixos nunca encubram o elemento focado (**SC 2.4.11 Focus Not Obscured [Minimum, AA]**).

### 8.2 Conteúdo em Hover ou Foco (WCAG 2.2 SC 1.4.13)

Todo card flutuante, popover ou menu acionado por hover ou foco (`#atlas-hover-card`, `#lens-guide-popover`, `#config-preview-popover`, menus topbar, `#timeline-node-tooltip`, `#commit-hash-popover`) deve satisfazer integralmente os três critérios do **SC 1.4.13** (codificados no `ADR-0028`):

1. **Dismissible (Dispensável)**: `Escape` fecha a superfície efêmera imediatamente sem deslocar o ponteiro ou o foco e sem apagar a entidade selecionada (prevenindo a Falha WCAG `F114`).
2. **Hoverable (Atravessável pelo ponteiro)**: o ponteiro atravessa o espaço entre gatilho e popover por um **Safe Pointer Bridge** com janela de graça de `200ms` (`150ms` a `300ms`) sem fechar o conteúdo (prevenindo a Falha WCAG `F95`).
3. **Persistent (Persistente)**: permanece visível enquanto o ponteiro ou foco estiver no gatilho, na ponte ou na superfície; temporizadores de fechamento automático são proibidos.
4. **Calibração de *Hover Intent Delay***: `0ms` para destaque de adjacência no canvas; `150ms` para quick cards; `300ms` para menus topbar e preview de configuração; `400ms` para *Reversible Lens Preview*.

### 8.3 Alvos de Ponteiro, Arraste e Cancelamento (SC 2.5.8, SC 2.5.5, SC 2.5.7, SC 2.5.2)

* **SC 2.5.8 (Target Size Minimum, AA)**: todo alvo interativo possui no mínimo **`24×24 CSS px`** (ou espaçamento livre equivalente que impeça interseção de círculos de `24 px`). Em pontos pequenos de gráficos (ex.: nós de `8 px` na timeline ou dispersão), aplicar área transparente de acerto de `24×24 px`.
* **Conforto motor em painéis e toque (SC 2.5.5 AAA / diretrizes móveis)**: botões primários de painel, controles de transporte e alvos em telas sensíveis ao toque visam **`44×44 CSS px`** (ou `min-height: 36px..44px` com espaçamento horizontal limpo em barras desktop compactas).
* **SC 2.5.7 (Dragging Movements, AA)**: toda interação por arraste oferece equivalente por clique único ou teclado: `pan` no canvas possui controles de direção/zoom/fit; `#inspector-resizer` responde a `ArrowLeft` / `ArrowRight` (`atlas.js:L5123`); timeline possui botões `⏮`, `←`, `→`, `⏭`, `−`, `+`, `1:1`.
* **SC 2.5.2 (Pointer Cancellation, A)**: ações destrutivas ou de navegação disparam no evento de soltura (`click` / `pointerup`), permitindo abortar movendo o ponteiro para fora antes de soltar.

### 8.4 Operação Completa por Teclado e Paleta de Comandos (SC 2.1.1, SC 2.1.2, SC 2.1.4)

* **Paleta `Cmd+K` / `Ctrl+K` (Linear / Palantir Vertex / WAI-ARIA APG)**:
  * Estruturar o diálogo `#search-dialog` com `role="combobox"` no campo de busca, `aria-controls="search-results"`, `role="listbox"` na lista, `role="option"` em cada item e `aria-activedescendant` mantendo o foco de digitação no input enquanto as setas `ArrowUp`/`ArrowDown`/`Home`/`End` percorrem resultados e `role="status"` anuncia a contagem filtrada.
  * Exibir o rótulo adaptativo ao sistema operacional (`Cmd+K` em macOS, `Ctrl+K` em Linux/Windows), mantendo o atalho funcional em ambos (`e.ctrlKey || e.metaKey`).
* **Roving Tabindex (WAI-ARIA APG)**: em `role="tablist"`, `role="menubar"`, `role="toolbar"` e grupos segmentados, apenas o item ativo recebe `tabindex="0"` e os demais `tabindex="-1"`, permitindo navegar internamente por setas com uma única parada de `Tab`.
* **Atalhos mnemônicos e conformidade SC 2.1.4 (Character Key Shortcuts, A)**: todo atalho de tecla única sem modificador (como `/`, `?`, `L`, `S`, `0..6`) deve ser ignorado em campos editáveis **e** possuir mecanismo explícito de desativação ou exigência de modificador (`Alt`/`Ctrl`) nas preferências do `#help-dialog`, além de zero colisões entre atalhos (ver achado real `AP-22` em `atlas.js:L4143-L4155`).
* **Zero Armadilha de Foco (SC 2.1.2)**: todo `<dialog>` modal e popover deve restaurar o foco ao elemento acionador ao fechar com `Escape`.

### 8.5 Reflow (SC 1.4.10) e Alternativa Textual/Tabular para Grafos (SC 1.1.1, SC 4.1.2)

* **SC 1.4.10 (Reflow, AA)**: toda a interface (cabeçalho, barra de controles, filtros, busca, Inspector, tabelas e modais) deve reorganizar-se sem perda de conteúdo e **sem rolagem horizontal da página** até **`320 CSS px`** (equivalente a `1280 px` com zoom de 400%). A exceção bidimensional da norma aplica-se exclusivamente à área interna do canvas do grafo e matrizes 2D, enquanto controles e painéis usam **CSS Container Queries** (`container-type: inline-size`) e quebras responsivas em `960px`, `640px` e `390px/320px`.
* **Alternativa textual e tabular para grafos**: como `<canvas>` (Cytoscape) e WebGL (Sigma) expõem pixels opacos a leitores de tela, todo grafo do ATL deve combinar:
  1. **Landmarks semânticos claros** (`<header>`, `<nav>`, `<main>`, `<aside>` rotulados e regiões `role="status"` / `aria-live="polite"`).
  2. **Resumo textual estruturado** no topo/legenda (quantidade de nós, arestas, ciclos, violações, nível Z e escopo).
  3. **Tabela gêmea acessível** (`<details class="a11y-table-fallback">` com `<table>`, `<caption class="visually-hidden">`, `<th scope="col">`, `aria-sort` e exportação CSV segura) imediatamente associada a **cada** superfície visual, incluindo **Blueprint Graph (`#graph-a11y-table`)**, **Treemap (`#treemap-a11y-table`)**, **DSM (`#dsm-a11y-table`)**, **Evolution** e **Hotspots**.


## 9. Catálogo de Referência de Antipadrões de UX a Evitar no ATL

Este catálogo consolida os **22 antipadrões críticos** derivados do KBB Capítulo `04` e da auditoria direta do código atual do ATL, organizados em 5 categorias. Cada entrada explica o **mecanismo causal e o loop recursivo** que perpetua o defeito, a evidência nas fontes, o diagnóstico no ATL e a correção verificável.

### Categoria A: Antipadrões de OOUX e Arquitetura da Informação

#### `AP-01`: Redundância de Vistas Idênticas
* **Mecanismo causal e loop recursivo**: Repetir os mesmos atributos no mesmo nível de abstração e na mesma codificação em dois painéis simultâneos (como cabeçalho + `Project Home`) desperdiça área vertical e horizontal útil. Com menos espaço livre, o conteúdo de maior profundidade (documentação, evidências, sugestões de exploração) desce abaixo da dobra, levando usuários a ignorar o Inspector e induzindo a equipe a duplicar ainda mais resumos em outras áreas.
* **Evidência no KBB**: Tamara Munzner (*Visualization Analysis and Design*, análise de *overview+detail*: duas vistas no mesmo nível de zoom e mesma codificação repetem informação sem ganho analítico); Edward Tufte (*data-ink ratio*).
* **Diagnóstico atual no ATL**: **Presente**. `renderProjectHomeInspector` (`atlas.js:L14694-L14712`) renderiza o Cartão 1 `Snapshot Identity` listando `Project`, `Commit`, `Branch` e `Languages`, repetindo literalmente os mesmos campos já exibidos em `#identity-strip`, `#config-collapsed-summary` e `#content-view-header`.
* **Correção prescrita**: Remover a repetição crua de identidade no `Project Home` (preservando no cabeçalho único do Cockpit) e iniciar o `Project Home` diretamente em um nível de abstração distinto: denominadores acionáveis com link, documentação versionada (`README.md`, `CONTEXT-MAP.md`, `GLOSSARY.md` com `path @ sha`), ADRs recentes e próximos cliques guiados.

#### `AP-02`: Masked Objects (Objetos Mascarados)
* **Mecanismo causal e loop recursivo**: Violar a *Law of Objects* (Prater) despejando tipos distintos (`Context`, `Module`, `Class`, `Function`, `Stub`, `External Package`, `ADR`) em componentes ou nós visualmente idênticos impede a discriminação pré-atentiva (< 10 ms). O usuário passa a ler cada rótulo serialmente (> 40 ms/item), confunde pacotes externos com módulos internos e comete erros de escopo.
* **Evidência no KBB**: Sophia Prater (*OOUX Launch Guide*, *4 UX Mistakes*); NERVIS / Palantir Foundry (glifos e ícones distintos por tipo de entidade).
* **Diagnóstico atual no ATL**: **Parcialmente mitigado** (badges `CON`/`MOD`/`CLS`/`FN`/`MTH` existem no Inspector e em alguns nós; na busca `#search-results`, em listas de tabelas e em nós no canvas Z1/Z2, tipos distintos ainda compartilham contêineres visuais próximos quando a cor é ocupada pela lente).
* **Correção prescrita**: Fixar um par imutável `Forma/Ícone + Sigla` por tipo de objeto em todas as superfícies (Canvas, Busca `Cmd+K`, Forest Tree, Tabelas e Inspector), reservando a cor de preenchimento exclusivamente para a Lente ativa.

#### `AP-03`: Isolated Objects (Objetos Isolados)
* **Mecanismo causal e loop recursivo**: Violar a *Law of Relationships* (Prater) exibindo referências a entidades relacionadas (módulos importados, classes consumidoras, ADRs citadas, commits que tocaram o arquivo) como texto estático cria becos sem saída informacionais. O analista precisa abrir a busca manual repetidamente, perde a trilha espacial do grafo e abandona investigações de causa raiz.
* **Evidência no KBB**: Sophia Prater (*Law of Relationships* / *Nested-Object Matrix*); Palantir Foundry *Object View* e *Vertex Search Around*.
* **Diagnóstico atual no ATL**: **Bom avanço** (`ADR-0012`, `ADR-0013`, `ADR-0023` tornaram relações, `ImportEvidence` e `ref_evidences` clicáveis), com atenção contínua necessária em sub-abas novas de `Investigate` (como `config`, `persistence`, `events`, `concurrency`, `ownership`, `delivery`) para que toda referência a módulo/símbolo/commit seja clicável e sincronize com o canvas.
* **Correção prescrita**: Toda célula ou linha que cita um objeto do *Object Map* (`Context`, `Module`, `Symbol`, `Commit`, `ADR/SPEC`) deve renderizar ação navegável com destaque no hover e foco no clique.

#### `AP-04`: Broken Objects (Objetos Quebrados)
* **Mecanismo causal e loop recursivo**: Violar a *Law of CTAs* (Prater) espalhando as ações de um objeto por abas arbitrárias ou barras globais desconectadas quebra a manipulação direta. Quando ações como `Compare`, `Find Path`, `Simulate Cut` ou `Pin to Notebook` ficam isoladas apenas dentro da aba `Investigate`, o usuário precisa decorar nomes de entidades para redigitá-los em outro painel.
* **Evidência no KBB**: Sophia Prater (*Law of CTAs* / *CTA Matrix*); Ben Shneiderman (*Direct Manipulation*, 1983); NERVIS *node actions panel*.
* **Diagnóstico atual no ATL**: **Parcialmente presente**. O Inspector já oferece `#btn-inspector-compare` e `Open in Editor`, enquanto várias ações analíticas (`Find Path`, `Simulate Cut`, `Pin to Notebook`) permanecem primariamente acessíveis dentro das 17 sub-abas de `Investigate`.
* **Correção prescrita**: Manter as CTAs centrais do objeto acessíveis diretamente no menu de ações do Permanent Inspector (e no menu contextual do nó), pré-preenchendo a entidade ativa ao abrir o fluxo correspondente.

#### `AP-05`: Shapeshifters (Objetos Metamorfos Não Intencionais)
* **Mecanismo causal e loop recursivo**: Violar a *Law of Attributes* (Prater) desenhando telas antes de consolidar o *Object Map* faz o mesmo módulo exibir métricas, ordem de campos, rótulos de direção ou regras de ausência diferentes entre `Blueprint`, `Treemap`, `DSM`, `Analytics` e `Investigate`. Esse desvio obriga engenharia a manter variantes paralelas do mesmo componente e drena o orçamento cognitivo do analista.
* **Evidência no KBB**: Sophia Prater (*OOUX Launch Guide*, *Shapeshifter Audit* e *Shapeshifting Budget*).
* **Diagnóstico atual no ATL**: **Monitorar continuamente**. As Waves 25 a 30 corrigiram divergências severas (`Upstream/Downstream` unificados em `Dependents (↑)` / `Dependencies (↓)`, regra `Complete` unificada em `coverage.py`), mas o crescimento para 17 sub-panes em `Investigate` cria risco constante de regressão de formato.
* **Correção prescrita**: Centralizar renderizadores de cabeçalho de entidade, badges de tipo, métricas com denominador e estados de ausência em funções compartilhadas únicas em `atlas.js` e executar um *Shapeshifter Audit* em toda revisão de Wave.

#### `AP-06`: Navegação Orientada a Verbos/Telas e Exposição do Modelo de Implementação
* **Mecanismo causal e loop recursivo**: Estruturar menus e rótulos a partir de conceitos internos do código-fonte ou do pipeline (códigos internos como `B1`, `N10`, termos crus de parser AST ou rótulos genéricos de verbo) força o usuário a traduzir continuamente o modelo mental do domínio para a taxonomia interna do desenvolvedor.
* **Evidência no KBB**: Sophia Prater (*nouns before verbs*); Alan Cooper (*About Face*: *Mental Model* vs *Implementation Model*).
* **Diagnóstico atual no ATL**: **Vigilância ativa** (`ADR-0028` proibiu códigos internos `B1`/`B4`/`N10`/`N11` na UI; nomes de abas e menus foram reagrupados por dono em `ADR-0022`).
* **Correção prescrita**: Validar todo rótulo visível contra `docs/GLOSSARY.md`, garantindo correspondência direta com os objetos e perguntas do analista.


### Categoria B: Antipadrões de Hierarquia, Densidade e Chrome

#### `AP-07`: Prosa Explicativa Permanente Acima da Dobra
* **Mecanismo causal e loop recursivo**: Manter parágrafos conceituais permanentes acima do canvas (como explicações da lente `Architecture`, parágrafos didáticos sobre o que faz o sistema ou avisos permanentes extensos) empurra o herói visual para baixo da dobra e aumenta a contagem de palavras antes da tarefa. Quanto mais o canvas é comprimido, mais difícil fica entendê-lo de relance, incentivando o acréscimo de mais textos explicativos em um ciclo autossustentado de degradação espacial.
* **Evidência no KBB**: Edward Tufte (*"Show the data visually"*); Cole Nussbaumer Knaflic (*Storytelling with Data*, janela de 3 a 8 s e redução de carga cognitiva extrínseca); Brasil GEO (orçamento de primeira dobra e contrato de decisão).
* **Diagnóstico atual no ATL**: **Risco ativo**. Embora a explicação das lentes tenha migrado para `#lens-guide-popover` (`ADR-0028`), o Cockpit ainda empilha `#content-view-header`, `#backfill-status-strip`, `.axis-bar`, `#staged-progress-banner`, `#provisional-metrics-badge`, `#url-restore-notice`, `#lens-notice-banner`, `#universal-legend-bar` e `.subbar` acima de `#cy-container`, além de `#canvas-hint` sobreposto ao canvas.
* **Correção prescrita**: Manter explicações conceituais sob demanda (`#lens-guide-popover`, `#glossary-dialog`, `#help-dialog`, `#atlas-hover-card`) e restringir notificações acima do canvas a no máximo **uma faixa contextual compacta de 1 linha** quando houver alerta ativo (como `Provisional` ou `No comparison base`).

#### `AP-08`: Mistura de Famílias de Tela e Sobrecarga de Controles Sem Agrupamento
* **Mecanismo causal e loop recursivo**: Fundir elementos de Relatório de Leitura, Painel de Monitoramento e Painel de Exploração na mesma faixa, empilhando barra de status, seletores, legenda textual e 8 a 12 controles distintos sem agrupamento visual nem hierarquia de frequência, transforma o espaço de exploração em um formulário congestionado. A sobrecarga eleva o tempo de decisão (Lei de Hick) e induz cliques errados em controles adjacentes.
* **Evidência no KBB**: Brasil GEO (*Três famílias de tela*, separação por tela conforme o ritmo de decisão); Alan Cooper (*Organizing for inflection* e agrupamento por proximidade: `4px` intra-grupo, `8px` a `16px` entre grupos); Princípios Gestalt de proximidade e região comum.
* **Diagnóstico atual no ATL**: **Presente**. Em `atlas_template.html:L447-L530`, `#panel-graph .subbar` reúne simultaneamente **12+ controles distintos** (`Z0..Z3`, `Show Stubs`, `External Boundary`, 3 dropdowns de escopo, `scope-status-pill`, `cycle-status-pill`, `rules-status-pill`, `z1-dep-filter`, `Collapse Contexts`, `Expand All`, `Size`, `Attention` e 4 botões de Zoom/Fit) em uma única faixa que quebra linha em `1280px`. Além disso, `#config-strip` inicia expandido (`aria-expanded="true"`), elevando ainda mais o cromo inicial.
* **Correção prescrita**:
  1. Iniciar `#config-strip` colapsado (exibindo `#config-collapsed-summary` em 1 linha com `#config-preview-popover` no hover) ou em modo compacto automático quando a altura da viewport for ≤ 900 px.
  2. Agrupar `.subbar` em **3 blocos visualmente separados** com divisores e controles secundários consolidados em um popover `Filters (N active)` com *scented counts*: Bloco 1 **Escala e Escopo** (`Z0..Z3` + breadcrumb), Bloco 2 **Filtros e Codificação** (`Size` + popover `Filters (N)` reunindo Stubs/External/Attention/Z1-deps), Bloco 3 **Câmera** (`Zoom/Fit`).

#### `AP-09`: *Excise* de Interface e Janelas Flutuantes Concorrentes
* **Mecanismo causal e loop recursivo**: Obrigar o usuário a abrir, arrastar, fechar e reabrir gavetas ou modais para consultar propriedades de cada nó selecionado cria trabalho mecânico puro (*excise*) que fragmenta a atenção e encobre o próprio objeto inspecionado.
* **Evidência no KBB**: Alan Cooper (*About Face*: definição de *excise* em postura soberana e solução por painel de propriedades dedicado).
* **Diagnóstico atual no ATL**: **Bem resolvido estruturalmente** pelo Permanent Inspector (`ADR-0022`) e pelo posicionamento inteligente de `#atlas-hover-card` (`ADR-0028`, que nunca cobre a entidade ativa nem o Inspector). Manter vigilância para nunca reintroduzir modais para leitura rápida de entidade ou aresta.
* **Correção prescrita**: Preservar o Permanent Inspector como destino único de detalhes comprometidos e restringir `<dialog>` estritamente a tarefas transversais (`Quick Search`, `Project Repertoire`, `Glossary`, `Help`, `Static Mode`).

#### `AP-10`: *Wizards* / *Staged Disclosure* Forçados e Divulgação Profunda (> 2 Níveis)
* **Mecanismo causal e loop recursivo**: Exigir sequências lineares rígidas (*Passo 1 -> Passo 2 -> Passo 3*) ou enterrar filtros em mais de dois níveis de menus obriga engenheiros recorrentes a repetir cliques mecânicos e mascara escolhas padrão sensatas.
* **Evidência no KBB**: Alan Cooper (*About Face*, crítica a *wizards* como interrogatórios); Nielsen Norman Group (limite máximo de dois níveis em *progressive disclosure*).
* **Diagnóstico atual no ATL**: **Baixo risco atual** (sem wizards rígidos), exigindo atenção para que a consolidação de filtros ou criação de `Deterministic Query` nunca ultrapasse 2 níveis de profundidade.
* **Correção prescrita**: Fornecer *smart defaults* editáveis diretamente no painel com teto rígido de 2 níveis de divulgação.

#### `AP-11`: *Chartjunk*, Decoração Sem Comparação e Baixo *Data-Ink Ratio*
* **Mecanismo causal e loop recursivo**: Bordas decorativas pesadas, sombras excessivas, grades densas, efeitos 3D ou cartões de KPI isolados sem referência comparativa (*"Compared to what?"*, Tufte) inflam ruído visual e impedem a avaliação rápida de variação.
* **Evidência no KBB**: Edward Tufte (*The Visual Display of Quantitative Information*); Cole Nussbaumer Knaflic (*Storytelling with Data*); Brasil GEO (máximo 1 número herói por tela, cores neutras por padrão e acento apenas em desvios relevantes).
* **Diagnóstico atual no ATL**: **Parcialmente presente** em cartões de métricas com múltiplos pills coloridos concorrentes (`pill-blue`, `pill-purple`, `pill-teal`, `pill-amber`, `pill-rose`) competindo por atenção simultânea na mesma faixa.
* **Correção prescrita**: Aplicar estilo neutro (`pill-slate` / texto tabular) para metadados informativos de rotina e reservar pills saturados exclusivamente para exceções acionáveis (ciclos, violações, conflitos, estado provisional, erro).


### Categoria C: Antipadrões de Grafos, Percepção Visual e Integridade Analítica

#### `AP-12`: Filtros Silenciosos e Codificação Exclusivamente por Cor
* **Mecanismo causal e loop recursivo**: Ocultar `stubs`, `external`, `generated` ou categorias de lente sem atualizar contagens visíveis nos controles faz o analista confundir **item filtrado pela interface** com **ausência real no código-fonte**. Paralelamente, diferenciar categorias apenas por matiz exclui usuários com daltonismo (~8% dos homens, ~0,5% das mulheres) e viola a WCAG 1.4.1. A combinação dos dois defeitos corrói a confiança na coleta determinística do ATL.
* **Evidência no KBB**: Willett, Heer & Agrawala (*Scented Widgets*, 2007); W3C WCAG 2.2 **SC 1.4.1 Use of Color (Nível A)**; Tamara Munzner e Alexandre Caramaschi (*Guia de interface: nós que se distinguem pela forma e filtros que dizem o estado*).
* **Diagnóstico atual no ATL**: **Presente**.
  * `#chk-show-stubs`, `#chk-show-external-boundary`, `#attention-filter-select` e `#z1-dep-filter` ainda carecem de contagens vivas embutidas (enquanto `#include-generated-label` já mostra `(N files · M LOC hidden)`).
  * `renderUniversalLegend` (`atlas.js:L5997-L6019`) gera quadrados de cor `<span class="legend-swatch">` passivos, sem ícone/forma consistente em todos os itens e sem comportamento de filtro interativo `aria-pressed`.
* **Correção prescrita**: Transformar todos os filtros em *Scented Widgets* com contagem exata de visíveis/ocultos e atualizar `#universal-legend-bar` para botões interativos (`aria-pressed`) com **ícone/forma + traço + rótulo + contagem**, validando toda paleta sob simulação de deuteranopia/protanopia.

#### `AP-13`: Layout Síncrono na Thread Principal Bloqueando o INP
* **Mecanismo causal e loop recursivo**: Executar algoritmos de layout de grafo (como `ForceAtlas2`, `COSE` ou `ELK layered` com roteamento ortogonal) na *main thread* bloqueia o loop de eventos do navegador por centenas de milissegundos ou segundos. O INP dispara acima de `200 ms` (e frequentemente ultrapassa `500 ms`), o ponteiro deixa de responder, o usuário clica novamente em frustração e dispara novas filas de cálculo síncrono que travam ainda mais o frame.
* **Evidência no KBB**: web.dev (`INP`, `Optimize long tasks`, `LoAF`); Alexandre Caramaschi (`FA2Layout` em Web Worker com Barnes-Hut); `Cytoscape.js vs Sigma.js 2026`.
* **Diagnóstico atual no ATL**: **Presente (P0 técnico para repositórios grandes)**. Auditoria de `atlas.js` confirmou **`Worker: 0`**; `renderBlueprintGraph` (`atlas.js:L8199-L8225`) executa `elk.bundled.js` diretamente na *main thread* com `BRANDES_KOEPF` e `ORTHOGONAL`.
* **Correção prescrita**: Executar `ELK` (e qualquer futuro layout de força `ForceAtlas2` com Barnes-Hut `O(N log N)` acima de 2.000 nós) em **Web Worker dedicado** (carregável via `Blob` inline para preservar compatibilidade 100% offline de `atlas.html`), manter cancelamento imediato por `graphRenderGen` ao trocar de vista e monitorar regressões com `Long Animation Frames API (LoAF)`.

#### `AP-14`: *Hairball* em Grafos Grandes e Perda de Orientação Espacial no Zoom
* **Mecanismo causal e loop recursivo**: Renderizar todos os nós e arestas de um repositório extenso simultaneamente sem filtragem por interesse (DOI) ou sem *semantic zooming* gera oclusão total (*hairball*). Quando o usuário amplia com zoom puramente geométrico sem minimapa nem indicadores periféricos, perde a noção de onde está na arquitetura global e reinicia o zoom repetidamente.
* **Evidência no KBB**: Tamara Munzner (exemplo de 26.028 nós virando *hairball*); van Ham & Perer (2009, *"Search, Show Context, Expand on Demand"*); Heer & Shneiderman (2012, *DOI*, *semantic zoom* e rejeição de distorção *fisheye*).
* **Diagnóstico atual no ATL**: **Parcialmente mitigado** (ATL possui Z0 a Z3 e `#graph-minimap`, mantendo zoom geométrico uniforme dentro de cada nível Z sem *semantic zooming* contínuo de rótulos/arestas nem gatilho automático de entrada por busca/vizinhança quando Z1/Z2/Z3 excede centenas de nós).
* **Correção prescrita**: Introduzir limiar explícito de densidade (ex.: > 200 nós no nível selecionado ativa sugestão/modo *Search + 1-2 hops neighborhood* com DOI), aplicar *semantic zooming* de rótulos por tamanho renderizado na câmera e ativar `hideEdgesOnMove` em grafos densos.

#### `AP-15`: Mistura de Canais Perceptuais Integrais e Escalas Arco-Íris
* **Mecanismo causal e loop recursivo**: Mapear duas variáveis independentes em canais integrais (largura × altura de um nó, ou vermelho × verde no mesmo objeto) gera interferência perceptual irreversível: o cérebro lê uma área combinada ou um terceiro matiz. Escalas contínuas arco-íris (*rainbow/jet*) criam fronteiras falsas de luminância que distorcem gradientes quantitativos (como churn ou complexidade).
* **Evidência no KBB**: Colin Ware (*Information Visualization*, Garner 1974); Tamara Munzner (*Visualization Analysis and Design*, Cap. 5 e 10).
* **Diagnóstico atual no ATL**: **Bem protegido no design atual** (`Dual-Channel Node Sizing` usa canais separáveis: cor = lente, tamanho proporcional uniforme = métrica; paletas sem arco-íris), exigindo regra explícita para impedir regressões em futuras lentes.
* **Correção prescrita**: Proibir codificação independente de largura e altura em nós ou cartões, proibir mapas *rainbow/jet* para métricas contínuas (usar escalas monotônicas em luminância como `viridis`/`cividis` ou rampa sequencial única) e limitar tons de cinza categóricos a no máximo 2 a 4 níveis.

#### `AP-16`: Confusão Entre Ausência de Dado e Zero, Escalas Truncadas e Vereditos Teatrais
* **Mecanismo causal e loop recursivo**: Exibir `0%` quando não há artefato de cobertura, classificar arquivos `stub` ou `max_cc == 0` como `Critical`, ou renderizar `Cohesion 100%` em um contexto com apenas 1 módulo cria falsos positivos e falsos negativos estruturais. Assim que o engenheiro descobre um único veredito falso, estende a desconfiança a todas as demais métricas do Cockpit.
* **Evidência no KBB**: Edward Tufte (integridade visual e base zero em barras); Brasil GEO (*"Sem informação para [período]"* distinto de `0`); ATL `ADR-0023`, `ADR-0025`, `ADR-0026`.
* **Diagnóstico atual no ATL**: **Excelente aderência já codificada** (`Insufficient Mass Guard`, `No denominator (0)`, `No Vulnerability Assessment`, `No Known Effect Collected`, `N/A (Stub / Generated)`, proibição de `"0.0 MB"` terminal).
* **Correção prescrita**: Manter testes automatizados de contrato backend/UI exigindo distinção explícita entre ausência (`null`), zero real (`0`) e massa insuficiente em toda nova métrica e exportação CSV/JSON.


### Categoria D: Antipadrões de Estado, Refetch e Performance Percebida

#### `AP-17`: Esqueletos Piscantes ou Saltos de Layout (CLS) no *Refetch*
* **Mecanismo causal e loop recursivo**: Ao trocar de lente, `scope`, `rules` ou commit, remover imediatamente os elementos do grafo atual e exibir um *skeleton* cinza piscante destrói a referência espacial que o usuário mantinha na memória de trabalho visual. Se a altura do banner de carregamento ou do painel mudar, o salto de layout (*CLS*) desloca os alvos abaixo do ponteiro e provoca cliques acidentais no controle errado.
* **Evidência no KBB**: Brasil GEO (`04 Frontend & User Experience 06.md`: *skeleton* apenas na primeira carga; no *refetch*, manter desenho anterior em opacidade `0,55` + `aria-busy="true"` + `role="status"`, zero pulsação > 3 ciclos); Google Core Web Vitals (**CLS ≤ 0,1**); TanStack Query (`keepPreviousData`).
* **Diagnóstico atual no ATL**: **Presente**. Em `atlas.js:L8164-L8167`, `renderBlueprintGraph` executa `cy.elements().remove(); cy.add(elements);` imediatamente antes do layout finalizar, apagando a cena anterior, e uma busca no código retornou **`aria-busy`: 0** tanto em `atlas.js` quanto em `atlas.css` (apenas o overlay inicial em HTML carrega `aria-busy="true"`).
* **Correção prescrita**:
  1. Ao trocar apenas a **Lente** (mesma topologia), atualizar exclusivamente tokens de estilo e legenda sem destruir nem recalcular o layout dos nós (estendendo o princípio do *Reversible Lens Preview* para a troca comprometida).
  2. Ao trocar **escopo, nível Z, commit ou regras** (que exigem novo layout em Worker), manter o grafo anterior renderizado em `opacity: 0.55`, aplicar `aria-busy="true"` em `#graph-frame`, anunciar *"Updating view..."* em `#live-status` (`role="status"`), e substituir a cena atomicamente somente quando o Worker devolver as novas coordenadas.

#### `AP-18`: Múltiplas Fontes de Verdade Fora da URL
* **Mecanismo causal e loop recursivo**: Guardar filtros, modo Diff, seleções de legenda ou escopo apenas em variáveis locais em memória desvinculadas da URL faz o botão Voltar do navegador produzir resultados inesperados e impede que links compartilhados ou `Saved Views` reproduzam a investigação exata.
* **Evidência no KBB**: Brasil GEO (*"Um estado, uma origem"*, URL como driver único); Heer & Shneiderman (*Record* e *Share*).
* **Diagnóstico atual no ATL**: **Parcialmente presente**. `serializeAtlasHashState` (`atlas.js`) sincroniza 14 campos no hash `#v=1&...`, mas ainda omite `mode` (`diff`), `base`/`target` do Diff, `external-boundary`, `z1-dep-filter` e filtros de legenda.
* **Correção prescrita**: Estender a serialização `#v=1&...` para cobrir todos os filtros de cena e rotear toda mudança de controle exclusivamente pela atualização validada do estado de URL.

#### `AP-19`: Spinners Indeterminados Acima de 10 s Sem Estágio, ETA Honesto ou Cancelamento
* **Mecanismo causal e loop recursivo**: Um indicador giratório sem progresso numérico nem estágio nomeado acima de 10 s torna uma ingestão lenta indistinguível de um travamento real (como o incidente observado em 1 jan 2027 no `PES` com 456 commits bloqueados em `Synthesize` por 3h19). O usuário aborta a aba, reinicia o servidor e recomeça o trabalho do zero.
* **Evidência no KBB**: Card et al. (1991) / Munzner (Tabela 6.1, limiar > 10 s); Brasil GEO (mensagem de atraso + botão tentar novamente/cancelar); ATL `ADR-0027`.
* **Diagnóstico atual no ATL**: **Resolvido na arquitetura pela Wave 30b (`ADR-0027`)** com *Fast-Path HEAD Ingestion*, `#backfill-status-strip`, `eta_seconds: None` até ≥ 2 commits medidos e cancelamento cooperativo.
* **Correção prescrita**: Manter testes de regressão exigindo estágio nomeado, contador monotônico, `eta_seconds` fundamentado em taxa real e cancelamento operacional em qualquer nova tarefa assíncrona.


### Categoria E: Antipadrões de Hover, Teclado e Acessibilidade (WCAG 2.2 AA)

#### `AP-20`: Tooltips Nativos (`title`), Popovers Não Conformes ao SC 1.4.13 e Mutação em Hover
* **Mecanismo causal e loop recursivo**: Confiar em atributos nativos `title` impede usuários de teclado, toque e ampliadores de ler o conteúdo, viola *"Don't use tooltips to convey important information"* e falha no SC 1.4.13 (popovers que fecham ao mover o mouse para cima configuram Falha `F95`; popovers que ignoram `Escape` configuram Falha `F114`). Disparar mudanças de filtro, aba ou layout shift no hover destrói a previsibilidade espacial e causa ativações involuntárias.
* **Evidência no KBB**: W3C WCAG 2.2 **SC 1.4.13** (`F95`, `F114`), **SC 2.5.2 Pointer Cancellation**; Microsoft Learn Accessibility; ATL `ADR-0028`.
* **Diagnóstico atual no ATL**: **Substancialmente resolvido na Wave 31 (`ADR-0028`)** pelo *Hover Reading Engine* (`#atlas-hover-card`, *Safe Pointer Bridge* `200ms`, `Escape` escalonado, `CLS = 0`), restando substituir progressivamente usos residuais de `title` onde houver informação analítica relevante por leitura acessível no `#atlas-hover-card` ou rótulo direto.
* **Correção prescrita**: Garantir cobertura total do *Hover Reading Engine* em hover e foco de teclado, zero auto-dismiss, zero mutação de estado em hover e acionamento de comandos estritamente em `click` / `pointerup` / `Enter`.

#### `AP-21`: Alvos Abaixo de 24×24 px, Contraste Insuficiente e Cor de Série Como Texto
* **Mecanismo causal e loop recursivo**: Controles de ícone espremidos abaixo de `24×24 CSS px` multiplicam erros motores; textos coloridos com tons de preenchimento de gráficos (como âmbar ou verde claro) caem abaixo de `4,5:1` em um dos temas (claro ou escuro), tornando métricas ilegíveis para baixa visão.
* **Evidência no KBB**: W3C WCAG 2.2 **SC 2.5.8 Target Size Minimum (AA: 24×24 px)**, **SC 2.5.5 (AAA: 44×44 px)**, **SC 1.4.3 (4,5:1 / 3:1)**, **SC 1.4.11 (3:1)**; Brasil GEO (cor de série restrita à marca gráfica; texto sempre no token de tinta do tema).
* **Diagnóstico atual no ATL**: **Atenção necessária**. Auditoria em `atlas.css` encontrou `24px` em 13 regras, **`44px` em 0 regras** e **`prefers-contrast` em 0 regras**; controles compactos `.btn-sm` e nós clicáveis na timeline devem ser verificados para garantir piso absoluto ≥ 24×24 px (e `36px` a `44px` em controles principais de painel e toque) com área de acerto transparente em pontos pequenos.
* **Correção prescrita**: Auditar todos os botões, checkboxes, chips e nós da timeline contra o piso de `24×24 px` (e `44×44 px` para ações primárias em painéis/touch), adicionar suporte a `@media (prefers-contrast: more)` e validar automaticamente o contraste de todos os tokens de texto/borda/foco via script/Playwright + `axe-core`.

#### `AP-22`: Exclusão de Teclado, Colisão de Atalhos, Ausência de Tabela Gêmea e Rolagem Horizontal em Reflow
* **Mecanismo causal e loop recursivo**: Tratar o grafo como ilha operável apenas com mouse exclui usuários de teclado e leitores de tela; atalhos de tecla única sem governança colidem entre si ou interceptam digitação assistiva; layouts sem breakpoints abaixo de `900px` quebram em `320px` (zoom 400%), obrigando rolagem horizontal a cada linha de leitura no Inspector.
* **Evidência no KBB**: W3C WCAG 2.2 **SC 2.1.1 (Keyboard)**, **SC 2.1.2 (No Keyboard Trap)**, **SC 2.1.4 (Character Key Shortcuts)**, **SC 2.4.11 (Focus Not Obscured)**, **SC 2.5.7 (Dragging Movements)**, **SC 1.4.10 (Reflow 320px)**, **SC 1.1.1 / 4.1.2**; WAI-ARIA APG.
* **Diagnóstico atual no ATL**: **3 defeitos concretos identificados na auditoria do código vivo**:
  1. **Colisão real de atalhos em `atlas.js:L4143-L4156`**: o ramo `/^[1-6]$/` (troca de abas) captura as teclas `1`, `2` e `3` antes do ramo `else if (/^[0-3]$/)` (zoom semântico Z0 a Z3), tornando `Z1`, `Z2` e `Z3` inacessíveis por teclado (somente `0` alcança `setSemanticZoom`). Adicionalmente, falta opção de desativar/exigir modificador para atalhos de tecla única (**SC 2.1.4**).
  2. **Ausência de tabela gêmea no Blueprint Graph e Treemap**: `#panel-dsm` já expõe `#dsm-a11y-table` e `#panel-analytics` já expõe `#evolution-a11y-table` e `#hotspot-a11y-table`, porém `#panel-graph` e `#panel-treemap` ainda carecem de `<details class="a11y-table-fallback">` com tabela semântica direta dos nós e arestas visíveis.
  3. **Lacuna de Reflow em `atlas.css`**: os `@media` existentes param em `max-width: 900px`, sem regras para `640px` / `390px` / `320px` nem CSS Container Queries (`container-type: inline-size`) para empilhar o Permanent Inspector abaixo do canvas sem scroll horizontal.
* **Correção prescrita**:
  1. Separar atalhos sem colisão (ex.: `Alt+1..6` ou `g`+letra para projeções e `z`+`0..3` ou `Shift+0..3` para Z-levels) com toggle de desativação de tecla única em `#help-dialog` (SC 2.1.4) e rótulo adaptativo `Cmd+K` / `Ctrl+K`.
  2. Adicionar `#graph-a11y-details` / `#graph-a11y-table` (nós, tipo, zona, métrica da lente, `Dependents (↑)`, `Dependencies (↓)`, arestas) e `#treemap-a11y-table` sob o respectivo canvas.
  3. Implementar `container-type: inline-size` nos painéis e breakpoints até `320 CSS px` com empilhamento vertical de Stage + Inspector e `scroll-padding` para proteger o foco (SC 1.4.10 e SC 2.4.11).


## 10. Auditoria Atual do Cockpit ATL e Checklist de Revisão de Wave / PR

### 10.1 Painel Consolidado: Estado Atual do ATL vs. Alvo de Referência

| Área | Evidência no Código Vivo Atual | Situação | Próxima Ação Prioritária |
| :--- | :--- | :--- | :--- |
| **OOUX / Identidade `Project Home`** | `atlas.js:L14694-L14712` repete `Project`, `Commit`, `Branch`, `Languages` já presentes no cabeçalho (`AP-01`) | Divergência ativa | **P1**: Remover Card 1 duplicado e abrir `Project Home` em denominadores acionáveis + `README`/`CONTEXT-MAP`/`GLOSSARY`. |
| **Chrome & Controles (`.subbar`)** | `atlas_template.html:L447-L530` agrupa 12+ controles na subbar do Blueprint; `#config-strip` abre expandido (`AP-08`) | Divergência ativa | **P1**: Reagrupar `.subbar` em 3 blocos (Escala/Escopo, `Filters (N)` popover, Câmera) e colapsar `#config-strip` por padrão em telas ≤ 900 px de altura. |
| **Scented Widgets & Legenda** | `#universal-legend-bar` (`atlas.js:L5997`) usa `<span>` passivo sem filtro; `Stubs`/`External`/`Attention` sem contagem (`AP-12`) | Divergência ativa | **P1**: Converter swatches em `<button aria-pressed>` com ícone + forma + contagem; adicionar contagens em todos os filtros. |
| **Layout em Web Worker** | `atlas.js:L8199-L8225` executa `elk.bundled.js` na *main thread* (`Worker: 0`, `AP-13`) | Risco P0 em repos grandes | **P0**: Executar `ELK` em Web Worker inline (Blob) com cancelamento por geração `graphRenderGen`. |
| **Transição de Refetch** | `atlas.js:L8164-L8167` chama `cy.elements().remove()` antes do layout; `aria-busy`: 0 em JS/CSS (`AP-17`) | Divergência ativa | **P0**: Preservar cena anterior a `opacity: 0.55` + `aria-busy="true"` + `role="status"` em trocas de escopo/commit/regras; trocar lente por reestilização pura sem relayout. |
| **URL Single Source of Truth** | `serializeAtlasHashState` sincroniza 14 chaves; faltam `mode/base/target/ext/dep/legend` (`AP-18`) | Parcial | **P1**: Completar serialização `#v=1&...` para 100% do estado de visualização e filtros. |
| **Hover Reading Engine (SC 1.4.13)** | `ADR-0028` implementado com `0/150/300/400/200ms`, Safe Pointer Bridge, `Escape` e `CLS = 0` (`AP-20`) | Conforme | **P2**: Migrar `title` residuais de alto valor informativo para `#atlas-hover-card` ou rótulo direto. |
| **Background Ingestion (`> 10 s`)** | `ADR-0027` com HEAD fast-path, `#backfill-status-strip`, `eta_seconds` honesto e cancelamento (`AP-19`) | Conforme | **Manter**: preservar contrato nos testes E2E. |
| **Teclado, A11y Tabela e Reflow** | Colisão `1..3` vs `0..3` em `atlas.js:L4143-L4156`; falta `#graph-a11y-table`; CSS sem breakpoints `320px` e `44px: 0` (`AP-21`, `AP-22`) | Divergência ativa | **P0/P1**: Corrigir colisão de atalhos + toggle SC 2.1.4; adicionar `#graph-a11y-table` e `#treemap-a11y-table`; adicionar container queries, reflow `320px`, alvos `24px`/`44px` e `prefers-contrast`. |

### 10.2 Checklist Obrigatório de Revisão para Novas Waves / PRs de UI no ATL

Antes de marcar qualquer Wave de interface como concluída, verificar todos os critérios abaixo (combinando testes automatizados Playwright + `axe-core` + inspeção LoAF e revisão manual por teclado):

* **OOUX / ORCA**:
  * [ ] Todo novo substantivo de UI passou pelo teste **SIP** e consta no *Object Map* e em `docs/GLOSSARY.md`.
  * [ ] Relações novas estão refletidas na **NOM** com cardinalidade (`0..1` tem *empty state*; `1..N` tem ordenação, filtragem e contagem) e links navegáveis (zero *Isolated Objects*).
  * [ ] Toda ação (CTA) está ancorada no objeto correspondente e respeita a diferença entre modo `Static` e `Workspace Server` (zero *Broken Objects*).
  * [ ] Tipos distintos mantêm forma/ícone único (zero *Masked Objects*) e entidades iguais mantêm atributos/unidades coerentes entre todas as abas (zero *Shapeshifters*).
* **Hierarquia, Densidade e Divulgação**:
  * [ ] O canvas continua sendo o único herói dominante, ocupando ≥ 75% da altura útil em `1280×800` com `#config-strip` colapsado.
  * [ ] Zero prosa explicativa permanente acima da dobra e zero redundância de identidade entre cabeçalho e `Project Home`.
  * [ ] Toda revelação progressiva respeita o teto de 2 níveis e zero *wizards* forçados.
* **Grafo, Controles, Legenda e URL**:
  * [ ] Todo filtro exibe contagem viva (*Scented Widget*) e grava/lê estado a partir da URL `#v=1&...` com validação defensiva.
  * [ ] A legenda distingue categorias por **forma/ícone + rótulo + cor daltonismo-segura** e atua como filtro interativo sem destruir a escala.
  * [ ] Nenhum layout pesado executa de forma síncrona na *main thread*; *INP* ≤ 200 ms (alerta em > 160 ms) e zero *Long Tasks* > 50 ms em interações comuns.
* **Transições e Background**:
  * [ ] *Refetch* preserva o quadro anterior a `opacity: 0.55` com `aria-busy="true"` e `role="status"` (zero *skeleton* piscante em atualização; `CLS = 0`).
  * [ ] Operações > 10 s executam em background com estágio nomeado, contador monotônico, ETA honesto e cancelamento cooperativo.
* **WCAG 2.2 AA e Responsividade**:
  * [ ] Contraste verificado: ≥ `4,5:1` texto normal, ≥ `3:1` texto grande, componentes gráficos e foco (nos temas claro/escuro e `forced-colors`).
  * [ ] Todo hover/popover cumpre SC 1.4.13 (`Dismissible`, `Hoverable`, `Persistent`, `CLS = 0`, zero roubo de foco).
  * [ ] Alvos de clique ≥ `24×24 CSS px` (`44×44 px` em controles primários de painel/toque) e alternativa de clique/teclado para todo arraste (SC 2.5.7).
  * [ ] Operação 100% por teclado (`Cmd/Ctrl+K`, `Tab`, setas, `Escape`, zero colisões de atalho, zero armadilha de foco, `SC 2.1.4` e `SC 2.4.11`).
  * [ ] Reflow verificado em `320 CSS px` (400% zoom) sem rolagem horizontal de página, e tabela gêmea acessível presente para cada visualização gráfica.


## 11. Referências Bibliográficas e Rastreabilidade no KBB

Todas as orientações, métricas e heurísticas deste guia derivam diretamente das fontes indexadas no corpus local KBB (`/home/stangler/gamer_d/Fausto Stangler/Documentos/Python/KBB`, Capítulo `04 Frontend & User Experience`) e no NotebookLM `KBB: Kernel Bit to BFO`:

| Domínio | Obra / Fonte Primária | Localização no KBB Capítulo `04` |
| :--- | :--- | :--- |
| **OOUX & ORCA** | Sophia V. Prater, *OOUX Launch Guide*; *Introducing ORCA: The Third Diamond in your UX Process* (2022); *Object-Oriented UX* (InfoQ); *4 UX Mistakes You Don't Know You're Making*; *How to Train Your Designer: OOUX Case Study for SDD*; TOHFU *Generalization Methods for IA* | `Extra 06.md`, `08.md` (`[18863]`), `09.md` (`[18916]`, `[18995]`, `[18996]`), `10.md` (`[19038]`, `[19048]`, `[19079]`, `[19082]`, `[19107]`) |
| **Visualização Analítica e Canais** | Tamara Munzner, *Visualization Analysis and Design* (CRC Press, 2014) | `Extra 07.md` (`[19141]`) |
| **Percepção Visual e Cognição** | Colin Ware, *Information Visualization: Perception for Design* | `Extra 08.md` (`[19142]`) |
| **Design de Interação e Postura** | Alan Cooper, Robert Reimann, David Cronin, Christopher Noessel, *About Face: The Essentials of Interaction Design* (Wiley, 2014) | `Extra 09.md` (`[19143]`) |
| **Hierarquia e Clareza Visual** | Cole Nussbaumer Knaflic, *Storytelling with Data*; Edward Tufte, *The Visual Display of Quantitative Information*; Stephen Few, *Show Me the Numbers* | `Extra 10.md` (`[19144]` a `[19146]`) |
| **Manipulação Direta e Dinâmicas Interativas** | Ben Shneiderman, *Direct Manipulation* (1983) e *The Eyes Have It* (1996); Jeffrey Heer & Ben Shneiderman, *Interactive Dynamics for Visual Analysis* (CACM, 2012); van Ham & Perer (2009); Willett, Heer & Agrawala (*Scented Widgets*, 2007) | `Extra 05.md` (`[19137]`, `[19139]`), `06.md`, `09.md`, `10.md` (`[19126]` a `[19129]`) |
| **Painéis Densos, URL e Refetch** | Brasil GEO, *Dashboards: painéis densos que um gestor lê em uma tela*; Palantir `Blueprint.js` / Foundry (`Object Explorer`, `Vertex`, `Workshop`); Linear UI & Sync Engine; Kleppmann et al. (*Local-First Software*, 2019) | `06.md` (`[18824]`, `[18829]`), `07.md` (`[18845]`), `08.md` (`[18862]`), `10.md` (`[19111]`, `[19120]`, `[19124]`), `Extra 05.md` (`[19136]`, `[19138]`) |
| **Grafos em Escala, WebGL e Workers** | Alexandre Caramaschi, *Tornar um grafo de conhecimento navegável*; PkgPulse, *Cytoscape.js vs vis-network vs Sigma.js 2026*; Jacomy et al., *ForceAtlas2* (PLoS ONE, 2014); NERVIS; EntityWeaver; THOVEA | `03.md` (`[8604]`, `[8607]`, `[8608]`), `07.md` (`[18837]`), `08.md` (`[18854]`, `[18886]`), `09.md` (`[18890]`, `[18893]`, `[18894]`, `[18895]`), `10.md` (`[19112]`, `[19119]`) |
| **Acessibilidade e Performance Web** | W3C *Web Content Accessibility Guidelines (WCAG) 2.2*; W3C *WAI-ARIA 1.2* & *ARIA Authoring Practices Guide (APG)*; Olga Carreras (*WCAG 2.2 Made Easy*); web.dev (*INP*, *CLS*, *LCP*, *Optimize Long Tasks*, *LoAF*) | `01.md` (`[8470]`, `[8478]`, `[8479]`), `06.md` (`[18826]`), `07.md` (`[18830]`, `[18839]`), `09.md` (`[18888]`), `Extra 01.md` (`[1586]`), `Extra 02.md` (`[1587]`, `[1588]`) |
| **Governança Interna ATL** | `docs/GLOSSARY.md`, `CONTEXT-MAP.md`, `docs/adr/ADR-0011` até `ADR-0028`, `src/atl/publishing/infrastructure/web_assets/` (`atlas_template.html`, `atlas.js`, `atlas.css`) | Repositório ATL |
