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
