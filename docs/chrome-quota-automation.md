# Automação da coleta de `quota-internals`

## Estratégia escolhida

O monitor não deve tentar baixar `chrome://quota-internals` por HTTP. A página
é interna do Chrome. A coleta automática será feita por uma sessão autorizada
do Chrome DevTools Protocol (CDP):

1. conectar ao endpoint CDP informado explicitamente pelo usuário em
   `chrome.cdp_url`;
2. criar/selecionar um alvo de página;
3. enviar `Page.navigate` para `chrome://quota-internals`;
4. executar `Runtime.evaluate` para obter `document.documentElement.outerHTML`;
5. salvar o HTML localmente apenas como artefato intermediário;
6. enviar o conteúdo ao mesmo parser Rust já usado pelos relatórios manuais.

O resultado deverá registrar a origem da coleta como `cdp`, `manual`,
`cached/previous` ou `unavailable`. Capturas CDP e fallback manual ficam em
`dados-locais/quota-reports/`, que é ignorada pelo Git; o monitor não altera
esses arquivos depois da coleta.

## Limitações de segurança

O endpoint CDP dá controle amplo sobre a sessão do navegador. A automação
deve exigir configuração explícita e nunca abrir uma porta em uma sessão
existente sem consentimento.

Desde o Chrome 136, os switches tradicionais de remote debugging não são
respeitados para o diretório padrão de dados; eles precisam de um
`--user-data-dir` não padrão. Para uma sessão real já aberta, a alternativa é
o fluxo de remote debugging autorizado pelo próprio Chrome. Para testes
isolados, Chrome for Testing com perfil temporário é preferível.

Referências oficiais:

- [Remote debugging e diretório de dados customizado](https://developer.chrome.com/blog/remote-debugging-port)
- [Configuração de conexão CDP no Windows](https://developer.chrome.com/docs/devtools/agents/get-started/configuration/)
- [Uso de `Page.navigate` e `Runtime.evaluate`](https://developer.chrome.com/docs/automation-and-testing/headless-chrome-shell)

O fallback manual permanece disponível para ambientes em que a política
corporativa, a versão do Chrome ou a ausência de consentimento impeça a
conexão CDP.

`auto_quota_collection = true` permite a tentativa automática, mas o monitor
somente conecta quando `cdp_url` contém um endpoint. Com `cdp_url = ""`, ele
usa diretamente um relatório manual configurado ou o HTML mais recente do
diretório de fallback, sem tentar `127.0.0.1:9222` e sem registrar erro de
conexão. Se um endpoint explícito estiver indisponível, a falha é registrada e
o fallback manual/cache continua sendo usado.

## Teste local com perfil isolado

Para testar somente a coleta CDP sem tocar no perfil principal:

```powershell
$cdpProfile = Join-Path $env:TEMP "disk-monitor-cdp-profile"
Start-Process chrome.exe "--remote-debugging-port=9222 --user-data-dir=`"$cdpProfile`""
disk-chrome-monitor `
  --path ".\fixtures\quota-internals\minimal-anonymized.html" `
  --chrome-cdp-url "http://127.0.0.1:9222" `
  --report-dir ".\relatorios-cdp-teste" `
  --json
```

Esse perfil isolado não representa o armazenamento do Chrome principal; ele
serve para validar a conexão e a captura. Para dados reais, use somente uma
sessão que o usuário tenha autorizado para depuração.
