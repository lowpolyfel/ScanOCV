import tkinter as tk
from tkinter import font as tkfont
from config.config import POLL_MS, CLEAR_FRAMES, AUTO_CLEAR_MS
from db.db import (
    db_conn, resolve_scanned_code,
    register_operator_entry, register_technician_entry
)
from vision.vision import open_camera, decode_any

class ScannerApp:
    def __init__(self, dev_index=None):
        self.conn = db_conn()
        self.cap, self.cam_idx = open_camera(dev_index)
        if self.cap is None:
            raise RuntimeError("No pude abrir la cámara. Usa --dev N correcto (v4l2-ctl --list-devices).")

        self.last_code = None
        self.seen_code = None
        self.clear_frames = 0
        self.auto_clear_job = None
        self.block_until_gone = False

        self.root = tk.Tk()
        self.root.title("Scanner")
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.configure(bg="#202124")

        self.font_big = tkfont.Font(family="DejaVu Sans", size=18, weight="bold")
        self.font_mid = tkfont.Font(family="DejaVu Sans", size=14)
        self.font_small = tkfont.Font(family="DejaVu Sans", size=12)

        self.lbl_status = tk.Label(self.root, text="Esperando operador/tecnico/hoja de ruta/carrete",
                                   font=self.font_big, fg="#FFFFFF", bg="#202124", padx=20, pady=10)
        self.lbl_detail1 = tk.Label(self.root, text="Apunte el gafete u hoja a la cámara",
                                    font=self.font_mid, fg="#E8EAED", bg="#202124")
        self.lbl_detail2 = tk.Label(self.root, text="", font=self.font_small, fg="#E8EAED", bg="#202124")
        self.lbl_detail3 = tk.Label(self.root, text="", font=self.font_small, fg="#E8EAED", bg="#202124")
        self.lbl_detail4 = tk.Label(self.root, text="", font=self.font_small, fg="#E8EAED", bg="#202124")

        self.lbl_status.pack(anchor="w")
        self.lbl_detail1.pack(anchor="w")
        self.lbl_detail2.pack(anchor="w")
        self.lbl_detail3.pack(anchor="w")
        self.lbl_detail4.pack(anchor="w")

        self.root.after(POLL_MS, self.loop)
        self.root.mainloop()

    # ---- UI helpers ----
    def set_message_idle(self):
        self.lbl_status.config(text="Esperando operador/tecnico/hoja de ruta/carrete", fg="#FFFFFF")
        self.lbl_detail1.config(text="Apunte el gafete u hoja a la cámara")
        self.lbl_detail2.config(text="")
        self.lbl_detail3.config(text="")
        self.lbl_detail4.config(text="")

    def set_message_ok_operator(self, op, info, symbology):
        self.lbl_status.config(text="Registro de OPERADOR completado", fg="#34A853")
        self.lbl_detail1.config(text=f"{op['name']} {op['last_n']} (reloj {op['no_reloj']})  |  {symbology}")
        self.lbl_detail2.config(text=f"Turno: {info['id_turno']}  |  Máquina: {info['id_maquina']}")
        self.lbl_detail3.config(text=f"Entrada: {info['fecha']}  |  Registro #{info['registro']}")
        self.lbl_detail4.config(text="")

    def set_message_ok_technician(self, tec, info, symbology):
        self.lbl_status.config(text="Registro de TÉCNICO completado", fg="#34A853")
        self.lbl_detail1.config(text=f"{tec['name']} {tec['last_n']} (reloj {tec['no_reloj']})  |  {symbology}")
        self.lbl_detail2.config(text=f"Máquina: {info['id_maquina']}")
        self.lbl_detail3.config(text=f"Entrada: {info['fecha']}  |  Registro #{info['registro']}")
        self.lbl_detail4.config(text="")

    def set_message_found_entity(self, kind, data, code_str, symbology):
        """
        Para hoja de ruta (work_order) y carrete (reel) SOLO mostramos a qué tabla pertenece.
        """
        if kind == "reel":
            self.lbl_status.config(text="Código reconocido: CARRETE (reel)", fg="#1E88E5")
            self.lbl_detail1.config(text=f"No inventario: {data['no_inventario']}  |  ID: {data['id_reel']}  |  {symbology}")
            self.lbl_detail2.config(text="(Solo consulta: no se registra nada en esta etapa)")
            self.lbl_detail3.config(text="")
            self.lbl_detail4.config(text="")
        elif kind == "work_order":
            self.lbl_status.config(text="Código reconocido: HOJA DE RUTA (work_order)", fg="#1E88E5")
            self.lbl_detail1.config(text=f"WO: {data['work_order']}  |  Producto: {data.get('producto','')}  |  {symbology}")
            self.lbl_detail2.config(text="(Solo consulta: no se registra nada en esta etapa)")
            self.lbl_detail3.config(text="")
            self.lbl_detail4.config(text="")
        else:
            # Fallback genérico por si mañana agregamos otro tipo
            self.lbl_status.config(text=f"Código pertenece a tabla: {kind}", fg="#1E88E5")
            self.lbl_detail1.config(text=f"Valor: {code_str}  |  {symbology}")
            self.lbl_detail2.config(text="(Solo consulta)")
            self.lbl_detail3.config(text="")
            self.lbl_detail4.config(text="")

    def set_message_not_found(self, code, symbology):
        self.lbl_status.config(text="Código no identificado en ninguna tabla", fg="#EA4335")
        self.lbl_detail1.config(text=f"Código: {code}  |  {symbology}")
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
        self.block_until_gone = True
        self.auto_clear_job = None

    # ---- Loop principal ----
    def loop(self):
        ok, frame = self.cap.read()
        if not ok or frame is None:
            self.root.after(POLL_MS, self.loop)
            return

        code, symbology = decode_any(frame)

        # Si estamos bloqueados, esperar a que desaparezca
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

        if code:
            self.seen_code = code
            self.clear_frames = 0
            if self.last_code is None or code != self.last_code:
                resolved = resolve_scanned_code(self.conn, code)

                if resolved is None:
                    self.set_message_not_found(code, symbology)
                else:
                    kind = resolved["kind"]
                    data = resolved["data"]
                    if kind == "operador":
                        info = register_operator_entry(self.conn, data)
                        self.set_message_ok_operator(data, info, symbology)
                    elif kind == "tecnico":
                        info = register_technician_entry(self.conn, data)
                        self.set_message_ok_technician(data, info, symbology)
                    else:
                        # hoja de ruta (work_order) o carrete (reel): SOLO mostrar pertenencia
                        self.set_message_found_entity(kind, data, code, symbology)

                self.last_code = code
                self.schedule_auto_clear()
        else:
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

