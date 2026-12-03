# Política de versionamento

Este projeto usa versões no formato `MAJOR.MINOR.PATCH`, seguindo uma regra
operacional baseada no tipo de mudança entregue.

| Tipo de mudança | Incremento | Exemplo |
| --- | --- | --- |
| Nova funcionalidade | `MINOR` | `0.1.0` → `0.2.0` |
| Correção de bug sem nova funcionalidade | `PATCH` | `0.2.0` → `0.2.1` |
| Conclusão das fases atuais do projeto | `MAJOR` | `0.2.1` → `1.0.0` |

## Regras

1. Uma feature nova incrementa somente o número `MINOR` e zera `PATCH`.
2. Uma correção de bug incrementa somente `PATCH`.
3. Quando o responsável declarar concluídas as fases atuais, a versão sobe
   para o próximo `MAJOR`, zerando `MINOR` e `PATCH`.
4. Se uma mudança for simultaneamente feature e correção, ela é tratada como
   feature e incrementa `MINOR`.
5. A declaração de conclusão das fases tem prioridade: ela gera o incremento
   `MAJOR` mesmo que a última entrega também contenha features ou correções.
6. Documentação, testes e refatorações sem alteração funcional não exigem
   incremento; podem ser incluídos no próximo release correspondente.

## Arquivos que devem permanecer sincronizados

Ao preparar um release, atualizar a mesma versão nestes locais:

- `pyproject.toml`, campo `[project].version`;
- `python/disk_chrome_monitor/__init__.py`, campo `__version__`;
- `rust/Cargo.toml`, campo `[package].version`;
- `rust/Cargo.lock`, entrada de `disk-chrome-monitor-engine`.

Depois, validar a instalação e a versão exposta pela CLI:

```powershell
python -m maturin develop --release
disk-chrome-monitor --version
```

O número exibido pela CLI deve ser igual ao número do release registrado nos
arquivos acima.

## Exemplos

- Adicionar suporte a um novo formato de relatório: `0.1.0` → `0.2.0`.
- Corrigir um cálculo incorreto de tamanho: `0.2.0` → `0.2.1`.
- Receber a confirmação de que as fases atuais foram concluídas: `0.2.1` →
  `1.0.0`.
