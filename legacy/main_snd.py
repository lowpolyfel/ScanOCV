#!/usr/bin/env python3
import os
import sys
import time
import argparse
from collections import defaultdict

# Asegurar que el proyecto esté primero en sys.path (evita conflictos con paquetes externos)
sys.path.insert(0, os.path.dirname(__file__))

import cv2
from vision.vision import open_camera, decode_all

def draw_overlay(frame, items):
    """
    Dibuja rectángulos/polígonos y texto (tipo + valor) para cada código detectado.
    """
    for it in items:
        x, y, w, h = it["rect"]
        poly = it["polygon"]
        label = f"{it['symbology']} | {it['value']}"
        # Prioriza polígono si existe (QR/DM suelen dar polígono)
        if poly and len(poly) >= 3:
            pts = [(int(px), int(py)) for (px, py) in poly]
            for i in range(len(pts)):
                p1 = pts[i]
                p2 = pts[(i+1) % len(pts)]
                cv2.line(frame, p1, p2, (0, 255, 0), 2)
        else:
            cv2.rectangle(frame, (x, y), (x+w, y+h), (0, 255, 0), 2)

        # Fondo semitransparente para el texto
        (tw, th), baseline = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        bx1, by1 = x, max(0, y - th - 8)
        bx2, by2 = x + tw + 8, y
        overlay = frame.copy()
        cv2.rectangle(overlay, (bx1, by1), (bx2, by2), (0, 0, 0), -1)
        alpha = 0.5
        frame[by1:by2, bx1:bx2] = cv2.addWeighted(frame[by1:by2, bx1:bx2], 1 - alpha,
                                                   overlay[by1:by2, bx1:bx2], alpha, 0)
        cv2.putText(frame, label, (x+4, y-6), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1, cv2.LINE_AA)

def main():
    parser = argparse.ArgumentParser(description="Monitor de lectura de códigos (1D/2D).")
    parser.add_argument("--dev", type=int, default=None, help="Índice de /dev/videoN (0,1,2...)")
    parser.add_argument("--nogui", action="store_true", help="Solo consola (no muestra ventana).")
    parser.add_argument("--debounce_ms", type=int, default=800, help="Antirrebote en ms para logs repetidos.")
    args = parser.parse_args()

    cap, cam_idx = open_camera(args.dev)
    if cap is None:
        raise RuntimeError("No pude abrir la cámara. Usa --dev N correcto (v4l2-ctl --list-devices).")

    print(f"[INFO] Cámara abierta en /dev/video{cam_idx if cam_idx is not None else '?'}")
    if not args.nogui:
        cv2.namedWindow("Scanner Monitor", cv2.WINDOW_NORMAL)

    last_seen = defaultdict(float)   # clave: (symbology, value) -> timestamp
    try:
        while True:
            ok, frame = cap.read()
            if not ok or frame is None:
                time.sleep(0.02)
                continue

            items = decode_all(frame)

            # --- Log a consola con antirrebote ---
            now = time.time()
            for it in items:
                key = (it["symbology"], it["value"])
                if (now - last_seen[key]) * 1000 >= args.debounce_ms:
                    print(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {it['symbology']}: {it['value']}")
                    last_seen[key] = now

            # --- GUI opcional ---
            if not args.nogui:
                draw_overlay(frame, items)
                cv2.imshow("Scanner Monitor", frame)
                # Salir con 'q' o ESC
                k = cv2.waitKey(1) & 0xFF
                if k in (27, ord('q')):
                    break
    finally:
        try:
            cap.release()
        except Exception:
            pass
        if not args.nogui:
            try:
                cv2.destroyAllWindows()
            except Exception:
                pass

if __name__ == "__main__":
    main()

