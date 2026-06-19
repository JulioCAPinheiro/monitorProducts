# 🔎 Monitor OLX — Garimpo de Peças

Sistema de monitoramento de preços para **comprar barato e revender** (peças de PC, consoles, celulares, notebooks, etc.). Você cadastra produtos com um **preço-alvo**, o sistema busca anúncios abaixo desse valor e **te avisa no celular pelo Telegram** quando aparece uma oportunidade — automaticamente, sem você precisar ficar olhando.

> Painel web roda na sua própria máquina (`localhost`). Nada é publicado na internet.

---

## 🧠 Como funciona (visão geral)

```
   Você cadastra          O robô busca a            Achou abaixo do alvo?
   o produto +     ──►    cada X minutos     ──►    Salva no painel +
   preço-alvo             nas fontes                manda alerta no Telegram
```

1. **Cadastro** — você define o que monitorar e o preço máximo que aceita pagar.
2. **Busca** — o sistema varre as fontes procurando anúncios **iguais ou abaixo** do preço-alvo (com filtro de palavras pra ignorar "peça", "defeito", "só a caixa", etc.).
3. **Alerta** — toda oportunidade **nova** aparece no painel e dispara uma mensagem no seu Telegram.
4. **Controle** — você registra compras e vendas e o painel calcula seu lucro e progresso da meta.

A busca pode ser **manual** (botão "Buscar agora") ou **automática** (o robô roda sozinho de tempos em tempos).

---

## 💻 Requisitos

| Item | Detalhe |
|------|---------|
| **Python** | Versão **3.9 ou superior** ([python.org/downloads](https://www.python.org/downloads/)) |
| **Sistema** | Windows, macOS ou Linux |
| **Internet** | Necessária (consulta os sites de anúncios) |
| **Telegram** | Opcional, mas recomendado — é o que te avisa no celular |

No Windows, ao instalar o Python, **marque a caixa "Add Python to PATH"**.

---

## 🚀 Instalação (passo a passo)

Abra o terminal **dentro da pasta do projeto** e siga:

### 1. Confirme o Python
```bash
python --version
```
Deve mostrar `Python 3.9` ou maior. (No Mac/Linux pode ser `python3`.)

### 2. (Recomendado) Crie um ambiente isolado
```bash
python -m venv venv
```
Ative-o:
- **Windows (PowerShell):** `venv\Scripts\Activate.ps1`
- **Windows (CMD):** `venv\Scripts\activate.bat`
- **Mac/Linux:** `source venv/bin/activate`

### 3. Instale as dependências
```bash
pip install -r requirements.txt
```

### 4. Baixe o navegador do Playwright
Necessário para a busca na OLX e no Facebook (eles exigem um navegador real):
```bash
playwright install chromium
```
> Esse passo baixa ~150 MB na primeira vez. É só uma vez por máquina.

### 5. Rode o sistema
```bash
python app.py
```
Você verá:
```
⏱️  Agendador iniciado
🚀 Monitor OLX rodando em http://localhost:5000
```

### 6. Abra no navegador
👉 **http://localhost:5000**

Pra desligar, volte no terminal e aperte **Ctrl + C**.

---

## 🟢 Primeiro uso

1. Abra **http://localhost:5000**.
2. Vá na aba **Monitorados** → clique em **"Carregar lista padrão"** para cadastrar ~50 produtos prontos (GPUs, CPUs, RAM, consoles, iPhones…). Ou clique em **"+ Adicionar"** para cadastrar os seus.
3. Volte no **Dashboard** → escolha as **fontes** (deixe **OLX** ligada) e a **região** → clique em **▶ Buscar agora**.
4. As oportunidades encontradas aparecem no Dashboard e na aba **Oportunidades**.

---

## 📱 Configurar alertas no Telegram (1 minuto)

Assim você é avisado no celular mesmo com o navegador fechado.

1. No Telegram, procure **@BotFather** → mande `/newbot` → siga as instruções → ele te dá um **token** (algo como `123456:ABC-Def...`).
2. Procure **@userinfobot** → ele responde com o seu **Chat ID** (um número).
3. No painel, clique em **⚙ Configurações** (canto inferior esquerdo).
4. Cole o **token** e o **Chat ID** → clique em **Enviar teste**. Deve chegar uma mensagem no seu Telegram. ✅

> ⚠️ Importante: comece uma conversa com o **seu** bot (mande um "oi" pra ele) pelo menos uma vez, senão o Telegram bloqueia o envio.

---

## ⏱️ Monitoramento automático

Para o robô buscar sozinho:

1. Clique em **⚙ Configurações**.
2. Ligue a chave **Monitoramento automático**.
3. Defina o **intervalo** em minutos (ex: `30`).
4. **Salvar**.

Ele vai usar as **fontes e a região selecionadas no Dashboard** e repetir a busca nesse intervalo enquanto `app.py` estiver rodando. O canto inferior esquerdo mostra **AUTOMÁTICO ON** e o horário da próxima busca.

> O sistema só envia alerta de oportunidades **novas** (não repete o que já te mostrou).

---

## 📁 Estrutura do projeto

```
olxMonitoramento/
├── app.py                # Servidor web (Flask) + API + agendador automático
├── olx_monitor_v2.py     # Robô de busca (OLX / Mercado Livre / Facebook) + Telegram
├── templates/
│   └── index.html        # Painel web (interface completa)
├── requirements.txt      # Dependências Python
├── monitor.db            # Banco de dados (criado/atualizado sozinho)
└── README.md             # Este arquivo
```

Arquivos **essenciais** para rodar em outra máquina: `app.py`, `olx_monitor_v2.py`, `templates/index.html` e `requirements.txt`. O resto é opcional.

---

## 🌐 Fontes de busca (status honesto)

| Fonte | Status | Observação |
|-------|--------|------------|
| **OLX** | ✅ Funciona | Fonte principal. Usa navegador (Playwright) com pausas para não ser bloqueado. |
| **Mercado Livre** | ⚠️ Indisponível | A API pública passou a exigir autenticação (retorna erro 403). Hoje não traz resultados. |
| **Facebook Marketplace** | 🔸 Manual | Funciona, mas exige você fazer login uma vez (botão **Configurar FB**). É mais frágil. |

Na prática, **conte com a OLX**. As outras fontes ficam como complemento.

---

## 🗄️ Sobre o banco de dados (`monitor.db`)

- É criado automaticamente na primeira execução, com todas as tabelas.
- Guarda: produtos monitorados, oportunidades, compras/vendas e suas configurações (incluindo o token do Telegram).
- **Quer começar do zero?** Feche o app, apague o `monitor.db` e rode `python app.py` de novo — ele recria um banco vazio.

---

## 🆘 Solução de problemas

**`playwright` não encontrado / erro ao buscar na OLX**
Você esqueceu do passo 4. Rode: `playwright install chromium`.

**`ModuleNotFoundError: No module named 'flask'`**
As dependências não foram instaladas (ou o ambiente virtual não está ativo). Rode `pip install -r requirements.txt`.

**Porta 5000 já está em uso** (comum no **macOS**, onde o AirPlay usa essa porta)
Desligue o "AirPlay Receiver" em Ajustes do Sistema, **ou** mude a porta: no fim do `app.py`, troque `port=5000` por `port=5050` e acesse `http://localhost:5050`.

**O teste do Telegram falha com "Unauthorized" / "chat not found"**
Token ou Chat ID errados, ou você ainda não mandou uma mensagem para o seu bot. Confira os dois e fale com o bot primeiro.

**`python` não é reconhecido (Windows)**
O Python não está no PATH. Reinstale marcando "Add Python to PATH", ou use `py` no lugar de `python`.

---

## 🔒 Segurança e privacidade

- Tudo roda **localmente** na sua máquina — nenhum dado é enviado para servidores externos (exceto as buscas nos próprios sites e a mensagem ao Telegram).
- **Não compartilhe** o `monitor.db` depois de configurar o Telegram: ele contém o **token do seu bot**.
- **Não compartilhe** o `fb_cookies.json` (gerado se você configurar o Facebook): ele contém a **sua sessão de login**.

---

## ⚠️ Limitações conhecidas

- O sistema **sugere** oportunidades pelo título e preço — sempre **confira o anúncio** antes de comprar (estado, golpe, descrição).
- Sites de anúncios mudam seu layout de tempos em tempos; se a busca da OLX parar de trazer resultados, os seletores em `olx_monitor_v2.py` podem precisar de ajuste.
- Use intervalos razoáveis no automático (ex: 20–60 min). Buscas muito frequentes podem fazer a OLX bloquear temporariamente o acesso.
