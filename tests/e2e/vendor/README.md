# Cópias locais dos assets de CDN (somente testes)

Os templates carregam estes arquivos de CDNs públicas. Nas jornadas E2E, as requisições a
essas URLs são atendidas com as cópias abaixo (ver `CDN_LOCAL` em `tests/e2e/conftest.py`),
para que a suíte não dependa de rede. As versões são as mesmas dos templates; ao mudar a
versão num template, atualize o arquivo e o mapeamento.

| Arquivo | Origem (pacote npm) | URL substituída | Licença |
|---|---|---|---|
| `bootstrap.min.css` | `bootstrap@5.3.0` (`dist/css/`) | `cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/css/bootstrap.min.css` | MIT |
| `bootstrap.bundle.min.js` | `bootstrap@5.3.0` (`dist/js/`) | `cdn.jsdelivr.net/npm/bootstrap@5.3.0/dist/js/bootstrap.bundle.min.js` | MIT |
| `jquery.min.js` | `jquery@3.7.1` (`dist/`) | `code.jquery.com/jquery-3.7.1.min.js` | MIT |
| `jquery.mask.min.js` | `jquery-mask-plugin@1.14.16` (`dist/`) | `cdnjs.cloudflare.com/ajax/libs/jquery.mask/1.14.16/jquery.mask.min.js` | MIT |

`bootstrap-icons.css` é respondido vazio (só ícones). Qualquer outro host externo é bloqueado.
Os arquivos estão exatamente como publicados nos pacotes, sem modificação.
