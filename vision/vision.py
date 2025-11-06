import os
import cv2
from pyzbar.pyzbar import decode as zbar_decode
from config.config import CAM_W, CAM_H

try:
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_SILENT)
except Exception:
    os.environ["OPENCV_LOG_LEVEL"] = "SILENT"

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

# --- Nuevo: decodificador genérico (1D/2D) con tipo de simbología ---
def decode_any(frame):
    """
    Devuelve (value:str, symbology:str) del primer código detectado.
    Soporta 1D y 2D con pyzbar (Code128/EAN/QR/PDF417/DataMatrix, etc).
    """
    results = zbar_decode(frame)
    if not results:
        return None, None
    r = results[0]
    value = r.data.decode("utf-8", errors="ignore")
    symbology = getattr(r, "type", "UNKNOWN")
    return value, symbology

# --- Nuevo: decodificar TODOS los códigos (1D/2D) con metadatos para dibujar ---
def decode_all(frame):
    """
    Devuelve una lista de dicts:
    [{"value": str, "symbology": str, "rect": (x,y,w,h), "polygon": [(x,y), ...]}]
    Soporta Code128/EAN/UPCA/ITF + QR/DataMatrix/PDF417/Aztec, etc.
    """
    results = zbar_decode(frame)
    out = []
    for r in results or []:
        try:
            value = r.data.decode("utf-8", errors="ignore")
        except Exception:
            value = ""
        symbology = getattr(r, "type", "UNKNOWN")
        x, y, w, h = getattr(r, "rect", (0, 0, 0, 0))
        polygon = []
        try:
            polygon = [(p.x, p.y) for p in (r.polygon or [])]
        except Exception:
            pass
        out.append({
            "value": value,
            "symbology": symbology,
            "rect": (x, y, w, h),
            "polygon": polygon
        })
    return out

