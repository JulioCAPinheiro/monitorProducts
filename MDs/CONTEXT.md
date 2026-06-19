# Monitor OLX — Contexto do Projeto

## Objetivo

Sistema de monitoramento de preços na OLX para **compra e venda de peças de computador**.

- **Meta:** R$ 3.000/mês de lucro líquido como renda extra
- **Estratégia:** Comprar peças abaixo do preço de mercado e revender com margem

---

## Stack

| Camada | Tecnologia |
|--------|-----------|
| Scraping | Python + Playwright |
| Backend | Flask (porta 5000) |
| Frontend | HTML / CSS / JS puro |
| Banco | SQLite (`monitor.db`) |

---

## Estrutura do Projeto

```
olx-monitor/
├── app.py                # Backend Flask com todas as rotas API
├── monitor.db            # Banco SQLite (gerado automaticamente)
├── olx_monitor_v2.py     # Script de scraping da OLX
└── templates/
    └── index.html        # Interface completa
```

---

## O que já está funcionando

### Scraping (`olx_monitor_v2.py`)
- Acessa a OLX via Playwright em modo headless
- Seletores corretos mapeados a partir do HTML real:
  - Container: `section.olx-adcard`
  - Título: `h2.olx-adcard__title`
  - Preço: `h3.olx-adcard__price`
  - Link: `a.olx-adcard__link`
- Compara preço encontrado com preço-alvo cadastrado
- Salva resultados no SQLite

### Interface Web (`templates/index.html`)
Quatro seções completas:

1. **Dashboard** — Estatísticas gerais + barra de progresso da meta R$ 3.000
2. **Monitorados** — Cadastro de produtos com nome e preço-alvo
3. **Oportunidades** — Lista de anúncios encontrados abaixo do preço-alvo
4. **Compras & Vendas** — Registro de operações com cálculo de lucro automático

### API REST (`app.py`)

| Método | Rota | Descrição |
|--------|------|-----------|
| GET | `/api/produtos` | Lista produtos monitorados |
| POST | `/api/produtos` | Adiciona produto |
| DELETE | `/api/produtos/<id>` | Remove produto |
| POST | `/api/produtos/<id>/toggle` | Ativa/pausa produto |
| GET | `/api/oportunidades` | Lista oportunidades encontradas |
| POST | `/api/oportunidades` | Salva oportunidade |
| GET | `/api/compras` | Lista compras/vendas |
| POST | `/api/compras` | Registra compra |
| POST | `/api/compras/<id>/vender` | Registra venda |
| DELETE | `/api/compras/<id>` | Remove registro |
| GET | `/api/dashboard` | Retorna métricas gerais |

---

## Próximos Passos

- [ ] Integrar o scraping com a interface (botão "Buscar agora" no browser)
- [ ] Sistema de alertas quando oportunidade é encontrada
- [ ] Agendamento automático das buscas (scheduler/cron)
- [ ] Notificação por WhatsApp ou e-mail ao detectar oportunidade

---

> **Continue o desenvolvimento a partir daqui.**
