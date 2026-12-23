# Instruções para agentes

## Versionamento obrigatório

Antes de concluir qualquer alteração funcional, consulte `VERSIONING.md` e
classifique a entrega. Feature incrementa `MINOR`, correção de bug incrementa
`PATCH`, e a conclusão declarada das fases incrementa `MAJOR`. Em mudanças
combinadas, aplique a precedência descrita em `VERSIONING.md`.

Mantenha sincronizados `pyproject.toml`,
`python/disk_chrome_monitor/__init__.py`, `rust/Cargo.toml` e a entrada do
projeto em `rust/Cargo.lock`. Não finalize uma alteração funcional deixando
esses arquivos com versões diferentes ou sem o incremento correspondente.
Mudanças apenas documentais, testes ou refatorações sem mudança funcional não
exigem incremento.

## Recompilação e distribuição Windows

O runtime distribuído para o usuário é um pacote PyInstaller em modo `onedir`;
ele não depende do `.venv` para executar. O ambiente virtual é necessário
somente para recompilar.

Após uma alteração funcional, siga esta sequência na raiz do projeto:

```powershell
\.venv\Scripts\python.exe -m py_compile packaging\disk_monitor_entrypoint.py
\.venv\Scripts\pyinstaller.exe --version
.\packaging\build-windows.ps1
.\dist-portable\disk-monitor\disk-monitor.exe --version
.\packaging\scoop\install-disk-monitor.ps1 -Force
disk-monitor --version
```

O script de build recompila o executável, copia o `config.toml` local para a
distribuição e gera `packaging/scoop/disk-monitor-VERSAO.zip`. O script Scoop
calcula o SHA-256 localmente e cria um manifesto temporário, sem versionar
caminhos absolutos, nomes de usuário ou binários.

Não versionar artefatos gerados (`build/`, `dist-portable/`, `rust/target/`,
`.venv/`, ZIPs, executáveis, DLLs, bancos, logs ou `config.toml`). Versionar os
fontes, testes, documentação, `packaging/disk_monitor_entrypoint.py`,
`packaging/build-windows.ps1` e os templates/scripts Scoop.
