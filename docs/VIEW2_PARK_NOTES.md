# Ракурс 2 (параллельная парковка) — что реально нужно

## Симптом

`VPS_Display … 02` → *Process stopped. Please restart parking process.*

## Результат minimize (ветка `temp/view2-park-signals`)

Полный реплей окон view02 из `switch_modes` держит картинку долго.
Бинарный поиск по ID (с зацикливанием окон):

| Набор | Результат |
|-------|-----------|
| static Parkhilfe / 3DC / 663 | FAIL |
| core + ESP-кластер (FD/101/…) | ~5–8 с |
| HALF2 целиком | PASS |
| HALF2 только BAP (в т.ч. OPS 0x0A) | FAIL ~3 с |
| HALF2 non-BAP | PASS |
| → `0x481`+`0x65D` | PASS на `0x65D` |
| **только `0x65D` (+ base)** | **PASS** |
| только `0x481` | FAIL |

### Ключ: `0x65D` ESP_20

- CANSim4 / opendbc: **ESP_20**, шлюз/ESP, **1000 мс**, DLC 8  
- byte0 = CRC (Volkswagen MQB CRC8H2F + таблица XOR по счётчику)  
- byte1 = `0x30 | counter` (counter 0…15)  
- bytes 2…7 в трассе switch_modes: `2B 12 00 00 82 80`  

Генерация в коде: `Esp20` / `esp20_checksum` в `rvc_can.py` (константы как в opendbc `0x65D`).

GUI при ракурсе 2 (или галочке) шлёт ESP_20 раз в секунду вместе с PDC-контекстом.

## Что это значит

Это **не** BAP парктроника (LSG OPS `0x0A`). Камере для режима параллельной нужен живой **ESP_20** (валидный CRC/счётчик). Без него процесс парковки на OSD быстро «умирает».

Полный PLA с отрисовкой мест по ультразвуку — отдельная тема; ESP_20 убирает *Process stopped* на стенде при view 02.

`main` не трогаем до явного merge.
