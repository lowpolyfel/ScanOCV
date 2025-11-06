import pymysql

# ---------- CONFIG DB ----------
DB_CFG = dict(
    host="127.0.0.1",
    user="fel",
    password="feli123",
    database="wb_db",
    autocommit=True,
    cursorclass=pymysql.cursors.DictCursor,
)

# ---------- PARÁMETROS ----------
POLL_MS = 80            # periodo de lectura/decodificación (ms)
CLEAR_FRAMES = 10       # frames "limpios" necesarios para rearmar antirrebote
AUTO_CLEAR_MS = 10_000  # autolimpieza de UI tras mostrar un registro (ms)
CAM_W, CAM_H = 640, 480

