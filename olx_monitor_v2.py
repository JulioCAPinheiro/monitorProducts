"""
Monitor de precos multi-plataforma: Mercado Livre, OLX, Facebook Marketplace.
Uso:
  python olx_monitor_v2.py              -- roda busca normal
  python olx_monitor_v2.py --setup-fb   -- configura sessao do Facebook
"""
import asyncio
import json
import os
import random
import re
import sqlite3
import sys

import requests

try:
    from playwright.async_api import async_playwright
    PLAYWRIGHT_OK = True
except ImportError:
    PLAYWRIGHT_OK = False

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE_DIR, "monitor.db")
FB_COOKIES_FILE = os.path.join(BASE_DIR, "fb_cookies.json")

USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:125.0) Gecko/20100101 Firefox/125.0",
]


# ── HELPERS ───────────────────────────────────────────────────────

def parse_preco(texto):
    s = texto.replace("R$", "").strip()
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(".", "")
    try:
        return float(s)
    except Exception:
        return None


def titulo_valido(titulo, nome, palavras_excluir=""):
    t = titulo.lower()
    if palavras_excluir:
        for p in palavras_excluir.split(","):
            p = p.strip().lower()
            if p and p in t:
                return False
    for palavra in nome.lower().split():
        if palavra not in t:
            return False
    return True


def salvar(conn, produto_id, titulo, preco, link, fonte):
    try:
        cur = conn.execute(
            "INSERT OR IGNORE INTO oportunidades (produto_id, titulo, preco, link, fonte) VALUES (?, ?, ?, ?, ?)",
            (produto_id, titulo[:200], preco, link, fonte),
        )
        conn.commit()
        return cur.rowcount > 0
    except Exception:
        return False


# ── TELEGRAM ──────────────────────────────────────────────────────

def _cfg(conn, chave, default=""):
    try:
        row = conn.execute("SELECT valor FROM config WHERE chave = ?", (chave,)).fetchone()
        return row[0] if row else default
    except Exception:
        return default


def fmt_brl(v):
    s = f"{float(v):,.2f}"  # 1,400.00
    return "R$ " + s.replace(",", "X").replace(".", ",").replace("X", ".")


def notificar_telegram(novos):
    """Envia um resumo das oportunidades novas para o Telegram, se configurado."""
    if not novos:
        return
    conn = sqlite3.connect(DB)
    token = _cfg(conn, "telegram_token")
    chat_id = _cfg(conn, "telegram_chat_id")
    conn.close()
    if not token or not chat_id:
        return

    n = len(novos)
    linhas = [f"🟢 <b>{n} nova(s) oportunidade(s)!</b>", ""]
    for it in novos[:10]:
        fonte = it.get("fonte", "olx").upper()
        linhas.append(
            f"• <b>{it['titulo'][:70]}</b>\n  {fmt_brl(it['preco'])} · {fonte}\n  {it['link']}"
        )
    if n > 10:
        linhas.append(f"\n… e mais {n - 10} no painel.")
    texto = "\n".join(linhas)

    try:
        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": texto,
                  "parse_mode": "HTML", "disable_web_page_preview": True},
            timeout=20,
        )
        print(f"  [TG] Notificacao enviada ({n} itens)")
    except Exception as e:
        print(f"  [TG] Falha ao notificar: {e}", file=sys.stderr)


# Mapeamento slug-OLX → state_id Mercado Livre
OLX_SLUG_TO_ML_STATE = {
    "acre": "BR-AC", "alagoas": "BR-AL", "amapa": "BR-AP",
    "amazonas": "BR-AM", "bahia": "BR-BA", "ceara": "BR-CE",
    "distrito-federal": "BR-DF", "espirito-santo": "BR-ES",
    "goias": "BR-GO", "maranhao": "BR-MA", "mato-grosso": "BR-MT",
    "mato-grosso-do-sul": "BR-MS", "minas-gerais": "BR-MG",
    "para": "BR-PA", "paraiba": "BR-PB", "parana": "BR-PR",
    "pernambuco": "BR-PE", "piaui": "BR-PI", "rio-de-janeiro": "BR-RJ",
    "rio-grande-do-norte": "BR-RN", "rio-grande-do-sul": "BR-RS",
    "rondonia": "BR-RO", "roraima": "BR-RR", "santa-catarina": "BR-SC",
    "sao-paulo": "BR-SP", "sergipe": "BR-SE", "tocantins": "BR-TO",
}


# ── MERCADO LIVRE (API OFICIAL) ───────────────────────────────────

def buscar_ml(produto_id, nome, preco_alvo, palavras_excluir="", regiao="brasil", novos=None):
    print("  [ML] Consultando API oficial...")
    params = {"q": nome, "limit": 50}
    if regiao and regiao != "brasil":
        ml_state = OLX_SLUG_TO_ML_STATE.get(regiao)
        if ml_state:
            params["state_id"] = ml_state
    try:
        resp = requests.get(
            "https://api.mercadolibre.com/sites/MLB/search",
            params=params,
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        print(f"  [ML] Erro: {e}", file=sys.stderr)
        return 0

    conn = sqlite3.connect(DB)
    encontrados = 0
    for item in data.get("results", []):
        preco = item.get("price", 0)
        titulo = item.get("title", "")
        if preco and preco <= preco_alvo and titulo_valido(titulo, nome, palavras_excluir):
            link = item.get("permalink", "")
            if salvar(conn, produto_id, titulo, preco, link, "mercadolivre"):
                encontrados += 1
                if novos is not None:
                    novos.append({"titulo": titulo, "preco": preco, "link": link, "fonte": "mercadolivre"})
                print(f"  [ML] OK {titulo[:55]} — R$ {preco:.2f}")
    conn.close()
    print(f"  [ML] {encontrados} nova(s)")
    return encontrados


# ── OLX (SCRAPING CAUTELOSO) ──────────────────────────────────────

async def buscar_olx(page, produto_id, nome, preco_alvo, palavras_excluir="", regiao="brasil", novos=None):
    slug = regiao if regiao else "brasil"
    print(f"  [OLX] Acessando ({slug})...")
    query = "+".join(nome.split())
    url = f"https://www.olx.com.br/{slug}?q={query}&sf=1"

    try:
        await page.goto(url, timeout=30000)
        await page.wait_for_timeout(random.randint(3000, 6000))
    except Exception as e:
        print(f"  [OLX] Erro: {e}", file=sys.stderr)
        return 0

    cards = await page.query_selector_all("section.olx-adcard")
    print(f"  [OLX] {len(cards)} anuncios encontrados")

    conn = sqlite3.connect(DB)
    encontrados = 0
    for card in cards:
        try:
            titulo_el = await card.query_selector("h2.olx-adcard__title")
            preco_el = await card.query_selector("h3.olx-adcard__price")
            link_el = await card.query_selector("a.olx-adcard__link")
            if not (titulo_el and preco_el and link_el):
                continue
            titulo = (await titulo_el.inner_text()).strip()
            preco = parse_preco(await preco_el.inner_text())
            link = await link_el.get_attribute("href")
            if preco and preco <= preco_alvo and titulo_valido(titulo, nome, palavras_excluir):
                if salvar(conn, produto_id, titulo, preco, link, "olx"):
                    encontrados += 1
                    if novos is not None:
                        novos.append({"titulo": titulo, "preco": preco, "link": link, "fonte": "olx"})
                    print(f"  [OLX] OK {titulo[:55]} — R$ {preco:.2f}")
        except Exception:
            continue
    conn.close()
    print(f"  [OLX] {encontrados} nova(s)")
    return encontrados


# ── FACEBOOK MARKETPLACE ──────────────────────────────────────────

async def setup_fb_session(playwright):
    """Abre browser visivel para o usuario fazer login e salva os cookies."""
    print("\nAbrindo navegador para login no Facebook...")
    print("Faca login normalmente. O navegador fechara automaticamente apos detectar o login.\n")
    browser = await playwright.chromium.launch(headless=False)
    context = await browser.new_context()
    page = await context.new_page()
    await page.goto("https://www.facebook.com/login")

    # Aguarda login por ate 3 minutos
    for _ in range(180):
        await asyncio.sleep(1)
        cookies = await context.cookies()
        if any(c["name"] == "c_user" for c in cookies):
            print("Login detectado! Salvando sessao...")
            with open(FB_COOKIES_FILE, "w") as f:
                json.dump(cookies, f)
            await browser.close()
            print(f"Sessao salva em {FB_COOKIES_FILE}")
            return True

    print("Timeout: login nao detectado em 3 minutos.", file=sys.stderr)
    await browser.close()
    return False


async def buscar_fb(fb_context, produto_id, nome, preco_alvo, palavras_excluir="", novos=None):
    print("  [FB] Acessando...")
    query = "%20".join(nome.split())
    url = (
        f"https://www.facebook.com/marketplace/search/"
        f"?query={query}&maxPrice={int(preco_alvo)}&exact=false"
    )

    page = await fb_context.new_page()
    try:
        await page.goto(url, timeout=30000)
        await page.wait_for_timeout(random.randint(4000, 7000))
        await page.wait_for_selector("a[href*='/marketplace/item/']", timeout=10000)
    except Exception as e:
        print(f"  [FB] Pagina nao carregou ou sessao expirou: {e}", file=sys.stderr)
        await page.close()
        return 0

    links = await page.query_selector_all("a[href*='/marketplace/item/']")
    print(f"  [FB] {len(links)} anuncios encontrados")

    conn = sqlite3.connect(DB)
    encontrados = 0
    vistos = set()

    for el in links:
        try:
            href = await el.get_attribute("href")
            if not href or href in vistos:
                continue
            vistos.add(href)
            link = "https://www.facebook.com" + href if href.startswith("/") else href
            texto = await el.inner_text()
            linhas = [l.strip() for l in texto.split("\n") if l.strip()]
            if not linhas:
                continue
            titulo = linhas[0]
            preco_match = re.search(r"R\$\s*([\d.,]+)", texto)
            if not preco_match:
                continue
            preco = parse_preco("R$ " + preco_match.group(1))
            if preco and preco <= preco_alvo and titulo_valido(titulo, nome, palavras_excluir):
                if salvar(conn, produto_id, titulo, preco, link, "facebook"):
                    encontrados += 1
                    if novos is not None:
                        novos.append({"titulo": titulo, "preco": preco, "link": link, "fonte": "facebook"})
                    print(f"  [FB] OK {titulo[:55]} — R$ {preco:.2f}")
        except Exception:
            continue

    conn.close()
    await page.close()
    print(f"  [FB] {encontrados} nova(s)")
    return encontrados


# ── MAIN ──────────────────────────────────────────────────────────

def parse_fontes():
    for arg in sys.argv[1:]:
        if arg.startswith("--fontes="):
            return set(arg.split("=", 1)[1].split(","))
    return {"ml", "olx", "fb"}


def parse_regiao():
    for arg in sys.argv[1:]:
        if arg.startswith("--regiao="):
            return arg.split("=", 1)[1].strip() or "brasil"
    return "brasil"


async def main():
    fontes = parse_fontes()
    regiao = parse_regiao()
    print(f"Fontes ativas: {', '.join(sorted(fontes))} | Região: {regiao}")

    conn = sqlite3.connect(DB)
    produtos = conn.execute(
        "SELECT id, nome, preco_alvo, COALESCE(palavras_excluir, '') FROM produtos WHERE ativo=1"
    ).fetchall()
    conn.close()

    if not produtos:
        print("Nenhum produto ativo.")
        print("ENCONTRADAS:0")
        return 0

    total = 0
    novos = []
    usar_olx = "olx" in fontes
    usar_ml  = "ml"  in fontes
    usar_fb  = "fb"  in fontes and os.path.exists(FB_COOKIES_FILE)

    async with async_playwright() as p:
        # Browser OLX
        browser_olx, olx_page = None, None
        if usar_olx:
            browser_olx = await p.chromium.launch(headless=True)
            olx_ctx = await browser_olx.new_context(user_agent=random.choice(USER_AGENTS))
            olx_page = await olx_ctx.new_page()

        # Browser Facebook
        fb_ctx, browser_fb = None, None
        if usar_fb:
            browser_fb = await p.chromium.launch(headless=True)
            fb_ctx = await browser_fb.new_context(user_agent=random.choice(USER_AGENTS))
            with open(FB_COOKIES_FILE) as f:
                await fb_ctx.add_cookies(json.load(f))

        for i, (pid, nome, preco_alvo, palavras_excluir) in enumerate(produtos):
            print(f"\n[{i+1}/{len(produtos)}] {nome}  (alvo: R$ {preco_alvo:.2f})")

            if usar_ml:
                total += buscar_ml(pid, nome, preco_alvo, palavras_excluir, regiao, novos)
            if usar_olx:
                total += await buscar_olx(olx_page, pid, nome, preco_alvo, palavras_excluir, regiao, novos)
            if usar_fb:
                total += await buscar_fb(fb_ctx, pid, nome, preco_alvo, palavras_excluir, novos)

            if i < len(produtos) - 1 and usar_olx:
                delay = random.uniform(15, 30)
                print(f"\n  Aguardando {delay:.0f}s antes do proximo produto...")
                await asyncio.sleep(delay)

        if browser_olx:
            await browser_olx.close()
        if browser_fb:
            await browser_fb.close()

    notificar_telegram(novos)
    print(f"\nENCONTRADAS:{total}")
    return total


if __name__ == "__main__":
    if not PLAYWRIGHT_OK:
        print("ERRO: Playwright nao instalado.", file=sys.stderr)
        print("Execute: pip install playwright && playwright install chromium", file=sys.stderr)
        print("ENCONTRADAS:0")
        sys.exit(1)

    if "--setup-fb" in sys.argv:
        async def _setup():
            async with async_playwright() as p:
                ok = await setup_fb_session(p)
                sys.exit(0 if ok else 1)
        asyncio.run(_setup())
    else:
        asyncio.run(main())
