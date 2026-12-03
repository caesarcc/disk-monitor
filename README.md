# Disk & Chrome Monitor

Auditoria local e somente leitura do consumo de disco e dos perfis do Chrome para Windows. O projeto identifica arquivos grandes, pastas com muitos arquivos pequenos, volumes com pouco espaço livre, perfis Chrome e uso de armazenamento por origem a partir de `chrome://quota-internals`.

Cada execução produz um snapshot consolidado. Opcionalmente, o snapshot é persistido em SQLite e apresentado em um dashboard HTML offline, além de CSV e JSON para análise ou integração.

## O que o monitor faz

- percorre uma ou mais raízes do filesystem sem abrir o conteúdo dos arquivos;
- calcula tamanho e contagem por raiz e diretório;
- lista arquivos acima do limite de tamanho configurado;
- encontra pastas com muitos arquivos pequenos, incluindo descendentes;
- consulta o volume, espaço usado e espaço livre quando disponível;
- detecta perfis `Default`, `Profile 1` etc. no diretório do Chrome;
- detecta perfis `Default`, `Profile 1` etc. no diretório do Microsoft Edge;
- ranqueia os diretórios que mais ocupam espaço em cada perfil;
- lê exports HTML de `chrome://quota-internals`;
- coleta `quota-internals` automaticamente via CDP quando explicitamente configurado e autorizado;
- gera alertas, compara com a execução anterior e mantém histórico SQLite;
- importa arquivos JSONL de histórico de limpeza em modo somente leitura.

O monitor nunca apaga, move, renomeia, compacta ou altera os dados monitorados. Ele pode criar relatórios, logs, capturas de quota e o banco SQLite nas pastas configuradas.

## Arquitetura

```text
CLI / API Python
        |
        v
Orquestração Python
  configuração · CDP · alertas · comparação · SQLite · relatórios
        |
        v
Binding PyO3 (Maturin)
        |
        v
Motor Rust
  walker iterativo · agregações · volumes · perfis Chrome · parser quota
```

O Rust concentra I/O e processamento de filesystem. O módulo Python `disk_chrome_monitor` converte o resultado JSON do binding em dicionários e coordena uma execução completa. Essa separação mantém o contrato do motor independente da apresentação.

| Diretório | Responsabilidade |
| --- | --- |
| `rust/src/scanner` | walker, agregações, exclusões, volumes, erros e cancelamento |
| `rust/src/chrome` | perfis Chrome e parser de quota-internals |
| `rust/src/python.rs` | funções PyO3 expostas ao Python |
| `python/disk_chrome_monitor` | CLI, configuração, CDP, alertas, histórico e relatórios |
| `migrations` | schema SQLite inicial |
| `fixtures` | entradas anonimizadas para testes |
| `examples` | exemplos da API de Chrome |
| `docs` | especificação, contratos e detalhes da automação CDP |

## Requisitos e instalação de desenvolvimento

- Windows (plataforma-alvo atual);
- Python 3.11 ou superior;
- Rust stable e Cargo;
- Maturin 1.7 ou superior;
- GCC/MinGW para o toolchain local atualmente adotado.

Na raiz do projeto:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip maturin
maturin develop
```

O comando `maturin develop` compila o crate Rust e instala o pacote no ambiente virtual. Para executar os testes do motor separadamente:

```powershell
cargo +stable-x86_64-pc-windows-gnu test --manifest-path rust/Cargo.toml
cargo fmt --manifest-path rust/Cargo.toml -- --check
python -m pytest
```

Não há wheels ou executável distribuído neste momento; a execução é local e o binding nativo precisa ser compilado no ambiente.

## Uso rápido

Sem `config.toml`, a CLI usa os defaults e analisa a pasta do usuário. O exemplo abaixo desativa Chrome e gera os dois formatos adicionais:

```powershell
disk-chrome-monitor --path "C:\Users\usuario" --no-chrome --json --csv
```

O comando imprime um resumo JSON com `run_id`, status, duração, quantidade de raízes, perfis, alertas, erros e artefatos. Use `--verbose` para imprimir também os erros detalhados.

Cada raiz de `scan.paths` e a coleta do Chrome rodam em processos independentes e em paralelo. O processo principal combina os resultados e executa alertas, relatórios e persistência SQLite. Enquanto houver tarefas pendentes, o console exibe o spinner com os nomes atuais, como `Aguardando varredura (Disco 01, Disco 02, Chrome).`; uma tarefa concluída desaparece da lista. Cada etapa importante grava eventos com timestamp em `log_dir/disk-chrome-monitor-<run_id>.jsonl`; `--silent` suprime a exibição no console, mas preserva esse log.

Para abortar uma execução em andamento, pressione `Ctrl+C`; a varredura de disco interrompe a leitura no próximo ponto seguro e o resumo final terá `status = "cancelled"`, preservando os dados que já foram coletados. Em integrações, use `--silent` para suprimir as mensagens de etapa e trate o campo `status` do JSON.

Para usar arquivo de configuração, copie o exemplo:

```powershell
Copy-Item config.example.toml config.toml
disk-chrome-monitor --config .\config.toml
```

Precedência dos valores: opções da CLI substituem `config.toml`, que substitui os defaults do código. Caminhos relativos no TOML são resolvidos a partir da pasta do próprio arquivo de configuração.

No Windows, caminhos devem ser strings TOML. A forma mais simples é usar aspas simples, que preservam as barras invertidas:

```toml
paths = ['C:\Users\usuario']
```

Também é possível usar aspas duplas com barras duplicadas: `paths = ["C:\\Users\\usuario"]`.

## Configuração completa

O arquivo de referência está em [`config.example.toml`](config.example.toml). Os nomes abaixo correspondem às seções TOML.

### `[scan]`

| Parâmetro | Default | Descrição |
| --- | ---: | --- |
| `paths` | `[]` | Raízes a analisar. Vazio usa a pasta do usuário. |
| `large_mb` | `200` | Arquivo grande a partir deste valor em MiB. |
| `large_gb` | `0` | Se maior que zero, substitui `large_mb`; usa GiB. |
| `small_limit_kb` | `500` | Arquivo pequeno quando é menor que este valor em KiB. |
| `min_small_files` | `1000` | Mínimo de arquivos pequenos para uma pasta gerar registro. |
| `exclude` | `['.git', 'node_modules', '__pycache__']` | Nomes de diretórios ignorados. |
| `follow_symlinks` | `false` | Reservado: deve permanecer `false` na primeira versão. |

Os limites são binários: 1 MiB = 1024² bytes e 1 GiB = 1024³ bytes. Arquivos grandes são ordenados por tamanho. Arquivos pequenos são agregados na pasta pai e nos ancestrais, diferenciando contagem direta e descendente.

### `[chrome]`

| Parâmetro | Default | Descrição |
| --- | ---: | --- |
| `enabled` | `true` | Ativa a análise de perfis e quota. |
| `user_data_dir` | `""` | Diretório de dados do Chrome; vazio usa detecção padrão. |
| `quota_reports` | `[]` | Um ou mais HTMLs exportados de `chrome://quota-internals`. |
| `origin_warning_mb` | `500` | Alerta para origem com uso a partir deste valor. |
| `origin_inactive_mb` | `0` | Só permite o alerta de inatividade para origens com uso a partir deste valor em MiB. `0` não aplica filtro de tamanho. |
| `origin_inactive_days` | `90` | Alerta para origem sem acesso nesse período. |
| `profile_warning_gb` | `5` | Alerta de nível `warning` para o perfil. |
| `profile_critical_gb` | `10` | Alerta de nível `critical` para o perfil. |
| `auto_quota_collection` | `true` | Tenta coletar quota via CDP. |
| `cdp_url` | `""` | Endpoint HTTP CDP, por exemplo `http://127.0.0.1:9222`. |
| `quota_fallback_dir` | `./dados-locais/quota-reports` | Pasta para capturas CDP e fallback HTML. |

A coleta automática não inicia o Chrome nem abre uma porta. Ela só conecta quando `cdp_url` contém um endpoint explicitamente informado e autorizado. Se `cdp_url = ""`, a tentativa CDP é ignorada e o monitor procura relatórios explícitos e depois o HTML mais recente em `quota_fallback_dir`; se nenhum existir, a fonte fica `unavailable`. Isso evita uma tentativa implícita em `127.0.0.1:9222` quando não há Chrome com depuração remota ativo.

Para preparar um fallback manual, salve o export como `dados-locais/quota-reports/Quota Internals.html`. Detalhes e cuidados do CDP estão em [`docs/chrome-quota-automation.md`](docs/chrome-quota-automation.md).

### `[edge]`

| Parâmetro | Default | Descrição |
| --- | ---: | --- |
| `enabled` | `false` | Ativa a análise dos perfis do Microsoft Edge. |
| `user_data_dir` | `""` | Diretório de dados do Edge; vazio usa a detecção padrão. |

No Windows, o diretório padrão é `%LOCALAPPDATA%\Microsoft\Edge\User Data`. O
monitor identifica `Default`, `Profile 1` e outros perfis reconhecidos, mede o
tamanho dos diretórios e registra `atime` e `mtime` do diretório `Cache` quando
o filesystem fornece esses metadados. Esses timestamps são do filesystem e
não representam a última visita a um site específico.

### `[output]`

| Parâmetro | Default | Descrição |
| --- | ---: | --- |
| `report_dir` | `./relatorios` | Pasta dos artefatos gerados. |
| `log_dir` | `./logs` | Pasta dos logs JSONL de execução e, por default, dos JSONL de limpeza importados. |
| `html_top` | `100` | Máximo exibido por tabela no HTML; `0` exibe todos. |
| `history_top` | `30` | Quantidade de execuções recentes no dashboard. |
| `generate_csv` | `false` | Gera CSV com todos os arquivos grandes. |
| `generate_json` | `false` | Gera o snapshot JSON consolidado. |
| `generate_html` | `true` | Gera dashboard HTML autocontido e offline. |
| `theme` | `"light"` | Tema do dashboard: `light` ou `dark`. |

O CSV usa UTF-8 com BOM e contém nome, tamanho em GiB, data de modificação, pasta e caminho completo. O limite `html_top` afeta apenas a apresentação, não a coleta nem o CSV.

### `[history]` e `[privacy]`

| Parâmetro | Default | Descrição |
| --- | ---: | --- |
| `history.enabled` | `true` | Persiste snapshots e habilita comparação com a execução anterior. |
| `history.database` | `./data/monitor.db` | Banco SQLite local. |
| `history.read_cleanup_jsonl` | `true` | Lê JSONL de limpeza sem modificá-lo. |
| `history.cleanup_dir` | `./logs` | Pasta pesquisada por arquivos `*.jsonl`. |
| `history.retention_days` | `30` | Remove snapshots SQLite mais antigos que o período. |
| `privacy.mask_user_name_in_html` | `false` | Substitui o nome do usuário por `<usuario>` somente no HTML. |

O histórico registra snapshots de raízes, diretórios, perfis, origens, erros e alertas. Desative-o com `history.enabled = false` ou `--no-history`.

## Opções da CLI

Todas as opções abaixo sobrescrevem o TOML durante a execução:

```text
--config PATH                    arquivo TOML
--path PATH                      raiz; pode ser repetido
--large-mb N                     limite de arquivo grande em MiB
--large-gb N                     limite de arquivo grande em GiB
--small-limit-kb N               limite de arquivo pequeno em KiB
--min-small-files N              quantidade mínima de arquivos pequenos
--exclude NAME                   diretório excluído; pode ser repetido
--[no-]chrome                    ativa/desativa a análise Chrome
--[no-]edge                      ativa/desativa a análise Edge
--chrome-user-data-dir PATH      diretório User Data
--edge-user-data-dir PATH        diretório User Data do Edge
--quota-report PATH              HTML quota-internals; pode ser repetido
--origin-inactive-mb N           tamanho mínimo para alerta de inatividade
--origin-inactive-days N         idade mínima para alerta de inatividade
--chrome-cdp-url URL             endpoint CDP HTTP
--quota-fallback-dir PATH        diretório de fallback quota
--[no-]quota-auto                ativa/desativa coleta automática CDP
--report-dir PATH                saída dos relatórios
--log-dir PATH                   diretório de logs/JSONL
--database PATH                  banco SQLite
--[no-]csv                       gera/não gera CSV
--[no-]json                      gera/não gera JSON
--[no-]html                      gera/não gera HTML
--theme light|dark               tema do dashboard
--html-top N                     limite de linhas exibidas no HTML
--top N                          quantidade de execuções no histórico
--no-history                     não lê nem grava histórico SQLite
--verbose                        exibe erros detalhados após o resumo
--silent                         suprime progresso; mantém o resumo JSON
--version                        exibe a versão
```

Exemplo com múltiplas raízes e relatório manual:

```powershell
disk-chrome-monitor `
  --path "C:\Users\usuario" `
  --path "D:\Projetos" `
  --quota-report ".\dados-locais\quota-reports\Quota Internals.html" `
  --report-dir ".\relatorios\auditoria" `
  --json --csv --theme dark --verbose
```

## API Python

Depois de executar `maturin develop`, o pacote expõe duas funções de baixo nível. Elas retornam dicionários Python e não geram relatórios por conta própria:

```python
from disk_chrome_monitor import scan_chrome, scan_roots

disco = scan_roots(
    paths=[r"C:\Users\usuario"],
    large_file_threshold_bytes=300 * 1024**2,
    small_file_threshold_bytes=100 * 1024,
    min_small_files=1000,
    exclude_directory_names=[".git", "node_modules"],
)

chrome = scan_chrome(
    user_data_dir=r"C:\Users\usuario\AppData\Local\Google\Chrome\User Data",
    quota_reports=[r"C:\tmp\Quota Internals.html"],
)

from disk_chrome_monitor import scan_edge

edge = scan_edge(user_data_dir=r"C:\Users\usuario\AppData\Local\Microsoft\Edge\User Data")
```

`scan_roots(paths=None)` usa a pasta do usuário. `follow_symlinks=True` não é aceito na versão atual. A API não modifica os arquivos e registra falhas locais no resultado em vez de interromper toda a varredura.

Para uma execução completa com configuração, histórico e artefatos, use a CLI ou chame `run_monitor` com um `MonitorConfig`:

```python
from disk_chrome_monitor.application import run_monitor
from disk_chrome_monitor.config import load_config

payload = run_monitor(load_config("config.toml"))
print(payload["artifacts"])
```

## Artefatos e contrato de saída

| Bloco | Conteúdo |
| --- | --- |
| `execution` | identificador, horários, duração, versões, plataforma e configuração efetiva |
| `disk` | raízes, volumes, diretórios, arquivos grandes, pastas de arquivos pequenos e erros |
| `chrome` | User Data, perfis, diretórios, quota reports, origem da coleta e erros |
| `edge` | User Data, perfis, diretórios, tamanho e timestamps de filesystem do cache |
| `cleanup_history` | JSONL válido, arquivos lidos e linhas inválidas |
| `comparison` | variação em relação ao snapshot anterior |
| `history` | execuções recentes |
| `alerts` | níveis `info`, `review`, `warning` e `critical` |
| `errors` | erros normalizados por componente |
| `artifacts` | nomes dos arquivos produzidos na pasta de relatórios |

O contrato inicial do motor está documentado em [`docs/contratos-fase-0.md`](docs/contratos-fase-0.md). A especificação ampla está em [`docs/disk-chrome-monitor-especificacao.md`](docs/disk-chrome-monitor-especificacao.md).

## Alertas e limitações importantes

São gerados alertas quando:

- um volume fica abaixo de 25% livre (`warning`) ou 15% (`critical`);
- um perfil Chrome atinge os limites de tamanho configurados;
- um diretório interno do perfil supera 1 GiB;
- uma origem supera `origin_warning_mb`;
- uma origem não é acessada há `origin_inactive_days`;
- uma pasta contém muitos arquivos pequenos.

O tamanho de um perfil Chrome não é igual ao uso por origem: o perfil também inclui cache, extensões, configurações e dados de sessão. Datas ausentes no HTML de quota não são inventadas. Erros de permissão, arquivos que somem durante a coleta e raízes inválidas são registrados e não devem impedir as outras raízes.

O alerta `chrome_origin_inactive` só é criado quando a origem também atinge `origin_inactive_mb` e está sem acesso há `origin_inactive_days`. No dashboard HTML, a tabela de alertas possui filtros independentes por nível e regra. A listagem de pastas com muitos arquivos pequenos considera somente arquivos diretamente contidos na pasta; pastas ancestrais não são repetidas por causa dos descendentes.

O projeto é atualmente Windows-first, local e sem privilégios administrativos. A compatibilidade com Linux/macOS e a distribuição de wheels/executáveis ainda não fazem parte da entrega atual.

## Versionamento

Features incrementam `MINOR`, correções de bugs incrementam `PATCH` e a
conclusão declarada das fases atuais incrementa `MAJOR`. A política completa e
o checklist de sincronização estão em [`VERSIONING.md`](VERSIONING.md).

## Desenvolvimento e referências

- [`config.example.toml`](config.example.toml) — configuração completa de exemplo;
- [`examples/phase3_chrome.py`](examples/phase3_chrome.py) — API de análise Chrome;
- [`examples/phase3_chrome.ps1`](examples/phase3_chrome.ps1) — wrapper PowerShell;
- [`docs/chrome-quota-automation.md`](docs/chrome-quota-automation.md) — CDP e fallback;
- [`docs/contratos-fase-0.md`](docs/contratos-fase-0.md) — contrato Rust/Python;
- [`docs/disk-chrome-monitor-especificacao.md`](docs/disk-chrome-monitor-especificacao.md) — especificação do produto.

Licença do crate Rust: MIT.
