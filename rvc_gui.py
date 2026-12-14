#!/usr/bin/env python3
"""Стендовый GUI для MQB RVC High (Canable SLCAN)."""

from __future__ import annotations

import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox

import can
from serial.tools import list_ports

from rvc_can import (
    ASG_ID,
    DB_OFF,
    DB_ON,
    ESP10_ID,
    ESP10_PERIOD_S,
    ESP20_ID,
    FSG_ID,
    PH_OFF,
    PH_ON,
    PIC_RAW_DEFAULT,
    PIC_RAW_MAX,
    PIC_RAW_MIN,
    VIEWS,
    Alive3C0,
    Esp10,
    Esp20,
    bap_display_off,
    bap_get_all,
    bap_get_config,
    bap_setget_brightness,
    bap_setget_color,
    bap_setget_contrast,
    bap_setget_display,
    clamp_picture,
    send,
    signed_to_3da,
)


class CanWorker:
    """Фоновый TX/RX: keep-alive и команды RVC."""

    def __init__(self) -> None:
        self.bus: can.BusABC | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self.alive = Alive3C0()
        self.esp20 = Esp20()
        self.esp10 = Esp10()
        self.mode = "reverse"  # reverse | pdc
        self.active = False
        self.view = 0x01
        self.steer = 0  # знаковые 0.1°
        self.brightness = PIC_RAW_DEFAULT
        self.contrast = PIC_RAW_DEFAULT
        self.color = PIC_RAW_DEFAULT
        self._pic_sent = (None, None, None)
        self.last_da = "-"
        self.last_e2 = "-"
        self.status = "отключено"
        self._next_da = 0.0
        self._next_esp20 = 0.0
        self._next_esp10 = 0.0
        self._mode_ru = {"reverse": "задний ход", "pdc": "PDC"}

    def connect(self, channel: str, bitrate: int = 500_000) -> None:
        self.disconnect()
        self.bus = can.Bus(interface="slcan", channel=channel, bitrate=bitrate)
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        self.status = f"подключено {channel}"

    def disconnect(self) -> None:
        self.active = False
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)
        self._thread = None
        if self.bus is not None:
            with self._lock:
                try:
                    self._tx(ASG_ID, bap_display_off())
                except Exception:
                    pass
                try:
                    self.bus.shutdown()
                except Exception:
                    pass
                self.bus = None
        self.status = "отключено"
        self.last_da = "-"
        self.last_e2 = "-"

    def _tx(self, arb: int, data: bytes) -> None:
        """Отправка только под self._lock (один писатель на SLCAN)."""
        if self.bus is None:
            return
        send(self.bus, arb, data)

    def start_camera(self, mode: str) -> None:
        if self.bus is None:
            raise RuntimeError("Нет подключения")
        self.mode = mode
        self.view = 0x01
        self.steer = 0
        self._pic_sent = (None, None, None)
        self.active = False
        self.status = "handshake…"
        with self._lock:
            self._tx(ASG_ID, bap_get_config())
        time.sleep(0.2)
        with self._lock:
            self._tx(ASG_ID, bap_get_all())
        time.sleep(0.45)
        t_end = time.perf_counter() + 0.5
        while time.perf_counter() < t_end:
            with self._lock:
                self._tx(0x3C0, self.alive.frame())
                self._tx(0x3DB, DB_OFF)
                if mode == "pdc":
                    self._tx(0x497, PH_OFF)
                self._tx(0x3DA, signed_to_3da(0))
            time.sleep(0.05)
        self._next_da = 0.0
        self._next_esp20 = 0.0
        self._next_esp10 = 0.0
        self.active = True
        self.status = f"активно ({self._mode_ru.get(mode, mode)})"

    def set_picture(self, brightness: int, contrast: int, color: int) -> None:
        # Только состояние — TX делает фоновый цикл (не из Tkinter).
        self.brightness = clamp_picture(brightness)
        self.contrast = clamp_picture(contrast)
        self.color = clamp_picture(color)

    def stop_camera(self) -> None:
        self.active = False
        with self._lock:
            try:
                self._tx(ASG_ID, bap_display_off())
            except Exception:
                pass
        self.status = "подключено (камера выкл)" if self.bus else "отключено"

    def set_view(self, view: int) -> None:
        self.view = view & 0xFF
        self._next_da = 0.0  # сразу в следующем тике цикла
        if self.view == 0x02:
            self._next_esp20 = 0.0
            self._next_esp10 = 0.0

    def set_steer(self, signed_tenths: int) -> None:
        self.steer = int(signed_tenths)

    def _flush_picture(self) -> None:
        cur = (self.brightness, self.contrast, self.color)
        if cur == self._pic_sent:
            return
        prev = self._pic_sent
        b, c, col = cur
        if prev[0] is None or b != prev[0]:
            self._tx(ASG_ID, bap_setget_brightness(b))
        if prev[1] is None or c != prev[1]:
            self._tx(ASG_ID, bap_setget_contrast(c))
        if prev[2] is None or col != prev[2]:
            self._tx(ASG_ID, bap_setget_color(col))
        self._pic_sent = cur

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                if self.bus is not None:
                    msg = self.bus.recv(0.01)
                    if msg and msg.arbitration_id == FSG_ID and len(msg.data) >= 3:
                        if msg.data[1] == 0xDA:
                            self.last_da = msg.data.hex()
                        elif msg.data[1] == 0xE2:
                            self.last_e2 = msg.data.hex()

                if self.bus is None or not self.active:
                    time.sleep(0.02)
                    continue

                now = time.perf_counter()
                with self._lock:
                    self._tx(0x3C0, self.alive.frame())
                    if self.mode == "reverse":
                        self._tx(0x3DB, DB_ON)
                    else:
                        self._tx(0x3DB, DB_OFF)
                        self._tx(0x497, PH_ON)
                    self._tx(0x3DA, signed_to_3da(self.steer))
                    # Вид 2: осознанно ESP_20 @ 1 Гц и ESP_10 @ 5 Гц
                    if self.view == 0x02:
                        if now >= self._next_esp20:
                            self._tx(ESP20_ID, self.esp20.frame())
                            self._next_esp20 = now + 1.0
                        if now >= self._next_esp10:
                            self._tx(ESP10_ID, self.esp10.frame())
                            self._next_esp10 = now + ESP10_PERIOD_S
                    if now >= self._next_da:
                        self._tx(ASG_ID, bap_setget_display(self.view))
                        self._next_da = now + 0.5
                    self._flush_picture()
                time.sleep(0.05)
            except Exception as exc:
                # Кратковременный таймаут SLCAN — не рвём сессию
                self.status = f"ошибка TX: {exc}"
                time.sleep(0.2)


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("MQB RVC — стенд")
        self.resizable(False, False)
        self.worker = CanWorker()

        pad = {"padx": 8, "pady": 4}

        frm_conn = ttk.LabelFrame(self, text="Адаптер CAN")
        frm_conn.grid(row=0, column=0, sticky="ew", **pad)
        self.port_var = tk.StringVar()
        self.cmb_port = ttk.Combobox(
            frm_conn, textvariable=self.port_var, width=28, state="readonly"
        )
        self.cmb_port.grid(row=0, column=0, padx=4, pady=4)
        ttk.Button(frm_conn, text="Обновить", command=self.refresh_ports).grid(
            row=0, column=1, padx=4
        )
        self.btn_conn = ttk.Button(frm_conn, text="Подключить", command=self.toggle_conn)
        self.btn_conn.grid(row=0, column=2, padx=4)

        frm_mode = ttk.LabelFrame(self, text="Старт камеры")
        frm_mode.grid(row=1, column=0, sticky="ew", **pad)
        self.mode_var = tk.StringVar(value="reverse")
        ttk.Radiobutton(
            frm_mode, text="Задний ход (0x3DB)", variable=self.mode_var, value="reverse"
        ).grid(row=0, column=0, sticky="w", padx=4)
        ttk.Radiobutton(
            frm_mode, text="Кнопка PDC (0x497)", variable=self.mode_var, value="pdc"
        ).grid(row=0, column=1, sticky="w", padx=4)
        self.btn_cam = ttk.Button(
            frm_mode, text="Старт камеры", command=self.toggle_camera
        )
        self.btn_cam.grid(row=0, column=2, padx=8, pady=4)

        frm_view = ttk.LabelFrame(self, text="Виды")
        frm_view.grid(row=2, column=0, sticky="ew", **pad)
        self.view_btns: list[ttk.Button] = []
        short = ("Вид 1", "Вид 2", "Вид 3", "Вид 4")
        for i, ((_, code), label) in enumerate(zip(VIEWS, short)):
            btn = ttk.Button(
                frm_view,
                text=label,
                width=10,
                command=lambda c=code: self.on_view(c),
            )
            btn.grid(row=0, column=i, padx=4, pady=6)
            self.view_btns.append(btn)

        frm_steer = ttk.LabelFrame(self, text="Угол руля (динамические линии)")
        frm_steer.grid(row=3, column=0, sticky="ew", **pad)
        self.lbl_steer = ttk.Label(frm_steer, text="0.0°  центр")
        self.lbl_steer.grid(row=0, column=0, columnspan=3, sticky="w", padx=4)
        self.scl_steer = ttk.Scale(
            frm_steer,
            from_=-4500,
            to=4500,
            orient="horizontal",
            length=420,
            command=self.on_steer,
        )
        self.scl_steer.set(0)
        self.scl_steer.grid(row=1, column=0, columnspan=2, padx=4, pady=4)
        ttk.Button(frm_steer, text="Центр", command=self.center_steer).grid(
            row=1, column=2, padx=4
        )
        ttk.Label(frm_steer, text="влево ←").grid(row=2, column=0, sticky="w", padx=4)
        ttk.Label(frm_steer, text="→ вправо").grid(row=2, column=1, sticky="e", padx=4)

        frm_pic = ttk.LabelFrame(
            self, text="Картинка (цвет / контраст / яркость, 30…70)"
        )
        frm_pic.grid(row=4, column=0, sticky="ew", **pad)
        self.pic_scales: list[ttk.Scale] = []
        self.pic_labels: dict[str, ttk.Label] = {}
        mid = PIC_RAW_DEFAULT
        for row, key, title in (
            (0, "color", "Цвет"),
            (1, "contrast", "Контраст"),
            (2, "brightness", "Яркость"),
        ):
            ttk.Label(frm_pic, text=title, width=10).grid(
                row=row, column=0, sticky="w", padx=4, pady=2
            )
            lbl = ttk.Label(frm_pic, text=str(mid), width=4)
            lbl.grid(row=row, column=2, sticky="e", padx=4)
            self.pic_labels[key] = lbl
            scl = ttk.Scale(
                frm_pic,
                from_=PIC_RAW_MIN,
                to=PIC_RAW_MAX,
                orient="horizontal",
                length=340,
                command=lambda _v, k=key: self.on_picture(k),
            )
            scl.set(mid)
            scl.grid(row=row, column=1, sticky="ew", padx=4, pady=2)
            self.pic_scales.append(scl)
        frm_pic.columnconfigure(1, weight=1)

        frm_st = ttk.LabelFrame(self, text="Статус")
        frm_st.grid(row=5, column=0, sticky="ew", **pad)
        self.lbl_status = ttk.Label(frm_st, text="отключено")
        self.lbl_status.grid(row=0, column=0, sticky="w", padx=4, pady=2)
        self.lbl_bap = ttk.Label(frm_st, text="DA=-  E2=-")
        self.lbl_bap.grid(row=1, column=0, sticky="w", padx=4, pady=2)

        self.refresh_ports()
        self._set_controls_connected(False)
        self.after(200, self._poll_status)
        self.protocol("WM_DELETE_WINDOW", self.on_close)

    def refresh_ports(self) -> None:
        ports = [p.device for p in list_ports.comports()]
        self.cmb_port["values"] = ports
        if ports and self.port_var.get() not in ports:
            self.port_var.set(ports[0])
        elif not ports:
            self.port_var.set("")

    def _set_controls_connected(self, connected: bool) -> None:
        state = "normal" if connected else "disabled"
        self.btn_cam.configure(state=state)
        for b in self.view_btns:
            b.configure(state=state)
        self.scl_steer.configure(state=state)
        for s in self.pic_scales:
            s.configure(state=state)

    def toggle_conn(self) -> None:
        if self.worker.bus is not None:
            self.worker.disconnect()
            self.btn_conn.configure(text="Подключить")
            self.btn_cam.configure(text="Старт камеры")
            self._set_controls_connected(False)
            return
        port = self.port_var.get().strip()
        if not port:
            messagebox.showerror("CAN", "Выберите COM-порт")
            return
        try:
            self.worker.connect(port)
        except Exception as exc:
            messagebox.showerror("CAN", str(exc))
            return
        self.btn_conn.configure(text="Отключить")
        self._set_controls_connected(True)

    def toggle_camera(self) -> None:
        if self.worker.active:
            self.worker.stop_camera()
            self.btn_cam.configure(text="Старт камеры")
            return
        mode = self.mode_var.get()
        self.btn_cam.configure(state="disabled")
        self.update_idletasks()

        def work() -> None:
            try:
                self.worker.start_camera(mode)
                self.after(
                    0,
                    lambda: self.btn_cam.configure(
                        text="Стоп камеры", state="normal"
                    ),
                )
            except Exception as exc:
                self.after(0, lambda: messagebox.showerror("Камера", str(exc)))
                self.after(0, lambda: self.btn_cam.configure(state="normal"))

        threading.Thread(target=work, daemon=True).start()

    def on_view(self, code: int) -> None:
        if not self.worker.active:
            messagebox.showinfo("Виды", "Сначала запустите камеру")
            return
        self.worker.set_view(code)

    def on_steer(self, _value: str | float | None = None) -> None:
        val = int(float(self.scl_steer.get()))
        deg = val * 0.1
        if val == 0:
            side = "центр"
        elif val > 0:
            side = "вправо"
        else:
            side = "влево"
        self.lbl_steer.configure(text=f"{deg:+.1f}°  {side}")
        self.worker.set_steer(val)

    def center_steer(self) -> None:
        self.scl_steer.set(0)
        self.on_steer(0)

    def on_picture(self, _key: str | None = None) -> None:
        vals = [clamp_picture(int(float(s.get()))) for s in self.pic_scales]
        for key, raw in zip(("color", "contrast", "brightness"), vals):
            self.pic_labels[key].configure(text=str(raw))
        if not self.worker.active:
            return
        self.worker.set_picture(
            brightness=vals[2],
            contrast=vals[1],
            color=vals[0],
        )

    def _poll_status(self) -> None:
        self.lbl_status.configure(text=self.worker.status)
        self.lbl_bap.configure(
            text=f"DA={self.worker.last_da}   E2={self.worker.last_e2}"
        )
        self.after(200, self._poll_status)

    def on_close(self) -> None:
        self.worker.disconnect()
        self.destroy()


if __name__ == "__main__":
    App().mainloop()
