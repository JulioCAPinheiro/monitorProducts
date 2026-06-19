from flask import Flask, jsonify, request, render_template
import sqlite3
import json
import os
import re
import subprocess
import sys
import threading
import time
import requests
from datetime import datetime, timedelta

app = Flask(__name__)

DB = "monitor.db"

FB_COOKIES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fb_cookies.json")
SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "olx_monitor_v2.py")

_busca_status = {
    "rodando": False,
    "ultima_busca": None,
    "encontradas": 0,
    "erro": None,
    "cancelado": False,
    "regiao": "brasil",
}
_busca_processo = None

_fb_setup_status = {
    "rodando": False,
    "erro": None,
}

# Estado do agendador (monitoramento automático)
_sched = {
    "last_run": None,
    "next_run": None,
    "ativo": False,
    "thread_iniciada": False,
}

def get_db():
    conn = sqlite3.connect(DB)
    conn.row_factory = sqlite3.Row
    return conn

def init_db():
    conn = get_db()
    c = conn.cursor()
    c.execute("""
        CREATE TABLE IF NOT EXISTS produtos (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            nome TEXT NOT NULL,
            preco_alvo REAL NOT NULL,
            ativo INTEGER DEFAULT 1,
            criado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS oportunidades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            produto_id INTEGER,
            titulo TEXT,
            preco REAL,
            link TEXT UNIQUE,
            fonte TEXT DEFAULT 'olx',
            encontrado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(produto_id) REFERENCES produtos(id)
        )
    """)
    # Migrações: adiciona colunas em bancos existentes
    try:
        c.execute("ALTER TABLE oportunidades ADD COLUMN fonte TEXT DEFAULT 'olx'")
    except Exception:
        pass
    try:
        c.execute("ALTER TABLE produtos ADD COLUMN palavras_excluir TEXT DEFAULT ''")
    except Exception:
        pass
    c.execute("""
        CREATE TABLE IF NOT EXISTS compras (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            titulo TEXT NOT NULL,
            preco_compra REAL NOT NULL,
            preco_venda REAL,
            status TEXT DEFAULT 'comprado',
            observacao TEXT,
            comprado_em TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            vendido_em TIMESTAMP
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS config (
            chave TEXT PRIMARY KEY,
            valor TEXT
        )
    """)
    conn.commit()
    conn.close()


def get_config(chave, default=""):
    conn = get_db()
    row = conn.execute("SELECT valor FROM config WHERE chave = ?", (chave,)).fetchone()
    conn.close()
    return row["valor"] if row else default


def set_config(chave, valor):
    conn = get_db()
    conn.execute(
        "INSERT INTO config (chave, valor) VALUES (?, ?) "
        "ON CONFLICT(chave) DO UPDATE SET valor = excluded.valor",
        (chave, str(valor)),
    )
    conn.commit()
    conn.close()

# ── PRODUTOS ──────────────────────────────────────────────────────
@app.route("/api/produtos", methods=["GET"])
def listar_produtos():
    conn = get_db()
    produtos = conn.execute("SELECT * FROM produtos ORDER BY criado_em DESC").fetchall()
    conn.close()
    return jsonify([dict(p) for p in produtos])

@app.route("/api/produtos", methods=["POST"])
def criar_produto():
    data = request.json
    conn = get_db()
    conn.execute("INSERT INTO produtos (nome, preco_alvo, palavras_excluir) VALUES (?, ?, ?)",
                 (data["nome"], data["preco_alvo"], data.get("palavras_excluir", "")))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/produtos/<int:id>", methods=["PUT"])
def editar_produto(id):
    data = request.json
    conn = get_db()
    conn.execute("UPDATE produtos SET nome = ?, preco_alvo = ?, palavras_excluir = ? WHERE id = ?",
                 (data["nome"], data["preco_alvo"], data.get("palavras_excluir", ""), id))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/produtos/<int:id>", methods=["DELETE"])
def deletar_produto(id):
    conn = get_db()
    conn.execute("DELETE FROM produtos WHERE id = ?", (id,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/produtos/<int:id>/toggle", methods=["POST"])
def toggle_produto(id):
    conn = get_db()
    conn.execute("UPDATE produtos SET ativo = NOT ativo WHERE id = ?", (id,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

# ── OPORTUNIDADES ─────────────────────────────────────────────────
@app.route("/api/oportunidades", methods=["GET"])
def listar_oportunidades():
    conn = get_db()
    rows = conn.execute("""
        SELECT o.*, p.nome as produto_nome, p.preco_alvo
        FROM oportunidades o
        JOIN produtos p ON o.produto_id = p.id
        ORDER BY o.encontrado_em DESC
        LIMIT 100
    """).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route("/api/oportunidades", methods=["DELETE"])
def limpar_oportunidades():
    conn = get_db()
    conn.execute("DELETE FROM oportunidades")
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/oportunidades/<int:id>", methods=["DELETE"])
def deletar_oportunidade(id):
    conn = get_db()
    conn.execute("DELETE FROM oportunidades WHERE id = ?", (id,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/oportunidades", methods=["POST"])
def salvar_oportunidade():
    data = request.json
    conn = get_db()
    try:
        conn.execute("""
            INSERT OR IGNORE INTO oportunidades (produto_id, titulo, preco, link)
            VALUES (?, ?, ?, ?)
        """, (data["produto_id"], data["titulo"], data["preco"], data["link"]))
        conn.commit()
    except:
        pass
    conn.close()
    return jsonify({"ok": True})

# ── COMPRAS / VENDAS ──────────────────────────────────────────────
@app.route("/api/compras", methods=["GET"])
def listar_compras():
    conn = get_db()
    rows = conn.execute("SELECT * FROM compras ORDER BY comprado_em DESC").fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])

@app.route("/api/compras", methods=["POST"])
def registrar_compra():
    data = request.json
    conn = get_db()
    conn.execute("""
        INSERT INTO compras (titulo, preco_compra, observacao)
        VALUES (?, ?, ?)
    """, (data["titulo"], data["preco_compra"], data.get("observacao", "")))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/compras/<int:id>/vender", methods=["POST"])
def registrar_venda(id):
    data = request.json
    conn = get_db()
    conn.execute("""
        UPDATE compras
        SET preco_venda = ?, status = 'vendido', vendido_em = CURRENT_TIMESTAMP
        WHERE id = ?
    """, (data["preco_venda"], id))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

@app.route("/api/compras/<int:id>", methods=["DELETE"])
def deletar_compra(id):
    conn = get_db()
    conn.execute("DELETE FROM compras WHERE id = ?", (id,))
    conn.commit()
    conn.close()
    return jsonify({"ok": True})

# ── DASHBOARD ─────────────────────────────────────────────────────
@app.route("/api/dashboard", methods=["GET"])
def dashboard():
    conn = get_db()
    total_produtos = conn.execute("SELECT COUNT(*) FROM produtos WHERE ativo=1").fetchone()[0]
    total_oportunidades = conn.execute("SELECT COUNT(*) FROM oportunidades").fetchone()[0]
    em_estoque = conn.execute("SELECT COUNT(*) FROM compras WHERE status='comprado'").fetchone()[0]
    lucro_total = conn.execute("""
        SELECT COALESCE(SUM(preco_venda - preco_compra), 0)
        FROM compras WHERE status='vendido'
    """).fetchone()[0]
    investido = conn.execute("""
        SELECT COALESCE(SUM(preco_compra), 0)
        FROM compras WHERE status='comprado'
    """).fetchone()[0]
    conn.close()
    return jsonify({
        "total_produtos": total_produtos,
        "total_oportunidades": total_oportunidades,
        "em_estoque": em_estoque,
        "lucro_total": round(lucro_total, 2),
        "investido": round(investido, 2),
        "meta": 3000
    })

# ── SEED ──────────────────────────────────────────────────────────
@app.route("/api/seed", methods=["POST"])
def seed_produtos():
    # (nome, preco_alvo, palavras_excluir)
    produtos = [
        # ── PLACAS DE VÍDEO ───────────────────────────────────────────
        ("RTX 3060 12GB",        1200, "caixa, cabo, suporte, cooler, ventoinha, peça, manutenção"),
        ("RTX 3060 Ti",          1500, "caixa, cabo, suporte, cooler, ventoinha, peça, manutenção"),
        ("RTX 3070",             1900, "caixa, cabo, suporte, cooler, ventoinha, peça, manutenção"),
        ("RTX 3070 Ti",          2300, "caixa, cabo, suporte, cooler, ventoinha, peça, manutenção"),
        ("RTX 3080 10GB",        2800, "caixa, cabo, suporte, cooler, ventoinha, peça, manutenção"),
        ("RTX 4060",             1700, "caixa, cabo, suporte, cooler, ventoinha, peça, manutenção"),
        ("RTX 4060 Ti",          2300, "caixa, cabo, suporte, cooler, ventoinha, peça, manutenção"),
        ("RTX 4070",             3000, "caixa, cabo, suporte, cooler, ventoinha, peça, manutenção"),
        ("RX 6600 XT",           1000, "caixa, cabo, suporte, cooler, ventoinha, peça, manutenção"),
        ("RX 6700 XT",           1400, "caixa, cabo, suporte, cooler, ventoinha, peça, manutenção"),
        ("RX 7600",              1500, "caixa, cabo, suporte, cooler, ventoinha, peça, manutenção"),
        # ── PROCESSADORES ─────────────────────────────────────────────
        ("Ryzen 5 5600",          500, "cooler, pasta, caixa, peça, defeito"),
        ("Ryzen 5 5600X",         580, "cooler, pasta, caixa, peça, defeito"),
        ("Ryzen 7 5700X",         750, "cooler, pasta, caixa, peça, defeito"),
        ("Ryzen 7 5800X",         900, "cooler, pasta, caixa, peça, defeito"),
        ("Ryzen 9 5900X",        1400, "cooler, pasta, caixa, peça, defeito"),
        ("Core i5-12400F",        650, "cooler, pasta, caixa, peça, defeito"),
        ("Core i5-13400F",        750, "cooler, pasta, caixa, peça, defeito"),
        ("Core i7-12700K",       1000, "cooler, pasta, caixa, peça, defeito"),
        ("Core i7-13700K",       1300, "cooler, pasta, caixa, peça, defeito"),
        # ── MEMÓRIA RAM ───────────────────────────────────────────────
        ("Kit 16GB DDR4 3200MHz",  160, "módulo único, 8gb, slot, peça"),
        ("Kit 32GB DDR4 3200MHz",  290, "módulo único, 16gb, slot, peça"),
        ("Kit 16GB DDR5 4800MHz",  280, "módulo único, 8gb, slot, peça"),
        ("Kit 32GB DDR5 5200MHz",  480, "módulo único, 16gb, slot, peça"),
        # ── SSD / ARMAZENAMENTO ───────────────────────────────────────
        ("SSD NVMe M.2 1TB",       260, "adaptador, case, gabinete, sata"),
        ("SSD NVMe M.2 2TB",       430, "adaptador, case, gabinete, sata"),
        ("SSD SATA 1TB",           200, "case, gabinete, adaptador"),
        # ── CONSOLES ──────────────────────────────────────────────────
        ("PlayStation 4 Pro",     1300, "controle, cabo, peça, defeito, lente, leitor"),
        ("PlayStation 4 Slim",     900, "controle, cabo, peça, defeito, lente, leitor"),
        ("PlayStation 5 Digital", 2700, "controle, cabo, peça, defeito, suporte, carregador"),
        ("PlayStation 5",         3000, "controle, cabo, peça, defeito, suporte, carregador"),
        ("Nintendo Switch",       1300, "case, protetor, carregador, dock, acessório, joy-con avulso"),
        ("Nintendo Switch OLED",  1700, "case, protetor, carregador, dock, acessório, joy-con avulso"),
        ("Xbox Series S",         1900, "controle, cabo, peça, defeito, carregador"),
        ("Xbox Series X",         3000, "controle, cabo, peça, defeito, carregador"),
        # ── SMARTPHONES ───────────────────────────────────────────────
        ("iPhone 11",             1400, "peça, tela, bateria, carcaça, kit, cabo, carregador"),
        ("iPhone 12",             1700, "peça, tela, bateria, carcaça, kit, cabo, carregador"),
        ("iPhone 13",             2200, "peça, tela, bateria, carcaça, kit, cabo, carregador"),
        ("iPhone 14",             3000, "peça, tela, bateria, carcaça, kit, cabo, carregador"),
        ("iPhone 14 Pro",         3800, "peça, tela, bateria, carcaça, kit, cabo, carregador"),
        ("Samsung Galaxy S21",    1600, "peça, tela, bateria, carcaça, kit, cabo, carregador"),
        ("Samsung Galaxy S22",    2200, "peça, tela, bateria, carcaça, kit, cabo, carregador"),
        ("Samsung Galaxy A54",     900, "peça, tela, bateria, carcaça, kit, cabo, carregador"),
        # ── NOTEBOOKS ─────────────────────────────────────────────────
        ("MacBook Air M1",        4500, "peça, tela, teclado, bateria, defeito"),
        ("MacBook Air M2",        5800, "peça, tela, teclado, bateria, defeito"),
        ("MacBook Pro M1",        6000, "peça, tela, teclado, bateria, defeito"),
        ("Notebook Gamer RTX 3060", 4000, "peça, tela, teclado, bateria, defeito"),
        # ── MONITORES ─────────────────────────────────────────────────
        ("Monitor Gamer 144Hz 27",  900, "cabo, suporte, vesa, peça, painel"),
        ("Monitor 4K 27",          1400, "cabo, suporte, vesa, peça, painel"),
        # ── PERIFÉRICOS ───────────────────────────────────────────────
        ("Teclado Mecânico Gamer",  250, "switch avulso, keycap, cabo"),
        ("Headset Gamer",           150, "espuma, almofada, cabo, peça"),
        ("Mouse Gamer",             120, "peça, sensor, cabo, scroll"),
    ]
    conn = get_db()
    inseridos = 0
    for nome, preco, excluir in produtos:
        existe = conn.execute("SELECT 1 FROM produtos WHERE nome = ?", (nome,)).fetchone()
        if not existe:
            conn.execute(
                "INSERT INTO produtos (nome, preco_alvo, palavras_excluir) VALUES (?, ?, ?)",
                (nome, preco, excluir)
            )
            inseridos += 1
    conn.commit()
    conn.close()
    return jsonify({"ok": True, "inseridos": inseridos})

# ── BUSCA / SCRAPING ──────────────────────────────────────────────
def _disparar_busca(fontes, regiao):
    """Inicia o scraper em background. Retorna False se já houver busca rodando."""
    global _busca_processo
    if _busca_status["rodando"]:
        return False

    def run():
        global _busca_processo
        _busca_status["rodando"]   = True
        _busca_status["erro"]      = None
        _busca_status["cancelado"] = False
        _busca_status["regiao"]    = regiao
        args = [sys.executable, SCRIPT,
                f"--fontes={','.join(fontes)}",
                f"--regiao={regiao}"]
        try:
            _busca_processo = subprocess.Popen(
                args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True
            )
            stdout, stderr = _busca_processo.communicate(timeout=600)
            if not _busca_status["cancelado"]:
                match = re.search(r"ENCONTRADAS:(\d+)", stdout)
                _busca_status["encontradas"] = int(match.group(1)) if match else 0
                if _busca_processo.returncode not in (0, 1) and stderr:
                    _busca_status["erro"] = stderr.strip()[:300]
        except subprocess.TimeoutExpired:
            _busca_processo.kill()
            _busca_status["erro"] = "Timeout: busca demorou mais de 10 minutos"
        except Exception as e:
            if not _busca_status["cancelado"]:
                _busca_status["erro"] = str(e)
        finally:
            _busca_processo = None
            _busca_status["rodando"]      = False
            _busca_status["ultima_busca"] = datetime.now().isoformat()

    threading.Thread(target=run, daemon=True).start()
    return True


@app.route("/api/buscar", methods=["POST"])
def iniciar_busca():
    if _busca_status["rodando"]:
        return jsonify({"status": "ja_rodando"})
    body   = request.json or {}
    fontes = body.get("fontes", ["ml", "olx", "fb"])
    regiao = body.get("regiao", "brasil")
    _disparar_busca(fontes, regiao)
    return jsonify({"status": "iniciado"})


# ── AGENDADOR (MONITORAMENTO AUTOMÁTICO) ──────────────────────────
def _agendador_loop():
    """Verifica a cada 15s se está na hora de disparar uma busca automática."""
    while True:
        try:
            ativo = get_config("auto_enabled", "0") == "1"
            _sched["ativo"] = ativo
            if ativo:
                intervalo = max(5, int(get_config("auto_intervalo_min", "30") or 30))
                agora = datetime.now()
                if _sched["last_run"] is None:
                    _sched["last_run"] = agora  # começa a contagem ao ativar
                prox = _sched["last_run"] + timedelta(minutes=intervalo)
                _sched["next_run"] = prox.isoformat()
                if agora >= prox and not _busca_status["rodando"]:
                    fontes = (get_config("auto_fontes", "olx") or "olx").split(",")
                    regiao = get_config("auto_regiao", "brasil") or "brasil"
                    print(f"[AGENDADOR] Busca automática: {','.join(fontes)} | {regiao}")
                    _disparar_busca(fontes, regiao)
                    _sched["last_run"] = datetime.now()
                    _sched["next_run"] = (_sched["last_run"] + timedelta(minutes=intervalo)).isoformat()
            else:
                _sched["last_run"] = None
                _sched["next_run"] = None
        except Exception as e:
            print(f"[AGENDADOR] erro: {e}", file=sys.stderr)
        time.sleep(15)


def iniciar_agendador():
    if _sched["thread_iniciada"]:
        return
    _sched["thread_iniciada"] = True
    threading.Thread(target=_agendador_loop, daemon=True).start()
    print("⏱️  Agendador iniciado")


@app.route("/api/buscar/cancelar", methods=["POST"])
def cancelar_busca():
    global _busca_processo
    if _busca_processo:
        _busca_status["cancelado"] = True
        _busca_status["encontradas"] = 0
        _busca_processo.terminate()
        return jsonify({"ok": True})
    return jsonify({"ok": False, "msg": "Nenhuma busca em andamento"})


@app.route("/api/buscar/status", methods=["GET"])
def status_busca():
    return jsonify(_busca_status)


# ── FACEBOOK SETUP ────────────────────────────────────────────────
@app.route("/api/fb/status", methods=["GET"])
def fb_status():
    configurado = os.path.exists(FB_COOKIES_FILE)
    return jsonify({
        "configurado": configurado,
        "setup_rodando": _fb_setup_status["rodando"],
        "erro": _fb_setup_status["erro"],
    })


@app.route("/api/fb/setup", methods=["POST"])
def fb_setup():
    if _fb_setup_status["rodando"]:
        return jsonify({"status": "ja_rodando"})

    def run():
        _fb_setup_status["rodando"] = True
        _fb_setup_status["erro"] = None
        try:
            subprocess.run(
                [sys.executable, SCRIPT, "--setup-fb"],
                timeout=240
            )
        except subprocess.TimeoutExpired:
            _fb_setup_status["erro"] = "Timeout: login nao detectado em 4 minutos"
        except Exception as e:
            _fb_setup_status["erro"] = str(e)
        finally:
            _fb_setup_status["rodando"] = False

    threading.Thread(target=run, daemon=True).start()
    return jsonify({"status": "iniciado"})


@app.route("/api/fb/reset", methods=["POST"])
def fb_reset():
    if os.path.exists(FB_COOKIES_FILE):
        os.remove(FB_COOKIES_FILE)
    return jsonify({"ok": True})


# ── CONFIG / AGENDADOR / TELEGRAM ─────────────────────────────────
@app.route("/api/config", methods=["GET"])
def obter_config():
    return jsonify({
        "auto_enabled":         get_config("auto_enabled", "0") == "1",
        "auto_intervalo_min":   int(get_config("auto_intervalo_min", "30") or 30),
        "auto_fontes":          (get_config("auto_fontes", "olx") or "olx").split(","),
        "auto_regiao":          get_config("auto_regiao", "brasil") or "brasil",
        "telegram_chat_id":     get_config("telegram_chat_id", ""),
        "telegram_configurado": bool(get_config("telegram_token", "") and get_config("telegram_chat_id", "")),
    })


@app.route("/api/config", methods=["POST"])
def salvar_config():
    data = request.json or {}
    if "auto_enabled" in data:
        set_config("auto_enabled", "1" if data["auto_enabled"] else "0")
    if data.get("auto_intervalo_min"):
        set_config("auto_intervalo_min", str(max(5, int(data["auto_intervalo_min"]))))
    if data.get("auto_fontes"):
        fontes = data["auto_fontes"]
        set_config("auto_fontes", ",".join(fontes) if isinstance(fontes, list) else str(fontes))
    if data.get("auto_regiao"):
        set_config("auto_regiao", str(data["auto_regiao"]))
    # token em branco = mantém o salvo (não sobrescreve)
    if data.get("telegram_token"):
        set_config("telegram_token", str(data["telegram_token"]).strip())
    if data.get("telegram_chat_id"):
        set_config("telegram_chat_id", str(data["telegram_chat_id"]).strip())
    return jsonify({"ok": True})


@app.route("/api/agendador", methods=["GET"])
def agendador_status():
    return jsonify({
        "ativo":         get_config("auto_enabled", "0") == "1",
        "intervalo_min": int(get_config("auto_intervalo_min", "30") or 30),
        "last_run":      _sched["last_run"].isoformat() if _sched["last_run"] else None,
        "next_run":      _sched["next_run"],
        "rodando":       _busca_status["rodando"],
    })


@app.route("/api/telegram/testar", methods=["POST"])
def testar_telegram():
    data    = request.json or {}
    token   = (data.get("token")   or get_config("telegram_token", "")).strip()
    chat_id = (data.get("chat_id") or get_config("telegram_chat_id", "")).strip()
    if not token or not chat_id:
        return jsonify({"ok": False, "erro": "Informe o token do bot e o chat_id."})
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id,
                  "text": "✅ Monitor OLX conectado! Você receberá aqui os alertas de oportunidades."},
            timeout=15,
        )
        body = r.json()
        if r.ok and body.get("ok"):
            return jsonify({"ok": True})
        return jsonify({"ok": False, "erro": body.get("description", "Falha ao enviar.")})
    except Exception as e:
        return jsonify({"ok": False, "erro": str(e)})


@app.route("/")
def index():
    return render_template("index.html")

if __name__ == "__main__":
    init_db()
    iniciar_agendador()
    print("🚀 Monitor OLX rodando em http://localhost:5000")
    # use_reloader=False evita rodar o agendador 2x e reiniciar buscas no meio
    app.run(debug=True, port=5000, use_reloader=False)
