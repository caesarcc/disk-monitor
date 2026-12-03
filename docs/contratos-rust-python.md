# Contratos entre Rust e Python

Este documento fixa a fronteira entre o motor Rust e a aplicação Python.
O contrato usa inteiros para tamanhos e contagens, caminhos Unicode como
strings e timestamps Unix em segundos. Campos de data ausentes permanecem
`null`; o motor não infere datas.

## Entrada do motor

```json
{
  "paths": ["C:\\Users\\usuario"],
  "large_file_threshold_bytes": 209715200,
  "small_file_threshold_bytes": 512000,
  "min_small_files": 1000,
  "exclude_directory_names": [".git", "node_modules", "__pycache__"],
  "follow_symlinks": false
}
```

`paths` pode conter arquivos e diretórios. A aplicação resolve uma lista
vazia para `Path.home()` antes da chamada. `follow_symlinks` é mantido falso
na primeira versão; links simbólicos, junctions e outros reparse points são
ignorados e contabilizados.

## Saída do motor

```json
{
  "roots": [
    {
      "root_path": "C:\\Users\\usuario",
      "root_kind": "directory",
      "bytes_total": 123,
      "files_count": 4,
      "directories_count": 2,
      "large_files": [],
      "directories": [],
      "small_file_folders": [],
      "volume": null,
      "errors": [],
      "ignored_items": 0
    }
  ],
  "errors": [],
  "cancelled": false
}
```

### Registros

- `FileRecord`: `path`, `name`, `parent`, `size_bytes`, `mtime_unix`,
  `atime_unix` e `is_large`.
- `DirectoryRecord`: `path`, `bytes_total`, `file_count`,
  `direct_file_count`, `directory_count`, `small_file_count`,
  `direct_small_file_count`, `small_bytes` e `direct_small_bytes`.
- `SmallFileFolder`: `path`, `small_file_count`, `small_bytes`,
  `direct_small_file_count` e `direct_small_bytes`.
- `VolumeInfo`: `path`, `total_bytes`, `free_bytes`, `used_bytes`,
  `free_percent` e `used_percent`.
- `ScanError`: `path`, `operation`, `kind` e `message`.

Os campos `file_count`, `directory_count`, `small_file_count` e
`small_bytes` representam a árvore inteira sob o diretório. Os campos
prefixados por `direct_` representam somente os filhos imediatos. Um
diretório só entra em `small_file_folders` quando
`small_file_count >= min_small_files`.

## Progresso e cancelamento

O callback do motor recebe eventos `root_started`, `root_finished`,
`item_seen`, `directory_seen` e `item_ignored`. Se o callback
retornar `false`, a varredura encerra no próximo ponto seguro e devolve
`cancelled: true`; nenhum dado monitorado é alterado.

## Export de quota-internals analisado

O arquivo real fornecido foi usado apenas para descobrir o contrato. Ele
possui 437 linhas de armazenamento, com a tabela de uso contendo as colunas
`Storage Key`, `Bucket`, `Usage (B)`, `Use Count`, `Last Accessed` e
`Last Modified`. O fixture versionado é anonimizado e reduzido; não contém
domínios, extensões ou caminhos pessoais do arquivo original.

O parser futuro deverá aceitar os nomes dessas colunas, tratar espaços e
entidades HTML, converter unidades binárias exibidas (`B`, `KB`, `MB`, `GB`)
e preservar valores não interpretados como contagem de registros ignorados.
Datas devem ser parseadas apenas quando reconhecidas; em caso contrário,
ficam ausentes e o registro permanece utilizável.

## Contrato Chrome da Fase 3

A API Python expõe `scan_chrome(user_data_dir=None, quota_reports=[])` e
`scan_edge(user_data_dir=None)`. O resultado do Edge usa o mesmo formato de
perfis e diretórios do Chrome, com `browser = "edge"`; os registros de
diretório incluem `last_accessed_unix` e `last_modified_unix` quando o
filesystem fornece esses metadados.
Quando `user_data_dir` é omitido, o motor tenta o diretório padrão da
plataforma. No Windows, isso é `%LOCALAPPDATA%\\Google\\Chrome\\User Data`.

```json
{
  "user_data_dir": "C:\\Users\\usuario\\AppData\\Local\\Google\\Chrome\\User Data",
  "profiles": [
    {
      "name": "Default",
      "path": "...\\Default",
      "bytes_total": 123,
      "files_count": 4,
      "directories_count": 3,
      "collected_at_unix": 1796200000,
      "directories": [
        {
          "relative_path": "Cache",
          "path": "...\\Default\\Cache",
          "bytes_total": 80,
          "files_count": 2,
          "directories_count": 1,
          "category": "Cache"
        }
      ],
      "errors": []
    }
  ],
  "quota_reports": [
    {
      "path": "Quota Internals.html",
      "origins": [
        {
          "origin": "https://example.invalid/",
          "usage_bytes": 1572864,
          "last_accessed_unix": 1768490430,
          "last_modified_unix": null,
          "storage_type": "_default",
          "bucket": "_default",
          "use_count": 7,
          "source_report": "Quota Internals.html"
        }
      ],
      "records_seen": 1,
      "unparsed_records": 0,
      "errors": []
    }
  ],
  "errors": []
}
```

Perfis reconhecidos na primeira versão são `Default` e `Profile N`. O
ranking de diretórios considera somente os diretórios imediatos do perfil,
evitando dupla contagem entre pais e descendentes. `category` identifica os
diretórios de interesse conhecidos, como `Cache`, `IndexedDB` e `Storage`;
outros diretórios permanecem com valor nulo.

