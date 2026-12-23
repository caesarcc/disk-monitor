# Análise de aplicativos com cache na pasta do usuário

## Objetivo

Registrar os principais caches que podem ocupar espaço na conta do Windows, além dos caches do Chrome, Edge, Scoop e `uv`.

## Principais caches a verificar

| Aplicativo/ferramenta | Caminho provável | Controle/inspeção |
|---|---|---|
| `pip` | `%LOCALAPPDATA%\pip\Cache` | `py -m pip cache dir` e `py -m pip cache info` |
| `npm` | `%LOCALAPPDATA%\npm-cache` | `npm config get cache` e `npm cache verify` |
| NuGet/.NET | `%LOCALAPPDATA%\NuGet\v3-cache` e `%USERPROFILE%\.nuget\packages` | `dotnet nuget locals all --list` |
| VS Code | `%APPDATA%\Code\Cache`, `CachedData` e `GPUCache` | Fechar o VS Code antes de medir/remover |
| Hugging Face/Transformers | `%USERPROFILE%\.cache\huggingface` | Variáveis `HF_HOME` e `HF_HUB_CACHE` |
| Playwright | `%LOCALAPPDATA%\ms-playwright` | Variável `PLAYWRIGHT_BROWSERS_PATH` |
| Docker Desktop | `%LOCALAPPDATA%\Docker` | `docker system df` e `docker system prune` |
| JetBrains | `%LOCALAPPDATA%\JetBrains` | Caches por IDE/projeto |
| Teams, Slack, Discord e Spotify | Dentro de `%LOCALAPPDATA%` ou `%APPDATA%` | Procurar `Cache`, `Code Cache`, `GPUCache` e `CacheStorage` |

## Observações da análise do cache do `uv`

O cache do `uv` estava no caminho padrão:

```text
%LOCALAPPDATA%\uv\cache
```

Tamanho observado: aproximadamente **2,36 GiB**.

O maior componente era:

```text
archive-v0 — aproximadamente 1,56 GiB
```

Entre os maiores arquivos estavam `torch_cpu.dll`, `node.exe`, `pyrefly.exe`, `ruff.exe`, bibliotecas do ONNX Runtime e bibliotecas SciPy.

Também foram encontradas várias versões históricas de pacotes relacionados a Python, Node, Ruff, Pyrefly, Torch, ONNX, Hugging Face, Airflow, MCP e LangGraph. Isso pode indicar projetos antigos ou ambientes que não estão mais sendo usados.

## Comando para localizar diretórios de cache

O comando abaixo apenas lista diretórios com nomes típicos de cache; ele não apaga nem altera arquivos:

```powershell
$raiz = "$env:USERPROFILE"

Get-ChildItem $raiz -Directory -Force -Recurse -ErrorAction SilentlyContinue |
  Where-Object {
    $_.Name -match '^(cache|caches|npm-cache|v3-cache|CachedData|GPUCache|CacheStorage)$'
  } |
  Select-Object FullName |
  Sort-Object FullName
```

Essa varredura pode demorar em contas com muitos arquivos.

## Cuidados

- Fechar o aplicativo antes de medir ou limpar seu cache.
- Cache de modelos, navegadores baixados, imagens Docker e pacotes NuGet pode ser grande, mas nem sempre deve ser removido indiscriminadamente.
- O cache do `uv` não possui, aparentemente, um limite automático de tamanho.
- O comando `uv cache prune` remove entradas não utilizadas; `uv cache clean` remove todo o cache.
- Nenhuma limpeza foi executada durante esta análise.
