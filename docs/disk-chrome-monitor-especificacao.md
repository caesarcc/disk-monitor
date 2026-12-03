# Disk & Chrome Monitor --- Especificação Unificada

**Versão:** 1.0 \| **Status:** Para revisão antes da implementação\
**Plataforma inicial:** Windows \| **Evolução:** Linux e macOS\
**Arquitetura:** Rust (motor de I/O) + Python (aplicação)\
**Operação:** somente leitura sobre os dados monitorados.

## 1. Visão geral

O Disk & Chrome Monitor unifica dois projetos:

1. **Monitoramento geral do disco:** análise da pasta do usuário e de
    outras raízes configuradas, identificação de arquivos grandes,
    pastas com muitos arquivos pequenos, volumes, erros e histórico.
2. **Monitoramento do Chrome:** análise dos perfis, diretórios internos
    consumidores e armazenamento por origem/site a partir de relatórios
    exportados de `chrome://quota-internals`.

O produto gera um **único relatório HTML autocontido e navegável**, além
de CSV completo dos arquivos grandes e JSON estruturado para integração
com outros programas.

A separação tecnológica é deliberada:

- **Rust:** enumeração de diretórios, leitura de metadados, cálculo de
    tamanhos, agregações, varredura dos perfis, leitura de arquivos de
    entrada e parsing de HTML/JSONL.
- **Python:** configuração, orquestração, regras de negócio, histórico
    SQLite, alertas, comparação entre execuções, API pública, CSV/JSON e
    geração do HTML.

Nenhum arquivo monitorado será apagado, movido, renomeado, compactado ou
modificado. A escrita ficará restrita aos artefatos e ao banco local do
próprio projeto.

## 2. Objetivos

- Analisar uma ou mais raízes; por padrão, `Path.home()`.
- Detectar arquivos acima de um limite configurável.
- Identificar pastas com grande quantidade de arquivos pequenos.
- Calcular estatísticas por pasta e por volume.
- Registrar erros de acesso sem interromper a execução.
- Detectar perfis do Chrome e medir seu consumo.
- Identificar os diretórios internos que mais ocupam espaço.
- Processar relatórios exportados do `chrome://quota-internals`.
- Identificar origens grandes e sem acesso recente, quando as datas
    existirem.
- Manter histórico de snapshots e comparar crescimento.
- Ler históricos JSONL de limpeza em modo somente leitura.
- Gerar HTML, CSV e JSON.
- Permitir integração como biblioteca Python.
- Funcionar sem privilégios administrativos e sem serviços externos.

## 3. Escopo funcional

### 3.1 Monitoramento geral do disco

Aceitar uma ou mais raízes, repetindo `--path`. Se nenhuma for
informada, usar o diretório inicial do usuário.

Exemplo Windows:

``` text
C:\Users\<usuario>\
```

Para cada raiz: - validar existência e tipo; - se for arquivo, analisar
apenas esse arquivo; - se for diretório, percorrer a árvore
iterativamente; - enumerar arquivos e diretórios; - coletar caminho,
nome, pasta pai, tamanho, `mtime` e `atime`, quando disponíveis; -
agregar estatísticas por pasta; - identificar arquivos grandes e pastas
com muitos arquivos pequenos; - consultar informações do volume; -
registrar erros e itens ignorados.

Raízes inexistentes ou inacessíveis devem gerar erros registrados, sem
interromper as demais raízes.

### 3.2 Arquivos grandes

Um arquivo é grande quando:

``` text
size_bytes >= large_file_threshold_bytes
```

Padrões: - `large_mb = 200`; - `large_gb`, quando informado, substitui
`large_mb`; - conversões binárias: 1 MiB = 1024² bytes; 1 GiB = 1024³
bytes.

Ordenar do maior para o menor. O CSV conterá todos os arquivos grandes;
o HTML poderá limitar a quantidade exibida, informando total encontrado
e total mostrado.

Campos: nome, caminho completo, pasta, tamanho em bytes, `mtime`,
`atime` quando disponível.

### 3.3 Pastas com muitos arquivos pequenos

Um arquivo é pequeno quando:

``` text
size_bytes < small_limit_kb * 1024
```

Padrões: - `small_limit_kb = 500`; - `min_small_files = 1000`.

Acumular tamanho e quantidade na pasta pai e em todos os ancestrais da
raiz. A regra principal considera a árvore descendente. Uma pasta
aparece quando atinge o mínimo configurado.

Ordenação: 1. bytes ocupados pelos arquivos pequenos, decrescente; 2.
quantidade de arquivos pequenos, decrescente.

Distinguir arquivos pequenos diretos e descendentes.

### 3.4 Volumes

Por raiz, registrar: - caminho; - volume, quando identificável; - bytes
totais, livres e usados; - percentual livre e usado.

Calcular percentuais com duas casas decimais. Falhas na consulta do
volume devem ser registradas sem interromper a varredura.

### 3.5 Monitoramento do Chrome

Detectar automaticamente o diretório de dados. No Windows, o padrão
usual é:

``` text
%LOCALAPPDATA%\Google\Chrome\User Data\
```

Identificar `Default`, `Profile 1`, `Profile 2` e demais perfis
reconhecidos.

Por perfil, registrar: - nome e caminho; - tamanho total; - quantidade
de arquivos e diretórios; - horário da coleta; - erros; - ranking dos
diretórios consumidores.

Diretórios de interesse:

  Diretório           Finalidade aproximada
  ------------------- -----------------------------------------
  `Cache`             Cache de navegação
  `Code Cache`        Cache de código
  `GPUCache`          Cache da GPU
  `Service Worker`    Dados de aplicações web
  `IndexedDB`         Bancos locais
  `Local Storage`     Armazenamento local
  `Session Storage`   Dados de sessão
  `Storage`           Dados de aplicações
  `File System`       Dados de sistemas de arquivos de origem

Estruturas internas podem variar entre versões do Chromium. Diretórios
ausentes são normais e não devem causar falha.

**Atenção:** o tamanho total do perfil não equivale ao armazenamento por
origem de `quota-internals`. O perfil também inclui cache,
configurações, extensões, dados de sessão e outros componentes.

### 3.6 Armazenamento por origem via quota-internals

O parser aceita um ou mais HTMLs exportados manualmente como fallback de:

``` text
chrome://quota-internals
```

Extrair somente os campos realmente disponíveis: - origem/site; - uso em
bytes; - último acesso; - última modificação; - tipo/categoria de
armazenamento; - outros campos úteis presentes no documento.

O parser deverá tolerar campos ausentes, datas em formatos diferentes,
HTML incompleto e alterações de estrutura entre versões. Registros não
interpretados devem ser contabilizados. Não inventar datas ou valores
ausentes.

#### Automação da coleta

Para evitar trabalho manual diário, o modo automatizado deverá usar uma
conexão autorizada ao Chrome DevTools Protocol (CDP) para:

1. conectar a uma sessão existente com endpoint CDP habilitado ou iniciar
   uma sessão isolada autorizada;
2. navegar para `chrome://quota-internals`;
3. obter o DOM/HTML via `Page`/`Runtime` do CDP;
4. salvar uma cópia local em `dados-locais/quota-reports/` e processá-la na
   mesma execução.

O modo manual permanecerá disponível somente como fallback caso o Chrome não
possa ser conectado, esteja bloqueado ou a coleta automática falhe. A
execução deverá registrar claramente se os dados foram coletados por CDP,
reutilizados de um arquivo anterior ou não estiveram disponíveis.

O coletor não deve tentar abrir remote debugging no diretório padrão sem
consentimento. Versões recentes do Chrome exigem um diretório de dados
customizado para os switches tradicionais de remote debugging; uma sessão
existente deve ser conectada somente quando o usuário tiver habilitado e
autorizado a depuração. A estratégia detalhada está em
`docs/chrome-quota-automation.md`.

Classificações configuráveis: - origem acima de `origin_warning_mb`
(padrão: 500 MiB); - origem sem acesso há mais de `origin_inactive_days`
(padrão: 90 dias); - origem grande e inativa; - crescimento entre
relatórios comparáveis.

Essas classificações significam **candidata à revisão**, nunca
autorização ou recomendação automática para apagar. Limpar dados de um
site pode encerrar sessões ou remover dados locais importantes.

### 3.7 Histórico JSONL de limpeza

Ler todos os `*.jsonl` do diretório configurado, em ordem de nome.
Incorporar linhas JSON válidas. Linhas inválidas devem ser ignoradas,
contabilizadas e reportadas. Registrar origem no formato
`arquivo:linha`.

O histórico é informativo. Não executar nem repetir ações nele descritas
e não alterar os arquivos JSONL.

### 3.8 Histórico de monitoramento

Usar SQLite local, sem serviço externo, para snapshots comparáveis.
Manter os JSONL de limpeza como fonte externa e somente leitura.

Permitir comparar: - tamanho por raiz; - diretórios que mais
cresceram; - arquivos grandes encontrados; - tamanho dos perfis
Chrome; - diretórios internos dos perfis; - uso por origem entre
relatórios.

A ausência de uma origem em uma coleta não significa necessariamente
consumo zero: pode haver diferença de perfil, relatório, versão ou
disponibilidade dos dados.

## 4. Fora de escopo

O sistema não deverá: - apagar, mover, renomear ou compactar arquivos; -
alterar permissões, atributos, datas ou conteúdo; - seguir links
simbólicos, junctions ou pontos de reanálise; - modificar perfis do
Chrome, cookies, senhas ou histórico; - executar limpeza automática; -
depender de GUI nativa, CDN, servidor ou serviço externo; - exigir
privilégios administrativos; - ler conteúdo de arquivos monitorados sem
necessidade; - tratar origem grande/inativa como autorização para
exclusão.

## 5. Arquitetura

``` text
┌───────────────────────────────────────────────────┐
│ Python: CLI / API / Configuração / Orquestração    │
└────────────────────────┬──────────────────────────┘
                         │ chamadas tipadas
┌────────────────────────▼──────────────────────────┐
│ Rust I/O Engine                                    │
│ Walker • Metadata • Aggregation • Volumes          │
│ Large files • Small-file folders • Chrome scan    │
│ HTML quota parser • JSONL reader • Error handling │
└────────────────────────┬──────────────────────────┘
                         │ resultados estruturados
┌────────────────────────▼──────────────────────────┐
│ Python Application                                │
│ SQLite • Alerts • Comparisons • CSV/JSON • HTML   │
└───────────────────────────────────────────────────┘
```

### 5.1 Responsabilidades do Rust

Rust será responsável por todas as tarefas intensivas de filesystem e
leitura de arquivos:

1. enumeração recursiva/iterativa de diretórios;
2. leitura de metadados;
3. cálculo de tamanhos e contagens;
4. agregação por pasta;
5. seleção e ordenação de arquivos grandes;
6. agregação de arquivos pequenos nos ancestrais;
7. consulta de volumes, quando suportada;
8. varredura dos perfis Chrome;
9. leitura e parsing do HTML quota-internals;
10. leitura e parsing sintático dos JSONL;
11. eventos de progresso;
12. erros estruturados por caminho e operação;
13. cancelamento seguro da varredura.

Rust não deverá conhecer layout, CSS, navegação ou templates HTML.

### 5.2 Responsabilidades do Python

Python será responsável por: - carregar e validar configuração; -
descobrir caminhos padrão; - coordenar chamadas Rust; - aplicar limiares
e regras de alto nível; - persistir snapshots no SQLite; - comparar
execuções; - calcular alertas; - gerar CSV, JSON e HTML; - expor API
reutilizável; - coordenar logs, CLI e códigos de saída.

### 5.3 Integração preferida: PyO3 + Maturin

Compilar o motor Rust como extensão Python. Isso permite chamar funções
Rust diretamente, sem subprocessos no fluxo principal.

Exemplo conceitual:

``` python
from disk_chrome_monitor_engine import scan_roots

result = scan_roots(
    paths=[r"C:\Users\usuario"],
    large_file_threshold_bytes=200 * 1024 * 1024,
    small_file_threshold_bytes=500 * 1024,
    min_small_files=1000,
    excluded_directory_names=[".git", "node_modules", "__pycache__"],
)
```

Alternativa futura: executável Rust independente com entrada por
argumentos e saída JSON. Não implementar as duas estratégias na primeira
versão.

### 5.4 Contrato de dados

- Tamanhos sempre trafegam como inteiros em bytes.
- Datas usam timestamps Unix ou ISO 8601 com fuso explícito; escolher
    e documentar uma representação consistente.
- Caminhos são strings Unicode.
- Erros são objetos estruturados, não apenas mensagens.
- Evitar transferir coleções gigantes duplicadas entre Rust e Python.
- Usar processamento incremental, iteradores ou arquivos
    intermediários para listas grandes.

Exemplo de registro:

``` json
{
  "path": "C:\\Users\\usuario\\Documents\\arquivo.zip",
  "name": "arquivo.zip",
  "parent": "C:\\Users\\usuario\\Documents",
  "size_bytes": 734003200,
  "mtime_unix": 1796200000,
  "atime_unix": 1796100000,
  "is_large": true
}
```

Exemplo de erro:

``` json
{
  "path": "C:\\Users\\usuario\\AppData\\Local\\...",
  "operation": "read_metadata",
  "kind": "permission_denied",
  "message": "Acesso negado"
}
```

## 6. Regras de varredura e confiabilidade

- Travessia iterativa com pilha/fila, evitando recursão profunda.
- Não seguir links simbólicos, junctions ou reparse points.
- Aplicar exclusões por nome em qualquer nível.
- Padrões iniciais: `.git`, `node_modules`, `__pycache__`.
- Registrar erros de `stat`, enumeração e leitura sem abortar a
    execução.
- Não mascarar erro de permissão como tamanho zero.
- Distinguir arquivo ignorado, erro de metadados e erro de leitura.
- Chrome pode estar aberto; arquivos podem estar bloqueados ou mudar
    durante a coleta.
- Registrar início, fim e duração; a coleta não é snapshot atômico.
- Operar com permissões do usuário atual.
- Não ler conteúdo dos arquivos monitorados; somente metadados, exceto
    entradas explicitamente destinadas a parsing, como HTML e JSONL.
- Relatórios podem conter caminhos pessoais e domínios visitados;
    manter tudo local e oferecer opção de mascarar o nome do usuário no
    HTML.

## 7. Configuração

Preferir TOML pela legibilidade. Argumentos CLI podem sobrescrever
valores.

``` toml
[scan]
paths = [] # vazio = diretório inicial do usuário
large_mb = 200
large_gb = 0
small_limit_kb = 500
min_small_files = 1000
exclude = [".git", "node_modules", "__pycache__"]
follow_symlinks = false

[chrome]
enabled = true
user_data_dir = ""
quota_reports = []
origin_warning_mb = 500
origin_inactive_days = 90
profile_warning_gb = 5
profile_critical_gb = 10

[output]
report_dir = "./relatorios"
log_dir = "./logs"
html_top = 100
history_top = 30
generate_csv = false
generate_json = false
generate_html = true
theme = "light" # light ou dark

[history]
enabled = true
database = "./data/monitor.db"
read_cleanup_jsonl = true
cleanup_dir = "./logs"
retention_days = 30

[privacy]
mask_user_name_in_html = false
```

Limites Chrome são alertas configuráveis, não limites impostos pelo
navegador. Valores inválidos devem gerar erro claro. `large_gb`, quando
informado, substitui `large_mb`. `follow_symlinks` permanece falso na
primeira versão. Quando necessário, esses arquivos poderão ser habilitados por configuração
ou por parâmetros da CLI, sem alterar a geração do relatório HTML.

`paths = []` mantém a pasta do usuário como raiz padrão. Outras raízes podem
ser incluídas repetindo `--path` ou pela configuração, desde que a conta do
usuário tenha acesso a elas. O HTML mantém as visões de disco e Chrome
separadas para evitar dupla contagem. `generate_json = false` continua sendo
o padrão; o JSON externo só é gerado quando esse parâmetro ou `--json` for
ativado. O JSONL de limpeza é uma entrada externa somente leitura, não é
criado pelo monitor.

## 8. CLI

Comando proposto:

``` text
disk-chrome-monitor
python -m disk_chrome_monitor
```

Parâmetros:

  Parâmetro                                    Padrão Descrição
  ---------------------------- ---------------------- ------------------------------------;
  `--path`                       diretório do usuário Raiz; repetível
  `--large-mb`                                    200 Limite de arquivo grande
  `--large-gb`                                ausente Limite alternativo
  `--small-limit-kb`                              500 Limite de arquivo pequeno
  `--min-small-files`                            1000 Mínimo para destacar pasta
  `--exclude`                       diretórios padrão Exclusão; repetível
  `--chrome` / `--no-chrome`               habilitado Liga/desliga Chrome
  `--chrome-user-data-dir`               autodetectar Diretório dos perfis
  `--quota-report`                             nenhum HTML manual; repetível/fallback
  `--chrome-cdp-url`                          nenhum Endpoint CDP autorizado
  `--quota-fallback-dir` `./dados-locais/quota-reports` Fallback local
  `--quota-auto` / `--no-quota-auto`             habilitado Coleta CDP automática
  `--report-dir`                       `./relatorios` Saída
  `--log-dir`                                `./logs` JSONL
  `--csv` / `--no-csv`                         desligado Gerar CSV de integração
  `--json` / `--no-json`                       desligado Gerar JSON de integração
  `--database`                    `./data/monitor.db` SQLite
  `--top`                                          30 Histórico/erros; zero = todos
  `--html-top`                                    100 Itens por lista HTML; zero = todos
  `--theme`                              `light` Tema visual: `light` ou `dark`
  `--config`                                   padrão TOML
  `--no-history`                                falso Não persistir snapshots
  `--verbose`                                   falso Log detalhado

Exemplo:

``` powershell
disk-chrome-monitor `
  --path "$env:USERPROFILE" `
  --large-mb 200 `
  --quota-report "$env:USERPROFILE\Downloads\Quota Internals.html" `
  --report-dir "$env:USERPROFILE\Documents\DiskMonitor\relatorios"
```

Progresso somente quando `stdout` for terminal interativo; não
contaminar saídas JSON redirecionadas.

## 9. Estrutura do repositório

``` text
disk-chrome-monitor/
├── pyproject.toml
├── README.md
├── LICENSE
├── config.example.toml
├── python/
│   └── disk_chrome_monitor/
│       ├── __init__.py
│       ├── __main__.py
│       ├── cli.py
│       ├── config.py
│       ├── application.py
│       ├── history.py
│       ├── alerts.py
│       ├── integrations/
│       │   └── api.py
│       └── report/
│           ├── html_report.py
│           ├── csv_report.py
│           ├── json_report.py
│           └── templates/
│               ├── base.html
│               ├── dashboard.html
│               └── components/
├── rust/
│   ├── Cargo.toml
│   └── src/
│       ├── lib.rs
│       ├── python.rs
│       ├── scanner/
│       │   ├── walker.rs
│       │   ├── metadata.rs
│       │   ├── aggregation.rs
│       │   ├── large_files.rs
│       │   ├── small_files.rs
│       │   └── volumes.rs
│       ├── chrome/
│       │   ├── profile_detector.rs
│       │   ├── profile_scanner.rs
│       │   └── quota_parser.rs
│       ├── readers/
│       │   └── jsonl.rs
│       └── models/
│           ├── file_record.rs
│           ├── scan_result.rs
│           └── errors.rs
├── tests/
│   ├── fixtures/
│   ├── test_cli.py
│   ├── test_history.py
│   ├── test_reports.py
│   └── test_integration.py
├── data/
├── logs/
└── relatorios/
```

A estrutura é uma referência lógica e poderá ser ajustada às convenções
de Maturin/PyO3.

## 10. Modelo de dados

### Execução

`run_id`, início, fim, duração, versão da aplicação, versão do motor
Rust, versão Python, plataforma, snapshot da configuração e status.

### Raiz

`root_path`, tipo, bytes totais, quantidade de arquivos/diretórios,
arquivos grandes, pastas com muitos pequenos e erros.

### Arquivo

`path`, `name`, `parent`, `size_bytes`, `mtime`, `atime`, flags de
classificação e raiz. Não é obrigatório persistir todos os arquivos no
SQLite; a lista completa de arquivos grandes vai para CSV.

### Diretório

Caminho, bytes recursivos, arquivos diretos/descendentes, contagem e
bytes de arquivos pequenos.

### Perfil Chrome

Nome, caminho, bytes, arquivos, diretórios, coleta e erros.

### Diretório Chrome

Perfil, caminho relativo, bytes, arquivos e diretórios.

### Origem Chrome

Perfil, origem, bytes, último acesso/modificação quando disponíveis,
tipo de armazenamento, relatório de origem e data de coleta.

### Erro

Execução, componente, caminho, operação, tipo, mensagem e timestamp.

## 11. SQLite

Banco local opcional: `data/monitor.db`.

Tabelas iniciais: - `runs` - `root_snapshots` - `directory_snapshots` -
`chrome_profile_snapshots` - `chrome_directory_snapshots` -
`chrome_origin_snapshots` - `scan_errors` - `alerts`

Criar índices para execução, caminhos, perfil, origem e data. Usar
migrações versionadas. Não armazenar conteúdo dos arquivos monitorados.
Reter snapshots por 30 dias por padrão e remover registros mais antigos em
cada execução; o prazo deve ser configurável.

JSONL de limpeza permanece separado, sem alteração dos originais.

## 12. Alertas

Regras iniciais sugeridas:

  Condição                               Nível
  -------------------------------------- -------------;
  Perfil Chrome acima de 3 GiB           Atenção
  Perfil Chrome acima de 6 GiB           Crítico
  Diretório Chrome acima de 1 GiB        Atenção
  Origem acima de 300 MiB                Atenção
  Origem sem acesso há mais de 90 dias   Revisar
  Volume com menos de 25% livre          Atenção
  Volume com menos de 15% livre          Crítico
  Pasta com muitos arquivos pequenos     Informativo

Todos os limites são configuráveis. Alertas não executam ações
destrutivas.

## 13. Relatório HTML --- dashboard unificado

### 13.1 Requisitos gerais

O HTML será autocontido, offline, sem CDN, servidor web, fontes ou
scripts externos. CSS, JavaScript e dados necessários à navegação
ficarão incorporados no documento.

Visual desejado: dashboard moderno, limpo e profissional, com boa
hierarquia, navegação lateral, indicadores, tabelas e filtros. A
implementação visual deverá ser responsiva e acessível.

### 13.2 Navegação

``` text
Disk & Chrome Monitor
├── Visão geral
│   ├── Resumo da execução
│   ├── Espaço monitorado
│   ├── Alertas prioritários
│   └── Comparação anterior
├── Monitoramento do disco
│   ├── Raízes e volumes
│   ├── Arquivos grandes
│   ├── Pastas com muitos arquivos pequenos
│   ├── Diretórios por tamanho
│   └── Erros
├── Monitoramento do Chrome
│   ├── Resumo dos perfis
│   ├── Diretórios internos
│   ├── Armazenamento por origem
│   ├── Origens grandes
│   └── Origens inativas
├── Histórico
│   ├── Evolução das raízes
│   ├── Evolução dos perfis
│   ├── Evolução dos diretórios
│   └── Evolução das origens
├── Histórico de limpeza
├── Erros e itens ignorados
└── Sobre esta execução
    ├── Data, duração e versões
    ├── Parâmetros
    └── Arquivos gerados
```

### 13.3 Visão geral

Cabeçalho com nome, data/hora, duração, status e versões.

Indicadores: - bytes das raízes; - arquivos analisados; - arquivos
grandes; - pastas com muitos arquivos pequenos; - bytes dos perfis
Chrome; - origens analisadas; - alertas; - erros.

**Evitar dupla contagem:** o perfil Chrome normalmente está dentro da
pasta do usuário. O dashboard deve apresentar o monitoramento geral e o
Chrome como visões analíticas distintas. Não somar novamente o tamanho
do Chrome ao total da raiz.

### 13.4 Volumes

Mostrar barra de uso, total, usado, livre, percentual livre e raízes
associadas. Níveis de atenção devem ter texto, não depender apenas de
cor.

### 13.5 Arquivos grandes

Tabela com nome, tamanho, modificação, pasta e caminho. Recursos: -
busca textual; - ordenação por cabeçalho; - filtro por raiz; - filtro
por extensão, se viável; - limite/paginação; - total encontrado versus
exibido; - link para CSV completo.

### 13.6 Pastas com muitos arquivos pequenos

Tabela com pasta, quantidade descendente de arquivos pequenos, bytes
ocupados por eles, quantidade total de arquivos descendentes e tamanho
total da árvore. Permitir ordenação e busca.

### 13.7 Chrome

Por perfil, mostrar nome, tamanho, quantidade de arquivos, principais
diretórios, diferença em relação à coleta anterior e alertas.

Por origem, mostrar domínio, bytes, último acesso, última modificação,
idade do último acesso, perfil, tipo de armazenamento e relatório de
origem. Datas ausentes devem ser diferenciadas de datas antigas.

Filtros: - maiores consumidores; - acima do limite; - inativos há N
dias; - grandes e inativos; - perfil; - tipo de armazenamento, se
disponível.

### 13.8 Histórico e tendências

Com pelo menos duas execuções, mostrar evolução por raiz, perfil,
diretório e origem. Gráficos deverão usar SVG/Canvas e JavaScript
embutido, sem dependência externa. Sem dados suficientes, exibir estado
vazio explicativo.

### 13.9 Histórico de limpeza

Exibir data, ação, caminho/objeto, resultado e origem `arquivo:linha`,
quando disponíveis. Campos desconhecidos poderão ser mostrados em
detalhes expansíveis.

### 13.10 Erros

Exibir total, tipo/operação, caminho, mensagem, componente e horário.
Explicar que permissões, bloqueios ou mudanças durante a coleta podem
tornar o resultado parcial.

### 13.11 Interatividade e segurança

- navegação por âncoras/menu lateral;
- seção ativa destacada;
- busca e ordenação em tabelas;
- contadores de resultados;
- expandir/recolher detalhes;
- voltar ao topo;
- links relativos para CSV e JSON;
- layout responsivo;
- foco visível e navegação por teclado;
- cabeçalhos semânticos;
- escaping obrigatório de nomes, caminhos, origens e mensagens;
- nenhum dado dinâmico pode ser interpretado como HTML confiável.

## 14. Arquivos de saída

Todos os artefatos de uma execução compartilham timestamp:

``` text
relatorios/
├── disk-chrome-monitor-<timestamp>.html
├── disk-chrome-monitor-<timestamp>-large-files.csv  # opcional
└── disk-chrome-monitor-<timestamp>.json             # opcional
```

CSV e JSON não devem ser gerados por padrão. Só serão produzidos quando
`generate_csv` ou `generate_json` estiverem habilitados na configuração, ou
quando os parâmetros correspondentes da CLI forem informados. A ausência
desses arquivos não deve impedir a geração do HTML, do histórico SQLite ou
dos logs.

### CSV

UTF-8 com BOM (`utf-8-sig`) para Excel. Lista completa de arquivos
grandes, independente do limite HTML.

Colunas: - `nome_arquivo` - `tamanho_gb` (GiB, seis casas) -
`ultima_modificacao` (ISO 8601 com fuso, quando disponível) - `pasta` -
`nome_completo`

### JSON

Representar execução, parâmetros, raízes, volumes, estatísticas,
arquivos grandes (ou referência ao CSV quando muito volumoso), pastas
pequenas, perfis Chrome, diretórios, origens, alertas, erros e caminhos
dos artefatos.

O JSON será o formato de intercâmbio com outros scripts.

### HTML

Links relativos para CSV/JSON somente quando os arquivos forem gerados. O
HTML em si deverá ser autocontido.
Manter os artefatos juntos para preservar os links.

## 15. Tecnologias

### Rust

- Rust stable e Cargo;
- PyO3;
- Maturin;
- biblioteca padrão de filesystem sempre que suficiente;
- serialização JSON, se necessária;
- parser HTML robusto, escolhido após inspecionar relatórios reais.

Não presumir que o HTML do quota-internals seja XML bem formado.

### Python

- Python 3.11+;
- `sqlite3`, `pathlib`, `json`, `csv`, `datetime`, `logging`,
    `argparse`, `html`, `dataclasses`;
- Maturin para build/instalação da extensão.

Minimizar dependências externas.

## 16. Compatibilidade e distribuição

**Windows é a plataforma-alvo.** Tratar caminhos Unicode,
reparse points, junctions, volumes e arquitetura do Python. A instalação
deve funcionar no ambiente do usuário quando houver permissão para
instalar pacotes localmente.

Não é necessário implementar portabilidade para Linux/macOS.

## 17. Desempenho

Rust não garante que o gargalo será CPU: filesystem, SSD, antivírus,
permissões e quantidade de metadados podem dominar o tempo.

Requisitos: - medir duração total e por etapa; - contar arquivos,
diretórios, erros e itens ignorados; - não ler conteúdo quando metadados
bastarem; - processar incrementalmente; - limitar memória; - limitar
concorrência; - permitir cancelamento; - evitar paralelismo agressivo
antes de benchmark.

Começar com walker iterativo e execução sequencial ou concorrência
conservadora. Paralelizar apenas após medições reais.

## 18. Plano de implementação

### Fase 0 --- Preparação

- [x] Inspecionar HTMLs reais de quota-internals.
- [x] Criar fixtures anonimizadas.
- [x] Definir contrato Rust/Python.
- [x] Definir schema SQLite.
- [x] Definir configuração TOML.
- [x] Preparar Maturin/PyO3.

**Entrega:** contratos e ambiente definidos.

### Fase 1 --- Motor Rust de filesystem

- [x] Criar crate.
- [x] Implementar walker iterativo.
- [x] Coletar metadados.
- [x] Implementar exclusões e proteção contra links.
- [x] Implementar erros estruturados e progresso.
- [x] Implementar agregações por pasta.
- [x] Implementar arquivos grandes.
- [x] Implementar pastas com arquivos pequenos.
- [x] Implementar consulta de volumes.
- [x] Criar testes Rust.

**Entrega:** motor de análise de raízes.

### Fase 2 --- Bindings

- [x] Integrar PyO3.
- [x] Configurar Maturin.
- [x] Criar API pública.
- [x] Converter resultados e erros para modelos Python.
- [x] Testar Unicode e grandes árvores.

**Entrega:** Python invoca Rust como biblioteca.

### Fase 3 --- Chrome

- [x] Detectar diretório de dados.
- [x] Identificar perfis.
- [x] Varrer perfis via Rust.
- [x] Classificar diretórios internos.
- [x] Ler e parsear quota-internals em Rust.
- [x] Normalizar dados disponíveis.
- [x] Registrar campos ausentes e erros.
- [x] Testar com fixtures reais anonimizadas.

**Entrega:** dados gerais e do Chrome disponíveis.

### Fase 4 --- Histórico e alertas

- [x] Implementar SQLite e migrações.
- [x] Persistir snapshots.
- [x] Ler JSONL sem modificá-los.
- [x] Comparar execuções.
- [x] Calcular alertas.
- [x] Implementar consulta de histórico.

**Entrega:** histórico e alertas.

### Fase 5 --- Relatórios

- [x] Gerar CSV completo.
- [x] Gerar JSON consolidado.
- [x] Criar template HTML.
- [x] Implementar navegação e cards.
- [x] Implementar tabelas e filtros.
- [x] Implementar seções disco e Chrome.
- [x] Implementar histórico e erros.
- [x] Incorporar CSS/JS.
- [x] Validar offline, acessibilidade e escaping.

**Entrega:** dashboard único.

### Fase 6 --- CLI e integração

- [x] Implementar CLI.
- [x] Implementar configuração.
- [x] Documentar API Python.
- [x] Documentar build/instalação no Windows.
- [X] Testar Chrome em execução.
- [x] Testar grande volume de arquivos.
- [x] Medir tempo e memória (benchmark real documentado abaixo).
- [x] Criar testes ponta a ponta.

**Entrega:** versão utilizável.

#### Medição real inicial (Fase 6)

Medição feita em 2026-12-02 no Windows 11, com o executável compilado em
perfil Rust `release`, Python 3.14.7 e a raiz `C:\Users\meu.nome`. O
Chrome, histórico e relatórios HTML/CSV foram desativados. A segunda execução
gerou JSON temporário apenas para extrair contagens; o artefato foi removido
após a coleta.

| Execução | Tempo total | Pico de working set | Arquivos | Diretórios | Erros | Itens ignorados |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Inicial | 79,33 s | 4,23 MiB | — | — | 29 | — |
| Repetição com cache do sistema aquecido | 36,85 s | 4,22 MiB | 687.665 | 82.050 | 29 | 6.125 |

O tempo foi medido externamente do início ao fim do processo; o working set
foi amostrado pelo Windows durante a execução. A diferença de tempo entre as
duas passagens mostra efeito importante de cache do filesystem, então estes
valores são uma linha de base desta máquina e deste escopo, não uma promessa
de desempenho geral. Os 29 erros localizados não impediram a conclusão; a
execução terminou com status `ok` e sem cancelamento.

### Fase 7 --- Evolução 1

- [x] Avaliar e implementar paralelismo limitado entre varreduras de disco e Chrome em processos independentes.
- [x] Automatizar via CDP a coleta de `chrome://quota-internals`
- [x] Suporte ao Edge.
- [ ] Implementar agendamento semanal no Windows nas segundas às 12:30.

### Fase 8 --- Evolução 2

- [ ] Criar processo de limpeza do cache do scoop
- [ ] Criar processo de limpeza do cacho do uv
- [ ] Implementar notificações locais.
- [ ] Detecção de crescimento anormal.

### Agendamento no Windows

Permitir que a monitoria seja executada toda semana na segunda-feira às
12:30, usando o Agendador de Tarefas do Windows. A tarefa deverá executar a
CLI do monitor com o arquivo de configuração definido pelo usuário, gerar os
relatórios da execução, persistir o snapshot no SQLite e registrar logs e
erros.

Não é necessário manter um serviço rodando continuamente. A instalação ou a
CLI deverá criar, atualizar e remover a tarefa agendada quando solicitado.

Exemplo conceitual de criação da tarefa:

```text
schtasks /Create /SC WEEKLY /D MON /ST 12:30 /TN "Disk Chrome Monitor" /TR "<caminho-do-monitor> --config <caminho-da-configuracao>"
```

O agendamento deverá permitir configuração futura do horário, mas 12:30 será
o valor padrão. A execução deverá continuar funcionando mesmo quando não
houver uma janela de terminal aberta. O comportamento para o computador estar
desligado ou suspenso deverá ser documentado e configurável quando possível.

## 19. Testes e critérios de aceitação

### Motor Rust

- tamanhos e contagens corretos;
- limites exatos para arquivos grandes/pequenos;
- agregação em ancestrais;
- exclusões;
- não seguir symlinks/reparse points;
- raiz inexistente e raiz arquivo;
- erros de permissão;
- arquivo que desaparece durante a coleta;
- Unicode e caminhos longos;
- progresso e cancelamento.

### Parser quota-internals

Fixtures com campos presentes/ausentes, datas variadas, caracteres
especiais, registros vazios, HTML inválido e formatos distintos. Nunca
inventar valores.

### JSONL

Linhas válidas/inválidas, arquivos vazios, Unicode, múltiplos arquivos,
campos desconhecidos e rastreabilidade `arquivo:linha`.

### Python e relatórios

Configuração, integração, SQLite, comparações, alertas, CSV com BOM,
JSON, HTML com erros, escaping, links relativos e limites de exibição.

### Aceitação da primeira versão

Uma execução deve: 1. analisar pasta do usuário e raízes adicionais; 2.
listar arquivos grandes; 3. identificar pastas com muitos arquivos
pequenos; 4. consultar volumes quando suportado; 5. detectar e analisar
perfis Chrome; 6. processar HTML quota-internals; 7. ler JSONL de
limpeza; 8. persistir snapshots; 9. gerar alertas e comparação básica;
10. gerar CSV, JSON e HTML único; 11. continuar diante de erros
localizados; 12. não modificar dados monitorados; 13. expor resultados
pela API Python.

## 20. Decisões consolidadas

1. Rust será o motor de filesystem e leitura/parsing de arquivos de
    entrada.
2. Python será a camada de aplicação, integração e apresentação.
3. PyO3 + Maturin será a integração inicial.
4. O produto terá um único HTML com áreas separadas para disco e
    Chrome.
5. O CSV completo de arquivos grandes será preservado.
6. O JSON consolidado será a interface de intercâmbio.
7. SQLite armazenará snapshots locais.
8. JSONL de limpeza será importado em modo somente leitura.
9. O comportamento será somente leitura sobre os dados monitorados.
10. Erros parciais não impedirão a geração do relatório.
11. Não será exigido administrador.
12. Otimizações e paralelismo serão orientados por benchmark.

## 21. Decisões confirmadas

- A raiz padrão é a pasta do usuário; outras raízes são aceitas por
  configuração ou `--path`, sem exigir elevação.
- Disco e Chrome aparecem em visões separadas no HTML, sem somar o Chrome
  novamente ao total da raiz.
- SQLite armazena snapshots. O JSON consolidado externo só é gerado quando
  `generate_json` ou `--json` for ativado; JSONL de limpeza é somente leitura.
- A varredura pode ocorrer com o Chrome aberto e aceita falhas pontuais.
- A coleta de quota deve ser automática via CDP; o HTML manual fica apenas
  como fallback.
- A retenção SQLite padrão é de 30 dias e é configurável.
- A primeira entrega é local, sem distribuição prevista.
- Windows é a única plataforma-alvo; não há requisito de portabilidade.
- O dashboard oferece os temas `light` e `dark` pela configuração ou CLI.

## 22. Definição de pronto

A primeira versão estará pronta quando uma execução única conseguir
analisar a pasta do usuário e raízes adicionais, identificar arquivos
grandes e pastas com muitos arquivos pequenos, consultar volumes,
analisar perfis Chrome, interpretar quota-internals, importar JSONL,
registrar snapshots, comparar resultados, gerar alertas, produzir
CSV/JSON e um HTML offline navegável, continuar funcionando diante de
erros e não alterar nenhum dado monitorado.

**Resultado esperado:** ferramenta local de auditoria de armazenamento,
com Rust realizando o trabalho pesado de filesystem e leitura de
arquivos, Python coordenando a aplicação e um dashboard HTML unificado
para explorar o consumo do disco e do Chrome.

## 23. Decisão operacional atual

O software será usado inicialmente apenas no computador local, sem
distribuição de wheels, executáveis ou instalação para terceiros. Como não há
elevação administrativa disponível no ambiente de desenvolvimento, o
toolchain padrão é `stable-x86_64-pc-windows-gnu`, gerenciado por `rustup` e
usando GCC/MinGW. Essa escolha é suficiente para desenvolver e testar o motor
Rust.

O alvo MSVC e o Visual C++ Build Tools ficam adiados até existir necessidade de
distribuição ou de integração nativa que exija esse ecossistema. A decisão é
reversível com `rustup default stable-x86_64-pc-windows-msvc`.
