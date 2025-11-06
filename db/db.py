from datetime import datetime
import pymysql
from config.config import DB_CFG

def db_conn():
    return pymysql.connect(**DB_CFG)

# --- EXISTENTES (sin cambios) ---
def get_shift_id(conn, now=None):
    now = now or datetime.now().time()
    with conn.cursor() as cur:
        cur.execute("SELECT id_turno, hora_inicio, hora_fin FROM turno")
        rows = cur.fetchall()
    for r in rows:
        if str(r["hora_inicio"]) <= str(now) <= str(r["hora_fin"]):
            return r["id_turno"]
    return 1

def get_machine_for_operator(conn, id_operador):
    with conn.cursor() as cur:
        cur.execute("""
            SELECT a.id_maquina
            FROM asignacion_operador_maquina a
            WHERE a.id_operador=%s
            ORDER BY a.id_asignacion ASC
            LIMIT 1
        """, (id_operador,))
        row = cur.fetchone()
        if row and row["id_maquina"]:
            return row["id_maquina"]
        cur.execute("SELECT MIN(id_maquina) AS id_maquina FROM maquina")
        row = cur.fetchone()
        return row["id_maquina"]

def get_any_machine(conn):
    with conn.cursor() as cur:
        cur.execute("SELECT MIN(id_maquina) AS id_maquina FROM maquina")
        row = cur.fetchone()
        return row["id_maquina"]

def register_operator_entry(conn, op):
    now = datetime.now().replace(microsecond=0)
    id_operador = op["id_operador"]
    id_turno = get_shift_id(conn, now.time())
    id_maquina = get_machine_for_operator(conn, id_operador)
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO registro_operador
                (id_operador, id_maquina, id_turno, fecha_inicio, fecha_fin, created_at)
            VALUES (%s, %s, %s, %s, %s, NOW())
        """, (id_operador, id_maquina, id_turno, now, now))
        reg_id = cur.lastrowid
    return {"registro": reg_id, "id_maquina": id_maquina, "id_turno": id_turno,
            "fecha": now.strftime("%Y-%m-%d %H:%M:%S")}

def register_technician_entry(conn, tec):
    now = datetime.now().replace(microsecond=0)
    id_tecnico = tec["id_tecnico"]
    id_maquina = get_any_machine(conn)
    with conn.cursor() as cur:
        cur.execute("""
            INSERT INTO registro_tecnico
                (id_maquina, id_tecnico, fecha_inicio, fecha_fin, created_at)
            VALUES (%s, %s, %s, %s, NOW())
        """, (id_maquina, id_tecnico, now, now))
        reg_id = cur.lastrowid
    return {"registro": reg_id, "id_maquina": id_maquina,
            "fecha": now.strftime("%Y-%m-%d %H:%M:%S")}

# --- NUEVO: búsquedas específicas por tabla ---
def find_operador(conn, code_str):
    try:
        no_reloj = int(str(code_str).strip())
    except ValueError:
        return None
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM operador WHERE no_reloj=%s", (no_reloj,))
        return cur.fetchone()

def find_tecnico(conn, code_str):
    try:
        no_reloj = int(str(code_str).strip())
    except ValueError:
        return None
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM tecnico WHERE no_reloj=%s", (no_reloj,))
        return cur.fetchone()

def find_reel(conn, code_str):
    # coincide con el campo de inventario del carrete (ej. 'C230-057-001')
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM reel WHERE no_inventario=%s", (code_str.strip(),))
        return cur.fetchone()

def find_work_order(conn, code_str):
    # hoja de ruta -> Work Order (ej. 'WO0001' o 'WOYYYYMMDD...')
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM work_order WHERE work_order=%s", (code_str.strip(),))
        return cur.fetchone()

# --- NUEVO: resolución genérica (qué es este código) ---
def resolve_scanned_code(conn, code_str):
    """
    Devuelve un dict: {"kind": "...", "data": {...}} donde kind ∈
    {'operador', 'tecnico', 'reel', 'work_order'}.
    Si no encuentra nada, devuelve None.
    """
    op = find_operador(conn, code_str)
    if op:
        return {"kind": "operador", "data": op}

    tec = find_tecnico(conn, code_str)
    if tec:
        return {"kind": "tecnico", "data": tec}

    reel = find_reel(conn, code_str)
    if reel:
        return {"kind": "reel", "data": reel}

    wo = find_work_order(conn, code_str)
    if wo:
        return {"kind": "work_order", "data": wo}

    return None

