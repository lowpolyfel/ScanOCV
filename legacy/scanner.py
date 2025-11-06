#!/usr/bin/env python3
import os
import cv2
import pymysql
import time
import argparse
import numpy as np
from datetime import datetime
from pyzbar.pyzbar import decode as zbar_decode
import tkinter as tk
from tkinter import font as tkfont

# Silenciar logs verbosos de OpenCV
try:
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_SILENT)
except Exception:
    os.environ["OPENCV_LOG_LEVEL"] = "SILENT"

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
AUTO_CLEAR_MS = 10_000  # autolimpieza ade UI tras mostrar un registro (ms)
CAM_W, CAM_H = 640, 480

# ---------- DB HELPERS ----------
def db_conn():
    return pymysql.connect(**DB_CFG)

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

def find_person(conn, code):
    try:
        no_reloj = int(str(code).strip())
    except ValueError:
        return None
    with conn.cursor() as cur:
        cur.execute("SELECT * FROM operador WHERE no_reloj=%s", (no_reloj,))
        op = cur.fetchone()
        if op:
            return {"role": "operador", "data": op}
        cur.execute("SELECT * FROM tecnico WHERE no_reloj=%s", (no_reloj,))
        tec = cur.fetchone()
        if tec:
            return {"role": "tecnico", "data": tec}
    return None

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
        """, (id_operador, id_maquina, id_turno, now, now))  # fecha_fin placeholder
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
        """, (id_maquina, id_tecnico, now, now))  # fecha_fin placeholder
        reg_id = cur.lastrowid
    return {"registro": reg_id, "id_maquina": id_maquina,
            "fecha": now.strftime("%Y-%m-%d %H:%M:%S")}

# ---------- CÁMARA & DECOD ----------
def open_camera(preferred_index=None, width=CAM_W, height=CAM_H):
    indices = [preferred_index] if preferred_index is not None else list(range(6))
    for idx in indices:
        if idx is None:
            continue
        cap = cv2.VideoCapture(idx, cv2.CAP_V4L2)
        if cap.isOpened():
            cap.set(cv2.CAP_PROP_FRAME_WIDTH,  width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
            ok, _ = cap.read()
            if ok:
                return cap, idx
            cap.release()
    return None, None

def decode_with_pyzbar(frame):
    codes = zbar_decode(frame)
    if not codes:
        return None
    return codes[0].data.decode("utf-8", errors="ignore")

# ---------- APP ----------
class ScannerApp:
    def __init__(self, dev_index=None):
        # DB & cam
        self.conn = db_conn()
        self.cap, self.cam_idx = open_camera(dev_index)
        if self.cap is None:
            raise RuntimeError("No pude abrir la cámara. Usa --dev N correcto (v4l2-ctl --list-devices).")

        # Antirrebote por borde
        self.last_code = None     # último código procesado
        self.seen_code = None     # código actual (si hay)
        self.clear_frames = 0     # frames sin ver código (para rearmar)

        # Autolimpieza y bloqueo
        self.auto_clear_job = None
        self.block_until_gone = False

        # UI Tkinter
        self.root = tk.Tk()
        self.root.title("Scanner")
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.configure(bg="#202124")

        self.font_big = tkfont.Font(family="DejaVu Sans", size=18, weight="bold")
        self.font_mid = tkfont.Font(family="DejaVu Sans", size=14)
        self.font_small = tkfont.Font(family="DejaVu Sans", size=12)

        self.lbl_status = tk.Label(self.root, text="Esperando operador/tecnico",
                                   font=self.font_big, fg="#FFFFFF", bg="#202124", padx=20, pady=10)
        self.lbl_detail1 = tk.Label(self.root, text="Apunte el gafete a la cámara",
                                    font=self.font_mid, fg="#E8EAED", bg="#202124")
        self.lbl_detail2 = tk.Label(self.root, text="", font=self.font_small, fg="#E8EAED", bg="#202124")
        self.lbl_detail3 = tk.Label(self.root, text="", font=self.font_small, fg="#E8EAED", bg="#202124")
        self.lbl_detail4 = tk.Label(self.root, text="", font=self.font_small, fg="#E8EAED", bg="#202124")

        self.lbl_status.pack(anchor="w")
        self.lbl_detail1.pack(anchor="w")
        self.lbl_detail2.pack(anchor="w")
        self.lbl_detail3.pack(anchor="w")
        self.lbl_detail4.pack(anchor="w")

        # Loop
        self.root.after(POLL_MS, self.loop)
        self.root.mainloop()

    # ---- UI helpers ----
    def set_message_idle(self):
        self.lbl_status.config(text="Esperando operador/tecnico", fg="#FFFFFF")
        self.lbl_detail1.config(text="Apunte el gafete a la cámara")
        self.lbl_detail2.config(text="")
        self.lbl_detail3.config(text="")
        self.lbl_detail4.config(text="")

    def set_message_ok_operator(self, op, info):
        self.lbl_status.config(text="Registro completado correctamente", fg="#34A853")
        self.lbl_detail1.config(text=f"OPERADOR: {op['name']} {op['last_n']} (reloj {op['no_reloj']})")
        self.lbl_detail2.config(text=f"Turno: {info['id_turno']}  |  Máquina: {info['id_maquina']}")
        self.lbl_detail3.config(text=f"Entrada: {info['fecha']}  |  Registro #{info['registro']}")
        self.lbl_detail4.config(text="")

    def set_message_ok_technician(self, tec, info):
        self.lbl_status.config(text="Registro completado correctamente", fg="#34A853")
        self.lbl_detail1.config(text=f"TÉCNICO: {tec['name']} {tec['last_n']} (reloj {tec['no_reloj']})")
        self.lbl_detail2.config(text=f"Máquina: {info['id_maquina']}")
        self.lbl_detail3.config(text=f"Entrada: {info['fecha']}  |  Registro #{info['registro']}")
        self.lbl_detail4.config(text="")

    def set_message_not_found(self, code):
        self.lbl_status.config(text="No existe en el sistema", fg="#EA4335")
        self.lbl_detail1.config(text=f"Código detectado: {code}")
        self.lbl_detail2.config(text="")
        self.lbl_detail3.config(text="")
        self.lbl_detail4.config(text="")

    # ---- Autolimpieza ----
    def schedule_auto_clear(self):
        if self.auto_clear_job is not None:
            self.root.after_cancel(self.auto_clear_job)
        self.auto_clear_job = self.root.after(AUTO_CLEAR_MS, self.on_auto_clear)

    def on_auto_clear(self):
        self.set_message_idle()
        self.last_code = None
        self.seen_code = None
        self.clear_frames = 0
        self.block_until_gone = True  # evita re-registro si el gafete sigue a la vista
        self.auto_clear_job = None

    # ---- Loop principal ----
    def loop(self):
        ok, frame = self.cap.read()
        if not ok or frame is None:
            self.root.after(POLL_MS, self.loop)
            return

        code = decode_with_pyzbar(frame)

        # Si estamos bloqueados, esperamos a que desaparezca cualquier código
        if self.block_until_gone:
            if code:
                self.root.after(POLL_MS, self.loop)
                return
            self.clear_frames += 1
            if self.clear_frames >= CLEAR_FRAMES:
                self.block_until_gone = False
                self.clear_frames = 0
            self.root.after(POLL_MS, self.loop)
            return

        # Antirrebote por borde (dispara solo cuando aparece un código distinto al último procesado)
        if code:
            self.seen_code = code
            self.clear_frames = 0
            if self.last_code is None or code != self.last_code:
                person = find_person(self.conn, code)
                if person:
                    if person["role"] == "operador":
                        info = register_operator_entry(self.conn, person["data"])
                        self.set_message_ok_operator(person["data"], info)
                    else:
                        info = register_technician_entry(self.conn, person["data"])
                        self.set_message_ok_technician(person["data"], info)
                else:
                    self.set_message_not_found(code)

                self.last_code = code
                self.schedule_auto_clear()  # arranca temporizador de autolimpieza
        else:
            # No hay código: si no hay mensaje previo persistente, mostrar idle
            if not any([self.lbl_detail1.cget("text"), self.lbl_detail2.cget("text"),
                        self.lbl_detail3.cget("text"), self.lbl_detail4.cget("text")]):
                self.set_message_idle()

        self.root.after(POLL_MS, self.loop)

    def on_close(self):
        try:
            if self.cap:
                self.cap.release()
        except Exception:
            pass
        try:
            self.conn.close()
        except Exception:
            pass
        self.root.destroy()

# ---------- MAIN ----------
def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dev", type=int, default=None, help="Índice de /dev/videoN (0,1,2...)")
    args = parser.parse_args()
    ScannerApp(dev_index=args.dev)

if __name__ == "__main__":
    main()


