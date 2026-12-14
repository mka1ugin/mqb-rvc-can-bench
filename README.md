# MQB RVC CAN Bench

<p align="center">
  <strong>Стендовое управление камерой заднего вида VW MQB (RVC High)</strong><br/>
  Включение видео · смена ракурсов · динамические траектории — по CAN / BAP
</p>

<p align="center">
  <img src="media/demo.gif" alt="Демо стенда MQB RVC" width="720"/>
</p>

<p align="center">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white"/>
  <img alt="CAN" src="https://img.shields.io/badge/CAN-500%20кбит%2Fs-orange"/>
  <img alt="BAP" src="https://img.shields.io/badge/BAP-LSG%200x0B%20VPS-6f42c1"/>
  <img alt="License" src="https://img.shields.io/badge/Лицензия-MIT-green"/>
</p>

---

## Что это

Небольшой набор инструментов под Windows, который **эмулирует сторону автомобиля** (MIB ASG + несколько кадров шлюза), чтобы камера MQB **RVC High** выдала видео на стендовый монитор — без полного воспроизведения шины машины.

| Файл | Назначение |
|------|------------|
| `rvc_gui.py` | GUI: COM-порт, старт Reverse / PDC, 4 ракурса, руль и картинка |
| `activate_video.py` | Консольная активация без GUI |
| `rvc_can.py` | Общие ID, хелперы BAP, кодирование угла |

> **Безопасность:** только изолированный стенд. Не подавайте эти кадры в автомобиль на ходу.

---

## Быстрый старт

```bash
pip install -r requirements.txt
python rvc_gui.py
```

1. Выберите COM-порт Canable → **Подключить**
2. Режим **Задний ход** или **Кнопка PDC** → **Старт камеры**
3. Кнопки **Ракурс 1–4** и ползунок руля для траекторий

Консоль:

```bash
python activate_video.py --channel COM3 --mode reverse --hold 60
python activate_video.py --channel COM3 --mode pdc --hold 60
```

---

## Минимальный набор CAN (проверено на стенде)

Полный дамп Infotainment-шины **не нужен**. Достаточно трёх логических частей:

| Часть | CAN ID | Зачем |
|-------|--------|-------|
| Keep-alive | `0x3C0` Klemmen_Status_01 | Счётчик («зажигание / клеммы» живы) |
| Триггер R | `0x3DB` Gateway_72 | Биты заднего хода → камера предлагает дисплей |
| Триггер PDC | `0x497` Parkhilfe_01 | Последний байт `0x60→0x68` → то же без заднего хода |
| Дисплей / ракурсы | `0x17330B00` BAP ASG | `SetGet VPS_Display` = `22 DA 11 01 01 xx` |
| Траектории | `0x3DA` Gateway_71 | Угол руля для динамических линий |

Камера отвечает на **`0x17330B10`**. Успех обычно выглядит так:

- `42 DA 11 01 01 xx` — дисплей / ракурс приняты  
- `42 E2 01 01` — SysState активен  

Отказ / «не готов» часто: `42 DA 10 …` и SysState `00 01`.

---

## Архитектура

```mermaid
flowchart LR
  PC["ПК + Canable\nSLCAN 500 кбит/с"]
  CAM["RVC High\n5Q0 / класс 6C"]
  DISP["Аналог / LVDS\nмонитор"]

  PC -->|"0x3C0 + триггер\n+ BAP 0x17330B00"| CAM
  CAM -->|"BAP 0x17330B10"| PC
  CAM -->|видео| DISP
```

---

## Документация

Полный протокол и гайд (заголовок BAP, последовательности, ракурсы, биты руля, отладка):

**[docs/CAMERA_CAN_BAP.md](docs/CAMERA_CAN_BAP.md)**

Справка по кадрам BAP (сообщество): [MIGINC/BAP_RE](https://github.com/MIGINC/BAP_RE)

---

## Железо

- **Шина:** сегмент Infotainment MQB, **500 кбит/с**, high-speed CAN  
- **Адаптер:** MKS Canable PRO (или совместимый) в режиме **SLCAN** — COM-порт в Windows  
- **Терминатор:** 120 Ω по требованиям вашей косы  
- **Камера:** RVC High с BAP на LSG `0x0B` (семейство вроде `5Q0 980 556 *`)  
- **Питание:** питание камеры + масса; видеовыход на поддерживаемый монитор  

---

## Структура проекта

```
mqb-rvc-can-bench/
├── rvc_gui.py           # GUI
├── activate_video.py    # CLI-активация
├── rvc_can.py           # общие хелперы
├── requirements.txt
├── LICENSE
├── README.md
├── media/
│   └── demo.gif         # демо в шапке README
└── docs/
    └── CAMERA_CAN_BAP.md
```

Логи с автомобиля в репозиторий **не входят**.

---

## Лицензия

MIT — см. [LICENSE](LICENSE).
